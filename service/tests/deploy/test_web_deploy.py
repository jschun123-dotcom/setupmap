"""scripts/web_deploy.sh · rollback.sh 계약 시험. 가짜 kubectl 과 가짜 도메인만 쓴다."""
import base64
import contextlib
import datetime
import http.server
import json
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import time

import pytest

SERVICE = pathlib.Path(__file__).resolve().parents[2]
BASH = shutil.which("bash")
NEW = (SERVICE / "deploy/web/VERSION").read_text(encoding="utf-8").strip()
OLD, OLDER = "0.0.9", "0.0.8"
DOOR_UP = ["ConfigMap fogmap-door-1", "Deployment fogmap-door", "Service fogmap-door"]
SECRET = "apiVersion: v1 # fake-kubeconfig-for-test"
# roll_probe.sh 를 TERM 으로 멈춰야 하는데 윈도에서는 신호가 처리기에 닿지 않고 바로 죽는다
needs_signal = pytest.mark.skipif(sys.platform == "win32", reason="윈도에는 TERM 처리기가 없음")

KUBECTL = r'''
import json, os, pathlib, sys, yaml
path = pathlib.Path(os.environ["FAKE_STATE"])
s = json.loads(path.read_text(encoding="utf-8"))
args = sys.argv[1:]
assert args[:2] == ["-n", "my-namespace"], args
args = args[2:]
s["calls"].append(" ".join(args))
if s["want_config"]:
    config = pathlib.Path(os.environ["KUBECONFIG"])
    assert config.read_text(encoding="utf-8") == s["want_config"]
    assert "KUBECONFIG_MY_NAMESPACE" not in os.environ
    s["config_path"] = str(config)
code, out = 0, ""
line, rest = " ".join(args), args[-1]
revs = s["revisions"]            # [[번호, 판], ...] 마지막이 지금


def move(version):
    number = max([n for n, _ in revs] + [s["last"]]) + 1
    revs[:] = [r for r in revs if r[1] != version] + [[number, version]]
    s["last"] = number
    s["leaving"] = revs[-2][1] if len(revs) > 1 else None
    if version not in s["broken"]:
        s["serving"] = version


if s["unreachable"]:
    code = 1
elif line.startswith("get deploy fogmap-web"):
    if not revs:
        code = 0 if "--ignore-not-found" in args else 1
    elif rest == "name":
        out = "deployment.apps/fogmap-web\n"
    elif "containers" in rest:
        out = "my-namespace/fogmap-web-front:" + revs[-1][1]
    elif "revision" in rest:
        out = str(revs[-1][0])
elif line == "apply -f -":
    for doc in yaml.safe_load_all(sys.stdin.buffer.read()):
        name = doc["metadata"]["name"]
        s["applied"].append(doc["kind"] + " " + name)
        if doc["kind"] == "Service":
            s["tunnel"][name] = doc["metadata"]["labels"].get("tunnel")
            s["never_without"] = s["never_without"] and "on" in s["tunnel"].values()
    if (doc["kind"], name) == ("Deployment", "fogmap-web"):
        images = [c["image"] for c in doc["spec"]["template"]["spec"]["containers"]]
        versions = {i.rpartition(":")[2] for i in images}
        assert len(versions) == 1
        move(versions.pop())
elif line.startswith("rollout status deploy/fogmap-door"):
    code = 1 if "door" in s["broken"] else 0
elif line == "get service fogmap-door --ignore-not-found -o name":
    out = "service/fogmap-door\n" if "fogmap-door" in s["tunnel"] else ""
elif line == "label service fogmap-web tunnel=on --overwrite":
    s["tunnel"]["fogmap-web"] = "on"
elif line == "delete service fogmap-door --ignore-not-found":
    s["tunnel"].pop("fogmap-door", None)
elif line.startswith("rollout status deploy/fogmap-web"):
    code = 1 if revs[-1][1] in s["broken"] else 0
elif line.startswith("rollout undo deploy/fogmap-web"):
    if "--to-revision=" in line:
        want = [v for n, v in revs if str(n) == line.partition("--to-revision=")[2]]
    else:
        want = [v for _, v in revs[:-1]][-1:]
    if not want:
        code = 1
    elif want[0] != revs[-1][1]:
        move(want[0])
elif line.startswith("get pods -l app=fogmap-web"):
    # 물러나는 파드가 맨 뒤(가장 새것)에 오는 가장 나쁜 순서
    if s["serving"]:
        out = f"pod-{s['serving']}||my-namespace/fogmap-web-front:{s['serving']}\n"
    if s["leaving"] and s["leaving"] != s["serving"]:
        out += f"pod-{s['leaving']}|2026-12-22T00:00:00Z|my-namespace/fogmap-web-front:{s['leaving']}\n"
elif args[0] == "exec" and line.endswith("-c front -- wget -q -T 10 -O - http://127.0.0.1:8080/health"):
    if args[1] == "pod-" + str(s["serving"]):
        out = json.dumps({"status": "ok", "version": s["serving"], "commit": "c"}, separators=(",", ":"))
    else:
        code = 1
elif args[0] == "exec" and "serviceaccount" in line:
    assert args[1] == "pod-" + s["serving"]
    out = "yes" if args[3] in s["token_in"] else "no"
elif line.startswith("get rs -l app=fogmap-web"):
    out = "".join(f"rs-{v} my-namespace/fogmap-web-front:{v}\n" for _, v in revs)
elif line.startswith("delete rs "):
    revs[:] = [r for r in revs if "rs-" + r[1] != args[2]]
elif line.startswith("delete deploy fogmap-web"):
    revs.clear()
    s["serving"] = None
else:
    sys.exit("가짜 kubectl 이 모르는 명령: " + line)
draft = path.with_suffix(".tmp")
draft.write_text(json.dumps(s), encoding="utf-8")
os.replace(draft, path)
sys.stdout.reconfigure(newline="\n")
sys.stdout.write(out)
sys.exit(code)
'''


