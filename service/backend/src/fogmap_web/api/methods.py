"""단계마다 방법론 고르기 (결정 067·083, 점검표 19번)."""
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from ..auth.policy import Principal, own_case, require
from ..db import read, tx
from ..modules.m09_concepts import method_catalog as cat
from ..modules.m09_concepts import method_fit

router = APIRouter()
person = require("session")
Level = Annotated[int, Field(ge=1, le=4)]


class ConditionsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    people: cat.People | None = None
    period: cat.Period | None = None
    familiarity: cat.Familiarity | None = None
    ai_share: cat.AiShare | None = None
    risk: cat.Risk | None = None
    outside: cat.Outside | None = None
    money: method_fit.YesNo | None = None
    users: method_fit.YesNo | None = None
    ask: method_fit.YesNo | None = None
    complex: method_fit.Complex | None = None
    size: method_fit.Size | None = None
    hardware: method_fit.YesNo | None = None
    data: method_fit.YesNo | None = None
    existing: method_fit.YesNo | None = None
    question: method_fit.Question | None = None
    measure: method_fit.YesNo | None = None


Key = Annotated[str, Field(min_length=1, max_length=40)]


class MethodsIn(BaseModel):
    """단계마다 고른 방법. null 이면 추천으로 되돌린다."""
    model_config = ConfigDict(extra="forbid")
    plan: Key | None = None
    design: Key | None = None
    run: Key | None = None
    study: Key | None = None


class ChoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conditions: ConditionsIn | None = None
    spec_level: Level | None = None
    verify_level: Level | None = None
    methods: MethodsIn | None = None


@router.get("/cases/{case_id}/methods")
def get_methods(case_id: int, me: Principal = Depends(person)) -> dict:
    with read() as db:
        own_case(db, me, case_id)
        return method_fit.view(db, case_id)


@router.put("/cases/{case_id}/methods")
def put_methods(case_id: int, body: ChoiceIn, me: Principal = Depends(person)) -> dict:
    # 보내지 않은 칸은 그대로 두고, null 로 보낸 무게와 방법은 추천으로 되돌린다
    levels = body.model_dump(exclude_unset=True, exclude={"conditions", "methods"})
    conditions = body.conditions.model_dump(exclude_none=True) if body.conditions else {}
    methods = body.methods.model_dump(exclude_unset=True) if body.methods else {}
    with tx() as db:
        own_case(db, me, case_id, lock=True)
        return method_fit.change(db, case_id, conditions, levels, methods)
