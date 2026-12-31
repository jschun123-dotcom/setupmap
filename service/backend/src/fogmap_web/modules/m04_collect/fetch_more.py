"""연한 후보 더 가져오기 (M04, FR-052). 요청은 다시 열기(reopen) 사건 하나로 남고, 작업 루프가 이어 받는다.

범위안의 판은 올리지 않는다. 사건은 지금 고정된 범위안에 붙는다.
"""
from ...api.errors import Conflict
from ...db import Db
from ..m06_ledger import record

REASON = "더 가져오기 요청"
# 요청 뒤에 아직 열지도 막히지도 않은 것
WAITING = ("SELECT r.event_id, r.candidate_id, r.case_id, r.scope_id FROM research_event r WHERE r.event_kind = 'reopen' "
           "AND r.reason = %s AND NOT EXISTS (SELECT 1 FROM research_event e WHERE e.candidate_id = r.candidate_id "
           "AND e.event_id > r.event_id AND e.event_kind IN ('open','discard','blocked_robots','blocked_rate'))")


def request(db: Db, candidate_id: int, case_id: int) -> int:
    """작업 번호(사건 번호). 이미 기다리는 요청이 있으면 그 번호."""
    waiting = db.one(WAITING + " AND r.candidate_id = %s", REASON, candidate_id)
    if waiting:
        return waiting["event_id"]
    scope_id = db.scalar("SELECT scope_id FROM scope_plan WHERE case_id = %s AND status = 'fixed' "
                         "ORDER BY version_no DESC LIMIT 1", case_id)
    if scope_id is None:
        raise Conflict()
    return record.event(db, case_id, scope_id, "reopen", candidate_id=candidate_id, reason=REASON)


def waiting(db: Db, event_id: int | None = None) -> list[dict]:
    more = " AND r.event_id = %s" if event_id else ""
    return db.all(f"{WAITING}{more} ORDER BY r.event_id", REASON, *([event_id] if event_id else []))


def address(db: Db, candidate_id: int) -> str | None:
    return db.scalar("SELECT page_url FROM research_event WHERE candidate_id = %s AND page_url IS NOT NULL "
                     "AND event_kind IN ('collect','open') ORDER BY event_id LIMIT 1", candidate_id)
