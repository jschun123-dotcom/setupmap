"""조직 서가 겹쳐 보기 (UC_07). 그 조직의 구성원과 관리자."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from ..auth import tour
from ..auth.policy import Principal, current_principal, org_role
from ..db import read, tx
from ..modules.m02_cases import service as cases
from ..modules.m13_overlay import service

router = APIRouter()


class GapIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)  # 자리를 여러 개 보내면 422
    slot_id: int


class ReuseIn(GapIn):
    candidate_id: int
    case_id: int  # 가져갈 내 조사


@router.get("/orgs/{org_id}/overlay")
def overlay(org_id: int, me: Principal = Depends(current_principal)) -> dict:
    if me.kind == "tour":
        with read() as db:
            org_role(db, me, org_id)
            found = service.overlay(db, org_id, me.user_id, log=False)
        return {**found, "targets": tour.only_examples(found["targets"], "case_id")}
    with tx() as db:  # 열람 기록을 함께 적는다
        org_role(db, me, org_id)
        return service.overlay(db, org_id, me.user_id)


@router.post("/orgs/{org_id}/gaps", status_code=201)
def ask_gap(org_id: int, body: GapIn, me: Principal = Depends(current_principal)) -> dict:
    with read() as db:
        org_role(db, me, org_id)
    case_id = service.ask_gap(org_id, me.user_id, body.slot_id)
    with read() as db:
        return cases.detail(db, cases.mine(db, case_id, me.user_id))


@router.post("/orgs/{org_id}/reuse", status_code=201)
def reuse(org_id: int, body: ReuseIn, me: Principal = Depends(current_principal)) -> dict:
    with tx() as db:
        org_role(db, me, org_id)
        return service.reuse(db, org_id, me.user_id, body.slot_id, body.candidate_id, body.case_id)
