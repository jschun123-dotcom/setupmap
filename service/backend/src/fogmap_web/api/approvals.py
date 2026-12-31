"""운영자 승인 (G4). 결정과 관리자 기록은 한 트랜잭션이다."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..auth.policy import Principal, require
from ..db import read, tx
from ..modules.m01_accounts import audit
from ..modules.m16_approvals import service

router = APIRouter()
operator = require("session", role="operator")


class DecisionIn(BaseModel):
    decision: Literal["approved", "rejected"]


@router.get("/ops/approvals")
def list_approvals(_: Principal = Depends(operator)) -> list[dict]:
    with read() as db:
        return service.waiting_list(db)


@router.post("/ops/approvals/{approval_id}")
def decide(approval_id: int, body: DecisionIn, me: Principal = Depends(operator)) -> dict:
    with tx() as db:
        result = service.decide(db, approval_id, body.decision, me.user_id)
        audit.record(db, me.user_id, "approval_decide", result["target_kind"], result["target_id"],
                     before="pending", after=body.decision)
    return result
