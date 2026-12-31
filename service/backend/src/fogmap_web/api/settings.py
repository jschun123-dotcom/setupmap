"""운영자가 정하는 값. 받는 꼴과 주는 꼴이 같다: {키: 값 또는 null}."""
from fastapi import APIRouter, Depends

from ..auth.policy import Principal, require
from ..db import read, tx
from ..modules.m01_accounts import settings

router = APIRouter()
operator = require("session", role="operator")


@router.get("/admin/settings")
def get_settings(_: Principal = Depends(operator)) -> dict[str, str | None]:
    with read() as db:
        return settings.all_values(db)


@router.put("/admin/settings")
def put_settings(body: dict[str, str | None], me: Principal = Depends(operator)) -> dict[str, str | None]:
    with tx() as db:
        return settings.save(db, body, me.user_id)
