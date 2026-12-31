"""MCP 툴 넷 (contracts/mcp-tools.md 의 시험 여섯, FR-080~085). 진짜 토큰으로 진짜 입구를 두드린다."""
import json
import logging
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from fogmap_web.main import create_app
from fogmap_web.modules.m01_accounts import tokens

HEAD = {"accept": "application/json, text/event-stream", "mcp-protocol-version": "2025-06-18"}
WANT = {"want": "화분에 물 줄 날 알리기"}
RISKY = {"want": "옛 글을 모두 지우기"}


class Agent:
    def __init__(self, http, token):
        self.http, self.token = http, token

    def rpc(self, method, params):
        return self.http.post("/api/v1/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                              headers={**HEAD, **({"authorization": f"Bearer {self.token}"} if self.token else {})})

    def raw(self, tool, **arguments):
        r = self.rpc("tools/call", {"name": tool, "arguments": arguments})
        assert r.status_code == 200, r.text
        return r

    def call(self, tool, **arguments):
        """(정상인가, 답). 오류면 낱말."""
        got = self.raw(tool, **arguments).json()["result"]
        text = got["content"][0]["text"]
        if got.get("isError"):
            return False, text
        assert json.loads(text) == got["structuredContent"]
        return True, got["structuredContent"]


@pytest.fixture
def world(db, people):
    with db.tx() as t:
        a, b, ci = (tokens.issue(t, user, role, kind, name)["token"] for user, role, kind, name in (
            (1, "user", "agent", "내 도구"), (2, "user", "agent", "남의 도구"), (9, "operator", "ci", "CI")))
    with TestClient(create_app(), base_url="https://setupmap.example.com") as http:
        yield SimpleNamespace(a=Agent(http, a), b=Agent(http, b), ci=Agent(http, ci), nobody=Agent(http, None))


def one(db, sql, *args):
    with db.read() as r:
        return r.scalar(sql, *args)


def setting(db, value):
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = %s WHERE setting_key = 'scope.skip_confidence'", value)


def test_tools_and_their_inputs(world):
    tools = {t["name"]: t["inputSchema"] for t in world.a.rpc("tools/list", {}).json()["result"]["tools"]}
    assert set(tools) == {"start_research", "confirm_scope", "get_progress", "get_result_summary", "get_design_files"}
    assert set(tools["start_research"]["properties"]) == {"situation", "want", "outcome", "who_where", "scope_when", "have", "cannot", "examples", "level"}
    assert tools["confirm_scope"]["required"] == ["job_id"] and set(tools["confirm_scope"]["properties"]) == {"job_id", "skip_reason", "project_types"}


def test_start_belongs_to_the_token_account(world, db):
    ok, got = world.a.call("start_research", **WANT)
    assert ok and (got["status"], got["status_text"], got["scope"]["status"]) == ("scope_pending", "범위안 확인 대기", "draft")
    with db.read() as r:
        case = r.one("SELECT owner_user_id, channel, agent_client_label FROM research_case WHERE case_id = %s", got["job_id"])
    assert tuple(case.values()) == (1, "agent", "내 도구")
    assert one(db, "SELECT COUNT(*) FROM clarify_question") == 0  # 되물을 사람이 없다
    assert world.a.call("start_research") == (False, "invalid")
    assert world.a.call("start_research", want="가" * 1001) == (False, "invalid")


def test_1_other_accounts_and_missing_jobs_look_the_same(world):
    job = world.a.call("start_research", **WANT)[1]["job_id"]
    for tool in ("confirm_scope", "get_progress", "get_result_summary", "get_design_files"):
        other, missing = world.b.raw(tool, job_id=job), world.b.raw(tool, job_id=987654)
        assert other.content == missing.content and b"not_found" in other.content


def test_2_only_agent_tokens(world):
    assert world.ci.rpc("tools/list", {}).status_code == 403
    assert world.nobody.rpc("tools/list", {}).status_code == 401
    assert Agent(world.a.http, "fgm_agent_wrong").rpc("tools/list", {}).status_code == 401


def test_person_session_does_not_open_the_agent_entrance(world, db):
    from fogmap_web.auth import session
    with db.tx() as t:
        raw = session.start(t, 1)
    r = world.nobody.http.post("/api/v1/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                               headers={**HEAD, "cookie": f"{session.COOKIE}={raw}"})
    assert r.status_code == 403


@pytest.mark.parametrize("limit, reason", [("0.1", "   "), (None, "급함"), ("0.51", "급함"), ("0.1", "")])
def test_3_skipping_needs_all_three(world, db, limit, reason):
    """연습용 범위안의 확신은 0.5."""
    setting(db, limit)
    job = world.a.call("start_research", **WANT)[1]["job_id"]
    assert world.a.call("confirm_scope", job_id=job, skip_reason=reason) == (False, "gate_G1")
    assert one(db, "SELECT COUNT(*) FROM research_event") == 0
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", job) == "scope_pending"


def test_skipping_when_sure_enough(world, db):
    setting(db, "0.5")
    job = world.a.call("start_research", **WANT)[1]["job_id"]  # 기준이 있어도 저절로 넘어가지 않고 범위안을 돌려준다
    assert world.a.call("confirm_scope", job_id=job, skip_reason=" 이미 본 분야 ")[1]["status"] == "researching"
    with db.read() as r:
        tally = r.one("SELECT confirms, skips, agent_skips FROM v_case_tally WHERE case_id = %s", job)
        plan = r.one("SELECT approved_by_kind, skip_reason FROM scope_plan WHERE case_id = %s", job)
    assert tuple(tally.values()) == (0, 0, 1) and tuple(plan.values()) == ("system_skip", "이미 본 분야")


def test_confirming_as_an_agent(world, db):
    job = world.a.call("start_research", **WANT)[1]["job_id"]
    for tool in ("get_result_summary", "get_design_files"):
        assert world.a.call(tool, job_id=job) == (False, "conflict")
    assert world.a.call("confirm_scope", job_id=job)[0]
    assert one(db, "SELECT approved_by_kind FROM scope_plan WHERE case_id = %s", job) == "agent"
    assert world.a.call("confirm_scope", job_id=job) == (False, "conflict")
    ok, got = world.a.call("get_progress", job_id=job)
    assert ok and got["stage"] == "researching" and got["usage"] == {"searches": 0, "pages": 0, "tokens": 0}


def test_the_type_a_person_corrected_goes_with_the_confirmation(world, db):
    got = world.a.call("start_research", want="동네 책 바꿔 읽는 웹사이트")[1]
    job, said = got["job_id"], got["scope"]["project_types"]
    assert (said["source"], [t["key"] for t in said["types"] if t["chosen"]]) == ("guess", ["web"])  # 보일 것이 답에 들어 있다
    for bad in (["game"], ["web"] * 11):
        assert world.a.call("confirm_scope", job_id=job, project_types=bad) == (False, "invalid")
    assert world.a.call("confirm_scope", job_id=job, project_types=["library"])[0]
    with db.read() as r:
        assert [tuple(x.values()) for x in r.all("SELECT type_key, source FROM case_project_type WHERE case_id = %s", job)] == [("library", "human")]


def test_4_operator_comes_first(world, db):
    setting(db, "0.1")
    ok, got = world.a.call("start_research", **RISKY)
    assert ok and (got["status"], got["status_text"]) == ("awaiting_operator", "운영자 승인 대기")
    for more in ({}, {"skip_reason": "급함"}, {"skip_reason": " "}):
        assert world.a.call("confirm_scope", job_id=got["job_id"], **more) == (False, "gate_G4")
    assert one(db, "SELECT COUNT(*) FROM research_event") == 0


def test_5_every_call_leaves_its_time(world, caplog):
    job = world.a.call("start_research", **WANT)[1]["job_id"]
    with caplog.at_level(logging.INFO, logger="fogmap_web.mcp"):
        for _ in range(100):
            world.a.call("get_progress", job_id=job)
    times = [float(m) for m in re.findall(r"tool=get_progress ms=([\d.]+) result=ok", caplog.text)]
    assert len(times) == 100
    print(f"get_progress 평균 {sum(times) / 100:.1f}ms")


def test_6_web_and_mcp_hit_the_same_gate(world, db, people, call):
    from fogmap_web.modules.m02_cases import state
    full = dict.fromkeys(("situation", "want", "outcome", "who_where", "scope_when", "have", "cannot"), "자세히 적음")
    jobs = [call(people.user).post("/cases", full).json()["case_id"], world.a.call("start_research", **full)[1]["job_id"]]
    for job in jobs:
        for _ in range(2):  # 두 번 눌러도 한 줄
            with pytest.raises(state.gates.GateBlocked), db.tx() as t:
                state.move(t, job, "researching")
    with db.read() as r:
        got = r.all("SELECT case_id, COUNT(*) AS n FROM gate_event WHERE gate_id = 'G1' AND status = 'blocked' GROUP BY case_id")
    assert {g["case_id"]: g["n"] for g in got} == dict.fromkeys(jobs, 1)
