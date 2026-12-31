"""볼 곳 추가와 더 가져오기 (UC_03)."""
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints

from ..api.errors import Conflict
from ..auth.policy import Principal, own_case, owned, require
from ..db import Db, read, tx
from ..integrations import llm
from ..modules.m01_accounts import guest
from ..modules.m02_cases import state
from ..modules.m03_scope import extra, slots
from ..modules.m03_scope import service as scope
from ..modules.m04_collect import fetch_more
from ..modules.m06_ledger import interventions, usage

router = APIRouter()
person = require("session")
Target = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class ExtraIn(BaseModel):
    targets: list[Target] = Field(min_length=1, max_length=20)


@router.post("/cases/{case_id}/extra-scope", status_code=201)
def propose(case_id: int, body: ExtraIn, me: Principal = Depends(person)) -> dict:
    with read() as db:
        _ready(own_case(db, me, case_id))
        wanted = slots.shown(db, case_id)
        inputs = {r["field"]: r["value"] for r in db.all("SELECT field, value FROM case_input WHERE case_id = %s", case_id)}
    guest.take(me.user_id, "research")
    with llm.meter() as used:
        added = extra.places(list(dict.fromkeys(body.targets)), wanted, inputs)
    with tx() as db:
        _ready(own_case(db, me, case_id, lock=True))
        usage.add(db, case_id, used)
        draft = extra.propose(db, scope.current(db, case_id), added, me.user_id)
        state.move(db, case_id, "extra_scope_pending", me.user_id)
        return {"case_id": case_id, "status": "extra_scope_pending", "scope": scope.view(db, draft)}


@router.post("/cases/{case_id}/extra-scope/approve")
def approve(case_id: int, me: Principal = Depends(person)) -> dict:
    with tx() as db:
        scope.fix(db, _draft(db, me, case_id), "user", screen="S4", user_id=me.user_id)
        interventions.record(db, case_id, "scope_confirm")
        state.move(db, case_id, "extra_researching", me.user_id)
    return {"case_id": case_id, "status": "extra_researching"}


@router.post("/cases/{case_id}/extra-scope/cancel")
def cancel(case_id: int, me: Principal = Depends(person)) -> dict:
    with tx() as db:
        extra.cancel(db, _draft(db, me, case_id), me.user_id)
        before = state.before_extra(db, case_id)
        state.move(db, case_id, before, me.user_id)
    return {"case_id": case_id, "status": before}


@router.post("/candidates/{candidate_id}/fetch-more", status_code=202)
def more(candidate_id: int, me: Principal = Depends(person)) -> dict:
    with tx() as db:
        case_id = owned(db, me, "candidate", candidate_id)
        guest.use(db, me.user_id, "rework")  # 다시 연 뒤 언어 모델이 판정한다
        return {"job_id": fetch_more.request(db, candidate_id, case_id), "candidate_id": candidate_id}


def _ready(case: dict) -> None:
    if case["status"] not in ("shelf", "selected", "setup"):
        raise Conflict("조사가 끝난 서가에서만 볼 곳을 더할 수 있습니다.")


def _draft(db: Db, me: Principal, case_id: int) -> dict:
    if own_case(db, me, case_id, lock=True)["status"] != "extra_scope_pending":
        raise Conflict("확인을 기다리는 추가 범위안이 없습니다.")
    return scope.current(db, case_id, lock=True)
