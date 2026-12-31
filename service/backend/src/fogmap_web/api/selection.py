"""고르기와 확정 (UC_02)."""
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import AfterValidator, BaseModel

from ..auth.policy import Principal, current_principal, own_case
from ..db import tx
from ..modules.m08_shelf import selection

router = APIRouter()


def _unique(ids: list[int]) -> list[int]:
    if len(set(ids)) != len(ids):
        raise ValueError("같은 번호가 두 번 들어 있음")
    return ids


class SelectionIn(BaseModel):
    candidate_ids: Annotated[list[int], AfterValidator(_unique)]


@router.put("/cases/{case_id}/selection")
def save(case_id: int, body: SelectionIn, me: Principal = Depends(current_principal)) -> dict:
    with tx() as db:
        own_case(db, me, case_id, lock=True)
        return selection.save(db, case_id, body.candidate_ids)


@router.post("/cases/{case_id}/selection/confirm")
def confirm(case_id: int, me: Principal = Depends(current_principal)) -> dict:
    with tx() as db:
        own_case(db, me, case_id, lock=True)
        return selection.confirm(db, case_id, me.user_id)
