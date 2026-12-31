"""에이전트가 맡기고 받아 가기까지 (quickstart Q12·Q13, FR-080~086)."""
import json
import re
from pathlib import Path

import httpx
import httpx2
import pytest
from research_kit import FULL, one, rows, run

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import llm
from fogmap_web.integrations.llm.claude import ClaudeProvider
from fogmap_web.integrations.llm.fake import REPLIES, FakeProvider
from fogmap_web.integrations.llm.ollama import OllamaProvider
from fogmap_web.modules.m01_accounts import tokens
from fogmap_web.modules.m06_ledger import ingest
from fogmap_web.modules.m10_setups import handoff
from fogmap_web.worker import research_loop



@pytest.fixture
def agent(me, call, db):
    with db.tx() as t:
        made = tokens.issue(t, 1, "user", "agent", "내 도구")
    return call(Principal("agent", 1, token_id=made["token_id"]))


def finish(agent, db):
    """맡기고, 볼 곳을 줄이고, 확인하고, 끝까지 돌린다."""
    job = agent.post("/agent/cases", FULL).json()["job_id"]
    with db.tx() as t:
        t.run("UPDATE scope_item SET included = FALSE WHERE slot_id NOT IN (2, 5) AND scope_id = (SELECT scope_id FROM scope_plan WHERE case_id = %s)", job)
    assert agent.post(f"/agent/cases/{job}/confirm").json()["status"] == "researching"
    assert agent.get(f"/agent/cases/{job}/result").status_code == 409
    run(research_loop)
    return job


def test_from_idea_to_result(agent, db, call, people):
    job = finish(agent, db)
    got = agent.get(f"/agent/cases/{job}/progress").json()
    assert got["stage"] == "shelf" and min(got["usage"].values()) > 0
    assert got["usage"]["pages"] == one(db, "SELECT COUNT(*) FROM research_event WHERE event_kind = 'open'")
    result = agent.get(f"/agent/cases/{job}/result").json()
    assert result["bundle_version"] == 1 and result["items"]
    for item in result["items"]:
        assert item["name"] and item["reason"] and set(item["source_path"]) == {"field", "query", "site", "page_url"}
    agent.get(f"/agent/cases/{job}/result")
    assert [r["channel"] for r in rows(db, "SELECT channel FROM result_delivery WHERE case_id = %s AND token_id IS NOT NULL", job)] == ["api"] * 2
    # 같은 계정의 화면에도 보이고, 남에게는 있는지도 알리지 않는다
    assert call(people.user).get(f"/cases/{job}").status_code == 200
    other = call(Principal("agent", 2, token_id=99))
    texts = {other.get(f"/agent/cases/{n}/{what}").text for n in (job, 987654) for what in ("progress", "result")}
    assert len(texts) == 1 and other.post(f"/agent/cases/{job}/confirm").status_code == 404


