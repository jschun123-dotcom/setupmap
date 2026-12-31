"""건강 응답과, 그 밖에는 로그인 없이 아무것도 열리지 않는 것 (contracts/ui-routes.md, FR-001)."""
import threading

import anyio
import anyio.to_thread
import httpx
import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from pydantic import BaseModel

from fogmap_web import settings
from fogmap_web.api import cases
from fogmap_web.api.errors import GateBlock, GateBlocked, Invalid, NextAction, NotFound
from fogmap_web.auth.policy import Principal, authenticate, require
from fogmap_web.db import connection
from fogmap_web.main import create_app

HEALTH_PATHS = ["/health", "/api/health", "/api/v1/health"]


class Login(BaseModel):
    login_id: str
    password: str


@pytest.fixture(autouse=True)
def before_the_db(monkeypatch):
    """DB 를 붙이기 전의 판을 본다. .env 나 앞 시험이 넣은 접속값이 있어도 같다."""
    for name in ("HOST", "PORT", "USER", "PASSWORD", "NAME", "SQLITE"):
        monkeypatch.delenv(f"FOGMAP_DB_{name}", raising=False)


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def probe(monkeypatch):
    """cases 라우터에 시험용 조작을 잠깐 얹는다."""
    monkeypatch.setattr(cases.router, "routes", list(cases.router.routes))
    return cases.router


@pytest.mark.parametrize("path", HEALTH_PATHS)
def test_health_same_short_answer(client, monkeypatch, path):
    monkeypatch.setenv("FOGMAP_VERSION", "1.2.3")
    monkeypatch.setenv("FOGMAP_COMMIT", "abc1234")
    r = client.get(path)
    assert (r.status_code, r.json()) == (200, {"status": "ok", "version": "1.2.3", "commit": "abc1234"})


def test_health_answers_while_every_request_thread_is_taken(probe):
    """로그인 같은 요청이 몰려 스레드가 다 차도 파드 준비 확인에는 답한다."""
    go, taken = threading.Event(), threading.Semaphore(0)

    def hold():
        taken.release()
        go.wait(20)

    probe.add_api_route("/__hold", hold)
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: Principal("session", 1)

    async def run():
        limiter = anyio.to_thread.current_default_thread_limiter()
        limiter.total_tokens = 2
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t") as c, anyio.create_task_group() as g:
            try:
                for _ in range(2):
                    g.start_soon(c.get, "/api/v1/__hold")
                while limiter.borrowed_tokens < 2 or taken._value < 2:
                    await anyio.sleep(0.01)
                with anyio.fail_after(5):
                    return [(await c.get(p)).status_code for p in HEALTH_PATHS]
            finally:
                go.set()

    assert anyio.run(run) == [200, 200, 200]


def test_health_before_the_tables_exist(client, monkeypatch, tmp_path):
    """DB 는 붙었지만 표가 아직 없으면 500 이 아니라 503 down."""
    monkeypatch.setenv("FOGMAP_DB_SQLITE", str(tmp_path / "empty.sqlite"))
    connection.use(None)
    try:
        r = client.get("/api/v1/health")
    finally:
        connection.use(None)
    assert (r.status_code, r.json()["status"], r.json()["db"]) == (503, "down", "down")


@pytest.mark.parametrize("secret", ["", " \n"])
def test_blank_session_secret_stops_the_start(monkeypatch, tmp_path, secret):
    """DB 를 쓰는 판에서만. 아무도 로그인할 수 없는 채로 뜨지 않는다."""
    monkeypatch.setenv("FOGMAP_SESSION_SECRET", secret)
    with TestClient(create_app()):  # DB 를 붙이기 전에는 뜬다
        pass
    monkeypatch.setenv("FOGMAP_DB_SQLITE", str(tmp_path / "x.sqlite"))
    with pytest.raises(RuntimeError, match="FOGMAP_SESSION_SECRET"), TestClient(create_app()):
        pass


