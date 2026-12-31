"""확인이 필요한 것만 조사 (결정 063, #271). 인터넷과 언어 모델은 가짜."""
import json
import sys
from pathlib import Path

import pytest
from research_kit import FULL, one, rows, run

from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.modules.m03_scope import known
from fogmap_web.modules.m10_setups import bundle
from fogmap_web.worker import extra_loop, research_loop

sys.path.insert(0, str(Path(__file__).parents[3] / "scripts"))
import compare_modes  # noqa: E402

GENERAL_9, LIBRARY = 25, 9  # 연습용 범위안의 항목 번호: 자리마다 (범용, 분야 고유) 두 줄이라 자리 9 의 범용은 25(인프라 뒤에 16~19 가 있음), 자리 5 의 범용은 9


def begin(client, mode, *numbers):
    """고른 항목만 남기고 승인. mode 가 None 이면 보내지 않는다."""
    idea = {k: v for k, v in FULL.items() if k != "research_mode"} | ({"research_mode": mode} if mode else {})
    made = client.post("/cases", idea)
    assert made.status_code == 201
    n = made.json()["case_id"]
    items = client.get(f"/cases/{n}/scope").json()["items"]
    client.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i["item_no"] in (numbers or (GENERAL_9, LIBRARY))}
                                                for i in items]})
    assert client.post(f"/cases/{n}/scope/approve").status_code == 200
    return n


def seen(client, n):
    return client.get(f"/cases/{n}/known").json()


def places_searched(db, n):
    """범위안의 볼 곳 때문에 한 검색. 비교 목록에서 놓친 것을 되짚는 검색은 뺀다."""
    # 같은 볼 곳을 다른 이름으로 찾은 기록에는 뒤에 말이 붙는다
    return {r["reason"].partition(" - ")[0] for r in rows(db, "SELECT DISTINCT reason FROM research_event WHERE case_id = %s AND event_kind = 'search' "
                                       "AND reason LIKE '범위안의 볼 곳%%'", n)}


def test_only_what_needs_checking_is_searched(me, web, db):
    n = begin(me, None)
    assert me.get(f"/cases/{n}").json()["research_mode"] == "needed"  # 고르지 않으면 이것
    run(research_loop)
    assert me.get(f"/cases/{n}").json()["status"] == "shelf"
    assert places_searched(db, n) == {f"범위안의 볼 곳 {LIBRARY}"}
    got = seen(me, n)
    assert (got["mode"], got["drafted"], got["label"]) == ("needed", True, "모델이 아는 것, 확인 안 함")
    assert [(i["needs_check"], i["state"]) for i in got["items"]] == [(True, "searched"), (False, "unchecked")]
    assert one(db, "SELECT COUNT(*) FROM llm_usage WHERE task = 'known_draft' AND case_id = %s", n) == 1


def test_queue_waits_while_running(me, web, db):
    n = begin(me, "needed")
    assert seen(me, n) == {"mode": "needed", "drafted": False, "label": known.LABEL, "items": []}
    assert research_loop.run_once() and web.asked == []  # 첫 단계는 아는 것만 적는다
    assert [i["state"] for i in seen(me, n)["items"]] == ["queued", "unchecked"]
    assert me.post(f"/cases/{n}/known/check", {"known_nos": [1]}).status_code == 409


def test_all_is_the_old_way(me, web, db):
    n = begin(me, "all")
    run(research_loop)
    assert places_searched(db, n) == {f"범위안의 볼 곳 {i}" for i in (GENERAL_9, LIBRARY)}
    assert seen(me, n) == {"mode": "all", "drafted": False, "label": known.LABEL, "items": []}
    assert one(db, "SELECT COUNT(*) FROM llm_usage WHERE task = 'known_draft'") == 0


def test_without_research_nothing_is_opened(me, web, db):
    n = begin(me, "none")
    run(research_loop)
    assert me.get(f"/cases/{n}").json()["status"] == "shelf" and web.asked == []
    assert one(db, "SELECT COUNT(*) FROM candidate WHERE case_id = %s", n) == 0
    assert {i["state"] for i in seen(me, n)["items"]} == {"unchecked"}
    assert one(db, "SELECT COUNT(*) FROM llm_usage WHERE task IN ('search_queries','judge_candidates','compare_list')") == 0
    assert one(db, "SELECT est_status FROM bundle_proof") == "not_estimable"


