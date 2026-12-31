"""운영 콘솔의 판 목록과 조작 (FR-090·092·094). 운영자만."""
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from ..auth import tour
from ..auth.policy import Principal, require
from ..db import read, tx
from ..db.connection import utc
from ..integrations import judge_client
from ..integrations.mlflow import Registry, RegistryDown
from ..modules.m15_release import console, engine, rolls, service
from ..modules.m18_training import models, retrain
from .errors import ApiError

router = APIRouter()
operator = require("session", role="operator")


class ReasonIn(BaseModel):
    reason: str | None = Field(None, max_length=1000)
    to_version_id: int | None = None  # 되돌리기만. 돌아갈 판. 없으면 직전 판


class RealignIn(BaseModel):
    serving: str | None = Field(None, max_length=100)  # 확인 창에서 본 지금 답하는 모델


class RegistryUnreachable(ApiError):
    status, code, message = 503, "registry_down", "학습 기록에 닿지 않아 맞추지 못했습니다. 잠시 뒤 다시 눌러 주세요."


@router.get("/ops/versions")
def versions(me: Principal = Depends(operator)) -> dict:
    with read() as db:
        found = console.versions(db)
    return tour.versions(found) if me.kind == "tour" else found


@router.get("/ops/rolls")
def roll_records(_: Principal = Depends(operator)) -> dict:
    """교체마다 잰 값과 이어서 잰 가용률(이슈 #662). 웹과 판정 모델을 한 줄로 세운다"""
    with read() as db:
        got = rolls.overview(db)
        judged, up = models.rolls(db), got["uptime"]
        if up:
            up["rolls"] += sum(utc(r["began_at"]) >= utc(up["since"]) for r in judged)
        both = [*got["rolls"], *judged]
        return {**got, "rolls": sorted(both, key=lambda r: (utc(r["began_at"]), r["key"]), reverse=True)[:rolls.SHOWN]}


@router.post("/ops/versions/{version_id}/{action}")
def act(version_id: int, action: Literal["promote", "stop", "rollback", "remeasure"], response: Response,
        body: ReasonIn | None = None, me: Principal = Depends(operator)) -> dict:
    reason = body.reason if body else None
    with tx() as db:
        is_engine = service.version(db, version_id)["kind"] == "engine"  # 엔진은 DB 만 바꾸면 끝이라 바로 바뀐다
        if action == "stop":
            response.status_code, result = service.stop(db, version_id, me.user_id, reason)
        elif action == "promote" and (run_no := retrain.run_of(db, version_id)) is not None:  # 웹의 자료로 배운 판은 배포 작업을 따로 부른다
            result = retrain.deploy(db, run_no, me.user_id, reason)
        elif action == "promote":
            result = (engine.promote if is_engine else retrain.promote)(db, version_id, me.user_id, reason)
        elif action == "rollback" and is_engine:
            result = engine.rollback(db, version_id, me.user_id, reason)
        elif action == "rollback":
            response.status_code, result = 202, models.back(db, version_id, body.to_version_id if body else None, me.user_id, reason)
        else:
            result = service.remeasure(db, version_id, me.user_id, reason)
    return result


@router.get("/ops/models")
def model_screens(me: Principal = Depends(operator)) -> dict:
    now = judge_client.health()  # DB 를 쥐지 않은 채 묻는다
    with tx() as db:
        service.ask_images(db)
    with read() as db:
        return models.overview(db, now)


@router.post("/ops/models/realign")
def realign(body: RealignIn | None = None, me: Principal = Depends(operator)) -> dict:
    """현행 판의 이름표를 지금 답하는 모델에 맞춘다."""
    try:
        with tx() as db:
            return models.realign(db, judge_client.health, Registry().set_champion, me.user_id, body.serving if body else None)
    except RegistryDown:
        raise RegistryUnreachable() from None
