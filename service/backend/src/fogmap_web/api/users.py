"""계정 목록과 발급 (FR-001·008). 운영자만. 원본 이름을 읽는 세 기능 가운데 하나(R-16)."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..auth.policy import Principal, require
from ..db import read, tx
from ..modules.m01_accounts import users

router = APIRouter()
operator = require("session", role="operator")


class UserIn(BaseModel):
    login_id: str = Field(max_length=200)
    display_name: str = Field(max_length=200)
    user_role: Literal["user", "operator"]


@router.get("/admin/users")
def list_users(_: Principal = Depends(operator)) -> list[dict]:
    with read() as db:
        return users.everyone(db)


@router.post("/admin/users", status_code=201)
def create_user(body: UserIn, me: Principal = Depends(operator)) -> dict:
    with tx() as db:
        user_id, password = users.create(db, body.login_id, body.display_name, body.user_role, me.user_id)
    return {"user_id": user_id, "login_id": users.clean_login_id(body.login_id), "temp_password": password}
