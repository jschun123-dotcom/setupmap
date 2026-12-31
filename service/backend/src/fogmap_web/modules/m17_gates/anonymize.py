"""게이트 기록의 까닭 지우기 (M17, data-model §5). 막힘과 풀림의 차례·시각·해제 주체는 남는다. 만료 작업만 부른다."""
from ...db import Db
from ...redact import MARK, Originals


def anonymize(db: Db, case_id: int, _: Originals) -> None:
    db.run("UPDATE gate_event SET reason = %s WHERE case_id = %s", MARK, case_id)