class Room:
    """가짜 방과 가짜 도메인. 도메인은 파드가 응답하는 판을 그대로 보인다."""

    def __init__(self, tmp, versions):
        self.tmp, self.state = tmp, tmp / "state.json"
        self.closed, self.cut = False, False
        self.rolls, self.rolls_answer, self.on_roll = [], 201, lambda: None  # 교체에서 잰 값을 받는 자리(이슈 #662)
        self.save(dict(revisions=[[i + 1, v] for i, v in enumerate(versions)], last=len(versions), broken=[],
                       serving=versions[-1] if versions else None, applied=[], calls=[], unreachable=False, leaving=None, token_in=[],
                       tunnel={"fogmap-web": "on"} if versions else {}, never_without=True, stuck=False,
                       want_config=None, config_path=None))
        (tmp / "bin").mkdir()
        (tmp / "kubectl.py").write_text(KUBECTL, encoding="utf-8")
        fake = tmp / "bin" / "kubectl"
        fake.write_text(f'#!/usr/bin/env bash\nexec "{pathlib.Path(sys.executable).as_posix()}" '
                        f'"{(tmp / "kubectl.py").as_posix()}" "$@"\n', encoding="utf-8", newline="\n")
        fake.chmod(0o755)
        if sys.platform == "win32":  # 윈도의 python3 은 가게를 여는 껍데기일 수 있다
            (tmp / "bin" / "python3").write_text(f'#!/usr/bin/env bash\nexec "{pathlib.Path(sys.executable).as_posix()}" "$@"\n', encoding="utf-8", newline="\n")

    def save(self, state):
        self.state.write_text(json.dumps(state), encoding="utf-8")

    def load(self):
        while True:  # 윈도에서는 바꿔치기하는 순간 읽지 못할 수 있다
            with contextlib.suppress(PermissionError):
                return json.loads(self.state.read_text(encoding="utf-8"))

    def set(self, **kw):
        self.save({**self.load(), **kw})

    def through_door(self):
        """통로는 가장 최근에 라벨이 붙은 Service 로. stuck: 통로가 옮겨 오지 않음"""
        s = self.load()
        return s["tunnel"].get("fogmap-door") == "on" and not s["stuck"]

    def answer(self, method, path):
        serving = self.load()["serving"]
        if self.closed or not serving:
            return 503, {}
        if self.cut and method == "POST" and serving != self.cut:
            return 502, {}
        return (405 if method == "POST" else 200), {"version": serving}

    def run(self, script, *args, env=()):
        full = {**os.environ, "PATH": f"{self.tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", "FAKE_STATE": str(self.state),
                "FOGMAP_BASE_URL": self.base, "FOGMAP_SETTLE_SECONDS": "1",
                "DEPLOY_OUT": (self.tmp / "out").as_posix(), "PYTHONUTF8": "1", **dict(env)}
        for name in ("CI", "CI_COMMIT_SHA", "KUBECONFIG", "KUBECONFIG_MY_NAMESPACE", "ROLLBACK", "FOGMAP_CI_TOKEN", "CI_JOB_ID", "CI_JOB_STARTED_AT", "CI_PIPELINE_SOURCE"):
            if name not in dict(env):
                full.pop(name, None)
        r = subprocess.run([BASH, f"scripts/{script}", *args], cwd=SERVICE, env=full, capture_output=True, timeout=100)
        r.text = (r.stdout + r.stderr).decode("utf-8", "replace")
        print(r.text)
        return r

    def record(self):
        return json.loads((self.tmp / "out" / "deploy.json").read_text(encoding="utf-8"))

    def versions(self):
        return [v for _, v in self.load()["revisions"]]


