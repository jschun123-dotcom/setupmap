"""단계마다 방법론 고르기의 저장과 응답 (결정 067·083). 응답 모양은 apikit.Caller 가 계약과 견준다."""
import pytest
from apikit import problems, spec
from research_kit import one, rows, run, start

from fogmap_web.modules.m09_concepts import method_fit as fit
from fogmap_web.worker import research_loop


@pytest.fixture
def case(me, web):
    return start(me)


def get(me, n):
    return me.get(f"/cases/{n}/methods").json()


def stage(got, key="run"):
    return next(s for s in got["stages"] if s["key"] == key)


def put(me, n, **body):
    r = me.put(f"/cases/{n}/methods", body)
    assert r.status_code == 200, r.text
    return r.json()


def test_before_the_research_the_default_is_used(me, case, db):
    got = get(me, case)
    assert got["source"] == "default" and stage(got)["recommended"] == "kanban"
    assert rows(db, "SELECT * FROM method_choice") == rows(db, "SELECT * FROM method_more") == []


def test_research_guesses_the_conditions(me, web):
    n = start(me)
    run(research_loop)
    got = get(me, n)
    assert (got["source"], got["conditions"]["period"]) == ("guess", "weeks")


def test_methods_found_in_the_research_are_shown_but_not_recommended(me, web):
    n = start(me, 1, 9)  # 자리 1 = 진행 방법론
    before = [s["recommended"] for s in get(me, n)["stages"]]
    run(research_loop)
    got = get(me, n)
    shown = got["found"] + got["books"]
    assert shown and all(o["page_url"] for o in shown) and all(o["fits"][0]["why"] == "혼자서도 할 수 있음" for o in got["found"])
    listed = {o["name"] for s in got["stages"] for o in s["options"]}
    assert not listed & {o["name"] for o in shown} and stage(got)["recommended"] == before[2]


def test_each_stage_is_chosen_on_its_own(me, case, db):
    got = put(me, case, methods={"plan": "lean-canvas", "run": "scrum"})
    assert [stage(got, k)["chosen"] for k in ("plan", "design", "run")] == ["lean-canvas", "use-case", "scrum"]
    assert {c["of"] for c in got["cells"] if c["group"] == "method"} == {"스크럼"}  # 따라 할 칸은 적어 둔 방법에만 있다
    back = put(me, case, methods={"plan": None})
    assert stage(back, "plan")["chosen"] == stage(back, "plan")["recommended"] and stage(back)["chosen"] == "scrum"
    assert one(db, "SELECT COUNT(*) FROM method_more WHERE kind = 'method'") == 0


def test_changing_one_condition_leaves_the_others_as_guesses(me, web, db):
    """하나를 고친 사람에게 모델이 짐작한 나머지가 '내가 고름'으로 보이던 일(PR #383 검토 2)."""
    n = start(me)
    assert set(get(me, n)["sources"].values()) == {"default"}
    run(research_loop)
    assert set(get(me, n)["sources"].values()) == {"guess"}
    got = put(me, n, conditions={"people": "team"})
    assert got["sources"] == {k: "human" if k == "people" else "guess" for k in fit.DEFAULT}
    got = put(me, n, conditions={"money": "yes"}, methods={"run": "scrum"}, spec_level=2)  # 더 묻는 조건도 같고, 방법과 무게는 조건의 출처를 바꾸지 않는다
    assert got["sources"] == {k: "human" if k in ("people", "money") else "guess" for k in fit.DEFAULT} == get(me, n)["sources"]


def test_choosing_before_the_research_leaves_the_others_as_first_values(me, case):
    assert set(put(me, case, methods={"run": "scrum"})["sources"].values()) == {"default"}
    got = put(me, case, conditions={"risk": "high"})
    run(research_loop)
    assert get(me, case)["sources"] == got["sources"] == {k: "human" if k == "risk" else "default" for k in fit.DEFAULT}


