"""관제의 경보를 켜고 끄며 기록한다 (이슈 #675). 기록만 한다. 학습, 배포, 되돌리기는 시작하지 않는다."""
import logging

from ..db import tx
from ..modules.m15_release import watch

IDLE_SECONDS = 60

log = logging.getLogger(__name__)


def run_once() -> bool:
    with tx() as db:
        done = watch.step(db)
    for key, how in done:
        log.info("경보 %s: %s", "켜짐" if how == "on" else "꺼짐", key)
    return False
