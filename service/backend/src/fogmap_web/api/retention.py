"""서비스 전체 보관 기간. 운영자만."""
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from ..auth.policy import Principal, require
from ..db import read, tx
from ..modules.m01_accounts import retention

router = APIRouter()
operator = require("session", role="operator")
Days = Annotated[int, Field(ge=1, le=36500, strict=True)] | None


class RetentionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idea_text: Days = None
    env_card: Days = None
    shelf: Days = None


@router.get("/admin/retention")
def get_retention(_: Principal = Depends(operator)) -> dict[str, int | None]:
    with read() as db:
        return retention.values(db)


@router.put("/admin/retention")
def put_retention(body: RetentionIn, me: Principal = Depends(operator)) -> dict[str, int | None]:
    with tx() as db:
        return retention.save(db, body.model_dump(exclude_unset=True), me.user_id)
