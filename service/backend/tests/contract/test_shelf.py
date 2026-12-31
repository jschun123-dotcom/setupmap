"""서가·증명·선택 (UC_02, quickstart Q3·Q4, FR-027·035~041·043·044·053). 기대값은 시연 자료와 known_bundle 을 손으로 센 것."""
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from fogmap_web.auth.policy import Principal

N = 900000000
KNOWN = Path(__file__).parents[1] / "fixtures" / "known_bundle"
OWNER = Principal("session", N + 1)


@pytest.fixture
def me(demo, call):
    return call(OWNER)


def items(r):
    return {i["candidate_id"] - N: i for i in r.json()["items"]}


def test_every_candidate_in_flow_order(me):
    r = me.get(f"/cases/{N + 3}/shelf")
    got = items(r)
    assert list(got) == [31, 34, 32, 35, 33, 36, 37]  # 자료(자리 4) → 방법(2) → 만들기(5)
    assert [got[n]["flow_stage"] for n in got] == ["data"] * 2 + ["method"] * 2 + ["build"] * 3
    assert [n for n, i in got.items() if i["selected"]] == [31, 32, 33]
    assert {n: i["badge"] for n, i in got.items()} == {
        31: "verified", 32: "verified", 33: "verified", 34: "verified", 35: "conflict", 36: "verified", 37: "model_memory"}
    assert [n for n, i in got.items() if not i["has_evidence"]] == [37]
    assert got[34]["reason"] == "이상이 표시된 자료지만 위성 기록이 아님" and got[37]["reason"].startswith("사람이 되살림")
    assert got[35]["conflict"] == {"a": {"judge": "human", "label": "irrelevant"}, "b": {"judge": "llm", "label": "use"}}
    body = r.json()
    assert (body["bundle_version"], body["read_only"], body["stale_selection"]) == (1, False, False)
    assert body["selection"]["candidate_ids"] == [N + 31, N + 32, N + 33, N + 37]


def test_conflict_follows_the_lower_side(demo, me):
    """고른 후보라도 판정이 갈리면 낮은 쪽을 따른다."""
    with demo.tx() as t:
        t.insert("judgement", judgement_id=1, candidate_id=N + 32, judge_kind="human", label="unknown", judged_at=demo.now())
    item = items(me.get(f"/cases/{N + 3}/shelf"))[32]
    assert item["badge"] == "conflict" and item["selected"] is False and item["conflict"]["a"]["label"] == "unknown"


def test_two_views_add_up(me):
    whole = me.get(f"/cases/{N + 3}/shelf").json()
    parts = {v: me.get(f"/cases/{N + 3}/shelf?view={v}").json() for v in ("general", "domain")}
    assert {v: len(p["items"]) for v, p in parts.items()} == whole["counts"] == {"general": 5, "domain": 2}
    assert len(whole["items"]) == 7


def test_trace_shows_the_path(me):
    got = me.get(f"/candidates/{N + 32}/trace").json()
    assert (got["field"], got["query"], got["site"], got["page_url"]) == (
        "알고리즘·모델·연구 방법", "spacecraft telemetry anomaly detection", "github.com", "https://github.com/khundman/telemanom")
    assert got["reason"] == "우주선 기록으로 실험한 방법이라 목적과 가장 가까움" and got["judgements"] == [{"judge_kind": "llm", "label": "use"}]
    memory = me.get(f"/candidates/{N + 37}/trace").json()
    assert "page_url" not in memory and "query" not in memory and memory["judgements"] == []


def test_trace_keeps_the_judge_score_as_a_field(demo, me):
    """판정 모델의 점수는 칸 값으로만 나가고, 어느 글에도 확신이나 퍼센트로 적히지 않는다(결정 076·114)."""
    with demo.tx() as t:
        t.insert("judgement", judgement_id=1, candidate_id=N + 32, judge_kind="judge_model", label="use", confidence=0.83,
                 judged_at=demo.now())
    r = me.get(f"/candidates/{N + 32}/trace")
    assert {"judge_kind": "judge_model", "label": "use", "confidence": 0.83} in r.json()["judgements"]
    assert "확신" not in r.text and "%" not in r.text


# ── 숫자 증명(Q3)

