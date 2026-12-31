"""맨 위의 두 칸 '이미 있는 비슷한 프로젝트'와 '무엇이 다른가' (이슈 #436, 결정 095). 기대값은 넣은 자료에서 손으로 셈한 것."""
import io
import json
import zipfile

import pytest
from test_setups import outside  # noqa: F401  픽스처

from fogmap_web.auth.policy import Principal
from fogmap_web.modules.m08_shelf import used_by
from fogmap_web.modules.m10_setups import alike_text, scans

N = 900000000
CASE = N + 4  # 고른 것은 41(자료)과 42(PyPI 의 color-map)
URL = "https://github.com/demo/"
HIT, MISS = {"inside:1": "", "pypi:color-map": "requirements.txt"}, {"inside:1": "", "pypi:soil-kit": "requirements.txt", "name:2:LSTM": "README.md"}
FACTS = {"fact:license:MIT": "2026-12-25", "fact:pushed:2026-12-01": "2026-12-25"}


@pytest.fixture
def me(demo, call, outside):  # noqa: F811
    """깔 꾸러미가 있어야 셋업이 고정된다. 후보 42 에 PyPI 주소를 달아 둔다."""
    with demo.tx() as t:
        t.run("UPDATE research_event SET page_url = %s WHERE candidate_id = %s AND event_kind = 'open'", "https://pypi.org/project/Color_Map/", N + 42)
    return call(Principal("session", N + 1))


@pytest.fixture
def found(demo):
    """조사 4 의 첫 단계가 찾은 것. made: 이름 → (소개 글, 꺼낸 것 또는 None). blocked: 답을 받지 못한 검색의 수."""
    def put(made, searches=1, blocked=0, words="solar flare"):
        with demo.tx() as t:
            def event(kind, **more):
                t.insert("research_event", event_id=t.next_id("research_event"), case_id=CASE, scope_id=CASE, event_kind=kind, occurred_at=demo.now(), **more)
            for _ in range(blocked):
                event("blocked_rate", field_label=used_by.LABEL, site="github.com", reason="x")
            for _ in range(searches):
                event("search", field_label=used_by.LABEL, query_text=words, site="github.com")
            for name, (said, tools) in made.items():
                n = t.next_id("candidate")
                t.insert("candidate", candidate_id=n, case_id=CASE, slot_id=10, first_scope_id=CASE, cand_name=name, origin="search",
                         generality="domain", item_key=name, created_at=demo.now())
                event("collect", candidate_id=n, page_url=URL + name, title_line=said, site="github.com")
                t.insert("project_tools", candidate_id=n, tools=None if tools is None else json.dumps(tools), read_at=demo.now())
    return put


def unzip(got) -> dict[str, str]:
    assert got.status_code == 200, got.text
    with zipfile.ZipFile(io.BytesIO(got.content)) as z:
        return {n: z.read(n).decode() for n in z.namelist()}


def design(me) -> dict[str, str]:
    return unzip(me.get(f"/cases/{CASE}/handoff"))


def guide(me) -> str:
    return next(v for k, v in design(me).items() if k.endswith("반영지침.md"))


def setup(me) -> int:
    n = me.post(f"/cases/{CASE}/setups", {}).json()["setup_id"]
    while scans.run_next():
        pass
    return n


def readme(me) -> str:
    return unzip(me.post(f"/setups/{setup(me)}/download"))["README.md"]


def both(text: str) -> str:
    """두 칸만. 문서의 다른 절(고르지 않은 것의 목록 등)은 여기서 보지 않는다."""
    top, _, rest = text.partition(alike_text.HEAD)[2].partition(alike_text.DIFFERENT)
    return top + rest.partition("\n## ")[0]


def of(text: str, name: str) -> list[str]:
    """그 프로젝트의 칸들."""
    rows = text.split(alike_text.HEAD)[1].split(f"- **demo/{name}** ")[1].split("\n- ")[0].split("\n## ")[0]
    return [x.strip() for x in rows.strip().splitlines()]


