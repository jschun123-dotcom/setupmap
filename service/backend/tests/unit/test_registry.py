"""등록 자리에서 하나라도 빠지면 실패한다 (tasks.md I-02).

기대 목록은 tasks.md I-02 의 표에서 옮겼다. 화면은 frontend/src/routes.test.tsx 가 본다. 뒤 이슈가 파일을 더하고 등록을 잊는 것도 잡는다.
"""
import os
import re
import signal
import subprocess
import sys
import threading
import time
from importlib import import_module
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

import fogmap_web
from fogmap_web.auth.policy import Principal, authenticate
from fogmap_web.main import create_app
from fogmap_web.worker import __main__ as worker

SRC = Path(fogmap_web.__file__).parent

ROUTERS = set("""approvals auth agent cases concepts engine_report env extra flow gates health method ops ops_more
orgs overlay pipeline proof proposals questions recrawl retention samples selection settings setups shelf tokens
trials users""".split())
LOOPS = {"research_loop", "extra_loop", "trial_runner", "judge_watch", "promote_watch", "retention"}


def files_with(folder: str, pattern: str) -> set[str]:
    return {p.stem for p in (SRC / folder).glob("*.py") if re.search(pattern, p.read_text(encoding="utf-8"), re.M)}


# ── API 라우터

def test_every_router_answers_under_api_v1(monkeypatch):
    names = ROUTERS | files_with("api", r"^router\s*=")
    for name in names:
        router = import_module(f"fogmap_web.api.{name}").router
        monkeypatch.setattr(router, "routes", list(router.routes))
        router.add_api_route(f"/__probe/{name}", lambda: "ok")
    app = create_app()
    with TestClient(app) as c:
        # 401 = 등록됐고 로그인 없이는 막힘. 404 면 등록이 빠진 것
        assert {n: c.get(f"/api/v1/__probe/{n}").status_code for n in names} == dict.fromkeys(names, 401)
        app.dependency_overrides[authenticate] = lambda: Principal("session", 1)
        assert {n: c.get(f"/api/v1/__probe/{n}").status_code for n in names} == dict.fromkeys(names, 200)


@pytest.mark.parametrize("first", ["fogmap_web.auth.policy", "fogmap_web.api.errors", "fogmap_web.worker.__main__"])
def test_modules_import_in_any_order(first):
    """모듈이 api/errors.py 나 policy 를 먼저 불러도 서로 물리지 않는다."""
    subprocess.run([sys.executable, "-c", f"import {first}, fogmap_web.main"], check=True)


# ── 저절로 꽂히는 자리 (main.py)

def fake_module(monkeypatch, name, **attrs):
    module = ModuleType(name)
    module.__dict__.update(attrs)
    module.__spec__ = SimpleNamespace(name=name)
    monkeypatch.setitem(sys.modules, name, module)


def test_startup_hook_runs_before_first_request_and_can_refuse(monkeypatch):
    calls = []
    fake_module(monkeypatch, "fogmap_web.db", __path__=[])
    fake_module(monkeypatch, "fogmap_web.db.startup", on_startup=lambda: calls.append(1))
    with TestClient(create_app()):
        assert calls == [1]

    def refuse():
        raise RuntimeError("DB 없음")

    fake_module(monkeypatch, "fogmap_web.db.startup", on_startup=refuse)
    with pytest.raises(RuntimeError, match="DB 없음"), TestClient(create_app()):
        pass


def test_startup_file_without_promised_name_fails_loudly(monkeypatch):
    fake_module(monkeypatch, "fogmap_web.db", __path__=[])
    fake_module(monkeypatch, "fogmap_web.db.startup")
    with pytest.raises(AttributeError):
        create_app()


def test_mcp_is_guarded_and_gets_principal(monkeypatch):
    def http_app():
        async def who(request):
            return JSONResponse({"user_id": request.state.principal.user_id})
        return Starlette(routes=[Route("/api/v1/mcp", who, methods=["GET", "POST"])])

    fake_module(monkeypatch, "fogmap_web.mcp", __path__=[])
    fake_module(monkeypatch, "fogmap_web.mcp.server", http_app=http_app)
    app = create_app()
    with TestClient(app) as c:
        r = c.post("/api/v1/mcp")
        assert (r.status_code, r.json()["code"]) == (401, "unauthenticated")
        app.dependency_overrides[authenticate] = lambda: Principal("agent", 7)
        assert c.post("/api/v1/mcp").json() == {"user_id": 7}


def test_real_mcp_library_fits_the_slot(monkeypatch):
    from mcp.server import MCPServer

    server = MCPServer("probe")
    fake_module(monkeypatch, "fogmap_web.mcp", __path__=[])
    fake_module(monkeypatch, "fogmap_web.mcp.server", http_app=lambda: server.streamable_http_app(
        streamable_http_path="/api/v1/mcp", json_response=True, stateless_http=True))
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: Principal("agent", 7)
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        r = c.post("/api/v1/mcp", json=hello, headers={"accept": "application/json, text/event-stream"})
    assert r.status_code == 200, r.text
    assert r.json()["result"]["serverInfo"]["name"] == "probe"


