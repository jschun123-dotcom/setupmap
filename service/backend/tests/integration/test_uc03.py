"""볼 곳 추가와 더 가져오기 (quickstart Q8·Q4 넷째, FR-044·050~053, SC-006)."""
import httpx
import pytest
from research_kit import one, rows, run, start

from fogmap_web.integrations import engine_runner
from fogmap_web.modules.m06_ledger import ingest
from fogmap_web.worker import extra_loop, research_loop

NEW = ["https://new.example.org/list", "분재 모임 후기"]


@pytest.fixture
def shelf(me):
    n = start(me)
    run(research_loop)
    return n


def status(me, n):
    return me.get(f"/cases/{n}").json()["status"]


def pick(me, n):
    """근거 있는 것 하나를 골라 확정."""
    item = next(i["candidate_id"] for i in me.get(f"/cases/{n}/shelf").json()["items"] if i["has_evidence"])
    me.put(f"/cases/{n}/selection", {"candidate_ids": [item]})
    assert me.post(f"/cases/{n}/selection/confirm").status_code == 200
    return item


def test_q8_from_start_to_end(me, db, shelf, web):
    web.pages[NEW[0]] = httpx.Response(200, html='<title>새 곳</title><a href="/one">화분 새 글 하나</a>')
    n, chosen = shelf, pick(me, shelf)
    r = me.post(f"/cases/{n}/extra-scope", {"targets": NEW})
    assert r.status_code == 201 and status(me, n) == "extra_scope_pending"
    scope = r.json()["scope"]
    added = [i for i, d in zip(scope["items"], scope["diff"]) if d["change"] == "added"]
    assert (scope["version_no"], scope["status"]) == (2, "draft") and [i["link_url"] for i in added] == [NEW[0], ""]
    assert {d["change"] for d in scope["diff"]} == {"added", "kept"}

    assert me.post(f"/cases/{n}/extra-scope/cancel").json()["status"] == "selected" == status(me, n)
    assert one(db, "SELECT is_open FROM v_gate_g1_live WHERE case_id = %s", n) and me.get(f"/cases/{n}/scope").json()["version_no"] == 1

    me.post(f"/cases/{n}/extra-scope", {"targets": NEW})
    before = len(web.asked)
    assert run(extra_loop) == 0 and len(web.asked) == before  # 확인 전 조사 0
    assert me.post(f"/cases/{n}/extra-scope/approve").status_code == 200
    plans = rows(db, "SELECT version_no, status FROM scope_plan WHERE case_id = %s ORDER BY version_no", n)
    assert [(p["version_no"], p["status"]) for p in plans] == [(1, "superseded"), (2, "draft"), (3, "fixed")]
    assert me.put(f"/cases/{n}/selection", {"candidate_ids": [chosen]}).status_code == 409  # Q4 넷째
    assert me.get(f"/cases/{n}/shelf").json()["read_only"]

    assert run(research_loop) == 0 and run(extra_loop) > 0 and status(me, n) == "shelf"
    v3 = one(db, "SELECT scope_id FROM scope_plan WHERE case_id = %s AND version_no = 3", n)
    # SC-006: 유지한 곳은 다시 찾지도 열지도 않음
    kept = [f"범위안의 볼 곳 {i['item_no']}" for i in rows(db, "SELECT item_no FROM scope_item WHERE scope_id = %s AND change_kind = 'kept'", v3)]
    marks = {r["reason"].partition(" - ")[0] for r in rows(db, "SELECT reason FROM research_event WHERE scope_id = %s AND event_kind = 'search'", v3)}
    assert len(marks) == 2 and not marks & set(kept)
    assert one(db, "SELECT COUNT(*) FROM research_event e WHERE e.scope_id = %s AND e.candidate_id IN "
                   "(SELECT candidate_id FROM candidate WHERE first_scope_id <> %s)", v3, v3) == 0

    got = me.get(f"/cases/{n}/shelf").json()
    assert got["bundle_version"] == 2 and got["stale_selection"] and any(i["is_extra"] for i in got["items"])
    assert not all(i["is_extra"] for i in got["items"])
    chosen_rows = rows(db, "SELECT status, bundle_id FROM selection WHERE case_id = %s ORDER BY selection_id", n)
    assert [c["status"] for c in chosen_rows] == ["confirmed", "draft"] and got["selection"]["candidate_ids"] == [chosen]
    assert me.post(f"/cases/{n}/selection/confirm").status_code == 200 and status(me, n) == "selected"
    counts = rows(db, "SELECT version_no, seen_count FROM research_bundle WHERE case_id = %s ORDER BY version_no", n)
    assert [c["version_no"] for c in counts] == [1, 2] and counts[1]["seen_count"] >= counts[0]["seen_count"]


