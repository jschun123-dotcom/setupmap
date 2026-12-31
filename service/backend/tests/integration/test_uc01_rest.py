"""조사 한 건에 덧붙는 것 넷 (FR-019·023·029·031): 질문, 방법론 틀, 되살리기와 다시 열기, 볼 곳 넓히기."""
import re
from pathlib import Path

import httpx
import pytest
from research_kit import FULL, one, rows, run, start

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import engine_home, engine_recipe, engine_runner
from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.modules.m01_accounts import settings
from fogmap_web.modules.m03_scope import draft, places, slots
from fogmap_web.modules.m05_judging import questions
from fogmap_web.modules.m06_ledger import ingest
from fogmap_web.worker import recheck, research_loop

GH = "https://api.github.com/search/repositories?q={}&per_page=5"
MISSED = {"full_name": "lost/water-clock", "description": "빠뜨린 것"}


@pytest.fixture
def missed(web, monkeypatch):
    """비교 목록에만 있는 것 하나. 이름으로 찾으면 나온다."""
    monkeypatch.setitem(REPLIES, "compare_list", lambda _: {"names": [{"name": "Water Clock", "url": ""}, {"name": "지어낸 것", "url": ""}]})
    web.pages[GH.format("water+clock")] = httpx.Response(200, json={"items": [MISSED]})
    return web


# --- 되살리기와 다시 열기 ------------------------------------------------------

def test_missed_one_is_opened_and_reaches_the_shelf(me, db, missed):
    n = start(me)
    run(research_loop)
    [found] = rows(db, "SELECT * FROM candidate WHERE origin = 'other_tool'")
    assert found["item_key"] == "water clock"
    kinds = [r["event_kind"] for r in rows(db, "SELECT event_kind FROM research_event WHERE candidate_id = %s ORDER BY event_id", found["candidate_id"])]
    assert kinds[:2] == ["reopen", "open"] and kinds[2] in ("select", "not_select")
    item = next(i for i in me.get(f"/cases/{n}/shelf").json()["items"] if i["candidate_id"] == found["candidate_id"])
    assert item["has_evidence"] and item["selected"]
    # 지어낸 이름은 찾아본 사건만 남고 후보가 되지 않는다
    assert one(db, "SELECT COUNT(*) FROM research_event WHERE reason = %s", recheck.MARK + "지어낸 것") == 4  # 저장소·모델·자료·논문
    # 되살린 것은 우리가 모은 것(경로 A)이 아니라 함께 찾은 수에 들지 않는다
    proof = rows(db, "SELECT n_route_a, n_route_b, common_found FROM bundle_proof")[0]
    assert (proof["n_route_b"], proof["common_found"]) == (2, 0)
    assert proof["n_route_a"] == one(db, "SELECT COUNT(*) FROM candidate") - 1
    # 되살린 것은 그 자리에서 놓친 것으로, 끝내 못 찾은 지어낸 이름은 어느 자리인지 모르는 것으로(결정 112)
    said = me.get(f"/cases/{n}/proof").json()["missed"]
    assert [(s["slot"], s["found"], s["not_found"]) for s in said["slots"] if s["listed"]] == [(item["slot"], 0, 1)] and said["slot_unknown"] == 1
    with db.read() as r:
        assert engine_runner.check("sd@repo", ingest.export(r, n)) == []


def test_some_discarded_ones_are_opened_again(me, db, web):
    start(me)
    run(research_loop)
    again = rows(db, "SELECT candidate_id FROM research_event WHERE event_kind = 'reopen' AND reason = %s", recheck.AGAIN)
    assert 1 <= len(again) <= recheck.SAMPLE
    for a in again:
        kinds = [r["event_kind"] for r in rows(db, "SELECT event_kind FROM research_event WHERE candidate_id = %s ORDER BY event_id", a["candidate_id"])]
        assert kinds[:4] == ["collect", "discard", "reopen", "open"] and kinds[4] in ("select", "not_select")


