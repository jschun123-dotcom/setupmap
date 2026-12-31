"""견준 목록을 누구에게 물었나 (M07, FR-039, 결정 067). 쓴 모델의 기록(llm_usage)에서 읽어 따로 적지 않는다.

같은 AI의 목록이면 조사와 함께 놓친 것이 드러나지 않아 넷째 숫자가 적게 나온다. 그래서 화면에 밝힌다.
"""
from typing import Literal

from ...db import Db


def asked(db: Db, case_id: int) -> Literal["same", "other", "both"] | None:
    """조사(판정)를 한 AI 와 견줘 같은 AI · 다른 AI · 둘 다. 목록이 없거나 어느 AI 인지 모르면 None."""
    if not db.scalar("SELECT COUNT(*) FROM other_tool_result WHERE case_id = %s", case_id):
        return None
    models: dict[str, set[str]] = {"judge_candidates": set(), "compare_list": set()}
    for r in db.all("SELECT task, model FROM llm_usage WHERE case_id = %s AND task IN ('judge_candidates','compare_list')", case_id):
        models[r["task"]].add(r["model"])
    ours, theirs = models["judge_candidates"], models["compare_list"]
    if not ours or not theirs:
        return None
    if theirs <= ours:
        return "same"
    return "both" if theirs & ours else "other"
