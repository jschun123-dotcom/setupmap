"""로그인·세션·계정 만들기·토큰 (FR-001·002·003·006·084·120)."""
import re

import pytest

from fogmap_web import admin_user
from fogmap_web.auth import session
from fogmap_web.modules.m01_accounts import tokens, users


@pytest.fixture
def accounts(db):
    """진짜 로그인용 계정. {이름: (아이디, 비밀번호, 번호)}"""
    with db.tx() as t:
        ops_id, ops_pw = users.create(t, "ops1", "박운영", "operator", None)
        hana_id, hana_pw = users.create(t, "hana", "한나래", "user", ops_id)
    return {"ops": ("ops1", ops_pw, ops_id), "hana": ("hana", hana_pw, hana_id)}


def login(caller, account):
    return caller.post("/auth/login", {"login_id": account[0], "password": account[1]})


def test_login_me_logout(accounts, call, db):
    c = call(None)
    assert c.get("/me").status_code == 401
    r = login(c, accounts["hana"])
    assert r.status_code == 204
    cookie = r.headers["set-cookie"]
    assert all(part in cookie for part in ("__Host-fogmap_session=", "HttpOnly", "Secure", "SameSite=lax", "Path=/"))
    assert c.get("/me").json() == {"user_id": accounts["hana"][2], "display_name": "한나래", "user_role": "user", "orgs": []}
    raw = c.http.cookies["__Host-fogmap_session"]
    with db.read() as t:
        assert raw not in str(t.all("SELECT * FROM app_session"))
    assert c.post("/auth/logout").status_code == 204
    assert "__Host-fogmap_session" not in c.http.cookies
    c.http.cookies.set("__Host-fogmap_session", raw)  # 훔쳐 둔 쿠키도 로그아웃 뒤에는 통하지 않는다
    assert c.get("/me").status_code == 401


def test_failure_does_not_say_which_part(accounts, call):
    answers = [call(None).post("/auth/login", body) for body in (
        {"login_id": "hana", "password": "wrong"}, {"login_id": "nobody", "password": "wrong"})]
    assert [a.status_code for a in answers] == [401, 401]
    assert answers[0].content == answers[1].content and "set-cookie" not in answers[0].headers


def test_expired_session_is_refused(accounts, call, db):
    c = call(None)
    login(c, accounts["hana"])
    with db.tx() as t:
        t.run("UPDATE app_session SET expires_at = %s", db.now())
    assert c.get("/me").status_code == 401


@pytest.mark.parametrize("headers, status", [
    ({"Sec-Fetch-Site": "cross-site"}, 403),
    ({"Sec-Fetch-Site": "same-site"}, 403),
    ({"Origin": "https://evil.example.org"}, 403),
    ({"Origin": "null"}, 403),
    ({"Origin": "https://testserver"}, 204),
    ({"Sec-Fetch-Site": "same-origin", "Origin": "https://setupmap.example.com"}, 204),  # 중계가 Host 를 바꾼 때
    ({}, 204),
])
def test_writes_from_other_sites_are_refused(accounts, call, headers, status):
    c = call(None)
    body = {"login_id": accounts["hana"][0], "password": accounts["hana"][1]}
    assert c.post("/auth/login", body, headers=headers).status_code == status
    login(c, accounts["hana"])
    assert c.post("/auth/logout", headers=headers).status_code == status


def test_login_needs_the_secret(accounts, call, monkeypatch):
    monkeypatch.delenv("FOGMAP_SESSION_SECRET")
    assert login(call(None), accounts["hana"]).status_code == 503


def test_first_operator_is_its_own_actor(db, capsys):
    assert admin_user.main(["create", "--login", "Ops1", "--role", "operator"]) == 0
    out = capsys.readouterr().out
    password = re.search(r": (\S+)\n?$", out).group(1)
    with db.read() as t:
        audit = t.all("SELECT * FROM admin_audit")
        credential = t.one("SELECT * FROM app_credential")
        assert users.check_password(t, "ops1", password)["user_id"] == credential["user_id"]
        everything = str(audit) + str(credential)
    assert [(a["action_kind"], a["actor_user_id"], a["target_id"]) for a in audit] == \
        [("issue_user", credential["user_id"], str(credential["user_id"]))]
    assert credential["password_hash"].startswith("$argon2id$") and password not in everything


