"""운영자 승인 (openapi /ops/approvals, G4, FR-083·095)."""
import sys
from types import ModuleType

import pytest

from fogmap_web.auth.policy import Principal
from fogmap_web.modules.m16_approvals import service

OPERATOR, USER = Principal("session", 900000002, "operator"), Principal("session", 900000001)
VERSION, CASE = 900000001, 900000002  # 시연 자료의 승인 대기 둘


@pytest.fixture
def followed(monkeypatch):
    """대상 모듈 자리에 받은 것을 적는 함수를 끼운다."""
    got = []
    fake = ModuleType("fake_follow")
    fake.take = lambda db, target_id, approved, decided_by: got.append((target_id, approved, decided_by))
    monkeypatch.setitem(sys.modules, "fake_follow", fake)
    monkeypatch.setattr(service, "HANDLERS", dict.fromkeys(service.HANDLERS, "fake_follow:take"))
    return got


def test_list_shows_waiting_without_the_idea(demo, call):
    r = call(OPERATOR).get("/ops/approvals")
    assert [a["approval_id"] for a in r.json()] == [VERSION, CASE]
    assert "공용 저장소" not in r.text and "가온" not in r.text
    assert r.json()[1]["requester"] == "가**"


@pytest.mark.parametrize("approval_id, decision, target", [(VERSION, "approved", 900000003), (CASE, "rejected", 900000009)])
def test_decision_is_recorded_and_followed(demo, call, followed, approval_id, decision, target):
    r = call(OPERATOR).post(f"/ops/approvals/{approval_id}", {"decision": decision})
    assert r.status_code == 200 and r.json()["status"] == decision
    assert followed == [(target, decision == "approved", OPERATOR.user_id)]
    with demo.read() as t:
        row = t.one("SELECT * FROM approval_request WHERE approval_id = %s", approval_id)
        audit = t.all("SELECT * FROM admin_audit WHERE action_kind = 'approval_decide'")
        freed = t.scalar("SELECT COUNT(*) FROM gate_event WHERE gate_id = 'G4' AND status = 'released'")
    assert row["status"] == decision and row["decided_by"] == OPERATOR.user_id and row["decided_at"]
    assert [(a["actor_user_id"], a["target_id"], a["after_value"]) for a in audit] == [(OPERATOR.user_id, str(target), decision)]
    assert freed == (1 if decision == "approved" else 0)


def test_second_decision_is_refused(demo, call, followed):
    c = call(OPERATOR)
    assert c.post(f"/ops/approvals/{CASE}", {"decision": "approved"}).status_code == 200
    r = c.post(f"/ops/approvals/{CASE}", {"decision": "rejected"})
    assert r.status_code == 409
    assert len(followed) == 1
    with demo.read() as t:
        assert t.scalar("SELECT status FROM approval_request WHERE approval_id = %s", CASE) == "approved"
        assert t.scalar("SELECT COUNT(*) FROM admin_audit") == 1


def test_nothing_is_kept_when_the_follow_up_fails(demo, call, monkeypatch):
    def broken(*_):
        raise RuntimeError("이어 받는 쪽 오류")

    monkeypatch.setattr(service, "_handler", lambda _: broken)
    with pytest.raises(RuntimeError):
        call(OPERATOR).post(f"/ops/approvals/{CASE}", {"decision": "approved"})
    with demo.read() as t:
        assert t.scalar("SELECT status FROM approval_request WHERE approval_id = %s", CASE) == "pending"
        assert t.scalar("SELECT COUNT(*) FROM admin_audit") == 0


def test_operators_only_and_known_numbers(demo, call, followed):
    assert call(USER).get("/ops/approvals").status_code == 403
    assert call(USER).post(f"/ops/approvals/{CASE}", {"decision": "approved"}).status_code == 403
    assert call(None).get("/ops/approvals").status_code == 401
    assert call(OPERATOR).post("/ops/approvals/12345", {"decision": "approved"}).status_code == 404
    assert call(OPERATOR).post(f"/ops/approvals/{CASE}", {"decision": "maybe"}).status_code == 422
    assert followed == []


def test_one_waiting_request_per_target(demo):
    with demo.tx() as t:
        assert service.request(t, "research_case", 900000009) == CASE
        new = service.request(t, "research_case", 900000001, requested_by=900000001)
        assert service.pending(t, "research_case", 900000001) == new
        assert t.scalar("SELECT status FROM gate_event WHERE gate_id = 'G4' AND target_id = %s", new) == "blocked"
