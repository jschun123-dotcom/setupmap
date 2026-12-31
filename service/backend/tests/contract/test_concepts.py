"""개념 카드와 확인 문제 (FR-055·056)."""
import pytest

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.modules.m09_concepts import generate

N = 900000000
CASE, CARD = N + 3, N + 1
RIGHT = "위성이 1분마다 보내는 배터리 전압"
LINE = "Rain Check - 비 온 날을 빼고 셈한다"
FOUND = {"candidates": [{"candidate_id": 7, "name": "rain", "line": LINE, "event_id": 70}], "have": ["이미 있는 것"]}


@pytest.fixture
def me(demo, call):
    return call(Principal("session", N + 1))


def test_list_and_card(me):
    assert [c["title"] for c in me.get(f"/cases/{CASE}/concepts").json()] == ["텔레메트리", "정답이 붙은 이상 구간"]
    card = me.get(f"/concepts/{CARD}").json()
    assert [u["candidate_id"] - N for u in card["used_in"]] == [32, 35]
    assert [(p["seq"], p["confidence_label"], bool(p["evidence"])) for p in card["paragraphs"]] == [
        (1, "verified", True), (2, "inferred", False), (3, "unverified", False)]
    assert card["paragraphs"][0]["evidence"]["page_url"] == "https://github.com/khundman/telemanom"
    assert len(card["quiz"]["choices"]) == 3 and "answer" not in str(card["quiz"])


def test_wrong_then_right(me, demo):
    wrong = me.post(f"/concepts/{CARD}/attempts", {"chosen": "위성을 만든 회사 이름"}).json()
    assert (wrong["correct"], wrong["highlight"]) == (False, [1]) and wrong["explanation"].startswith("텔레메트리는")
    right = me.post(f"/concepts/{CARD}/attempts", {"chosen": RIGHT}).json()
    assert (right["correct"], right["highlight"]) == (True, []) and right["explanation"]
    with demo.read() as r:
        got = r.all("SELECT is_correct FROM v_quiz_result WHERE attempt_id >= %s ORDER BY attempt_id", N + 10_000_000)
    assert [bool(g["is_correct"]) for g in got] == [False, True]


def test_bad_answers_and_strangers(me, call):
    for body in ({}, {"chosen": ""}, {"chosen": "없는 선택지"}):
        assert me.post(f"/concepts/{CARD}/attempts", body).status_code == 422
    other = call(Principal("session", N + 2, "operator"))
    assert other.get(f"/cases/{CASE}/concepts").status_code == other.get(f"/concepts/{CARD}").status_code == 404
    assert other.post(f"/concepts/{CARD}/attempts", {"chosen": RIGHT}).status_code == 404


def made(monkeypatch, *cards):
    monkeypatch.setitem(REPLIES, "concept_cards", lambda _: {"concepts": list(cards)})
    return generate.make({"want": "가"}, FOUND)


def card(**change):
    return {"title": "개념", "used_in": [7], "question": "물음", "choices": ["가", "나", "다"], "answer": "나",
            "paragraphs": [{"level": "first", "body": "글", "source_id": 7, "quote": "비 온 날을 빼고"}]} | change


@pytest.mark.parametrize("source, quote, label", [
    (7, "비 온 날을  빼고", "verified"), (7, "RAIN CHECK - 비", "verified"), (7, "화면에 없는 긴 글", "unverified"),
    (7, "비 온", "unverified"), (7, None, "unverified"), (8, "비 온 날을 빼고", "unverified"), (None, "비 온 날을 빼고", "unverified")])
def test_evidence_must_really_be_on_the_page(monkeypatch, source, quote, label):
    [c] = made(monkeypatch, card(paragraphs=[{"level": "first", "body": "글", "source_id": source, "quote": quote}]))
    assert c["paragraphs"][0]["confidence_label"] == label
    assert c["paragraphs"][0]["evidence_event_id"] == (70 if label == "verified" else None)


@pytest.mark.parametrize("change", [
    {"answer": "라"}, {"choices": ["가", "가", "나"]}, {"choices": ["나"]}, {"choices": ["나", "가|다"]}, {"question": " "},
    {"paragraphs": []}, {"paragraphs": [{"level": "heard", "body": "글", "source_id": None, "quote": None}]}, {"title": "이미 있는 것"}, {"title": ""}, {"choices": ["나", "가" * 101]}])
def test_unusable_cards_are_dropped(monkeypatch, change):
    assert made(monkeypatch, card(**change)) == []


def test_only_known_candidates_and_no_repeats(monkeypatch):
    got = made(monkeypatch, card(used_in=[7, 7, 99]), card(title="개념 "))
    assert [c["used_in"] for c in got] == [[7]]
    assert generate.make({}, {"candidates": [], "have": []}) == []


def test_level_is_mine_and_follows_the_same_title(me, demo):
    """고르기 전에는 null. 다른 조사의 같은 이름 카드도 내가 고른 단계를 따르고, 그 카드에서 새로 고르면 그것이 먼저다."""
    assert [(c["level"], c["passed"]) for c in me.get(f"/cases/{CASE}/concepts").json()] == [(None, False)] * 2
    assert {p["level"] for p in me.get(f"/concepts/{CARD}").json()["paragraphs"]} == {None}  # 이 기능보다 먼저 만든 카드
    with demo.tx() as t:
        t.insert("concept_card", concept_id=5, case_id=N + 4, title="텔레메트리")
    assert me.put(f"/concepts/{CARD}/level", {"level": "heard"}).status_code == 204
    assert me.get("/concepts/5").json()["level"] == "heard"
    me.put("/concepts/5/level", {"level": "used"})
    me.put("/concepts/5/level", {"level": "first"})
    assert (me.get("/concepts/5").json()["level"], me.get(f"/concepts/{CARD}").json()["level"]) == ("first", "heard")
    assert me.put(f"/concepts/{CARD}/level", {"level": "전문가"}).status_code == 422
    me.post(f"/concepts/{CARD}/attempts", {"chosen": RIGHT})
    assert [c["passed"] for c in me.get(f"/cases/{CASE}/concepts").json()] == [True, False]


def test_level_of_others_is_not_mine(me, call):
    assert call(Principal("session", N + 2, "operator")).put(f"/concepts/{CARD}/level", {"level": "used"}).status_code == 404


def test_paragraph_levels_are_kept(me, demo, monkeypatch):
    got = made(monkeypatch, card(paragraphs=[{"level": x, "body": x, "source_id": None, "quote": None} for x in ("first", "heard", "used")]))
    with demo.tx() as t:
        generate.save(t, CASE, [{**c, "used_in": []} for c in got])
    new = me.get(f"/cases/{CASE}/concepts").json()
    mine = next(c["concept_id"] for c in new if c["title"] == "개념")
    assert [(p["level"], p["body"]) for p in me.get(f"/concepts/{mine}").json()["paragraphs"]] == [(x, x) for x in ("first", "heard", "used")]
