"""어떤 종류에서만 찾는 자리 넷 (결정 138, Q128, 이슈 #556). 끼우는 부품과 명령줄 도구를 골랐을 때만 나오고, 다른 종류와 앞의 조사는 그대로다."""
import json
from pathlib import Path

import pytest
from test_slots import FOURTEEN, FULL, NEW, case_of_fourteen, names

from fogmap_web.auth.policy import Principal
from fogmap_web.modules.m02_cases import project_type
from fogmap_web.modules.m03_scope import field_places, slots

PLUGIN, CLI = ["붙는 프로그램", "끼워 넣는 법", "주고받는 방식"], ["붙는 프로그램", "끼워 넣는 법", "명령과 선택지"]
BOTH = [*PLUGIN, "명령과 선택지"]
OTHERS = [t for t in project_type.TYPES if t not in ("plugin", "cli")]
ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture
def me(db, people, call):
    return call(people.user)


@pytest.fixture
def agent(people, call):
    return call(Principal("agent", 1))


def made(client, *types, **more):
    return client.post("/cases", {**FULL, "project_types": list(types), **more}).json()["case_id"]


def asked(client, *types):
    got = client.post("/agent/cases", {**FULL, "project_types": list(types)}).json()
    return got["job_id"], got["scope"]


def in_plan(plan):
    """범위안에 있는, 종류의 자리들."""
    return [s for s in BOTH if s in {i["slot"] for i in plan["items"]}]


def scope(client, n):
    return client.get(f"/cases/{n}/scope").json()


def before_the_four(db, n):
    """넷이 생기기 전의 판(웹 0.1.33까지)이 만든 조사: 종류는 적혔지만 범위안에는 열여덟뿐이다."""
    with db.tx() as t:
        t.run("DELETE FROM scope_item WHERE slot_id >= 20")
        t.run("DELETE FROM scope_slot WHERE slot_id >= 20")
    return n


@pytest.mark.parametrize("types, more", [(["plugin"], PLUGIN), (["cli"], CLI), (["plugin", "cli"], BOTH), (["cli", "web"], CLI), *[([t], []) for t in OTHERS], (OTHERS, []), ([], [])])
def test_only_the_two_kinds_have_more_slots(me, agent, types, more):
    """둘 이상이면 합친 것이다. 에이전트로 맡겨도 같다."""
    n, (job, plan) = made(me, *types), asked(agent, *types)
    assert names(me, n) == names(me, job) == NEW + more
    assert in_plan(scope(me, n)) == in_plan(plan) == more


def test_a_guess_counts_as_chosen_and_no_guess_does_not(me):
    for want, more in (("Claude에 붙이는 스킬", PLUGIN), ("사진 이름을 바꾸는 명령줄 도구", CLI), ("화분에 물 줄 날 알리기", [])):
        assert names(me, me.post("/cases", {**FULL, "want": want}).json()["case_id"]) == NEW + more


def test_the_slots_and_their_kinds_are_in_one_table(db):
    with db.read() as r:
        assert [s["slot_name"] for s in slots.for_kinds(r, {"plugin", "cli"})] == BOTH
        assert {s["slot_id"] for s in slots.for_kinds(r, {"plugin", "cli"})} == slots.FOR_KINDS
        assert r.scalar("SELECT COUNT(*) FROM slot_set WHERE slot_id >= 20") == 0 and r.scalar("SELECT MAX(set_no) FROM slot_set") == 3
        assert r.scalar("SELECT COUNT(*) FROM taxonomy_slot WHERE slot_id >= 20 AND parent_slot_id IS NULL") == 0  # 위가 비면 열둘이던 판이 쓴다


def test_the_names_do_not_name_a_program(db):
    """이름과 뜻이 조사할 때의 낱말(특정 프로그램)에 묶이면 다른 프로그램에 붙는 것을 못 찾는다."""
    said = " ".join([*BOTH, *(slots.MEANS[n] for n in slots.FOR_KINDS)]).lower()
    assert not [w for w in ("claude", "codex", "cursor", "code", "chrome", "obsidian", "mcp", "jupyter", "크롬", "클로드") if w in said]


