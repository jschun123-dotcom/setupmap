"""프로젝트의 종류와 자리마다의 권함 (결정 099, 이슈 #439). 권하기만 하고 끄지 않는다.

놓쳐도 되는 정도(Q86)를 사람이 정하기 전에는 서비스가 아무 자리도 권하지 않는다. 잰 표는 eval/slot_types/ 에 자료로만 있다.
권하는 동작은, 정한 뒤에 넣을 표를 이 시험의 DB 에만 넣어(answered) 본다.
"""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations.llm.fake import REPLIES, FakeProvider
from fogmap_web.modules.m02_cases import clarify, kind_words, project_type

N = 900000000
FULL = {"want": "화분에 물 줄 날 알리기", "situation": "가", "outcome": "나", "who_where": "다", "scope_when": "라", "have": "마", "cannot": "바"}
WANTS = {"web": "동네 사람이 책을 바꿔 읽는 웹사이트", "desktop": "사진을 정리하는 데스크톱 프로그램", "mobile": "물 줄 날을 알리는 안드로이드 앱", "library": "날짜를 다루는 라이브러리",
         "research": "강화학습 실험", "data": "공공 기록을 모으는 파이프라인", "cli": "사진 이름을 바꾸는 명령줄 도구", "plugin": "Claude에 붙이는 스킬",
         "server": "REST API 서버", "notebook": "주피터 노트북으로 분석", None: "화분에 물 줄 날 알리기"}
SLOT_TYPES = Path(__file__).resolve().parents[3] / "eval/slot_types"
RESULT = json.loads((SLOT_TYPES / "result.json").read_text(encoding="utf-8")) if SLOT_TYPES.exists() else None  # 공개본에는 없음
NAMES = {"web": "웹 서비스", "desktop": "설치형 프로그램", "mobile": "휴대전화 앱", "library": "라이브러리", "research": "연구 코드", "data": "자료 처리",
         "cli": "CLI 도구", "plugin": "플러그인·MCP", "server": "서버와 API", "notebook": "분석 노트북"}
OLD = list(NAMES)[:6]  # 결정 134 전의 여섯. 자리마다의 표는 이 여섯만 쟀다
SENTENCES = json.loads((Path(__file__).resolve().parents[4] / "tests/fixtures/kind_sentences.json").read_text(encoding="utf-8"))


@pytest.fixture
def me(db, people, call):
    return call(people.user)


@pytest.fixture
def case(me):
    """그 종류로 짐작되는 글을 적어 만든 조사. None 이면 맞는 낱말이 없는 글."""
    def make(kind, **more):
        return me.post("/cases", {**FULL, "want": WANTS[kind], **more}).json()["case_id"]
    return make


def put(most):
    return subprocess.run([sys.executable, str(SLOT_TYPES / "put.py"), str(most)], capture_output=True, encoding="utf-8")


@pytest.fixture
def answered(db):
    """사람이 놓쳐도 되는 정도를 정하고, 그 기준으로 고른 표를 넣은 뒤."""
    sql = [x for x in "\n".join(line for line in put(RESULT["most"]).stdout.splitlines() if not line.startswith("--")).split(";") if x.strip()]
    for _ in range(2):  # 배포마다 다시 돌아도 같다
        with db.tx() as w:
            for one in sql:
                w.run(one)


def shown(plan):
    said = plan["project_types"]
    return said["source"], [t["key"] for t in said["types"] if t["chosen"]], [a["slot"] for a in plan["advice"]]


def table(db):
    with db.read() as r:
        return {(x["slot_id"], NAMES[x["type_key"]]): (x["fit"] == "rare", x["seen"], x["total"]) for x in r.all("SELECT * FROM slot_type_fit")}


def test_nothing_is_advised_until_a_person_sets_the_number(db, me, case):
    """놓쳐도 되는 정도는 사람이 정할 숫자다(Q86). 그 전에는 모든 칸이 '해당함'이고 잰 수도 화면에 가지 않는다."""
    assert table(db) == {(slot, name): (False, None, None) for slot in range(2, 24) for name in NAMES.values()}
    with db.read() as r:
        assert {t["type_key"]: t["type_name"] for t in r.all("SELECT * FROM project_type")} == NAMES and [t["type_key"] for t in r.all("SELECT type_key FROM project_type ORDER BY show_no")] == list(NAMES) and set(NAMES) == set(project_type.TYPES)
    for key in NAMES:
        assert shown(me.get(f"/cases/{case(key)}/scope").json()) == ("guess", [key], [])


