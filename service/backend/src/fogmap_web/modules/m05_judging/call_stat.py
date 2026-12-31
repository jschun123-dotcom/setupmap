"""판정 모델을 부른 수 (M05, data-model X30, FR-096). 배포 뒤 감시(I-20)가 이 수로 되돌릴지 정한다.

창은 마지막 배포·되돌리기가 끝난 시각부터 judge.watch_window_s 초마다 나뉜다. 그래서 앞 판의 실패가 새 판에 섞이지 않는다.
"""
from datetime import datetime, timedelta, timezone

from ...db import Db, now
from ..m01_accounts import settings

DEFAULT_WINDOW_S = 300  # 설정이 비어도 세기는 한다(감시만 멈춤)
PROBE = "probe"  # 교체하는 동안 /health 를 물은 수. 사용자의 부름이 아니라 되돌릴지 정하는 셈에는 넣지 않는다
EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


def window_start(db: Db) -> datetime:
    size = int(settings.number(db, "judge.watch_window_s") or DEFAULT_WINDOW_S)
    # 배포 잠금 줄은 M15 의 것이라 읽기만 한다
    base = (db.one("SELECT last_finished_at FROM ops_lock WHERE lock_name = 'judge-deploy'") or {}).get("last_finished_at") or EPOCH
    passed = int((now() - base).total_seconds())
    return base + timedelta(seconds=max(passed, 0) // size * size)


def add(db: Db, kind: str, engine_version_id: int, *, attempts: int, attempt_failures: int, request_failed: bool,
        at: datetime | None = None) -> None:
    clash = "ON DUPLICATE KEY UPDATE" if db.kind == "mariadb" else \
        "ON CONFLICT (window_start, kind, engine_version_id) DO UPDATE SET"
    db.run("INSERT INTO judge_call_stat (window_start, kind, engine_version_id, attempts, attempt_failures, request_failures) "
           f"VALUES (%s, %s, %s, %s, %s, %s) {clash} attempts = attempts + %s, "
           "attempt_failures = attempt_failures + %s, request_failures = request_failures + %s",
           at or window_start(db), kind, engine_version_id, *(attempts, attempt_failures, int(request_failed)) * 2)


def probe(db: Db, engine_version_id: int, began_at: datetime, answered: bool, slow: bool = False) -> None:
    """교체 하나가 줄 하나. began_at: 그 교체가 시작한 때. 이 종류의 줄에서 request_failures 는 1초를 넘긴 수다(이슈 #662)"""
    add(db, PROBE, engine_version_id, attempts=1, attempt_failures=int(not answered), request_failed=slow, at=began_at)


def switching(db: Db, engine_version_id: int, began_at: datetime) -> None:
    """교체가 시작함. 빈 줄을 먼저 두어, 한 번도 확인하지 못한 교체가 앞 교체의 수를 물려받지 않게 한다"""
    add(db, PROBE, engine_version_id, attempts=0, attempt_failures=0, request_failed=False, at=began_at)


def probed(db: Db) -> list[dict]:
    """교체마다 확인한 수(version_id, began_at, total, failed, over_1s). 옛것부터"""
    return db.all("SELECT engine_version_id AS version_id, window_start AS began_at, attempts AS total, attempt_failures AS failed, request_failures AS over_1s "
                  "FROM judge_call_stat WHERE kind = %s ORDER BY window_start", PROBE)


def probes(db: Db, engine_version_id: int) -> dict | None:
    """이 판의 마지막 교체에서 확인한 수와 실패한 수. 확인한 적이 없으면 None"""
    row = db.one("SELECT attempts, attempt_failures FROM judge_call_stat WHERE kind = %s AND engine_version_id = %s "
                 "ORDER BY window_start DESC LIMIT 1", PROBE, engine_version_id)
    return {"count": row["attempts"], "failed": row["attempt_failures"]} if row and row["attempts"] else None
