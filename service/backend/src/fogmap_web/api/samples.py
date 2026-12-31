"""표본 확인 (UC_02)."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..auth.policy import Principal, current_principal, own_case, owned
from ..db import tx
from ..modules.m08_shelf import samples

router = APIRouter()


class AnswerIn(BaseModel):
    answer: Literal["correct", "incorrect"]


@router.post("/cases/{case_id}/samples/{candidate_id}", status_code=204)
def answer(case_id: int, candidate_id: int, body: AnswerIn, me: Principal = Depends(current_principal)) -> None:
    with tx() as db:
        own_case(db, me, case_id, lock=True)
        owned(db, me, "candidate", candidate_id, case_id)
        samples.answer(db, case_id, candidate_id, body.answer)
