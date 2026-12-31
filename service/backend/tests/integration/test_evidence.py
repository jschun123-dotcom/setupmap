"""버린 것 넘기기, 엇갈린 후보, 견준 AI 밝히기, 학습으로 보내는 길 (결정 067의 22·20·15·25). 인터넷과 모델은 가짜다."""
from datetime import timedelta

import httpx
import pytest
from research_kit import COMPARE, FULL, one, rows, run, start

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import judge_client
from fogmap_web.integrations.llm import others as others_module
from fogmap_web.integrations.llm.base import LlmError
from fogmap_web.integrations.llm.fake import FakeProvider
from fogmap_web.modules.m05_judging import second
from fogmap_web.modules.m15_release import service
from fogmap_web.worker import compare_list, research_loop


@pytest.fixture
def judge(db, monkeypatch):
    """현행 판정 모델. judge.say(이름) 이 확신이고, judge.up 이 거짓이면 닿지 않는다."""
    class Fake:
        up, seen = True, []

        def say(self, name):
            return 0.5

        def answer(self, request):
            if not self.up:
                return httpx.Response(500)
            import json
            asked = json.loads(request.content)
            self.seen.append(asked)
            order = [{"index": i, "confidence": self.say(c["name"])} for i, c in enumerate(asked["candidates"])]
            return httpx.Response(200, json={"order": order, "model_version": "m1"})

    fake = Fake()
    fake.seen = []
    monkeypatch.setattr(judge_client, "_client", lambda timeout: httpx.Client(
        base_url="http://judge", transport=httpx.MockTransport(fake.answer)))
    with db.tx() as t:
        t.insert("engine_version", engine_version_id=5, kind="judge_model", version_label="judge@1", status="promoted",
                 irreversible=False, created_at=db.now())
        service.set_champion(t, "judge_model", 5)
    return fake


# --- 20 두 판정이 엇갈린 후보 -------------------------------------------------

@pytest.mark.parametrize("confidence, want", [
    (1.0, "use"), (0.8, "use"), (0.79, None), (0.5, None), (0.21, None), (0.2, "irrelevant"), (0.0, "irrelevant")])
def test_only_a_clear_answer_is_a_verdict(confidence, want):
    got = second.verdict(confidence)
    assert (got and got[0]) == want
    assert got is None or got[1] >= 0.8


def test_disagreement_is_listed_and_follows_the_lower_side(me, db, judge):
    judge.say = lambda name: 0.05
    n = start(me)
    run(research_loop)
    used = rows(db, "SELECT candidate_id FROM judgement WHERE judge_kind = 'llm' AND label = 'use' ORDER BY candidate_id")
    asked = one(db, "SELECT COUNT(DISTINCT candidate_id) FROM judgement WHERE judge_kind = 'llm'")
    got = me.get(f"/cases/{n}/split").json()
    assert (got["state"], got["asked"], got["said"]) == ("done", asked, asked)
    unsure = rows(db, "SELECT candidate_id FROM judgement WHERE judge_kind = 'llm' AND label = 'unknown'")
    assert {i["candidate_id"] for i in got["items"]} == {r["candidate_id"] for r in [*used, *unsure]} and used
    first = next(i for i in got["items"] if i["candidate_id"] == used[0]["candidate_id"])
    assert first["conflict"] == {"a": {"judge": "judge_model", "label": "irrelevant"}, "b": {"judge": "llm", "label": "use"}}
    shelf = {i["candidate_id"]: i for i in me.get(f"/cases/{n}/shelf").json()["items"]}
    assert not any(shelf[u["candidate_id"]]["selected"] for u in used)
    assert rows(db, "SELECT DISTINCT engine_version_id FROM judgement WHERE judge_kind = 'judge_model'") == [{"engine_version_id": 5}]
    # 언어 모델이 모른다고 한 것은 판정 모델이 답했어도 사람에게 묻는다
    assert {q["candidate_id"] for q in me.get(f"/cases/{n}/questions").json()} == {u["candidate_id"] for u in unsure}
    me.post(f"/cases/{n}/questions/{first['candidate_id']}", {"answer": "use"})
    assert next(i for i in me.get(f"/cases/{n}/split").json()["items"] if i["candidate_id"] == first["candidate_id"])["answer"] == "use"