def test_an_old_row_does_not_claim_the_person_chose(me, case, db):
    """출처를 적기 전의 판이 남긴 줄은 무엇을 골랐는지 몰라, 고른 것이라 하지 않는다."""
    put(me, case, conditions={"people": "team"})
    with db.tx() as t:
        t.run("DELETE FROM method_more WHERE case_id = %s", case)
    got = get(me, case)
    assert got["source"] == "human" and got["sources"] == {k: "guess" if k in fit.CONDITIONS else "default" for k in fit.DEFAULT}


def _picked_before(db, n, name, url=None):
    """단계를 나누기 전의 화면에서 조사 후보를 고른 줄. 그때는 method_key 에 'c후보번호'를 적었다."""
    with db.tx() as t:
        found = t.scalar("SELECT MIN(f.candidate_id) FROM method_found_fit f JOIN candidate c ON c.candidate_id = f.candidate_id WHERE c.case_id = %s", n)
        t.run("UPDATE candidate SET cand_name = %s WHERE candidate_id = %s", name, found)
        t.run("UPDATE method_choice SET method_key = %s WHERE case_id = %s", f"c{found}", n)
        if url:
            t.run("UPDATE research_event SET page_url = %s WHERE candidate_id = %s AND event_kind = 'open'", url, found)
    return f"c{found}"


def test_a_found_method_picked_on_the_old_screen_stays(me, web, db):
    """앞 화면에서 고른 조사 후보가 새 화면에서 사라지던 일(PR #397 검토 1, 이슈 #387 완료 조건 2)."""
    n = start(me, 1, 9)
    run(research_loop)
    key = _picked_before(db, n, "새 진행 방법", "https://github.com/o/way")  # 논문 주소면 읽을거리다(아래 시험)
    got = get(me, n)
    now = stage(got)
    assert (now["chosen"], now["picked"], now["recommended"]) == (key, True, "kanban")
    [mine] = [o for o in now["options"] if o["key"] == key]
    assert mine["name"] == "새 진행 방법" and mine["page_url"] and now["matched"] == len(now["options"]) - 1
    assert "새 진행 방법" not in {o["name"] for o in got["found"] + got["books"]}  # 두 번 보이지 않는다
    after = put(me, n, conditions={"people": "team"}, methods={"plan": "lean-canvas", "run": key})  # 다른 것을 고쳐도 남는다
    assert stage(after)["chosen"] == key and stage(after, "plan")["chosen"] == "lean-canvas"
    back = put(me, n, methods={"run": None})
    assert not stage(back)["picked"] and "새 진행 방법" in {o["name"] for o in back["found"] + back["books"]}
    assert me.put(f"/cases/{n}/methods", {"methods": {"run": key}}).status_code == 404  # 목록에 없는 것을 새로 고르지는 못한다


@pytest.mark.parametrize("name, where, key", [("Scrum", "run", "scrum"), ("Lean Canvas", "plan", "lean-canvas")])
def test_a_found_method_now_on_the_list_is_read_as_that_one(me, web, db, name, where, key):
    n = start(me, 1, 9)
    run(research_loop)
    _picked_before(db, n, name)
    assert (stage(get(me, n), where)["chosen"], stage(get(me, n), where)["picked"]) == (key, True)
    after = put(me, n, spec_level=2)
    assert (stage(after, where)["chosen"], stage(after, where)["picked"]) == (key, True)


@pytest.mark.parametrize("name, url", [
    ("NASA 시스템 공학 안내서", "https://www.nasa.gov/reference/1-0-introduction/"), ("NASA Systems Engineering Handbook", None),
    ("새 진행 방법을 견준 연구", "https://arxiv.org/abs/2101.00001"), ("DDBM 캔버스를 쓴 연구", "https://doi.org/10.1/x")])
