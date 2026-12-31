"""조사 건을 하나 잡아 한 단계를 한다 (research R-11). 조사와 추가 조사 루프가 함께 쓴다.

    claim.work("researching", plan)     plan(db, case, scope) → (바깥일 gather(), 적기 write(db, got))

- MariaDB: 범위안 줄을 SKIP LOCKED 로 쥔 채 한 단계를 끝낸다. 작업자 둘이 같은 건을 잡지 않고, 중간에 죽으면 잠금이 풀려
  다른 작업자가 그 단계부터 잇는다. 조사 건 줄은 쥐지 않아 그동안에도 화면의 조작이 막히지 않는다.
- SQLite(시험·개발): 쓰기 잠금이 하나뿐이라 바깥일을 하는 동안에는 쥐지 않는다. 작업자 하나로만 쓴다.
"""
import logging
import time
from collections.abc import Callable

from ..db import Db, read, tx
from ..db.connection import current
from ..integrations.sources import Stopped

RETRY_SECONDS = 60  # 실패한 건을 다시 잡기까지. 그동안 다른 건이 먼저 간다
Step = tuple[Callable[[], object], Callable[[Db, object], None]]
_later: dict[tuple, float] = {}
log = logging.getLogger(__name__)

# 시연 자료에 처음부터 '조사 중'으로 든 두 범위안(seed/0004_demo.sql). 화면 예시라 실제로 조사하지 않는다.
# 사람이 시연 건에 볼 곳을 더하거나 확인 대기인 범위안을 확정한 것은 여느 건처럼 이어서 돈다
DEMO_RUNNING = (900000002, 900000018)
# 승인과 범위 확정이 모두 끝난 건만(G4·G1). 여기서 빠지면 수집은 한 번도 일어나지 않는다
READY = ("SELECT c.case_id, g.scope_id FROM research_case c JOIN v_gate_g1_live g ON g.case_id = c.case_id "
         f"WHERE c.status = %s AND g.scope_id NOT IN {DEMO_RUNNING} AND g.is_open = TRUE AND NOT EXISTS (SELECT 1 FROM approval_request a "
         "WHERE a.case_id = c.case_id AND a.status = 'pending') ORDER BY c.case_id")


def work(status: str, plan: Callable[[Db, dict, dict], Step]) -> bool:
    """한 단계를 했으면(실패해도) 참. 할 건이 없으면 거짓."""
    with read() as db:
        ready = db.all(READY, status)
    return any(attempt(("case", row["case_id"]), "SELECT scope_id FROM scope_plan WHERE scope_id = %s AND status = 'fixed'",
                       row["scope_id"], lambda db, row=row: _still(db, status, row), plan) for row in ready)


def attempt(key: tuple, lock_sql: str, lock_id: int, still: Callable[[Db], tuple | None], plan: Callable[..., Step]) -> bool:
    """줄 하나를 쥐고 한 단계를 한다. 남이 쥐고 있거나 할 일이 없어졌으면 거짓. 실패한 것은 잠시 미룬다."""
    if _later.get(key, 0) > time.monotonic():
        return False
    try:
        done = _one(lock_sql, lock_id, still, plan)
        _later.pop(key, None)
        return done
    except Stopped:
        return True
    except Exception as e:  # 한 건의 문제로 다른 건까지 멈추지 않는다
        log.exception("%s %d 한 단계 실패(%s), %d초 뒤 다시", *key, type(e).__name__, RETRY_SECONDS)
        _later[key] = time.monotonic() + RETRY_SECONDS
        return True


def _one(lock_sql: str, lock_id: int, still: Callable[[Db], tuple | None], plan: Callable[..., Step]) -> bool:
    if current().kind == "mariadb":
        with tx() as db:
            if db.one(lock_sql + " FOR UPDATE SKIP LOCKED", lock_id) is None or (found := still(db)) is None:
                return False
            gather, write = plan(db, *found)
            write(db, gather())
        return True
    with read() as db:
        found = still(db)
        if found is None:
            return False
        gather, write = plan(db, *found)
    got = gather()
    with tx() as db:
        if still(db):
            write(db, got)
    return True


def _still(db: Db, status: str, row: dict) -> tuple[dict, dict] | None:
    """쥔 뒤에 다시 본다. 그 사이 다른 작업자가 단계를 끝냈을 수 있다."""
    if not any(r["scope_id"] == row["scope_id"] for r in db.all(READY, status)):
        return None
    return (db.one("SELECT * FROM research_case WHERE case_id = %s", row["case_id"]),
            db.one("SELECT * FROM scope_plan WHERE scope_id = %s", row["scope_id"]))