def test_a_vague_model_changes_nothing(me, db, judge):
    n = start(me)
    run(research_loop)
    got = me.get(f"/cases/{n}/split").json()
    assert (got["state"], got["said"], got["items"]) == ("done", 0, []) and got["asked"] > 0
    assert one(db, "SELECT COUNT(*) FROM judgement WHERE judge_kind = 'judge_model'") == 0
    assert any(i["selected"] for i in me.get(f"/cases/{n}/shelf").json()["items"])


def test_operator_sees_answer_rates_per_version(me, call, people, db, judge):
    """물은 후보 가운데 뚜렷한 답과 '쓸모 있음'의 비율(결정 121). 닿지 않은 조사는 세지 않고, 물은 적 없는 판은 값 없음."""
    ops = call(people.operator)
    with db.tx() as t:
        t.insert("engine_version", engine_version_id=6, kind="judge_model", version_label="judge@2", status="promoted",
                 irreversible=False, created_at=db.now() + timedelta(minutes=1))
    empty = {"scopes": 0, "asked": 0, "said": 0, "use": 0, "said_rate": None, "use_rate": None}
    assert ops.get("/ops/judge-answers").json() == [
        {"engine_version_id": 6, "version_label": "judge@2", **empty}, {"engine_version_id": 5, "version_label": "judge@1", **empty}]

    given = {}  # 이름 → 확신. 처음 본 차례대로 쓸모 있음, 무관, 어중간
    judge.say = lambda name: given.setdefault(name, (0.9, 0.1, 0.5)[len(given) % 3])
    start(me)
    run(research_loop)
    # 모델은 읽을 차례를 정할 때도 불리므로, 부른 수가 아니라 언어 모델이 판정한 후보로 기대값을 센다
    values = [given[r["cand_name"]] for r in rows(db, "SELECT cand_name FROM candidate c WHERE EXISTS (SELECT 1 FROM judgement j "
                                                  "WHERE j.candidate_id = c.candidate_id AND j.judge_kind = 'llm')")]
    asked, said, use = len(values), sum(v != 0.5 for v in values), values.count(0.9)
    assert 0 < use < said < asked
    want = {"engine_version_id": 5, "version_label": "judge@1", "scopes": 1, "asked": asked, "said": said, "use": use,
            "said_rate": round(said / asked, 4), "use_rate": round(use / asked, 4)}
    assert ops.get("/ops/judge-answers").json()[1] == want

    judge.up = False
    start(me)
    run(research_loop)
    assert one(db, "SELECT COUNT(*) FROM second_opinion WHERE state = 'down' AND asked_count > 0") == 1
    with db.tx() as t:
        service.set_champion(t, "judge_model", 6)
    judge.up, judge.say = True, lambda name: 0.5
    start(me)
    run(research_loop)
    new, old = ops.get("/ops/judge-answers").json()
    assert old == want
    assert new["asked"] > 0 and (new["said"], new["said_rate"], new["use_rate"]) == (0, 0, 0)  # 물었는데 없던 것은 0


def test_judge_answers_are_for_operators_only(me, call):
    assert me.get("/ops/judge-answers").status_code == 403
    assert call(None).get("/ops/judge-answers").status_code == 401


@pytest.mark.parametrize("deployed, state", [(False, "no_model"), (True, "down")])
def test_research_ends_without_the_model(me, db, request, deployed, state):
    if deployed:
        request.getfixturevalue("judge").up = False
    n = start(me)
    assert me.get(f"/cases/{n}/split").json()["state"] == "not_asked"
    run(research_loop)
    assert me.get(f"/cases/{n}").json()["status"] == "shelf"
    assert me.get(f"/cases/{n}/split").json()["state"] == state
    assert one(db, "SELECT COUNT(*) FROM second_opinion WHERE case_id = %s", n) == 1


