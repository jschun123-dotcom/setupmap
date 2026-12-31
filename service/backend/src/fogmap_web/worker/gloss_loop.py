"""조사가 끝난 뒤 뒤에서 영어 이름의 우리말 풀이를 채운다 (M08, 사람 요청 2026-12-23). 한 번에 한 묶음(열 개)만 한다.

서가는 이미 열려 있어 기다리는 사람이 없다. 함께 쓰는 언어 모델에 무리가 가지 않게 한 묶음마다 쉬고,
고르거나 읽은 것이 아닌 나머지는 조사가 하나라도 돌고 있으면 미룬다. 모델에 닿지 않으면 한참 뒤에 다시 한다.
"""
import logging
import time

from ..db import now, read, tx
from ..integrations import llm
from ..modules.m06_ledger import usage
from ..modules.m08_shelf import gloss
from ..modules.m08_shelf import read as shelf
from . import claim

IDLE_SECONDS = 5  # 묶음 사이에도 이만큼 쉰다
AGAIN_SECONDS = 300  # 닿지 않거나 저장하지 못한 뒤
log = logging.getLogger(__name__)
_state = {"not_before": 0.0}
_full: set[int] = set()  # 다 채운 묶음 판. 다시 세지 않는다

DUE = ("SELECT c.case_id, MAX(b.bundle_id) AS bundle_id FROM research_case c JOIN research_bundle b ON b.case_id = c.case_id "
       "WHERE c.status IN ('shelf','selected','setup') AND b.created_at > %s AND c.case_id NOT BETWEEN 900000001 AND 909999999 "
       "GROUP BY c.case_id ORDER BY MAX(b.bundle_id)")  # 시연 자료는 빼고, 먼저 끝난 조사부터


def run_once() -> bool:
    """언제나 거짓. 한 묶음을 했어도 바로 다시 부르지 않게 한다."""
    if time.monotonic() < _state["not_before"]:
        return False
    if found := _next():
        case_id, batch = found
        with llm.meter() as used:
            try:
                fine = gloss.make(batch)
            except llm.LlmError as e:
                log.warning("우리말 풀이를 %d초 뒤 다시 함(%s)", AGAIN_SECONDS, type(e).__name__)
                fine = False
        if not fine:
            _state["not_before"] = time.monotonic() + AGAIN_SECONDS
        if used:
            with tx() as db:
                usage.add(db, case_id, used)
    return False


def _next() -> tuple[int, list[dict]] | None:
    """(조사 건, 묶음). 어느 조사든 고르거나 읽은 것이 나머지보다 먼저다."""
    later = None
    with read() as db:
        for row in db.all(DUE, now() - gloss.FRESH):
            n = row["case_id"]
            if row["bundle_id"] in _full or gloss.spent(db, n):
                continue
            left = gloss.of_case(db, n)[1]
            if not left:
                _full.add(row["bundle_id"])
                continue
            asks, first = gloss.in_turn(shelf.items(db, n), left)
            if first:
                return n, gloss.batches(asks)[0]
            later = later or (n, gloss.batches(asks)[0])
        if later and any(db.all(claim.READY, status) for status in ("researching", "extra_researching")):
            return None
    return later