def test_cases_from_before_are_searched_in_full(me, web, db):
    n = begin(me, "needed")
    with db.tx() as t:
        t.run("DELETE FROM case_research_mode WHERE case_id = %s", n)
    run(research_loop)
    assert len(places_searched(db, n)) == 2 and seen(me, n)["mode"] == "all"


def test_empty_place_is_searched(me, web, db, monkeypatch):
    """모델이 아무것도 적지 못한 곳은 조사한다."""
    monkeypatch.setitem(REPLIES, "known_draft", lambda d: {"items": []})
    n = begin(me, "needed", GENERAL_9)
    run(research_loop)
    assert places_searched(db, n) == {f"범위안의 볼 곳 {GENERAL_9}"} and seen(me, n)["drafted"]


def test_names_to_check_reach_the_search(me, web, monkeypatch):
    asked, good = [], REPLIES["search_queries"]
    monkeypatch.setitem(REPLIES, "search_queries", lambda d: asked.append(d["item"]["look_for"]) or good(d))
    begin(me, "needed", LIBRARY)
    run(research_loop)
    assert len(asked) == 2 and "(확인할 것: 연습용 라이브러리 항목)" in asked[1]  # 앞의 것은 비슷한 프로젝트 찾기


def test_draft_is_cleaned(me, web, db, monkeypatch):
    """모르는 번호, 빈 글, 같은 이름, 곳마다의 몫을 넘은 것은 버린다."""
    row = {"kind": "concept", "depends_on": [], "unsure": False, "note": "설명", "item_no": GENERAL_9}
    monkeypatch.setitem(REPLIES, "known_draft", lambda d: {"items": [
        {**row, "name": "하나"}, {**row, "name": " 하나 "}, {**row, "name": "없는 곳", "item_no": 999}, {**row, "name": " "},
        {**row, "name": "빈 설명", "note": ""}, *({**row, "name": f"이름{c}"} for c in "가나다라마")]})
    n = begin(me, "needed", GENERAL_9)
    run(research_loop)
    assert [i["name"] for i in seen(me, n)["items"]] == ["하나", "이름가", "이름나", "이름다"]


def test_check_this_too(me, web, db):
    n = begin(me, "needed")
    run(research_loop)
    [target] = [i for i in seen(me, n)["items"] if i["state"] == "unchecked"]
    got = me.post(f"/cases/{n}/known/check", {"known_nos": [target["known_no"]]})
    assert (got.status_code, got.json()["status"]) == (202, "extra_researching")
    assert {i["known_no"]: i["state"] for i in seen(me, n)["items"]}[target["known_no"]] == "queued"
    before = places_searched(db, n)
    run(extra_loop)
    assert me.get(f"/cases/{n}").json()["status"] == "shelf"
    assert len(places_searched(db, n) - before) == 1  # 누른 것 하나만 더 찾는다
    assert {i["state"] for i in seen(me, n)["items"]} == {"searched"}
    assert one(db, "SELECT COUNT(*) FROM research_bundle WHERE case_id = %s", n) == 2
    assert me.post(f"/cases/{n}/known/check", {"known_nos": [target["known_no"]]}).status_code == 409


def test_several_at_once_keep_their_own_lines(me, web, db):
    n = begin(me, "none")
    run(research_loop)
    numbers = [i["known_no"] for i in seen(me, n)["items"]]
    assert me.post(f"/cases/{n}/known/check", {"known_nos": numbers[::-1]}).status_code == 202
    for r in rows(db, "SELECT k.name, k.slot_id, i.site_name, i.slot_id AS place_slot FROM known_item k JOIN scope_item i "
                      "ON i.scope_id = k.check_scope_id AND i.item_no = k.check_item_no WHERE k.case_id = %s", n):
        assert (r["name"], r["slot_id"]) == (r["site_name"], r["place_slot"])
    run(extra_loop)
    assert {i["state"] for i in seen(me, n)["items"]} == {"searched"}


