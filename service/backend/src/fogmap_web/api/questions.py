"""확신이 낮은 후보 질문 (UC_01 A2)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..auth.policy import Principal, own_case, owned, require
from ..db import read, tx
from ..modules.m05_judging import questions

router = APIRouter()
person = require("session")


class AnswerIn(BaseModel):
    answer: questions.Answer


@router.get("/cases/{case_id}/questions")
def list_questions(case_id: int, me: Principal = Depends(person)) -> list[dict]:
    with read() as db:
        own_case(db, me, case_id)
        return questions.waiting(db, case_id)


@router.post("/cases/{case_id}/questions/{candidate_id}", status_code=204)
def answer(case_id: int, candidate_id: int, body: AnswerIn, me: Principal = Depends(person)) -> None:
    with tx() as db:
        owned(db, me, "candidate", candidate_id, case_id)
        questions.answer(db, case_id, candidate_id, body.answer)
