"""조직·구성원(운영자), 정책·열람 요청(그 조직의 관리자와 구성원)."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints

from ..auth.policy import Principal, current_principal, org_role, require
from ..db import read, tx
from ..modules.m01_accounts import org_policy, orgs

router = APIRouter()
operator = require("session", role="operator")


class OrgIn(BaseModel):
    org_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class MemberIn(BaseModel):
    user_id: int
    member_role: orgs.MemberRole


class PolicyIn(BaseModel):
    viewer_scope: Literal["org", "self"]
    retention_days: int | None = Field(None, ge=1, le=36500)


class AskIn(BaseModel):
    owner_id: int


class DecisionIn(BaseModel):
    decision: org_policy.Decision


@router.get("/admin/orgs")
def list_orgs(_: Principal = Depends(operator)) -> list[dict]:
    with read() as db:
        return orgs.everyone(db)


@router.post("/admin/orgs", status_code=201)
def create_org(body: OrgIn, me: Principal = Depends(operator)) -> dict:
    with tx() as db:
        return orgs.create(db, body.org_name, me.user_id)


@router.put("/admin/orgs/{org_id}/members")
def set_member(org_id: int, body: MemberIn, me: Principal = Depends(operator)) -> dict:
    with tx() as db:
        return orgs.set_member(db, org_id, body.user_id, body.member_role, me.user_id)


@router.get("/orgs/{org_id}/policies")
def policies(org_id: int, me: Principal = Depends(current_principal)) -> list[dict]:
    with read() as db:
        org_role(db, me, org_id, admin=True)
        return org_policy.current(db, org_id)


@router.put("/orgs/{org_id}/policies/{target_kind}")
def set_policy(org_id: int, target_kind: org_policy.Target, body: PolicyIn, me: Principal = Depends(current_principal)) -> dict:
    with tx() as db:
        org_role(db, me, org_id, admin=True)
        return org_policy.save(db, org_id, target_kind, body.viewer_scope, body.retention_days, me.user_id)


@router.get("/orgs/{org_id}/policies/history")
def policy_history(org_id: int, me: Principal = Depends(current_principal)) -> list[dict]:
    with read() as db:
        org_role(db, me, org_id, admin=True)
        return org_policy.history(db, org_id)


@router.get("/orgs/{org_id}/access-requests")
def access_requests(org_id: int, me: Principal = Depends(current_principal)) -> list[dict]:
    with read() as db:
        org_role(db, me, org_id, admin=True)
        return org_policy.requests(db, org_id, me.user_id)


@router.get("/orgs/{org_id}/access-requests/mine")
def my_shelf_requests(org_id: int, me: Principal = Depends(current_principal)) -> list[dict]:
    with read() as db:
        org_role(db, me, org_id)
        return org_policy.requests(db, org_id, me.user_id, mine=True)


@router.post("/orgs/{org_id}/access-requests", status_code=201)
def ask_access(org_id: int, body: AskIn, me: Principal = Depends(current_principal)) -> dict:
    with tx() as db:
        org_role(db, me, org_id)
        return org_policy.ask(db, org_id, me.user_id, body.owner_id)


@router.post("/orgs/{org_id}/access-requests/{request_id}")
def decide_access(org_id: int, request_id: int, body: DecisionIn, me: Principal = Depends(current_principal)) -> dict:
    with tx() as db:
        admin = org_role(db, me, org_id) == "admin"
        return org_policy.decide(db, org_id, request_id, body.decision, me.user_id, admin=admin)