def test_missed_lookups_are_limited(me, db, web, monkeypatch):
    monkeypatch.setitem(REPLIES, "compare_list", lambda _: {"names": [{"name": f"없는 것 {n}", "url": ""} for n in range(9)]})
    start(me, 9)
    run(research_loop)
    assert one(db, "SELECT COUNT(DISTINCT reason) FROM research_event WHERE reason LIKE %s", recheck.MARK + "%") == recheck.RESCUE_MAX


def test_rescue_obeys_the_interval_rule(me, db, missed):
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = NULL WHERE setting_key = 'crawl.min_interval_ms'")
    n = start(me)
    run(research_loop)
    assert missed.urls() == [] and me.get(f"/cases/{n}").json()["status"] == "shelf"


# --- 질문 --------------------------------------------------------------------

@pytest.fixture
def asked(me, db, web):
    n = start(me)
    run(research_loop)
    return n, me.get(f"/cases/{n}/questions").json()


def test_only_the_unsure_ones_are_asked(me, db, asked):
    n, listed = asked
    unsure = rows(db, "SELECT candidate_id FROM judgement WHERE label = 'unknown' ORDER BY candidate_id")
    assert [q["candidate_id"] for q in listed] == [u["candidate_id"] for u in unsure] != []
    assert all(q["name"] and q["purpose"] == FULL["want"] for q in listed)


def test_answer_is_kept_and_not_asked_again(me, db, asked):
    n, (first, *rest) = asked
    path = f"/cases/{n}/questions/{first['candidate_id']}"
    for _ in range(2):  # 두 번 눌러도 한 줄
        assert me.post(path, {"answer": "use"}).status_code == 204
    assert [q["candidate_id"] for q in me.get(f"/cases/{n}/questions").json()] == [q["candidate_id"] for q in rest]
    assert rows(db, "SELECT kind, answer, candidate_id FROM human_intervention WHERE kind = 'low_conf_question'") == [
        {"kind": "low_conf_question", "answer": "use", "candidate_id": first["candidate_id"]}]
    assert one(db, "SELECT questions FROM v_case_tally WHERE case_id = %s", n) == 1
    assert me.post(path, {"answer": "maybe"}).status_code == 422


def test_strangers_and_mixed_numbers(me, asked, call, people):
    n, (first, *_) = asked
    other = call(people.other)
    mine = other.post("/cases", FULL).json()["case_id"]
    for case in (n, mine):
        assert other.post(f"/cases/{case}/questions/{first['candidate_id']}", {"answer": "use"}).status_code == 404
    assert other.get(f"/cases/{n}/questions").status_code == 404


def test_answers_about_test_material_never_become_training(me, db, asked):
    n, listed = asked
    page = one(db, "SELECT page_url FROM research_event WHERE event_kind = 'open' AND candidate_id = %s", listed[0]["candidate_id"])
    me.post(f"/cases/{n}/questions/{listed[0]['candidate_id']}", {"answer": "use"})
    with db.read() as r:
        assert [a["page_url"] for a in questions.training_answers(r, set())] == [page]
        for written in (page, page.upper().replace("HTTPS", "https") + "/", page + "?tab=readme", questions.address_key(page)):
            assert questions.training_answers(r, {written}) == []
        assert FULL["want"] not in str(questions.training_answers(r, set()))


@pytest.mark.parametrize("url, key", [
    ("https://github.com/A/B.git", "a/b"), ("https://www.github.com/a/b/tree/main", "a/b"),
    ("https://openalex.org/W1?x=1", "openalex.org/w1"), ("http://www.example.org/a/#b", "example.org/a")])
def test_address_key(url, key):
    assert questions.address_key(url) == key


# --- 방법론 틀 ----------------------------------------------------------------

def test_method_template_comes_with_the_shelf(me, call, people, web):
    n = start(me)
    assert me.get(f"/cases/{n}/method-template").status_code == 404
    run(research_loop)
    got = me.get(f"/cases/{n}/method-template").json()
    assert got["spec_weight"] != got["verify_weight"] and len(got["cells"]) == 4
    assert call(people.other).get(f"/cases/{n}/method-template").status_code == 404


