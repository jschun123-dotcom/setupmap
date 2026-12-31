"""UC_02 의 나머지 (openapi /flow · /samples · /unseen · /gates, FR-038·041·042·045·101·102·107)."""
import pytest

from fogmap_web.auth.policy import Principal

N = 900000000
CASE = f"/cases/{N + 3}"


@pytest.fixture
def me(demo, call):
    return call(Principal("session", N + 1))


def set_size(db, value):
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = %s WHERE setting_key = 'shelf.sample_size'", value)


def sampled(me):
    return {i["candidate_id"]: i["sample_answer"] for i in me.get(f"{CASE}/shelf").json()["items"] if i["is_sample"]}


def checks(db):
    with db.read() as t:
        return [(r["candidate_id"], r["answer"]) for r in t.all("SELECT * FROM human_intervention WHERE kind = 'sample_check' ORDER BY hi_id")]


COUNTS = ("collected", "discarded", "not_selected", "selected", "reopened")


def test_flow_counts_the_events(me):
    got = me.get(f"{CASE}/flow").json()
    assert {k: got[k] for k in COUNTS} == {"collected": 6, "discarded": 0, "not_selected": 3, "selected": 3, "reopened": 1}
    empty = me.get(f"/cases/{N + 1}/flow").json()
    assert {empty[k] for k in COUNTS} == {0} and empty["sources"] == empty["items"] == []


def test_flow_follows_each_candidate_from_search_to_outcome(me):
    """시연 3번: 검색 하나가 여섯을 데려왔고, 하나는 사람이 되살림."""
    got = me.get(f"{CASE}/flow").json()
    assert [(s["source_no"], s["kind"], s["text"]) for s in got["sources"]] == [(1, "search", "spacecraft telemetry anomaly detection"), (2, "reopen", "")]
    by = {i["candidate_id"] - N: i for i in got["items"]}
    assert {n: (i["source_no"], i["outcome"]) for n, i in by.items()} == {
        31: (1, "selected"), 32: (1, "selected"), 33: (1, "selected"), 34: (1, "not_selected"), 35: (1, "not_selected"),
        36: (1, "not_selected"), 37: (2, "waiting")}
    assert by[36]["reason"] == "기록에서 특징을 뽑는 도구라 이상을 알려 주지는 않음"


def test_flow_keeps_sources_apart(demo, me):
    """길마다 바로 뒤에 모은 것만 그 길의 것이고, 읽지 않은 것·막힌 것도 이유와 함께 남는다."""
    from fogmap_web.modules.m06_ledger import ingest

    def found(name, slot=5):
        return {"kind": "collect", "slot_id": slot, "name": name, "url": f"https://x.example/{name}", "line": name, "site": "x.example",
                "generality": "general"}

    case_id = N + 2
    with demo.tx() as t:
        case = t.one("SELECT * FROM research_case WHERE case_id = %s", case_id)
        search = {"kind": "search", "label": "라이브러리", "site": "github.com"}
        ingest.take(t, case, case_id, [
            {**search, "query": "가"}, found("a"), found("b"), {**search, "query": "나"}, found("a"),
            {"kind": "blocked", "label": "라이브러리", "blocked_kind": "blocked_rate", "site": "y.example", "reason": "느리게"},
            {"kind": "visit", "label": "라이브러리", "url": "https://z.example", "line": "목록 쪽", "site": "z.example"}, found("c")])
        first = t.scalar("SELECT candidate_id FROM candidate WHERE case_id = %s AND cand_name = 'a'", case_id)
        second = t.scalar("SELECT candidate_id FROM candidate WHERE case_id = %s AND cand_name = 'b'", case_id)
        ingest.take(t, case, case_id, [
            {"kind": "skip", "candidate_id": first, "reason": "몫을 다 씀"},
            {"kind": "blocked", "blocked_kind": "blocked_robots", "site": "x.example", "reason": "막음", "candidate_id": second}])
    got = me.get(f"/cases/{case_id}/flow").json()
    new = got["sources"][-3:]
    assert [(s["kind"], s["text"], s["blocked"]) for s in new] == [
        ("search", "가", []), ("search", "나", [{"site": "y.example", "reason": "느리게"}]), ("page", "목록 쪽", [])]
    no = {s["source_no"]: s["text"] for s in new}
    assert {i["name"]: (no[i["source_no"]], i["outcome"], i.get("reason")) for i in got["items"] if i["name"] in "abc"} == {
        "a": ("가", "discarded", "몫을 다 씀"), "b": ("가", "blocked", "막음"), "c": ("목록 쪽", "waiting", None)}


