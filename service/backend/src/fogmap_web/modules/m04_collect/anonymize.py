"""후보 이름의 원문 지우기 (M04, data-model §5). 만료 작업만 부른다."""
from ...db import Db
from ...redact import Originals


def anonymize(db: Db, case_id: int, said: Originals) -> None:
    for c in db.all("SELECT candidate_id, cand_name, item_key FROM candidate WHERE case_id = %s", case_id):
        db.run("UPDATE candidate SET cand_name = %s, item_key = %s WHERE candidate_id = %s",
               said.name(c["cand_name"]), said.name(c["item_key"], c["candidate_id"]), c["candidate_id"])
