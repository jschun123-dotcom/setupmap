"""엇갈린 후보와 학습 동의 (UC_02), 학습 자료로 보내는 길 (CI)."""
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints

from ..auth.policy import Principal, own_case, require
from ..db import read, tx
from ..modules.m05_judging import second, training

router = APIRouter()
person = require("session")


class ConsentIn(BaseModel):
    agreed: bool


class ExcludedIn(BaseModel):
    # 비면 거절한다. 평가·시험 자료를 빼지 않은 채 학습 자료가 나가는 일을 막는다(FR-099)
    excluded: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]] = Field(min_length=1)


@router.get("/cases/{case_id}/split")
def get_split(case_id: int, me: Principal = Depends(person)) -> dict:
    with read() as db:
        own_case(db, me, case_id)
        return second.split(db, case_id)


@router.get("/cases/{case_id}/training-consent")
def get_consent(case_id: int, me: Principal = Depends(person)) -> dict:
    with read() as db:
        own_case(db, me, case_id)
        return training.consent(db, case_id)


@router.put("/cases/{case_id}/training-consent", status_code=204)
def put_consent(case_id: int, body: ConsentIn, me: Principal = Depends(person)) -> None:
    with tx() as db:
        own_case(db, me, case_id, lock=True)
        training.set_consent(db, case_id, body.agreed)


@router.post("/ops/pipeline/training-answers")
def training_answers(body: ExcludedIn) -> dict:
    with read() as db:
        return training.export(db, set(body.excluded))
