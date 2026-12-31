"""check_project.sh 계약 시험. 가짜 kubectl·relay-cli 와 가짜 도메인만 쓴다."""
import contextlib
import http.server
import json
import os
import pathlib
import shutil
import subprocess
import sys
import threading

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "check_project.sh"
BASH = shutil.which("bash")

FAKE = r'''
import json, os, pathlib, re, sys
path = pathlib.Path(os.environ["FAKE_STATE"])
s = json.loads(path.read_text(encoding="utf-8"))
tool, args = sys.argv[1], sys.argv[2:]
line = " ".join(args)
s["calls"].append(tool + " " + line)
code, out = 0, ""


def web_up():
    d = s["deploys"].get("fogmap-web")
    return bool(d and d["ready"])


if tool == "relay-cli":
    if line == "k8s" and s["old_tool"] and web_up():
        code, out = 1, "error: unknown option '--min-uptime'\n중계 기동 실패\n"
    elif line == "k8s":
        if web_up() and s["gate_blind"] == 0:
            s["route"] = "k8s"
        else:
            s["gate_blind"] = max(0, s["gate_blind"] - 1)
            code = 1
    elif line == "host":
        s["route"] = "host"
    else:
        out = f"모드      : {s['route']}   (중계)\n통로 대상 : {'svc/' + s['target'] if web_up() else '없음'}\n"
elif tool == "pm2":
    if args[0] == "start":
        assert args[1].endswith("/path/to/shared/bin/relay.mjs")  # 윈도의 bash 는 앞에 제 폴더를 붙인다
        assert args[2:4] == ["--name", "my-k8s-relay"] and "--min-uptime" not in args
        assert (os.environ["RELAY_PORT"], os.environ["TUNNEL_PORT"]) == ("18080", "38080")
        s["route"] = "k8s"
else:
    assert args[:2] == ["-n", "my-namespace"]
    args = args[2:]
    line = " ".join(args)
    if args[:2] == ["get", "deploy"]:
        d = s["deploys"].get(args[2])
        ask = args[-1]
        if d is None:
            pass
        elif ask == "name":
            out = "deployment.apps/" + args[2]
        else:
            seen = {".metadata.generation": d["generation"], ".status.observedGeneration": d["generation"],
                    ".spec.replicas": d["replicas"], ".status.replicas": d["total"], ".status.updatedReplicas": d["updated"],
                    ".status.readyReplicas": d["ready"], ".spec.template.spec.containers[0].image": d["image"],
                    '.status.conditions[?(@.type=="Progressing")].reason': d["reason"]}[ask[len("jsonpath={"):-1]]
            out = "" if seen == 0 and ".status" in ask else str(seen)  # 0 은 아예 나오지 않는다
    elif args[0] == "scale":
        name, n = args[1].partition("/")[2], int(re.fullmatch(r"--replicas=(\d)", args[2])[1])
        d = s["deploys"][name]
        d["replicas"] = d["total"] = d["updated"] = n
        d["ready"] = n if not s["sick"] else 0
    elif line.startswith("wait --for=delete pod -l app=fogmap-web"):
        code = 0 if s["deploys"]["fogmap-web"]["total"] == 0 else 1
    elif line.startswith("rollout status deploy/fogmap-web"):
        code = 0 if s["deploys"]["fogmap-web"]["ready"] else 1
    else:
        sys.exit("가짜 kubectl 이 모르는 명령: " + line)
draft = path.with_suffix(".tmp")
draft.write_text(json.dumps(s), encoding="utf-8")
os.replace(draft, path)
sys.stdout.reconfigure(encoding="utf-8", newline="\n")
sys.stdout.write(out)
sys.exit(code)
'''


def pods(n, version="0.2.0", name="fogmap-web-front", **kw):
    return {"replicas": n, "total": n, "updated": n, "ready": n, "generation": 3, "reason": "NewReplicaSetAvailable",
            "image": f"my-namespace/{name}:{version}", **kw}


