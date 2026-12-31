"""scripts/roll_probe.sh 계약 시험. 가짜 서버만 쓴다."""
import contextlib
import datetime
import http.server
import json
import pathlib
import signal
import socket
import subprocess
import threading
import time

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "roll_probe.sh"
USUAL = [("GET", "/"), ("GET", "/health"), ("GET", "/api/v1/health"), ("POST", "/api/v1/health")]


@contextlib.contextmanager
def server(answer=lambda method, path, nth: None, switch=2):
    """answer가 None이면 정상 응답, 숫자면 그 상태 코드, 'drop'이면 답 없이 끊음.

    nth는 그 경로를 몇 번째로 불렀는지(0부터). switch번째부터 새 판 번호로 답한다.
    """
    counts, lock = {}, threading.Lock()

    class Handler(http.server.BaseHTTPRequestHandler):
        def handle_any(self):
            key = (self.command, self.path)
            with lock:
                nth = counts[key] = counts.get(key, -1) + 1
            what = answer(self.command, self.path, nth)
            if what == "drop":
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            body = json.dumps({"version": "0.1.0" if nth < switch else "0.2.0"}).encode()
            self.send_response(what or (405 if self.command == "POST" else 200))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = handle_any

        def log_message(self, *_):
            pass

    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 128

    srv = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{srv.server_port}"
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    """실제 간격(1초)으로 세면 오래 걸린다. 0.2초로 줄여 같은 셈을 본다"""
    monkeypatch.setenv("FOGMAP_PROBE_INTERVAL", "0.2")


def probe(base, out, *args):
    done = subprocess.run(["bash", str(SCRIPT), base, str(out), *args], capture_output=True, text=True, timeout=60)
    return done, (json.loads(out.read_text()) if out.exists() and out.read_text() else None)


def by_path(result):
    return {(r["method"], r["path"]): r for r in result["paths"]}


def test_정상이면_0이고_앞뒤_판을_남긴다(tmp_path):
    # 바쁜 서버에서는 요청이 닿는 순서가 조금 바뀐다. 가운데(5번째)에서 판을 바꿔 처음과 끝이 섞이지 않게 한다
    with server(switch=5) as base:
        done, result = probe(base, tmp_path / "r.json", "2")
    assert done.returncode == 0, done.stdout + done.stderr
    assert result["failed"] == 0 and result["ok"] is True
    # 몰아 보내면 2초보다 일찍 끝난다. 느린 서버에서 길어지는 것은 괜찮다
    took = datetime.datetime.fromisoformat(result["ended_at"]) - datetime.datetime.fromisoformat(result["started_at"])
    assert took.total_seconds() >= 1.9
    assert (result["version_before"], result["version_after"]) == ("0.1.0", "0.2.0")
    rows = by_path(result)
    assert list(rows) == USUAL
    # 2초 동안 0.2초마다면 경로마다 10번
    assert [r["total"] for r in rows.values()] == [10, 10, 10, 10]
    assert rows["POST", "/api/v1/health"]["statuses"] == {"405": 10}


def test_끊김_한_번을_잡는다(tmp_path):
    with server(lambda m, p, n: "drop" if (m, p, n) == ("GET", "/", 2) else None) as base:
        done, result = probe(base, tmp_path / "r.json", "1")
    assert done.returncode == 1
    assert result["failed"] == 1
    row = by_path(result)["GET", "/"]
    assert (row["total"], row["connect_fail"], row["unexpected"]) == (5, 1, 0)


@pytest.mark.parametrize("status", [503, 200])
def test_POST가_405가_아니면_잡는다(tmp_path, status):
    with server(lambda m, p, n: status if (m, n) == ("POST", 1) else None) as base:
        done, result = probe(base, tmp_path / "r.json", "1")
    assert done.returncode == 1
    assert result["failed"] == 1
    row = by_path(result)["POST", "/api/v1/health"]
    assert (row["unexpected"], row["connect_fail"], row["statuses"][str(status)]) == (1, 0, 1)


def test_옮겨_간_주소를_따라가지_않는다(tmp_path):
    with server(lambda m, p, n: 302 if (p, n) == ("/", 0) else None) as base:
        done, result = probe(base, tmp_path / "r.json", "0.4")
    assert done.returncode == 1
    assert by_path(result)["GET", "/"]["statuses"] == {"302": 1, "200": 1}


def test_전체_0건이면_1(tmp_path):
    with server() as base:
        done, result = probe(base, tmp_path / "r.json", "0")
    assert done.returncode == 1
    assert result["total"] == 0 and result["failed"] == 0 and result["ok"] is False


def test_서버가_없으면_모두_연결_실패(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{s.getsockname()[1]}"
        done, result = probe(base, tmp_path / "r.json", "0.4")
    assert done.returncode == 1
    assert all(r["connect_fail"] == r["total"] == 2 for r in result["paths"])
    assert result["version_before"] is None


def test_늦은_응답은_적기만_하고_다음_요청을_막지_않는다(tmp_path):
    """첫 응답을 뒤의 네 요청이 닿을 때까지 붙잡아 둔다. 앞 응답을 기다렸다 보내면 네 요청이 오지 않는다."""
    others, came = threading.Semaphore(0), []

    def answer(method, path, nth):
        if (method, path) != ("GET", "/"):
            return
        if nth:
            others.release()
            return
        began = time.monotonic()
        came.append(all(others.acquire(timeout=max(0, began + 8 - time.monotonic())) for _ in range(4)))
        time.sleep(max(0, began + 1.3 - time.monotonic()))  # 1초 넘은 것으로 세어지게

    with server(answer) as base:
        done, result = probe(base, tmp_path / "r.json", "1")
    assert came == [True]
    assert done.returncode == 0, done.stdout
    row = by_path(result)["GET", "/"]
    assert row["total"] == 5 and row["over_1s"] >= 1  # 바쁜 서버에서는 다른 요청도 1초를 넘을 수 있다
    assert f"1초 넘음 {row['over_1s']}" in done.stdout


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT])
def test_신호를_받으면_멈추고_결과를_남긴다(tmp_path, sig):
    out = tmp_path / "r.json"
    seen = threading.Event()
    with server(lambda m, p, n: seen.set()) as base:
        run = subprocess.Popen(["bash", str(SCRIPT), base, str(out)], stdout=subprocess.PIPE, text=True)
        assert seen.wait(30)  # 재기 시작한 뒤에 신호를 보낸다
        run.send_signal(sig)
        run.communicate(timeout=20)
    assert run.returncode == 0
    assert json.loads(out.read_text())["total"] >= 4


def test_더_볼_경로를_받는다(tmp_path):
    with server(lambda m, p, n: 500 if p == "/api/v1/judge/check" else None) as base:
        done, result = probe(base, tmp_path / "r.json", "0.2", "/api/v1/judge/check")
    assert done.returncode == 1
    assert by_path(result)["GET", "/api/v1/judge/check"]["unexpected"] == 1


@pytest.mark.parametrize("args", [
    [], ["http://127.0.0.1:1"], ["127.0.0.1:1", "{out}", "1"], ["http://u:p@127.0.0.1:1", "{out}", "1"],
    ["http://127.0.0.1:1", "{out}", "한참"], ["http://127.0.0.1:1", "{out}", "-1"],
    ["http://127.0.0.1:1", "{out}", "nan"], ["http://127.0.0.1:1", "{out}/없는/r.json", "1"],
])
def test_잘못_부르면_2(tmp_path, args):
    args = [a.replace("{out}", str(tmp_path / "r.json")) for a in args]
    assert subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, timeout=30).returncode == 2