@pytest.mark.parametrize("path", HEALTH_PATHS)
def test_health_post_is_405(client, path):
    r = client.post(path)
    assert r.status_code == 405
    assert r.json()["code"] == "method_not_allowed"
    assert "GET" in r.headers["allow"]


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json", "/api/v1/none", "/"])
def test_nothing_else_is_open(client, path):
    r = client.get(path)
    assert r.status_code == 404
    assert r.json() == {"code": "not_found", "message": "찾을 수 없습니다."}


def test_unknown_caller_is_401_and_handler_not_run(probe):
    ran = []
    probe.add_api_route("/__probe", lambda: ran.append(1), methods=["GET", "POST"])
    with TestClient(create_app()) as c:
        for r in (c.get("/api/v1/__probe"), c.post("/api/v1/__probe")):
            assert (r.status_code, r.json()["code"]) == (401, "unauthenticated")
    assert ran == []


@pytest.mark.parametrize("who, status", [
    (Principal("session", 1, "operator"), 200),
    (Principal("session", 1, "user"), 403),
    (Principal("ci", 1, "operator"), 403),
    (None, 401),
])
def test_require_kind_and_role(probe, who, status):
    probe.add_api_route("/__probe", lambda: "ok", dependencies=[Depends(require("session", role="operator"))])
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: who
    with TestClient(app) as c:
        assert c.get("/api/v1/__probe").status_code == status


def test_error_shapes(probe):
    block = GateBlock(gate_id="G1", message="범위안을 확인해 주세요.", release_subject="의뢰한 사람",
                      next_actions=[NextAction(action="범위안 보기", kind="self")])

    def gate():
        raise GateBlocked(block)

    def missing():
        raise NotFound()

    def login(body: Login):
        return "ok"

    def bad():
        raise Invalid({"body.title": "too_long"})

    probe.add_api_route("/__gate", gate)
    probe.add_api_route("/__bad", bad)
    probe.add_api_route("/__missing", missing)
    probe.add_api_route("/__login", login, methods=["POST"])
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: Principal("session", 1)
    with TestClient(app) as c:
        r = c.get("/api/v1/__gate")
        assert (r.status_code, r.json()) == (409, {
            "gate_id": "G1", "message": "범위안을 확인해 주세요.", "release_subject": "의뢰한 사람",
            "next_actions": [{"action": "범위안 보기", "kind": "self"}]})
        # 남의 자원·없는 자원·없는 주소가 같은 응답
        assert c.get("/api/v1/__missing").json() == c.get("/api/v1/none").json()
        r = c.post("/api/v1/__login", json={"password": "very-secret"})
        assert r.status_code == 422
        assert r.json()["fields"] == [{"field": "body.login_id", "reason": "missing"}]
        assert "very-secret" not in r.text
        # 조작이 직접 던져도 같은 모양
        r = c.get("/api/v1/__bad")
        assert (r.status_code, r.json()) == (422, {"code": "invalid", "message": "입력을 확인해 주세요.",
                                                   "fields": [{"field": "body.title", "reason": "too_long"}]})


def test_settings_hide_secrets_and_ignore_blank():
    s = settings.load({"FOGMAP_DB_PASSWORD": "pw-x", "FOGMAP_JUDGE_TOKEN": "tok-x", "FOGMAP_LLM_API_KEY": "key-x", "FOGMAP_OLLAMA_KEY": "camp-x",
                       "FOGMAP_SESSION_SECRET": "sess-x", "FOGMAP_DB_PORT": "", "FOGMAP_DB_NAME": "db"})
    assert (s.db_password, s.db_port, s.db_name) == ("pw-x", 3306, "db")
    assert not any(v in repr(s) for v in ("pw-x", "tok-x", "key-x", "camp-x", "sess-x"))


def test_settings_keep_secret_spaces_and_trim_the_rest():
    secrets = ["DB_PASSWORD", "SESSION_SECRET", "JUDGE_TOKEN", "LLM_API_KEY", "OLLAMA_KEY"]
    s = settings.load({**{f"FOGMAP_{n}": f" {n} \n" for n in secrets},
                       "FOGMAP_DB_HOST": " db ", "FOGMAP_DB_PORT": " 3307 "})
    assert [getattr(s, n.lower()) for n in secrets] == [f" {n} \n" for n in secrets]
    assert (s.db_host, s.db_port) == ("db", 3307)
