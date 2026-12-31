"""scripts/judge_drill.py 의 명령 시험. 가짜 kubectl 과 가짜 도메인만 쓴다. 견주는 규칙은 backend/tests/integration/test_judge_drill.py"""
import http.server
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import threading
import time

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "judge_drill.py"

# snapshot 은 부를 때마다 states 를 하나씩 넘기고 마지막 것을 되풀이한다. probe 는 표준 입력이 닫힐 때까지 기다린다
KUBECTL = r'''#!/usr/bin/env python3
import json, os, pathlib, sys
home = pathlib.Path(os.environ["FAKE_HOME"])
args = sys.argv[1:]
with open(home / "calls", "a", encoding="utf-8") as f:
    f.write(" ".join(a if "\n" not in a else "<code>" for a in args) + "\n")
if args[-1] == "probe":
    sys.stdin.read()
    print(json.dumps({"total": 9, "failed": 0, "failed_after_first_ok": 0, "first_ok_at": "t", "versions": [["t", "0.1.0"]]}))
elif args[-1] == "snapshot":
    states = json.loads((home / "states").read_text(encoding="utf-8"))
    at = home / "at"
    n = int(at.read_text()) if at.exists() else 0
    at.write_text(str(n + 1))
    state = states[min(n, len(states) - 1)]
    if state is None:
        sys.exit("닿지 않음")
    print(json.dumps(state))
elif args[-1] == "access":
    print((home / "access").read_text())
elif "get" in args:
    print((home / "deploy").read_text(encoding="utf-8"))
else:
    sys.exit(9)
'''


def version(number, label, **change):
    release = {"image_tag": f"my-namespace/fogmap-judge:{label}", "model_version": "m1", "change_kind": "code", "data_hash": "d" * 64,
               "devset_sha": "v", "mlflow_run_id": "r1", "deployed": True}
    gate = {"model_sha256": "s", "miss10": 0.05, "miss10_lo": 0.02, "miss10_hi": 0.09, "p95_ms": 40, "memory_mb": 300, "image_mb": 500,
            "reasons": []}
    return {"engine_version_id": number, "version_label": f"judge@{label}", "status": "promoted", "base_version_id": 1, "release": release,
            "gate": gate, "alias": "1", "actions": [], "notes": [], "calls": {"attempts": 0, "attempt_failures": 0, "request_failures": 0},
            **change}


def state(champion, latest=None, lock="free", finished="t1"):
    label = champion["version_label"].removeprefix("judge@")
    return {"at": "now", "champion": champion, "latest": latest or champion, "lock": {"state": lock, "last_finished_at": finished},
            "mlflow": {"alias": "1", "runs": ["r1"]}, "health": {"version": label, "model_version": "m1"}}


OLD, NEW = version(1, "0.1.0"), version(2, "0.2.0")


def test_evidence_shows_each_part():
    """부분마다의 값(결정 098, 100). 재지 않은 판이면 줄이 없음"""
    row = {"part": "domain", "name": "bio", "state": "warn", "questions": 101, "groups": 69, "recall": 0.399, "lo": 0.34, "hi": 0.461,
           "champion_recall": 0.445, "diff": {"mean": -0.046, "lo": -0.12, "hi": 0.03}}
    first = {**row, "name": "task", "state": "not_applicable", "champion_recall": None, "diff": None}
    spec = importlib.util.spec_from_file_location("judge_drill", SCRIPT)
    drill = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(drill)
    lines = drill.part_lines({"interval": 0.994, "rank200_p95_ms": 549.0, "rows": [row, first]})
    assert "| bio | 101 | 39.9 (34.0~46.1) | 44.5 | -4.6 (-12.0~+3.0) | 경고 |" in lines and "549.0" in lines[1] and "99.4%" in lines[3]
    one = {"questions": 466, "recall": 0.423, "champion_recall": 0.432, "diff": {"mean": -0.009, "lo": -0.034, "hi": 0.017}}
    lines_u = drill.part_lines({"interval": 0.994, "rank200_p95_ms": 549.0, "rows": [row], "unseen": {**one, "questions": 1909, "domains": {"space": one}, "kinds": {"tools_and_methods": one}}})
    assert "| tools_and_methods | 466 | 42.3 | 43.2 | -0.9 (-3.4~+1.7) |" in lines_u
    assert "| space | 466 | 42.3 | 43.2 | -0.9 (-3.4~+1.7) |" in lines_u and any(x.startswith("| 모두(합격을 정함) | 1909 |") for x in lines_u)
    assert "| task | 101 | 39.9 (34.0~46.1) | 없음 | 없음 | 해당 없음 |" in lines and drill.part_lines(None) == []


