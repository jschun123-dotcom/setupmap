"""예시 서비스를 출발점으로 (의도 1절, 결정 034, 점검 30번)."""
import httpx
import pytest
from research_kit import FULL, rows

from fogmap_web.integrations import engine_recipe
from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.modules.m02_cases import clarify
from fogmap_web.redact import GONE

REPO, SITE = "https://github.com/demo/plants", "https://calm.example.org/about"
TEXT = "별을 보며 쉬는 화면. Three Globe 와 기상청 자료를 쓴다. " + "이 문장은 길게 이어지는 소개 글이고 그대로 옮기면 안 되는 비밀 본문이라서 예순 글자를 훌쩍 넘기도록 계속해서 이어서 적어 둔다."


@pytest.fixture
def heard(monkeypatch):
    """언어 모델이 받은 자료를 일마다 적어 둔다."""
    got = {}
    for task in ("idea_plan", "scope_draft", "example_facts"):
        real = REPLIES[task]
        monkeypatch.setitem(REPLIES, task, lambda data, task=task, real=real: got.setdefault(task, []).append(data) or real(data))
    return got


def site(web, text=TEXT):
    web.pages[SITE] = httpx.Response(200, html=f"<title>쉼</title><body><p>{text}</p></body>")


def test_a_repository_becomes_the_starting_point(me, web, db, heard):
    web.files = {"requirements.txt": "astropy\nplant-lib"}
    case = me.post("/cases", {**FULL, "examples": [REPO]}).json()
    [seen] = case["examples"]
    assert seen["opened"] and seen["does"] and seen["uses"] == [{"name": n, "slot": "라이브러리"} for n in ("astropy", "plant-lib")]
    for task in ("idea_plan", "scope_draft"):  # 되묻기와 범위안이 함께 본다
        assert [u["name"] for u in heard[task][-1]["examples"][0]["uses"]] == ["astropy", "plant-lib"]
    assert {i["source"] for i in case["inputs"]} == {"human"}  # 예시에서 읽은 것을 사용자가 말한 것으로 적지 않는다
    assert "examples" not in str(rows(db, "SELECT * FROM case_input"))


def test_only_facts_on_the_page_are_kept(me, web, db, monkeypatch):
    site(web)
    copied = TEXT[TEXT.index("이 문장은"):]
    monkeypatch.setitem(REPLIES, "example_facts", lambda _: {"does": f"쉬는 화면. {copied}", "uses": [
        {"name": "three globe", "slot_id": 5}, {"name": "지어낸 도구", "slot_id": 5}, {"name": "기상청 자료", "slot_id": 99}]})
    [seen] = me.post("/cases", {**FULL, "examples": [SITE, SITE]}).json()["examples"]
    assert [u["name"] for u in seen["uses"]] == ["three globe"] and seen["does"].startswith("쉬는 화면")
    assert "비밀 본문" not in str(rows(db, "SELECT * FROM case_example"))


@pytest.mark.parametrize("readable", [True, False])
def test_no_value_from_the_page_is_kept(me, web, db, monkeypatch, readable):
    """읽은 쪽의 제목과 모델이 적은 하는 일에 섞여 온 분명한 비밀값은 표와 응답에 남지 않는다(결정 132)."""
    value = "3f9a1c7e" * 4  # 지어낸 값
    web.pages[SITE] = httpx.Response(200, html=f"<title>쉼 API_KEY={value}</title><body><p>{TEXT}</p></body>")
    monkeypatch.setitem(REPLIES, "example_facts", lambda _: {"does": f"API_KEY={value} 로 켜는 쉬는 화면", "uses": []} if readable else {"틀린": "모양"})
    made = me.post("/cases", {**FULL, "examples": [SITE]})
    [seen] = made.json()["examples"]
    assert f"쉼 API_KEY{GONE}" in seen["note"] and seen["does"] == (f"API_KEY{GONE} 로 켜는 쉬는 화면" if readable else None)
    assert value not in made.text and value not in str(rows(db, "SELECT * FROM case_example"))


def test_it_goes_on_without_what_it_cannot_open(me, web, heard):
    web.robots["calm.example.org"] = "User-agent: *\nDisallow: /"
    case = me.post("/cases", {**FULL, "examples": [SITE]}).json()
    [seen] = case["examples"]
    assert (seen["opened"], seen["does"], seen["uses"]) == (False, None, []) and "robots" in seen["note"]
    assert web.urls() == [] and heard["scope_draft"][-1]["examples"] == [] and "example_facts" not in heard
    assert me.get(f"/cases/{case['case_id']}/scope").status_code == 200


def test_unreadable_answer_does_not_stop_the_case(me, web, monkeypatch):
    site(web)
    monkeypatch.setitem(REPLIES, "example_facts", lambda _: {"틀린": "모양"})
    r = me.post("/cases", {**FULL, "examples": [SITE]})
    assert r.status_code == 201 and r.json()["examples"][0]["note"].startswith("열었지만")


def test_facts_stay_after_the_answers(me, web, heard):
    """되묻기에 답한 뒤 만드는 초안도 같은 사실을 본다. 다시 열지는 않는다."""
    web.files = {"requirements.txt": "astropy"}
    case = me.post("/cases", {"want": "가", "examples": [REPO]}).json()
    assert case["clarify"]
    asked = len(web.asked)
    for q in case["clarify"]:
        me.post(f"/cases/{case['case_id']}/clarify/{q['question_id']}", {"accept_suggested": True})
    assert heard["scope_draft"][-1]["examples"][0]["uses"] and len(web.asked) == asked


@pytest.mark.parametrize("bad", [["ftp://a.example.org"], ["메모"], ["https://a.example.org"] * 4, ["https://user:pw@a.example.org"]])
def test_bad_addresses(me, web, bad):
    assert me.post("/cases", {**FULL, "examples": bad}).status_code == 422 and web.asked == []


def test_no_examples_opens_nothing(me, web, heard):
    assert me.post("/cases", FULL).json()["examples"] == [] and web.asked == [] and clarify.plan({"want": "가"}, engine_recipe.of_label("sd@repo"))
