"""논문 목록의 검색 아껴 쓰기: 저장해 두고 다시 쓰기와 자리마다의 몫 (결정 077 끝의 ②·③)."""
import datetime
import json
from collections import Counter
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from research_kit import FULL, one, rows, run
from test_known_first import GENERAL_9, seen

from fogmap_web.db import read, tx
from fogmap_web.integrations import engine_recipe
from fogmap_web.integrations.llm import fake
from fogmap_web.modules.m04_collect import paper_cache
from fogmap_web.worker import extra_loop, name_check, recheck, research_loop, thrift, wording

DAY = datetime.timedelta(days=1)
TOPICS = {1: "practice", 2: "algorithm", 3: "ecology", 9: "metric", 12: "fundamental"}


@pytest.fixture
def papers(web, monkeypatch):
    """물음마다 다른 논문을 주는 목록. 물은 말들을 돌려준다."""
    asked, real = [], type(web).__call__

    class Net:
        answer = None

        def __call__(self, request):
            url = urlsplit(str(request.url))
            if request.headers["host"] != "api.openalex.org" or url.path != "/works":
                return real(web, request)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            asked.append(q["search"])
            if self.answer is not None:
                return self.answer
            base = 1000 * len(asked)
            return httpx.Response(200, json={"results": [
                {"id": f"https://openalex.org/W{base + n}", "display_name": f"plant watering {q['search']} {base + n}", "publication_year": 2024,
                 "type": "article"} for n in range(int(q["per-page"]))]})
    net = Net()
    monkeypatch.setattr(research_loop.fetcher, "_client", httpx.Client(transport=httpx.MockTransport(net)))
    net.asked = asked
    return net


def begin(client, slots, per_slot=1):
    """자리마다 볼 곳을 per_slot 개까지 남긴 조사 건."""
    n = client.post("/cases", FULL).json()["case_id"]
    with read() as r:
        items, left = r.all("SELECT i.item_no, i.slot_id FROM scope_item i JOIN scope_plan p ON p.scope_id = i.scope_id WHERE p.case_id = %s ORDER BY i.item_no", n), Counter()
    keep = []
    for i in items:
        slot = i["slot_id"]
        if slot in slots and left[slot] < per_slot:
            left[slot] += 1
            keep.append(i["item_no"])
    client.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i["item_no"] in keep} for i in items]})
    assert keep and client.post(f"/cases/{n}/scope/approve").status_code == 200
    return n


def say(monkeypatch, *queries):
    monkeypatch.setitem(fake.REPLIES, "search_queries", lambda _: {"queries": list(queries), "alias_no": -1, "alias_query": "", "purpose": ["plant", "watering"]})


def told(db, n):
    """볼 곳마다의 물음. 놓친 것을 이름으로 찾은 것(recheck)은 뺀다."""
    return [(r["query_text"], r["reason"].partition(" - ")[2]) for r in rows(
        db, "SELECT query_text, reason FROM research_event WHERE case_id = %s AND event_kind = 'search' AND site = 'openalex.org' AND reason LIKE %s ORDER BY event_id", n, "범위안%")]


def found(db, n):
    return {r["page_url"] for r in rows(db, "SELECT page_url FROM research_event WHERE case_id = %s AND event_kind = 'collect' AND site = 'openalex.org'", n)}


TODAY = f"{datetime.datetime.now(thrift.KST):%Y-%m-%d}"


# --- 저장해 두고 다시 쓰기 -------------------------------------------------------------

def test_another_case_uses_what_is_kept(me, web, db, papers, monkeypatch):
    say(monkeypatch, "Plant watering schedule")
    first = begin(me, {14})
    run(research_loop)
    say(monkeypatch, "schedule WATERING plant")  # 대소문자와 차례만 다름
    second = begin(me, {14})
    run(research_loop)
    assert papers.asked[0] == "Plant watering schedule" and "schedule WATERING plant" not in papers.asked and len(set(papers.asked)) == len(papers.asked) and found(db, first) == found(db, second) != set()
    assert told(db, first) == [("Plant watering schedule", "")]
    assert told(db, second) == [("schedule WATERING plant", f"저장해 둔 결과를 씀, 받은 날 {TODAY}")]


def test_nothing_about_who_or_what_is_kept(me, web, db, papers, monkeypatch):
    say(monkeypatch, "Plant watering schedule")
    begin(me, {14})
    run(research_loop)
    row = rows(db, "SELECT * FROM paper_search WHERE ask_hash = %s", paper_cache.ask_hash("plant watering schedule", thrift.WIDE))[0]
    assert set(row) == {"ask_hash", "works", "work_count", "received_at"} and len(row["ask_hash"]) == 64
    assert row["work_count"] == thrift.WIDE and all(len(w) == 4 for w in json.loads(row["works"]))
    assert FULL["want"] not in json.dumps(row, default=str, ensure_ascii=False)


