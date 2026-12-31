"""로그인 없이 둘러보기 (auth/tour.py). 진짜 쿠키로 모든 조작을 부른다: 허용 목록 밖은 403, 시연 자료가 아니면 404."""
import re
from pathlib import Path

import apikit
import pytest
from apikit import Caller
from test_rbac import PATH, TARGETS, ask, world  # noqa: F401  world 는 픽스처다

from fogmap_web.auth import session, tour
from fogmap_web.modules.m01_accounts import users

N = 900000000
REFUSED = {"code": "forbidden", "message": "둘러보기에서는 볼 수만 있습니다. 로그인하면 할 수 있습니다"}
OPEN = {("get", p) for p in tour.SCREENS}
NO_LOGIN = {t for t in TARGETS if apikit.operations()[t]["x-auth"]["principal"] == ["none"]}
DB = Path(__file__).resolve().parents[3] / "db"
TABLES = {n for f in (DB / "fogmap_ddl.sql", *(DB / "migrations").glob("*.sql"))
          for n in re.findall(r"^CREATE TABLE IF NOT EXISTS (\w+)", f.read_text(encoding="utf-8"), re.M)}
CLOSED = [t for t in TARGETS if t not in OPEN | NO_LOGIN]


def start(app=None) -> Caller:
    caller = Caller(None, app, raise_server_exceptions=False)
    assert caller.post("/auth/tour").status_code == 204
    return caller


@pytest.fixture
def visitor(demo):
    return start()


def everything(db) -> dict:
    with db.read() as t:
        return {n: t.all(f"SELECT * FROM {n}") for n in sorted(TABLES)}


def test_the_contract_names_the_same_screens():
    marked = {t for t, op in apikit.operations().items() if op.get("x-tour")}
    assert marked == OPEN and OPEN <= set(TARGETS)
    assert NO_LOGIN == {("get", "/health"), ("post", "/auth/login"), ("get", "/auth/tour"), ("post", "/auth/tour"),
                        ("get", "/auth/guest"), ("get", "/maps/{key}"), ("get", "/trial-view/{ticket}/{path}"),
                        ("post", "/agent/devices")}  # 지도 링크는 열쇠를 아는 누구나 본다. 기기 토큰은 읽을 차례만 되고 하루 한도가 있다(이슈 #607)


@pytest.mark.parametrize("method, path", CLOSED, ids=[f"{m} {p}" for m, p in CLOSED])
def test_everything_else_is_refused(world, method, path):  # noqa: F811
    world["tour"] = {"cookies": {tour.COOKIE: tour.issue()}}
    r = ask(world, "tour", method, path)
    assert (r.status_code, r.json()) == (403, REFUSED)


def test_no_write_is_open():
    assert {m for m, _ in OPEN} == {"get"}
    assert not any("download" in p or p.startswith(("/admin", "/agent", "/ops/approvals", "/ops/notifications")) for _, p in OPEN)


@pytest.mark.parametrize("path", ["/mcp", "/ops/pipeline/current", "/cases/900000003/scope/approve", "/cases/x", "/cases/900000003/"])
def test_odd_addresses(visitor, path):
    assert visitor.http.get("/api/v1" + path, follow_redirects=False).status_code in (403, 404, 405, 307)
    assert visitor.http.post("/api/v1/mcp", json={}).status_code == 403


def test_every_screen_opens_and_nothing_is_written(demo, visitor):
    with demo.tx() as t:
        t.insert("trial_run", trial_id=N + 81, setup_id=N + 2, status="pending", requested_at=demo.now())
        t.insert("concept_card", concept_id=N + 81, case_id=N + 3, title="개념")
    values = {**PATH, "org_id": N + 1}
    before = everything(demo)
    for path in tour.SCREENS:
        url = path
        for name, value in values.items():
            url = url.replace("{" + name + "}", str(value))
        r = visitor.get(url)
        assert r.status_code == 200 or (path.endswith("/method-template") and r.status_code == 404), (path, r.text)
    assert everything(demo) == before


def test_the_example_setup_says_what_one_command_gets(visitor):
    """넷 다 '직접 받음'이라 아무것도 안 해 주는 것으로 보이던 일(이슈 #399)."""
    shown = {p["candidate_id"] - N: p["layer"] for p in visitor.get(f"/setups/{N + 2}").json()["parts"]}
    assert {n: at["title"] for n, at in shown.items()} == {51: "명령 한 번으로 받음", 52: "직접 받아야 함", 53: "명령 한 번으로 받음", 54: "명령 한 번으로 받음"}
    assert "MIT" in shown[51]["why"] and "받을 파일이 정해져 있지 않은 쪽" in shown[52]["why"]
    old = visitor.get(f"/setups/{N + 1}").json()["parts"]  # 이미 고정한 판의 묶음에는 받는 스크립트가 없다
    assert {p["layer"]["title"] for p in old} == {"직접 받음"}


def test_me(visitor):
    assert visitor.get("/me").json() == {
        "user_id": N + 1, "display_name": "둘러보기", "user_role": "operator", "tour": True,
        "orgs": [{"org_id": N + 1, "org_name": "푸른마을 만들기 모임", "member_role": "admin"}]}


