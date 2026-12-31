"""조사 건·입력·되묻기의 원문 지우기 (M02, data-model §5). 만료 작업만 부른다."""
from ...db import Db, now
from ...redact import MARK, Originals, erase


def originals(db: Db, case_id: int) -> Originals:
    """지우기 전에 모은 원문. 다른 표에 섞인 것을 이것과 견줘 찾는다."""
    found = db.all("SELECT idea_text AS t FROM research_case WHERE case_id = %s", case_id)
    found += db.all("SELECT value AS t FROM case_input WHERE case_id = %s", case_id)
    found += db.all("SELECT user_answer AS t FROM clarify_question WHERE case_id = %s", case_id)
    found += db.all("SELECT purpose_aliases AS t FROM scope_plan WHERE case_id = %s", case_id)
    found += db.all("SELECT query_text AS t FROM research_event WHERE case_id = %s", case_id)
    return Originals(r["t"] for r in found)


def anonymize(db: Db, case_id: int, _: Originals) -> None:
    db.run("UPDATE research_case SET idea_text = %s WHERE case_id = %s", MARK, case_id)
    db.run("UPDATE case_input SET value = %s WHERE case_id = %s", MARK, case_id)
    # 어떤 것을 닮고 싶은지도 구상이다. 주소까지 지운다
    db.run("UPDATE case_example SET url = %s, note = %s, does = %s, uses = '[]' WHERE case_id = %s", MARK, MARK, MARK, case_id)
    for r in db.all("SELECT question_id, user_answer FROM clarify_question WHERE case_id = %s", case_id):
        db.run("UPDATE clarify_question SET question = %s, suggested_answer = %s, user_answer = %s WHERE question_id = %s",
               MARK, MARK, erase(r["user_answer"]), r["question_id"])


def mark_done(db: Db, case_id: int, rule_days: int) -> None:
    db.insert("case_anonymized", case_id=case_id, anonymized_at=now(), rule_source="retention_service", rule_days=rule_days)