# --- 웹: 확인하기 전에 종류를 고침 -------------------------------------------

def put(client, n, *types):
    return client.put(f"/cases/{n}/project-types", {"types": list(types)}).json()


def test_changing_the_kind_adds_and_takes_away_only_its_slots(me):
    n = made(me, "web")
    first = scope(me, n)
    off = first["items"][0]["item_no"]
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": off, "included": False}]})
    mine = scope(me, n)["items"]
    for types, more in ((["plugin"], PLUGIN), (["plugin", "cli"], BOTH), (["cli"], CLI), (["web"], [])):
        plan = put(me, n, *types)
        assert in_plan(plan) == more and names(me, n) == NEW + more
        assert [i for i in plan["items"] if i["slot"] in NEW] == mine  # 사람이 끈 줄도 그대로
        assert all(i["included"] and i["link_url"] and not i["is_guess"] for i in plan["items"] if i["slot"] in BOTH)
    assert me.get(f"/cases/{n}/shelf").json()["late_slots"] is None  # 사람이 범위안에서 보고 확인할 것이라 따로 표시하지 않는다


def test_after_a_change_the_draft_can_still_be_made_again(me):
    n = made(me, "web")
    put(me, n, "cli")
    me.put(f"/cases/{n}/inputs/cannot", {"value": "사"})
    plan = scope(me, n)
    assert in_plan(plan) == CLI and names(me, n) == NEW + CLI
    assert any(i["reason"] == "외우기 쉬운 명령이 되게" for i in plan["items"])  # 모델이 만든 새 초안
    assert {i["slot"] for i in plan["items"] if not i["included"]} >= set(CLI)  # 새 초안이 다룬 자리에서는 앞의 볼 곳이 꺼진다
    put(me, n, "web")
    me.put(f"/cases/{n}/inputs/cannot", {"value": "아"})
    assert in_plan(scope(me, n)) == [] and names(me, n) == NEW


@pytest.mark.parametrize("first, then, more", [("web", "plugin", PLUGIN), ("cli", "plugin", PLUGIN), ("plugin", "cli", CLI), ("plugin", "web", [])])
def test_a_kind_chosen_while_the_draft_is_being_made_again_is_searched(me, monkeypatch, first, then, more):
    """구상을 고쳐 초안을 다시 만드는 동안 종류를 고르면, 앞 종류로 만든 초안이 고른 종류의 자리를 끄지 않는다."""
    from fogmap_web.modules.m02_cases import service
    n, real, seen = made(me, first), service._draft, []

    def slow(*args, **more_args):
        got = real(*args, **more_args)
        seen.append(put(me, n, then))
        return got
    with monkeypatch.context() as m:
        m.setattr(service, "_draft", slow)
        assert me.put(f"/cases/{n}/inputs/cannot", {"value": "사"}).status_code == 200
    assert len(seen) == 1
    for plan in (scope(me, n), put(me, n, then)):  # 같은 종류를 다시 보내도 그대로 켜져 있다
        assert in_plan(plan) == more and names(me, n) == NEW + more
        assert {i["slot"] for i in plan["items"] if i["included"] and i["slot"] in BOTH} == set(more)
    numbers = {i["item_no"] for i in seen[0]["items"] if i["slot"] in BOTH and i["included"]}
    assert numbers <= {i["item_no"] for i in scope(me, n)["items"]}  # 화면이 이미 받은 줄을 고칠 수 있다


def test_a_slot_the_person_turned_off_stays_off(me):
    n = made(me, "plugin")
    off = [i["item_no"] for i in scope(me, n)["items"] if i["slot"] == "주고받는 방식"]
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": i, "included": False} for i in off]})
    me.put(f"/cases/{n}/inputs/cannot", {"value": "사"})
    plan = put(me, n, "plugin")
    assert off and [i["item_no"] for i in plan["items"] if i["slot"] == "주고받는 방식"] == off
    assert not any(i["included"] for i in plan["items"] if i["item_no"] in off)


