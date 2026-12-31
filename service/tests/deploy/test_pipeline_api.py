"""scripts/pipeline_api.py 계약 시험. 가짜 서버만 쓴다."""
import contextlib
import http.server
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import threading

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "pipeline_api.py"
TOKEN = "fake-ci-token-for-test"
spec = importlib.util.spec_from_file_location("pipeline_api", SCRIPT)
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


@contextlib.contextmanager
def server(*answers):
    """answers 를 차례로 답한다: (상태, 본문) 또는 (상태, 본문, 옮길 주소). 마지막 것은 되풀이"""
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def any(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))  # 다 읽지 않고 끊으면 윈도에서 연결이 가끔 깨짐
            status, body, *to = answers[min(len(seen), len(answers) - 1)]
            seen.append((self.command, self.path, self.headers.get("Authorization")))
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            if to:
                self.send_header("Location", to[0])
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = any

        def log_message(self, *_):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{srv.server_port}", seen
    finally:
        srv.shutdown()
        srv.server_close()


def run(base, token=TOKEN):
    env = {**os.environ, "FOGMAP_BASE_URL": base, "FOGMAP_CI_TOKEN": token}
    r = subprocess.run([sys.executable, str(SCRIPT), "current"], env=env, capture_output=True, timeout=60)
    text = (r.stdout + r.stderr).decode("utf-8")
    assert TOKEN not in text
    return r.returncode, text


def test_current_reads_once_and_says_which():
    with server((200, {"version_id": None, "version_label": None})) as (base, seen):
        code, text = run(base)
    assert code == 0 and "없음" in text
    assert seen == [("GET", "/api/v1/ops/pipeline/current", f"Bearer {TOKEN}")]


@pytest.mark.parametrize("token", ["", "  "])
def test_no_token_fails_without_calling(token):
    with server((200, {})) as (base, seen):
        code, text = run(base, token)
    assert code == 1 and "토큰 없음" in text and seen == []


@pytest.mark.parametrize("status", [401, 403, 404, 500])
def test_refusal_fails_and_hides_body(status):
    with server((status, {"message": f"본문에 {TOKEN}"})) as (base, _):
        code, text = run(base)
    assert code == 1 and str(status) in text


def test_front_door_blocks_python_but_not_us():
    """도메인 앞단처럼 Python-urllib 만 막는 서버: 우리 이름으로는 지나감"""
    class Front(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            agents.append(self.headers.get("User-Agent") or "")
            blocked = agents[-1].startswith("Python-urllib")
            data = b"error code: 1010" if blocked else b"{}"
            self.send_response(403 if blocked else 200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass
    agents, srv = [], http.server.ThreadingHTTPServer(("127.0.0.1", 0), Front)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert run(f"http://127.0.0.1:{srv.server_port}")[0] == 0 and agents == ["fogmap-ci/1.0"]
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.mark.parametrize("body, want", [
    ({"code": "forbidden", "message": f"권한이 없습니다. {TOKEN}"}, "앱이 거절함"),
    (b"error code: 1010", "앞단이 막음, 오류 번호 1010"),
    (f"<html><title>Access denied</title>error code: 1020 {TOKEN}</html>".encode(), "앞단이 막음, 오류 번호 1020"),
    # 꼴만으로는 알 수 없는 것: 앞단의 JSON, 앱의 빈 본문, 표식 없는 HTML, 앱의 꼴과 비슷하지만 다른 것
    ({"success": False, "errors": [{"code": 1010, "message": "x"}]}, "누가 거절했는지 모름"),
    ({"code": 1010, "message": "x"}, "누가 거절했는지 모름"),
    ({"message": "x"}, "누가 거절했는지 모름"),
    (b"[]", "누가 거절했는지 모름"),
    (b"", "누가 거절했는지 모름"),
    (f"<html>Access denied {TOKEN}</html>".encode(), "누가 거절했는지 모름"),
])
def test_403_names_the_refuser_only_when_known(body, want):
    with server((403, body)) as (base, _):
        code, text = run(base)
    said = [w for w in ("앱이 거절함", "앞단이 막음", "누가 거절했는지 모름") if w in text]
    assert code == 1 and "403" in text and want in text and len(said) == 1 and "Access denied" not in text


@pytest.mark.parametrize("body, shown", [
    ({"code": "conflict", "message": "릴리스 기록에 빈 칸이 있습니다: seed"}, True), (b"<html>secret</html>", False), (b"", False)])
def test_409_tells_the_apps_reason(body, shown):
    with server((409, body)) as (base, _):
        code, text = run(base)
    assert code == 1 and "409" in text and ("빈 칸이 있습니다: seed" in text) == shown and "secret" not in text


def test_the_apps_own_refusal_has_the_known_shape():
    """앱이 오류 꼴을 바꾸면 여기서 드러남"""
    source = (SCRIPT.parents[1] / "backend/src/fogmap_web/api/errors.py").read_text(encoding="utf-8")
    assert 'body = {"code": exc.code, "message": exc.message}' in source
    assert api.is_ours({"code": "forbidden", "message": "권한이 없습니다."})


def test_token_is_not_carried_to_another_address():
    with server((200, {})) as (other, went), server((302, {}, other + "/x")) as (base, _):
        assert run(base)[0] == 1
    assert went == []


def test_retries_only_when_asked_and_only_for_lost_answers():
    env = {"FOGMAP_CI_TOKEN": TOKEN}
    waits = []
    with server((503, {}), (200, {"ok": 1})) as (base, seen):
        client = api.Api({**env, "FOGMAP_BASE_URL": base}, waits.append)
        assert client.call("POST", "/x", {}, retries=2) == {"ok": 1}
    assert len(seen) == 2 and len(waits) == 1
    with server((409, {})) as (base, seen):
        with pytest.raises(api.ApiError) as e:
            api.Api({**env, "FOGMAP_BASE_URL": base}, waits.append).call("POST", "/x", {}, retries=2)
    assert e.value.status == 409 and len(seen) == 1


def test_a_called_pipeline_cannot_send_the_token_elsewhere():
    """부를 때 넘긴 변수는 프로젝트 변수보다 앞선다. 부르는 열쇠만 가진 사람이 CI 토큰을 빼 가지 못하게 주소를 고정한다."""
    env = {"FOGMAP_CI_TOKEN": "t", "FOGMAP_BASE_URL": "https://evil.example"}
    assert api.Api({**env, "CI_PIPELINE_SOURCE": "trigger"}).root == api.BASE + "/api/v1"
    assert api.Api(env).root == "https://evil.example/api/v1"
