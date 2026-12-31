"""사건과 사람 개입의 원문 지우기 (M06, data-model §5). 만료 작업만 부른다.

사건 기록은 더하기만 한다(FR-028). 사건을 고칠 수 있는 함수는 이것 하나뿐이고, test_module_boundaries.py 가 지킨다.
감사용 칸(종류·시각·쓴 양·번호)은 건드리지 않는다.
"""
from ...db import Db
from ...redact import MARK, Originals, erase


def anonymize(db: Db, case_id: int, said: Originals) -> None:
    for e in db.all("SELECT event_id, event_kind, field_label, query_text, site, page_url, title_line, reason FROM research_event "
                    "WHERE case_id = %s", case_id):
        db.run("UPDATE research_event SET field_label = %s, query_text = %s, site = %s, page_url = %s, title_line = %s, reason = %s "
               "WHERE event_id = %s", erase(e["field_label"]), erase(e["query_text"]), said.name(e["site"]),
               said.url(e["page_url"], search=e["event_kind"] == "search"), said.name(e["title_line"]), erase(e["reason"]), e["event_id"])
    db.run("UPDATE human_intervention SET reason = %s WHERE case_id = %s AND reason IS NOT NULL", MARK, case_id)
