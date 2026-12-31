"""조사 작업 루프 (FR-016·019·020·030·080·083). 인터넷은 가짜, 언어 모델은 가짜 응답."""
import json
import threading
from collections import Counter

import httpx
import pytest
import research_kit
from research_kit import COMPARE, FULL, one, rows, start

from fogmap_web.db.connection import current
from fogmap_web.integrations import engine_recipe, engine_runner, judge_client
from fogmap_web.integrations.llm import LlmError
from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.modules.m06_ledger import ingest
from fogmap_web.worker import claim, research_loop

def run(limit=200):
    return research_kit.run(research_loop, limit)


def test_nothing_happens_before_the_scope_is_confirmed(me, web, db):
    me.post("/cases", FULL)
    risky = me.post("/cases", {**FULL, "want": "옛 글을 지우기"}).json()["case_id"]
    with db.tx() as t:  # 상태만 억지로 바꿔도 승인이 없으면 집지 않는다
        t.run("UPDATE research_case SET status = 'researching'")
        t.run("UPDATE scope_plan SET status = 'fixed', approved_by_kind = 'user', fixed_at = %s WHERE case_id = %s", db.now(), risky)
    assert run() == 0 and web.asked == []
    assert rows(db, "SELECT * FROM research_event") == []


def test_whole_research(me, web, db):
    n = start(me)
    assert run() > 5
    case = me.get(f"/cases/{n}").json()
    assert case["status"] == "shelf" and case["rail"]["research"]["state"] == "완료"
    assert case["progress"]["collected"] == one(db, "SELECT COUNT(*) FROM candidate") > 5
    # 자리마다 몫까지만 열고, 나머지는 이유와 함께 읽지 않음
    opened = rows(db, "SELECT c.slot_id, COUNT(*) AS n FROM source_path p JOIN candidate c ON c.candidate_id = p.candidate_id GROUP BY c.slot_id")
    first_time = rows(db, "SELECT c.slot_id, COUNT(*) AS n FROM source_path p JOIN candidate c ON c.candidate_id = p.candidate_id "
                          "WHERE NOT EXISTS (SELECT 1 FROM research_event e WHERE e.candidate_id = c.candidate_id "
                          "AND e.event_kind = 'reopen') GROUP BY c.slot_id")  # 되살리거나 다시 연 것은 몫 밖이다
    assert max(o["n"] for o in first_time) == engine_recipe.of_label("sd@repo").open_per_slot
    assert all("몫" in r["reason"] or r["reason"] == research_loop.OFF_TOPIC for r in rows(db, "SELECT reason FROM research_event WHERE event_kind = 'discard'"))
    # 후보마다(다시 열었으면 그 뒤로) 고름·고르지 않음·읽지 않음·막힘 가운데 꼭 하나로 끝난다
    ends = "('select','not_select','discard','blocked_robots','blocked_rate')"
    assert one(db, f"SELECT COUNT(*) FROM candidate c WHERE (SELECT COUNT(*) FROM research_event e WHERE e.candidate_id = c.candidate_id "
                   f"AND e.event_kind IN {ends} AND e.event_id > COALESCE((SELECT MAX(r.event_id) FROM research_event r "
                   "WHERE r.candidate_id = c.candidate_id AND r.event_kind = 'reopen'), 0)) <> 1") == 0
    assert rows(db, "SELECT * FROM v_gate_g2_live") == []
    [bundle] = rows(db, "SELECT * FROM research_bundle b JOIN bundle_proof p ON p.bundle_id = b.bundle_id")
    assert bundle["seen_count"] == sum(o["n"] for o in opened) == bundle["overlap_count"] + bundle["outside_count"]
    assert (bundle["n_route_b"], bundle["common_found"], bundle["est_status"]) == (3, 2, "estimated")
    with db.read() as r:
        assert engine_runner.check("sd@repo", ingest.export(r, n)) == []
    everything = json.dumps(rows(db, "SELECT * FROM research_event"), ensure_ascii=False, default=str)
    assert "비밀 본문" not in everything


def test_empty_compare_list_is_not_estimable(me, web, db, monkeypatch):
    monkeypatch.setitem(REPLIES, "compare_list", lambda _: {"names": []})
    start(me, 9)
    run()
    assert rows(db, "SELECT est_status, common_found FROM bundle_proof") == [{"est_status": "not_estimable", "common_found": 0}]
    assert one(db, "SELECT reason FROM research_event WHERE event_kind = 'compare'") == "비교 목록 없음"


