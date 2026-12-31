"""비교 목록의 원문 지우기 (M07, data-model §5). 숫자 증명은 저장된 값을 읽으므로 바뀌지 않는다. 만료 작업만 부른다."""
from ...db import Db
from ...redact import Originals


def anonymize(db: Db, case_id: int, said: Originals) -> None:
    for r in db.all("SELECT otr_id, item_key FROM other_tool_result WHERE case_id = %s", case_id):
        db.run("UPDATE other_tool_result SET item_key = %s WHERE otr_id = %s", said.name(r["item_key"], r["otr_id"]), r["otr_id"])