def load(db, name, version):
    """known_bundle 의 기록과 손으로 센 숫자를 DB 에 넣는다."""
    data = json.loads((KNOWN / name).read_text(encoding="utf-8"))
    want = json.loads((KNOWN / "expected.json").read_text(encoding="utf-8"))[name]
    with db.tx() as t:
        engine = t.scalar("SELECT engine_version_id FROM champion WHERE kind = 'engine'")
        t.insert("app_user", user_id=1, display_name="김가온", user_role="user", created_at=db.now())
        t.insert("research_case", case_id=1, channel="web", owner_user_id=1, idea_text="예제", status="shelf",
                 irreversible=False, engine_version_id=engine, created_at=db.now())
        for b in data["bundles"][:version]:
            t.insert("scope_plan", scope_id=b["scope_id"], case_id=1, version_no=b["version_no"], status="fixed",
                     base_scope_id=b["scope_id"] - 1 or None, stop_criterion="끝", confidence_label="inferred",
                     approved_by_kind="user", fixed_at=db.now())
            for no in sorted({i["revision_no"] for i in b["scope_items"]}):
                t.insert("scope_revision", scope_id=b["scope_id"], revision_no=no, confidence=0.5, created_at=db.now())
            for i in b["scope_items"]:
                t.insert("scope_item", scope_id=b["scope_id"], flow_stage="data", included=True, reason="까닭", is_guess=False,
                         change_kind="added", **i)
        for c in data["candidates"]:
            if c["first_scope_id"] <= version:
                t.insert("candidate", case_id=1, **{**c, "created_at": datetime.fromisoformat(c["created_at"])})
        for e in data["events"]:
            if e["scope_id"] <= version:
                t.insert("research_event", case_id=1, **{**e, "occurred_at": datetime.fromisoformat(e["occurred_at"])},
                         page_url="https://x.example" if e["event_kind"] == "open" else None)
        for w, b in list(zip(want, data["bundles"]))[:version]:
            t.insert("research_bundle", bundle_id=w["version_no"], case_id=1, version_no=w["version_no"], scope_id=b["scope_id"],
                     engine_version_id=engine, seen_count=w["seen"], overlap_count=w["overlap"], outside_count=w["outside"],
                     est_missing=w["value"], est_low=w["low"], est_high=w["high"], created_at=datetime.fromisoformat(b["created_at"]))
            t.insert("bundle_proof", bundle_id=w["version_no"], n_route_a=w["route_a"], n_route_b=w["route_b"],
                     common_found=w["common_found"], est_status=w["status"], formula="chapman", optimistic_note="낙관적일 수 있음")
    return want[version - 1]


@pytest.mark.parametrize("name, version", [("records.json", 1), ("records.json", 2), ("no_common.json", 1)])
def test_known_bundle_numbers(db, call, name, version):
    want = load(db, name, version)
    got = call(Principal("session", 1)).get("/cases/1/proof").json()
    assert {k: got[k] for k in ("seen", "overlap", "outside", "route_a", "route_b", "common_found")} == \
        {k: want[k] for k in ("seen", "overlap", "outside", "route_a", "route_b", "common_found")}
    est = got["estimate"]
    assert (est["status"], est["value"], est["low"], est["high"]) == (want["status"], want["value"], want["low"], want["high"])
    assert est["optimistic_note"] == "낙관적일 수 있음" and "기대면" in est["limit_note"]
    assert got["name_only"]["count"] == want["name_only"] == len(got["name_only"]["places"])


def test_numbers_do_not_move_afterwards(me, demo):
    before = me.get(f"/cases/{N + 3}/proof").json()
    assert [u["site"] for u in before["unseen"]] == ["archive.example.org", "busy.example.org", "slow.example.net"]
    assert (before["seen"], before["estimate"]["value"], before["name_only"]["places"][0]["site_name"]) == (6, 2, "다른 위성 운영팀의 경험")
    with demo.tx() as t:
        t.insert("candidate", candidate_id=1, case_id=N + 3, slot_id=4, first_scope_id=N + 3, cand_name="늦게 온 것", origin="search",
                 generality="general", item_key="late", created_at=demo.now())
    assert me.get(f"/cases/{N + 3}/proof").json() == before


def test_no_numbers_while_researching(me):
    got = me.get(f"/cases/{N + 2}/proof").json()
    assert "seen" not in got and "estimate" not in got and len(got["unseen"]) == 1


# ── 선택과 확정(Q4)

def confirm(me, case=3):
    return me.post(f"/cases/{N + case}/selection/confirm")


def test_unlinked_item_blocks_until_removed(demo, me):
    r = confirm(me)
    assert r.status_code == 409 and r.json()["gate_id"] == "G2" and r.json()["targets"] == [N + 37]
    assert r.json()["message"] == "근거 없는 항목이 선택에 섞여 있습니다"
    with demo.read() as t:
        assert [(e["target_id"], e["status"]) for e in t.all("SELECT * FROM gate_event WHERE gate_id = 'G2'")] == [(N + 37, "blocked")]
        assert t.scalar("SELECT status FROM selection WHERE selection_id = %s", N + 3) == "draft"
    saved = me.put(f"/cases/{N + 3}/selection", {"candidate_ids": [N + 31, N + 37]}).json()
    assert saved["gate_g2"]["targets"] == [N + 37] and saved["selection_id"] == N + 3
    assert me.put(f"/cases/{N + 3}/selection", {"candidate_ids": [N + 31]}).json()["gate_g2"] is None
    r = confirm(me)
    assert r.status_code == 200 and (r.json()["status"], r.json()["bundle_version"]) == ("selected", 1)
    assert me.put(f"/cases/{N + 3}/selection", {"candidate_ids": [N + 32]}).status_code == 409
    assert confirm(me).status_code == 409


