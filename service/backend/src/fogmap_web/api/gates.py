"""막힌 까닭 다시 읽기. 차단 응답과 같은 자리(gate_message·gate_def)의 글을 준다(FR-102)."""
from typing import Literal

from fastapi import APIRouter, Depends

from ..auth.policy import Principal, current_principal
from ..db import read
from ..modules.m17_gates import service as gates

router = APIRouter()


@router.get("/gates/{gate_id}")
def get_gate(gate_id: Literal["G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9"],
             screen: Literal["S0", "S1", "S2", "S4", "S5", "S6-M"] | None = None, variant: str = "default",
             me: Principal = Depends(current_principal)) -> dict:
    with read() as db:
        return gates.block(db, gate_id, screen, variant, operator=me.role == "operator").model_dump(exclude_none=True)