def test_the_model_always_gets_the_purpose_in_three_lines(me, judge):
    """읽을 차례를 물을 때와 한 번 더 물을 때 모두. 나머지 요청의 꼴은 옛 판이 받던 그대로"""
    start(me)
    run(research_loop)
    assert {a["purpose"] for a in judge.seen} == {"\n".join(FULL[f] for f in ("situation", "want", "outcome"))}
    assert len(judge.seen) >= 2 and all(set(a) == {"purpose", "candidates"} for a in judge.seen)


# --- 22 버린 것과 까닭 -------------------------------------------------------

def test_everything_not_handed_comes_with_its_reason(call, db, me, judge):
    agent = call(Principal("agent", 1, token_id=None))
    n = start(me)
    flip = {}
    judge.say = lambda name: 0.05 if flip.setdefault("name", name) == name else 0.5
    run(research_loop)
    got = agent.get(f"/agent/cases/{n}/result").json()
    every = [i["name"] for i in me.get(f"/cases/{n}/shelf").json()["items"]]
    assert sorted([i["name"] for i in got["items"]] + [i["name"] for i in got["not_handed"]]) == sorted(every)
    assert got["items"] and all(i["reason"] and i["field"] for i in got["not_handed"])
    by_state = {s: [i for i in got["not_handed"] if i["state"] == s] for s in ("not_selected", "not_read", "incomplete")}
    assert by_state["incomplete"] == [] and all(i["page_url"] for i in by_state["not_selected"])
    assert all("page_url" not in i for i in by_state["not_read"])
    split = next(i for i in got["not_handed"] if i["name"] == flip["name"])
    # 고른 쪽의 이유를 버린 까닭으로 내지 않는다
    assert split["reason"] == "판정이 엇갈려 낮은 쪽을 따름(판정 모델: 무관, 언어 모델: 쓸모 있음)"


def test_a_chosen_one_without_a_path_is_named(call, db, me):
    n = start(me)
    run(research_loop)
    with db.tx() as t:
        t.run("UPDATE research_event SET site = NULL WHERE event_kind = 'open' AND candidate_id = "
              "(SELECT MIN(e.candidate_id) FROM (SELECT candidate_id FROM research_event WHERE event_kind = 'select') e)")
    got = call(Principal("agent", 1, token_id=None)).get(f"/agent/cases/{n}/result").json()
    assert len([i for i in got["not_handed"] if i["state"] == "incomplete"]) == 1


# --- 15 견준 목록을 누구에게 물었나 --------------------------------------------

class Other(FakeProvider):
    name = "other-model"


class Broken(FakeProvider):
    def ask(self, *_):
        raise LlmError()


@pytest.mark.parametrize("more, want, lists", [([], "same", 1), ([Other()], "both", 2), ([Broken()], "same", 1)])
def test_who_was_asked(me, db, monkeypatch, more, want, lists):
    monkeypatch.setattr(compare_list, "others", lambda: more)
    n = start(me)
    assert me.get(f"/cases/{n}/proof").json()["compared_with"] is None
    run(research_loop)
    assert me.get(f"/cases/{n}").json()["status"] == "shelf"
    assert me.get(f"/cases/{n}/proof").json()["compared_with"] == want
    assert one(db, "SELECT COUNT(DISTINCT tool_alias) FROM other_tool_result WHERE case_id = %s", n) == lists
    assert one(db, "SELECT COUNT(*) FROM research_event WHERE event_kind = 'compare'") == 1 + len(more)
    assert one(db, "SELECT COUNT(DISTINCT item_key) FROM other_tool_result WHERE case_id = %s", n) == len(COMPARE["names"])


