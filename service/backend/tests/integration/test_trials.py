"""체험 실행 (quickstart Q5·Q7, FR-062·063·064). 방은 가짜 서버로 흉내 낸다."""
import ast
import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

import fogmap_web
from fogmap_web import layers
from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import k8s
from fogmap_web.modules.m10_setups import scans
from fogmap_web.worker import trial_runner

N = 900000000
SETUP = N + 1  # 시연 셋업 1: 검사를 모두 통과한 고정 판
LOCKED = N + 2  # 시연 셋업 2: 부품 54 가 불통과
LIMITS = {"trial.max_concurrent": "1", "trial.expire_seconds": "600", "trial.cpu": "500m", "trial.memory": "512Mi"}


class Room:
    """쿠버네티스 흉내. 지운 Job 의 파드는 slow 번 더 보인다. gate 에 든 Job 은 다 깔고 ConfigMap 을 기다린다.

    지켜야 할 차례를 어기면 그 자리에서 실패한다: 규칙 둘이 든 뒤에만 Job, 여는 규칙이 없어진 뒤에만 ConfigMap,
    파드가 다 내려간 뒤에만 막는 규칙 지우기."""

    def __init__(self):
        self.jobs, self.pods, self.made, self.asked = {}, {}, [], []
        self.slow, self.refuse, self.lose_answer = 0, None, False
        self.rules, self.maps, self.gate, self.refuse_kind, self.change_rule = {}, {}, set(), None, None

    def __call__(self, request):
        path, method = request.url.path, request.method
        self.asked.append((method, path))
        if self.refuse:
            return httpx.Response(self.refuse)
        assert "/namespaces/room-1/" in path
        kind, *rest = path.split("/namespaces/room-1/")[1].split("/")
        if kind == self.refuse_kind and method == "POST":
            return httpx.Response(403)
        if kind in ("networkpolicies", "configmaps"):
            return self.small(kind, method, rest, request)
        if method == "POST":
            job = json.loads(request.content)
            name = job["metadata"]["name"]
            assert {name, f"{name}-open"} <= self.rules.keys()
            self.jobs[name], self.pods[name] = "running", 1 + self.slow
            self.made.append(job)
            if self.lose_answer:
                raise httpx.ReadTimeout("답이 늦음")
            return httpx.Response(201, json=job)
        if method == "DELETE":
            found = self.jobs.pop(rest[0], None)
            return httpx.Response(200 if found else 404, json={})
        if kind == "jobs" and rest:
            if rest[0] not in self.jobs:
                return httpx.Response(404)
            ended = {"done": "Complete", "failed": "Failed"}.get(self.jobs[rest[0]])
            return httpx.Response(200, json={"status": {"conditions": [{"type": ended, "status": "True"}] if ended else None}})
        if rest and rest[-1] == "log":
            pod = next(j for j in self.made if j["metadata"]["name"] == rest[0])["spec"]["template"]["spec"]
            if request.url.params["container"] not in {c["name"] for c in pod["initContainers"] + pod["containers"]}:
                return httpx.Response(400)
            if request.url.params["container"] != "run-pypi":
                return httpx.Response(200, text="")
            return httpx.Response(200, text="\x1b[31m작은 도구 1.0: 설치하고 불러옴\n")
        name = request.url.params["labelSelector"].removeprefix("fogmap.run=")
        if kind == "pods" and name in self.pods and name not in self.jobs:
            self.pods[name] -= 1
            if self.pods[name] <= 0:
                del self.pods[name]
        have = {"jobs": self.jobs, "pods": self.pods}.get(kind, {})
        waiting = [{"name": "close", "state": {"waiting": {"reason": "CreateContainerConfigError"}}}] if name in self.gate and name not in self.maps else []
        return httpx.Response(200, json={"items": [{"metadata": {"name": name}, "status": {"initContainerStatuses": waiting}}] if name in have else []})

    def small(self, kind, method, rest, request):
        kept = self.rules if kind == "networkpolicies" else self.maps
        if method == "POST":
            body = json.loads(request.content)
            name = body["metadata"]["name"]
            assert body["metadata"]["labels"]["fogmap.run"] == name.removesuffix("-open")
            if kind == "configmaps":
                assert name in self.rules and f"{name}-open" not in self.rules
            elif self.change_rule:
                body = {**body, "spec": self.change_rule(body["spec"])}
            return httpx.Response(409 if name in kept else 201, json=kept.setdefault(name, body))
        if method == "DELETE":
            assert rest[0].endswith("-open") or kind == "configmaps" or rest[0] not in self.pods, "파드가 있는데 막는 규칙을 지움"
            return httpx.Response(200 if kept.pop(rest[0], None) else 404, json={})
        if rest:
            return httpx.Response(200, json=kept[rest[0]]) if rest[0] in kept else httpx.Response(404)
        name = request.url.params["labelSelector"].removeprefix("fogmap.run=")
        return httpx.Response(200, json={"items": [{"metadata": {"name": n}} for n in kept if n.removesuffix("-open") == name]})


