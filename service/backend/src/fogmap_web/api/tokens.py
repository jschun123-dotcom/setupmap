"""내 토큰. ci 종류는 운영자만."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..auth.policy import Principal, current_principal
from ..db import read, tx
from ..modules.m01_accounts import tokens

router = APIRouter()


class TokenIn(BaseModel):
    label: str = Field(min_length=1, max_length=100, pattern=r"\S")
    kind: Literal["agent", "ci"]


@router.get("/agent/tokens")
def list_tokens(me: Principal = Depends(current_principal)) -> list[dict]:
    with read() as db:
        return tokens.list_mine(db, me.user_id)


@router.post("/agent/tokens", status_code=201)
def issue(body: TokenIn, me: Principal = Depends(current_principal)) -> dict:
    with tx() as db:
        return tokens.issue(db, me.user_id, me.role, body.kind, body.label.strip())


@router.delete("/agent/tokens/{token_id}", status_code=204)
def revoke(token_id: int, me: Principal = Depends(current_principal)) -> None:
    with tx() as db:
        tokens.revoke(db, me.user_id, token_id)