def test_later_accounts_need_an_operator(accounts, db, capsys):
    run = admin_user.main
    assert run(["create", "--login", "ops2", "--role", "operator"]) == 1
    assert run(["create", "--login", "duri", "--role", "user", "--by", "hana"]) == 1
    assert run(["create", "--login", "hana", "--role", "user", "--by", "ops1"]) == 1  # 이미 있음
    assert run(["create", "--login", "한글", "--role", "user", "--by", "ops1"]) == 1
    with db.read() as t:
        assert t.scalar("SELECT COUNT(*) FROM app_user") == 2 and t.scalar("SELECT COUNT(*) FROM admin_audit") == 2
    assert run(["create", "--login", "duri", "--role", "user", "--by", "ops1"]) == 0
    with db.read() as t:
        last = t.one("SELECT * FROM admin_audit ORDER BY audit_id DESC LIMIT 1")
    assert last["actor_user_id"] == accounts["ops"][2]


def test_reset_ends_open_sessions(accounts, call, db, capsys):
    c = call(None)
    login(c, accounts["hana"])
    assert admin_user.main(["reset", "--login", "hana", "--by", "ops1"]) == 0
    assert c.get("/me").status_code == 401
    assert login(call(None), accounts["hana"]).status_code == 401
    with db.read() as t:
        assert t.scalar("SELECT COUNT(*) FROM admin_audit WHERE action_kind = 'reset_password'") == 1


def test_password_reset_during_login_wins(accounts, call, db, monkeypatch):
    """비밀번호를 확인한 뒤 세션을 만들기 전에 비밀번호가 바뀌면 들어가지 못한다."""
    good = users._matches

    def reset_in_between(stored, password):
        matched = good(stored, password)
        monkeypatch.setattr(users, "_matches", good)
        between.append(1)
        return matched

    between = []
    from fogmap_web.api import auth
    real_tx = auth.tx

    def tx_after_reset():
        if between:
            between.clear()
            with real_tx() as t:
                users.reset_password(t, accounts["hana"][2], accounts["ops"][2])
        return real_tx()

    monkeypatch.setattr(users, "_matches", reset_in_between)
    monkeypatch.setattr(auth, "tx", tx_after_reset)
    r = login(call(None), accounts["hana"])
    assert r.status_code == 401 and "set-cookie" not in r.headers
    with db.read() as t:
        assert t.scalar("SELECT COUNT(*) FROM app_session WHERE revoked_at IS NULL") == 0


def test_reset_revokes_every_token_of_that_account(accounts, call, db):
    issued = {}
    for who in ("ops", "hana"):
        c = call(None)
        login(c, accounts[who])
        issued[who] = [c.post("/agent/tokens", {"label": k, "kind": k}).json()["token"] for k in (("agent", "ci") if who == "ops" else ("agent",))]
    with db.tx() as t:
        users.reset_password(t, accounts["ops"][2], accounts["ops"][2])
    with db.read() as t:
        assert [tokens.find(t, raw) for raw in issued["ops"]] == [None, None]
        assert tokens.find(t, issued["hana"][0])["user_id"] == accounts["hana"][2]
        assert t.scalar("SELECT COUNT(*) FROM admin_audit WHERE action_kind = 'token_revoke'") == 2


def test_ci_token_stops_when_its_owner_is_no_longer_an_operator(accounts, call, db):
    c = call(None)
    login(c, accounts["ops"])
    ci, agent = (c.post("/agent/tokens", {"label": k, "kind": k}).json()["token"] for k in ("ci", "agent"))
    assert call(None).get("/judge/check", headers=bearer(ci)).status_code != 401
    with db.tx() as t:
        t.run("UPDATE app_user SET user_role = 'user' WHERE user_id = %s", accounts["ops"][2])
    assert call(None).get("/judge/check", headers=bearer(ci)).status_code == 401
    with db.read() as t:
        assert tokens.find(t, agent)  # 에이전트 토큰은 역할과 상관없다


def test_first_operator_in_a_demo_db(demo, capsys):
    """시연 자료의 운영자는 로그인할 수 없으니, 있어도 첫 운영자를 만들 수 있어야 한다."""
    assert admin_user.main(["create", "--login", "ops1", "--role", "operator"]) == 0


def test_demo_person_can_be_given_a_login(demo, call, capsys):
    run = admin_user.main
    run(["create", "--login", "ops1", "--role", "operator"])
    capsys.readouterr()
    assert run(["attach", "--user", "900000001", "--login", "gaon", "--by", "ops1"]) == 0
    password = capsys.readouterr().out.split(": ")[-1].strip()
    c = call(None)
    assert c.post("/auth/login", {"login_id": "gaon", "password": password}).status_code == 204
    assert len(c.get("/cases").json()) == 9
    assert run(["attach", "--user", "900000001", "--login", "gaon2", "--by", "ops1"]) == 1
    assert run(["attach", "--user", "5", "--login", "gaon3", "--by", "ops1"]) == 1


