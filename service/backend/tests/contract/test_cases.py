"""구상·되묻기·범위안 조작 (quickstart Q1·Q2, FR-011~018·021·083)."""
import pytest

from fogmap_web.api.errors import GateBlocked
from fogmap_web.integrations import llm
from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.modules.m02_cases import clarify
from fogmap_web.modules.m03_scope import service as scope

STAGES = {"goal", "data", "method", "build", "verify", "release"}
SLOTS = set(range(2, 20))  # 새 조사의 열여덟 자리. 1번은 옛 조사에만 있다 (결정 096·132)


@pytest.fixture
def me(people, call):
    return call(people.user)


def finish_questions(client, case):
    for q in case["clarify"]:
        last = client.post(f"/cases/{case['case_id']}/clarify/{q['question_id']}", {"accept_suggested": True})
        assert last.status_code == 200
    return last.json()


def ready(client, **idea):
    case = client.post("/cases", idea or {"want": "화분에 물 줄 날 알리기"}).json()
    finish_questions(client, case)
    return case["case_id"]


def rows(db, sql, *args):
    with db.read() as r:
        return r.all(sql, *args)


@pytest.mark.parametrize("body", [{}, {"want": "  "}, {"who_where": "집에서"}, {"situation": "", "want": "", "outcome": ""}])
def test_all_three_lines_blank_is_422(me, db, body):
    assert me.post("/cases", body).status_code == 422
    assert rows(db, "SELECT * FROM research_case") == []


def test_one_line_is_enough_and_the_rest_is_guessed(me, db):
    r = me.post("/cases", {"want": "화분에 물 줄 날 알리기"})
    case = r.json()
    assert (r.status_code, case["status"], case["awaiting_operator"]) == (201, "scope_pending", False)
    sources = {i["field"]: i["source"] for i in case["inputs"]}
    assert sources == {f: "human" if f == "want" else "guess" for f in clarify.FIELDS}
    assert 1 <= len(case["clarify"]) <= 5 and all(q["suggested_answer"].strip() for q in case["clarify"])
    assert rows(db, "SELECT COUNT(*) AS n FROM clarify_question WHERE is_fact_like = TRUE") == [{"n": 0}]
    assert me.get("/cases").json()[0]["title"] == "[연습용] 화분에 물 줄 날 알리기"
    assert me.get(f"/cases/{case['case_id']}/scope").status_code == 404  # 질문이 남아 있음


def test_what_it_cost_so_far(me, db):
    from fogmap_web.integrations.llm import Used
    from fogmap_web.modules.m06_ledger import usage

    n = me.post("/cases", {"want": "화분에 물 줄 날 알리기"}).json()["case_id"]
    first = me.get(f"/cases/{n}").json()["usage"]
    assert first["calls"] == 1 and first["tokens"] > 0 and first["cost_usd"] == 0  # 연습용 답은 돈이 들지 않음
    with db.tx() as t:
        usage.add(t, n, [Used("judge_candidates", "claude-sonnet-5-6", input=1_000_000, output=100_000)])
    assert me.get(f"/cases/{n}").json()["usage"] == {"tokens": first["tokens"] + 1_100_000, "calls": 2, "cost_usd": 3.0,
                                                            "models": ["claude-sonnet-5-6", "fake"]}  # 2 + 1달러


def test_looking_at_an_aborted_case_asks_no_model(me, db):
    n = me.post("/cases", {"want": "화분에 물 줄 날 알리기"}).json()["case_id"]
    with db.tx() as t:
        t.run("DELETE FROM clarify_question WHERE case_id = %s", n)
        t.run("UPDATE research_case SET status = 'aborted' WHERE case_id = %s", n)
    before = me.get(f"/cases/{n}").json()["usage"]
    assert me.get(f"/cases/{n}/scope").status_code == 404
    assert me.get(f"/cases/{n}").json()["usage"] == before


@pytest.mark.parametrize("models, start", [
    (["claude-sonnet-5-6", "gemma3:4b"], "이 조사는 claude-sonnet-5-6, gemma3:4b 모델이 했습니다. AI가"), (["fake"], "준비 중인 답입니다."),
    (["claude-sonnet-5-6", "fake"], "이 조사는 claude-sonnet-5-6 모델이 했습니다. 일부는 준비 중인 답입니다."), ([], "AI가 아는 것으로")])
def test_who_did_the_research(models, start):
    from fogmap_web.modules.m06_ledger import usage
    assert usage.told(models).startswith(start) and "fake" not in usage.told(models)


