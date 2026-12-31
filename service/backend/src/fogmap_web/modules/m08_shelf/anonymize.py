"""먼저 있어야 하는 것의 까닭과 사람이 고친 이유 지우기 (M08, data-model §5). 둘 다 구상이 비칠 수 있다. 만료 작업만 부른다."""
from ...db import Db
from ...redact import MARK, Originals


def anonymize(db: Db, case_id: int, said: Originals) -> None:
    for r in db.all("SELECT n.candidate_id, n.seq, n.what FROM item_need n JOIN candidate c ON c.candidate_id = n.candidate_id "
                    "WHERE c.case_id = %s", case_id):
        db.run("UPDATE item_need SET what = %s, reason = %s WHERE candidate_id = %s AND seq = %s",
               said.name(r["what"]), MARK, r["candidate_id"], r["seq"])
    # 줄째 지우면 사람이 고친 것이 AI 초안으로 보인다
    db.run("UPDATE chosen_reason SET reason = %s WHERE candidate_id IN (SELECT candidate_id FROM candidate WHERE case_id = %s)", MARK, case_id)
