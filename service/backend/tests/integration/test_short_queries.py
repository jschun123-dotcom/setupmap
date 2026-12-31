"""저장소·자료·모델 검색어를 짧게, 0건이면 줄여 다시, 맞는 것부터 읽기, 설치할 수 있는지 (12-22 달 충돌구 조사에서 검색 27번이 모두 0건)."""
from collections import Counter
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from research_kit import FULL, one, rows, run

from fogmap_web.integrations import engine_recipe, judge_client
from fogmap_web.integrations.llm import fake
from fogmap_web.worker import research_loop, wording

RECIPE = engine_recipe.of_label("sd@repo")
MOON = {"want": "달 새 충돌구 탐지 서비스"}
P = ["lunar", "crater"]
LONG = ["NASA Lunar Reconnaissance Orbiter (LRO) impact crater mapping techniques", "impact crater identification software for lunar surface images"]


# --- 다듬기 -------------------------------------------------------------------

@pytest.mark.parametrize("query, words", [
    (LONG[0], {"lunar", "crater", "impact"}), (LONG[1], {"lunar", "crater", "impact"}), ("lunar crater detection dataset", {"lunar", "crater", "detection"}),
    ("달 충돌구 찾는 프로그램", set()), ("open source software tools", set()), ("deep learning image detection", set()), ("ESA craters (2020) 자료", {"craters"})])
def test_queries_are_three_clear_english_words(query, words):
    got = wording.short(query, P)
    assert {w.lower() for w in got} == words and len(got) <= 3


def test_words_are_dropped_from_the_least_important():
    assert wording.shrink(["lunar", "crater", "detection"]) == ["lunar", "crater"]
    assert wording.shrink(["lunar", "crater"]) == ["crater"] and wording.shrink(["crater"]) == []
    assert wording.shrink(["crater", "classification"]) == ["crater"]  # 길어도 어느 일에나 붙는 말은 남기지 않는다


def test_named_missions_go_but_purpose_words_stay():
    assert wording.short("Lunar Reconnaissance Orbiter (LRO) craters") == ["craters"]
    assert "Lunar" in wording.short("Lunar Reconnaissance Orbiter (LRO) craters", ["lunar"])


@pytest.mark.parametrize("query, ok", [("ai ethics guidelines for space applications", False), ("collaborative project management tools e g asana jira", False),
                                       ("Craters on the Moon", True), ("달 충돌구", True)])
def test_queries_without_a_purpose_word_are_off_topic(query, ok):
    assert wording.about(query, wording.purpose_words(["lunar craters", "space", "detection", "NASA"])) is ok


# --- 찾기 ---------------------------------------------------------------------

@pytest.fixture
def search(web, monkeypatch):
    """(저장소·자료에 있는 낱말들, 모델의 답)으로 한 자리를 찾는다. 있는 낱말만으로 된 검색어일 때 하나가 나온다."""
    def go(slot, have, said, english=()):
        asked, model = [], []

        def answer(request):
            url = urlsplit(str(request.url))
            q = parse_qs(url.query).get("q") or parse_qs(url.query).get("search")
            if q:
                asked.append((request.headers["host"], q[0]))
                hit = {w.lower() for w in q[0].split()} <= have
                if request.headers["host"] == "api.github.com":
                    return httpx.Response(200, json={"items": [{"full_name": "demo/found", "description": "x"}] if hit else []})
                if request.headers["host"] == "huggingface.co":
                    return httpx.Response(200, json=[{"id": "demo/found", "gated": False}] if hit else [])
            return web(request)

        def reply(data):
            model.append(data)
            return {"english": list(english)} if "slot" in data else {"queries": [], "alias_no": -1, "alias_query": "", "purpose": [], **said}
        f = web.fetcher()
        f._client = httpx.Client(transport=httpx.MockTransport(answer), follow_redirects=False)
        monkeypatch.setattr(research_loop, "fetcher", f)
        monkeypatch.setitem(fake.REPLIES, "search_queries", reply)
        item = {"item_no": 7, "slot_id": slot, "slot_name": "자리", "site_name": "곳", "look_for": "[범용] x", "link_url": None}
        return research_loop._search(RECIPE, item, MOON, ["다른 이름"]), asked, model
    return go


def queries(events, site="github.com"):
    return [(e["query"].lower(), "줄여" in e["reason"]) for e in events if e["kind"] == "search" and e["site"] == site]


def test_zero_results_are_searched_again_with_fewer_words_and_recorded(search):
    events, asked, _ = search(5, {"lunar", "crater"}, {"queries": ["lunar crater detection"], "purpose": P})
    assert queries(events) == [("lunar crater detection", False), ("lunar crater", True)]
    assert [q.lower() for _, q in asked] == ["lunar crater detection", "lunar crater"]  # 물은 그대로 적는다
    assert all(e["reason"].startswith("범위안의 볼 곳 7") for e in events if e["kind"] == "search")
    assert [e["name"] for e in events if e["kind"] == "collect"] == ["found"] and sum(e.get("tokens", 0) > 0 for e in events) == 1


def test_there_is_a_limit_to_trying_again(search):
    events, _, _ = search(5, set(), {"queries": ["lunar robbins catalog", "crater ejecta depth"], "purpose": P})
    got = queries(events)
    assert sum(again for _, again in got) == research_loop.FEWER == 2 and len(got) == 2 + 2
    assert len({frozenset(q.split()) for q, _ in got}) == len(got)  # 같은 낱말로 두 번 묻지 않는다


