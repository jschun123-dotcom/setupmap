"""표본 확인 (M08, FR-042). 시스템이 고른 몇 개만 사람이 맞는지 본다. 크기를 정하지 않았으면 표본이 없다."""
import hashlib
from typing import Literal

from ...api.errors import Conflict
from ...db import Db
from ..m01_accounts import settings
from ..m06_ledger import interventions


def size(db: Db) -> int | None:
    value = settings.number(db, "shelf.sample_size")
    return None if value is None else int(value)


def picked(db: Db, case_id: int) -> set[int]:
    """고르거나 떨어뜨린 후보 가운데 표본. 번호를 섞어 뽑아 순서에 치우치지 않고, 몇 번을 열어도 같다."""
    limit = size(db)
    if limit is None:
        return set()
    decided = [r["candidate_id"] for r in db.all(
        "SELECT DISTINCT candidate_id FROM research_event WHERE case_id = %s AND candidate_id IS NOT NULL "
        "AND event_kind IN ('select','not_select','discard')", case_id)]
    return set(sorted(decided, key=lambda n: hashlib.sha256(f"{case_id}:{n}".encode()).digest())[:limit])


def answers(db: Db, case_id: int) -> dict[int, str]:
    """후보 → 마지막 답."""
    return {r["candidate_id"]: r["answer"] for r in db.all(
        "SELECT candidate_id, answer FROM human_intervention WHERE case_id = %s AND kind = 'sample_check' "
        "ORDER BY occurred_at, hi_id", case_id)}


def answer(db: Db, case_id: int, candidate_id: int, said: Literal["correct", "incorrect"]) -> None:
    """부르는 쪽이 조사 건을 잠근 뒤 부른다. 같은 답을 다시 보내면 적지 않고, 바꾼 답은 한 줄 더한다."""
    if size(db) is None:
        raise Conflict("자료 없음 - 확인 필요. 표본 크기를 아직 정하지 않았습니다.")
    if candidate_id not in picked(db, case_id):
        raise Conflict("표본으로 고른 후보가 아닙니다.")
    if answers(db, case_id).get(candidate_id) != said:
        interventions.record(db, case_id, "sample_check", candidate_id=candidate_id, answer=said)
