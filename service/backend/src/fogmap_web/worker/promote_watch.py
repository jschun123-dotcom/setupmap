"""관문을 통과한 조사 엔진 판을 때가 되면 올린다 (결정 068, UC_08 기본흐름 5). 판정 모델은 CI 의 judge-release 가 올린다."""
import logging

from ..db import read, tx
from ..modules.m15_release import engine

IDLE_SECONDS = 5

log = logging.getLogger(__name__)


def run_once() -> bool:
    with read() as db:
        waiting = db.scalar("SELECT COUNT(*) FROM engine_version WHERE kind = 'engine' AND status = 'passed'")
    if not waiting:
        return False
    with tx() as db:
        done = engine.promote_due(db)
    if done:
        log.info("조사 엔진 판 %d 저절로 승격", done["engine_version_id"])
    return done is not None
