"""자리를 찾은 것과 그 이름을 찾은 것을 가른다 (결정 063). 인터넷과 언어 모델은 가짜."""
import pytest
from research_kit import one, rows, run
from test_known_first import GENERAL_9, LIBRARY, begin, seen

from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.integrations.sources import Blocked, Found, github, openalex
from fogmap_web.modules.m03_scope import known_names
from fogmap_web.modules.m06_ledger import ingest
from fogmap_web.worker import extra_loop, name_check, research_loop

SPACE = "우주 탐사선 보이저의 궤도를 보고 싶음"


def says(monkeypatch, *names, item_no=LIBRARY, kind="tool"):
    monkeypatch.setitem(REPLIES, "known_draft", lambda d: {"items": [
        {"item_no": item_no, "name": n, "note": "설명", "kind": kind, "depends_on": [], "unsure": False} for n in names]})


@pytest.fixture
def hub(monkeypatch):
    """이름으로 물은 것에만 정한 답을 주는 저장소 찾기. answers: 물은 말 → 저장소 목록 또는 막힘"""
    answers, asked, real = {}, [], github.search

    def search(fetcher, query, limit):
        asked.append(query)
        got = answers.get(query)
        if isinstance(got, Blocked):
            raise got
        return real(fetcher, query, limit) if got is None else [Found(r.rpartition("/")[2], f"https://github.com/{r}", r, "github.com") for r in got]

    monkeypatch.setattr(github, "search", search)
    return type("Hub", (), {"answers": answers, "asked": asked})


def test_the_name_itself_is_searched_and_a_miss_says_so(me, web, monkeypatch, hub):
    says(monkeypatch, "Zebra Planner")
    hub.answers["Zebra Planner"] = []
    n = begin(me, "needed", LIBRARY)
    run(research_loop)
    [item] = seen(me, n)["items"]
    assert hub.asked.count("Zebra Planner") == 1  # 아끼기: 한 이름은 한 번
    assert (item["state"], item["looked"], item["limited_why"], item["similar"]) == ("searched", "by_name", None, [])
    assert me.post(f"/cases/{n}/known/check", {"known_nos": [item["known_no"]]}).status_code == 409


def test_same_name_becomes_a_candidate_and_is_opened(me, web, db, monkeypatch, hub):
    says(monkeypatch, "Zebra Planner")
    hub.answers["Zebra Planner"] = ["someone/other", "someone/zebra-planner"]
    n = begin(me, "needed", LIBRARY)
    run(research_loop)
    [item] = seen(me, n)["items"]
    assert (item["state"], item["page_url"], item["looked"]) == ("opened", "https://github.com/someone/zebra-planner", None)
    assert one(db, "SELECT COUNT(*) FROM candidate WHERE case_id = %s AND item_key = 'other'", n) == 0  # 이름이 다른 것은 후보로 넣지 않는다


def test_a_similar_name_is_shown_but_never_taken_as_the_same(me, web, db, monkeypatch, hub):
    says(monkeypatch, "NASA Zebra Toolkit")
    hub.answers["NASA Zebra Toolkit"] = ["someone/zebra"]
    n = begin(me, "needed", LIBRARY)
    run(research_loop)
    [item] = seen(me, n)["items"]
    assert (item["state"], item["looked"]) == ("searched", "by_name")
    assert item["similar"] == [{"name": "zebra", "url": "https://github.com/someone/zebra", "official": False, "same_name": False}]
    assert one(db, "SELECT COUNT(*) FROM candidate WHERE case_id = %s AND item_key = 'zebra'", n) == 0


def test_a_blocked_site_is_not_told_as_missing(me, web, db, monkeypatch, hub):
    says(monkeypatch, "Zebra Planner", "Yak Planner")
    for name in ("Zebra Planner", "Yak Planner"):
        hub.answers[name] = Blocked("blocked_rate", "하루 몫을 다 써서 못 봄", "github.com", limited=True)
    n = begin(me, "needed", LIBRARY)
    run(research_loop)
    items = seen(me, n)["items"]
    assert [(i["state"], i["looked"], i["limited_why"]) for i in items] == [("searched", "limited", "하루 몫을 다 써서 못 봄")] * 2
    assert one(db, "SELECT COUNT(*) FROM research_event WHERE case_id = %s AND event_kind = 'blocked_rate' AND reason = '하루 몫을 다 써서 못 봄'", n) == 1
    hub.answers["Zebra Planner"] = []  # 풀린 뒤 다시 맡길 수 있다
    assert me.post(f"/cases/{n}/known/check", {"known_nos": [items[0]["known_no"]]}).status_code == 202
    run(extra_loop)
    assert [i["looked"] for i in seen(me, n)["items"]] == ["by_name", "limited"]