def test_compare_question_shows_nothing_of_ours(me, web, monkeypatch):
    seen = []
    monkeypatch.setitem(REPLIES, "compare_list", lambda d: seen.append(d) or COMPARE)
    start(me, 9)
    run()
    assert len(seen) == 1 and set(seen[0]) == {"inputs"}


def test_unset_interval_leaves_places_unseen(me, web, db):
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = NULL WHERE setting_key = 'crawl.min_interval_ms'")
    n = start(me)
    run()
    assert web.urls() == []
    got = me.get(f"/cases/{n}").json()
    assert got["status"] == "shelf" and got["progress"]["collected"] == 0 and got["progress"]["unseen"] >= 2
    assert {r["reason"] for r in rows(db, "SELECT reason FROM v_unseen_place")} == {"요청 간격 미정이라 열지 않음"}


def test_stops_anywhere_and_continues(me, web, db, monkeypatch):
    """단계마다 한 번씩 죽여도 이어지고, 끊지 않은 것과 결과가 같다."""
    start(me)
    good, broken = ingest.take, []

    def dies_first(db_, case, scope_id, events):
        good(db_, case, scope_id, events)
        key = json.dumps(events, ensure_ascii=False, sort_keys=True, default=str)
        if key not in broken:
            broken.append(key)
            raise KeyboardInterrupt  # 파드가 죽은 것처럼
    monkeypatch.setattr(ingest, "take", dies_first)
    for _ in range(200):
        try:
            if not research_loop.run_once():
                break
        except KeyboardInterrupt:
            pass
    assert one(db, "SELECT status FROM research_case") == "shelf"
    killed = one(db, "SELECT COUNT(*) FROM research_event")
    monkeypatch.setattr(ingest, "take", good)
    start(me)
    run()
    assert one(db, "SELECT COUNT(*) FROM research_event") == killed * 2


def test_one_bad_case_does_not_stop_the_other(me, web, db, monkeypatch):
    first, second = start(me, 9), start(me, 9)
    good = REPLIES["search_queries"]
    fails = iter([True])

    def broken_once(d):
        if next(fails, False):
            raise LlmError()
        return good(d)
    monkeypatch.setitem(REPLIES, "search_queries", broken_once)
    run()
    assert [r["status"] for r in rows(db, "SELECT status FROM research_case ORDER BY case_id")] == ["researching", "shelf"]
    assert list(claim._later) == [("case", first)] and second != first
    claim._later.clear()
    run()
    assert me.get(f"/cases/{first}").json()["status"] == "shelf"


def test_judge_decides_the_reading_order(me, web, db, monkeypatch):
    monkeypatch.setattr(judge_client, "rank", lambda purpose, cands, kind="rank": [
        {"index": i, "confidence": 0.5} for i in reversed(range(len(cands)))])
    start(me, 9)
    run()
    first = rows(db, "SELECT c.candidate_id FROM source_path p JOIN candidate c ON c.candidate_id = p.candidate_id ORDER BY p.open_event_id LIMIT 1")
    assert first[0]["candidate_id"] == one(db, "SELECT MAX(candidate_id) FROM candidate WHERE origin = 'search'")


def test_case_keeps_its_engine_version(me, web, db):
    start(me, 9)
    with db.tx() as t:
        t.insert("engine_version", engine_version_id=77, kind="engine", version_label="sd@new", status="promoted", created_at=db.now())
        t.run("UPDATE champion SET engine_version_id = 77 WHERE kind = 'engine'")
    run()
    assert {r["engine_version_id"] for r in rows(db, "SELECT engine_version_id FROM judgement")} == {1}
    assert one(db, "SELECT engine_version_id FROM research_bundle") == 1


def test_bad_record_never_reaches_the_shelf(me, web, db, monkeypatch):
    monkeypatch.setattr(engine_runner, "check", lambda *_: [["E_X", "1줄", "틀림"]])
    start(me, 9)
    run()
    assert one(db, "SELECT status FROM research_case") == "researching" and rows(db, "SELECT * FROM research_bundle") == []