@pytest.fixture
def real(demo):
    """진짜 사용자의 조사와, 시연 계정으로 새로 만든 조사. 번호는 1 부터 준다."""
    with demo.tx() as t:
        engine = t.scalar("SELECT engine_version_id FROM champion WHERE kind = 'engine'")
        person, _ = users.create(t, "hana", "한나래", "user", N + 2)
        for case_id, owner in ((5, person), (6, N + 1)):
            t.insert("research_case", case_id=case_id, channel="web", owner_user_id=owner, idea_text="비밀 구상", status="shelf",
                     irreversible=False, engine_version_id=engine, created_at=demo.now())
            t.insert("scope_plan", scope_id=case_id, case_id=case_id, version_no=1, status="draft", stop_criterion="멈춤", confidence_label="inferred")
            t.insert("candidate", candidate_id=910000000 + case_id, case_id=case_id, first_scope_id=case_id, slot_id=4, cand_name="비밀 후보",
                     item_key=f"k{case_id}", origin="search", generality="general", created_at=demo.now())
            t.insert("concept_card", concept_id=910000000 + case_id, case_id=case_id, title="비밀 개념")
    return person


def test_real_material_is_never_there(demo, visitor, real):
    missing = visitor.get("/cases/987654").content
    for case_id in (5, 6):
        for path in [p for p in tour.SCREENS if "{case_id}" in p]:
            r = visitor.get(path.replace("{case_id}", str(case_id)))
            assert (r.status_code, r.content) == (404, missing), path
        for path in (f"/candidates/{910000000 + case_id}/trace", f"/concepts/{910000000 + case_id}"):
            assert visitor.get(path).status_code == 404
    listed = visitor.get("/cases").json()
    assert len(listed) == 9 and all(tour.is_example(c["case_id"]) for c in listed)
    shown = visitor.get("/cases").text + visitor.get(f"/orgs/{N + 1}/overlay").text
    assert not [word for word in ("비밀 구상", "비밀 후보", "비밀 개념") if word in shown]  # 자리 이름에도 "비밀값"이 있다
    assert visitor.get("/setups/1").status_code == visitor.get("/orgs/1/overlay").status_code == visitor.get(f"/orgs/{N + 2}/overlay").status_code == 404


def test_operator_screens_show_only_example_versions(demo, visitor):
    with demo.tx() as t:
        t.insert("engine_version", engine_version_id=77, kind="judge_model", version_label="진짜 판", status="passed", irreversible=False, created_at=demo.now())
        t.insert("ops_notification", note_id=1, engine_version_id=77, kind="failed", message="진짜 알림", created_at=demo.now())
        t.insert("ops_notification", note_id=2, engine_version_id=None, kind="failed", message="진짜 알림", created_at=demo.now())
    got = visitor.get("/ops/versions")
    assert "진짜" not in got.text and got.json()["versions"] and got.json()["deploying"] is None
    assert all(tour.is_example(v["engine_version_id"]) for v in got.json()["versions"])
    assert visitor.get("/ops/releases").json()


@pytest.mark.parametrize("mixed", ["person", "case"])
def test_an_example_org_with_real_people_closes(demo, visitor, real, mixed):
    assert visitor.get(f"/orgs/{N + 1}/overlay").status_code == 200
    with demo.tx() as t:
        if mixed == "person":
            t.insert("org_member", org_id=N + 1, user_id=real, member_role="member")
        else:
            t.run("UPDATE research_case SET org_id = %s WHERE case_id = 6", N + 1)
    assert visitor.get(f"/orgs/{N + 1}/overlay").status_code == 404 and visitor.get("/me").json()["orgs"] == []


# --- 쿠키와 켜고 끄기 ---------------------------------------------------------

def test_the_cookie(demo, visitor, monkeypatch):
    raw = visitor.http.cookies[tour.COOKIE]
    header = Caller(None).post("/auth/tour").headers["set-cookie"]
    assert all(part in header for part in ("__Host-fogmap_tour=", "HttpOnly", "Secure", "SameSite=lax", "Path=/", "Max-Age=3600"))
    text, _, sign = raw.rpartition(".")
    later = f"{int(text.split('.')[0]) + 9999}.{text.split('.')[1]}.{sign}"
    for bad in (later, text, "a.b.c", "가.나.다", "", f"{text}.{'0' * 64}"):
        assert not tour.valid(bad)
    assert tour.valid(raw)
    monkeypatch.setattr(tour.time, "time", lambda: int(text.split(".")[0]))
    assert visitor.get("/me").status_code == 401


def test_other_sites_cannot_start_it(demo):
    assert Caller(None).http.post("/api/v1/auth/tour", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403


def test_login_comes_first_and_ends_the_tour(demo, visitor):
    with demo.tx() as t:
        _, password = users.create(t, "hana", "한나래", "user", N + 2)
    assert visitor.post("/auth/login", {"login_id": "hana", "password": password}).status_code == 204
    assert tour.COOKIE not in visitor.http.cookies and visitor.get("/me").json()["display_name"] == "한나래"
    assert visitor.post("/auth/tour").status_code == 204
    assert visitor.get("/me").json()["display_name"] == "한나래" and session.COOKIE in visitor.http.cookies


def test_off_means_no_way_in(demo, visitor, monkeypatch):
    assert Caller(None).get("/auth/tour").json() == {"open": True}
    for word in ("off", "OFF", "0", "false"):
        monkeypatch.setenv("FOGMAP_TOUR", word)
        assert Caller(None).get("/auth/tour").json() == {"open": False}
        assert Caller(None).post("/auth/tour").status_code == 404
        assert visitor.get("/me").status_code == visitor.get("/cases").status_code == 401


def test_without_example_material_it_is_closed(db):
    assert Caller(None).get("/auth/tour").json() == {"open": False}
    assert Caller(None).post("/auth/tour").status_code == 404
