"""도메인을 부르는 도구가 우리 이름을 밝히는지. 도메인 앞의 Cloudflare 가 파이썬 기본 이름을 403 으로 막아 0.1.4 배포가 멈췄다."""
import http.server
import json
import os
import subprocess
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def guarded():
    """이름이 없거나 파이썬 기본 이름이면 403 을 주는 서버"""
    class Guard(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            agent = self.headers.get("User-Agent") or ""
            ok = agent and not agent.startswith("Python-urllib")
            body = json.dumps({"version": "1.2.3"}).encode()
            self.send_response(200 if ok else 403)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            ok = not (self.headers.get("User-Agent") or "Python-urllib").startswith("Python-urllib")
            self.send_response(405 if ok else 403)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Guard)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_deploy_check_is_not_blocked(guarded):
    done = subprocess.run(["bash", "-c", '. scripts/kube_lib.sh; BASE=$1; fetch "$BASE/health"; web_open && echo open', "_", guarded],
                          cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert done.stdout.split("\n")[:2] == ["200 1.2.3", "open"], done.stdout + done.stderr


def test_probe_is_not_blocked(guarded, tmp_path):
    out = tmp_path / "probe.json"
    # 윈도의 역슬래시 주소를 WSL 의 bash 에 주면 지워져서 service/ 안에 이상한 이름의 파일이 생긴다
    where = os.path.relpath(out, ROOT).replace(os.sep, "/")
    done = subprocess.run(["bash", "scripts/roll_probe.sh", guarded, where, "1"],
                          cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert out.exists()