class Server:
    def __init__(self, tmp, web, **state):
        self.tmp, self.state = tmp, tmp / "state.json"
        deploys = {"champ": pods(0, name="champ")}
        if web:
            deploys["fogmap-web"] = web
        self.save({"deploys": deploys, "route": "host", "target": "fogmap-web", "gate_blind": 0, "sick": False, "old_tool": False,
                   "calls": [], **state})
        (tmp / "bin").mkdir()
        (tmp / "fake.py").write_text(FAKE, encoding="utf-8")
        for tool in ("kubectl", "relay-cli", "pm2"):
            fake = tmp / "bin" / tool
            fake.write_text(f'#!/usr/bin/env bash\nexec "{pathlib.Path(sys.executable).as_posix()}" '
                            f'"{(tmp / "fake.py").as_posix()}" {tool} "$@"\n', encoding="utf-8", newline="\n")
            fake.chmod(0o755)

    def save(self, state):
        self.state.write_text(json.dumps(state), encoding="utf-8")

    def load(self):
        while True:
            with contextlib.suppress(PermissionError):
                return json.loads(self.state.read_text(encoding="utf-8"))

    def run(self, *args, cwd=None):
        env = {**os.environ, "PATH": f"{self.tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", "FAKE_STATE": str(self.state),
               "FOGMAP_BASE_URL": self.base, "FOGMAP_WAIT_SECONDS": "6", "PYTHONUTF8": "1"}
        env.pop("KUBECONFIG_MY_NAMESPACE", None)
        r = subprocess.run([BASH, SCRIPT.as_posix(), *args], env=env, cwd=cwd, capture_output=True, timeout=90)
        r.text = (r.stdout + r.stderr).decode("utf-8", "replace")
        print(r.text)
        return r

    def changes(self):
        """방이나 중계를 바꾼 명령만"""
        return [c for c in self.load()["calls"] if " scale " in c or c in ("relay-cli k8s", "relay-cli host")]


@pytest.fixture
def server(tmp_path):
    with contextlib.ExitStack() as stack:
        def make(web, **state):
            s = Server(tmp_path, web, **state)

            class Handler(http.server.BaseHTTPRequestHandler):
                def do_GET(self):
                    now = s.load()
                    d = now["deploys"].get("fogmap-web")
                    up = now["route"] == "k8s" and d and d["ready"]
                    body = json.dumps({"status": "ok", "version": d["image"].rpartition(":")[2]} if up else {}).encode()
                    self.send_response(200 if up else 503)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, *_):
                    pass

            web_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            threading.Thread(target=web_server.serve_forever, daemon=True).start()
            stack.callback(web_server.server_close)
            stack.callback(web_server.shutdown)
            s.base = f"http://127.0.0.1:{web_server.server_port}"
            return s
        yield make


UP = "kubectl -n my-namespace scale deploy/fogmap-web --replicas=1"
DOWN = "kubectl -n my-namespace scale deploy/fogmap-web --replicas=0"


def test_start_brings_pod_then_domain(server, tmp_path):
    s = server(pods(0), gate_blind=1)  # 통로가 새 파드를 늦게 알아봐도 기다린다
    assert s.run("start", cwd=tmp_path).returncode == 0  # 어느 폴더에서 불러도 된다
    assert s.changes() == [UP, "relay-cli k8s", "relay-cli k8s"]


def test_start_when_running_only_checks_route(server):
    s = server(pods(1))
    assert s.run("start").returncode == 0
    assert s.changes() == ["relay-cli k8s"]


def test_start_when_school_tool_cannot_run_pm2(server):
    """학교 도구가 pm2 에 없는 옵션으로 멈추면 같은 중계를 바로 켠다(결정 057)."""
    s = server(pods(1), old_tool=True)
    assert s.run("start").returncode == 0
    assert [c.split()[1] for c in s.load()["calls"] if c.startswith("pm2 ")] == ["start", "save"]