def test_a_book_picked_on_the_old_screen_goes_to_the_reading_list(me, web, db, name, url):
    """앞 화면에서 고른 안내서와 논문이 진행 방법으로 남고 '참고할 책'에서 사라지던 일(PR #397 검토 2)."""
    n = start(me, 1, 9)
    run(research_loop)
    key = _picked_before(db, n, name, url)
    for got in (get(me, n), put(me, n, spec_level=2), put(me, n, methods={"plan": "lean-canvas"})):
        assert (stage(got)["chosen"], stage(got)["picked"]) == ("kanban", False)
        assert name in [b["name"] for b in got["books"]] and name not in [o["name"] for o in got["found"]]
        assert key not in {o["key"] for s in got["stages"] for o in s["options"]}


@pytest.mark.parametrize("name", fit.DEFAULT)
def test_the_contract_catches_a_missing_or_wrong_condition(me, case, name):
    good = get(me, case)
    schema = {"$ref": "#/components/schemas/MethodCompare"}
    assert problems(schema, good) == []
    for part in ("conditions", "sources"):
        for bad in ({k: v for k, v in good[part].items() if k != name}, good[part] | {name: "없는 값"}):
            assert problems(schema, good | {part: bad}), (part, bad)
        assert problems(schema, good | {part: {}}) and problems(schema, good | {part: good[part] | {"etc": "yes"}})


def test_the_contract_and_the_code_ask_the_same_conditions():
    allowed = spec()["components"]["schemas"]
    assert {k: set(v["enum"]) for k, v in allowed["MethodConditionsInput"]["properties"].items()} == {k: set(v) for k, (_, v) in fit.ALL.items()}
    assert set(allowed["MethodConditions"]["required"]) == set(allowed["MethodConditionSources"]["required"]) == set(fit.DEFAULT)


def test_a_pick_that_equals_the_recommendation_is_still_a_pick(me, case):
    """추천과 같아지면 고른 것이 안 보여 풀 길이 없고, 새 추천도 따르지 않던 일(PR #383 검토 3)."""
    team = {"people": "team", "period": "months", "familiarity": "known", "risk": "high"}
    solo = {"people": "solo", "period": "months", "familiarity": "new", "risk": "none"}
    assert not any(s["picked"] for s in get(me, case)["stages"])

    def run_(**body):
        got = stage(put(me, case, **body))
        return got["chosen"], got["recommended"], got["picked"]

    assert run_(methods={"run": "shapeup"}) == ("shapeup", "kanban", True)
    assert run_(conditions=team) == ("shapeup", "shapeup", True)
    assert run_(conditions=solo) == ("shapeup", "kanban", True)
    assert run_(conditions=team, methods={"run": None}) == ("shapeup", "shapeup", False)
    assert run_(conditions=solo) == ("kanban", "kanban", False)


def test_the_contract_needs_to_know_who_picked(me, case):
    got = stage(get(me, case))
    schema = {"$ref": "#/components/schemas/MethodStage"}
    assert problems(schema, got) == [] and problems(schema, {k: v for k, v in got.items() if k != "picked"})


def old_pick(me, case, db, key):
    """단계를 나누기 전의 판이 적은 줄: 무엇을 골라도 method_key 한 칸."""
    put(me, case, conditions={"people": "solo"})
    with db.tx() as t:
        t.run("UPDATE method_choice SET method_key = %s WHERE case_id = %s", key, case)


@pytest.mark.parametrize("key, where", [("sdd", "design"), ("design_thinking", "plan"), ("scrum", "run")])
def test_an_old_pick_stays_in_its_own_stage(me, case, db, key, where):
    old_pick(me, case, db, key)
    got = get(me, case)
    assert stage(got, where)["chosen"] == key and key in [o["key"] for o in stage(got, where)["options"]]
    assert all(s["chosen"] == s["recommended"] for s in got["stages"] if s["key"] != where)
    assert stage(put(me, case, conditions={"data": "yes"}), where)["chosen"] == key  # 다른 것을 바꿔도 남음
    other = "kanban" if where == "run" else "scrum"
    both = put(me, case, methods={"run": other})
    assert stage(both)["chosen"] == other and (where == "run" or stage(both, where)["chosen"] == key)
    back = put(me, case, methods={where: None})
    assert stage(back, where)["chosen"] == stage(back, where)["recommended"]