def test_a_find_without_a_name_does_not_hide_a_blocked_site(me, web, db, monkeypatch, hub):
    """이름이 비어 뺀 것이 있던 곳은 막힌 곳이 아니다. 그 뒤에 정말 막히면 그대로 적는다(#511)."""
    says(monkeypatch, "Zebra Planner")
    hub.answers["Zebra Planner"] = Blocked("blocked_rate", "하루 몫을 다 써서 못 봄", "github.com", limited=True)
    faked = github.search
    monkeypatch.setattr(github, "search", lambda f, q, n: [*faked(f, q, n), Found(" ", "https://github.com/a/b", "", "github.com")])
    n = begin(me, "needed", LIBRARY)
    run(research_loop)
    told = [r["reason"] for r in rows(db, "SELECT reason FROM research_event WHERE case_id = %s AND event_kind = 'blocked_rate' AND site = 'github.com'", n)]
    assert any(t.startswith(ingest.NAMELESS) for t in told) and told.count("하루 몫을 다 써서 못 봄") == 1


def test_records_from_before_say_only_the_place_was_searched(me, web, db, monkeypatch, hub):
    says(monkeypatch, "Zebra Planner")
    monkeypatch.setattr(name_check, "next_item", lambda db, scope: None)  # 앞 판의 조사
    n = begin(me, "needed", LIBRARY)
    run(research_loop)
    [item] = seen(me, n)["items"]
    assert "Zebra Planner" not in hub.asked and (item["state"], item["looked"]) == ("searched", "by_place")
    assert me.post(f"/cases/{n}/known/check", {"known_nos": [item["known_no"]]}).status_code == 202


def test_first_research_asks_at_most_ten_names(me, web, monkeypatch, hub):
    monkeypatch.setattr(name_check, "FIRST_MOST", 2)
    names = ["Zebra One", "Zebra Two", "Zebra Three"]
    says(monkeypatch, *names)
    hub.answers.update({x: [] for x in names})
    n = begin(me, "needed", LIBRARY)
    run(research_loop)
    assert [x in hub.asked for x in names] == [True, True, False]
    assert [i["looked"] for i in seen(me, n)["items"]] == ["by_name", "by_name", "by_place"]


def test_a_place_for_papers_asks_only_the_paper_list(me, web, monkeypatch, hub):
    asked = []
    real = openalex.works
    monkeypatch.setattr(openalex, "works", lambda f, q, n: asked.append(q) or real(f, q, n))
    says(monkeypatch, "Zebra Planner", item_no=GENERAL_9, kind="paper")
    begin(me, "needed", GENERAL_9)
    run(research_loop)
    assert asked.count("Zebra Planner") == 1 and "Zebra Planner" not in hub.asked


def test_official_site_is_linked_only_in_its_own_field(me, web, db, monkeypatch, hub):
    says(monkeypatch, "SPICE", "NAIF SPICE")
    hub.answers["SPICE"] = []
    plain, space = begin(me, "needed", LIBRARY), begin(me, "needed", LIBRARY)
    with db.tx() as t:
        t.run("UPDATE case_input SET value = %s WHERE case_id = %s AND field = 'want'", SPACE, space)
    run(research_loop)
    page = {"name": "NAIF SPICE", "url": "https://naif.jpl.nasa.gov/naif/", "official": True}
    near, same = seen(me, space)["items"]
    assert near["similar"] == [{**page, "same_name": False}] and near["state"] != "opened"
    assert same["similar"] == [{**page, "same_name": True}] and same["state"] != "opened"
    assert not any(s["official"] for i in seen(me, plain)["items"] for s in i["similar"])  # 다른 분야의 SPICE 일 수 있다
    assert len(rows(db, "SELECT event_id FROM research_event WHERE case_id = %s AND query_text = 'NAIF SPICE'", space)) == 0  # 이미 아는 곳은 묻지 않는다


@pytest.mark.parametrize(("a", "b", "same"), [
    ("spice", "nasa spice toolkit", True), ("spice", "naif spice", True), ("spice", "spice", False), ("toolkit", "nasa toolkit", False),
    ("spice", "spice up your kitchen garden", False), ("moon map", "mars map", False), ("도구 모음", "도구", False)])
def test_near(a, b, same):
    assert known_names.near(a, b) is same and known_names.near(b, a) is same