def test_slots_added_at_the_confirmation_are_told_apart_to_the_end(agent, db, me):
    """끼우는 부품이라고 고쳐 확인하면(Q128) 그 자리를 실제로 조사하고, 결과와 계보에서 처음 범위안에 없던 자리라고 말한다."""
    job = agent.post("/agent/cases", {**FULL, "project_types": []}).json()["job_id"]
    with db.tx() as t:
        t.run("UPDATE case_research_mode SET mode = 'all' WHERE case_id = %s", job)  # 처음 값은 확인이 필요한 볼 곳만 찾는다
        t.run("UPDATE scope_item SET included = FALSE WHERE slot_id <> 2 AND scope_id = (SELECT scope_id FROM scope_plan WHERE case_id = %s)", job)
    assert agent.post(f"/agent/cases/{job}/confirm", {"project_types": ["plugin"]}).status_code == 200
    run(research_loop)
    late = {"label": "범위 확인 때 종류를 고쳐 더해진 자리", "slots": ["붙는 프로그램", "끼워 넣는 법", "주고받는 방식"]}
    result = agent.get(f"/agent/cases/{job}/result").json()
    assert me.get(f"/cases/{job}/flow").json()["late_slots"] == late
    fields = {i["source_path"]["field"] for i in result["items"]} | {i["field"] for i in result["not_handed"]}
    added = {f"{s} ({late['label']})" for s in late["slots"]}
    assert "late_slots" not in result and fields & added and not fields & set(late["slots"]) and "알고리즘·모델·연구 방법" in fields
    found = {i["slot"]: i for i in me.get(f"/cases/{job}/shelf").json()["items"]}
    searched = {r["field_label"] for r in rows(db, "SELECT DISTINCT field_label FROM research_event WHERE case_id = %s AND event_kind = 'search'", job)}
    assert set(late["slots"]) | {"알고리즘·모델·연구 방법"} <= searched and set(late["slots"]) & set(found) and "알고리즘·모델·연구 방법" in found  # 가짜 검색은 늘 같은 것을 주어 자리마다 남지는 않는다
    for slot, i in found.items():
        trace = me.get(f"/candidates/{i['candidate_id']}/trace").json()
        assert trace["field"] == slot and trace.get("field_note") == (late["label"] if slot in late["slots"] else None)
    with db.read() as r:  # 고른 이유 문서와 엔진에 넘기는 기록
        made = handoff.files(r, r.one("SELECT * FROM research_case WHERE case_id = %s", job))
        [first] = [e for e in ingest.export(r, job) if e["step"] == "scope"]
    [reasons] = [v for k, v in made.items() if "고른것" in k]
    [out] = [json.loads(v) for k, v in made.items() if k.endswith(".json")]
    [guide] = [v for k, v in made.items() if "반영지침" in k]
    picked = {c["slot"] for c in out["chosen"]} & set(late["slots"])
    assert picked and reasons.count(late["label"]) == len(late["slots"])  # 고른 것이 있는 자리는 그 묶음에서, 없는 자리는 '아직 고른 것 없음'에서 한 번씩
    assert guide.count(late["label"]) == len([c for c in out["chosen"] if c["slot"] in picked])
    assert "late_slots" not in out  # 내보내는 json 의 칸은 그대로다
    assert first["reason"] == f"{late['label']}: {', '.join(late['slots'])}"


def test_added_slots_that_were_not_searched_are_told_apart_too(agent, db):
    """조사 방식이 처음 값(확인이 필요한 것만)이면 더해진 자리가 '모델이 아는 것'에만 남을 수 있다. 거기서도 처음 범위안에 없던 자리라고 말한다."""
    job = agent.post("/agent/cases", {**FULL, "project_types": []}).json()["job_id"]
    assert one(db, "SELECT mode FROM case_research_mode WHERE case_id = %s", job) == "needed"
    assert agent.post(f"/agent/cases/{job}/confirm", {"project_types": ["plugin"]}).status_code == 200
    run(research_loop)
    late, plain = "범위 확인 때 종류를 고쳐 더해진 자리", ["붙는 프로그램", "끼워 넣는 법", "주고받는 방식"]
    marked = {f"{s} ({late})" for s in plain}
    result = agent.get(f"/agent/cases/{job}/result").json()
    known = result["model_known"]["items"]
    assert {k["slot"] for k in known if late in k["slot"]} == marked and not {k["slot"] for k in known} & set(plain)
    assert "라이선스·비용·보안" in {k["slot"] for k in known}  # 처음부터 있던 자리에는 붙지 않는다
    assert all(set(k) == {"slot", "name"} for k in known)  # 칸은 늘지 않는다
    with db.read() as r:
        made = handoff.files(r, r.one("SELECT * FROM research_case WHERE case_id = %s", job))
    [guide] = [v for k, v in made.items() if "반영지침" in k]
    [reasons] = [v for k, v in made.items() if "고른것" in k]
    [out] = [json.loads(v) for k, v in made.items() if k.endswith(".json")]
    unresolved = [line for line in guide.splitlines() if line.startswith("| U")]
    empty = reasons.split("## 아직 고른 것 없음")[1]
    for slot in plain:
        here = [line for line in unresolved if slot in line]
        assert here and all(late in line for line in here)
        assert f"{slot} ({late})" in empty.replace("\\", "")
    assert {k["slot"] for k in out["model_known"]} >= set(plain)  # json 의 slot 은 slots 의 이름과 맞추는 열쇠라 그대로 두고, 까닭의 글에서 말한다
    assert {u["why"] for u in out["unresolved"] if late in u["why"]} == {f"모델이 아는 것, 확인 안 함 ({m})" for m in marked}


def test_items_without_a_full_path_are_left_out(agent, db):
    job = finish(agent, db)
    before = len(agent.get(f"/agent/cases/{job}/result").json()["items"])
    with db.tx() as t:
        t.run("UPDATE research_event SET site = NULL WHERE event_kind = 'open' AND candidate_id = "
              "(SELECT MIN(e.candidate_id) FROM (SELECT candidate_id FROM research_event WHERE event_kind = 'select') e)")
    assert len(agent.get(f"/agent/cases/{job}/result").json()["items"]) == before - 1


