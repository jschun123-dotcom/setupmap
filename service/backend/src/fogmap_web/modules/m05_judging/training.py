"""사람이 답한 후보를 판정 모델의 학습 자료로 보내는 길 (M05, FR-019·099, 결정 067).

학습에는 목적 글이 있어야 하고, 그 글은 그 사람의 구상이다. 그래서 주인이 동의한 조사 건만, 익명화하기 전까지만 보낸다.
자료 판을 만드는 쪽은 scripts/training_answers.py 가 부른다.
"""
from ...db import Db, now
from . import questions
from .purpose import lines


def consent(db: Db, case_id: int) -> dict:
    row = db.one("SELECT withdrawn_at FROM training_consent WHERE case_id = %s", case_id)
    count = db.scalar("SELECT COUNT(DISTINCT j.candidate_id) FROM judgement j JOIN candidate c ON c.candidate_id = j.candidate_id "
                      "WHERE c.case_id = %s AND j.judge_kind = 'human'", case_id)
    return {"agreed": row is not None and row["withdrawn_at"] is None, "answers": count}


def set_consent(db: Db, case_id: int, agreed: bool) -> None:
    """조사 건 줄을 쥔 채 부른다."""
    if consent(db, case_id)["agreed"] == agreed:
        return
    if not agreed:
        db.run("UPDATE training_consent SET withdrawn_at = %s WHERE case_id = %s", now(), case_id)
    elif not db.run("UPDATE training_consent SET agreed_at = %s, withdrawn_at = NULL WHERE case_id = %s", now(), case_id):
        db.insert("training_consent", case_id=case_id, agreed_at=now())


def export(db: Db, excluded: set[str]) -> dict:
    """학습 짝의 재료. 평가·시험 자료에 든 것과 동의하지 않은 것을 뺀다. 뺀 것은 수만 알린다."""
    every, clean = questions.training_answers(db, set()), questions.training_answers(db, excluded)
    agreed = {r["case_id"] for r in db.all(
        "SELECT t.case_id FROM training_consent t WHERE t.withdrawn_at IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM case_anonymized a WHERE a.case_id = t.case_id)")}
    rows = []
    for a in clean:
        purpose = _purpose(db, a["case_id"]) if a["case_id"] in agreed else ""
        if purpose:
            rows.append({"case_id": a["case_id"], "purpose": purpose, "candidate": a["name"], "label": int(a["label"] == "use")})
    return {"answers": rows, "excluded": len(every) - len(clean), "without_consent": len(clean) - len(rows)}


def _purpose(db: Db, case_id: int) -> str:
    return lines({r["field"]: r["value"] for r in db.all("SELECT field, value FROM case_input WHERE case_id = %s", case_id)})
