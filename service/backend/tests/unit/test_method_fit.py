"""단계마다의 추천과 두 무게의 계산 (결정 067·083). 기대값은 docs/research/방법론_견주기_기준.md 의 규칙과 예, 사람이 고른 그림(Q63)에서 옮겼다."""
import itertools

import pytest

from fogmap_web.modules.m09_concepts import method_catalog as cat
from fogmap_web.modules.m09_concepts import method_fit as fit
from fogmap_web.modules.m09_concepts import method_list as lst

BASE = {"people": "solo", "period": "weeks", "familiarity": "some", "ai_share": "little", "risk": "none", "outside": "none"}


def c(**more):
    return {**BASE, **more}


def stage(got, key="run"):
    return next(s for s in got["stages"] if s["key"] == key)


def names(options):
    return [o["key"] for o in options]


@pytest.mark.parametrize("mine, method, spec, verify", [
    (c(familiarity="new", ai_share="most", risk="some", outside="documents"), "kanban", 2, 3),  # 이 프로젝트(결정 029)
    (c(familiarity="new", ai_share="most"), "kanban", 1, 2),  # 달멍
    (c(people="team", period="months", familiarity="known", ai_share="half", risk="high"), "shapeup", 3, 4)])  # 결제 기능
def test_examples_from_the_research(mine, method, spec, verify):
    got = fit.compute(mine)
    assert (stage(got)["recommended"], got["spec"]["level"], got["verify"]["level"]) == (method, spec, verify)


@pytest.mark.parametrize("more, level", [
    ({}, 1), ({"people": "team"}, 2), ({"people": "many"}, 3), ({"people": "many", "familiarity": "new"}, 2),
    ({"familiarity": "known"}, 1), ({"familiarity": "known", "period": "months"}, 2), ({"period": "months"}, 2),
    ({"outside": "documents"}, 2), ({"outside": "contract", "people": "many"}, 4), ({"outside": "regulated"}, 4)])
def test_spec_weight(more, level):
    assert fit.spec_level(c(**more))[0] == level


@pytest.mark.parametrize("more, level", [
    ({}, 1), ({"ai_share": "half"}, 2), ({"ai_share": "most"}, 2), ({"risk": "some"}, 2), ({"ai_share": "most", "risk": "some"}, 3),
    ({"period": "keep"}, 3), ({"risk": "high"}, 4), ({"outside": "regulated"}, 4)])
def test_verify_weight(more, level):
    assert fit.verify_level(c(**more))[0] == level


def test_the_two_weights_move_apart():
    """AI 비중은 검증만, 인원은 명세만 움직인다."""
    assert fit.spec_level(c(ai_share="most")) == fit.spec_level(c()) and fit.verify_level(c(people="many")) == fit.verify_level(c())


def test_every_condition_gives_an_answer():
    for values in itertools.product(*(v for _, v in cat.CONDITIONS.values())):
        mine = dict(zip(cat.CONDITIONS, values))
        got = fit.compute(mine)
        for s in got["stages"]:
            assert s["recommended"] == s["chosen"] == (names(s["options"])[0] if s["needed"] else None), (mine, s["key"])
            assert s["matched"] == len(s["options"]) and s["total"] == s["matched"] + sum(len(x["names"]) for x in s["left_out"])
        assert got["spec"]["why"] and got["verify"]["why"]
        assert 1 <= got["spec"]["level"] <= 4 and 1 <= got["verify"]["level"] <= 4


def test_score_is_one_for_and_two_against():
    [xp] = [o for o in stage(fit.compute(c(period="keep", risk="some"), picked={"run": "xp"}))["options"] if o["key"] == "xp"]
    assert xp["score"] == 2 - 2  # 오래 고침·위험은 맞고, 한두 명은 안 맞음