def test_half_filled_cells_are_dropped(me, web, monkeypatch):
    good = REPLIES["method_template"]
    monkeypatch.setitem(REPLIES, "method_template", lambda d: (r := good(d)) | {"cells": [r["cells"][0], {**r["cells"][1], "measure": " "}]})
    n = start(me, 9)
    run(research_loop)
    assert [c["cell_name"] for c in me.get(f"/cases/{n}/method-template").json()["cells"]] == ["목표"]


def test_demo_template(demo, call):
    got = call(Principal("session", 900000001)).get("/cases/900000003/method-template").json()
    assert got["method_name"] == "작게 만들어 자주 견주기" and len(got["cells"]) == 4


# --- 볼 곳 넓히기 --------------------------------------------------------------

def test_places_grow_only_from_what_was_opened_and_picked(me, db, web, people, call, monkeypatch):
    seen, good = [], REPLIES["scope_draft"]
    monkeypatch.setitem(REPLIES, "scope_draft", lambda d: seen.append(d["known_places"]) or good(d))
    start(me)
    assert seen == [[]]  # 처음 보는 분야
    run(research_loop)
    opened = {r["site"] for r in rows(db, "SELECT DISTINCT e.site FROM research_event e JOIN v_candidate_state v "
                                          "ON v.candidate_id = e.candidate_id WHERE e.event_kind = 'open' AND v.decision = 'select'")}
    assert {"openalex.org", "github.com"} < opened
    with db.read() as r:
        [known] = places.confirmed(r, 1, FULL)
        assert {known["site"]} == opened - places.ALWAYS and places.confirmed(r, 2, FULL) == []  # 늘 찾는 자료원은 빠진다
        assert places.confirmed(r, 1, FULL | {"want": "태양 폭발 예보 대시보드"}) == []
    me.post("/cases", FULL)
    call(people.other).post("/cases", FULL)
    assert seen[1:] == [[known], []]
    with db.tx() as t:  # 같은 사람이라도 여럿이 함께 쓰는 공개 체험 계정이면 가져오지 않는다
        login = t.scalar("SELECT login_id FROM app_credential WHERE user_id = 1")
        if login is None:
            login = "guest"
            t.run("INSERT INTO app_credential (user_id, login_id, password_hash, updated_at) VALUES (1, 'guest', 'x', '2026-12-23 00:00:00')")
        settings.put(t, "guest.login_id", login, 1)
    with db.read() as r:
        assert places.confirmed(r, 1, FULL) == []


def past(slot, site, want, n=1, name="이름", line=None):
    return {"slot_id": slot, "site": site, "candidate_id": n, "cand_name": name, "title_line": line, "want": want}


SUN = {"want": "태양 폭발 예보 대시보드", "cannot": "화분"}


@pytest.mark.parametrize("row, there", [
    (past(4, "sun.example.org", "태양 사진을 날짜별로 모으기"), True), (past(4, "sun.example.org", "다른 일", line="태양폭발 기록"), True),
    (past(4, "pot.example.org", "화분에 물 줄 날 알리기"), False), (past(4, "bus.example.org", "버스 도착 예보 대시보드"), False),
    (past(5, "github.com", "태양 폭발 보기"), False), (past(5, "api.github.com", "태양 폭발 보기"), False),
    (past(2, "www.openalex.org", "태양 폭발 보기"), False), (past(6, "huggingface.co", "태양 폭발 보기"), False)])
def test_past_places_must_fit_this_purpose(row, there):
    """흔한 말(예보, 대시보드)만 겹치는 것과 늘 찾는 자료원은 올리지 않는다."""
    assert bool(places.fitting([row], SUN, places.ALWAYS)) is there


def test_one_past_place_for_each_slot():
    found = places.fitting([past(4, "a.org", "태양", 1), past(4, "b.org", "태양", 2), past(4, "b.org", "태양", 3), past(5, "a.org", "태양", 4)], SUN, set())
    assert [(p["slot_id"], p["site"], p["picked"]) for p in found] == [(4, "b.org", 2), (5, "a.org", 1)]


