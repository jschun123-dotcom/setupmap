"""서가 열람의 허용과 거두기 (결정 139: Q131 가 ㄱ). 허용한 열람은 관리자와 서가의 주인이 거두고, 허용과 거절은 서가의 주인만 한다(질문 Q133 가).

까닭과 고른 것: docs/research/서가열람_허용_고칠것_2026-12-27.md
"""
import pytest

from fogmap_web.auth.policy import Principal

N = 900000000
ORG = N + 1
# 시연 조직: 가온만 관리자, 정책은 본인만. 요청 1 가온→다온 허용됨, 2 가온→라온 대기, 3 라온→가온 대기
GAON, DAON, RAON = Principal("session", N + 1), Principal("session", N + 11), Principal("session", N + 12)
GRANTED, MINE, THEIRS = N + 1, N + 2, N + 3
PATH = f"/orgs/{ORG}/access-requests"


def decide(call, who, request_id, decision):
    return call(who).post(f"{PATH}/{request_id}", {"decision": decision})


def sees(call, viewer, owner):
    """viewer 의 겹친 지도에 owner 의 서가가 보이나."""
    r = call(viewer).get(f"/orgs/{ORG}/overlay")
    assert r.status_code == 200
    states = {c["state"] for s in r.json()["slots"] for c in s["cells"] if c["owner_id"] == owner.user_id} - {"empty"}
    assert states in ({"chosen"}, {"hidden"})
    return states == {"chosen"}


def audits(db):
    with db.read() as t:
        return [(a["actor_user_id"], a["target_id"], a["before_value"], a["after_value"]) for a in
                t.all("SELECT * FROM admin_audit WHERE action_kind = 'access_decide' ORDER BY audit_id")]


def status(db, request_id):
    with db.read() as t:
        return t.scalar("SELECT status FROM shelf_access_request WHERE request_id = %s", request_id)


def name_admin(db, who):
    with db.tx() as t:
        t.run("UPDATE org_member SET member_role = 'admin' WHERE org_id = %s AND user_id = %s", ORG, who.user_id)


def refused(r):
    """역할이 모자란 거부(errors.Forbidden). 관문의 409 가 아니다."""
    return r.status_code == 403 and r.json()["code"] == "forbidden" and "gate_id" not in r.json()


class TestCommon:
    """요청한 사람과 허용하는 사람이 같으면 막음."""

    def test_an_admin_cannot_grant_their_own_request(self, demo, call):
        name_admin(demo, DAON)
        assert refused(decide(call, GAON, MINE, "granted"))
        assert status(demo, MINE) == "pending" and audits(demo) == [] and not sees(call, GAON, RAON)

    @pytest.mark.parametrize("decision", ["granted", "rejected"])
    def test_another_admin_cannot_answer_for_the_owner(self, demo, call, decision):
        """주인만 허용하고 거절한다(질문 Q133 가). 관리자 둘이 서로의 요청을 허용해 주인 모르게 여는 길이 없다."""
        name_admin(demo, DAON)
        r = decide(call, DAON, MINE, decision)
        assert refused(r) and "주인" in r.json()["message"]
        assert status(demo, MINE) == "pending" and audits(demo) == [] and not sees(call, GAON, RAON)

    def test_without_an_answer_from_the_owner_it_keeps_waiting(self, demo, call):
        name_admin(demo, DAON)
        for who in (GAON, DAON):
            assert refused(decide(call, who, MINE, "granted"))
        again = call(GAON).post(PATH, {"owner_id": RAON.user_id}).json()
        assert (again["request_id"], again["status"]) == (MINE, "pending") and not sees(call, GAON, RAON)
        assert [(x["request_id"], x["status"]) for x in call(RAON).get(f"{PATH}/mine").json()] == [(MINE, "pending")]

    def test_a_grant_another_admin_made_before_stays_and_the_owner_can_revoke_it(self, demo, call):
        with demo.tx() as t:
            t.run("UPDATE shelf_access_request SET status = 'granted', decided_by = %s, decided_at = %s WHERE request_id = %s", DAON.user_id, demo.now(), MINE)
        assert sees(call, GAON, RAON) and [x["status"] for x in call(RAON).get(f"{PATH}/mine").json()] == ["granted"]
        assert decide(call, RAON, MINE, "revoked").status_code == 200 and not sees(call, GAON, RAON)

    def test_turning_down_ones_own_request_is_allowed(self, demo, call):
        """막는 것은 여는 쪽뿐이다. 스스로 거절하는 것은 요청을 물리는 것과 같다."""
        assert decide(call, GAON, MINE, "rejected").status_code == 200 and not sees(call, GAON, RAON)