def test_raising_a_knob_only_adds():
    """올리면 앞의 것은 그대로 두고 그 수준의 칸이 더해진다. 다른 손잡이는 그대로다."""
    before = []
    for level in (1, 2, 3, 4):
        got = fit.compute(BASE, spec=level, verify=1)
        names = [x["cell_name"] for x in got["cells"] if x["group"] == "spec"]
        assert names[:len(before)] == before and names[len(before):] == got["spec"]["steps"][level - 1]["adds"] != []
        assert [x["level"] for x in got["cells"] if x["group"] == "verify"] == [1, 1]
        before = names


def test_the_catalog_is_whole():
    cells = [x for m in cat.METHODS for x in m.cells] + [x for k in (cat.SPEC, cat.VERIFY) for _, cs in k.values() for x in cs]
    assert all(all(part.strip() for part in x) for x in cells) and len({x.cell_name for x in cells}) == len(cells)
    for m in cat.METHODS:
        assert m.fits and m.unfits and m.cells
        assert all(set(f.values) <= set(cat.CONDITIONS[f.condition][1]) for f in m.fits + m.unfits)
        assert m.source or all(f.basis == "추론" for f in m.fits + m.unfits)  # 원전을 못 봤으면 원전이라 적지 않는다


def test_the_picture_the_person_chose():
    """혼자, 처음, 화면을 만드는 일(보이저 구상). Q63 의 둘째 판 그림과 같은 셋."""
    got = fit.compute({})
    assert [stage(got, k)["recommended"] for k in ("plan", "design", "run")] == ["user-story-mapping", "use-case", "kanban"]
    assert [s["key"] for s in got["stages"] if not s["needed"]] == ["study"]


@pytest.mark.parametrize("mine, key, best", [
    ({"data": "yes"}, "run", "crisp-dm"), ({"hardware": "yes", "people": "many", "complex": "none", "size": "large"}, "design", "systems-engineering"),
    ({"money": "yes", "users": "yes", "ask": "no", "complex": "rules"}, "plan", "business-model-canvas"),
    ({"question": "effect", "measure": "yes"}, "study", "design-of-experiments")])
def test_the_extra_conditions_decide_their_stage(mine, key, best):
    assert stage(fit.compute(mine), key)["recommended"] == best


def test_a_stage_that_is_not_needed_says_why_and_can_still_be_used():
    plan = stage(fit.compute({"familiarity": "known"}), "plan")
    assert (plan["needed"], plan["recommended"], plan["chosen"]) == (False, None, None) and plan["why_not_needed"] and plan["needed_when"] and plan["suggest"]
    used = stage(fit.compute({"familiarity": "known"}, picked={"plan": plan["suggest"]}), "plan")
    assert used["chosen"] == plan["suggest"] and used["recommended"] is None


def test_left_out_methods_have_a_reason_and_a_picked_one_stays_visible():
    run = stage(fit.compute({}, picked={"run": "prince2"}))
    assert "prince2" in names(run["options"]) and run["chosen"] == "prince2" and run["recommended"] == "kanban"
    assert run["matched"] == len(run["options"]) - 1 and all(x["why"] and x["names"] for x in run["left_out"])


def test_helpers_are_never_recommended():
    for values in itertools.product(*(v for _, v in lst.ASKED.values())):
        mine = {**fit.DEFAULT, **dict(zip(lst.ASKED, values))}
        for key in lst.STAGES:
            best = fit._first(fit._matched(key, mine))
            assert best is None or not fit.LISTED[best].helper


def _same_as_changed(mine, key):
    """'다른 때는'의 줄마다 그 조건으로 정말 바꿔, 바꾼 화면의 추천과 견준다. 본 줄의 수를 돌려준다."""
    said = {fit._said(k, {k: v}): (k, v) for k, (_, vs) in fit.ALL.items() for v in vs}
    lines = fit.stage_view(key, mine)["otherwise"]
    for other in lines:
        name, value = said[other["when"]]
        now = fit.stage_view(key, {**mine, name: value})
        assert now["needed"] and other["name"] == next(o["name"] for o in now["options"] if o["key"] == now["recommended"]), (mine, key, other)
    return len(lines)