def test_once_something_is_found_later_queries_are_not_shortened(search):
    events, _, _ = search(5, {"lunar", "crater"}, {"queries": ["lunar crater", "crater robbins catalog"], "purpose": P})
    assert queries(events) == [("lunar crater", False), ("crater robbins catalog", False)]


def test_each_place_has_its_own_limit(search):
    events, _, _ = search(4, {"crater"}, {"queries": ["lunar crater detection"], "purpose": P})
    for site in ("huggingface.co", "github.com"):
        assert [q for q, _ in queries(events, site)] == ["lunar crater detection", "lunar crater", "crater"]


def test_korean_only_is_asked_again_in_english(search):
    events, _, model = search(5, {"lunar", "crater"}, {"queries": ["달 충돌구 탐지"]}, english=["lunar", "crater"])
    assert queries(events) == [("lunar crater", False)] and len(model) == 2 and set(model[1]) == {"inputs", "slot"}


def test_without_any_english_the_place_is_marked_and_not_searched(search):
    events, asked, _ = search(5, set(), {"queries": ["달 충돌구"]}, english=["충돌구"])
    assert asked == [] and [e["kind"] for e in events] == ["blocked"] and "영어 검색어를 만들지 못함" in events[0]["reason"]


def test_off_topic_queries_are_replaced_by_the_purpose(search):
    events, _, _ = search(11, {"lunar", "crater"}, {"queries": ["ai ethics guidelines for space applications"], "purpose": P})
    assert queries(events) == [("lunar crater", False)]


def test_papers_keep_their_long_words(search):
    events, _, model = search(2, set(), {"queries": [LONG[1], "asana jira"], "purpose": P})
    assert [q for q, _ in queries(events, "openalex.org")] == [LONG[1].lower()] and len(model) == 1


# --- 읽는 차례 -----------------------------------------------------------------

def test_without_the_judge_the_closest_title_is_read_first(monkeypatch):
    def down(*_):
        raise judge_client.JudgeDown()
    monkeypatch.setattr(judge_client, "rank", down)
    asked = wording.asked_words(["lunar crater detection", "lunar crater", "crater", "lunar surface robots"])
    names = ["A Survey of Space Robots", "Deep Learning in Medicine", "Lunar crater identification via deep learning", "달 충돌구 목록"]
    left = [{"candidate_id": n, "cand_name": name, "page_url": f"https://a.org/{n}", "title_line": None} for n, name in enumerate(names)]
    got = [c["cand_name"] for c in research_loop._order({"slot_id": 2, "left": left, "asked": asked}, {"want": "달 충돌구 탐지"})]
    assert got[0] == names[2] and got[-1] == names[1]
    assert [c["candidate_id"] for c in research_loop._order({"slot_id": 2, "left": left, "asked": Counter()}, {})] == [0, 1, 2, 3]  # 가릴 것이 없으면 찾은 차례


# --- 설치할 수 있는지 -------------------------------------------------------------

REPO = "https://github.com/demo/plant-calendar"


@pytest.mark.parametrize("links, kinds", [({"Source": REPO + ".git"}, ["pypi.org", "github.com"]), ({"Source": "https://github.com/other/plant-calendar"}, ["github.com"]),
                                          (None, ["github.com"]), (404, ["github.com"]), (500, ["github.com"])])
def test_package_counts_only_when_it_points_back_to_the_repository(web, links, kinds):
    web.pypi["plant-calendar"] = links if links is not None else {}
    group = {"slot_id": 5, "opened": 0, "asked": Counter(), "left": [{"candidate_id": 1, "cand_name": "plant-calendar", "page_url": REPO}]}
    events = research_loop._open(RECIPE, group, MOON)
    assert [e["site"] for e in events] == kinds and events[-1]["url"] == REPO  # 판정은 마지막에 연 저장소의 글을 읽는다
    assert len(research_loop._open(RECIPE, {**group, "slot_id": 4}, MOON)) == 1  # 라이브러리 자리만


def case_with_setup(me, web, installable):
    if installable:
        web.pypi["plant-calendar"] = {"Source": REPO}
    n = me.post("/cases", {**FULL, "research_mode": "all"}).json()["case_id"]
    items = me.get(f"/cases/{n}/scope").json()["items"]
    slot5 = [i["item_no"] for i in items if i["flow_stage"] == "build"][:1]
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i["item_no"] in slot5} for i in items]})
    assert me.post(f"/cases/{n}/scope/approve").status_code == 200
    run(research_loop)
    shelf = me.get(f"/cases/{n}/shelf").json()
    return n, shelf


def test_searches_show_in_the_flow_as_asked(me, web, db):
    n, _ = case_with_setup(me, web, True)
    asked = [r["query_text"] for r in rows(db, "SELECT query_text FROM research_event WHERE case_id = %s AND event_kind = 'search' AND site = 'github.com'", n)]
    shown = [s["text"] for s in me.get(f"/cases/{n}/flow").json()["sources"] if s["kind"] == "search" and s["site"] == "github.com"]
    assert asked and shown == asked and "plant watering" in asked
    assert one(db, "SELECT COUNT(*) FROM research_event WHERE case_id = %s AND page_url = 'https://pypi.org/project/plant-calendar/'", n) == 1
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "shelf"  # 엔진의 기록 검사도 통과
