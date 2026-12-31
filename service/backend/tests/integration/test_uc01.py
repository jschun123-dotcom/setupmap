"""구상 → 운영자 승인 → 범위 확정까지 이어서 (quickstart Q1·Q2, FR-016·018·083)."""
import pytest

from fogmap_web.modules.m02_cases import clarify, irreversible, state

RISKY = {f: "자세히 적음" for f in clarify.FIELDS} | {"want": "겹친 파일을 찾아 한꺼번에 지우기"}


@pytest.fixture
def me(people, call):
    return call(people.user)


def one(db, sql, *args):
    with db.read() as r:
        return r.scalar(sql, *args)


def waiting(operator):
    return operator.get("/ops/approvals").json()


def test_irreversible_waits_for_the_operator(me, people, call, db):
    case = me.post("/cases", RISKY).json()
    n, operator = case["case_id"], call(people.operator)
    assert case["awaiting_operator"] and case["status"] == "scope_pending"
    assert case["irreversible_because"] == "겹친 파일을 찾아 한꺼번에 지우기"
    blocked = me.post(f"/cases/{n}/scope/approve")
    assert (blocked.status_code, blocked.json()["gate_id"]) == (409, "G4")
    item = me.get(f"/cases/{n}/scope").json()["items"][0]["item_no"]
    assert me.patch(f"/cases/{n}/scope", {"items": [{"item_no": item, "included": False}]}).status_code == 409
    assert one(db, "SELECT COUNT(*) FROM scope_plan WHERE status = 'fixed'") == 0
    assert one(db, "SELECT COUNT(*) FROM research_event") == 0

    [ask] = waiting(operator)
    assert "겹친 파일" not in str(ask)  # 운영자도 남의 구상은 못 본다(FR-005)
    assert operator.post(f"/ops/approvals/{ask['approval_id']}", {"decision": "approved"}).status_code == 200
    after = me.get(f"/cases/{n}").json()
    assert (after["awaiting_operator"], after["irreversible_because"]) == (False, None)
    assert me.post(f"/cases/{n}/scope/approve").status_code == 200
    assert me.get(f"/cases/{n}").json()["status"] == "researching"


def test_rejected_case_stops(me, people, call):
    n, operator = me.post("/cases", RISKY).json()["case_id"], call(people.operator)
    [ask] = waiting(operator)
    operator.post(f"/ops/approvals/{ask['approval_id']}", {"decision": "rejected"})
    assert me.get(f"/cases/{n}").json()["status"] == "aborted"
    assert me.post(f"/cases/{n}/scope/approve").status_code == 409
    assert me.put(f"/cases/{n}/inputs/want", {"value": "다른 것"}).status_code == 409


def test_irreversible_words_added_later_also_wait(me, people, call):
    case = me.post("/cases", {"want": "사진 정리"}).json()
    q = case["clarify"][0]["question_id"]
    me.post(f"/cases/{case['case_id']}/clarify/{q}", {"answer": "겹친 사진을 모두 삭제"})
    assert me.get(f"/cases/{case['case_id']}").json()["irreversible_because"] == "겹친 사진을 모두 삭제"
    [ask] = waiting(call(people.operator))
    assert ask["target_id"] == case["case_id"]


@pytest.mark.parametrize("text, found", [
    ("옛 글을 지우고 옮기기", True), ("자동으로 결제하기", True), ("delete old files", True),
    ("원본은 지우지 않고 묶기", False), ("지우개 그림 그리기", True), ("반납 알림 보내기", False)])
def test_irreversible_rule(text, found):
    """넘치게 잡는 쪽이다. '지우개'도 걸리지만 운영자가 승인하면 이어진다."""
    assert bool(irreversible.by_rule({"want": text})) is found
    assert irreversible.by_rule({"cannot": text}) is None


def test_state_only_moves_along_the_drawn_lines(me, db):
    n = me.post("/cases", {f: "자세히 적음" for f in clarify.FIELDS}).json()["case_id"]
    for to in ("shelf", "selected", "setup", "extra_researching"):
        with pytest.raises(state.Conflict), db.tx() as t:
            state.move(t, n, to)
    with pytest.raises(state.gates.GateBlocked) as e, db.tx() as t:
        state.move(t, n, "researching")  # 범위안 확인 전
    assert e.value.block.gate_id == "G1"
    assert one(db, "SELECT status FROM gate_event WHERE gate_id = 'G1'") == "blocked"
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "scope_pending"