def test_cancel_goes_back_to_where_it_was(me, db, shelf):
    n = shelf
    me.post(f"/cases/{n}/extra-scope", {"targets": NEW})
    assert me.post(f"/cases/{n}/extra-scope/cancel").json()["status"] == "shelf"
    pick(me, n)
    me.post(f"/cases/{n}/setups", {})
    assert status(me, n) == "setup"
    me.post(f"/cases/{n}/extra-scope", {"targets": NEW})
    assert me.post(f"/cases/{n}/extra-scope/cancel").json()["status"] == "setup"
    assert me.post(f"/cases/{n}/extra-scope/cancel").status_code == 409
    assert me.post(f"/cases/{n}/extra-scope/approve").status_code == 409


def test_only_from_a_finished_shelf(me):
    n = start(me)
    assert me.post(f"/cases/{n}/extra-scope", {"targets": NEW}).status_code == 409
    for body in ({"targets": []}, {"targets": [" "]}, {}):
        assert me.post(f"/cases/{n}/extra-scope", body).status_code == 422


def test_fetch_more_reads_one_candidate_only(me, db, shelf, web):
    n = shelf
    faint = one(db, "SELECT d.candidate_id FROM research_event d JOIN research_event c ON c.candidate_id = d.candidate_id AND c.event_kind = 'collect' "
                    "WHERE d.event_kind = 'discard' AND c.site = 'github.com' ORDER BY d.event_id LIMIT 1")
    research_loop.fetcher._long.clear()  # 조사하며 읽어 둔 README 를 잊은 뒤
    before, scopes = len(web.urls()), rows(db, "SELECT * FROM scope_plan")
    job = me.post(f"/candidates/{faint}/fetch-more")
    assert job.status_code == 202 and me.post(f"/candidates/{faint}/fetch-more").json() == job.json()
    assert run(extra_loop) == 1
    [readme] = web.urls()[before:]  # 그 후보의 README 만 연다. 횟수가 정해진 API 는 쓰지 않는다
    name = one(db, "SELECT cand_name FROM candidate WHERE candidate_id = %s", faint)
    assert readme.startswith("https://raw.githubusercontent.com/") and readme.endswith(f"/{name}/HEAD/README.md")
    item = next(i for i in me.get(f"/cases/{n}/shelf").json()["items"] if i["candidate_id"] == faint)
    assert item["has_evidence"] and item["selected"] and not item["is_extra"]
    assert rows(db, "SELECT * FROM scope_plan") == scopes and status(me, n) == "shelf"
    with db.read() as r:
        assert engine_runner.check("sd@repo", ingest.export(r, n)) == []
    again = me.post(f"/candidates/{faint}/fetch-more").json()["job_id"]
    assert again != job.json()["job_id"]


def test_fetch_more_blocked_place_stays_unseen(me, db, shelf, web):
    faint = one(db, "SELECT candidate_id FROM research_event WHERE event_kind = 'discard' ORDER BY event_id LIMIT 1")
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = NULL WHERE setting_key = 'crawl.min_interval_ms'")
    me.post(f"/candidates/{faint}/fetch-more")
    assert run(extra_loop) == 1
    assert one(db, "SELECT reason FROM v_unseen_place ORDER BY event_id DESC LIMIT 1") == "요청 간격 미정이라 열지 않음"


def test_extra_record_passes_the_engine_check(me, db, shelf):
    faint = one(db, "SELECT candidate_id FROM research_event WHERE event_kind = 'discard' ORDER BY event_id LIMIT 1")
    me.post(f"/candidates/{faint}/fetch-more")
    run(extra_loop)
    me.post(f"/cases/{shelf}/extra-scope", {"targets": NEW})
    me.post(f"/cases/{shelf}/extra-scope/approve")
    run(extra_loop)
    assert status(me, shelf) == "shelf"  # 통과하지 못하면 서가로 가지 않는다


def test_strangers_and_mixed_numbers(me, people, call, shelf, db):
    other = call(people.other)
    some = one(db, "SELECT MIN(candidate_id) FROM candidate")
    assert other.post(f"/candidates/{some}/fetch-more").status_code == 404
    for tail in ("extra-scope", "extra-scope/approve", "extra-scope/cancel"):
        body = {"targets": NEW} if tail == "extra-scope" else None
        assert other.post(f"/cases/{shelf}/{tail}", body).status_code == 404


def test_place_named_after_a_slot_goes_to_that_slot():
    """셋업의 [이 자리를 더 찾아보기]. 모델이 다른 자리라고 해도 적힌 자리를 따른다."""
    from fogmap_web.modules.m03_scope import extra
    slots = [{"slot_id": 5, "slot_name": "라이브러리"}, {"slot_id": 10, "slot_name": "비슷한 서비스"}]
    got = extra.places(["라이브러리: 설치해서 쓸 수 있는 것", "아무 곳"], slots, {"want": "가"})
    assert [p["slot_id"] for p in got] == [5, 10]
