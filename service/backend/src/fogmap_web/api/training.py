"""학습 자료 올리기, 점검, 고치기, 저장 (이슈 #582 단계 1). 운영자만. 떠 있는 판정 모델은 바꾸지 않는다."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from ..auth.policy import Principal, require
from ..db import read, tx
from ..modules.m01_accounts import audit
from ..modules.m18_training import retrain, rules, service, table
from .errors import Invalid

router = APIRouter()
operator = require("session", role="operator")
CHANGED = "setting_set"  # 관리자 기록의 종류는 표의 제약이 정한 것만 된다. 무엇을 했는지는 대상과 after 에 적는다


def _readable(text: str) -> str:
    if rules.UNREADABLE.search(text):
        raise ValueError("unreadable")
    return text


Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500), AfterValidator(_readable)]
Line = Literal["allowed", "personal", "duplicate", "conflict", "form", "balance", "exam"]


class UploadIn(BaseModel):
    file_name: str = Field(max_length=200)
    text: str
    line_offset: int = Field(0, ge=0)
    upload_key: str | None = Field(None, pattern=r"^[0-9a-f-]{36}$")
    part: int = Field(1, ge=1, le=1000)
    parts: int = Field(1, ge=1, le=1000)


class RowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft_id: int
    reason: Reason
    purpose: str | None = None
    item_name: str | None = None
    kind: str | None = None
    opened_on: str | None = None
    source: str | None = None
    allowed: str | None = None


class NewRowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft_id: int | None = None  # 고치는 중인 것이 없으면 비운다. 마지막 판에서 이어 연다
    purpose: str
    item_name: str
    kind: str
    opened_on: str
    source: str
    allowed: str


class AugmentIn(BaseModel):
    draft_id: int
    row_nos: list[int] = Field(min_length=1, max_length=service.MAX_ROWS)
    ways: list[Literal["drop", "polite", "line"]] = Field(min_length=1, max_length=3)


class RowsIn(BaseModel):
    draft_id: int
    row_nos: list[int] = Field(min_length=1, max_length=service.MAX_ROWS)
    removed: bool
    reason: Reason
    erase: bool = False


class SaveIn(BaseModel):
    draft_id: int
    note: Annotated[str, StringConstraints(max_length=500), AfterValidator(_readable)] | None = None


def _whole(db) -> dict:
    return service.overview(db) | {"retrain": retrain.overview(db)}


@router.get("/ops/training")
def overview(_: Principal = Depends(operator)) -> dict:
    with read() as db:
        return _whole(db)


Month = Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}$")]


@router.get("/ops/training/table")
def whole_table(_: Principal = Depends(operator), table_no: int | None = None, kind: Literal["package", "method", "task"] | None = None, label: Annotated[int | None, Query(ge=0, le=1)] = None,
                state: Literal["base", "added", "augmented"] | None = None, domain: Annotated[str | None, Query(max_length=40)] = None, fold: Annotated[int | None, Query(ge=0, le=99)] = None,
                since: Month = None, until: Month = None, blank: Annotated[str | None, Query(max_length=40)] = None, doubt: Literal["high0", "low1", "split", "short"] | None = None,
                q: Annotated[str | None, Query(max_length=100)] = None, goal: Annotated[str | None, Query(pattern=r"^[0-9a-f]{16}$")] = None, group: bool = False, sort: Annotated[str, Query(max_length=40)] = "row", down: bool = False,
                page: Annotated[int, Query(ge=1, le=100_000)] = 1) -> dict:
    """판정 모델이 배우는 학습 데이터 그 자체. 줄마다 라벨과 피처의 값"""
    with read() as db:
        return table.shown(db, table_no, page, sort, down, group, goal=goal, kind=kind, label=label, state=state, domain=domain, fold=fold, since=since, until=until, blank=blank, doubt=doubt, q=q)


@router.get("/ops/training/rows")
def rows(_: Principal = Depends(operator), line: Line | Literal["stops"] | None = None, removed: bool = False, changed: bool = False,
         version_no: int | None = None, page: Annotated[int, Query(ge=1, le=10_000)] = 1) -> dict:
    with read() as db:
        return service.rows(db, line, removed, page, changed) if version_no is None else service.rows_of(db, version_no, page)


@router.post("/ops/training/uploads")
def upload(body: UploadIn, response: Response, me: Principal = Depends(operator)) -> dict:
    if body.parts > 1 and body.upload_key is None:
        raise Invalid({"body.upload_key": "missing"})
    with tx() as db:
        if body.parts > 1:
            result = service.upload_piece(db, body.file_name, body.text, me.user_id, body.line_offset, body.upload_key, body.part, body.parts)
            if result is None:  # 아직 임시 자리에 들지 않았다
                response.status_code = 202
                return {"received": body.part, "parts": body.parts}
        else:
            result = service.upload(db, body.file_name, body.text, me.user_id, body.line_offset)
        audit.record(db, me.user_id, CHANGED, "training_draft", result["draft_id"], after=f"올리기: 지금 {result['kept'] + result['removed']}줄")
    return result


@router.post("/ops/training/rows/new")
def add(body: NewRowIn, me: Principal = Depends(operator)) -> dict:
    with tx() as db:
        result = service.add(db, body.draft_id, body.model_dump(exclude={"draft_id"}), me.user_id)
        audit.record(db, me.user_id, CHANGED, "training_draft", result["draft_id"], after="새로 만들기")
    return result


@router.post("/ops/training/augment")
def augment(body: AugmentIn, me: Principal = Depends(operator)) -> dict:
    with tx() as db:
        result = service.augment(db, body.draft_id, body.row_nos, list(dict.fromkeys(body.ways)), me.user_id)
        audit.record(db, me.user_id, CHANGED, "training_draft", result["draft_id"], after=f"증강: {result['made']}줄({', '.join(rules.WAYS[w] for w in dict.fromkeys(body.ways))})")
    return result


@router.patch("/ops/training/rows/{row_no}")
def edit(row_no: int, body: RowIn, me: Principal = Depends(operator)) -> dict:
    with tx() as db:
        result = service.edit(db, body.draft_id, row_no, body.model_dump(exclude={"reason", "draft_id"}, exclude_none=True), body.reason, me.user_id)
        audit.record(db, me.user_id, CHANGED, "training_draft", result["draft_id"], after=f"고치기: {row_no}번 줄")
    return result


@router.post("/ops/training/rows")
def mark(body: RowsIn, me: Principal = Depends(operator)) -> dict:
    if body.erase and not body.removed:
        raise Invalid({"body.erase": "only_with_removed"})
    with tx() as db:
        result = service.mark(db, body.draft_id, body.row_nos, body.removed, body.reason, me.user_id, body.erase)
        audit.record(db, me.user_id, CHANGED, "training_draft", result["draft_id"], after=f"{'지워 달라는 요청' if body.erase else '빼기' if body.removed else '되살리기'}: {len(set(body.row_nos))}줄")
    return result


@router.delete("/ops/training/draft", status_code=204)
def drop(draft_id: int, me: Principal = Depends(operator)) -> Response:
    with tx() as db:
        audit.record(db, me.user_id, CHANGED, "training_draft", service.drop(db, draft_id), after="버리기")
    return Response(status_code=204)


@router.post("/ops/training/versions", status_code=201)
def save(body: SaveIn, me: Principal = Depends(operator)) -> dict:
    with tx() as db:
        result = service.save(db, body.draft_id, (body.note or "").strip() or None, me.user_id)
        audit.record(db, me.user_id, CHANGED, "training_version", result["version_no"], after=f"저장: {result['data_hash']}")
        # 저장하면 학습이 저절로 돈다(결정 156). 같은 트랜잭션이라 저장만 되고 부르지 못한 채 남지 않는다. 열쇠가 없으면 저장만 하고 까닭을 알린다
        why = retrain.why_not(db, result["version_no"])
        if why is None:
            retrain.ask(db, result["version_no"], me.user_id)
    return result | {"training": {"started": why is None, "why_not": why}}


@router.get("/ops/training/versions/{version_no}")
def version(version_no: int, _: Principal = Depends(operator)) -> dict:
    with read() as db:
        return service.version(db, version_no)


@router.post("/ops/training/versions/{version_no}/draft")
def open_from(version_no: int, me: Principal = Depends(operator)) -> dict:
    with tx() as db:
        result = service.open_from(db, version_no, me.user_id)
        audit.record(db, me.user_id, CHANGED, "training_version", version_no, after="이어 고치기")
    return result


@router.get("/ops/training/runs")
def runs(_: Principal = Depends(operator)) -> dict:
    """학습이 도는 동안 화면이 되풀이해 묻는다. 점검표를 다시 셈하지 않는다."""
    with read() as db:
        return retrain.overview(db)


@router.post("/ops/training/versions/{version_no}/retrain", status_code=202)
def ask(version_no: int, me: Principal = Depends(operator)) -> dict:
    with tx() as db:
        run_no = retrain.ask(db, version_no, me.user_id)
        audit.record(db, me.user_id, CHANGED, "training_version", version_no, after=f"다시 학습: {run_no}번")
        return retrain.overview(db)


@router.post("/ops/training/runs/{run_no}/deploy", status_code=202)
def deploy(run_no: int, me: Principal = Depends(operator)) -> dict:
    with tx() as db:
        retrain.deploy(db, run_no, me.user_id)
        audit.record(db, me.user_id, CHANGED, "training_run", run_no, after="배포")
        return retrain.overview(db)