@pytest.mark.parametrize("works, days, kept", [([["u", "t", 2024, "article"]], 29, True), ([["u", "t", 2024, "article"]], 30, False), ([], 0.9, True), ([], 1, False)])
def test_how_long_it_is_kept(me, db, works, days, kept):
    paper_cache.put("a b", 25, works)
    with tx() as t:
        t.run("UPDATE paper_search SET received_at = %s", paper_cache.now() - days * DAY)
    assert (paper_cache.get("B a", 25) is not None) is kept and paper_cache.get("a b", 5) is None
    with tx() as t:
        paper_cache.sweep(t)
    assert one(db, "SELECT COUNT(*) FROM paper_search") == int(kept)


@pytest.mark.parametrize("answer", [httpx.Response(500), httpx.Response(200, text="{}"), httpx.Response(200, text="<html>"),
                                    httpx.Response(429, json={"reason": "daily_budget"}, headers={"retry-after": "60000"})])
def test_a_failure_is_not_kept(me, web, db, papers, monkeypatch, answer):
    papers.answer = answer
    say(monkeypatch, "plant watering schedule")
    begin(me, {14})
    run(research_loop)
    assert papers.asked and one(db, "SELECT COUNT(*) FROM paper_search") == 0


def test_a_store_that_cannot_write_does_not_stop_the_research(me, web, db, papers, monkeypatch):
    monkeypatch.setattr(paper_cache, "tx", lambda: (_ for _ in ()).throw(OSError()))
    say(monkeypatch, "plant watering schedule")
    assert (n := begin(me, {14})) and run(research_loop) and found(db, n)


# --- 줄이기 --------------------------------------------------------------------------

@pytest.mark.parametrize("one_, other, same", [
    ("lunar crater detection", "Craters lunar identification methods", True),
    ("machine learning lunar crater detection", "deep learning lunar crater recognition", True),
    ("lunar crater detection from orbital imagery", "automated orbital lunar crater detection", True),
    ("lunar crater detection", "lunar crater detection metric", False),  # 지표 자리가 찾을 것
    ("lunar crater detection", "deep learning lunar crater detection", False),
    ("lunar crater detection", "lunar crater mapping", False), ("detection", "recognition", False), ("달 표면 탐지", "달 표면 감지", False),
    ("달 표면", "표면 달", True)])
def test_which_questions_are_nearly_the_same(one_, other, same):
    assert thrift.near(one_, other) is same is thrift.near(other, one_)


@pytest.mark.parametrize("used, others, got", [(0, 0, 2), (0, 1, 2), (0, 2, 1), (0, 5, 1), (2, 0, 1), (2, 3, 1), (3, 0, 0), (9, 0, 0)])
def test_the_share_of_one_place(used, others, got):
    assert thrift.share(used, others, 2) == got


def test_a_near_question_in_another_slot_takes_the_next_ones(me, web, db, papers, monkeypatch):
    wordings = iter([["plant watering detection"], ["watering plants identification methods"]])
    monkeypatch.setitem(fake.REPLIES, "search_queries", lambda _: {"queries": next(wordings), "alias_no": -1, "alias_query": "", "purpose": ["plant", "watering"]})
    n = begin(me, {14, 3})
    run(research_loop)
    assert papers.asked[0] == "plant watering detection" and "watering plants identification methods" not in papers.asked and len(found(db, n)) == 10  # 5개씩 서로 다른 것
    assert told(db, n)[1] == ("plant watering detection", f"앞에서 거의 같은 것을 물어 저장해 둔 결과를 씀, 받은 날 {TODAY}")


def test_a_near_question_is_asked_when_the_first_one_failed():
    p = thrift.Papers(asked=[("plant watering detection", "가")], left=1)
    assert p.reuse("watering plants identification", "나", 5) is None


def test_the_other_name_gets_its_turn():
    plain, other = (["plant"], ""), (["soil moisture"], research_loop.OTHER_NAME + "x")
    assert thrift.best_first([plain, other], research_loop.OTHER_NAME, True)[0] == other
    assert thrift.best_first([plain, other], research_loop.OTHER_NAME, False)[0] == plain


def test_the_clearer_question_is_asked_when_only_one_can_be():
    weak, clear = (["real-time notification"], ""), (["detecting lunar craters"], "")
    assert thrift.best_first([weak, clear], research_loop.OTHER_NAME, False) == [clear, weak]