def test_the_kind_that_leaves_nothing_to_look_at_is_refused(me):
    n = made(me, "cli")
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i["slot"] == "명령과 선택지"} for i in scope(me, n)["items"]]})
    assert me.put(f"/cases/{n}/project-types", {"types": ["web"]}).status_code == 422
    assert [t["key"] for t in scope(me, n)["project_types"]["types"] if t["chosen"]] == ["cli"] and names(me, n) == NEW + CLI


def test_a_case_asked_for_one_slot_does_not_grow(db, people, me):
    from fogmap_web.modules.m02_cases import service

    def link(t, case_id):
        t.insert("org_gap_request", gap_request_id=t.next_id("org_gap_request"), org_id=org, member_id=people.user.user_id, slot_id=5, case_id=case_id, created_at=service.now())
    with db.tx() as t:
        org = t.next_id("organization")
        t.insert("organization", org_id=org, org_name="시험 조직")
        t.insert("org_member", org_id=org, user_id=people.user.user_id, member_role="member")
    n = service.create(people.user.user_id, {"want": "Claude에 붙이는 스킬"}, channel="org_gap", org_id=org, only_slot=5, link=link)
    assert {i["slot"] for i in put(me, n, "plugin", "cli")["items"]} == {"라이브러리"} and names(me, n) == NEW


# --- 앞의 조사와 앞의 기록 ----------------------------------------------------

def test_cases_from_before_open_as_they_were(me, db):
    """열넷짜리와 열여덟짜리. 종류가 끼우는 부품이나 명령줄 도구로 적혀 있어도 자리가 늘지 않는다."""
    old = case_of_fourteen(me, db)
    with db.tx() as t:
        t.insert("case_project_type", case_id=old, type_key="plugin", source="human")
    eighteen = before_the_four(db, made(me, "plugin", "cli"))
    for n, had in ((old, FOURTEEN), (eighteen, NEW)):
        assert names(me, n) == had and {i["slot"] for i in scope(me, n)["items"]} == set(had)
        assert me.post(f"/cases/{n}/scope/approve").status_code == 200 and names(me, n) == had
    old = case_of_fourteen(me, db)
    assert in_plan(put(me, old, "plugin")) == [] and names(me, old) == FOURTEEN and scope(me, old)["project_types"]["more"] is None


def test_the_version_before_reads_and_drafts_a_new_case(me, db, monkeypatch):
    """배포 중의 앞 판(열여덟까지 앎)은 새 조사의 자리를 묶음에서 읽고, 범위안에 켜진 다른 자리를 뒤에 붙여 보인다. 그 판이 만든 조사는 열여덟이다."""
    n = made(me, "plugin")
    with monkeypatch.context() as m:
        m.setattr(slots, "for_kinds", lambda db, kinds: [])
        assert names(me, n) == NEW + PLUGIN
        eighteen = made(me, "plugin")
        assert names(me, eighteen) == NEW
    assert names(me, n) == NEW + PLUGIN and names(me, eighteen) == NEW


def record(**scope_more):
    """쓰던 AI 안의 도구 0.8.0이 적는 기록."""
    lines = [json.loads(x) for x in (ROOT / "examples/record.jsonl").read_text(encoding="utf-8").splitlines()]
    assert lines[0]["step"] == "scope"
    lines[0] = {**lines[0], "slot_set": 18, "plan": {**lines[0]["plan"], **scope_more}}
    return lines


@pytest.mark.parametrize("kinds", [["plugin"], ["cli"], ["plugin", "cli"], ["web"], []])
def test_a_record_of_the_tool_with_eighteen_slots_is_taken(agent, call, kinds):
    made = agent.post("/agent/maps", {"events": record(project_types=kinds)})
    assert made.status_code == 201
    assert call(None).get(made.json()["path"].removeprefix("/api/v1")).status_code == 200


# --- 에이전트: 확인하면서 종류를 고침 (Q128 가) -----------------------------------

def test_the_first_plan_tells_what_more_a_kind_would_look_for(me, agent):
    line = "고르면 더 찾는 자리가 있는 종류: "
    cli, plugin = f"CLI 도구({', '.join(CLI)})", f"플러그인·MCP({', '.join(PLUGIN)})"
    for types, more in (([], f"{line}{cli}, {plugin}"), (["web"], f"{line}{cli}, {plugin}"), (["plugin"], line + cli), (["plugin", "cli"], None)):
        assert asked(agent, *types)[1]["project_types"]["more"] == more
    n = made(me)
    me.post(f"/cases/{n}/scope/approve")
    assert scope(me, n)["project_types"]["more"] is None  # 확인한 뒤에는 고를 수 없다