def test_opened_page_is_linked_by_name(me, web, db, monkeypatch):
    n = begin(me, "all", LIBRARY)
    run(research_loop)
    name = one(db, "SELECT c.item_key FROM candidate c JOIN source_path p ON p.candidate_id = c.candidate_id ORDER BY c.candidate_id LIMIT 1")
    monkeypatch.setitem(REPLIES, "known_draft", lambda d: {"items": [
        {"item_no": LIBRARY, "name": name.upper(), "note": "설명", "kind": "tool", "depends_on": [], "unsure": False}]})
    m = begin(me, "needed", LIBRARY)
    run(research_loop)
    [item] = seen(me, m)["items"]
    assert item["state"] == "opened" and item["page_url"].startswith("http")
    with db.read() as r:
        assert known.unchecked(r, m) == []


@pytest.mark.parametrize("body", [{"known_nos": []}, {}, {"known_nos": ["가"]}])
def test_bad_request(me, web, body):
    n = begin(me, "none")
    run(research_loop)
    assert me.post(f"/cases/{n}/known/check", body).status_code == 422


def test_unknown_number_and_someone_elses_case(me, web, call, people):
    n = begin(me, "none")
    run(research_loop)
    assert me.post(f"/cases/{n}/known/check", {"known_nos": [999]}).status_code == 404
    other = call(people.other)
    assert other.get(f"/cases/{n}/known").status_code == 404
    assert other.post(f"/cases/{n}/known/check", {"known_nos": [1]}).status_code == 404
    assert me.post("/cases", {**FULL, "research_mode": "조금만"}).status_code == 422


def test_known_items_never_reach_the_choice_or_the_setup(me, web, db):
    """셋업의 규칙은 그대로다: 후보가 아니라서 고를 수도 넣을 수도 없다(G2)."""
    n = begin(me, "none")
    run(research_loop)
    assert me.get(f"/cases/{n}/shelf").json()["items"] == []
    number = seen(me, n)["items"][0]["known_no"]
    assert me.put(f"/cases/{n}/selection", {"candidate_ids": [number]}).status_code in (404, 422)
    assert me.post(f"/cases/{n}/setups", {}).status_code == 409


def test_blueprint_says_what_was_not_checked(me, web, db):
    n = begin(me, "needed")
    run(research_loop)
    with db.read() as r:
        blueprint = json.loads(bundle.files(r, {"setup_id": 0, "version_no": 1, "case_id": n})[1])
    assert blueprint["model_known"]["label"] == "모델이 아는 것, 확인 안 함"
    assert {i["name"] for i in blueprint["model_known"]["items"]} == {i["name"] for i in seen(me, n)["items"]}
    assert "흔히 말하는 것" not in json.dumps(blueprint, ensure_ascii=False)  # 설명에는 구상 원문이 섞일 수 있다


def test_token_limit_before_the_draft(me, web, db):
    """상한에 닿은 뒤에는 초안도 묻지 않는다."""
    begin(me, "needed")
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = '1' WHERE setting_key = 'llm.case_token_max'")
    run(research_loop)
    assert one(db, "SELECT status FROM research_case") == "shelf"
    assert one(db, "SELECT COUNT(*) FROM llm_usage WHERE task = 'known_draft'") == 0


def test_three_ways_can_be_compared(me, web, db):
    cases = [begin(me, m) for m in ("none", "needed", "all")]
    run(research_loop)
    with db.read() as r:
        sheet = [compare_modes.case(r, n) for n in cases]
    assert [c["mode"] for c in sheet] == ["none", "needed", "all"]
    assert sheet[0]["tokens"] < sheet[1]["tokens"] and all(c["seconds"] >= 0 and c["items"] for c in sheet)
    for i, v in zip(sheet[0]["items"], ("맞음", "지어냄")):
        i["verdict"] = v
    line = compare_modes.score(sheet).splitlines()[2]
    assert line.startswith(f"| {cases[0]} | 조사 없이 | 2 | 1 | 0 | 1 | 0 |")
    sheet[1]["items"][0]["verdict"] = "글쎄"
    with pytest.raises(SystemExit):
        compare_modes.score(sheet)
