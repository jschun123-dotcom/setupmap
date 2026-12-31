"""CI 전용 기록 경로. ci 토큰만(auth/policy.py guard)."""
from datetime import datetime
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Path
from pydantic import AwareDatetime, BaseModel, Field, model_validator

from ..db import Db, read, tx
from ..modules.m15_release import rolls, service
from ..modules.m18_training import models, retrain, table
from .errors import Conflict

router = APIRouter()


class ReportIn(BaseModel):
    version_label: str = Field(min_length=1, max_length=50)
    change_kind: Literal["baseline", "redeploy", "code", "data", "model", "mixed", "incident"]
    base_version_id: int | None
    base_image_id: str = Field(min_length=1, max_length=200)
    code_commit: str = Field(min_length=1, max_length=64)
    training_commit: str | None = Field(None, max_length=64)
    data_hash: str = Field(min_length=1, max_length=64)
    devset_sha: str = Field(min_length=1, max_length=64)
    gate_spec_sha: str = Field(min_length=1, max_length=64)
    mlflow_run_id: str | None = Field(None, max_length=64)
    model_sha256: str | None = Field(None, max_length=64)
    model_from_version_id: int | None = None
    stage_reached: Literal["train", "evaluate", "smoke", "done"]
    exit_code: int
    image_tag: str | None = Field(None, max_length=200)
    irreversible: bool = False
    pipeline_id: int | None = None  # 웹이 부른 학습의 보고에는 꼭 있어야 한다
    report: dict


class BeginIn(BaseModel):
    mode: Literal["release", "rollback"] = "release"


class PromotedIn(BaseModel):
    lock_holder: str
    mlflow_alias_version: str = Field(min_length=1, max_length=100)


class FinishIn(PromotedIn):
    image_tag: str
    image_digest: str | None = Field(None, max_length=200)
    previous_image_tag: str | None


class RolledBackIn(BaseModel):
    lock_holder: str
    failed_step: service.FailedStep
    reason: str | None = None


TICKET = r"^[0-9a-f]{32}$"  # 배포를 부를 때 넘긴 표


class StepIn(BaseModel):
    stage: Literal["check", "train", "smoke", "record", "deploy"]
    state: Literal["running", "failed", "done"] = "running"
    reason: str | None = Field(None, max_length=1000)
    pipeline_id: int | None = None
    ticket: str | None = Field(None, pattern=TICKET)  # 배포 단계만
    floor: int | None = Field(None, ge=0, le=9999)
    data_hash: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")
    manifest_sha: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")


class PackageIn(BaseModel):
    pipeline_id: int | None = None  # 없으면 409. 배포를 맡은 파이프라인인지 알 수 없다
    ticket: str | None = Field(None, pattern=TICKET)


class TableIn(BaseModel):
    data_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    web_data: str | None = Field(None, pattern=r"^[0-9a-f]{8}$")  # 합친 웹의 자료 판. 바탕만이면 비운다
    base_rows: int = Field(ge=0)
    row_count: int = Field(ge=1)
    study_count: int = Field(ge=1)
    exam_count: int = Field(ge=0)
    features: list[str] = Field(min_length=1, max_length=40)


class StudyIn(BaseModel):
    no: int = Field(ge=1)
    purpose: str = Field(max_length=5000)
    domain: str = Field(max_length=40)
    month: str = Field(max_length=10)
    repo: str = Field(max_length=500)
    fold: int


class TableRowIn(BaseModel):
    no: int = Field(ge=1)
    study: int
    item: str = Field(max_length=300)
    kind: str = Field(max_length=40)
    label: Literal[0, 1]
    role: Literal["taught", "record", "left"]
    values: list[float | None]
    score: float | None = None
    doubts: list[Literal["high0", "low1", "split", "short"]] | None = None  # 이 칸을 모르는 CI 면 없음


class TablePartIn(BaseModel):
    part: int = Field(ge=1)
    studies: list[StudyIn]
    rows: list[TableRowIn]


Count = Annotated[int, Field(ge=0, le=1_000_000)]


class RollIn(BaseModel):
    source_key: str = Field(min_length=1, max_length=64)  # 어느 작업이 올렸나. 같은 작업이 다시 올리면 한 번만 남는다
    kind: Literal["deploy", "rollback"]
    before_label: str | None = Field(None, max_length=50)
    after_label: str | None = Field(None, max_length=50)
    result: Literal["deployed", "restored", "rolled_back", "failed"]
    began_at: AwareDatetime
    ended_at: AwareDatetime
    total: Count
    failed: Count
    over_1s: Count
    back_s: Annotated[int, Field(ge=0, le=86400)] | None = None

    @model_validator(mode="after")
    def _adds_up(self) -> Self:
        if self.failed > self.total or self.over_1s > self.total or self.ended_at < self.began_at:
            raise ValueError("counts")
        return self


Number = Annotated[str, Path(pattern=r"^\d+\.\d+\.\d+$", max_length=40)]


@router.get("/ops/pipeline/training/{data8}")
def training_data(data8: Annotated[str, Path(pattern=r"^[0-9a-f]{8}$")]) -> dict:
    with read() as db:
        return retrain.data_for_ci(db, data8)


@router.post("/ops/pipeline/training-runs/{number}/step")
def training_step(number: Number, body: StepIn) -> dict:
    with tx() as db:
        return retrain.step(db, number, body.model_dump())


@router.post("/ops/pipeline/training-runs/{number}/package")
def training_package(number: Number, body: PackageIn | None = None) -> dict:
    with tx() as db:
        body = body or PackageIn()
        return retrain.package(db, number, body.pipeline_id, body.ticket)


