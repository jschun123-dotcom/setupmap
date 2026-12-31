"""운영 콘솔의 릴리스 기록·알림·지표·판정 모델의 답 분포 (FR-093·096·117, 결정 121). 운영자만."""
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from ..auth import tour
from ..auth.policy import Principal, require
from ..db import Db, read, tx
from ..integrations import cgroup, judge_client
from ..modules.m05_judging import drift, second
from ..modules.m15_release import console, metrics, prom, service, state, watch
from ..modules.m18_training import practice
from .errors import Conflict

router = APIRouter()
operator = require("session", role="operator")


@router.get("/ops/releases")
def releases(me: Principal = Depends(operator)) -> list[dict]:
    with read() as db:
        rows = console.releases(db)
    return tour.only_examples(rows, "engine_version_id") if me.kind == "tour" else rows


@router.get("/ops/notifications")
def notifications(_: Principal = Depends(operator)) -> list[dict]:
    with read() as db:
        return console.notifications(db)


@router.get("/ops/metrics")
def get_metrics(_: Principal = Depends(operator)) -> dict:
    with read() as db:
        return metrics.metrics(db)


@router.get("/ops/state")
def service_state(_: Principal = Depends(operator)) -> dict:
    """서비스 상태(이슈 #674). 여기서는 '보는 중'이라고만 적고, 쿠버네티스는 worker 가 읽어 남긴 것을 보인다"""
    use = cgroup.usage()  # 잠깐 기다릴 수 있어 DB 를 쥐기 전에 잰다
    with tx() as db:
        state.watch(db)
        state.measure(db, "api", use)
    with read() as db:
        return state.look(db)


@router.get("/ops/judge-answers")
def judge_answers(_: Principal = Depends(operator)) -> list[dict]:
    with read() as db:
        return second.answer_rates(db)


@router.get("/ops/drift")
def get_drift(_: Principal = Depends(operator)) -> dict:
    with read() as db:
        return _drift(db)


def _drift(db: Db) -> dict:
    return drift.look(db) | {"watch": watch.look(db), "practice": drift.practice(db)}


class PracticeIn(BaseModel):
    kind: Literal["calm", "leaning"]


SWITCHED = "그 사이 판정 모델이 바뀌어 시험을 멈췄습니다. 두 모델의 답을 섞지 않으려고 이번 답은 세지 않았습니다. 다시 눌러 주세요."
SWITCHING = "판정 모델을 바꾸는 중이라 보내지 않았습니다. 배포나 되돌리기가 끝난 뒤 다시 눌러 주세요."


@router.post("/ops/drift/practice")
def send_practice(body: PracticeIn, me: Principal = Depends(operator)) -> dict:
    """시험용 요청을 진짜 판정 모델에 보낸다. 실제 요청의 수에는 더하지 않고, 누가 언제 보냈는지 남긴다.
    한 모델의 답만 센다. 묻는 사이 모델이 바뀌면 멈추고 아무것도 적지 않는다: 답에 적힌 모델의 판과, 묻기 앞뒤의 교체 기록을 함께 본다(모델 파일이 같은 교체는 답만으로 모른다)."""
    with read() as db:
        asks, before = practice.pick(db, body.kind), service.steady(db)
        if before is None:
            raise Conflict(SWITCHING)
        model = before[0] and drift.model_of(db, before[0])
    said = []
    for purpose, candidates in asks:  # DB 를 쥐지 않은 채
        order, by = judge_client.rank_by(purpose, candidates, kind="practice")
        if by != model:
            raise Conflict(SWITCHED)
        said += [float(o["confidence"]) for o in order]
    with tx() as db:
        service.hold_lock(db)  # 배포와 되돌리기는 이 줄을 먼저 잡는다. 확인하고 적는 사이에 시작되지 못한다
        if service.steady(db) != before:
            raise Conflict(SWITCHED)
        drift.add_practice(db, before[0], body.kind, me.user_id, len(asks), said)
        watch.step(db)
        return _drift(db)


@router.get("/ops/metrics/text", response_class=PlainTextResponse)
def metrics_text(_: Principal = Depends(operator)) -> PlainTextResponse:
    """기계가 읽는 것과 같은 글. 방 안의 기계는 로그인 없이 /metrics(9102) 로 읽는다"""
    with read() as db:
        return PlainTextResponse(prom.text(db), media_type=prom.TYPE)
