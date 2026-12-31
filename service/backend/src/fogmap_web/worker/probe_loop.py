"""판정 모델을 교체하는 동안 답이 끊기지 않는지 물어 센다 (이슈 #637). '롤백과 Pod 상태' 화면의 '확인 n번, 실패 n'이 이 수다."""
import time

from ..db import read, tx
from ..integrations import judge_client
from ..modules.m05_judging import call_stat
from ..modules.m18_training import models

IDLE_SECONDS = 2
EVERY_SECONDS = 1
SLOW = 1.0  # scripts/roll_probe.sh 와 같다


def run_once() -> bool:
    with read() as db:
        now = models.deploying(db)
    if now is None:
        return False
    version_id, began_at = now
    asked = time.monotonic()
    answered = judge_client.health() is not None
    slow = time.monotonic() - asked > SLOW
    with tx() as db:
        call_stat.probe(db, version_id, began_at, answered, slow)
    time.sleep(EVERY_SECONDS)
    return True
