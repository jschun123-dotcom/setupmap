"""판정을 적는 유일한 자리 (M05, FR-019·030). 앞 판정은 고치지 않고 더한다."""
from typing import Literal

from ...db import Db, now

JudgeKind = Literal["judge_model", "llm", "human"]
Label = Literal["use", "irrelevant", "unknown"]


def add(db: Db, candidate_id: int, judge_kind: JudgeKind, label: Label, confidence: float | None = None,
        engine_version_id: int | None = None) -> int:
    """사람이 아닌 판정에는 그때 쓴 판이 있어야 한다."""
    if judge_kind != "human" and engine_version_id is None:
        raise ValueError("어느 판의 판정인지 있어야 함")
    judgement_id = db.next_id("judgement")
    db.insert("judgement", judgement_id=judgement_id, candidate_id=candidate_id, judge_kind=judge_kind, label=label,
              confidence=confidence, engine_version_id=engine_version_id, judged_at=now())
    return judgement_id