def test_when_the_share_is_used_up_the_closest_question_gives_the_rest():
    works = {q: [[f"{q}{n}", "x", 2024, "article"] for n in range(25)] for q in ("real-time", "lunar crater detection", "lunar rover")}
    p = thrift.Papers([("real-time", "개념"), ("lunar crater detection", "방법"), ("lunar rover", "개념")], left=0,
                      get=lambda q, n: (works[q], datetime.datetime(2026, 12, 23)) if q in works else None)
    got = p.reuse("lunar crater impact history", "개념", 5)
    assert got.query == "lunar crater detection" and got.note == "이 자리의 검색 몫을 다 써서 저장해 둔 결과를 씀, 받은 날 2026-12-23"
    assert p.reuse("lunar vehicle", "개념", 5).query == "lunar rover"  # 비슷하면 같은 자리 먼저


KEY = "soil moisture guide"


def test_a_missed_name_is_looked_for_in_what_is_kept_first(web):
    kept = {"a": [["https://openalex.org/W9", "Soil Moisture: Guide", 2020, "article"]]}
    p = thrift.Papers([("a", "가")], left=0, get=lambda q, n: (kept[q], datetime.datetime(2026, 12, 23)) if q in kept else None)
    events = recheck.look_for(web.fetcher(), KEY, {2}, p)
    assert (events[-1]["kind"], events[-1]["url"]) == ("rescue", "https://openalex.org/W9")
    assert events[-2]["query"] == "a" and thrift.KEPT in events[-2]["reason"]
    assert not [u for u in web.urls() if "openalex" in u]


@pytest.mark.parametrize("left, told_, asked, blocked", [(1, False, 1, 0), (0, False, 0, 1), (0, True, 0, 0)])
def test_a_missed_name_uses_only_what_is_left(web, left, told_, asked, blocked):
    events = recheck.look_for(web.fetcher(), KEY, {2}, thrift.Papers(left=left, told=told_))
    assert len([u for u in web.urls() if "openalex" in u]) == asked
    assert [e["reason"] for e in events if e["kind"] == "blocked"] == [thrift.NO_NAMES] * blocked


def whole(me, db, monkeypatch, papers):
    """논문을 찾는 다섯 자리에 볼 곳을 있는 만큼 두고, 볼 곳마다 다른 물음 둘. (조사 건, 볼 곳 수)"""
    count = iter(range(1000))

    def reply(data):
        words = "alpha bravo carbon delta ember fossil garnet harbor island jasper kelp lagoon marble nectar opal pollen quartz raven saffron tundra".split()
        k = next(count)
        return {"queries": [f"plant watering {words[k % 20]}", f"plant watering {words[k % 20]} {words[(k + 7) % 20]}"], "alias_no": -1, "alias_query": "",
                "purpose": ["plant", "watering"]}
    monkeypatch.setitem(fake.REPLIES, "search_queries", reply)
    n = begin(me, set(TOPICS), 9)
    run(research_loop, 500)
    return n, one(db, "SELECT COUNT(DISTINCT reason) FROM research_event WHERE case_id = %s AND event_kind = 'search'", n)


def test_one_case_asks_fifteen_times_at_most_and_loses_no_candidates(me, web, db, papers, monkeypatch):
    with monkeypatch.context() as before:  # 줄이기 전과 같은 셈
        before.setattr(thrift, "SLOT_MOST", 99)
        before.setattr(thrift, "near", lambda a, b: False)
        old, _ = whole(me, db, before, papers)
        many = len(papers.asked)
    with tx() as t:
        t.run("DELETE FROM paper_search")
    papers.asked.clear()
    new, _ = whole(me, db, monkeypatch, papers)
    assert len(papers.asked) <= 15 and len(papers.asked) < many
    assert len(found(db, new)) >= len(found(db, old)) > 0
    slots = "SELECT DISTINCT c.slot_id FROM candidate c WHERE c.case_id = %s ORDER BY c.slot_id"
    assert rows(db, slots, new) == rows(db, slots, old)
    per_slot = Counter(r["field_label"] for r in rows(db, "SELECT field_label, reason FROM research_event WHERE case_id = %s AND event_kind = 'search' "
                                                          "AND site = 'openalex.org'", new) if thrift.KEPT not in r["reason"])
    assert max(per_slot.values()) <= thrift.SLOT_MOST


# --- 모델이 아는 것을 이름으로 찾기(#354)도 같은 저장소와 같은 몫을 쓴다 ---------------------------------

def draft(monkeypatch, names):
    """names: 볼 곳 번호 → 확인이 필요한 이름들"""
    monkeypatch.setitem(fake.REPLIES, "known_draft", lambda d: {"items": [
        {"item_no": i, "name": x, "note": "설명", "kind": "paper", "depends_on": [], "unsure": False} for i, some in names.items() for x in some]})