@pytest.mark.parametrize("skip", [False, True])
def test_a_kind_corrected_with_the_confirmation_is_searched_at_once_and_marked(db, me, agent, skip):
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = '0.5' WHERE setting_key = 'scope.skip_confidence'")
    job, first = asked(agent, "web")
    done = agent.post(f"/agent/cases/{job}/confirm", {"project_types": ["plugin"], **({"skip_reason": "물을 사람이 없음"} if skip else {})})
    assert done.status_code == 200 and done.json() == {"job_id": job, "status": "researching", "status_text": "조사 중"}  # 묻지 않고 바로 시작. 답의 꼴도 그대로
    plan = scope(me, job)
    added = [i for i in plan["items"] if i["slot"] in BOTH]
    assert plan["status"] == "fixed" and in_plan(plan) == PLUGIN and all(i["included"] and i["reason"] == slots.LATE for i in added)
    assert [i for i in plan["items"] if i not in added] == first["items"]
    late = {"label": slots.LATE, "slots": PLUGIN}
    assert me.get(f"/cases/{job}/shelf").json()["late_slots"] == late == me.get(f"/cases/{job}/flow").json()["late_slots"]
    assert names(me, job) == NEW + PLUGIN


def test_the_confirmation_takes_away_the_slots_of_a_wrong_guess(me, agent):
    job, _ = asked(agent, "cli")
    assert agent.post(f"/agent/cases/{job}/confirm", {"project_types": ["web"]}).status_code == 200
    assert in_plan(scope(me, job)) == [] and names(me, job) == NEW and me.get(f"/cases/{job}/shelf").json()["late_slots"] is None
    both, _ = asked(agent, "cli")
    agent.post(f"/agent/cases/{both}/confirm", {"project_types": ["cli", "plugin"]})
    assert me.get(f"/cases/{both}/shelf").json()["late_slots"]["slots"] == ["주고받는 방식"]  # 처음부터 있던 자리는 표시하지 않는다


def test_a_refused_confirmation_changes_nothing(me, agent):
    job, first = asked(agent, "web")
    assert agent.post(f"/agent/cases/{job}/confirm", {"project_types": ["plugin"], "skip_reason": "급함"}).json()["gate_id"] == "G1"
    assert scope(me, job) == first and names(me, job) == NEW and me.get(f"/cases/{job}/shelf").json()["late_slots"] is None


def test_a_tool_that_does_not_know_the_new_line_works_as_before(me, agent):
    """이미 깔린 스킬이 읽던 칸은 모두 그대로이고 more 하나만 늘었다. 그 스킬이 보내던 대로 보내면 예전처럼 시작한다."""
    job, plan = asked(agent, "web")
    kinds = plan["project_types"]
    assert set(kinds) == {"source", "types", "more"} and all(set(t) == {"key", "name", "chosen"} for t in kinds["types"])
    assert set(plan) == {"scope_id", "version_no", "revision_no", "status", "approved_by_kind", "skip_reason", "confidence", "stop_rule", "aliases", "project_types",
                         "advice", "items", "diff", "history"}
    assert agent.post(f"/agent/cases/{job}/confirm").json()["status"] == "researching" and names(me, job) == NEW


# --- 볼 곳 -----------------------------------------------------------------

def test_each_slot_has_places_that_a_reader_may_open():
    by = {n: field_places.for_kind_slot(n) for n in slots.FOR_KINDS}
    assert all(len(rows) == field_places.READY and all(r["link_url"].startswith("https://") for r in rows) for rows in by.values())
    listed = field_places.general(set(range(2, 24)))
    assert {r["slot_id"] for r in listed} == set(range(2, 24)) and not [r for r in field_places.general(set(range(2, 20))) if r["slot_id"] >= 20]
    assert len({r[2] for r in field_places.FOR_KINDS}) == len(field_places.FOR_KINDS)