@pytest.mark.parametrize("key", lst.STAGES)
def test_what_would_change_the_answer_is_true(key):
    """처음 여섯 조건의 모든 조합과, 그 단계의 방법들이 쓰는 더 묻는 조건 및 익숙함의 모든 조합."""
    used = {k for m in lst.GENERAL if m.stage == key for k in (*m.fits, *m.unfits)} | {k for k, s in lst.STAGE_OF.items() if s == key}
    own = {k: v for k, (_, v) in lst.ASKED.items() if k in used} | {"familiarity": cat.CONDITIONS["familiarity"][1]}
    six = {k: v for k, (_, v) in cat.CONDITIONS.items()}
    ask = {"question": "why"} if key == "study" else {}
    seen = 0
    for base, asked in (({**fit.DEFAULT, **ask}, six), (fit.DEFAULT, own)):
        for values in itertools.product(*asked.values()):
            seen += _same_as_changed({**base, **dict(zip(asked, values))}, key)
    assert seen


def test_a_change_that_ends_the_stage_is_not_a_recommendation():
    """돈을 벌 생각이 없어지면 정리 단계가 필요 없어지는 조건(PR #383 검토)."""
    mine = {**fit.DEFAULT, "familiarity": "known", "money": "yes", "complex": "rules"}
    assert not fit.stage_view("plan", {**mine, "money": "no"})["needed"]
    assert fit._said("money", {"money": "no"}) not in [o["when"] for o in fit.stage_view("plan", mine)["otherwise"]]


def found(name, url="https://github.com/x/y", line="한 줄", **fit_):
    facts = [{"condition_name": k, "condition_value": v, "fits": True, "reason": "모델이 적음"} for k, v in fit_.items()]
    return {"candidate_id": 7, "page_url": url, "line": line, "name": name, "fit": facts}


def test_what_the_model_wrote_cannot_win():
    """모델이 맞는 조건을 여섯이나 적어도 추천은 그대로다(NASA 안내서가 추천되던 일)."""
    eager = {k: v for k, v in fit.BASIC.items()}
    got = fit.compute({}, [found("새 방법", **eager)])
    assert [s["recommended"] for s in got["stages"]] == [s["recommended"] for s in fit.compute({})["stages"]]
    [new] = got["found"]
    assert new["name"] == "새 방법" and {(f["basis"], f["mine"]) for f in new["fits"]} == {("추론", None)}


@pytest.mark.parametrize("name, url", [
    ("NASA 시스템 공학 안내서", "https://www.nasa.gov/reference/1-0-introduction/"), ("NASA Systems Engineering Handbook", "https://www.nasa.gov/x"),
    ("ECSS-E-ST-10C", "https://ecss.nl/x"), ("우주 소프트웨어 표준", "https://example.org"), ("Something about craters", "https://doi.org/10.1/x")])
def test_books_standards_and_papers_are_reading(name, url):
    got = fit.compute({}, [found(name, url, people="solo")])
    assert [b["name"] for b in got["books"]] == [name] and got["found"] == []


@pytest.mark.parametrize("name", ["DDBM 캔버스", "DDBM캔버스", "ddbm", "DDBM Canvas", "Data-Driven Business Model Canvas", "데이터 기반 비즈니스 모델 캔버스(DDBM)"])
def test_the_ddbm_canvas_found_in_the_research_is_not_a_method(name):
    """방법론이 아니라고 사람이 정한 것(결정 083)이 조사에서 찾으면 다시 방법으로 보이던 일(PR #383 검토 2)."""
    got = fit.compute({}, [found(name, people="solo"), found("새 방법", people="solo")])
    assert [o["name"] for o in got["found"]] == ["새 방법"] and got["books"] == []
    assert not any(o["page_url"] for s in got["stages"] for o in s["options"])  # 비슷한 이름의 비즈니스 모델 캔버스에 붙지도 않는다
    paper = fit.compute({}, [found(name, "https://doi.org/10.1/x", people="solo")])
    assert paper["found"] == [] and [b["name"] for b in paper["books"]] == [name]