def test_health_tells_whether_sites_can_be_opened(me, db, monkeypatch):
    monkeypatch.setenv("FOGMAP_DB_SQLITE", "이미 이어진 DB 를 씀")
    for value, ready in ((None, False), ("3000", True)):
        with db.tx() as t:
            t.run("UPDATE service_setting SET setting_value = %s WHERE setting_key = 'crawl.min_interval_ms'", value)
        assert me.http.get("/api/v1/health").json()["crawl"] == {"ready": ready}


def test_more_detail_means_fewer_questions(me):
    short = me.post("/cases", {"want": "가"}).json()
    full = me.post("/cases", {f: "자세히 적음" for f in clarify.FIELDS}).json()
    assert len(full["clarify"]) == 0 < len(short["clarify"])
    assert me.get(f"/cases/{full['case_id']}/scope").json()["status"] == "draft"


def test_clarify_answers_fill_the_guess(me, db):
    case = me.post("/cases", {"want": "화분에 물 줄 날 알리기"}).json()
    n, (first, second, *_) = case["case_id"], case["clarify"]
    assert me.post(f"/cases/{n}/clarify/{first['question_id']}", {"answer": "베란다에 화분 열 개"}).status_code == 200
    me.post(f"/cases/{n}/clarify/{second['question_id']}", {"accept_suggested": True})
    got = [i for i in me.get(f"/cases/{n}").json()["inputs"] if i["source"] == "clarify"]
    assert {i["value"] for i in got} == {"베란다에 화분 열 개", second["suggested_answer"]}
    kept = rows(db, "SELECT user_answer, accepted FROM clarify_question WHERE answered_at IS NOT NULL ORDER BY seq")
    assert [(k["user_answer"], bool(k["accepted"])) for k in kept] == [("베란다에 화분 열 개", False),
                                                                      (second["suggested_answer"], True)]
    assert me.post(f"/cases/{n}/clarify/{first['question_id']}", {"answer": "또"}).status_code == 409


@pytest.mark.parametrize("body", [{}, {"accept_suggested": False}, {"answer": " "}, {"accept_suggested": True, "answer": "가"}])
def test_clarify_body_is_one_of_two(me, body):
    case = me.post("/cases", {"want": "가"}).json()
    assert me.post(f"/cases/{case['case_id']}/clarify/{case['clarify'][0]['question_id']}", body).status_code == 422


def test_facts_and_easy_guesses_are_not_asked(me, monkeypatch):
    def q(text, **kw):
        return {"field": None, "question": text, "suggested_answer": "예", "asks_fact": False, "changes_scope": True,
                "hard_to_guess": True, **kw}
    asked = [q("이 자료는 무료인가요?"), q("사실을 묻는 말", asks_fact=True), q("뻔한 것", hard_to_guess=False),
             q("작은 것", changes_scope=False), q("추천 답 없음", suggested_answer=" "),
             q("이미 말함", field="want"), *[q(f"물을 것 {n}") for n in range(7)]]
    monkeypatch.setitem(REPLIES, "idea_plan", lambda _: {"guesses": [], "questions": asked, "irreversible": False})
    case = me.post("/cases", {"want": "가"}).json()
    assert [c["question"] for c in case["clarify"]] == [f"물을 것 {n}" for n in range(5)]


def test_scope_has_six_stages_and_both_kinds(me, db):
    plan = me.get(f"/cases/{ready(me)}/scope").json()
    assert (plan["version_no"], plan["revision_no"], plan["status"]) == (1, 1, "draft")
    assert {i["flow_stage"] for i in plan["items"]} == STAGES
    assert all(i["reason"] for i in plan["items"]) and plan["stop_rule"] and plan["aliases"]
    assert all(i["is_guess"] for i in plan["items"] if not i["link_url"])
    slots = rows(db, "SELECT slot_id, look_for FROM scope_item")
    for kind in ("[범용]", "[분야 고유]"):
        assert {s["slot_id"] for s in slots if s["look_for"].startswith(kind)} == SLOTS
    assert len(rows(db, "SELECT * FROM scope_slot")) == 18


def test_scope_items_carry_the_place_name(me, db):
    """항목마다 저장된 자리의 이름(#409). 고친 뒤의 답에도 그대로 있다."""
    n = ready(me)
    want = {r["item_no"]: r["slot_name"] for r in rows(db, "SELECT i.item_no, t.slot_name FROM scope_item i "
                                                       "JOIN taxonomy_slot t ON t.slot_id = i.slot_id")}
    plan = me.get(f"/cases/{n}/scope").json()
    assert {i["item_no"]: i["slot"] for i in plan["items"]} == want and len(set(want.values())) == 18
    again = me.patch(f"/cases/{n}/scope", {"items": [{"item_no": plan["items"][0]["item_no"], "included": False}]}).json()
    assert {i["item_no"]: i["slot"] for i in again["items"]} == want


