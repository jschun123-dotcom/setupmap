"""관리자 기록 (M01, FR-006). 더하는 함수 하나뿐이고 고치거나 지우는 길은 없다.

조작과 같은 트랜잭션에서 부른다. 그래야 조작만 되고 기록이 없는 일이 생기지 않는다.
비밀번호·토큰 원문은 before·after 에 넣지 않는다.
"""
from ...db import Db, now

MAX_VALUE = 1000


def record(db: Db, actor_user_id: int | None, action_kind: str, target_kind: str, target_id: int | str,
           before: object = None, after: object = None) -> int:
    """actor 가 None 인 것은 시스템 작업(anonymize)뿐이고, DB 의 제약도 그렇게 막는다."""
    audit_id = db.next_id("admin_audit")
    db.insert("admin_audit", audit_id=audit_id, actor_user_id=actor_user_id, action_kind=action_kind,
              target_kind=target_kind, target_id=str(target_id), before_value=_text(before),
              after_value=_text(after), acted_at=now())
    return audit_id


def _text(value: object) -> str | None:
    return None if value is None else str(value)[:MAX_VALUE]
