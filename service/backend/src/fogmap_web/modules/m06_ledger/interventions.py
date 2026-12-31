"""사람에게 묻고 확인받은 일의 기록 (M06, FR-022). 더하기만 한다."""
from typing import Literal

from ...db import Db, now

Kind = Literal["scope_confirm", "scope_skip", "low_conf_question", "sample_check"]
Answer = Literal["use", "irrelevant", "unknown", "correct", "incorrect"]


def record(db: Db, case_id: int, kind: Kind, *, candidate_id: int | None = None, answer: Answer | None = None,
           reason: str | None = None) -> int:
    """건너뜀(scope_skip)은 이유가, 후보 질문과 표본 확인은 후보 번호가 꼭 있어야 한다."""
    if kind == "scope_skip" and not (reason or "").strip():
        raise ValueError("건너뜀에는 이유가 있어야 함")
    if kind in ("low_conf_question", "sample_check") and candidate_id is None:
        raise ValueError("어느 후보에 대한 답인지 있어야 함")
    hi_id = db.next_id("human_intervention")
    db.insert("human_intervention", hi_id=hi_id, case_id=case_id, kind=kind, candidate_id=candidate_id,
              answer=answer, reason=reason, occurred_at=now())
    return hi_id