def test_bad_links_and_missing_slots_are_repaired(me, monkeypatch):
    item = {"slot_id": 4, "flow_stage": "data", "generality": "general", "included": True, "site_name": "가",
            "look_for": "나", "reason": "다", "plain_note": "라", "is_guess": False}
    links = ["javascript:alert(1)", "https://ok.example.org/a", "ftp://x", "https://me:pw@x.example.org", "http://["]
    monkeypatch.setitem(REPLIES, "scope_draft", lambda _: {
        "aliases": [], "stop_rule": "멈춤", "confidence": 1, "confidence_reason": "",
        "items": [{**item, "link_url": u} for u in links] + [{**item, "slot_id": 99, "link_url": ""}]})
    items = me.get(f"/cases/{ready(me)}/scope").json()["items"]
    assert [i["link_url"] for i in items if i["included"]] == ["", links[1], "", "", ""]
    assert sum(not i["included"] for i in items) == 17  # 나머지 자리도 이유와 함께 보임


def test_edit_makes_revisions_not_versions(me, db):
    n = ready(me)
    items = me.get(f"/cases/{n}/scope").json()["items"]
    one, two = items[0]["item_no"], items[1]["item_no"]
    first = me.patch(f"/cases/{n}/scope", {"items": [{"item_no": one, "included": False}]}).json()
    # 같은 자리에서 사이트만 바꿈
    second = me.patch(f"/cases/{n}/scope", {"items": [
        {"item_no": two, "included": True, "site_name": "다른 곳", "link_url": "https://other.example.org"}]}).json()
    assert {d["item_no"]: d["change"] for d in first["diff"] if d["change"] != "kept"} == {one: "removed"}
    assert {d["item_no"]: d["change"] for d in second["diff"] if d["change"] != "kept"} == {two: "changed"}
    assert (second["version_no"], second["revision_no"], len(second["history"])) == (1, 3, 3)
    assert len(rows(db, "SELECT * FROM scope_plan")) == 1 and len(rows(db, "SELECT * FROM scope_revision")) == 3
    assert rows(db, "SELECT site_name FROM scope_item WHERE revision_no = 1 AND item_no = %s", two) == [
        {"site_name": items[1]["site_name"]}]  # 앞 수정본 보존


def test_edit_rejects_bad_requests(me):
    n = ready(me)
    items = me.get(f"/cases/{n}/scope").json()["items"]
    one = {"item_no": items[0]["item_no"], "included": True}
    for body in ({"items": []}, {"items": [one, one]}, {"items": [{**one, "link_url": "javascript:x"}]},
                 {"items": [{"item_no": i["item_no"], "included": False} for i in items]}):
        assert me.patch(f"/cases/{n}/scope", body).status_code == 422
    assert me.patch(f"/cases/{n}/scope", {"items": [{"item_no": 999, "included": True}]}).status_code == 404
    assert me.get(f"/cases/{n}/scope").json()["revision_no"] == 1


def test_changed_guess_redraws_only_untouched_drafts(me):
    n = ready(me)
    r = me.put(f"/cases/{n}/inputs/who_where", {"value": "학교 온실에서"})
    assert r.json() == {"field": "who_where", "value": "학교 온실에서", "source": "human"}
    plan = me.get(f"/cases/{n}/scope").json()
    assert plan["revision_no"] == 2 and {d["change"] for d in plan["diff"]} == {"kept"}
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": plan["items"][0]["item_no"], "included": False}]})
    me.put(f"/cases/{n}/inputs/who_where", {"value": "집에서"})
    assert me.get(f"/cases/{n}/scope").json()["revision_no"] == 3  # 사람이 고친 것은 덮지 않음


def test_approve_fixes_and_starts(me, db):
    n = ready(me)
    assert me.post(f"/cases/{n}/scope/approve").json()["status"] == "researching"
    plan = me.get(f"/cases/{n}/scope").json()
    assert (plan["status"], plan["approved_by_kind"]) == ("fixed", "user")
    assert rows(db, "SELECT is_open FROM v_gate_g1_live WHERE case_id = %s", n)[0]["is_open"]
    assert [r["kind"] for r in rows(db, "SELECT kind FROM human_intervention")] == ["scope_confirm"]
    one = {"items": [{"item_no": plan["items"][0]["item_no"], "included": False}]}
    assert me.patch(f"/cases/{n}/scope", one).status_code == 409
    assert me.post(f"/cases/{n}/scope/approve").status_code == 409
    assert me.put(f"/cases/{n}/inputs/want", {"value": "딴 것"}).status_code == 409