@router.post("/ops/pipeline/training-tables", status_code=201)
def table_start(body: TableIn) -> dict:
    with tx() as db:
        return {"table_no": table.start(db, body.model_dump())}


@router.post("/ops/pipeline/training-tables/{table_no}/rows")
def table_rows(table_no: int, body: TablePartIn) -> dict:
    with tx() as db:
        return {"parts": table.take(db, table_no, body.part, [s.model_dump() for s in body.studies], [r.model_dump() for r in body.rows])}


@router.post("/ops/pipeline/training-tables/{table_no}/finish")
def table_finish(table_no: int) -> dict:
    with tx() as db:
        table.finish(db, table_no)
        return {"table_no": table_no}


@router.post("/ops/pipeline/rolls", status_code=201)
def roll(body: RollIn) -> dict:
    """웹의 교체에서 잰 값. 판정 모델의 교체는 여기로 오지 않는다"""
    with tx() as db:
        return {"roll_no": rolls.add(db, {"target": "web", **{k: _second(v) for k, v in body.model_dump().items()}})}


def _second(value):
    return value.replace(microsecond=0) if isinstance(value, datetime) else value


@router.get("/ops/pipeline/current")
def current() -> dict:
    with read() as db:
        now = service.current(db)
        return now | retrain.for_ci(db) | {"alias_version": service.alias_of(db, now["version_id"]), "rollback_barred": _barred(db)}


def _barred(db: Db) -> str | None:
    """도는 되돌리기가 가는 판이, 그 사이 돌아가면 안 되는 판이 되었으면 까닭. worker 의 되돌리기(rollback.py)와 같은 규칙"""
    to = service.heading_to(db)
    return models.why_barred(db, to) if to is not None else None


@router.post("/ops/pipeline/report", status_code=201)
def report(body: ReportIn) -> dict:
    with tx() as db:
        web = retrain.is_run(db, body.version_label)
        if web:
            retrain.check_report(db, body.version_label, body.pipeline_id)
        done = service.report(db, body.model_dump(exclude={"pipeline_id"}), hand_only=web)
        if web:
            retrain.reported(db, body.version_label, done["engine_version_id"], done["status"], body.report.get("reasons") or [])
        return done


@router.get("/ops/pipeline/versions/{version_id}/turn")
def turn(version_id: int) -> dict:
    with read() as db:
        now = service.turn(db, version_id)
        if now["state"] != "stop" and (why := retrain.why_erased(db, version_id)):
            return now | {"state": "stop", "why": why}
        return now


@router.post("/ops/pipeline/versions/{version_id}/begin")
def begin(version_id: int, body: BeginIn | None = None) -> dict:
    with tx() as db:
        mode = (body or BeginIn()).mode
        done = service.begin(db, version_id, mode)  # 잠금 줄을 먼저 잡는다. 아래에서 거절하면 이것도 되돌려진다
        if mode == "release":
            retrain.stop_erased(db, version_id)
        elif not done["going_home"] and (why := _barred(db)):  # 누른 뒤에 온 삭제 요청. 화면의 되돌리기와 같게. 본래 판으로 돌아오던 것은 그 판으로 가지 않으니 막지 않는다
            raise Conflict(why)
        return done


@router.post("/ops/pipeline/versions/{version_id}/promoted")
def promoted(version_id: int, body: PromotedIn) -> dict:
    with tx() as db:
        done = service.promoted(db, version_id, body.lock_holder, body.mlflow_alias_version)
        retrain.stop_erased(db, version_id)  # 배포 작업이 도는 동안 온 삭제 요청. 거절하면 현행 판도 그대로다
        return done


@router.post("/ops/pipeline/versions/{version_id}/finish")
def finish(version_id: int, body: FinishIn) -> dict:
    with tx() as db:
        done = service.finish(db, version_id, body.lock_holder, image_tag=body.image_tag, image_digest=body.image_digest,
                              alias_version=body.mlflow_alias_version, previous_image_tag=body.previous_image_tag)
        retrain.stop_erased(db, version_id)  # 올린 뒤 확인하는 동안 온 삭제 요청. 거절하면 잠금이 남고, 배포 작업이 멈춤과 같은 길로 되돌린다
        return done


@router.post("/ops/pipeline/versions/{version_id}/rolled-back")
def rolled_back(version_id: int, body: RolledBackIn) -> dict:
    with tx() as db:
        service.hold_lock(db)
        if body.failed_step == "barred":  # 본래 판으로 돌아와 답하는 것까지 본 뒤에 부른다. 현행 판은 옮기지 않는다
            if service.champion_id(db, "judge_model") != version_id:
                raise Conflict("본래 판이 지금 쓰는 판이 아닙니다.")
            service.rollback_failed(db, version_id, body.lock_holder, f"{body.reason or models.ERASED} 본래 판으로 두었습니다.")
            return {"engine_version_id": version_id, "status": "promoted", "champion_version_id": version_id}
        if service.is_going_home(db):  # 이 말을 모르는 옛 작업이 이미 실패한 판으로 다시 간 것. 잠금을 남겨 worker 가 본래 판을 세우게 한다
            raise Conflict("본래 판으로 돌아오던 되돌리기입니다. 그 판으로 끝낼 수 없습니다.")
        if why := _barred(db):  # 바꾸는 동안 온 삭제 요청. 현행 판을 옮기지 않는다. 부른 쪽이 본래 판으로 돌아온 뒤 barred 로 다시 부른다
            raise Conflict(why)
        return service.rolled_back(db, version_id, body.lock_holder, body.failed_step, body.reason)