def test_an_old_pick_can_be_undone_or_replaced_at_once(me, case, db):
    old_pick(me, case, db, "sdd")
    assert stage(put(me, case, methods={"design": None}), "design")["chosen"] == "use-case"
    old_pick(me, case, db, "sdd")
    assert stage(put(me, case, methods={"design": "c4-model"}), "design")["chosen"] == "c4-model"


def test_an_old_canvas_pick_falls_back_to_the_recommendation(me, case, db):
    """DDBM 캔버스는 정리하는 틀이라 목록에서 뺐다(결정 083)."""
    old_pick(me, case, db, "ddbm")
    assert all(s["chosen"] == s["recommended"] for s in get(me, case)["stages"])


def test_the_extra_conditions_are_kept(me, case):
    got = put(me, case, conditions={"data": "yes", "question": "effect"})
    assert (got["conditions"]["data"], stage(got)["recommended"], stage(got, "study")["needed"]) == ("yes", "crisp-dm", True)
    assert get(me, case) == got and put(me, case, conditions={"data": "no"})["conditions"]["question"] == "effect"


def test_conditions_change_the_recommendation(me, case):
    got = put(me, case, conditions={"people": "team", "period": "months", "familiarity": "known", "risk": "high"})
    assert (got["source"], stage(got)["recommended"], got["spec"]["level"], got["verify"]["level"]) == ("human", "shapeup", 3, 4)
    assert got["conditions"]["ai_share"] == "most"  # 보내지 않은 조건은 그대로
    assert get(me, case) == got


def test_knobs_change_the_four_parts_and_go_back(me, case):
    first = get(me, case)
    up = put(me, case, spec_level=4)
    assert {c["level"] for c in up["cells"] if c["group"] == "spec"} == {1, 2, 3, 4}
    assert [c for c in up["cells"] if c["group"] == "verify"] == [c for c in first["cells"] if c["group"] == "verify"]
    assert (up["spec"]["level"], up["spec"]["recommended"]) == (4, first["spec"]["recommended"])
    down = put(me, case, verify_level=1)
    assert down["spec"]["level"] == 4 and {c["level"] for c in down["cells"] if c["group"] == "verify"} == {1}
    back = put(me, case, spec_level=None, verify_level=None)
    assert back["cells"] == first["cells"]


def test_person_keeps_the_last_word(me, case, db):
    """사람이 고른 것은 조사가 끝나도 짐작으로 덮이지 않는다."""
    put(me, case, conditions={"people": "many"}, methods={"run": "scrum", "design": "c4-model"})
    run(research_loop)
    got = get(me, case)
    assert (got["source"], got["conditions"]["people"], stage(got)["chosen"], stage(got, "design")["chosen"]) == ("human", "many", "scrum", "c4-model")
    assert stage(got)["recommended"] != "scrum" and stage(put(me, case, methods={"run": None}))["chosen"] == stage(got)["recommended"]


@pytest.mark.parametrize("body, status", [
    ({"spec_level": 5}, 422), ({"verify_level": 0}, 422), ({"conditions": {"people": "셋"}}, 422), ({"conditions": {"etc": "x"}}, 422),
    ({"conditions": {"money": "조금"}}, 422), ({"etc": 1}, 422), ({"methods": {"run": "없는것"}}, 404), ({"methods": {"plan": "scrum"}}, 404),
    ({"methods": {"etc": "scrum"}}, 422)])
def test_bad_values_change_nothing(me, case, db, body, status):
    assert me.put(f"/cases/{case}/methods", body).status_code == status
    assert one(db, "SELECT COUNT(*) FROM method_choice") == one(db, "SELECT COUNT(*) FROM method_more") == 0


def test_only_mine(me, case, call, people):
    other = call(people.other)
    assert other.get(f"/cases/{case}/methods").status_code == other.put(f"/cases/{case}/methods", {}).status_code == 404
