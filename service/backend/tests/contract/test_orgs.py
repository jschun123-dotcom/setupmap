"""조직·구성원·정책 (openapi /admin/orgs · /orgs/{id}/policies · /access-requests, FR-004·006·008·073~075)."""
import pytest

from fogmap_web.auth.policy import Principal

N = 900000000
ORG = N + 1
ADMIN, MEMBER, THIRD, OPERATOR = (Principal("session", N + 1), Principal("session", N + 11), Principal("session", N + 12),
                                  Principal("session", N + 2, "operator"))


def audits(db):
    with db.read() as t:
        return [(a["action_kind"], a["before_value"], a["after_value"]) for a in t.all("SELECT * FROM admin_audit ORDER BY audit_id")]


def test_operator_builds_an_org(demo, call):
    c = call(OPERATOR)
    org = c.post("/admin/orgs", {"org_name": " 새 모임 "}).json()
    assert org["org_name"] == "새 모임"
    path = f"/admin/orgs/{org['org_id']}/members"
    for role in ("member", "member", "admin", "none", "none"):  # 같은 값을 두 번 보내도 기록은 한 줄
        assert c.put(path, {"user_id": N + 11, "member_role": role}).status_code == 200
    assert audits(demo) == [("org_create", None, "새 모임"), ("org_join", None, "member"), ("org_role_set", "member", "admin"),
                            ("org_leave", "admin", "none")]
    assert c.put(path, {"user_id": 5, "member_role": "member"}).status_code == 404
    assert c.put("/admin/orgs/12345/members", {"user_id": N + 11, "member_role": "member"}).status_code == 404
    assert c.post("/admin/orgs", {"org_name": "  "}).status_code == 422


def test_operator_is_not_an_org_admin_until_named(demo, call):
    body = {"viewer_scope": "org", "retention_days": 30}
    assert call(OPERATOR).put(f"/orgs/{ORG}/policies/shelf", body).status_code == 403
    call(OPERATOR).put(f"/admin/orgs/{ORG}/members", {"user_id": OPERATOR.user_id, "member_role": "admin"})
    assert call(OPERATOR).put(f"/orgs/{ORG}/policies/shelf", body).status_code == 200


def test_two_changes_leave_two_lines(demo, call):
    c = call(ADMIN)
    for days in (30, 60, 60):
        assert c.put(f"/orgs/{ORG}/policies/shelf", {"viewer_scope": "org", "retention_days": days}).status_code == 200
    rows = c.get(f"/orgs/{ORG}/policies/history").json()
    assert [(r["before_viewer"], r["before_retention"], r["after_viewer"], r["after_retention"]) for r in rows[:2]] == \
        [("org", 30, "org", 60), ("self", None, "org", 30)]
    assert rows[0]["changed_by_name"] == "가**" and len(rows) == 4
    assert [a[0] for a in audits(demo)] == ["policy_set"] * 2


@pytest.mark.parametrize("path, body", [("shelf", {"viewer_scope": "all"}), ("shelf", {"viewer_scope": "org", "retention_days": 0}),
                                        ("idea_text", {"viewer_scope": "org"})])
def test_bad_policy(demo, call, path, body):
    assert call(ADMIN).put(f"/orgs/{ORG}/policies/{path}", body).status_code == 422


def test_request_and_decide(demo, call):
    c = call(MEMBER)
    first = c.post(f"/orgs/{ORG}/access-requests", {"owner_id": N + 12})
    again = c.post(f"/orgs/{ORG}/access-requests", {"owner_id": N + 12})
    assert first.status_code == 201 and again.json()["request_id"] == first.json()["request_id"]
    path = f"/orgs/{ORG}/access-requests/{first.json()['request_id']}"
    assert c.post(path, {"decision": "granted"}).status_code == 403
    assert call(THIRD).post(path, {"decision": "rejected"}).status_code == 200  # 처리는 서가의 주인이
    assert call(THIRD).post(path, {"decision": "granted"}).status_code == 409
    second = c.post(f"/orgs/{ORG}/access-requests", {"owner_id": N + 12}).json()["request_id"]
    assert second != first.json()["request_id"]  # 거절된 뒤에는 다시 물을 수 있다
    rows = call(ADMIN).get(f"/orgs/{ORG}/access-requests").json()
    assert {r["requester_name"] for r in rows} == {"가**", "다**", "라**"} and rows[0]["status"] == "pending"
    with demo.read() as t:
        steps = [r["status"] for r in t.all("SELECT status FROM gate_event WHERE gate_id = 'G7' ORDER BY gate_event_id")]
    third = c.post(f"/orgs/{ORG}/access-requests", {"owner_id": N + 12}).json()["request_id"]
    assert third == second  # 기다리는 중이면 새로 만들지 않는다
    assert steps == ["release_requested", "release_requested"] and audits(demo) == [("access_decide", "pending", "rejected")]


def test_request_must_point_at_a_fellow_member(demo, call):
    c = call(MEMBER)
    assert c.post(f"/orgs/{ORG}/access-requests", {"owner_id": OPERATOR.user_id}).status_code == 404
    assert c.post(f"/orgs/{ORG}/access-requests", {"owner_id": MEMBER.user_id}).status_code == 422
    assert call(ADMIN).post(f"/orgs/{ORG}/access-requests", {"owner_id": N + 11}).status_code == 409  # 이미 허용됨


def test_current_policy_is_readable(demo, call):
    """저장한 값이 그대로 읽히고, 정하지 않은 대상도 null 로 보인다. 관리자만 본다."""
    c = call(ADMIN)
    c.put(f"/orgs/{ORG}/policies/shelf", {"viewer_scope": "org", "retention_days": 45})
    got = {r["target_kind"]: (r["viewer_scope"], r["retention_days"]) for r in c.get(f"/orgs/{ORG}/policies").json()}
    assert set(got) == {"shelf", "env_card"} and got["shelf"] == ("org", 45)
    for who in (MEMBER, OPERATOR):
        assert call(who).get(f"/orgs/{ORG}/policies").status_code == 403


def test_new_org_has_no_policy_and_is_listed(demo, call):
    c = call(OPERATOR)
    org_id = c.post("/admin/orgs", {"org_name": "새 모임"}).json()["org_id"]
    c.put(f"/admin/orgs/{org_id}/members", {"user_id": ADMIN.user_id, "member_role": "admin"})
    assert {"org_id": org_id, "org_name": "새 모임", "member_count": 1} in c.get("/admin/orgs").json()
    assert all(r["viewer_scope"] is None and r["retention_days"] is None for r in call(ADMIN).get(f"/orgs/{org_id}/policies").json())
    assert "새 모임" in [o["org_name"] for o in call(ADMIN).get("/me").json()["orgs"]]
    assert call(ADMIN).get("/admin/orgs").status_code == 403