def test_a_wrong_setting_does_not_stop_research(monkeypatch):
    monkeypatch.setenv("FOGMAP_LLM_COMPARE", "nobody:x")
    events = compare_list.fetch_all(FULL)
    assert [e["alias"] for e in events] == ["비교 목록", "비교 목록 2"] and events[1]["names"] == []


def test_setting_names_models(monkeypatch):
    monkeypatch.setenv("FOGMAP_LLM_COMPARE", " ollama:gemma3:12b , fake ")
    monkeypatch.setenv("FOGMAP_LLM_BASE_URL", "http://models")
    first, last = others_module.others()
    assert (first.name, first.model, last.name) == ("ollama", "gemma3:12b", "fake")
    monkeypatch.setenv("FOGMAP_LLM_COMPARE", "")
    assert others_module.others() == []


# --- 25 사람이 답한 것을 학습으로 ----------------------------------------------

EXPORT = "/ops/pipeline/training-answers"


@pytest.fixture
def answered(me, web):
    n = start(me)
    run(research_loop)
    first = me.get(f"/cases/{n}/questions").json()[0]
    me.post(f"/cases/{n}/questions/{first['candidate_id']}", {"answer": "irrelevant"})
    return n, first


def test_answers_go_only_with_consent(me, call, people, answered):
    n, first = answered
    ci = call(Principal("ci", 9, "operator"))
    path = f"/cases/{n}/training-consent"
    none = {"answers": [], "excluded": 0, "without_consent": 1}
    assert me.get(path).json() == {"agreed": False, "answers": 1}
    assert ci.post(EXPORT, {"excluded": ["a/b"]}).json() == none
    for _ in range(2):
        assert me.put(path, {"agreed": True}).status_code == 204
    purpose = "\n".join(FULL[f] for f in ("situation", "want", "outcome"))  # 판정 모델에게 물을 때와 같은 글
    assert ci.post(EXPORT, {"excluded": ["a/b"]}).json() == {
        "answers": [{"case_id": n, "purpose": purpose, "candidate": first["name"], "label": 0}], "excluded": 0, "without_consent": 0}
    me.put(path, {"agreed": False})
    assert me.get(path).json()["agreed"] is False and ci.post(EXPORT, {"excluded": ["a/b"]}).json() == none
    me.put(path, {"agreed": True})
    assert len(ci.post(EXPORT, {"excluded": ["a/b"]}).json()["answers"]) == 1
    other = call(people.other)
    assert other.get(path).status_code == other.put(path, {"agreed": True}).status_code == 404


def test_test_material_never_leaves(me, call, db, answered):
    n, first = answered
    me.put(f"/cases/{n}/training-consent", {"agreed": True})
    page = one(db, "SELECT page_url FROM research_event WHERE event_kind = 'open' AND candidate_id = %s", first["candidate_id"])
    ci = call(Principal("ci", 9, "operator"))
    above = "https://" + page.split("/")[2]  # 그 주소를 품은 윗주소
    for listed in (page, above):
        assert ci.post(EXPORT, {"excluded": [listed]}).json() == {"answers": [], "excluded": 1, "without_consent": 0}
    for nothing in ([], [" "]):
        assert ci.post(EXPORT, {"excluded": nothing}).status_code == 422
    assert me.post(EXPORT, {"excluded": ["a/b"]}).status_code == 403


def test_anonymized_cases_do_not_go(me, call, db, answered):
    n, _ = answered
    me.put(f"/cases/{n}/training-consent", {"agreed": True})
    with db.tx() as t:
        t.insert("case_anonymized", case_id=n, anonymized_at=db.now(), rule_source="retention_service", rule_days=1)
    got = call(Principal("ci", 9, "operator")).post(EXPORT, {"excluded": ["a/b"]}).json()
    assert got == {"answers": [], "excluded": 0, "without_consent": 1}
