"""개념 카드 (UC_04)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..auth.policy import Principal, own_case, owned, require
from ..db import read, tx
from ..modules.m09_concepts import service
from ..modules.m09_concepts.generate import Level

router = APIRouter()
person = require("session")


class AttemptIn(BaseModel):
    chosen: str = Field(min_length=1, max_length=100)


class LevelIn(BaseModel):
    level: Level


@router.get("/cases/{case_id}/concepts")
def list_concepts(case_id: int, me: Principal = Depends(person)) -> list[dict]:
    with read() as db:
        own_case(db, me, case_id)
        return service.cards(db, case_id, me.user_id)


@router.get("/concepts/{concept_id}")
def get_concept(concept_id: int, me: Principal = Depends(person)) -> dict:
    with read() as db:
        owned(db, me, "concept", concept_id)
        return service.card(db, concept_id, me.user_id)


@router.post("/concepts/{concept_id}/attempts")
def attempt(concept_id: int, body: AttemptIn, me: Principal = Depends(person)) -> dict:
    with tx() as db:
        owned(db, me, "concept", concept_id)
        return service.attempt(db, concept_id, me.user_id, body.chosen)


@router.put("/concepts/{concept_id}/level", status_code=204)
def choose_level(concept_id: int, body: LevelIn, me: Principal = Depends(person)) -> None:
    with tx() as db:
        owned(db, me, "concept", concept_id)
        service.choose_level(db, concept_id, me.user_id, body.level)