def test_past_places_are_not_called_field_places(monkeypatch):
    """모델이 앞 조사의 곳을 분야 고유라고 적어도 '앞 조사'로 보인다."""
    good = REPLIES["scope_draft"]

    def answer(d):
        got = good(d)
        got["items"][1] |= {"generality": "domain", "site_name": "해 보기", "link_url": "https://sun.example.org/"}
        return got
    monkeypatch.setitem(REPLIES, "scope_draft", answer)
    only_data = [{"slot_id": 4, "slot_name": "데이터"}]
    made = draft.make(engine_recipe.of_label("sd@repo"), SUN, [], only_data, [{"slot_id": 4, "site": "sun.example.org", "picked": 1}])
    assert [i["look_for"].split("]")[0] for i in made.items] == ["[범용", "[앞 조사"]


# --- 우주 분야의 볼 곳 목록 -------------------------------------------------------

LISTED = engine_home.newest("places")
SPACE_IDEA = FULL | {"want": "인공위성이 서로 가까워지는 때 미리 알기"}
SUN_IDEA = FULL | {"want": "태양 폭발 예보 대시보드"}  # 0.1.13 에서 우주 볼 곳이 하나도 나오지 않은 것


def test_space_places_reach_the_scope_and_the_research(me, db, web):
    n = me.post("/cases", SPACE_IDEA).json()["case_id"]
    items = me.get(f"/cases/{n}/scope").json()["items"]
    listed = {url: name for _, name, url, *_ in LISTED.SPACE}
    mine = [i for i in items if i["link_url"] in listed]
    assert {rows(db, "SELECT slot_id FROM scope_item WHERE item_no = %s", i["item_no"])[0]["slot_id"] for i in mine} == {
        slots.home(p[0], set(range(2, 16))) for p in LISTED.SPACE}
    assert not any(i["is_guess"] for i in mine) and all(i["site_name"] == listed[i["link_url"]] for i in mine)

    data = next(i for i in mine if i["link_url"] == "https://celestrak.org/")  # 위성을 말하면 위성 궤도 자료가 별과 은하 자료(MAST)보다 앞이다
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i is data} for i in items]})
    me.post(f"/cases/{n}/scope/approve")
    run(research_loop)
    assert data["link_url"] in web.urls()
    # 보관소는 그 자체가 후보가 되어 출처 경로까지 이어진다
    [archive] = rows(db, "SELECT candidate_id, generality FROM candidate WHERE cand_name = 'CelesTrak'")
    assert archive["generality"] == "domain"
    assert me.get(f"/candidates/{archive['candidate_id']}/trace").json()["page_url"] == data["link_url"]


def test_other_purposes_do_not_get_space_places(me, monkeypatch):
    seen, good = [], REPLIES["scope_draft"]
    monkeypatch.setitem(REPLIES, "scope_draft", lambda d: seen.append(d["field_places"]) or good(d))
    me.post("/cases", FULL)
    me.post("/cases", FULL | {"cannot": "위성 자료는 쓰지 않음"})
    me.post("/cases", SPACE_IDEA)
    me.post("/cases", SUN_IDEA)
    assert seen[:2] == [[], []] and [len(s) for s in seen[2:]] == [len(LISTED.SPACE)] * 2
    assert "SunPy" in {p["site_name"] for p in seen[3]}


