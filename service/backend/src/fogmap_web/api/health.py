"""서비스 상태와 판정 확인 (FR-105·112)."""
import logging
from datetime import datetime
from pathlib import Path

import anyio
import anyio.to_thread
from fastapi import APIRouter, Response

from .. import settings
from ..db import read
from ..integrations import judge_client
from ..modules.m01_accounts import settings as service_settings
from ..modules.m15_release import service as release

log = logging.getLogger(__name__)
router = APIRouter()
public = APIRouter()  # 로그인 없이 열리는 상태 확인. main.py 가 guard 밖에 꽂는다
_threads = anyio.CapacityLimiter(2)  # DB 를 읽는 상태 확인만 쓰는 스레드. 다른 요청이 몰려도 줄을 서지 않는다


@public.get("/health")
async def health(response: Response) -> dict:
    return await anyio.to_thread.run_sync(_health, response, limiter=_threads)


def _health(response: Response) -> dict:
    """DB·판정 모델·작업 루프. 하나라도 닿지 않으면 503. 현행 판정 판이 아직 없거나 첫 판을 배포하는 중이면 200."""
    s = settings.load()
    info = settings.build_info()
    if not (s.db_host or s.db_sqlite):
        return info  # DB 를 붙이기 전의 판(R1 1단계). 짧은 응답 그대로
    body = {**info, "db": "ok", "engine": {}, "crawl": {"ready": False},
            "judge": {"status": "none", "model_version": None, "data_hash": None},
            "worker": _worker(s.worker_beat_path)}
    try:
        with read() as db:
            label = db.scalar("SELECT ev.version_label FROM champion c JOIN engine_version ev "
                              "ON ev.engine_version_id = c.engine_version_id WHERE c.kind = 'engine'")
            body["crawl"] = {"ready": service_settings.number(db, "crawl.min_interval_ms") is not None}
            champion = release.champion_id(db, "judge_model")
            state, lock = release.lock_state(db)
    except Exception as e:  # 닿지 않음, 표가 아직 없음. 문구에 접속 정보가 들 수 있어 종류만 남긴다
        log.warning("상태 확인에서 DB 를 읽지 못함(%s)", type(e).__name__)
        response.status_code = 503
        return {**body, "status": "down", "db": "down", "judge": {**body["judge"], "status": "down"}}
    if label:
        body["engine"] = {"version_label": label}
    if champion is None:
        return body
    first = state == "held" and lock["version_id"] == champion and lock["prev_version_id"] is None
    now = judge_client.health()
    if now:
        body["judge"] = {"status": "ok", "model_version": now.get("model_version"), "data_hash": now.get("data_hash")}
    if first:  # 마칠 때까지는 파드가 떠도 배포 중이다
        body["judge"]["status"] = "starting"
    elif not now:
        response.status_code = 503
        body |= {"status": "down", "judge": {**body["judge"], "status": "down"}}
    return body


def _worker(path: str) -> dict:
    try:
        beat = Path(path).read_text().strip()
        datetime.fromisoformat(beat)
    except (OSError, ValueError):
        return {}
    return {"last_beat": beat}


@router.get("/judge/check")
def judge_check() -> dict:
    return judge_client.check()