@pytest.fixture
def room(monkeypatch):
    fake = Room()
    monkeypatch.setattr(k8s, "transport", httpx.MockTransport(fake))
    monkeypatch.setenv("FOGMAP_K8S_NAMESPACE", "room-1")
    monkeypatch.setattr(trial_runner, "_missing", {})
    monkeypatch.setattr(trial_runner, "_no_base", {})
    monkeypatch.setenv("FOGMAP_TRIAL_EXAMPLE", "on")
    monkeypatch.setattr(scans, "run_next", lambda: False)
    return fake


@pytest.fixture
def me(demo, call, room):
    """시연 셋업 두 판의 검사가 꾸러미를 가리키게 해 둔다."""
    sbom = {"main": {"registry": "pypi", "name": "small-tool", "version": "1.0"}}
    with demo.tx() as t:
        t.run("UPDATE file_blob SET body = %s WHERE media_type = 'application/json'", json.dumps(sbom))
    return call(Principal("session", N + 1))


@pytest.fixture
def limits(call, demo):
    """운영자가 설정 화면에서 넣는 것과 같은 길."""
    boss = call(Principal("session", N + 2, "operator"))

    def put(**change):
        assert boss.put("/admin/settings", {**LIMITS, **change}).status_code == 200
    return put


def rows(db, sql, *args):
    with db.read() as r:
        return r.all(sql, *args)


def start(me, setup=SETUP):
    r = me.post(f"/setups/{setup}/trials")
    assert r.status_code == 202, r.text
    return r.json()["trial_id"]


def expire(demo, trial):
    with demo.tx() as t:
        t.run("UPDATE trial_run_detail SET expires_at = %s WHERE trial_id = %s", demo.now() - timedelta(seconds=1), trial)


def leftovers(demo, room, trial):
    [row] = rows(demo, "SELECT t.status, t.stopped_at, d.residual_count, d.residual_checked_at FROM trial_run t "
                       "JOIN trial_run_detail d ON d.trial_id = t.trial_id WHERE t.trial_id = %s", trial)
    assert row["status"] == "stopped" and row["stopped_at"] and row["residual_checked_at"]
    assert not room.jobs and not room.pods and not room.rules and not room.maps
    return row["residual_count"]


@pytest.mark.parametrize("scanned", [True, False])
def test_unscanned_or_failed_setup_never_makes_a_job(me, demo, room, limits, scanned):
    limits()
    if not scanned:
        with demo.tx() as t:
            t.run("DELETE FROM scan_result WHERE setup_id = %s", LOCKED)
    r = me.post(f"/setups/{LOCKED}/trials")
    assert (r.status_code, r.json()["gate_id"]) == (409, "G5")
    assert {a["kind"] for a in r.json()["next_actions"]} == {"self"}
    trial_runner.run_once()
    assert room.made == [] and rows(demo, "SELECT 1 AS x FROM trial_run WHERE setup_id = %s", LOCKED) == []


