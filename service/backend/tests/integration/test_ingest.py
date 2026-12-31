"""조사 기록을 표로 옮기고, 표에서 엔진 기록을 다시 만든다 (FR-027~030·039)."""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from fogmap_web.integrations import engine_runner
from fogmap_web.modules.m04_collect import record as candidates
from fogmap_web.modules.m06_ledger import ingest, record
from fogmap_web.modules.m07_proof import record as proof

KNOWN = Path(__file__).parents[1] / "fixtures" / "known_bundle"
N = 900000000


def case_of(db, number):
    with db.read() as r:
        return r.one("SELECT * FROM research_case WHERE case_id = %s", N + number)


def test_steps_become_rows(demo):
    case = case_of(demo, 2)
    collect = {"kind": "collect", "slot_id": 4, "site": "github.com", "generality": "general", "line": "a/b - 한 줄"}
    with demo.tx() as t:
        ingest.take(t, case, N + 2, [
            {"kind": "search", "label": "데이터 #1", "query": "사진", "site": "github.com", "tokens": 7, "reason": "범위안의 볼 곳 1"},
            {**collect, "name": "Photo-Tool", "url": "https://github.com/a/photo-tool"},
            {**collect, "name": "photo_tool", "url": "https://github.com/b/photo-tool"},  # 같은 것은 하나
            {"kind": "blocked", "label": "데이터 #1", "blocked_kind": "blocked_robots", "site": "x.org", "reason": "막힘"},
            {"kind": "compare", "alias": "비교 목록", "reason": "비교 목록 2개",
             "names": [{"name": "Photo Tool", "url": ""}, {"name": "photo tool!", "url": ""}, {"name": "딴 것", "url": ""}]}])
        [c] = t.all("SELECT * FROM candidate WHERE case_id = %s AND item_key = 'photo tool'", N + 2)
        ingest.take(t, case, N + 2, [{"kind": "open", "candidate_id": c["candidate_id"], "url": "https://github.com/a/photo-tool",
                                      "line": "제목", "site": "github.com"}])
        ingest.take(t, case, N + 2, [{"kind": "judge", "candidate_id": c["candidate_id"], "label": "use", "confidence": 0.8,
                                      "picked": True, "reason": "쓸 만함", "read": "README", "tokens": 9}])
        assert t.scalar("SELECT COUNT(*) FROM other_tool_result WHERE case_id = %s", N + 2) == 2
        assert t.scalar("SELECT chip_state FROM v_candidate_state WHERE candidate_id = %s", c["candidate_id"]) == "linked"
        assert t.scalar("SELECT engine_version_id FROM judgement WHERE candidate_id = %s", c["candidate_id"]) == case["engine_version_id"]
        assert t.scalar("SELECT tokens_used FROM v_case_usage WHERE case_id = %s", N + 2) == 120 + 747 + 7 + 9


def test_finds_without_a_name_are_counted_not_kept(demo, monkeypatch):
    """이름이 빈 것은 어느 길로 와도 후보가 되지 않고, 찾은 검색과 곳마다 수가 남는다. 평가에서 막은 곳은 세지 않는다."""
    monkeypatch.setattr(ingest.shut, "shut", lambda url: "secret" in (url or ""))
    find = {"slot_id": 4, "site": "a.org", "generality": "general", "line": "한 줄", "url": "https://a.org/1", "pages": [], "reason": "고름"}
    search = {"kind": "search", "query": "사진", "site": "a.org", "reason": "범위안의 볼 곳 1"}
    with demo.tx() as t:
        before = t.scalar("SELECT COUNT(*) FROM candidate")
        ingest.take(t, case_of(demo, 2), N + 2, [
            {**search, "label": "데이터"}, {**find, "kind": "collect", "name": ""}, {**find, "kind": "shared", "name": " \n"},
            {**find, "kind": "collect", "name": "", "site": "b.org"}, {**find, "kind": "collect", "name": "", "url": "https://secret.org/"},
            {**search, "label": "모델"}, {**find, "kind": "rescue", "name": "\u3000"}, {**find, "kind": "collect", "name": "이름 있음"}])
        assert t.scalar("SELECT COUNT(*) FROM candidate") == before + 1
        assert [(r["field_label"], r["site"], r["reason"]) for r in t.all(
            "SELECT * FROM research_event WHERE case_id = %s AND reason LIKE %s ORDER BY event_id", N + 2, ingest.NAMELESS + "%")] == [
            ("데이터", "a.org", f"{ingest.NAMELESS} 2개"), ("데이터", "b.org", f"{ingest.NAMELESS} 1개"), ("모델", "a.org", f"{ingest.NAMELESS} 1개")]


