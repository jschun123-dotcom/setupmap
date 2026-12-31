"""대시보드 칸. 기대값은 시연 자료(db/seed/0004_demo.sql)를 눈으로 센 것이다 (FR-010·100)."""
import pytest

from fogmap_web.auth.policy import Principal

GAON = 900000001
NURI = 900000002  # 운영자
N = 900000000

# 조사 건: (상태, 막힌 게이트, 못 본 곳, 근거 없음, 검사 불통과)
WANT = {
    1: ("scope_pending", ["G1"], 0, 0, 0),
    2: ("researching", ["G3"], 1, 0, 0),
    3: ("shelf", ["G2", "G3"], 3, 1, 0),
    4: ("selected", [], 0, 0, 0),
    5: ("setup", ["G3", "G5", "G6"], 1, 0, 1),
    6: ("aborted", [], 0, 0, 0),
    7: ("extra_scope_pending", ["G1"], 0, 0, 0),
    8: ("extra_researching", [], 0, 0, 0),
    9: ("scope_pending", ["G1", "G4"], 0, 0, 0),
}


@pytest.fixture
def home(demo, call):
    return call(Principal("session", GAON))


def test_list_matches_hand_count(home):
    rows = {r["case_id"] - N: r for r in home.get("/cases").json()}
    got = {n: (r["status"], r["blocked_gates"], r["rail"]["research"]["unseen"], r["rail"]["shelf"]["no_evidence"],
               r["rail"]["setup"]["scan_failed"]) for n, r in rows.items()}
    assert got == WANT


def test_six_numbers(home):
    rows = home.get("/cases").json()
    assert sum(r["status"] in ("researching", "extra_researching") for r in rows) == 2
    assert sum("G1" in r["blocked_gates"] for r in rows) == 3
    assert sum(r["rail"]["research"]["unseen"] for r in rows) == 5
    assert sum(r["rail"]["shelf"]["no_evidence"] for r in rows) == 1
    assert sum(r["rail"]["setup"]["scan_failed"] for r in rows) == 1
    assert [r["case_id"] - N for r in rows if r["awaiting_operator"]] == [9]


def test_newest_first_and_titled(home):
    rows = home.get("/cases").json()
    assert rows == sorted(rows, key=lambda r: r["updated_at"], reverse=True)
    assert not any("시연" in r["title"] for r in rows)


def test_card_says_what_was_asked_and_found(home, demo):
    """카드의 부탁한 것, 남은 질문, 결과. 묶음 판의 본 수와 선택 표의 줄을 눈으로 센 값."""
    rows = {r["case_id"] - N: r for r in home.get("/cases").json()}
    assert rows[1]["asked"].splitlines() == ["달 궤도 사진을 견줘 새로 생긴 충돌구를 찾기", "달 궤도선 사진은 공개돼 있는데 어디가 새로 바뀌었는지 눈으로는 찾기 어려움",
                                                "새 충돌구 후보가 달 지도에 표시되고 전후 사진을 나란히 봄"]
    with demo.tx() as db:  # 짐작은 부탁한 것이 아니다
        db.insert("case_input", case_id=N + 4, field="situation", value="짐작한 상황", source="guess")
    assert {r["case_id"] - N: r["asked"] for r in home.get("/cases").json()}[4] == "태양의 X선 세기를 보고 폭발이 커질 때를 한 화면에서 보기"
    assert {n: r["questions_left"] for n, r in rows.items() if r["questions_left"]} == {1: 1}
    assert {n for n, r in rows.items() if r["result"] is None} == {1, 2, 6, 9}
    assert rows[3]["result"] == {"seen": 6, "picked": 4, "confirmed": False}
    assert rows[4]["result"] == {"seen": 2, "picked": 2, "confirmed": True}
    assert rows[5]["result"] == {"seen": 4, "picked": 4, "confirmed": True}


def test_untouched_shelf_counts_what_the_shelf_shows_as_picked(home, demo):
    """사람이 아직 고르지 않았으면 서가에 골라 둔 것으로 보이는 수와 같다. 판정이 엇갈려 빠진 것은 세지 않는다."""
    def listed():
        return {r["case_id"] - N: r["result"] for r in home.get("/cases").json()}

    before = listed()[8]["picked"]
    with demo.tx() as db:  # 골라 둔 후보에 낮은 판정이 더해지면 고른 것에서 빠진다
        engine = db.scalar("SELECT engine_version_id FROM champion WHERE kind = 'engine'")
        db.insert("judgement", judgement_id=1, candidate_id=N + 81, judge_kind="judge_model", label="irrelevant", confidence=0.9,
                  engine_version_id=engine, judged_at="2026-12-16 04:30:00")
    rows = listed()
    assert rows[8]["picked"] == before - 1
    for n in (7, 8):
        shown = home.get(f"/cases/{N + n}/shelf").json()
        assert shown["selection"] is None
        assert rows[n] == {"seen": 2, "picked": sum(i["selected"] for i in shown["items"]), "confirmed": False}


def test_detail_uses_the_same_rail(home):
    for row in home.get("/cases").json():
        got = home.get(f"/cases/{row['case_id']}").json()
        assert (got["rail"], got["awaiting_operator"]) == (row["rail"], row["awaiting_operator"])
    one = home.get(f"/cases/{N + 1}").json()
    assert [q["question"] for q in one["clarify"]] == ["아주 작은 충돌구까지 찾을까요?"]
    assert home.get(f"/cases/{N + 3}").json()["progress"] == {"collected": 6, "unseen": 3}


def test_setup_can_be_reopened(home):
    """이미 만든 셋업으로 돌아갈 번호. 판이 여럿이면 가장 새 것."""
    rows = {r["case_id"] - N: r for r in home.get("/cases").json()}
    assert {n for n, r in rows.items() if r["setup_id"] is not None} == {5}
    newest = rows[5]["setup_id"]
    assert home.get(f"/cases/{N + 5}").json()["setup_id"] == newest
    assert home.get(f"/setups/{newest}").json()["version_no"] == 2


def test_operator_sees_only_their_own(demo, call):
    nuri = call(Principal("session", NURI, "operator"))
    assert nuri.get("/cases").json() == []
    assert nuri.get(f"/cases/{N + 1}").status_code == 404


def test_login_needed(db, call):
    assert call(None).get("/cases").status_code == 401
    assert call(Principal("agent", 1)).get("/cases").status_code == 403