def test_the_answered_table_is_what_was_measured(db, answered):
    measured = {(c["slot_id"], c["type"]): (c["rare"], c["seen"], c["total"]) for c in RESULT["cells"]}
    kept = table(db)
    assert {k: v for k, v in kept.items() if v[1] is not None} == measured and any(v[0] for v in kept.values())
    assert len(kept) == 22 * 10 and not any(v[0] for v in kept.values() if v[1] is None)  # 재지 않은 자리는 권하지 않는다


@pytest.mark.parametrize("most", [2, 10, "", "다섯"])
def test_another_number_needs_measuring_again(most):
    """정한 숫자가 잴 때의 숫자와 다르면 넣을 표를 내지 않는다."""
    got = put(most)
    assert got.returncode != 0 and "UPDATE" not in got.stdout


def test_the_kept_table_is_the_one_that_was_checked():
    """넣은 표는 고르는 쪽에서 만든 것 그대로이고, 적힌 놓침은 고르는 데 쓰지 않은 곳에서 그 표를 잰 값이다. 섞어 다시 만들면 값이 이 표의 것이 아니다."""
    of_one_slot = [c["total"] for c in RESULT["cells"] if c["slot_id"] == 5]
    assert sum(of_one_slot) == RESULT["chosen_on"] == 108 and RESULT["measured_on"] == 240
    assert RESULT["missed"]["low"] <= RESULT["missed"]["rate"] <= RESULT["missed"]["high"] <= RESULT["most"]
    assert all(100 * c["seen"] / c["total"] < RESULT["threshold"] for c in RESULT["cells"] if c["rare"])


def test_a_guess_only_advises(answered, me, case):
    n = case("web")
    plan = me.get(f"/cases/{n}/scope").json()
    assert shown(plan) == ("guess", ["web"], ["사전학습 모델", "평가지표·기준선"])
    assert "18곳 가운데" in plan["advice"][0]["why"] and "웹 서비스" in plan["advice"][0]["why"]
    assert all(i["included"] for i in plan["items"] if i["slot"] in ("사전학습 모델", "평가지표·기준선"))  # 끄지 않는다


def test_a_person_changes_the_type_and_the_items_stay(answered, me, case):
    n = case("web")
    before = me.get(f"/cases/{n}/scope").json()
    after = me.put(f"/cases/{n}/project-types", {"types": ["library"]}).json()
    assert shown(after) == ("human", ["library"], ["사전학습 모델"]) and after["items"] == before["items"] and after["revision_no"] == before["revision_no"]
    assert shown(me.get(f"/cases/{n}/scope").json()) == shown(after)


@pytest.mark.parametrize("types, slots", [(["web", "research"], []), (["web", "library"], ["사전학습 모델"])])  # 하나라도 해당하는 종류가 있으면 권하지 않는다
def test_two_types_are_advised_only_where_both_are_rare(answered, me, case, types, slots):
    assert shown(me.put(f"/cases/{case('web')}/project-types", {"types": types}).json()) == ("human", types, slots)


def test_no_word_means_no_guess(answered, me, case):
    """모르는 것을 웹 서비스라고 하지 않는다. 비어 있으면 권하지 않고, 사람이 고를 수 있다."""
    n = case(None)
    assert shown(me.get(f"/cases/{n}/scope").json()) == (None, [], [])
    assert shown(me.put(f"/cases/{n}/project-types", {"types": ["mobile"]}).json())[:2] == ("human", ["mobile"])


def test_only_what_the_person_wants_is_read(me, case):
    """다른 칸의 낱말에 끌려가지 않는다. 하고 싶은 것을 적지 않았을 때만 상황과 바라는 모습을 본다."""
    n = case("library", situation="지금은 웹사이트에서 찾음", cannot="휴대폰 앱은 안 됨")
    assert shown(me.get(f"/cases/{n}/scope").json())[1] == ["library"]
    n = case(None, situation="웹사이트에서 찾음")
    assert shown(me.get(f"/cases/{n}/scope").json())[1] == []
    assert project_type.guessed({"situation": "가", "outcome": "휴대폰으로 알림을 받음"}) == ("mobile",)
    assert project_type.guessed({"outcome": "나", "cannot": "휴대폰 앱은 안 됨"}) == ()


def test_what_a_person_chose_stays_over_the_guess(me, case):
    n = case("web")
    me.put(f"/cases/{n}/project-types", {"types": ["data"]})
    me.put(f"/cases/{n}/inputs/want", {"value": WANTS["mobile"]})  # 구상을 고쳐 범위안을 다시 만들어도
    assert shown(me.get(f"/cases/{n}/scope").json())[:2] == ("human", ["data"])