def test_only_the_candidates_own_page_is_a_source(demo):
    with demo.tx() as t, pytest.raises(ValueError):
        record.opened(t, N + 2, N + 2, N + 31, "https://x.example.org")  # 다른 조사 건의 후보
    with demo.tx() as t, pytest.raises(ValueError):
        record.event(t, N + 2, N + 2, "open", page_url="https://x.example.org/" + "a" * 2000)


@pytest.mark.parametrize("name, url, key", [
    ("아무 이름", "https://github.com/Pandas-dev/Pandas.git", "pandas"), ("X", "https://pypi.org/project/scikit-learn/", "scikit learn"),
    ("Scikit_Learn", None, "scikit learn"), ("소리  지도!", "https://a.example.org/x", "소리 지도"), ("C++", None, "c"), ("+++", None, "+++")])
def test_item_key(name, url, key):
    assert candidates.item_key(name, url) == key


@pytest.mark.parametrize("name", ["records.json", "no_common.json"])
def test_known_bundle_through_the_tables(people, db, name):
    """정답 예제를 표에 넣고 세어도 손 계산과 같고, 묶음 2 를 만든 뒤에도 묶음 1 은 그대로다."""
    data, wants = json.loads((KNOWN / name).read_text(encoding="utf-8")), json.loads((KNOWN / "expected.json").read_text(encoding="utf-8"))[name]

    def at(text):
        return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)
    with db.tx() as t:
        t.insert("research_case", case_id=1, channel="web", owner_user_id=1, idea_text="가", status="researching",
                 engine_version_id=1, created_at=at("2026-12-01T00:00:00"))
        for b in data["bundles"]:
            t.insert("scope_plan", scope_id=b["scope_id"], case_id=1, version_no=b["version_no"], stop_criterion="멈춤",
                     base_scope_id=b["scope_id"] - 1 or None, status="fixed", confidence_label="inferred",
                     approved_by_kind="user", fixed_at=at("2026-12-01T00:30:00"))
            for slot in map(int, data["slots"]):
                t.insert("scope_slot", scope_id=b["scope_id"], slot_id=slot, included=slot in b["included_slots"], reason="봄")
        for n, o in enumerate(data["other_tool_results"], 1):
            t.insert("other_tool_result", otr_id=n, case_id=1, **o)
    made = []
    for b, want in zip(data["bundles"], wants):
        with db.tx() as t:
            for row in data["candidates"]:
                if row["first_scope_id"] == b["scope_id"]:
                    t.insert("candidate", case_id=1, **{**row, "created_at": at(row["created_at"])})
            for e in data["events"]:
                if e["scope_id"] == b["scope_id"]:
                    t.insert("research_event", case_id=1, **{**e, "occurred_at": at(e["occurred_at"])},
                             page_url="https://x.example.org" if e["event_kind"] == "open" else None)
            made.append(proof.bundle(t, 1, b["scope_id"], 1, proof.count(t, 1, b["scope_id"])))
        with db.read() as r:
            for bundle_id, w in zip(made, wants):
                row = r.one("SELECT * FROM research_bundle b JOIN bundle_proof p ON p.bundle_id = b.bundle_id WHERE b.bundle_id = %s", bundle_id)
                got = {k: row[k] for k in ("version_no", "seen_count", "overlap_count", "outside_count", "n_route_a",
                                           "n_route_b", "common_found", "est_status", "est_missing", "est_low", "est_high")}
                assert list(got.values()) == [w[k] for k in ("version_no", "seen", "overlap", "outside", "route_a", "route_b",
                                                             "common_found", "status", "value", "low", "high")]


@pytest.mark.parametrize("number", [2, 3, 4, 5, 8])
def test_demo_records_pass_the_engine_check(demo, number):
    """시연 자료를 엔진 기록으로 되돌려 엔진의 검사에 넣는다. 고름에 열기가 없는 것만 걸린다."""
    with demo.read() as r:
        events = ingest.export(r, N + number)
    codes = {c for c, *_ in engine_runner.check("sd@repo", events)}
    assert codes <= {"E_PICK_UNREAD"}, engine_runner.check("sd@repo", events)
