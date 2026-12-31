"""다른 AI에게 넘기지 않은 것과 그 까닭 (M02, FR-082, 결정 067). 받은 AI가 "왜 저건 아니냐"에 답하게 한다."""
from ...db import Db
from ..m03_scope import slots
from ..m07_proof.flow import SPLIT
from ..m08_shelf import read as shelf

WORDS = {"judge_model": "판정 모델", "llm": "언어 모델", "human": "사람",
         "use": "쓸모 있음", "irrelevant": "무관", "unknown": "모름"}
NO_REASON = "까닭이 남아 있지 않음"
NO_PATH = "고른 것이지만 출처 경로나 이유가 모자라 넘기지 않음"


def items(db: Db, case_id: int, every: list[dict], handed: set[int]) -> list[dict]:
    """넘긴 것(handed)을 뺀 모든 후보. every 는 서가의 항목들."""
    pages = {r["candidate_id"]: r["page_url"] for r in db.all(
        shelf.EVIDENCE + " AND c.case_id = %s ORDER BY e.occurred_at, e.event_id", case_id)}
    out, late = [], slots.late(db, case_id)
    for i in every:
        if i["candidate_id"] in handed:
            continue
        state = "incomplete" if i["selected"] else "not_selected" if i["has_evidence"] else "not_read"
        page = pages.get(i["candidate_id"])
        out.append({"name": i["name"], "field": slots.noted(i["slot"], late), "state": state, "reason": why(i), **({"page_url": page} if page else {})})
    return out


def why(i: dict) -> str:
    if i["selected"]:
        return NO_PATH
    if i["put_back"]:
        return i["against"]
    if i["conflict"]:  # 남은 이유는 고른 쪽의 말일 수 있어 두 판정을 그대로 적는다
        sides = [f"{WORDS[s['judge']]}: {WORDS[s['label']]}" for s in (i["conflict"]["a"], i["conflict"]["b"])]
        return f"{SPLIT}({', '.join(sides)})"
    return i.get("reason") or NO_REASON