@pytest.fixture
def room(tmp_path):
    with contextlib.ExitStack() as stack:
        def make(*versions):
            r = Room(tmp_path, versions)

            class Handler(http.server.BaseHTTPRequestHandler):
                def any(self):
                    if self.path == "/api/v1/ops/pipeline/rolls":
                        r.rolls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                        status, body = r.rolls_answer, {}
                        r.on_roll()
                    else:
                        status, body = r.answer(self.command, self.path)
                    data = json.dumps(body).encode()
                    self.send_response(status)
                    self.send_header("Content-Length", str(len(data)))
                    if r.through_door():
                        self.send_header("X-Fogmap-Door", "1")
                    self.end_headers()
                    self.wfile.write(data)

                do_GET = do_POST = any

                def log_message(self, *_):
                    pass

            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.server_close)
            stack.callback(server.shutdown)
            r.base = f"http://127.0.0.1:{server.server_port}"
            return r
        yield make


def test_first_deploy_works_with_domain_closed(room):
    r = room()
    r.closed = True
    assert r.run("web_deploy.sh", "deploy").returncode == 0
    # 문은 뜰 때 웹 Service 의 주소를 찾으므로 그것이 먼저
    assert r.load()["applied"] == ["Service fogmap-web", *DOOR_UP, "Service fogmap-web", "Deployment fogmap-web"]
    assert r.versions() == [NEW]
    got = r.record()
    assert (got["first"], got["previous_image"], got["version"], got["result"]) == (True, None, NEW, "deployed")


def test_first_deploy_failure_removes_what_it_made(room):
    r = room()
    r.set(broken=[NEW])
    assert r.run("web_deploy.sh", "deploy").returncode == 1
    assert r.versions() == []
    assert r.record()["result"] == "removed"


def test_unreachable_cluster_is_not_a_first_deploy(room):
    r = room(OLD)
    r.set(unreachable=True)
    assert r.run("web_deploy.sh", "deploy").returncode != 0
    assert r.load()["applied"] == [] and r.versions() == [OLD]


def test_closed_domain_stops_before_any_change(room):
    r = room(OLD)
    r.closed = True
    got = r.run("web_deploy.sh", "deploy")
    assert got.returncode == 1 and "중계가 꺼져 있음" in got.text
    assert r.load()["applied"] == [] and r.versions() == [OLD]


def test_image_from_another_commit_is_not_kept(room):
    """같은 판 번호를 다른 커밋이 지었으면, 이 파이프라인이 시험한 이미지가 아니다."""
    r = room()
    got = r.run("web_deploy.sh", "deploy", env={"CI_COMMIT_SHA": "other"})
    assert got.returncode == 1 and "다른 커밋" in got.text
    assert r.versions() == []
    r.set(revisions=[[1, NEW]], serving=NEW)
    assert r.run("web_deploy.sh", "deploy", env={"CI_COMMIT_SHA": "other"}).returncode == 1
    assert r.versions() == [NEW]  # 이미 떠 있는 것은 건드리지 않는다


def test_older_version_never_replaces_newer(room):
    r = room("99.0.0")
    got = r.run("web_deploy.sh", "deploy")
    assert got.returncode == 1 and "rollback" in got.text
    assert r.load()["applied"] == []


def test_running_again_changes_nothing(room):
    r = room(OLD, NEW)
    assert r.run("web_deploy.sh", "deploy").returncode == 0
    assert r.load()["applied"] == [] and r.versions() == [OLD, NEW]
    assert r.record()["result"] == "already"