@pytest.mark.parametrize("user_id, login_id, role", [(900000001, "gaon", "user"), (900000002, "nuri", "operator")])
def test_reset_gives_a_demo_person_a_password_every_time(demo, call, capsys, user_id, login_id, role):
    run = admin_user.main
    run(["create", "--login", "ops1", "--role", "operator"])
    ask = ["reset", "--user", str(user_id), "--login", login_id, "--by", "ops1"]
    seen = []
    for _ in range(2):  # 처음에는 아이디를 붙이고, 다음부터는 새로 낸다
        capsys.readouterr()
        assert run(ask) == 0
        seen.append(capsys.readouterr().out.split(": ")[-1].strip())
    assert [call(None).post("/auth/login", {"login_id": login_id, "password": p}).status_code for p in seen] == [401, 204]
    c = call(None)
    login(c, (login_id, seen[1]))
    me = c.get("/me").json()
    assert (me["user_id"], me["user_role"]) == (user_id, role)
    assert run(["reset", "--user", "900000011", "--login", login_id, "--by", "ops1"]) == 1  # 남의 아이디
    assert run(["reset", "--login", "nobody", "--by", "ops1"]) == 1


def test_full_hashing_seats_refuse_at_once(accounts, call):
    """계산 자리가 차면 줄을 세우지 않는다. 있는 아이디와 없는 아이디의 답도 같다."""
    for _ in range(4):
        assert users._hashing.acquire(blocking=False)
    try:
        answers = [login(call(None), a) for a in (accounts["hana"], ("nobody", "x"))]
    finally:
        users._hashing.release(4)
    assert [a.status_code for a in answers] == [503, 503] and answers[0].content == answers[1].content
    assert login(call(None), accounts["hana"]).status_code == 204


# ── 토큰

def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_token_is_shown_once_and_stored_as_hash(accounts, call, db):
    c = call(None)
    login(c, accounts["hana"])
    made = c.post("/agent/tokens", {"label": " 내 도우미 ", "kind": "agent"})
    assert made.status_code == 201
    token, token_id = made.json()["token"], made.json()["token_id"]
    listed = c.get("/agent/tokens")
    assert listed.json()[0]["label"] == "내 도우미" and token not in listed.text
    with db.read() as t:
        assert token not in str(t.all("SELECT * FROM agent_token")) + str(t.all("SELECT * FROM admin_audit"))
    assert c.delete(f"/agent/tokens/{token_id}").status_code == 204
    assert c.delete(f"/agent/tokens/{token_id}").status_code == 204
    with db.read() as t:
        kinds = [r["action_kind"] for r in t.all("SELECT action_kind FROM admin_audit WHERE target_kind = 'agent_token' ORDER BY audit_id")]
    assert kinds == ["token_issue", "token_revoke"]


def test_ci_token_only_from_an_operator(accounts, call):
    c = call(None)
    login(c, accounts["hana"])
    assert c.post("/agent/tokens", {"label": "ci", "kind": "ci"}).status_code == 403
    o = call(None)
    login(o, accounts["ops"])
    assert o.post("/agent/tokens", {"label": "ci", "kind": "ci"}).status_code == 201
    assert o.post("/agent/tokens", {"label": "  ", "kind": "ci"}).status_code == 422


def test_token_never_works_as_a_person(accounts, call, db):
    """에이전트 토큰으로 사람 조작을 못 하고, 폐기한 토큰은 쿠키가 있어도 통하지 않는다."""
    c = call(None)
    login(c, accounts["ops"])
    made = c.post("/agent/tokens", {"label": "a", "kind": "agent"}).json()
    assert call(None).get("/me", headers=bearer(made["token"])).status_code == 403
    assert call(None).get("/admin/settings", headers=bearer(made["token"])).status_code == 403
    c.delete(f"/agent/tokens/{made['token_id']}")
    assert c.get("/me", headers=bearer(made["token"])).status_code == 401
    assert c.get("/me", headers={"Authorization": "Basic abc"}).status_code == 401


def test_someone_elses_token_is_not_found(accounts, call):
    o = call(None)
    login(o, accounts["ops"])
    token_id = o.post("/agent/tokens", {"label": "a", "kind": "agent"}).json()["token_id"]
    c = call(None)
    login(c, accounts["hana"])
    assert c.delete(f"/agent/tokens/{token_id}").content == c.delete("/agent/tokens/99999").content
    assert c.get("/agent/tokens").json() == []


def test_health_answers_without_a_db(call, db):
    db.use(db.Database("mariadb", lambda: 1 / 0))
    c = call(None)
    c.http.cookies.set(session.COOKIE, "something")
    assert c.http.get("/api/v1/health").status_code != 401
    assert c.get("/me").status_code == 503