# ── 작업 루프

def test_every_loop_registered():
    registered = {m.__name__.rpartition(".")[2] for m in worker.LOOPS}
    assert registered == LOOPS | files_with("worker", r"^def run_once\(")
    assert len(worker.LOOPS) == len(registered)


def loop(name, run_once):
    return SimpleNamespace(__name__=name, run_once=run_once, IDLE_SECONDS=0.01)


def test_slow_or_broken_loop_does_not_block_others(monkeypatch, tmp_path):
    monkeypatch.setattr(worker, "ERROR_WAIT_SECONDS", 0.01)
    monkeypatch.setattr(worker, "BEAT_SECONDS", 0.01)
    stop, release = threading.Event(), threading.Event()
    counts = {"slow": 0, "broken": 0, "quick": 0}

    def slow():
        counts["slow"] += 1
        release.wait(5)
        return True

    def broken():
        counts["broken"] += 1
        raise ValueError("일부러")

    def quick():
        counts["quick"] += 1
        return False

    beat, result = tmp_path / "beat", []
    t = threading.Thread(target=lambda: result.append(worker.run(
        stop, str(beat), [loop("slow", slow), loop("broken", broken), loop("quick", quick)], grace=5)), daemon=True)
    t.start()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not (min(counts.values()) and counts["quick"] > 3
                                               and counts["broken"] > 3 and beat.exists()):
        time.sleep(0.01)
    stop.set()
    release.set()
    t.join(5)
    assert result == [True]
    assert counts["slow"] == 1  # 멈춤 신호 뒤에는 할 일이 있어도 새로 잡지 않음
    assert counts["quick"] > 3 and counts["broken"] > 3
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", beat.read_text())


@pytest.fixture
def fresh_stop(monkeypatch):
    """main() 이 바꾸는 신호 처리기와 STOP 을 시험 뒤에 되돌린다."""
    old = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    stop = threading.Event()
    monkeypatch.setattr(worker, "STOP", stop)
    yield stop
    for s, handler in old.items():
        signal.signal(s, handler)


def test_main_runs_every_loop_and_stops_soon_after_signal(monkeypatch, fresh_stop):
    ran, sent = set(), []

    def send():
        sent.append(time.monotonic())
        signal.raise_signal(signal.SIGTERM)

    def run_once(name):
        ran.add(name)
        return False

    for name in LOOPS:
        monkeypatch.setattr(import_module(f"fogmap_web.worker.{name}"), "run_once", lambda name=name: run_once(name))
    # 주 스레드가 기다리는 중에 신호가 오게 조금 뒤에 보낸다. give_up 은 신호를 놓쳐도 시험이 끝나게
    timers = [threading.Timer(0.3, send), threading.Timer(5, fresh_stop.set)]
    for t in timers:
        t.start()
    code = worker.main()
    ended = time.monotonic()
    timers[1].cancel()
    assert ran == LOOPS
    assert code == 0 and ended - sent[0] < 2


def test_signal_handler_only_marks(monkeypatch, fresh_stop):
    """처리기 안에서 STOP 을 켜면 잠금이 물릴 수 있다. 표시만 하고, 켜는 것은 run 이 한다."""
    seen = []

    def fake_run(stop, beat_path, stop_asked):
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.raise_signal(sig)
        seen.append((stop.is_set(), stop_asked()))
        return True

    monkeypatch.setattr(worker, "run", fake_run)
    assert worker.main() == 0
    assert seen == [(False, True)]


@pytest.mark.skipif(sys.platform == "win32", reason="윈도는 SIGTERM 이 바로 강제 종료다. 서비스는 리눅스에서 돈다")
def test_worker_process_stops_on_sigterm(tmp_path):
    beat = tmp_path / "beat"
    p = subprocess.Popen([sys.executable, "-m", "fogmap_web.worker"],
                         env={**os.environ, "FOGMAP_WORKER_BEAT_PATH": str(beat)})
    try:
        deadline = time.monotonic() + 15
        while not beat.exists() and p.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert beat.exists()
        p.send_signal(signal.SIGTERM)
        assert p.wait(5) == 0
    finally:
        p.kill()


def test_demo_cases_are_left_as_they_are(demo):
    """시연 자료의 "조사 중" 조사 건을 실제로 조사하면 그 화면의 예시가 사라진다."""
    from fogmap_web.worker import research_loop

    with demo.read() as t:
        assert t.scalar("SELECT COUNT(*) FROM research_case WHERE status = 'researching'") == 1
    assert research_loop.run_once() is False