def test_other_people_get_404(me, people, call):
    n = ready(me)
    q = me.post("/cases", {"want": "나"}).json()
    other = call(people.other)
    mine = other.post("/cases", {"want": "다"}).json()["case_id"]
    qid = q["clarify"][0]["question_id"]
    tries = [other.get(f"/cases/{n}"), other.get(f"/cases/{n}/scope"), other.post(f"/cases/{n}/scope/approve"),
             other.patch(f"/cases/{n}/scope", {"items": [{"item_no": 1, "included": True}]}),
             other.put(f"/cases/{n}/inputs/want", {"value": "가"}),
             other.post(f"/cases/{q['case_id']}/clarify/{qid}", {"accept_suggested": True}),
             other.post(f"/cases/{mine}/clarify/{qid}", {"accept_suggested": True}),  # 내 건 번호 + 남의 질문
             other.get("/cases/999999")]
    assert [t.status_code for t in tries] == [404] * len(tries)
    assert len({t.text for t in tries}) == 1


def test_llm_failure_leaves_nothing_behind(me, db, monkeypatch):
    def broken(*_):
        raise llm.LlmError()
    monkeypatch.setitem(REPLIES, "idea_plan", broken)
    assert me.post("/cases", {"want": "가"}).status_code == 503
    assert rows(db, "SELECT * FROM research_case") == []


def test_failed_draft_is_made_on_the_next_look(me, monkeypatch):
    case = me.post("/cases", {"want": "가"}).json()
    good = REPLIES["scope_draft"]

    def broken(*_):
        raise llm.LlmError()
    monkeypatch.setitem(REPLIES, "scope_draft", broken)
    codes = [me.post(f"/cases/{case['case_id']}/clarify/{q['question_id']}", {"accept_suggested": True}).status_code
             for q in case["clarify"]]
    assert codes[-1] == 503
    monkeypatch.setitem(REPLIES, "scope_draft", good)
    assert me.get(f"/cases/{case['case_id']}/scope").json()["status"] == "draft"


@pytest.mark.parametrize("limit, confidence, reason, skipped", [
    (None, 1.0, "이미 본 분야", False), ("0.9", 0.89, "이미 본 분야", False), ("0.9", 0.9, "  ", False),
    ("0.9", 0.9, "이미 본 분야", True)])
def test_skip_needs_limit_confidence_and_reason(me, db, monkeypatch, limit, confidence, reason, skipped):
    if limit:
        with db.tx() as t:
            t.run("UPDATE service_setting SET setting_value = %s WHERE setting_key = 'scope.skip_confidence'", limit)
    good = REPLIES["scope_draft"]
    monkeypatch.setitem(REPLIES, "scope_draft",
                        lambda d: {**good(d), "confidence": confidence, "confidence_reason": reason})
    n = ready(me)
    assert me.get(f"/cases/{n}").json()["status"] == ("researching" if skipped else "scope_pending")
    assert [r["reason"] for r in rows(db, "SELECT reason FROM human_intervention WHERE kind = 'scope_skip'")] == (
        [reason] if skipped else [])


def test_skip_is_checked_again_when_fixing(me, db):
    """부르는 쪽이 조건을 보지 않아도 기준값 없이 건너뛸 수 없다."""
    n = ready(me)
    with pytest.raises(GateBlocked), db.tx() as t:
        scope.fix(t, scope.current(t, n), "system_skip", skip_reason="이미 본 분야")
    assert me.get(f"/cases/{n}/scope").json()["status"] == "draft"


def test_when_the_form_was_opened(people, call, db):
    """있으면 적고, 없거나 말이 안 되는 시각이면 적지 않되 의뢰는 된다."""
    from datetime import timedelta
    at = db.now() - timedelta(minutes=7)
    bad = (None, "1900-01-01T00:00:00Z", (db.now() + timedelta(days=400)).isoformat())
    good, *rest = [call(people.user).post("/cases", {"want": "화분", **({"form_opened_at": x} if x else {})}).json()["case_id"]
                   for x in (at.isoformat(), *bad)]
    with db.read() as t:
        assert t.all("SELECT * FROM case_timing") == [{"case_id": good, "form_opened_at": at}]
    assert len(set(rest)) == 3
