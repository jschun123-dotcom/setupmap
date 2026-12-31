"""게이트 문구 한 곳, 차단·요청·해제 기록 (FR-101·102·103·107)."""
import pytest

from fogmap_web.api.errors import GateBlocked
from fogmap_web.modules.m17_gates import service as gates


def events(db):
    with db.read() as t:
        return t.all("SELECT * FROM gate_event ORDER BY gate_event_id")


def test_block_text_is_the_stored_text(db):
    with db.read() as t:
        stored = {r["gate_id"]: r["block_message"] for r in t.all("SELECT * FROM gate_def")}
        for gate_id, text in stored.items():
            assert gates.block(t, gate_id).message == text
        for r in t.all("SELECT * FROM gate_message"):
            assert gates.block(t, r["gate_id"], r["screen"], r["variant"]).message == r["message"]
        assert gates.block(t, "G1", "S4").message != gates.block(t, "G1", "S1").message
        assert gates.block(t, "G5", "S5").message == stored["G5"]  # 변형이 없으면 기본 문구


def test_only_requests_when_someone_else_opens_it(db):
    with db.read() as t:
        assert {a.kind for a in gates.block(t, "G7").next_actions} == {"request"}
        assert {a.kind for a in gates.block(t, "G4").next_actions} == {"request"}
        assert {a.action for a in gates.block(t, "G4", operator=True).next_actions} == {"승인", "거절"}


def test_stop_undoes_the_work_but_keeps_the_record(db, people):
    for _ in range(2):  # 두 번 눌러도 차단은 한 줄
        with pytest.raises(GateBlocked) as e, db.tx() as t:
            t.run("UPDATE app_user SET user_role = 'operator' WHERE user_id = 1")
            gates.stop(t, "G2", "selection_item", [7, 8], reason="근거 없음", requested_by=1)
        assert e.value.block.targets == [7, 8]
    assert [(r["target_id"], r["status"], r["requested_by"]) for r in events(db)] == [(7, "blocked", 1), (8, "blocked", 1)]
    with db.read() as t:
        assert t.scalar("SELECT user_role FROM app_user WHERE user_id = 1") == "user"


def test_blocked_requested_released_in_order(db, people):
    with db.tx() as t:
        gates.blocked(t, "G7", "shelf_access_request", [3], reason="가려짐")
        assert gates.request_release(t, "G7", "shelf_access_request", 3, requested_by=1, reason="보고 싶음")
        assert not gates.request_release(t, "G7", "shelf_access_request", 3, requested_by=1, reason="또")
        gates.release(t, "G7", "shelf_access_request", [3], kind="other", released_by=2, reason="허용")
        gates.blocked(t, "G7", "shelf_access_request", [3], reason="다시 가려짐")  # 풀린 뒤에는 다시 적는다
    rows = events(db)
    assert [r["status"] for r in rows] == ["blocked", "release_requested", "released", "blocked"]
    assert rows[2]["released_by"] == 2 and rows[2]["release_kind"] == "other" and rows[2]["released_at"]


def test_other_release_needs_a_name(db):
    with pytest.raises(ValueError), db.tx() as t:
        gates.release(t, "G4", "approval_request", [1], kind="other", reason="승인")