def test_no_sample_until_the_size_is_set(demo, me):
    body = me.get(f"{CASE}/shelf").json()
    assert body["sample_size"] is None and sampled(me) == {}
    r = me.post(f"{CASE}/samples/{N + 31}", {"answer": "correct"})
    assert r.status_code == 409 and "자료 없음 - 확인 필요" in r.json()["message"] and checks(demo) == []


def test_sample_is_steady_and_answers_are_kept(demo, me):
    set_size(demo, "2")
    first = sampled(me)
    assert len(first) == 2 and sampled(me) == first and N + 37 not in first  # 아직 정하지 않은 후보는 뽑지 않는다
    one, other = sorted(first)
    for said in ("correct", "correct", "incorrect"):
        assert me.post(f"{CASE}/samples/{one}", {"answer": said}).status_code == 204
    assert checks(demo) == [(one, "correct"), (one, "incorrect")]
    assert sampled(me) == {one: "incorrect", other: None}
    outside = next(n for n in range(N + 31, N + 37) if n not in first)
    assert me.post(f"{CASE}/samples/{outside}", {"answer": "correct"}).status_code == 409
    set_size(demo, "50")
    assert len(sampled(me)) == 6


def test_sample_numbers_must_match(demo, me, call):
    set_size(demo, "50")
    assert me.post(f"{CASE}/samples/{N + 41}", {"answer": "correct"}).status_code == 404  # 내 다른 조사 건의 후보
    assert me.post(f"{CASE}/samples/{N + 31}", {"answer": "maybe"}).status_code == 422
    assert call(Principal("session", N + 11)).post(f"{CASE}/samples/{N + 31}", {"answer": "correct"}).status_code == 404


def test_ask_to_collect_again(demo, me, call):
    path = f"/unseen/{N + 4}/recrawl-request"
    assert [u["requested"] for u in me.get(f"{CASE}/proof").json()["unseen"]] == [False] * 3
    for _ in range(2):
        assert me.post(path).status_code == 202
    assert [u["requested"] for u in me.get(f"{CASE}/proof").json()["unseen"]] == [True, False, False]
    with demo.read() as t:
        assert [(e["status"], e["requested_by"]) for e in t.all("SELECT * FROM gate_event WHERE gate_id = 'G3' ORDER BY gate_event_id")] == \
            [("blocked", None), ("release_requested", N + 1)]
    assert me.post(f"/unseen/{N + 3}/recrawl-request").status_code == 404  # 막힌 곳이 아니라 검색 사건
    assert call(Principal("session", N + 11)).post(path).status_code == 404


@pytest.mark.parametrize("query, message", [
    ("G1?screen=S1", "범위안을 확인해야 조사를 시작합니다"),
    ("G1?screen=S4", "바뀐 범위안을 확인해야 추가 조사를 시작합니다"),
    ("G2", "근거 없는 항목이 선택에 섞여 있습니다"),
    ("G3?screen=S2", "수집하지 않음 - robots 또는 요청 속도"),
    ("G6?screen=S5&variant=unset", "지금은 체험 실행을 띄울 수 없습니다 - 제한값 자료 없음"),
    ("G6?screen=S5&variant=resource", "지금은 체험 실행을 띄울 수 없습니다 - 자원 부족"),
])
def test_gate_text(me, query, message):
    assert me.get(f"/gates/{query}").json()["message"] == message


def test_gate_text_matches_the_block(me):
    blocked = me.post(f"{CASE}/selection/confirm").json()
    shown = me.get("/gates/G2?screen=S2").json()
    assert {k: v for k, v in blocked.items() if k != "targets"} == shown
    assert me.get("/gates/G10").status_code == 422 and me.get("/gates/G1?screen=S9").status_code == 422
    assert "요청" in me.get("/gates/G7").json()["next_actions"][0]["action"]
