"""조사 엔진 새 판 등록. ci 토큰만(auth/policy.py guard)."""
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..db import read, tx
from ..modules.m15_release import engine

router = APIRouter()
Ratio = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] | None
Amount = Annotated[float, Field(ge=0, allow_inf_nan=False)] | None


class BaselineIn(BaseModel):
    general_acc: Ratio
    domain_acc: Ratio
    usage_cost: Amount


class BaseIn(BaselineIn):
    asks_per_case: Amount
    redirects_per_case: Amount


class DomainIn(BaseModel):
    domain: str = Field(min_length=1, max_length=100)
    acc: Ratio
    baseline_acc: Ratio
    base_acc: Ratio


class UnderstandingIn(BaseModel):
    task: str = Field(min_length=1, max_length=80)
    new: Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)] | None
    base: Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)] | None


class EngineReportIn(BaseModel):
    version_label: str = Field(min_length=1, max_length=50)
    base_version_id: int
    code_commit: str = Field(min_length=1, max_length=47)
    irreversible: bool = False
    general_acc: Ratio = None
    domain_acc: Ratio = None
    process_scores: str | None = Field(None, max_length=1000)
    usage_cost: Amount
    baseline_compared: bool
    baseline: BaselineIn
    base: BaseIn
    domains: list[DomainIn]
    asks_per_case: Amount
    redirects_per_case: Amount
    missed_ask_rate: Ratio = None
    understanding: list[UnderstandingIn] | None = Field(None, max_length=100)  # 없으면 못 잼(보류). 저장 칸(TEXT)에 넘치지 않을 만큼


@router.get("/ops/pipeline/engine-current")
def current() -> dict:
    with read() as db:
        return engine.current(db)


@router.post("/ops/pipeline/engine-report", status_code=201)
def report(body: EngineReportIn) -> dict:
    with tx() as db:
        return engine.report(db, body.model_dump())
