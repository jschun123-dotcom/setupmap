"""개념 카드 제목과 방법론 표의 원문 지우기 (M09, data-model §5). 카드 글은 공개 자료의 풀이라 둔다. 만료 작업만 부른다."""
from ...db import Db
from ...redact import MARK, Originals


def anonymize(db: Db, case_id: int, said: Originals) -> None:
    for c in db.all("SELECT concept_id, title FROM concept_card WHERE case_id = %s", case_id):
        db.run("UPDATE concept_card SET title = %s WHERE concept_id = %s", said.name(c["title"]), c["concept_id"])
    db.run("UPDATE method_template_cell SET instruction = %s, record_field = %s, check_rule = %s, measure = %s "
           "WHERE template_id IN (SELECT template_id FROM method_template WHERE case_id = %s)", *[MARK] * 4, case_id)
    db.run("UPDATE method_found_fit SET reason = %s WHERE candidate_id IN (SELECT candidate_id FROM candidate WHERE case_id = %s)",
           MARK, case_id)
