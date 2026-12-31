"""기기 토큰 (이슈 #607). 발급은 로그인 없이, 보기와 폐기는 운영자만."""
from fastapi import APIRouter, Depends, Request

from ..auth.policy import Principal, require
from ..db import read, tx
from ..modules.m01_accounts import devices

router = APIRouter()
operator = require("session", role="operator")


@router.post("/agent/devices", status_code=201)
def issue(request: Request) -> dict:
    with tx() as db:
        return devices.issue(db, devices.address_of(request.headers.get("x-forwarded-for")))


@router.get("/ops/devices")
def seen(_: Principal = Depends(operator)) -> dict:
    with read() as db:
        return devices.seen(db)


@router.delete("/ops/devices/{device_id}", status_code=204)
def revoke(device_id: int, me: Principal = Depends(operator)) -> None:
    with tx() as db:
        devices.revoke(db, device_id, me.user_id)