def test_other_route_failures_do_not_start_a_relay(server):
    s = server(pods(1), gate_blind=99)
    assert s.run("start").returncode == 1
    assert not any(c.startswith("pm2 ") for c in s.load()["calls"])


def test_start_failure_is_not_reported_as_running(server):
    s = server(pods(0), sick=True)
    got = s.run("start")
    assert got.returncode != 0 and "켜짐" not in got.text
    assert "relay-cli k8s" not in s.changes()


def test_stop_takes_domain_off_first(server):
    s = server(pods(1), route="k8s")
    assert s.run("stop").returncode == 0
    assert s.changes() == ["relay-cli host", DOWN]


def test_restart_keeps_route_and_history(server):
    s = server(pods(1), route="k8s")
    assert s.run("restart").returncode == 0
    assert s.changes() == [DOWN, UP, "relay-cli k8s"]
    assert not any("rollout restart" in c or "relay-cli host" in c for c in s.load()["calls"])


@pytest.mark.parametrize("busy", [
    {"total": 2, "ready": 2}, {"reason": "ReplicaSetUpdated"}, {"reason": "NewReplicaSetCreated"}])
@pytest.mark.parametrize("what", ["start", "stop", "restart"])
def test_refuses_during_deploy(server, what, busy):
    s = server(pods(1, **busy), route="k8s")
    got = s.run(what)
    assert got.returncode == 1 and "도는 중" in got.text
    assert s.changes() == []


def test_refuses_during_judge_deploy(server):
    s = server(pods(1), route="k8s")
    state = s.load()
    state["deploys"]["fogmap-judge"] = pods(1, name="fogmap-judge", total=2)
    s.save(state)
    assert s.run("restart").returncode == 1
    assert s.changes() == []


def test_dead_pod_can_be_stopped(server):
    s = server(pods(1, ready=0), route="k8s")
    assert s.run("stop").returncode == 0
    assert s.changes() == ["relay-cli host", DOWN]


@pytest.mark.parametrize("args, code", [
    (["stop", "champ"], 2), (["start", "mymodel"], 2), (["restart", "watch"], 2), (["stop", "fogmap-web", "champ"], 2),
    ([], 2), (["delete"], 2)])
def test_refuses_other_targets(server, args, code):
    s = server(pods(1))
    assert s.run(*args).returncode == code
    assert s.load()["calls"] == []


def test_never_deployed(server):
    s = server(None)
    assert s.run("start").returncode == 1
    assert s.changes() == []


@pytest.mark.parametrize("web, state, code, words", [
    (pods(1), {"route": "k8s"}, 0, ["파드 1/1, 판 0.2.0", "대상 fogmap-web", "배포된 적 없음"]),
    (pods(0), {"route": "host"}, 1, ["파드 0/0", "꺼짐", "막힘"]),
    (pods(1, ready=0), {"route": "k8s"}, 1, ["파드 0/1", "막힘"]),
    (pods(1), {"route": "host"}, 1, ["정상", "꺼짐", "화면 503"]),
    (pods(1), {"route": "k8s", "target": "champ"}, 1, ["꺼짐"]),
])
def test_status_table_changes_nothing(server, web, state, code, words):
    s = server(web, **state)
    got = s.run("status")
    assert got.returncode == code
    assert all(w in got.text for w in words)
    assert s.changes() == []


@pytest.mark.parametrize("target, code, word", [("fogmap-door", 0, "대상 fogmap-door"), ("fogmap-web", 1, "꺼짐")])
def test_status_wants_the_tunnel_on_the_door_once_it_stands(server, target, code, word):
    """문이 선 뒤에도 통로가 웹에 바로 묶여 있으면 다음 배포에서 끊긴다."""
    s = server(pods(1), route="k8s", target=target)
    now = s.load()
    now["deploys"]["fogmap-door"] = {**pods(1), "image": "nginx:1.30.7-alpine"}
    s.save(now)
    got = s.run("status")
    assert got.returncode == code and word in got.text and "판 1.30.7-alpine" in got.text