def test_q13_operator_first_then_scope(agent, call, people, db):
    job = agent.post("/agent/cases", {**FULL, "want": "옛 글을 지우기"}).json()
    assert job["status"] == "awaiting_operator"
    assert agent.post(f"/agent/cases/{job['job_id']}/confirm").json()["gate_id"] == "G4"
    assert run(research_loop) == 0 and rows(db, "SELECT * FROM research_event") == []
    operator = call(people.operator)
    [ask] = operator.get("/ops/approvals").json()
    operator.post(f"/ops/approvals/{ask['approval_id']}", {"decision": "approved"})
    blank = agent.post(f"/agent/cases/{job['job_id']}/confirm", {"skip_reason": "  "})
    assert (blank.status_code, blank.json()["gate_id"]) == (409, "G1")  # 승인 뒤에는 G1 부터
    assert agent.post(f"/agent/cases/{job['job_id']}/confirm").status_code == 200


def _shape(value):
    if isinstance(value, dict):
        return {k: _shape(v) for k, v in value.items()}
    return [_shape(value[0])] if isinstance(value, list) and value else type(value).__name__


def test_changing_the_language_model_keeps_the_contract(agent, db, monkeypatch):
    """세 제공자로 같은 일을 하고 응답의 모양이 같은지 본다. 바깥 제공자의 답은 가짜 응답의 글을 빌린다."""
    def text(asked, task=None):
        shared, _, rest = asked.partition("\n")
        both = json.loads(shared) | (json.loads(rest) if rest else {})
        task = task or ("idea_plan" if "guesses" in str(schema[0]) else next(
            t for t, key in (("known_draft", "unsure"), ("item_needs", "needs_id"), ("scope_draft", "stop_rule"), ("search_queries", "queries"), ("judge_candidates", "picked"),
                             ("concept_cards", "concepts"), ("method_template", "spec_weight"), ("compare_list", "names")) if key in str(schema[0])))
        return json.dumps(REPLIES[task](both), ensure_ascii=False)
    schema = [None]

    def claude(request):
        body = json.loads(request.content)
        schema[0] = body["output_config"]["format"]["schema"]
        asked = "\n".join(b["text"] for b in body["messages"][0]["content"])
        return httpx2.Response(200, json={
            "id": "m", "type": "message", "role": "assistant", "model": body["model"], "stop_reason": "end_turn", "stop_sequence": None,
            "content": [{"type": "text", "text": text(asked)}], "usage": {"input_tokens": 1000, "output_tokens": 100}})

    def ollama(request):
        if request.method == "GET":
            return httpx.Response(200, json={"models": [{"name": "m:latest", "size": 1}] if request.url.path == "/api/tags" else []})
        body = json.loads(request.content)
        return httpx.Response(200, text=json.dumps({"message": {"content": text(body["messages"][1]["content"], now[0])}, "done": True,
                                                    "done_reason": "stop", "prompt_eval_count": 1000, "eval_count": 100}))
    now, real = [None], OllamaProvider._complete  # 나눠 물으면 답 모양만으로는 단계를 알 수 없어 이름을 엿본다
    monkeypatch.setattr(OllamaProvider, "_complete", lambda self, task, *rest: (now.__setitem__(0, task), real(self, task, *rest))[1])
    shapes, costs = [], []
    for provider in (FakeProvider(), ClaudeProvider("claude-sonnet-5-6", "k", httpx2.Client(transport=httpx2.MockTransport(claude))),
                     OllamaProvider("m", "http://o.test", transport=httpx.MockTransport(ollama))):
        monkeypatch.setattr(llm, "provider", lambda models=None, p=provider: p)
        job = finish(agent, db)
        shapes.append([_shape(agent.get(f"/agent/cases/{job}/{what}").json()) for what in ("progress", "result")])
        costs.append(one(db, "SELECT SUM(cost_usd) FROM llm_usage WHERE case_id = %s", job))
    assert shapes[0] == shapes[1] == shapes[2]
    assert costs[0] == costs[2] == 0 and costs[1] == pytest.approx(0.003 * one(
        db, "SELECT SUM(calls) FROM llm_usage WHERE model = 'claude-sonnet-5-6'"))