class TestRevoke:
    """허용한 열람을 거둠. 관리자와 서가의 주인이 거둘 수 있다."""

    @pytest.mark.parametrize("who", [GAON, DAON], ids=["관리자", "주인"])
    def test_a_revoked_shelf_is_hidden_and_recorded(self, demo, call, who):
        assert sees(call, GAON, DAON)
        r = decide(call, who, GRANTED, "revoked")
        assert r.status_code == 200 and r.json() == {"request_id": GRANTED, "status": "revoked"}
        assert not sees(call, GAON, DAON)
        assert audits(demo) == [(who.user_id, str(GRANTED), "granted", "revoked")]
        row = next(x for x in call(GAON).get(PATH).json() if x["request_id"] == GRANTED)
        assert row["status"] == "revoked" and row["decided_at"]

    def test_parts_of_a_revoked_shelf_are_not_reused(self, demo, call):
        body = {"slot_id": 1, "candidate_id": N + 101, "case_id": N + 3}
        assert decide(call, GAON, GRANTED, "revoked").status_code == 200
        r = call(GAON).post(f"/orgs/{ORG}/reuse", body)
        assert r.status_code == 409 and r.json()["gate_id"] == "G7"

    def test_can_be_asked_again(self, demo, call):
        assert decide(call, DAON, GRANTED, "revoked").status_code == 200
        r = call(GAON).post(PATH, {"owner_id": DAON.user_id})
        assert r.status_code == 201 and r.json()["request_id"] != GRANTED and r.json()["status"] == "pending"
        assert not sees(call, GAON, DAON)  # 다시 묻기만 해서는 열리지 않는다

    def test_only_a_granted_one_can_be_revoked(self, demo, call):
        assert decide(call, GAON, THEIRS, "revoked").status_code == 409  # 기다리는 요청
        assert decide(call, GAON, GRANTED, "revoked").status_code == 200
        again = decide(call, GAON, GRANTED, "revoked")
        assert again.status_code == 409 and again.json()["code"] == "conflict" and len(audits(demo)) == 1

    def test_a_bystander_cannot_revoke(self, demo, call):
        """관리자도 주인도 아닌 구성원에게는 있는 번호와 없는 번호의 답이 같다."""
        there, missing = decide(call, RAON, GRANTED, "revoked"), decide(call, RAON, 987654321, "revoked")
        assert refused(there) and there.content == missing.content and sees(call, GAON, DAON)

    def test_turning_down_a_granted_one_is_still_refused(self, demo, call):
        """낡은 화면에서 누른 거절이, 그 사이 남이 허용한 것을 거두지 않게 '거두기'와 '거절'을 가른다."""
        assert decide(call, GAON, GRANTED, "rejected").status_code == 409 and sees(call, GAON, DAON)

    def test_policy_to_self_only_closes_what_was_granted(self, demo, call):
        policy = f"/orgs/{ORG}/policies/shelf"
        for scope in ("org", "self"):
            assert call(GAON).put(policy, {"viewer_scope": scope, "retention_days": None}).status_code == 200
        assert not sees(call, GAON, DAON)
        assert audits(demo) == [(GAON.user_id, str(GRANTED), "granted", "revoked")]
        assert call(GAON).post(PATH, {"owner_id": DAON.user_id}).status_code == 201

    def test_changing_only_the_retention_keeps_what_was_granted(self, demo, call):
        assert call(GAON).put(f"/orgs/{ORG}/policies/shelf", {"viewer_scope": "self", "retention_days": 36500}).status_code == 200
        assert sees(call, GAON, DAON)


