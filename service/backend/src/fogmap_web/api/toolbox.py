"""쓰던 AI 안의 도구가 부르는 자리 (결정 069, #295). 읽을 순서와 지도 링크. 조사 건을 만들지 않고, 받은 구상 글을 적어 두지 않는다."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..auth.policy import Principal, require
from ..db import read, tx
from ..integrations import judge_client
from ..modules.m01_accounts import devices
from ..modules.m13_overlay import shared_map

router = APIRouter()
machine = require("agent")
asker = require("agent", "device")
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
# 지도 안의 스크립트는 돌되, 우리 사이트의 쿠키와 저장소에 닿지 못하고 바깥으로 아무것도 보내지 못한다
SEALED = {"Content-Security-Policy": "sandbox allow-scripts; default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'",
          "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex", "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}


class CandidateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Line
    kind: Literal["dataset", "package", "model", "method"] | None = None  # 모르면 비움. 0.4.0 까지의 도구는 이름만 보낸다


class RankIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purpose: Line
    candidates: Annotated[list[CandidateIn], Field(min_length=1, max_length=200)]


class MapIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: Annotated[list[dict], Field(min_length=1, max_length=5000)]


@router.post("/agent/rank")
def rank(body: RankIn, me: Principal = Depends(asker)) -> dict:
    if me.kind == "device":
        with tx() as db:
            devices.use(db, me.token_id)
    # 종류가 없으면 비운 채 넘긴다. 판정 모델은 종류로 쓴 기록을 찾아서(judge/app/model.py), 지어 보내면 엉뚱한 기록을 본다
    order = judge_client.rank(body.purpose, [c.model_dump(exclude_none=True) for c in body.candidates])
    return {"order": [{"index": o["index"], "confidence": o["confidence"]} for o in order]}


@router.post("/agent/maps", status_code=201)
def share(body: MapIn, me: Principal = Depends(machine)) -> dict:
    page = shared_map.draw(body.events)
    with tx() as db:
        return shared_map.add(db, me.user_id, page)


@router.delete("/agent/maps/{map_id}", status_code=204)
def unshare(map_id: int, me: Principal = Depends(machine)) -> None:
    with tx() as db:
        shared_map.remove(db, me.user_id, map_id)


@router.get("/maps/{key}")
def shared(key: Annotated[str, StringConstraints(max_length=100)]) -> Response:
    with read() as db:
        return Response(shared_map.page(db, key), media_type="text/html", headers=SEALED)