def test_an_old_case_is_not_advised(demo, call):
    plan = call(Principal("session", N + 1)).get(f"/cases/{N + 3}/scope").json()
    assert shown(plan) == (None, [], [])


def test_only_before_the_scope_is_fixed(me, case):
    n = case("web")
    assert [me.put(f"/cases/{n}/project-types", {"types": bad}).status_code for bad in ([], ["game"])] == [422, 422]
    me.post(f"/cases/{n}/scope/approve")
    assert me.put(f"/cases/{n}/project-types", {"types": ["data"]}).status_code == 409


def test_the_model_is_not_asked_and_its_word_is_not_used(me, monkeypatch):
    """종류는 규칙으로만 짐작한다(결정 110). 언어 모델이 종류를 말해도 쓰지 않는다."""
    real = REPLIES["idea_plan"]
    monkeypatch.setitem(REPLIES, "idea_plan", lambda d: {**real(d), "project_types": ["research"]})
    n = me.post("/cases", {**FULL, "want": WANTS["web"]}).json()["case_id"]
    assert shown(me.get(f"/cases/{n}/scope").json())[:2] == ("guess", ["web"])
    assert not any("project_types" in m.model_json_schema()["properties"] for m in (clarify.Reply, clarify.Asks, clarify.Easy))


def test_the_rule_is_the_one_that_was_measured():
    """앞의 여섯의 낱말과 점수는 eval/guess_kinds 에서 잰 것 그대로다. 다른 것은 맞는 낱말이 없을 때 비우는 것과 새 넷으로 짐작한 것뿐이다."""
    measured = Path(__file__).resolve().parents[4] / "eval/guess_kinds"
    spec = importlib.util.spec_from_file_location("measured_rule", measured / "guess.py")
    spec.loader.exec_module(old := importlib.util.module_from_spec(spec))
    assert kind_words.KIND_WORDS == old.KIND_WORDS and [*kind_words.KIND_WORDS, *kind_words.MADE] == [*old.KIND_WORDS, *list(NAMES)[6:]]
    texts = json.loads((measured / "texts.json").read_text(encoding="utf-8"))
    said = {i: kind_words.guess(t) for i, t in texts.items()}
    # 새 넷으로 바뀐 글은 아래에서 견주지 않으므로 어느 글인지 고정한다. 셋 다 "…서버를 만들고 싶어"로 끝난다. 늘면 앞의 여섯의 글을 가져간 것인지 본다
    assert {i: k for i, k in said.items() if k in kind_words.MADE} == {"372ce308": "server", "551eec7e": "server", "ea6cca5e": "server"}
    assert all(old.rules(texts[i])["types"] == [k or "web"] for i, k in said.items() if k not in kind_words.MADE) and None in said.values()


@pytest.mark.parametrize("group", ["new", "keep"])
def test_the_sentences_written_before_the_rule(group):
    """이슈 #549. 새 넷의 글은 새 종류로, 앞의 여섯의 글은 넷을 더하기 전과 같게 짐작한다."""
    wrong = {text: (kind, got) for kind, texts in SENTENCES[group].items() for text in texts if (got := kind_words.guess(text) or "") != kind}
    assert not wrong


# --- 의도를 적는 곳에서 고르기 (결정 110, 이슈 #495) ---------------------------------

def kept(db, case_id):
    with db.read() as r:
        return [(x["type_key"], x["source"]) for x in r.all("SELECT type_key, source FROM case_project_type WHERE case_id = %s ORDER BY type_key", case_id)]


@pytest.fixture
def agent(people, call):
    return call(Principal("agent", 1))


@pytest.mark.parametrize("sent, types", [({}, [("web", "guess")]), ({"project_types": None}, [("web", "guess")]), ({"project_types": ["library"]}, [("library", "human")]),
                                         ({"project_types": ["web"]}, [("web", "human")]), ({"project_types": ["web", "data", "web"]}, [("data", "human"), ("web", "human")]),
                                         ({"project_types": list(NAMES)}, [(t, "human") for t in sorted(NAMES)]),
                                         ({"project_types": []}, [])])  # 빈 목록은 열에 없다는 뜻이다. 짐작이 되살아나지 않는다
def test_what_is_picked_with_the_idea_comes_before_the_guess(db, me, agent, sent, types):
    """칸을 비운 옛 요청은 예전처럼 짐작한다. 화면과 에이전트 입구가 같다."""
    body = {**FULL, "want": WANTS["web"], **sent}
    n = me.post("/cases", body).json()["case_id"]
    assert kept(db, n) == types and shown(me.get(f"/cases/{n}/scope").json())[0] == (types[0][1] if types else None)
    assert kept(db, agent.post("/agent/cases", body).json()["job_id"]) == types


