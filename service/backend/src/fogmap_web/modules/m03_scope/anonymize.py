"""범위안의 원문 지우기 (M03, data-model §5). 모든 판과 모든 수정본. 만료 작업만 부른다."""
from ...db import Db
from ...redact import MARK, Originals, erase


def anonymize(db: Db, case_id: int, said: Originals) -> None:
    for s in db.all("SELECT scope_id, purpose_aliases, skip_reason FROM scope_plan WHERE case_id = %s", case_id):
        scope_id = s["scope_id"]
        db.run("UPDATE scope_plan SET stop_criterion = %s, purpose_aliases = %s, skip_reason = %s WHERE scope_id = %s",
               MARK, erase(s["purpose_aliases"]), erase(s["skip_reason"]), scope_id)
        db.run("UPDATE scope_slot SET reason = %s WHERE scope_id = %s", MARK, scope_id)
        for i in db.all("SELECT revision_no, item_no, site_name, link_url, look_for, plain_note FROM scope_item WHERE scope_id = %s", scope_id):
            db.run("UPDATE scope_item SET site_name = %s, link_url = %s, look_for = %s, reason = %s, plain_note = %s "
                   "WHERE scope_id = %s AND revision_no = %s AND item_no = %s",
                   said.name(i["site_name"]), said.url(i["link_url"]), erase(i["look_for"]), MARK, erase(i["plain_note"]),
                   scope_id, i["revision_no"], i["item_no"])
    for k in db.all("SELECT known_no, name FROM known_item WHERE case_id = %s", case_id):
        db.run("UPDATE known_item SET name = %s, note = %s WHERE case_id = %s AND known_no = %s",
               said.name(k["name"]), MARK, case_id, k["known_no"])
