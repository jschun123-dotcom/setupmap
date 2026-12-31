"""숫자 증명 (UC_02)."""
from fastapi import APIRouter, Depends

from ..auth.policy import Principal, current_principal, own_case
from ..db import read
from ..modules.m07_proof import compared, service

router = APIRouter()


@router.get("/cases/{case_id}/proof")
def get_proof(case_id: int, me: Principal = Depends(current_principal)) -> dict:
    with read() as db:
        own_case(db, me, case_id)
        return {**service.proof(db, case_id), "compared_with": compared.asked(db, case_id)}
