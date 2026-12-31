"""모델이 아는 것 보기와 [이것도 확인] (결정 063, #271)."""
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..api.errors import Conflict
from ..auth.policy import Principal, own_case, require
from ..db import read, tx
from ..modules.m01_accounts import guest
from ..modules.m02_cases import state
from ..modules.m03_scope import extra, known
from ..modules.m03_scope import service as scope
from ..modules.m06_ledger import interventions

router = APIRouter()
person = require("session")


class CheckIn(BaseModel):
    known_nos: Annotated[list[int], Field(min_length=1, max_length=100)]


@router.get("/cases/{case_id}/known")
def get_known(case_id: int, me: Principal = Depends(person)) -> dict:
    with read() as db:
        own_case(db, me, case_id)
        return known.view(db, case_id)


@router.post("/cases/{case_id}/known/check", status_code=202)
def check(case_id: int, body: CheckIn, me: Principal = Depends(person)) -> dict:
    """누른 항목만 볼 곳으로 더한 새 범위안을 만들고 바로 추가 조사로 간다. 누른 것이 곧 그 범위의 확인이다(G1)."""
    with tx() as db:
        if own_case(db, me, case_id, lock=True)["status"] not in ("shelf", "selected", "setup"):
            raise Conflict("조사가 끝난 뒤에 확인을 맡길 수 있습니다.")
        rows = known.to_check(db, case_id, body.known_nos)
        guest.use(db, me.user_id, "research")
        plan = extra.propose(db, scope.current(db, case_id), known.as_places(rows), me.user_id)
        known.sent(db, rows, plan)
        state.move(db, case_id, "extra_scope_pending", me.user_id)
        scope.fix(db, plan, "user", screen="S4", user_id=me.user_id)
        interventions.record(db, case_id, "scope_confirm")
        state.move(db, case_id, "extra_researching", me.user_id)
    return {"case_id": case_id, "status": "extra_researching"}