CHECK = json.dumps({"order": [2, 0, 1, 4, 3], "version": "0.2.0", "model_version": "m1", "data_hash": "d" * 64}).encode()


@pytest.fixture
def server(tmp_path):
    (tmp_path / "bin").mkdir()
    fake = tmp_path / "bin" / "kubectl"
    fake.write_text(KUBECTL, encoding="utf-8")
    fake.chmod(0o755)

    answers = {"check": lambda auth: (200, CHECK) if auth == "Bearer test-only" else (401, b"{}")}

    class Web(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body, code = b'{"version": "1"}', 200
            if self.path == "/api/v1/judge/check":
                code, body = answers["check"](self.headers.get("Authorization"))
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            self.send_response(405)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web)
    threading.Thread(target=web.serve_forever, daemon=True).start()

    def put(states, image="0.1.0"):
        (tmp_path / "states").write_text(json.dumps(states), encoding="utf-8")
        (tmp_path / "at").unlink(missing_ok=True)
        (tmp_path / "deploy").write_text(json.dumps({"spec": {"template": {"spec": {"containers": [
            {"image": f"my-namespace/fogmap-judge:{image}", "env": [{"name": "DATA_VERSION", "value": "dddddddd"}]}]}}}}), encoding="utf-8")

    def run(*args):
        env = {**os.environ, "FAKE_HOME": str(tmp_path), "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
               "FOGMAP_BASE_URL": f"http://127.0.0.1:{web.server_port}", "PYTHONUTF8": "1", "FOGMAP_CI_TOKEN": "test-only", **run.env}
        return subprocess.run([sys.executable, str(SCRIPT), *args], env=env, capture_output=True, text=True, encoding="utf-8", timeout=90)
    run.put, run.home, run.out, run.env, run.answers, run.url = put, tmp_path, tmp_path / "R2", {}, answers, f"http://127.0.0.1:{web.server_port}"
    yield run
    web.shutdown()


posix = pytest.mark.skipif(sys.platform == "win32", reason="가짜 kubectl 과 종료 신호를 쓰는 시험. 서버(맥)와 CI(리눅스)에서 돈다")


@posix
def test_release_from_start_to_evidence(server):
    server.put([state(OLD)])
    assert server("start", "R2", str(server.out)).returncode == 0
    assert server("start", "R2", str(server.out)).returncode == 2  # 앞의 기록을 덮어쓰지 않음
    done = state(NEW, finished="t2")
    # 시작 → 한 번 못 읽음 → 배포 중 → 끝
    server.put([state(OLD), None, state(NEW, lock="held"), done], image="0.2.0")
    got = server("watch", "R2", str(server.out))
    assert got.returncode == 0, got.stdout + got.stderr
    text = (server.out / "evidence.md").read_text(encoding="utf-8")
    assert "모두 맞음" in text and "| POST /api/v1/health |" in text and "| 판정(worker 안에서 judge_client) | 9 | 0 |" in text
    assert json.loads((server.out / "web_probe.json").read_text(encoding="utf-8"))["ok"] is True
    http_probe = (server.out / "http_probe.json").read_text(encoding="utf-8")
    assert json.loads(http_probe)["statuses"].keys() == {"200"} and "| GET /api/v1/judge/check (토큰) |" in text
    assert not any("test-only" in x for x in (text, http_probe, got.stdout, got.stderr))  # 토큰은 어디에도 남지 않음
    # 읽기만 한다
    calls = (server.home / "calls").read_text(encoding="utf-8").splitlines()
    assert {c.split()[2] for c in calls} == {"exec", "get"} and all(c.startswith("-n my-namespace ") for c in calls)


@posix
def test_watch_needs_the_token(server):
    server.put([state(OLD)])
    server("start", "R2", str(server.out))
    server.env["FOGMAP_CI_TOKEN"] = ""
    got = server("watch", "R2", str(server.out))
    assert got.returncode == 2 and "FOGMAP_CI_TOKEN" in got.stderr and not (server.out / "after.json").exists()


@posix
def test_watch_without_a_token_counts_the_rest_but_does_not_pass(server):
    """토큰이 없어도 화면과 API, worker 안의 판정에서 끊긴 수는 남는다. 재지 않은 주소는 통과로 적지 않는다"""
    server.put([state(OLD)])
    server("start", "R2", str(server.out))
    server.env["FOGMAP_CI_TOKEN"] = ""
    server.put([state(OLD), state(NEW, lock="held"), state(NEW, finished="t2")], image="0.2.0")
    got = server("watch", "R2", str(server.out), "--no-token")
    text = (server.out / "evidence.md").read_text(encoding="utf-8")
    assert got.returncode == 1 and "다른 것 1개" in text and not (server.out / "http_probe.json").exists()
    assert "| 판정 확인 주소(HTTP) 실패 | 0 | 재지 않음 | **아니오** |" in text
    assert "| 화면·API 요청 실패 | 0 | 0 | 예 |" in text and "| 판정 요청(worker 안, 보조) 실패 | 0 | 0 | 예 |" in text
    assert "| POST /api/v1/health |" in text and "| 판정(worker 안에서 judge_client) | 9 | 0 |" in text