@pytest.mark.parametrize("text", [readme, guide])
def test_they_are_on_top_of_both_documents(me, found, text):
    found({"near": ("solar flare", {**HIT, **FACTS}), "far": ("solar", MISS)})
    said = text(me)
    heads = [x for x in said.splitlines() if x.startswith("## ")]
    assert heads[:2] == ["## 이미 있는 비슷한 프로젝트", "## 무엇이 다른가 (AI 초안)"] and len(heads) > 3
    assert said.index("**demo/near**") < said.index("**demo/far**")
    assert of(said, "near") == ["<https://github.com/demo/near>", "- 의도와 겹치는 정도: 검색 낱말 2개 가운데 2개가 이름과 소개 글에 있음", "- 쓴 것: color-map",
                                "- 라이선스: MIT (GitHub 이 알아본 이름)", "- 마지막으로 고친 때: 2026-12-01 (2026-12-25에 봄)"]
    assert of(said, "far")[1:] == ["- 의도와 겹치는 정도: 검색 낱말 2개 가운데 1개가 이름과 소개 글에 있음", "- 쓴 것: LSTM, soil-kit",
                                   "- 라이선스: 확인 못 함", "- 마지막으로 고친 때: 확인 못 함"]


def test_the_way_to_open_stays_in_the_first_three_lines(me, found):
    found({"near": ("solar flare", HIT)})
    lines = readme(me).splitlines()
    assert [x[:2] for x in lines[:3]] == ["1.", "2.", "3."] and lines[6] == "## 이미 있는 비슷한 프로젝트"


def test_the_difference_is_only_what_was_read(me, found):
    """42(color-map)는 꾸러미라 견주고, 41(자료)은 파일에 안 나와도 없다고 하지 않는다."""
    found({"near": ("solar flare", HIT), "far": ("solar", MISS), "bare": ("solar", {"inside:1": ""}),
           "maker": ("solar", {"inside:1": "", "self:pypi:color-map": "pyproject.toml", "pypi:soil-kit": "requirements.txt"})})
    rows = guide(me).split(alike_text.DIFFERENT)[1].split("\n## ")[0]
    said = {x.split("**")[1]: x.split("**: ")[1] for x in rows.splitlines() if x.startswith("- **")}
    assert said["demo/near"] == "둘 다 쓰는 것: SunPy (AI 초안)"
    assert said["demo/far"] == "이번에 고른 SunPy: 읽은 파일에 보이지 않음. 그쪽에만 보이는 것: LSTM, soil-kit (AI 초안)"
    assert said["demo/bare"] == "읽은 파일만으로는 견줄 것이 없음 (AI 초안)"
    assert said["demo/maker"] == "그쪽에만 보이는 것: soil-kit (AI 초안)"  # 그 꾸러미를 만드는 곳
    assert "NOAA" not in rows and "파일에 보이지 않는다고 쓰지 않는다는 뜻은 아닙니다" in rows and "사람이 적는 줄" in rows


@pytest.mark.parametrize("facts, license, pushed", [
    ({"fact:license:": "2026-12-25"}, "GitHub 이 알아본 것 없음. 쓰기 전에 저장소에서 확인", "확인 못 함"),
    ({"fact:pushed:2024-12-25": "2026-12-25"}, "확인 못 함", "2024-12-25 (2026-12-25에 봄)"),  # 꼭 730일
    ({"fact:pushed:2024-12-24": "2026-12-25"}, "확인 못 함", "2024-12-24 (2026-12-25에 봄). 2년 넘게 고친 것 없음"),
    ({"fact:pushed:2026-12-01": "2026-12-25", "fact:archived:": "2026-12-25"}, "확인 못 함", "2026-12-01 (2026-12-25에 봄). 보관 처리되어 더 고치지 않음")])
def test_only_what_was_received_is_said(me, found, facts, license, pushed):
    found({"a": ("solar flare", {**HIT, **facts})})
    assert of(guide(me), "a")[3:] == [f"- 라이선스: {license}", f"- 마지막으로 고친 때: {pushed}"]