def test_locked_until_the_operator_sets_every_limit(me, demo, room, limits):
    limits(**{"trial.memory": None})
    r = me.post(f"/setups/{SETUP}/trials")
    assert (r.status_code, r.json()["gate_id"], r.json()["variant"]) == (409, "G6", "unset")
    assert {a["kind"] for a in r.json()["next_actions"]} == {"bypass"}
    me.post(f"/setups/{SETUP}/trials")
    kept = "SELECT t.status, d.switched_to_download_at FROM trial_run t JOIN trial_run_detail d ON d.trial_id = t.trial_id"
    assert rows(demo, kept + " WHERE t.setup_id = %s", SETUP) == [{"status": "blocked_resource", "switched_to_download_at": None}]
    assert me.post(f"/setups/{SETUP}/download").status_code == 200
    assert rows(demo, kept + " WHERE t.setup_id = %s", SETUP)[0]["switched_to_download_at"]
    trial_runner.run_once()
    assert room.made == []
    limits()
    start(me)
    trial_runner.run_once()
    assert len(room.made) == 1


def test_job_is_small_and_has_no_token(me, room, limits):
    limits()
    trial = start(me)
    assert start(me) == trial  # 두 번 눌러도 하나
    trial_runner.run_once()
    trial_runner.run_once()
    [job] = room.made
    pod = job["spec"]["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False and "serviceAccountName" not in pod
    assert job["spec"]["activeDeadlineSeconds"] == 600 and job["spec"]["ttlSecondsAfterFinished"]
    assert job["metadata"]["labels"] == {"fogmap.run": job["metadata"]["name"], "fogmap.owner": str(N + 1)}
    [box] = pod["containers"]
    assert [c["name"] for c in pod["initContainers"]] == ["fence", "pypi", "close"] and box["name"] == "run-pypi"
    assert box["image"] == layers.image() and box["imagePullPolicy"] == "Never"  # 이 이름은 창고에 없어 남의 것을 받아 오면 안 된다
    assert box["command"][-1] == "small-tool==1.0" and box["resources"]["limits"] == {"cpu": "500m", "memory": "512Mi"}
    shown = me.get(f"/trials/{trial}").json()
    assert (shown["status"], shown["residual_count"]) == ("pending", None) and shown["expires_at"]


def test_finished_job_leaves_its_result_and_nothing_else(me, demo, room, limits):
    limits()
    room.slow = 2
    trial = start(me)
    trial_runner.run_once()
    room.jobs = dict.fromkeys(room.jobs, "done")
    trial_runner.run_once()
    half = me.get(f"/trials/{trial}").json()
    assert (half["status"], half["residual_count"]) == ("pending", 3)  # 파드가 아직 내려가는 중이라 규칙 둘도 남김
    for _ in range(3):
        trial_runner.run_once()
    assert leftovers(demo, room, trial) == 0
    assert me.get(f"/trials/{trial}").json()["result"] == "통과 - 부품을 모두 깔고 불러옴\n작은 도구 1.0: 설치하고 불러옴"


FOUND = "작은 도구 1.0: 설치하고 불러옴"


@pytest.mark.parametrize("said, head", [
    ('{"found": 1}\n== 예제 끝 == 0', "통과 - 첫 작업 예제가 돌았고 기대한 결과가 나옴"),
    ('{"found": 0}\n== 예제 끝 == 0', "설치는 됨. 첫 작업 예제는 돌았지만 결과가 기대와 다름(found 가 0, 기대는 1)"),
    ("아무 말\n== 예제 끝 == 0", "설치는 됨. 첫 작업 예제는 돌았지만 결과가 기대와 다름(결과를 찍지 않음)"),
    ("KeyError\n== 예제 끝 == 1", "설치는 됨. 첫 작업 예제가 도중에 멈춤"), ("\n== 예제 끝 == late", "설치는 됨. 첫 작업 예제가 시간 안에 끝나지 않음")])
def test_first_task_is_told_apart_from_installing(me, demo, room, limits, monkeypatch, said, head):
    limits()
    trial = start(me)
    trial_runner.run_once()
    room.gate.update(room.jobs)
    trial_runner.run_once()
    assert "small-tool" in room.maps[room.made[0]["metadata"]["name"]]["data"]["pypi"]
    monkeypatch.setattr(k8s, "logs", lambda _, box, __: "" if box != "run-pypi" else f"{FOUND}\n== 예제 시작 ==\n{said}\n")
    room.jobs = dict.fromkeys(room.jobs, "done")
    trial_runner.run_once()
    got = me.get(f"/trials/{trial}").json()
    assert got["checked"] == "example" and got["result"].splitlines()[0] == head
    assert "첫 작업 예제: 연습용 예제" in got["result"] and got["result"].endswith("설치 확인\n" + FOUND)


@pytest.mark.parametrize("value", [None, "", "off", "1"])
def test_example_does_not_run_unless_turned_on(me, demo, room, limits, monkeypatch, value):
    """처음 값은 끔. 예제가 이미 써져 있어도 파드에 넘기지 않고 설치 확인으로 보인다."""
    from fogmap_web.modules.m10_setups import example

    monkeypatch.delenv("FOGMAP_TRIAL_EXAMPLE") if value is None else monkeypatch.setenv("FOGMAP_TRIAL_EXAMPLE", value)
    example.ensure(SETUP)
    assert rows(demo, "SELECT 1 AS x FROM setup_example")
    limits()
    trial = start(me)
    trial_runner.run_once()
    room.gate.update(room.jobs)
    trial_runner.run_once()
    [gate] = room.maps.values()
    assert gate["data"] == {"go": "1", "pypi": "", "npm": ""}
    room.jobs = dict.fromkeys(room.jobs, "done")
    trial_runner.run_once()
    got = me.get(f"/trials/{trial}").json()
    assert got["checked"] == "install" and got["result"].startswith("통과 - 부품을 모두 깔고 불러옴")
    assert got["result"].endswith("설치만 확인함. 첫 작업 예제는 내려받은 묶음에서 돌려 볼 수 있음")


def test_without_an_example_it_says_only_installed(me, demo, room, limits, monkeypatch):
    from fogmap_web.integrations.llm.fake import REPLIES

    monkeypatch.setitem(REPLIES, "first_example", lambda _: {"possible": True, "title": "", "explain": "", "code": "def (", "expect": []})
    limits()
    trial = start(me)
    trial_runner.run_once()
    room.jobs = dict.fromkeys(room.jobs, "done")
    trial_runner.run_once()
    got = me.get(f"/trials/{trial}").json()
    assert got["checked"] == "install" and got["result"].endswith("첫 작업 예제를 만들지 못해 설치만 확인함")


@pytest.mark.parametrize("code, want", [("print('{\"a\": 1}')", ['{"a": 1}', "== 예제 끝 == 0"]), ("raise SystemExit('틀림')", ["틀림", "== 예제 끝 == 1"]),
                                        ("while True: pass", ["== 예제 끝 == late"])])
def test_the_script_in_the_pod_runs_the_example(tmp_path, code, want):
    """파드 안의 글을 이 PC 에서 그대로 돌린다. 설치만 건너뛴다."""
    here = tmp_path.as_posix()
    script = trial_runner.CHECK.replace("/work", here).replace("timeout=120", "timeout=2")
    ran = subprocess.run([sys.executable, "-c", script], env={**os.environ, "FOGMAP_EXAMPLE": code, "PYTHONIOENCODING": "utf-8"},
                         capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert ran.returncode == 0, ran.stderr
    assert [line for line in ran.stdout.splitlines() if line] == ["== 예제 시작 ==", *want]


def env_of(job):
    return {e["name"]: e["value"] for e in box_of(job, "pypi")["env"]}


def box_of(job, name):
    pod = job["spec"]["template"]["spec"]
    return next(c for c in [*pod["initContainers"], *pod["containers"]] if c["name"] == name)


def test_without_the_general_image_it_starts_from_blank(me, demo, room, limits, monkeypatch):
    """범용 이미지가 서버에 없으면 지우고, 같은 체험을 빈 파이썬에서 다시 띄우고, 그렇게 했다고 결과에 남긴다."""
    limits()
    room.slow = 2  # 지운 파드가 바로 내려가지 않음
    trial = start(me)
    trial_runner.run_once()
    assert env_of(room.made[0])["FOGMAP_FROM"].startswith("범용 이미지")
    monkeypatch.setattr(k8s, "image_missing", lambda name: name == room.made[0]["metadata"]["name"])
    for _ in range(5):
        trial_runner.run_once()
    first, second = room.made
    for each in ("fence", "pypi", "close", "run-pypi"):
        assert box_of(second, each)["image"] == layers.BLANK and "imagePullPolicy" not in box_of(second, each)
    assert list(room.jobs) == [second["metadata"]["name"]]
    assert "빈 파이썬에서 시작함" in env_of(second)["FOGMAP_FROM"]
    [only] = json.loads(env_of(second)["FOGMAP_LAYERS"])
    assert [(p["name"], p["version"]) for p in only["locked"]] == [("small-tool", "1.0")]
    assert me.get(f"/trials/{trial}").json()["status"] == "pending"


@pytest.mark.parametrize("where, reason, want", [("containerStatuses", "ErrImageNeverPull", True), ("initContainerStatuses", "ImagePullBackOff", True),
                                                 ("containerStatuses", "ContainerCreating", False)])
def test_how_a_missing_image_looks(monkeypatch, where, reason, want):
    monkeypatch.setenv("FOGMAP_K8S_NAMESPACE", "room-1")
    pod = {"status": {where: [{"state": {"waiting": {"reason": reason}}}]}}
    monkeypatch.setattr(k8s, "transport", httpx.MockTransport(lambda _: httpx.Response(200, json={"items": [pod]})))
    assert k8s.image_missing("x") is want


def test_ended_by_hand(me, demo, room, limits):
    limits()
    trial = start(me)
    trial_runner.run_once()
    assert me.delete(f"/trials/{trial}").status_code == 200
    trial_runner.run_once()
    assert leftovers(demo, room, trial) == 0
    again = me.delete(f"/trials/{trial}").json()
    assert (again["status"], again["residual_count"]) == ("stopped", 0)


def test_ended_before_launch_makes_nothing(me, demo, room, limits):
    limits()
    trial = start(me)
    assert me.delete(f"/trials/{trial}").json()["status"] == "stopped"
    trial_runner.run_once()
    assert room.made == [] and leftovers(demo, room, trial) == 0


def test_expired(me, demo, room, limits):
    limits()
    trial = start(me)
    trial_runner.run_once()
    trial_runner.run_once()
    assert room.jobs  # 만료 전에는 그대로
    expire(demo, trial)
    trial_runner.run_once()
    assert leftovers(demo, room, trial) == 0


def test_worker_replaced_right_after_launch(me, demo, room, limits, monkeypatch):
    """만들라고 보낸 뒤 답을 못 받고 파드가 바뀌어도, 다음 worker 가 이름으로 찾아 지운다."""
    limits()
    trial = start(me)
    room.lose_answer = True
    trial_runner.run_once()
    monkeypatch.setattr(trial_runner, "_missing", {})  # 새 프로세스
    assert len(room.jobs) == 1 and me.get(f"/trials/{trial}").json()["status"] == "pending"
    expire(demo, trial)
    trial_runner.run_once()
    assert leftovers(demo, room, trial) == 0 and len(room.made) == 1


def test_job_that_never_appeared_is_closed(me, demo, room, limits, monkeypatch):
    limits()
    trial = start(me)
    trial_runner.run_once()
    room.jobs.clear(), room.pods.clear()
    trial_runner.run_once()
    assert me.get(f"/trials/{trial}").json()["status"] == "pending"  # 다른 worker 가 막 만드는 중일 수 있음
    monkeypatch.setattr(trial_runner, "MISSING_SECONDS", 0)
    trial_runner.run_once()
    assert leftovers(demo, room, trial) == 0


def test_refused_by_the_room_locks_and_opens_download(me, demo, room, limits):
    limits()
    room.refuse = 403
    trial = start(me)
    trial_runner.run_once()
    assert me.get(f"/trials/{trial}").json()["status"] == "blocked_resource"
    me.post(f"/setups/{SETUP}/download")
    assert rows(demo, "SELECT switched_to_download_at AS at FROM trial_run_detail WHERE trial_id = %s", trial)[0]["at"]


def test_room_down_keeps_the_trial_for_later(me, demo, room, limits):
    limits()
    trial = start(me)
    trial_runner.run_once()
    expire(demo, trial)
    room.refuse = 500
    trial_runner.run_once()
    assert me.get(f"/trials/{trial}").json()["status"] == "pending"
    room.refuse = None
    trial_runner.run_once()
    assert leftovers(demo, room, trial) == 0


def test_no_more_than_the_limit_at_once(me, demo, room, limits):
    limits()
    me.patch(f"/setups/{LOCKED}", {"ops": [{"op": "exclude", "candidate_id": N + 54}]})
    trial = start(me)
    r = me.post(f"/setups/{LOCKED}/trials")
    assert (r.status_code, r.json()["gate_id"], r.json()["variant"]) == (409, "G6", "resource")
    me.delete(f"/trials/{trial}")
    start(me, LOCKED)


def test_part_that_fails_between_request_and_launch(me, demo, room, limits):
    limits()
    trial = start(me)
    with demo.tx() as t:
        t.insert("scan_result", scan_id=t.next_id("scan_result"), setup_id=SETUP, candidate_id=N + 51, vuln_found=True,
                 passed=False, fail_reason="뒤늦게 찾음", scanned_at=demo.now())
    trial_runner.run_once()
    assert room.made == [] and me.get(f"/trials/{trial}").json()["status"] == "blocked_vuln"


def test_nothing_to_run_is_refused(me, demo, room, limits):
    limits()
    with demo.tx() as t:
        t.run("UPDATE file_blob SET body = '{}' WHERE media_type = 'application/json'")
    r = me.post(f"/setups/{SETUP}/trials")
    assert r.status_code == 409 and "gate_id" not in r.json()


def test_only_the_worker_reaches_the_room():
    """화면과 모듈은 방 안 명령을 부르지 않는다(결정 056)."""
    root = Path(fogmap_web.__file__).parent
    for path in root.rglob("*.py"):
        where = path.relative_to(root).parts
        if where[0] == "worker" or where == ("integrations", "k8s.py"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [getattr(node, "module", None) or "", *(a.name for a in node.names)]
                assert not any(n.split(".")[-1] == "k8s" for n in names) or where[:2] == ("modules", "m15_release"), path


# --- 체험에 맞게 줄인 것을 보이기 ------------------------------------------------

LEFT = f"{trial_runner.SKIPPED}(받을 것이 3.0GB, 한 체험의 한도는 400MB)"
TOLD = f"big-kit: {trial_runner.SKIPPED}"


@pytest.mark.parametrize("lines, state, want", [
    (f"{FOUND}\nbig-kit 1.0: {LEFT}\n첫 작업 예제는 체험에서 뺀 부품(big_kit)을 써서 돌리지 않고 설치만 확인함", "done",
     ["통과 - 뺀 것 말고는 모두 깔고 불러옴", TOLD]),
    (f"small 1.0: 설치하고 불러옴\nbig-kit 1.0: {LEFT}\n== 예제 시작 ==\n{{\"found\": 1}}\n== 예제 끝 == 0", "done",
     ["통과 - 첫 작업 예제가 돌았고 기대한 결과가 나옴", TOLD]),
    (f"big-kit 1.0: {LEFT}", "done", ["돌려 본 것이 없음 - 고른 부품이 모두 체험에는 너무 큼", TOLD]),
    (f"small 1.0: 설치했지만 불러오지 못함(x)\nbig-kit 1.0: {LEFT}", "failed", ["실패 - 깔거나 불러오지 못한 부품이 있음", TOLD]),
    (f"small 1.0: 설치하고 불러옴\n== 예제 시작 ==\nbig-kit 1.0: {LEFT}\n{{\"found\": 1}}\n== 예제 끝 == 0", "done",
     ["통과 - 첫 작업 예제가 돌았고 기대한 결과가 나옴", ""])])  # 예제가 찍은 글은 우리 말로 치지 않는다
def test_what_the_trial_left_out_is_said_first(me, room, limits, monkeypatch, lines, state, want):
    limits()
    trial = start(me)
    trial_runner.run_once()
    monkeypatch.setattr(k8s, "logs", lambda _, box, __: lines if box == "run-pypi" else "")
    room.jobs = dict.fromkeys(room.jobs, state)
    trial_runner.run_once()
    assert me.get(f"/trials/{trial}").json()["result"].splitlines()[:2] == want


@pytest.mark.parametrize("code, runs", [("import json\nprint(1)", True), ("from big_kit.sub import x", False), ("def f():\n    import big_kit", False)])
def test_an_example_that_needs_what_was_left_out_does_not_run(tmp_path, code, runs):
    (tmp_path / "fit.json").write_text(json.dumps({"skipped": {"Big_Kit": "큼"}, "instead": {"other-kit": "packaging"}}), encoding="utf-8")
    script = trial_runner.CHECK.replace("/work", tmp_path.as_posix())
    ran = subprocess.run([sys.executable, "-c", script, "big-kit==1.0", "other-kit==1.0"], env={**os.environ, "FOGMAP_EXAMPLE": code, "PYTHONIOENCODING": "utf-8"},
                         capture_output=True, text=True, encoding="utf-8", timeout=30)
    said = ran.stdout.splitlines()
    assert ran.returncode == 0, ran.stderr
    assert said[0] == f"big-kit 1.0: {trial_runner.SKIPPED}(큼)" and said[1].endswith("설치하고 불러옴")  # 바꿔 깐 것을 불러 본다
    assert said[2] == "other-kit: 바꿔 돌림(packaging). 내려받는 셋업도 똑같이 바꿔 깖"
    assert ("== 예제 시작 ==" in said) is runs and any("(big_kit)" in line for line in said) is not runs


def test_what_the_general_image_has_is_not_fetched_again():
    """결정 072 의 셋째 조사에서 나온 셋업: 여섯 가운데 넷은 범용 이미지에 있다."""
    names = ["numpy", "matplotlib", "opencv-python", "pandas", "scipy", "ultralytics"]
    parts = [{"registry": "pypi", "name": n, "version": layers.pinned(n) or "1.0", "sha256": []} for n in names]
    sent = json.loads(trial_runner._python_env({"layers": layers.plan(parts), "python": layers.picked(parts)})["FOGMAP_LAYERS"])
    assert [p["name"] for layer in sent for p in layer["locked"]] == ["opencv-python", "ultralytics"]


def test_the_text_sent_to_the_pod_is_one_program():
    sent = trial_runner.INSTALL["pypi"][2]
    ast.parse(sent), ast.parse(trial_runner.CHECK + trial_runner.SERVE)
    assert "def put(" in sent and len(sent.encode()) < 100_000
