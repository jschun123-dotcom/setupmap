"""공개 체험 계정 (결정 073): 켜고 끄는 명령, 로그인 화면에 적는 값, 막는 것, 한 번에 도는 수와 하루 몫.

로그인은 진짜 비밀번호와 진짜 쿠키로 한다. 하루의 경계는 한국 시간이고, 시계는 guest.now 만 바꾼다.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import apikit
import pytest
from apikit import Caller
from test_rbac import ask, world  # noqa: F401  world 는 픽스처다

from fogmap_web import admin_user, guest_user
from fogmap_web.auth import guest as rules
from fogmap_web.modules.m01_accounts import guest, tokens, users
from fogmap_web.modules.m02_cases import service as cases
from fogmap_web.modules.m03_scope import skip

IDEA = {f: "자세히 적음" for f in ("situation", "want", "outcome", "who_where", "scope_when", "have", "cannot")}  # 되묻지 않고 바로 범위안
REFUSED = {"code": "forbidden", "message": "체험 계정에서는 할 수 없습니다. 여럿이 함께 쓰는 계정이라 막아 두었습니다"}
RUNNING = "체험 계정에서는 조사를 한 번에 1건만 돌립니다. 지금 도는 조사가 끝나면 다시 할 수 있습니다."
DAY_SPENT = "오늘 체험 계정으로 할 수 있는 조사 10건을 모두 썼습니다. 내일 0시(한국 시간)부터 다시 할 수 있습니다."
CLOSED = {("post", "/setups/{setup_id}/trials"), ("delete", "/trials/{trial_id}"), ("post", "/agent/tokens"), ("delete", "/agent/tokens/{token_id}"),
          ("post", "/orgs/{org_id}/access-requests"), ("post", "/orgs/{org_id}/access-requests/{request_id}"), ("post", "/orgs/{org_id}/gaps"),
          ("put", "/orgs/{org_id}/policies/{target_kind}"), ("post", "/orgs/{org_id}/reuse"), ("put", "/cases/{case_id}/training-consent"),
          ("put", "/env-card"), ("post", "/env-card/suggest"), ("post", "/cases/{case_id}/gloss"),
          ("put", "/candidates/{candidate_id}/my-reason")}


@pytest.fixture
def ops(people, db):
    """로그인하는 운영자 park(9번)와 보통 사용자 hana."""
    with db.tx() as t:
        users.attach(t, 9, "park", 9)
        users.create(t, "hana", "한나래", "user", 9)
    return people.operator


def turn_on(login="guest") -> dict:
    assert guest_user.main(["on", "--by", "park", "--login", login]) == 0
    shown = Caller(None).get("/auth/guest").json()
    assert shown["open"] is True
    return {k: shown[k] for k in ("login_id", "password")}


def enter(account: dict) -> Caller:
    caller = Caller(None, raise_server_exceptions=False)
    assert caller.post("/auth/login", account).status_code == 204
    return caller


@pytest.fixture
def visitor(ops):
    return enter(turn_on())


def one(db, sql, *args):
    with db.read() as t:
        return t.scalar(sql, *args)


def run_sql(db, sql, *args):
    with db.tx() as t:
        t.run(sql, *args)


def spend(db, n, kind="research", at=None):
    with db.tx() as t:
        user_id = t.scalar(f"SELECT {guest.GUEST}")
        for _ in range(n):
            t.insert("guest_use", use_id=t.next_id("guest_use"), user_id=user_id, kind=kind, used_at=at or db.now())


# --- 켜고 끄기 -----------------------------------------------------------------

def test_nothing_is_shown_before_it_is_turned_on(ops):
    assert Caller(None).get("/auth/guest").json() == {"open": False}


def test_on_shows_a_plain_account_that_works(db, ops, call, capsys):
    account = turn_on()
    assert account["login_id"] == "guest" and account["password"] in capsys.readouterr().out
    me = enter(account).get("/me").json()
    assert (me["user_role"], me["guest"], me["orgs"]) == ("user", True, [])
    assert "guest" not in call(ops).get("/me").json()
    # 비밀번호는 관리자 기록 어디에도 없다
    with db.read() as t:
        assert account["password"] not in str(t.all("SELECT * FROM admin_audit"))


def test_off_closes_the_known_password_and_open_screens(db, visitor, capsys):
    account = {k: v for k, v in Caller(None).get("/auth/guest").json().items() if k != "open"}
    assert guest_user.main(["off", "--by", "park"]) == 0
    assert Caller(None).get("/auth/guest").json() == {"open": False}
    assert visitor.get("/me").status_code == 401
    assert Caller(None).post("/auth/login", account).status_code == 401
    assert guest_user.main(["renew", "--by", "park"]) == 1 and "꺼져" in capsys.readouterr().err
    assert enter(turn_on()).get("/me").json()["guest"] is True  # 같은 계정으로 다시 켠다
    assert one(db, "SELECT COUNT(*) FROM app_credential WHERE login_id = 'guest'") == 1


def test_renew_changes_the_password(visitor):
    old = Caller(None).get("/auth/guest").json()
    assert guest_user.main(["renew", "--by", "park"]) == 0
    new = Caller(None).get("/auth/guest").json()
    assert new["login_id"] == old["login_id"] and new["password"] != old["password"] and visitor.get("/me").status_code == 401
    enter({k: new[k] for k in ("login_id", "password")})


def test_another_name_closes_the_first_account(visitor):
    account = {k: v for k, v in Caller(None).get("/auth/guest").json().items() if k != "open"}
    turn_on("trial")
    assert visitor.get("/me").status_code == 401 and Caller(None).post("/auth/login", account).status_code == 401


@pytest.mark.parametrize("login, why", [("park", "운영자"), ("hana", "이미 다른 사람")])
def test_an_account_someone_uses_cannot_become_public(db, ops, capsys, login, why):
    before = one(db, "SELECT password_hash FROM app_credential WHERE login_id = %s", login)
    assert guest_user.main(["on", "--by", "park", "--login", login]) == 1 and why in capsys.readouterr().err
    assert Caller(None).get("/auth/guest").json() == {"open": False}
    assert one(db, "SELECT password_hash FROM app_credential WHERE login_id = %s", login) == before


def test_an_operator_is_never_shown(db, visitor):
    """누가 DB 에서 역할을 바꿔도 화면에 나오지 않고, 운영 화면의 바꾸기도 열리지 않는다."""
    run_sql(db, "UPDATE app_user SET user_role = 'operator' WHERE display_name = %s", guest.NAME)
    assert Caller(None).get("/auth/guest").json() == {"open": False}
    assert visitor.put("/admin/settings", {"guest.per_day": "999"}).status_code == 403


def test_only_an_operator_runs_the_command(ops, capsys):
    assert guest_user.main(["on", "--by", "hana"]) == 1 and "운영자" in capsys.readouterr().err


def test_settings_screen_cannot_name_the_account(db, visitor, ops, call):
    c = call(ops)
    for key, value in (("guest.login_id", "park"), ("guest.password", "x"), ("guest.login_id", None)):
        assert c.put("/admin/settings", {key: value}).status_code == 422
    assert c.put("/admin/settings", {"guest.per_day": "3", "guest.max_running": "2"}).status_code == 200
    assert visitor.get("/me").status_code == 200


def test_the_other_command_leaves_it_alone(visitor, capsys):
    assert admin_user.main(["reset", "--login", "guest", "--by", "park"]) == 1 and "guest_user" in capsys.readouterr().err
    assert visitor.get("/me").status_code == 200


# --- 막는 것 -------------------------------------------------------------------

def test_the_contract_names_what_is_closed():
    ops = {t: op for t, op in apikit.operations().items() if "session" in op["x-auth"]["principal"] and op["x-auth"]["role"] != "operator"}
    assert {t for t, op in ops.items() if op.get("x-guest") is False} == CLOSED == {t for t in ops if not rules.allows(t[0].upper(), t[1])}
    assert {(m.lower(), p) for m, p in rules.WRITES} <= set(ops)


@pytest.mark.parametrize("method, path", sorted(CLOSED), ids=[f"{m} {p}" for m, p in sorted(CLOSED)])
def test_closed_even_for_what_it_owns(world, demo, method, path):  # noqa: F811
    """자기 자원이고 그 조직의 관리자여도 막힌다. 시연 자료의 주인을 체험 계정으로 삼아 본다."""
    with demo.tx() as t:
        for who, user_id in (("owner", 900000001), ("admin", 900000083)):
            t.run("DELETE FROM app_credential WHERE login_id = 'guest'")
            t.insert("app_credential", user_id=user_id, login_id="guest", password_hash="x", updated_at=demo.now())
            t.run("UPDATE service_setting SET setting_value = 'guest' WHERE setting_key = 'guest.login_id'")
            if ("{org_id}" in path) == (who == "admin"):
                break
    r = ask(world, who, method, path)
    assert (r.status_code, r.json()) == (403, REFUSED)
    if who == "owner":
        assert ask(world, "agent", "get", "/agent/cases/{case_id}/progress").status_code == 401  # 갖고 있던 토큰도 멈춘다


def test_a_new_change_starts_closed():
    assert not rules.allows("POST", "/cases/1/publish") and not rules.allows("DELETE", "/cases/1") and rules.allows("GET", "/cases/1")


def test_an_operator_cannot_put_it_in_an_org(db, visitor, ops, call):
    c = call(ops)
    org = c.post("/admin/orgs", {"org_name": "모임"}).json()["org_id"]
    me = visitor.get("/me").json()["user_id"]
    assert c.put(f"/admin/orgs/{org}/members", {"user_id": me, "member_role": "member"}).status_code == 409
    assert visitor.get("/me").json()["orgs"] == []


# --- 얼마나 쓰나 ----------------------------------------------------------------

def refused(r, message):
    assert (r.status_code, r.json()) == (429, {"code": "guest_limit", "message": message})


def test_ten_a_day_for_everyone_together(db, visitor):
    spend(db, 9)
    assert visitor.post("/cases", IDEA).status_code == 201
    account = {k: v for k, v in Caller(None).get("/auth/guest").json().items() if k != "open"}
    refused(enter(account).post("/cases", IDEA), DAY_SPENT)  # 다른 브라우저로 들어와도 같은 몫
    assert one(db, "SELECT COUNT(*) FROM research_case") == 1
    assert one(db, "SELECT COUNT(*) FROM guest_use") == 10


def test_other_people_have_no_limit(db, visitor, people, call):
    spend(db, 10)
    for _ in range(2):
        case_id = call(people.user).post("/cases", IDEA).json()["case_id"]
        assert call(people.user).post(f"/cases/{case_id}/scope/approve").status_code == 200
    assert one(db, "SELECT COUNT(*) FROM guest_use") == 10


def test_a_bad_request_costs_nothing(db, visitor):
    assert visitor.post("/cases", {"want": " "}).status_code == 422
    assert one(db, "SELECT COUNT(*) FROM guest_use") == 0


def test_the_day_turns_over_at_midnight_in_korea(db, visitor, monkeypatch):
    late = datetime(2026, 12, 23, 14, 59, 59, tzinfo=timezone.utc)  # 한국 23시 59분 59초
    spend(db, 10, at=datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc))  # 같은 날 0시
    monkeypatch.setattr(guest, "now", lambda: late)
    refused(visitor.post("/cases", IDEA), DAY_SPENT)
    monkeypatch.setattr(guest, "now", lambda: late + timedelta(seconds=1))
    assert visitor.post("/cases", IDEA).status_code == 201


def test_settings_change_the_limits_and_blank_is_not_unlimited(db, visitor, ops, call):
    call(ops).put("/admin/settings", {"guest.per_day": "1"})
    assert visitor.post("/cases", IDEA).status_code == 201
    refused(visitor.post("/cases", IDEA), DAY_SPENT.replace("10건", "1건"))
    call(ops).put("/admin/settings", {"guest.per_day": None, "guest.max_running": None})
    spend(db, 9)
    refused(visitor.post("/cases", IDEA), DAY_SPENT)


def test_one_at_a_time(db, visitor):
    first, second = (visitor.post("/cases", IDEA).json()["case_id"] for _ in range(2))
    assert visitor.post(f"/cases/{first}/scope/approve").status_code == 200
    refused(visitor.post(f"/cases/{second}/scope/approve"), RUNNING)
    refused(visitor.post("/cases", IDEA), RUNNING)
    assert visitor.get(f"/cases/{second}").json()["status"] == "scope_pending"
    assert one(db, "SELECT COUNT(*) FROM guest_use") == 2  # 거절한 것은 세지 않는다
    run_sql(db, "UPDATE research_case SET status = 'shelf' WHERE case_id = %s", first)
    assert visitor.post(f"/cases/{second}/scope/approve").status_code == 200


def test_more_places_count_as_research(db, visitor):
    a, b = (visitor.post("/cases", IDEA).json()["case_id"] for _ in range(2))
    assert visitor.post(f"/cases/{a}/scope/approve").status_code == 200
    run_sql(db, "UPDATE research_case SET status = 'shelf' WHERE case_id = %s", a)
    assert visitor.post(f"/cases/{a}/extra-scope", {"targets": ["기상청 자료"]}).status_code == 201
    assert one(db, "SELECT COUNT(*) FROM guest_use WHERE kind = 'research'") == 3
    assert visitor.post(f"/cases/{b}/scope/approve").status_code == 200
    refused(visitor.post(f"/cases/{a}/extra-scope/approve"), RUNNING)
    assert visitor.post(f"/cases/{a}/extra-scope/cancel").status_code == 200
    run_sql(db, "UPDATE research_case SET status = 'shelf' WHERE case_id = %s", b)
    spend(db, 7)
    refused(visitor.post(f"/cases/{a}/extra-scope", {"targets": ["다른 곳"]}), DAY_SPENT)
    with db.tx() as t:
        t.insert("known_item", case_id=a, known_no=1, scope_id=t.scalar("SELECT MIN(scope_id) FROM scope_plan WHERE case_id = %s", a),
                 scope_item_no=1, slot_id=1, name="개념", note="설명")
    refused(visitor.post(f"/cases/{a}/known/check", {"known_nos": [1]}), DAY_SPENT)


def test_drafting_again_has_its_own_share(db, visitor):
    """범위안을 고쳐 만드는 일은 조사로 세지 않지만 끝없이 되지도 않는다. 거절하면 적은 값도 바뀌지 않는다."""
    case_id = visitor.post("/cases", IDEA).json()["case_id"]
    spend(db, 49, "rework")
    assert visitor.put(f"/cases/{case_id}/inputs/have", {"value": "노트북"}).status_code == 200
    r = visitor.put(f"/cases/{case_id}/inputs/have", {"value": "휴대폰"})
    refused(r, "오늘 체험 계정으로 다시 만들 수 있는 50번을 모두 썼습니다. 내일 0시(한국 시간)부터 다시 할 수 있습니다.")
    assert {i["field"]: i["value"] for i in visitor.get(f"/cases/{case_id}").json()["inputs"]}["have"] == "노트북"
    assert one(db, "SELECT COUNT(*) FROM guest_use WHERE kind = 'research'") == 1


def test_it_always_asks_before_starting(db, visitor, people, call, monkeypatch):
    monkeypatch.setattr(skip, "allowed", lambda *a: True)
    assert visitor.post("/cases", IDEA).json()["status"] == "scope_pending"
    assert call(people.user).post("/cases", IDEA).json()["status"] == "researching"


def together(n, work):
    gate = Barrier(n)

    def one_of(i):
        gate.wait()
        return work(i)

    with ThreadPoolExecutor(n) as pool:
        return sorted(pool.map(one_of, range(n)))


def test_pressing_at_the_same_moment_does_not_pass_the_day(db, visitor):
    spend(db, 8)
    me = one(db, f"SELECT {guest.GUEST}")

    def press(_):
        try:
            cases.create(me, {"want": "화분"})
            return 201
        except guest.Spent as e:
            return e.status

    assert together(5, press) == [201, 201, 429, 429, 429]
    assert one(db, "SELECT COUNT(*) FROM guest_use") == 10


def test_approving_at_the_same_moment_starts_one(db, visitor):
    made = [visitor.post("/cases", IDEA).json()["case_id"] for _ in range(4)]
    me = one(db, f"SELECT {guest.GUEST}")

    def approve(i):
        try:
            cases.approve_scope(made[i], me)
            return 200
        except guest.Spent as e:
            return e.status

    assert together(4, approve) == [200, 429, 429, 429]
    assert one(db, "SELECT COUNT(*) FROM research_case WHERE status = 'researching'") == 1


def test_a_token_made_some_other_way_does_not_work(db, visitor):
    with db.tx() as t:
        raw = tokens.issue(t, t.scalar(f"SELECT {guest.GUEST}"), "user", "agent", "샛길")["token"]
        assert tokens.find(t, raw) is None


def test_making_a_setup_and_fetching_more_share_the_rework_count(demo, monkeypatch):
    from fogmap_web.auth.policy import Principal
    from fogmap_web.integrations import llm
    from fogmap_web.modules.m10_setups import example
    n = 900000000
    with demo.tx() as t:
        t.insert("app_credential", user_id=n + 1, login_id="guest", password_hash="x", updated_at=demo.now())
        t.run("UPDATE service_setting SET setting_value = 'guest' WHERE setting_key = 'guest.login_id'")
    me = Caller(Principal("session", n + 1, guest=True))
    assert me.post(f"/candidates/{n + 31}/fetch-more").status_code == 202
    assert one(demo, "SELECT COUNT(*) FROM guest_use WHERE kind = 'rework'") == 1
    spend(demo, 49, "rework")
    asked = []
    monkeypatch.setattr(llm, "provider", lambda *a: asked.append(a))
    assert me.post(f"/candidates/{n + 31}/fetch-more").status_code == me.post(f"/cases/{n + 4}/setups").status_code == 429
    monkeypatch.setattr(example, "_over_limit", lambda *a: False)
    example.ensure(n + 2)  # 예제는 없이 가고 내려받기를 막지 않는다
    assert asked == []