def test_other_canvases_are_still_shown():
    got = fit.compute({}, [found("Team Canvas", people="solo"), found("Business Model Canvas", "https://e.org/b")])
    assert [o["name"] for o in got["found"]] == ["Team Canvas"] and got["books"] == []
    assert fit._sorted_found([found("Business Model Canvas", "https://e.org/b")])[0] == {"business-model-canvas": "https://e.org/b"}


def test_found_names_on_the_list_get_the_page():
    got = fit.compute({}, [found("Scrum", "https://e.org/s"), found("A Mock Data Challenge for a telescope", "https://arxiv.org/abs/1201.3563")], domain="우주")
    assert next(o for o in stage(fit.compute({"people": "team"}, [found("Scrum", "https://e.org/s")]))["options"] if o["key"] == "scrum")["page_url"] == "https://e.org/s"
    assert next(o for o in got["domain"]["items"] if o["key"] == "mock-data-challenge")["page_url"].startswith("https://arxiv.org") and len(got["books"]) == 1


@pytest.mark.parametrize("want, domain", [
    ("보이저 1호의 위치 변화를 보고 싶어", None), ("엑스레이 판독을 돕는 화면", "의료 영상"), ("버스와 지하철 갈아타기 안내", "교통과 도시"),
    ("단백질 서열을 견주는 도구", "생명과학"), ("번역이 맞는지 보는 도구", "언어와 글"), ("동아리 회비 정산", None)])
def test_domain_of_an_idea(want, domain, monkeypatch):
    monkeypatch.setattr(lst.field_places, "is_space", lambda said: False)  # 우주는 볼 곳 목록이 가린다(엔진 판이 있을 때)
    assert lst.domain_of({"want": want, "cannot": "엑스레이"}) == domain


@pytest.mark.parametrize("want, domain", [
    ("위성이 지금 어디 있는지 보는 화면", "우주"), ("버스가 언제 오는지 알려 주는 화면", "교통과 도시"), ("한국어를 영어로 번역하는 도구", "언어와 글"),
    ("흉부 엑스레이에서 폐렴을 찾는 모델", "의료 영상"), ("유전자 서열에서 변이를 찾는 도구", "생명과학"), ("따릉이 남은 수 보기", None), ("동아리 회비 정산", None)])
def test_only_space_ideas_get_space_methods(want, domain):
    """실제 분야 목록을 이어서 본다. 네 도메인의 볼 곳이 들어온 뒤 버스와 번역도 우주로 보이던 일(PR #397 검토 1)."""
    got = fit.compute({}, domain=lst.domain_of({"want": want}))["domain"]
    assert (got["name"], {o["key"] for o in got["items"]}) == (domain, {m.key for m in lst.DOMAIN if m.domain == domain})
    assert bool(got["items"]) == (domain is not None)


def test_the_list_is_whole():
    keys = [m.key for m in lst.GENERAL + lst.DOMAIN]
    known = {**fit.ALL, **lst.NOT_ASKED}
    assert len(set(keys)) == len(keys) and (len(lst.GENERAL), len(lst.DOMAIN)) == (119, 30)
    assert not any("ddbm" in (m.key + m.name + m.name_en).lower() or lst.is_reading(m.name, None) for m in lst.GENERAL + lst.DOMAIN)
    for m in lst.GENERAL + lst.DOMAIN:
        assert m.stage in lst.STAGES and m.form in ("방법", "틀", "분석 순서") and m.source.startswith("https://") and m.fits
        assert all(set(v) <= set(known[k][1]) for side in (m.fits, m.unfits) for k, v in side.items())


def test_model_answers_are_cleaned():
    def f(**more):
        return fit.FoundFit(**({"candidate_id": 1, "condition": "people", "value": "solo", "fits": True, "why": "까닭"} | more))
    got = fit.clean([f(), f(value="team"), f(candidate_id=9), f(condition="risk", value="없는 값"), f(condition="period", value="weeks", why=" ")], {1})
    assert [(g["condition_name"], g["condition_value"]) for g in got] == [("people", "solo")]