def needed(client, numbers):
    n = client.post("/cases", {**FULL, "research_mode": "needed"}).json()["case_id"]
    items = client.get(f"/cases/{n}/scope").json()["items"]
    client.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": numbers(i)} for i in items]})
    assert client.post(f"/cases/{n}/scope/approve").status_code == 200
    return n


def by_name(db, n):
    return [r["reason"] for r in rows(db, "SELECT reason FROM research_event WHERE case_id = %s AND event_kind = 'search' AND site = 'openalex.org' "
                                          "AND reason LIKE %s ORDER BY event_id", n, "모델이 아는 것을%")]


def test_a_known_name_uses_what_another_case_kept(me, web, db, papers, monkeypatch):
    draft(monkeypatch, {GENERAL_9: ["Zebra Planner"]})
    first = needed(me, lambda i: i["item_no"] == GENERAL_9)
    run(research_loop)
    second = needed(me, lambda i: i["item_no"] == GENERAL_9)
    run(research_loop)
    assert papers.asked.count("Zebra Planner") == 1
    assert by_name(db, first) == ["모델이 아는 것을 이름으로 찾음: zebra planner"]
    assert by_name(db, second) == [f"모델이 아는 것을 이름으로 찾음: zebra planner - 다시 씀: 저장해 둔 결과를 씀, 받은 날 {TODAY}"]
    assert [i["looked"] for n in (first, second) for i in seen(me, n)["items"]] == ["by_name"] * 2


def test_a_known_name_in_what_is_kept_is_taken_without_asking(web):
    works = [["https://openalex.org/W9", "Zebra: Planner", 2020, "article"]]
    p = thrift.Papers([("a", "가")], left=0, get=lambda q, n: (works, datetime.datetime(2026, 12, 23)) if q == "a" else None)
    search, collect = name_check.look_for(web.fetcher(), {"slot_id": 2, "name": "Zebra Planner"}, "가", set(), p)
    assert (collect["kind"], collect["url"], search["query"]) == ("collect", "https://openalex.org/W9", "a")
    assert not [u for u in web.urls() if "openalex" in u]


def test_known_names_stay_inside_the_fifteen_and_say_so(me, web, db, papers, monkeypatch):
    words = "alpha bravo carbon delta ember fossil garnet harbor island jasper kelp lagoon marble nectar opal pollen quartz raven saffron tundra".split()
    count = iter(range(1000))

    def reply(data):
        k = next(count)
        return {"queries": [f"plant watering {words[k % 20]}", f"plant watering {words[(k + 7) % 20]} {words[(k + 3) % 20]}"], "alias_no": -1, "alias_query": "",
                "purpose": ["plant", "watering"]}
    monkeypatch.setitem(fake.REPLIES, "search_queries", reply)
    monkeypatch.setitem(fake.REPLIES, "known_draft", lambda d: {"items": [
        {"item_no": p["item_no"], "name": f"Zebra {words[p['item_no'] % 20]} {k}", "note": "설명", "kind": "paper", "depends_on": [], "unsure": False}
        for p in d["places"] for k in ("one", "two")]})
    n = needed(me, lambda i: (i["item_no"] + 1) // 2 in {1, 2, 3, 9})  # 자리마다 두 줄. 네 자리가 셋씩 열둘을 쓰고 셋이 남음
    run(research_loop, 500)
    assert len(papers.asked) == thrift.CASE_MOST  # 자리들이 쓰고 남은 만큼만 이름으로 물음
    asked = {q for q in papers.asked if q.startswith("Zebra")}
    assert 0 < len(asked) < name_check.FIRST_MOST
    limited = [i for i in seen(me, n)["items"] if i["looked"] == "limited"]
    assert limited and {i["limited_why"] for i in limited} == {thrift.NO_NAME} and not asked & {i["name"] for i in limited}
    assert one(db, "SELECT COUNT(*) FROM research_event WHERE case_id = %s AND event_kind = 'blocked_rate' AND reason = %s", n, thrift.NO_NAME) == 1
    with read() as r:  # 묻지 않은 이름을 이미 보낸 물음으로 치지 않는다
        assert not {frozenset(i["name"].lower().split()) for i in limited} & {key[2] for key in research_loop._sent(r, n)}

    papers.asked.clear()  # 사람이 맡기면 그 추가 조사의 몫으로 찾는다. 첫 조사가 몫을 다 썼어도 된다
    assert me.post(f"/cases/{n}/known/check", {"known_nos": [limited[0]["known_no"]]}).status_code == 202
    run(extra_loop, 500)
    assert papers.asked.count(limited[0]["name"]) == 1 and len(papers.asked) <= thrift.CASE_MOST
    assert {i["known_no"]: i["looked"] for i in seen(me, n)["items"]}[limited[0]["known_no"]] == "by_name"