@needs_signal
def test_replace_measures_and_records(room):
    r = room(OLD)
    assert r.run("web_deploy.sh", "deploy").returncode == 0
    assert r.versions() == [OLD, NEW]
    got = r.record()
    assert (got["first"], got["previous_image"], got["result"]) == (False, f"my-namespace/fogmap-web-front:{OLD}", "deployed")
    probe = json.loads((r.tmp / "out" / "probe.json").read_text(encoding="utf-8"))
    assert (probe["ok"], probe["version_before"], probe["version_after"]) == (True, OLD, NEW)


@needs_signal
def test_door_takes_the_tunnel_before_the_web_changes(room):
    """통로는 파드 하나에 묶이므로, 웹의 파드를 바꾸기 전에 바뀌지 않는 문으로 옮긴다(결정 083)."""
    r = room(OLD)
    assert r.run("web_deploy.sh", "deploy").returncode == 0
    s = r.load()
    assert s["applied"] == [*DOOR_UP, "Service fogmap-web", "Deployment fogmap-web"]
    assert s["tunnel"] == {"fogmap-web": None, "fogmap-door": "on"} and s["never_without"]


def test_door_that_does_not_start_leaves_everything_as_it_was(room):
    r = room(OLD)
    r.set(broken=["door"])
    got = r.run("web_deploy.sh", "deploy")
    assert got.returncode == 1 and "문이 뜨지 않음" in got.text
    s = r.load()
    assert s["tunnel"] == {"fogmap-web": "on"} and r.versions() == [OLD] and "Deployment fogmap-web" not in s["applied"]


def test_tunnel_that_does_not_move_goes_back_to_the_web(room):
    r = room(OLD)
    r.set(stuck=True)
    got = r.run("web_deploy.sh", "deploy", env={"FOGMAP_WAIT_SECONDS": "2"})
    assert got.returncode == 1 and "문을 지나지 않음" in got.text
    s = r.load()
    assert s["tunnel"] == {"fogmap-web": "on"} and s["never_without"] and r.versions() == [OLD]
    assert "Deployment fogmap-web" not in s["applied"]


def test_door_in_use_is_never_taken_away(room):
    """이미 문을 지나고 있을 때 확인이 실패해도 떼지 않는다. 떼면 그 순간 끊긴다."""
    r = room(OLD)
    r.set(stuck=True, tunnel={"fogmap-web": None, "fogmap-door": "on"})
    assert r.run("web_deploy.sh", "deploy", env={"FOGMAP_WAIT_SECONDS": "2"}).returncode == 1
    assert r.load()["tunnel"] == {"fogmap-web": None, "fogmap-door": "on"} and r.versions() == [OLD]


def test_broken_web_goes_back_but_the_door_stays(room):
    r = room(OLDER, OLD)
    r.set(broken=[NEW])
    assert r.run("web_deploy.sh", "deploy").returncode == 1
    assert r.versions() == [OLDER, OLD] and r.load()["tunnel"] == {"fogmap-web": None, "fogmap-door": "on"}


def test_broken_version_goes_back_and_leaves_no_trace(room):
    """실패한 판의 기록이 남으면 다음 rollback 이 그 판으로 간다."""
    r = room(OLDER, OLD)
    r.set(broken=[NEW])
    assert r.run("web_deploy.sh", "deploy").returncode == 1
    assert r.versions() == [OLDER, OLD] and r.load()["serving"] == OLD
    assert r.record()["result"] == "restored"


@pytest.mark.parametrize("box", ["front", "api"])
def test_token_in_user_facing_box_is_not_kept(room, box):
    r = room()
    r.set(token_in=[box])
    got = r.run("web_deploy.sh", "deploy")
    assert got.returncode == 1 and r.versions() == []


@pytest.mark.parametrize("box", ["front", "api"])
def test_running_again_still_looks_for_the_token(room, box):
    r = room(OLD, NEW)
    r.set(token_in=[box])
    got = r.run("web_deploy.sh", "deploy")
    assert got.returncode == 1 and "토큰이 보임" in got.text
    assert r.load()["applied"] == [] and r.versions() == [OLD, NEW]


@needs_signal
def test_lost_requests_undo_the_deploy(room):
    r = room(OLD)
    r.cut = OLD  # 앞 판이 아닐 때 다시 보내지 않는 요청이 끊긴다
    got = r.run("web_deploy.sh", "deploy")
    assert got.returncode == 1 and "끊긴 요청" in got.text
    assert r.versions() == [OLD]