@pytest.mark.parametrize("made, searches, blocked, said", [
    ({}, 3, 0, "공개 저장소를 3번 찾아보았으나 의도와 맞는 것을 하나도 찾지 못했습니다. 없다는 뜻은 아닙니다."),
    ({}, 3, 1, "그 가운데 1번은 사이트의 답을 받지 못했습니다."),
    ({}, 2, 2, "사이트의 답을 받지 못했습니다. 비슷한 것이 있는지는 확인 못 함."),
    ({}, 0, 1, "사이트의 답을 받지 못했습니다. 비슷한 것이 있는지는 확인 못 함."),
    ({}, 0, 0, "찾는 단계를 거치지 않았습니다. 있는지는 확인 못 함."),
    ({"secret": ("solar flare", None)}, 1, 0, "1곳을 찾았으나 파일을 하나도 읽지 못해 이름 없이 수만 적습니다.")])
def test_nothing_to_show_is_said_and_why(me, found, made, searches, blocked, said):
    found(made, searches, blocked)
    for text in (guide(me), readme(me)):
        assert said in both(text) and "초안을 쓰지 않았습니다" in both(text) and "secret" not in both(text)


def test_a_place_that_could_not_be_read_is_only_a_number(me, found):
    """이름을 바꾼 막은 저장소는 받을 때에야 막힌다(이슈 #467). 그런 곳의 이름이 나오지 않게 읽지 못한 곳은 모두 수만."""
    found({"secret-answer": ("solar flare", None), "a": ("solar", HIT)})
    for text in (guide(me), readme(me)):
        assert "secret-answer" not in both(text) and "읽지 못한 1곳은 수만 적습니다" in both(text)


def test_an_already_fixed_setup_does_not_move(me, found, demo):
    n = setup(me)
    first = me.post(f"/setups/{n}/download").content
    found({"near": ("solar flare", {**HIT, **FACTS})})
    assert me.post(f"/setups/{n}/download").content == first and "**demo/near**" in guide(me)


def test_the_answers_for_programs_do_not_grow(me, found, demo):
    """두 칸은 글에만 있다. 프로그램이 읽는 답의 칸은 늘지 않는다(늘리려면 먼저 사람에게 묻는다)."""
    from fogmap_web.modules.m02_cases import agent
    found({"near": ("solar flare", HIT)})
    made = json.loads(next(v for k, v in design(me).items() if k.endswith(".json")))
    assert set(made) == set("format made_by case idea asked examples selection slots chosen not_chosen no_source places proof method concepts setup "
                            "model_known model_note unresolved".split())
    with demo.tx() as t:
        assert set(agent.result(t, N + 1, CASE, "mcp", None)) == {"job_id", "bundle_version", "items", "missed", "not_handed", "model_known"}


def test_the_setup_does_not_carry_the_words_of_the_search(me, found):
    """셋업은 남에게 건네기 쉽다. 검색어에는 구상이 비칠 수 있어 겹친 수만 적는다."""
    found({"a": ("solar flare", HIT)}, words="solar flare hiddenidea")
    text = readme(me)
    assert "검색 낱말 3개 가운데 2개" in text and "hiddenidea" not in text


def test_a_name_cannot_forge_a_heading(me, found, demo):
    with demo.tx() as t:
        t.run("UPDATE candidate SET cand_name = %s WHERE candidate_id = %s", "이름\n## 가짜 제목 <b>", N + 42)
    found({"far": ("solar", MISS)})
    assert not [x for x in guide(me).splitlines() if x.startswith("## 가짜")]


def test_after_the_words_are_erased_it_does_not_say_none_were_found(me, found, demo):
    from fogmap_web.worker import retention
    found({"near": ("solar flare", HIT)})
    with demo.tx() as t:
        retention.anonymize(t, CASE, 7)
    assert "보관 기한이 지나 지웠습니다" in both(guide(me)) and "demo/near" not in both(guide(me))
