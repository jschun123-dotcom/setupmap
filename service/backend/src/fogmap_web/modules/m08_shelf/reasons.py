"""사람이 고친 고른 이유 (M08, 결정 087). AI의 이유는 사건 기록에 그대로 두고, 고친 글만 따로 적는다."""
from ...api.errors import Conflict
from ...db import Db, now


def of_case(db: Db, case_id: int, user_id: int) -> dict[int, str]:
    """후보 → 이 사람이 고친 이유. 고치지 않은 후보는 없다."""
    return {r["candidate_id"]: r["reason"] for r in db.all(
        "SELECT r.candidate_id, r.reason FROM chosen_reason r JOIN candidate c ON c.candidate_id = r.candidate_id "
        "WHERE c.case_id = %s AND r.user_id = %s", case_id, user_id)}


def save(db: Db, case_id: int, candidate_id: int, user_id: int, reason: str | None) -> None:
    """None 이면 AI 초안으로 되돌린다. 부르는 쪽이 조사 건을 잠근 뒤 부른다."""
    if reason and db.scalar("SELECT COUNT(*) FROM case_anonymized WHERE case_id = %s", case_id):
        # 원문 지우기는 조사마다 한 번이라, 그 뒤에 적은 글은 지울 때가 오지 않는다
        raise Conflict("보관 기한이 지나 글을 지운 조사라 이유를 고칠 수 없습니다.")
    db.run("DELETE FROM chosen_reason WHERE candidate_id = %s AND user_id = %s", candidate_id, user_id)
    if reason:
        db.insert("chosen_reason", candidate_id=candidate_id, user_id=user_id, reason=reason, edited_at=now())