def test_finds_without_a_name_do_not_stop_the_research(me, web, db):
    """제목이 빈칸뿐인 논문과 특허는 후보가 되지 않고 수로 남으며, 조사는 서가까지 간다(#511)."""
    web.works = [{"id": f"https://openalex.org/W{k}", "display_name": blank, "publication_year": 2024, "type": "article"}
                 for k, blank in ((7, " \n "), (8, "\u3000"))]
    web.patents = [{**web.patents[0], "title": "  "}]
    n = start(me)
    run()
    assert me.get(f"/cases/{n}").json()["status"] == "shelf"
    assert [r for r in rows(db, "SELECT cand_name FROM candidate") if not r["cand_name"].strip()] == []
    left = rows(db, "SELECT field_label, site, reason FROM research_event WHERE event_kind = 'blocked_rate' AND reason LIKE %s", ingest.NAMELESS + "%")
    assert {(r["site"], r["reason"]) for r in left} == {("openalex.org", f"{ingest.NAMELESS} 2개"), ("europepmc.org", f"{ingest.NAMELESS} 1개")}
    assert all(r["field_label"] for r in left)
    assert {(p["site"], p["reason"]) for p in me.get(f"/cases/{n}/proof").json()["unseen"]} >= {(r["site"], r["reason"]) for r in left}
    with db.read() as r:
        assert engine_runner.check("sd@repo", ingest.export(r, n)) == []


