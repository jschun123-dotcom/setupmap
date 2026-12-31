"""자리를 열넷에서 열여덟로 늘리면 조사의 일이 얼마나 느나 (이슈 #540, 재는 법 eval/slot_cost/README.md). 연습용 응답이라 부른 수만 본다.

수를 보려면: pytest -s backend/tests/integration/test_slot_cost.py
"""
from research_kit import FULL, one, run

from fogmap_web.worker import research_loop

EVENTS = "SELECT COUNT(*) FROM research_event WHERE case_id = %s AND event_kind = %s"


def counted(client, db):
    n = client.post("/cases", FULL).json()["case_id"]
    asked = len(client.get(f"/cases/{n}").json()["clarify"]) + 1  # 범위 확인 한 번
    slots = one(db, "SELECT COUNT(*) FROM scope_slot s JOIN scope_plan p ON p.scope_id = s.scope_id WHERE p.case_id = %s", n)
    assert client.post(f"/cases/{n}/scope/approve").status_code == 200
    run(research_loop, 2000)
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "shelf"
    return {"자리": slots, "묻는 수": asked, "모델을 부른 수": one(db, "SELECT SUM(calls) FROM llm_usage WHERE case_id = %s", n),
            "검색": one(db, EVENTS, n, "search"), "연 것": one(db, EVENTS, n, "open")}


def test_more_slots_ask_the_person_no_more(me, web, db):
    with db.tx() as t:
        kept = t.all("SELECT * FROM slot_set WHERE set_no = 3")
        t.run("DELETE FROM slot_set WHERE set_no = 3")
    before = counted(me, db)
    with db.tx() as t:
        for row in kept:
            t.insert("slot_set", **row)
    after = counted(me, db)
    print(f"\n열넷 {before}\n열여덟 {after}")
    assert (before["자리"], after["자리"]) == (14, 18)
    assert after["묻는 수"] == before["묻는 수"]