def test_kubeconfig_is_used_then_removed_and_never_printed(room):
    r = room()
    r.set(want_config=SECRET)
    value = base64.b64encode(SECRET.encode()).decode()
    got = r.run("web_deploy.sh", "deploy", env={"CI": "true", "KUBECONFIG_MY_NAMESPACE": value})
    assert got.returncode == 0
    used = r.load()["config_path"]
    assert used and not pathlib.Path(used).exists()
    assert "fake-kubeconfig" not in got.text and value not in got.text


@pytest.mark.parametrize("env", [{"CI": "true"}, {"CI": "true", "KUBECONFIG_MY_NAMESPACE": "%%not-base64%%"}])
def test_bad_kubeconfig_stops_without_showing_it(room, env):
    r = room(OLD)
    got = r.run("web_deploy.sh", "deploy", env=env)
    assert got.returncode == 1 and "KUBECONFIG_MY_NAMESPACE" in got.text
    assert "not-base64" not in got.text and r.load()["calls"] == []


@pytest.mark.parametrize("serving, code", [(NEW, 0), (OLD, 1)])
def test_check_only_reads(room, serving, code):
    r = room(serving)
    assert r.run("web_deploy.sh", "check").returncode == code
    assert all(c.startswith(("get ", "exec ")) for c in r.load()["calls"])


@needs_signal
def test_rollback_returns_to_previous(room):
    r = room(OLD, NEW)
    assert r.run("rollback.sh", env={"ROLLBACK": "web"}).returncode == 0
    assert r.load()["serving"] == OLD
    assert json.loads((r.tmp / "out" / "probe.json").read_text(encoding="utf-8"))["ok"] is True


def test_rollback_runs_even_when_domain_is_down(room):
    r = room(OLD, NEW)
    r.closed = True
    got = r.run("rollback.sh", env={"ROLLBACK": "web", "FOGMAP_WAIT_SECONDS": "2"})
    assert r.load()["serving"] == OLD  # 되돌리기는 됨
    assert got.returncode == 1 and "도메인에서 확인하지 못함" in got.text


def test_rollback_to_broken_version_keeps_the_running_one(room):
    r = room(OLD, NEW)
    r.set(broken=[OLD])
    r.closed = True
    assert r.run("rollback.sh", env={"ROLLBACK": "web"}).returncode == 1
    assert r.versions()[-1] == NEW and r.load()["serving"] == NEW


@needs_signal
def test_a_failed_rollback_recovers_before_it_reports(room):
    """웹이 답하지 않으면 기록 올리기는 다시 부르며 기다린다. 그동안 멈춘 교체를 두면 안 된다"""
    r = room(OLD, NEW)
    r.set(broken=[OLD])
    seen = []
    r.on_roll = lambda: seen.append((r.versions()[-1], r.load()["serving"]))
    assert r.run("rollback.sh", env={**WITH_TOKEN, "ROLLBACK": "web"}).returncode == 1
    assert seen == [(NEW, NEW)] and r.rolls[0]["result"] == "failed"


def test_rollback_without_history_changes_nothing(room):
    r = room(NEW)
    r.closed = True
    assert r.run("rollback.sh", env={"ROLLBACK": "web"}).returncode == 1
    assert r.versions() == [NEW]


@pytest.mark.parametrize("env", [{}, {"ROLLBACK": "all"}, {"ROLLBACK": "WEB"}])
def test_rollback_needs_a_known_target(room, env):
    r = room(OLD, NEW)
    assert r.run("rollback.sh", env=env).returncode == 2
    assert r.load()["calls"] == []


# ---------- 교체에서 잰 값 올리기 (이슈 #662) ----------

WITH_TOKEN = {"FOGMAP_CI_TOKEN": "fake-ci-token-for-test", "CI_JOB_ID": "77"}


@needs_signal
def test_what_was_measured_is_sent_after_a_deploy(room):
    r = room(OLD)
    assert r.run("web_deploy.sh", "deploy", env=WITH_TOKEN).returncode == 0
    [got] = r.rolls
    probe = json.loads((r.tmp / "out" / "probe.json").read_text(encoding="utf-8"))
    assert (got["kind"], got["before_label"], got["after_label"], got["result"], got["source_key"]) == ("deploy", OLD, NEW, "deployed", "job-77")
    assert (got["total"], got["failed"], "back_s" in got) == (probe["total"], 0, False) and got["total"] > 0