def test_space_list_follows_the_document():
    """목록의 주소는 모두 조사 문서에서 [확인]이고 가입이 필요 없는 줄에 있다."""
    docs = [Path(__file__).parents[4] / "docs/research" / name for name in ("분야부품_우주_새판_2026-12-16.md", "우주_주요논문_셋업항목_2026-12-23.md")]
    if not docs[0].exists():
        pytest.skip("저장소의 docs 가 없는 곳에서 돌림")
    # 확인한 표의 줄만(앞이 차례 번호인 여덟 칸). 두 문서에 다 있으면 나중에 확인한 것을 본다
    lines = [x for doc in docs for x in doc.read_text(encoding="utf-8").splitlines() if re.match(r"\| \d+ \|", x) and x.count(" | ") >= 7 and "http" in x]
    for slot, name, url, look, fits in LISTED.SPACE:
        *_, line = [x for x in lines if re.search(re.escape(url.rstrip("/")) + r"/?(\s|$)", x.split("|")[4])]
        login = line.split("|")[7].replace("AI 도구만 무료 계정 필요", "")  # 표를 보고 받는 데는 필요 없음(Exoplanet Archive)
        assert "[확인]" in line.split("|")[8] and "계정 필요" not in login, name
        assert slot in LISTED.SLOT and look and fits and url.startswith("https://")
    assert len({p[2] for p in LISTED.SPACE}) == len(LISTED.SPACE) and LISTED.LISTS <= {p[2] for p in LISTED.SPACE}


def test_every_slot_has_general_places_to_choose_from():
    """번호로만 고르게 하는 길은 목록이 얇으면 고를 것이 없다. 자리마다 셋은 있고, 맞는 목적이 적혀 있다."""
    for n in LISTED.SLOT:
        assert sum(p[0] == n for p in LISTED.GENERAL) >= 3, n
    assert all(len(p) == 5 and all(p) and p[2].startswith("https://") for p in LISTED.GENERAL)
    assert len({p[2].rstrip("/") for p in LISTED.GENERAL}) == len(LISTED.GENERAL)


def test_other_fields_reach_the_scope_but_not_the_space_setup(me, db, monkeypatch):
    """교통 이야기에는 교통 볼 곳이 나오고, 우주의 셋업 층은 붙지 않는다."""
    fields, seen, good = engine_home.newest("places_fields"), [], REPLIES["scope_draft"]
    monkeypatch.setitem(REPLIES, "scope_draft", lambda d: seen.append(d["field_places"]) or good(d))
    n = me.post("/cases", FULL | {"want": "버스가 언제 오는지 알려 주는 화면"}).json()["case_id"]
    assert {p["link_url"] for p in seen[0]} == {p[2] for p in fields.TRANSIT}
    from fogmap_web.modules.m03_scope import field_places
    with db.read() as d:
        assert field_places.layers_for(d, n) == frozenset()
    assert fields.PICKABLE < field_places.pickable()


def test_trade_places_reach_the_scope_and_the_research(me, db, web):
    """무역의 목적 글 하나로 범위안과 조사까지. 세관의 판정 사례 검색(CROSS, EBTI)은 어디에도 나오지 않는다(결정 091)."""
    from fogmap_web.modules.m03_scope import field_places
    listed, idea = {p[2]: p for p in engine_home.newest("places_fields").TRADE}, FULL | {"want": "나라별 수출입 통계를 그래프로 보기"}
    given = {p["link_url"] for p in field_places.matching(idea)}  # 고르는 모델에게 넘기는 목록 전체
    assert given == set(listed)
    n = me.post("/cases", idea).json()["case_id"]
    items = me.get(f"/cases/{n}/scope").json()["items"]
    mine = [i for i in items if i["link_url"] in listed]
    assert {rows(db, "SELECT slot_id FROM scope_item WHERE item_no = %s", i["item_no"])[0]["slot_id"] for i in mine} == {p[0] for p in listed.values()}
    assert not any(i["is_guess"] for i in mine) and all(i["site_name"] == listed[i["link_url"]][1] for i in mine)
    with db.read() as d:
        assert field_places.layers_for(d, n) == frozenset()  # 우주의 셋업 층은 붙지 않는다

    data = next(i for i in mine if listed[i["link_url"]][0] == 4)
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i is data} for i in items]})
    me.post(f"/cases/{n}/scope/approve")
    run(research_loop)
    assert data["link_url"] in web.urls()
    assert one(db, "SELECT COUNT(*) FROM candidate WHERE cand_name = %s", data["site_name"]) == 1
    assert [u for u in (*given, *web.urls()) if "rulings.cbp.gov" in u or "/ebti" in u] == []