def test_link_through_another_candidates_event(demo, me):
    with demo.tx() as t:  # 37 을 31 의 열기 사건에 잇는다
        t.insert("source_path", candidate_id=N + 37, open_event_id=N + 312)
    assert not items(me.get(f"/cases/{N + 3}/shelf"))[37]["has_evidence"]
    r = confirm(me)
    assert r.status_code == 409 and r.json()["targets"] == [N + 37]


def test_candidate_of_my_other_case(demo, me):
    r = me.put(f"/cases/{N + 3}/selection", {"candidate_ids": [N + 31, N + 41]})
    assert r.status_code == 404
    with demo.tx() as t:  # DB 에 직접 넣어도 확정은 막힌다
        t.run("DELETE FROM selection_item WHERE candidate_id = %s", N + 37)
        t.insert("selection_item", selection_id=N + 3, candidate_id=N + 41)
    r = confirm(me)
    assert r.status_code == 409 and r.json()["gate_id"] == "G2" and r.json()["targets"] == [N + 41]


@pytest.mark.parametrize("case", [7, 8])
def test_read_only_while_adding(me, case):
    assert me.get(f"/cases/{N + case}/shelf").json()["read_only"] is True
    assert me.put(f"/cases/{N + case}/selection", {"candidate_ids": []}).status_code == 409
    assert confirm(me, case).status_code == 409


def test_nothing_to_confirm(me):
    me.put(f"/cases/{N + 3}/selection", {"candidate_ids": []})
    assert confirm(me).status_code == 409
    assert me.put(f"/cases/{N + 1}/selection", {"candidate_ids": []}).status_code == 409  # 서가가 아직 없음
    assert me.put(f"/cases/{N + 3}/selection", {"candidate_ids": [N + 31, N + 31]}).status_code == 422


def test_new_bundle_keeps_the_old_choice(demo, me):
    """합쳐진 뒤에는 옛 확정 선택이 남고 새 초안에 미리 담긴다."""
    from fogmap_web.modules.m08_shelf import selection
    with demo.tx() as t:
        engine = t.scalar("SELECT engine_version_id FROM champion WHERE kind = 'engine'")
        t.insert("research_bundle", bundle_id=1, case_id=N + 4, version_no=2, scope_id=N + 4, engine_version_id=engine,
                 seen_count=0, overlap_count=0, outside_count=0, created_at=demo.now())
        t.insert("candidate", candidate_id=1, case_id=N + 4, slot_id=9, first_scope_id=N + 4, cand_name="새 후보", origin="search",
                 generality="general", item_key="new", created_at=demo.now() - timedelta(seconds=1))
        t.run("UPDATE research_case SET status = 'shelf' WHERE case_id = %s", N + 4)
        selection.carry_over(t, N + 4, 1)
    got = me.get(f"/cases/{N + 4}/shelf").json()
    assert (got["stale_selection"], got["changed_slots"], got["bundle_version"]) == (True, 1, 2)
    assert got["selection"]["status"] == "draft" and got["selection"]["candidate_ids"] == [N + 41, N + 42]
    with demo.tx() as t:  # 옛 선택은 멀쩡하고 새 선택에만 근거 없는 후보가 있다
        t.insert("selection_item", selection_id=t.scalar("SELECT MAX(selection_id) FROM selection WHERE case_id = %s", N + 4), candidate_id=1)
    assert confirm(me, 4).json()["targets"] == [1]
    me.put(f"/cases/{N + 4}/selection", {"candidate_ids": [N + 41]})
    assert confirm(me, 4).status_code == 200
    with demo.read() as t:
        assert [r["status"] for r in t.all("SELECT status FROM selection WHERE case_id = %s", N + 4)] == ["confirmed", "confirmed"]
    assert me.get(f"/cases/{N + 4}/shelf").json()["stale_selection"] is False


def test_stranger_sees_nothing(demo, call):
    other = call(Principal("session", N + 2, "operator"))
    for path in (f"/cases/{N + 3}/shelf", f"/cases/{N + 3}/proof", f"/candidates/{N + 31}/trace"):
        assert other.get(path).status_code == 404
    assert confirm(other).status_code == 404