def test_two_workers_never_take_the_same_case(me, web, db, monkeypatch):
    """MariaDB 에서만 뜻이 있다(SKIP LOCKED). 두 작업자가 같은 순간에 한 건씩 쥔다."""
    if current().kind != "mariadb":
        pytest.skip("SQLite 는 작업자 하나로만 쓴다")
    cases, held, meet = {start(me, 9), start(me, 9)}, [], threading.Barrier(2, timeout=20)

    def plan(db_, case, scope):
        def gather():
            held.append(case["case_id"])
            meet.wait()
        return gather, lambda *_: None
    workers = [threading.Thread(target=claim.work, args=("researching", plan)) for _ in range(2)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(30)
    assert set(held) == cases and len(held) == 2


def test_tokens_and_cost_are_kept_per_case(me, web, db):
    n = start(me, 9)
    run()
    used = rows(db, "SELECT * FROM llm_usage WHERE case_id = %s ORDER BY task", n)
    assert [u["task"] for u in used] == ["compare_list", "concept_cards", "idea_plan", "item_needs", "judge_candidates", "method_template", "scope_draft", "search_queries"]
    got = me.get(f"/cases/{n}").json()["usage"]
    assert got == {"tokens": sum(u["input_tokens"] + u["output_tokens"] for u in used), "calls": sum(u["calls"] for u in used), "cost_usd": 0, "models": ["fake"]}


def test_failed_calls_are_counted_too(me, web, db, monkeypatch):
    start(me, 9)
    monkeypatch.setitem(REPLIES, "search_queries", lambda _: {"모양": "틀림"})
    assert research_loop.run_once()
    assert one(db, "SELECT calls FROM llm_usage WHERE task = 'search_queries'") == 2
    assert rows(db, "SELECT * FROM research_event") == []


@pytest.mark.parametrize("steps", [0, 1, 2, 4, 8])
def test_token_limit_stops_with_a_reason(me, web, db, steps):
    """어느 단계에서 닿아도 더 부르지 않고, 남은 것마다 까닭을 적고, 그때까지 모은 것으로 서가를 만든다."""
    n = start(me)
    for _ in range(steps):
        research_loop.run_once()
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = '1' WHERE setting_key = 'llm.case_token_max'")
    before = one(db, "SELECT SUM(calls) FROM llm_usage")
    searches = one(db, "SELECT COUNT(*) FROM research_event WHERE event_kind = 'search'")
    assert run() <= 2
    assert one(db, "SELECT SUM(calls) FROM llm_usage") == before
    assert one(db, "SELECT COUNT(*) FROM research_event WHERE event_kind = 'search'") == searches
    got = me.get(f"/cases/{n}").json()
    assert got["status"] == "shelf" and len(rows(db, "SELECT * FROM research_bundle")) == 1
    why = [r["reason"] for r in rows(db, "SELECT reason FROM research_event WHERE reason LIKE '%%토큰 상한%%'")]
    assert why and all("상한 1개에 닿아 멈춤" in w for w in why)
    assert got["progress"]["unseen"] == {0: 2, 1: 2, 2: 2, 4: 1}.get(steps, 0)  # 앞의 셋은 비슷한 프로젝트를 찾고 보는 단계


def test_cards_come_with_the_shelf(me, web, db):
    n = start(me, 9)
    run()
    cards = me.get(f"/cases/{n}/concepts").json()
    assert len(cards) == 2
    first = me.get(f"/concepts/{cards[0]['concept_id']}").json()["paragraphs"]
    assert [p["confidence_label"] for p in first] == ["verified", "unverified", "unverified"] and first[0]["evidence"]["page_url"]


def test_what_comes_first_is_on_the_shelf(me, web, db, monkeypatch):
    n = start(me, 9)
    run()
    shelf = me.get(f"/cases/{n}/shelf").json()
    chosen = [i for i in shelf["items"] if i["selected"]]
    numbers = [i["candidate_id"] for i in chosen]
    assert len(chosen) > 1 and [i["needs"][0]["needs_candidate_id"] for i in chosen] == [None, *numbers[:-1]]
    at = [shelf["prepare"].index(i["candidate_id"]) for i in chosen]
    assert at == sorted(at) and sorted(shelf["prepare"]) == sorted(i["candidate_id"] for i in shelf["items"])
    assert one(db, "SELECT COUNT(*) FROM llm_usage WHERE case_id = %s AND task = 'item_needs'", n) == 1


def test_shelf_does_not_wait_for_the_order(me, web, db, monkeypatch):
    monkeypatch.setitem(REPLIES, "item_needs", lambda _: {"틀린": "모양"})
    n = start(me, 9)
    run()
    shelf = me.get(f"/cases/{n}/shelf").json()
    assert shelf["prepare"] == [] and all(i["needs"] == [] for i in shelf["items"]) and me.get(f"/cases/{n}/concepts").json()


def test_shelf_does_not_wait_for_cards(me, web, db, monkeypatch):
    monkeypatch.setitem(REPLIES, "concept_cards", lambda _: {"틀린": "모양"})
    n = start(me, 9)
    run()
    assert me.get(f"/cases/{n}").json()["status"] == "shelf" and me.get(f"/cases/{n}/concepts").json() == []


# --- 다른 분야가 부르는 이름으로도 찾기 --------------------------------------------

def _searches(db):
    return rows(db, "SELECT query_text, site, reason FROM research_event WHERE event_kind = 'search' AND reason LIKE %s "
                    "ORDER BY event_id", "범위안의 볼 곳%")


def test_other_names_reach_the_search(me, web, db):
    n = start(me)
    names = me.get(f"/cases/{n}/scope").json()["aliases"]
    run()
    found = _searches(db)
    assert Counter(f["site"] for f in found) == {"openalex.org": 2, "github.com": 2, "europepmc.org": 1}  # 특허는 찾으면 더 묻지 않는다
    other = [f for f in found if names[0] in f["reason"]]
    assert len(other) == 2 and all("다른 이름으로 찾음" in f["reason"] for f in other)
    assert {f["site"]: f["query_text"] for f in other} == {"openalex.org": "irrigation timing methods", "github.com": "irrigation schedule"}  # 어디에나 영어로
    assert any("search=irrigation+timing" in u for u in web.urls())


@pytest.mark.parametrize("no, query, kept", [(-1, "soil", False), (9, "soil", False), (0, " ", False), (0, "plant", False), (1, "soil", True)])
def test_only_a_real_and_new_other_name_counts(me, web, db, monkeypatch, no, query, kept):
    monkeypatch.setitem(REPLIES, "search_queries", lambda _: {"queries": ["plant", "watering", "moisture"], "alias_no": no, "alias_query": query})
    start(me)
    run()
    papers = [f["query_text"] for f in _searches(db) if f["site"] == "openalex.org"]
    code = [f["query_text"] for f in _searches(db) if f["site"] == "github.com"]
    # 논문 목록의 검색 수는 다른 이름이 있어도 늘지 않는다
    assert (papers, code) == ((["plant", "soil"], ["plant", "watering", "soil"]) if kept else (["plant", "watering"], ["plant", "watering"]))


def test_trace_shows_the_wording_that_found_it(me, web, db, monkeypatch):
    """한 단계에서 여러 검색어로 찾아도 후보마다 자기를 찾은 검색어가 보인다."""
    monkeypatch.setitem(REPLIES, "search_queries", lambda _: {"queries": ["first"], "alias_no": 0, "alias_query": "second"})
    only = {"items": [{"full_name": "demo/only-second", "description": "x"}]}
    web.pages["https://api.github.com/search/repositories?q=second&per_page=5"] = httpx.Response(200, json=only)
    start(me, 9)
    run()
    ids = {r["cand_name"]: r["candidate_id"] for r in rows(db, "SELECT candidate_id, cand_name FROM candidate")}
    asked = {n: me.get(f"/candidates/{ids[n]}/trace").json()["query"] for n in ("plant-calendar", "only-second")}
    assert asked == {"plant-calendar": "first", "only-second": "second"}


# --- 실제 내용을 읽고 판정하기 ---------------------------------------------------

def _everything(db):
    """모든 표의 모든 값."""
    with db.read() as r:
        names = [t["name"] for t in r.all("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return json.dumps([r.all(f"SELECT * FROM {t}") for t in names], ensure_ascii=False, default=str)


def test_judge_reads_the_content_and_nothing_keeps_it(me, web, db, monkeypatch):
    seen, good = [], REPLIES["judge_candidates"]

    def copies(d):
        seen.extend(d["candidates"])
        got = good(d)
        for g, c in zip(got["candidates"], d["candidates"]):
            g["reason"] = f"목적에 맞음: {c['text']}"  # 시킨 것과 달리 읽은 글을 그대로 옮긴 답
        return got
    monkeypatch.setitem(REPLIES, "judge_candidates", copies)
    start(me)
    run()
    assert any("Reminds you when each plant" in c["text"] for c in seen) and any("soil readings;" in c["text"] for c in seen)
    reasons = [r["reason"] for r in rows(db, "SELECT reason FROM research_event WHERE event_kind IN ('select','not_select')")]
    assert reasons and all(r.startswith("목적에 맞음:") for r in reasons)
    if current().kind == "sqlite":
        kept = _everything(db)
        assert "each plant needs water" not in kept and "soil readings;" not in kept


def test_trace_tells_what_was_read(me, web, db):
    web.pages["https://raw.githubusercontent.com/demo/rain-check/HEAD/README.md"] = httpx.Response(404)
    start(me)
    run()
    ids = {r["cand_name"]: r["candidate_id"] for r in rows(db, "SELECT candidate_id, cand_name FROM candidate")}
    told = {n: me.get(f"/candidates/{ids[n]}/trace").json().get("judged_from")
            for n in ("plant-calendar", "rain-check", "Watering Plants On Time")}
    assert told == {"plant-calendar": "README", "rain-check": "제목과 한 줄", "Watering Plants On Time": "초록"}


@pytest.mark.parametrize("limit, spent, count, share", [
    (None, 0, 4, 1200), (100_000, 0, 4, 1200), (10_000, 2_000, 4, 1000), (10_000, 9_300, 4, 0), (10_000, 12_000, 4, 0)])
def test_reading_stays_inside_what_is_left(me, web, db, monkeypatch, limit, spent, count, share):
    monkeypatch.setattr(research_loop.settings, "number", lambda *_: limit)
    monkeypatch.setattr(research_loop.usage, "of_case", lambda *_: {"tokens": spent})
    assert research_loop.read_share(None, 1, count, 1200) == share


@pytest.mark.parametrize("item, slot, name", [(7, 4, "pot-moisture"), (11, 6, "plant-leaf-model")])
def test_data_and_models_come_from_their_own_shelf(me, web, db, item, slot, name):
    start(me, item)
    run()
    assert one(db, "SELECT DISTINCT slot_id FROM candidate WHERE cand_name = %s", name) == slot
    found = rows(db, "SELECT query_text, site FROM research_event WHERE event_kind = 'search' AND reason LIKE %s", "범위안의 볼 곳%")
    by_site = {s: [f["query_text"] for f in found if f["site"] == s] for s in ("huggingface.co", "github.com")}
    assert by_site["huggingface.co"] == by_site["github.com"] and len(by_site["github.com"]) == 2 == len(found) / 2
    number = one(db, "SELECT candidate_id FROM candidate WHERE cand_name = %s", name)
    assert me.get(f"/candidates/{number}/trace").json()["judged_from"] == "README"
    assert "locked-pots" not in {r["cand_name"] for r in rows(db, "SELECT cand_name FROM candidate")}