@needs_signal
def test_going_back_by_itself_sends_how_long_it_took(room):
    r = room(OLDER, OLD)
    r.set(broken=[NEW])
    assert r.run("web_deploy.sh", "deploy", env=WITH_TOKEN).returncode == 1
    [got] = r.rolls
    assert (got["result"], got["before_label"], got["after_label"]) == ("restored", OLD, NEW) and 0 <= got["back_s"] < 60


@needs_signal
@pytest.mark.parametrize("late, result", [(3, "restored"), (999, "failed")])
def test_going_back_is_over_only_when_the_public_address_answers(room, late, result):
    """앞 판의 파드는 바로 떴지만 도메인은 늦게(또는 끝내) 답하지 않음"""
    r = room(OLDER, OLD)
    r.set(broken=[NEW])
    plain, since = r.answer, []

    def answer(method, path):
        if any("rollout undo" in c for c in r.load()["calls"]):
            since.append(time.monotonic())
            if time.monotonic() - since[0] < late:
                return 503, {}
        return plain(method, path)
    r.answer = answer
    got = r.run("web_deploy.sh", "deploy", env={**WITH_TOKEN, "FOGMAP_WAIT_SECONDS": "8"})
    [roll] = r.rolls
    assert got.returncode == 1 and r.record()["result"] == roll["result"] == result and r.versions() == [OLDER, OLD]
    assert roll["back_s"] >= late if result == "restored" else "back_s" not in roll


@needs_signal
def test_a_rollback_is_timed_from_when_the_job_began(room):
    r = room(OLD, NEW)
    began = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=100)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert r.run("rollback.sh", env={**WITH_TOKEN, "ROLLBACK": "web", "CI_JOB_STARTED_AT": began}).returncode == 0
    [got] = r.rolls
    assert (got["kind"], got["before_label"], got["after_label"], got["result"]) == ("rollback", NEW, OLD, "rolled_back") and 100 <= got["back_s"] < 200


@needs_signal
@pytest.mark.parametrize("env, answer", [({}, 201), (WITH_TOKEN, 500), (WITH_TOKEN, 404)])
def test_a_deploy_does_not_fail_because_the_record_was_not_taken(room, env, answer):
    r = room(OLD)
    r.rolls_answer = answer
    got = r.run("web_deploy.sh", "deploy", env=env)
    assert got.returncode == 0 and r.record()["result"] == "deployed" and "교체의 기록만 빠짐" in got.text


@pytest.mark.parametrize("probe, times, sent", [(None, "", 0), ("", "", 0), ("{}", "", 0), ("ok", "", 1), ("ok", '"2026-12-29T01:00:00Z" "2026-12-29T01:00:41Z"', 1), ("ok", '"2026-12-29T01:00:00Z" ""', 1)])
def test_tell_roll_never_stops_the_caller(room, probe, times, sent):
    """끊김을 재지 않은 교체는 조용히 넘어가고, 결과 파일이 깨졌어도 부른 쪽은 이어 간다"""
    r = room(OLD)
    (r.tmp / "out").mkdir()
    if probe is not None:
        whole = {"started_at": "2026-12-29T01:00:00.123+00:00", "ended_at": "2026-12-29T01:01:00.456+00:00", "total": 80, "failed": 1, "paths": [{"over_1s": 2}, {"over_1s": 3}]}
        (r.tmp / "out" / "probe.json").write_text(json.dumps(whole) if probe == "ok" else probe, encoding="utf-8")
    code = f'set -euo pipefail; . scripts/kube_lib.sh; tell_roll rollback 0.1.2 0.1.1 rolled_back {times}; echo 이어감'
    env = {**os.environ, **WITH_TOKEN, "PATH": f"{r.tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", "FOGMAP_BASE_URL": r.base, "DEPLOY_OUT": (r.tmp / "out").as_posix(), "PYTHONUTF8": "1"}
    env.pop("CI_PIPELINE_SOURCE", None)
    ran = subprocess.run([BASH, "-c", code], cwd=SERVICE, env=env, capture_output=True, timeout=60)
    assert ran.returncode == 0 and "이어감" in ran.stdout.decode("utf-8"), ran.stderr.decode("utf-8", "replace")
    assert len(r.rolls) == sent
    if sent:
        assert (r.rolls[0]["over_1s"], r.rolls[0]["failed"], r.rolls[0].get("back_s")) == (5, 1, 41 if "41Z" in times else None)