@pytest.mark.parametrize("bad", [["game"], ["web", ""], "web", ["web"] * 11])
def test_a_type_outside_the_ten_is_refused(db, me, agent, bad):
    assert me.post("/cases", {**FULL, "project_types": bad}).status_code == 422
    assert agent.post("/agent/cases", {**FULL, "project_types": bad}).status_code == 422
    with db.read() as r:
        assert r.scalar("SELECT COUNT(*) FROM research_case") == 0


def test_the_picked_type_is_used_for_the_advice_and_turns_nothing_off(answered, me):
    n = me.post("/cases", {**FULL, "want": WANTS["mobile"], "project_types": ["web"]}).json()["case_id"]
    plan = me.get(f"/cases/{n}/scope").json()
    assert shown(plan) == ("human", ["web"], ["사전학습 모델", "평가지표·기준선"]) and all(i["included"] for i in plan["items"])


def test_the_picked_type_is_not_told_to_the_model(me, monkeypatch):
    """종류는 조사하는 AI에게 넘기지 않는다. 무엇을 골라도 묻는 말이 같다."""
    asked, real = [], FakeProvider.ask
    monkeypatch.setattr(FakeProvider, "ask", lambda self, *a, **k: (asked[-1].append(repr(a[:3])), real(self, *a, **k))[1])
    for more in ({}, {"project_types": ["library"]}, {"project_types": []}):
        asked.append([])
        assert me.post("/cases", {**FULL, **more}).status_code == 201
    assert asked[0] and asked[0] == asked[1] == asked[2]


def everything(db):
    with db.read() as r:
        return {t["name"]: r.all(f"SELECT * FROM {t['name']}") for t in r.all("SELECT name FROM sqlite_master WHERE type = 'table'")}


@pytest.mark.skipif(os.environ.get("FOGMAP_TEST_BACKEND", "sqlite") != "sqlite", reason="표 목록을 sqlite 에서 읽음")
def test_the_guess_is_what_an_empty_box_would_get_and_keeps_nothing(db, me, monkeypatch):
    before = everything(db)
    texts = [{"want": w} for w in WANTS.values()] + [{"want": "  ", "situation": "가", "outcome": " 휴대폰으로 알림을 받음 "}, {"want": WANTS["library"], "situation": "웹사이트에서 찾음"}]
    with monkeypatch.context() as m:
        m.setattr(FakeProvider, "ask", lambda *a, **k: pytest.fail("언어 모델을 부름"))
        said = [me.post("/project-types/guess", t).json() for t in texts]
        assert me.post("/project-types/guess", {}).json() == {"types": []}
        assert me.post("/project-types/guess", {"want": "가" * 1001}).status_code == 422
    assert everything(db) == before
    assert [s["types"] for s in said] == [[k] if k else [] for k in WANTS] + [["mobile"], ["library"]]
    for text, answer in zip(texts, said):
        assert [t for t, _ in kept(db, me.post("/cases", text).json()["case_id"])] == answer["types"]


@pytest.mark.parametrize("body, types", [(None, [("web", "guess")]), ({}, [("web", "guess")]), ({"project_types": ["library"]}, [("library", "human")]), ({"project_types": []}, [])])
def test_an_agent_sends_the_type_with_the_confirmation(db, agent, body, types):
    n = agent.post("/agent/cases", {**FULL, "want": WANTS["web"]}).json()["job_id"]
    assert agent.post(f"/agent/cases/{n}/confirm", body).json()["status"] == "researching"
    assert kept(db, n) == types


def test_a_refused_confirmation_leaves_the_type(db, agent):
    n = agent.post("/agent/cases", {**FULL, "want": WANTS["web"]}).json()["job_id"]
    assert agent.post(f"/agent/cases/{n}/confirm", {"project_types": ["game"]}).status_code == 422
    assert agent.post(f"/agent/cases/{n}/confirm", {"project_types": ["data"], "skip_reason": "급함"}).json()["gate_id"] == "G1"
    assert kept(db, n) == [("web", "guess")]
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = '0.5' WHERE setting_key = 'scope.skip_confidence'")
    assert agent.post(f"/agent/cases/{n}/confirm", {"project_types": ["data"], "skip_reason": "급함"}).status_code == 200
    assert kept(db, n) == [("data", "guess")]  # 사람이 보지 않았으므로 사람이 고른 것이라고 적지 않는다
    assert agent.post(f"/agent/cases/{n}/confirm", {"project_types": ["web"]}).status_code == 409
    assert kept(db, n) == [("data", "guess")]
