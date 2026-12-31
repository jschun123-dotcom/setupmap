"""조사가 고른 것들의 라이선스를 모은 후보 하나 (12-23, 결정 072 끝의 표). 라이선스 자리에 광고 글 대신 이것이 먼저 온다.

이름만 모은다. 써도 되는지는 판단하지 않는다(법 해석이라 사람이 원문을 본다).
"""
from ...db import Db

NAME = "고른 것들의 라이선스 모음"
KEY = NAME  # 후보의 열쇠(m04_collect/record.item_key)가 이것으로 시작한다
MOST = 20  # 한 번에 확인하는 수. 시작값 [추론]
NOTHING = "고른 것들의 라이선스를 하나도 확인하지 못함: "


def name_for(scope: dict) -> str:
    """추가 조사는 그때까지 고른 것으로 새로 모은다."""
    return NAME if scope["version_no"] == 1 else f"{NAME} {scope['version_no']}"


def chosen(db: Db, case_id: int) -> list[dict]:
    """마지막 결정이 고름인 후보: name · urls(연 주소들). 앞의 모음은 뺀다."""
    last = {r["candidate_id"]: r["event_kind"] for r in db.all(
        "SELECT candidate_id, event_kind FROM research_event WHERE case_id = %s AND event_kind IN ('select','not_select') ORDER BY event_id", case_id)}
    out: dict[int, dict] = {}
    for r in db.all("SELECT c.candidate_id, c.cand_name, e.page_url FROM candidate c JOIN source_path p ON p.candidate_id = c.candidate_id "
                    "JOIN research_event e ON e.event_id = p.open_event_id WHERE c.case_id = %s AND c.item_key NOT LIKE %s "
                    "ORDER BY c.slot_id, c.candidate_id, e.event_id", case_id, KEY + "%"):
        if last.get(r["candidate_id"]) == "select":
            out.setdefault(r["candidate_id"], {"name": r["cand_name"], "urls": []})["urls"].append(r["page_url"])
    return list(out.values())


def done(db: Db, case_id: int, scope: dict) -> bool:
    return bool(db.scalar("SELECT COUNT(*) FROM candidate WHERE case_id = %s AND item_key = %s", case_id, name_for(scope)) or db.scalar(
        "SELECT COUNT(*) FROM research_event WHERE scope_id = %s AND event_kind = 'blocked_rate' AND reason LIKE %s", scope["scope_id"], NOTHING + "%"))