class TestOwnerList:
    """서가의 주인이 자기 서가에 걸린 요청과 허용을 봄. 조직 전체의 목록은 관리자만 본다."""

    def test_the_owner_sees_requests_for_their_shelf_only(self, demo, call):
        for who, ids in ((DAON, [GRANTED]), (RAON, [MINE]), (GAON, [THEIRS])):
            r = call(who).get(f"{PATH}/mine")
            assert r.status_code == 200 and [x["request_id"] for x in r.json()] == ids
            assert not any(name in r.text for name in ("가온", "다온", "라온"))  # 이름은 가린 채로(FR-007)

    def test_a_grant_made_by_the_requester_before_this_rule_is_marked(self, demo, call):
        """시연 자료의 요청 1 은 관리자가 스스로 허용한 옛 줄이다. 그대로 두고 주인에게 알려, 거둘지 고르게 한다."""
        [old] = call(DAON).get(f"{PATH}/mine").json()
        assert (old["status"], old["self_granted"]) == ("granted", True)
        assert decide(call, RAON, MINE, "granted").status_code == 200
        assert [x["self_granted"] for x in call(RAON).get(f"{PATH}/mine").json()] == [False]
        assert decide(call, DAON, GRANTED, "revoked").status_code == 200
        [closed] = call(DAON).get(f"{PATH}/mine").json()
        assert (closed["status"], closed["self_granted"]) == ("revoked", False)

    def test_the_admin_list_says_which_ones_they_can_answer(self, demo, call):
        assert {x["request_id"]: (x["can_grant"], x["can_reject"]) for x in call(GAON).get(PATH).json()} == \
            {GRANTED: (False, True), MINE: (False, True), THEIRS: (True, True)}
        name_admin(demo, DAON)
        assert {x["request_id"]: (x["can_grant"], x["can_reject"]) for x in call(DAON).get(PATH).json()} == \
            {GRANTED: (True, True), MINE: (False, False), THEIRS: (False, False)}

    def test_the_whole_list_stays_with_admins(self, demo, call):
        assert refused(call(DAON).get(PATH))


class TestNoLoneSelf:
    """관리자가 한 사람뿐이어도 자기 요청은 허용하지 못함."""

    def test_a_lone_admin_cannot_grant_their_own_request(self, demo, call):
        assert refused(decide(call, GAON, MINE, "granted"))
        assert status(demo, MINE) == "pending" and not sees(call, GAON, RAON)


class TestByOwner:
    """서가의 주인이 허용함. 관리자가 몇이든 같다."""

    @pytest.mark.parametrize("admins", [1, 2])
    def test_the_owner_grants(self, demo, call, admins):
        if admins == 2:
            name_admin(demo, DAON)
        assert decide(call, RAON, MINE, "granted").status_code == 200 and sees(call, GAON, RAON)
        assert audits(demo) == [(RAON.user_id, str(MINE), "pending", "granted")]

    def test_the_owner_turns_down(self, demo, call):
        assert decide(call, RAON, MINE, "rejected").status_code == 200 and not sees(call, GAON, RAON)

    def test_a_bystander_and_the_requester_cannot(self, demo, call):
        """주인에게 열면서 다른 구성원에게까지 열리지 않게. 없는 번호와 답이 같다."""
        for who, request_id in ((DAON, MINE), (RAON, THEIRS)):
            r = decide(call, who, request_id, "granted")
            assert refused(r) and r.content == decide(call, who, 987654321, "granted").content