def test_http_probe_sees_what_an_inner_call_cannot(server):
    """라우팅, 인증, 응답 꼴이 잘못되면 모두 실패로 셈"""
    spec = importlib.util.spec_from_file_location("judge_drill", SCRIPT)
    drill = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(drill)

    def ask(token="test-only"):
        p = drill.HttpProbe(drill.Api({"FOGMAP_CI_TOKEN": token, "FOGMAP_BASE_URL": server.url}), every=0.01)
        p.start()
        time.sleep(0.3)
        return p.finish()
    good = ask()
    assert good["total"] > 1 and good["failed"] == 0 and good["versions"][0][1:] == ["0.2.0", "m1", "d" * 64] and set(good["statuses"]) == {"200"}
    assert set(ask("wrong")["statuses"]) == {"401"}
    for code, body, want in ((404, b"{}", "404"), (503, b"{}", "503"), (200, b"<html>", "연결 실패"), *((200, b'{"order": %s, "version": %s, "model_version": "m", "data_hash": "d"}' % x, "200인데 꼴이 다름") for x in (
                                (b"[0, 0, 1, 2, 3]", b'"1"'), (b'[0, "1", 2, 3, 4]', b'"1"'), (b"[0, null, 2, 3, 4]", b'"1"'), (b"7", b'"1"'), (b"[0, 1, 2, 3, 4]", b"[1]")))):
        server.answers["check"] = lambda auth, got=(code, body): got
        bad = ask()
        assert bad["failed"] == bad["total"] > 0 and bad["first_ok_at"] is None and set(bad["statuses"]) == {want} and bad["completed"]


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_http_probe_keeps_counting_or_says_it_stopped(server):
    """재는 쪽에서 난 오류도 실패로 세고 이어 감. 그래도 스레드가 죽었으면 끝까지 잰 것이 아님"""
    spec = importlib.util.spec_from_file_location("judge_drill", SCRIPT)
    drill = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(drill)

    class Broken:
        asked = 0

        def call(self, *_, **__):
            self.asked += 1
            if self.asked == 1:
                return {"order": [0, 1, 2, 3, 4], "version": "1", "model_version": "m", "data_hash": "d"}
            raise self.error
    for error, completed in ((TypeError("뜻밖"), True), (SystemExit(), False)):  # SystemExit 은 Exception 이 아니라 스레드를 끝냄
        api = Broken()
        api.error = error
        p = drill.HttpProbe(api, every=0.01)
        p.start()
        time.sleep(0.2)
        got = p.finish()
        assert got["first_ok_at"] and got["completed"] is completed
        assert not completed or got["failed_after_first_ok"] == got["total"] - 1 > 0


@posix
def test_not_done_in_time_is_not_a_pass(server):
    server.put([state(OLD)])
    server("start", "R2", str(server.out))
    got = server("watch", "R2", str(server.out), "--minutes", "0")
    assert got.returncode == 2 and "안에 끝나지 않음" in got.stderr and (server.out / "probe.json").exists()


@posix
def test_start_refuses_a_broken_state(server):
    server.put([state(OLD)], image="0.0.9")  # 떠 있는 이미지가 현행 판이 아님
    assert server("start", "R2", str(server.out)).returncode == 2
    server.put([state(OLD, lock="expired")])
    assert server("start", "R2", str(server.out)).returncode == 2
    assert not (server.out / "before.json").exists()
    server.put([state(OLD)])
    assert server("start", "R1", str(server.home / "R1")).returncode == 2


@posix
def test_check_without_probe_does_not_pass_a_deploy(server):
    server.put([state(OLD)])
    server("start", "R2", str(server.out))
    server.put([state(NEW, finished="t2")], image="0.2.0")
    got = server("check", "R2", str(server.out))
    assert got.returncode == 1 and "재지 않음" in got.stdout


@posix
@pytest.mark.parametrize("patch, code", [(True, 0), (False, 1), ("403", 1)])
def test_access(server, patch, code):
    (server.home / "access").write_text(json.dumps({"get deployments": True, "patch deployments": patch}))
    assert server("access").returncode == code


def test_wrong_name_is_refused(server):
    assert server("start", "R2").returncode == 2
    assert server("start", "R9", str(server.out)).returncode == 2
