"""띄우기 검사 계약(이슈 #85, 결정 022): 컨테이너 없이 가짜 실행기로 명령 순서와 결과를 본다.

- 도커를 쓸 수 없으면 건너뜀(끝 코드 3), 묶음 만들기·띄우기를 하지 않음
- 띄우기에 들어갔으면 결과와 상관없이 마지막에 내림
- 건강 확인은 정해진 시간 안에 기대한 상태 코드여야 통과
- 예시 묶음(examples/bundle-up)은 실제 fogmap.bundle build·check를 통과
"""

import json
import re
import sys
from pathlib import Path

import pytest

from fogmap import up
from fogmap.up import DIND_HOST, SpecError, Up, docker_env, exit_code, load_spec, main, run_cmd

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "examples" / "bundle-up" / "up.json"
URL = "http://whoami:80/health"


class Fake:
    """가짜 실행기와 시계. answers: 단계 이름 → (끝 코드, 출력) 목록(마지막 것을 계속 씀)."""

    def __init__(self, overrun=(), **answers):
        """overrun: 명령 제한을 넘겨도 끊지 않고 답을 그대로 돌려주는 단계(명령 제한이 듣지 않는 실행기 흉내)."""
        self.overrun = set(overrun)
        self.t = 0.0
        self.calls = []
        self.timeouts = []
        self.answers = answers

    def kind(self, cmd):
        if cmd[:2] == ["docker", "version"]:
            return "docker"
        if cmd[:3] == ["docker", "compose", "version"]:
            return "compose"
        if "fogmap.bundle" in cmd:
            return cmd[cmd.index("fogmap.bundle") + 1]
        if cmd[:2] == ["docker", "compose"]:
            return cmd[6]                                   # docker compose -p 이름 -f 파일 <up|down|logs>
        if cmd[:2] == ["docker", "run"]:
            return "health"
        if cmd[:3] == ["docker", "rm", "-f"]:
            return "rm"
        if cmd[:2] in (["docker", "ps"], ["docker", "network"], ["docker", "volume"]):
            return "left"
        raise AssertionError(cmd)

    def run(self, cmd, timeout):
        """답은 (끝 코드, 출력) 또는 (끝 코드, 출력, 걸린 초). 걸린 초가 명령 제한을 넘으면 124(시간 넘음)."""
        k = self.kind(cmd)
        self.calls.append(k)
        self.timeouts.append((k, timeout))
        a = self.answers.get(k, [(0, "200" if k == "health" else "")])
        ans = a.pop(0) if len(a) > 1 else a[0]
        took = ans[2] if len(ans) > 2 else 1
        if took > timeout and k not in self.overrun:
            self.t += timeout
            return 124, f"{timeout}초 안에 끝나지 않음"
        self.t += took
        return ans[0], ans[1]

    @property
    def core(self):
        """남은 자원 확인(left)을 뺀 순서."""
        return [c for c in self.calls if c != "left"]

    def sleep(self, s):
        self.t += s

    def clock(self):
        return self.t

    def go(self, tmp_path, spec=SPEC, project="fogmap-up-7-8", budget=up.BUDGET):
        u = Up(spec, tmp_path / "out", project, run=self.run, sleep=self.sleep, clock=self.clock,
               environ={}, resolve=lambda n: False, python="python", budget=budget)
        return u.go()


def test_pass_runs_steps_in_order_and_always_downs(tmp_path):
    f = Fake()
    r = f.go(tmp_path)
    assert f.calls == ["docker", "compose", "build", "check", "up", "health", "rm", "down"] + ["left"] * 4
    assert r["status"] == "passed" and exit_code(r) == 0
    assert r["line"].startswith("묶음 띄우기 통과 — whoami /health 200")
    assert [s["step"] for s in r["steps"]] == ["docker", "compose", "build", "config", "up", "health", "probe-rm",
                                               "down"] + ["left"] * 4


def test_compose_commands_use_project_name_and_bundle_file(tmp_path):
    r = Fake().go(tmp_path, project="fogmap-up-41-9")
    by = {s["step"]: s["command"] for s in r["steps"]}
    compose = str(tmp_path / "out" / "docker-compose.yml")
    assert by["up"] == ["docker", "compose", "-p", "fogmap-up-41-9", "-f", compose, "up", "-d", "--quiet-pull"]
    assert by["down"] == ["docker", "compose", "-p", "fogmap-up-41-9", "-f", compose,
                          "down", "-v", "--remove-orphans", "--timeout", "10"]
    # 건강 확인은 묶음 네트워크 안에서(호스트 포트를 열지 않음), 판 고정 이미지로
    assert by["health"][:8] == ["docker", "run", "--rm", "--name", "fogmap-up-41-9-probe",
                                "--network", "fogmap-up-41-9_default", "curlimages/curl:8.24.0"]
    assert by["probe-rm"] == ["docker", "rm", "-f", "fogmap-up-41-9-probe"]
    assert by["health"][-1] == URL
    assert by["config"][-1] == "--docker"


@pytest.mark.parametrize("answers, why", [
    ({"docker": [(127, "not found")]}, "docker 명령이 없음"),
    ({"docker": [(1, "Cannot connect to the Docker daemon at tcp://docker:2375. Is the docker daemon running?")]},
     "도커 데몬 연결 거부"),
    ({"docker": [(1, "error during connect: Get \"http://docker:2375/v1.47/version\": dial tcp 172.17.0.3:2375: "
                     "connect: connection refused")]}, "도커 데몬 연결 거부"),
    ({"docker": [(1, "permission denied while trying to connect to the Docker daemon socket")]}, "도커 서버 권한 없음"),
    ({"compose": [(1, "docker: 'compose' is not a docker command.")]}, "docker compose 플러그인이 없음"),
])
def test_skip_when_docker_unusable_without_building_or_starting(tmp_path, answers, why):
    f = Fake(**answers)
    r = f.go(tmp_path)
    assert r["status"] == "skipped" and exit_code(r) == 3
    assert r["line"].startswith(f"묶음 띄우기 건너뜀 — {why}")
    assert not {"build", "check", "up", "down"} & set(f.calls)


@pytest.mark.parametrize("answers, why", [
    ({"docker": [(1, "unknown flag: --format")]}, "도커 확인 오류: unknown flag: --format"),
    ({"docker": [(1, "Error response from daemon: client version 1.52 is too new")]}, "도커 확인 오류"),
    ({"compose": [(1, "invalid character in config.json")]}, "docker compose 확인 오류"),
    # TLS·인증서·이름 풀이 같은 설정 오류는 연결 거부 글이 섞여도 실패
    ({"docker": [(1, "error during connect: tls: failed to verify certificate: x509: certificate signed by "
                     "unknown authority")]}, "도커 확인 오류"),
    ({"docker": [(1, "Cannot connect to the Docker daemon at tcp://docker:2376: x509: certificate has expired")]},
     "도커 확인 오류"),
    ({"docker": [(1, "error during connect: dial tcp: lookup dock.example: no such host")]}, "도커 확인 오류"),
    ({"docker": [(1, "error during connect: something else")]}, "도커 확인 오류"),
    # 원인 모를 시간 초과
    ({"docker": [(124, "20초 안에 끝나지 않음")]}, "도커 확인이 시간 안에 끝나지 않음"),
])
def test_other_docker_errors_fail_not_skip(tmp_path, answers, why):
    """확인된 사용 불가가 아닌 오류는 건너뜀(허용 실패)으로 숨기지 않고 실패(끝 코드 1)."""
    f = Fake(**answers)
    r = f.go(tmp_path)
    assert r["status"] == "failed" and exit_code(r) == 1 and why in r["line"]
    assert not {"build", "check", "up", "down"} & set(f.calls)


def test_waits_for_docker_in_docker_server_before_skipping(tmp_path):
    f = Fake(docker=[(1, "Cannot connect to the Docker daemon"), (1, "dial tcp 172.17.0.3:2375: connect: connection refused"), (0, "29.10.2")])
    r = f.go(tmp_path)
    assert r["status"] == "passed" and f.calls[:4] == ["docker", "docker", "docker", "compose"]


def test_gives_up_on_docker_after_wait(tmp_path):
    f = Fake(docker=[(1, "Cannot connect to the Docker daemon")])
    r = f.go(tmp_path)
    assert r["status"] == "skipped"
    tries = f.calls.count("docker")
    assert 2 <= tries <= up.DOCKER_WAIT // up.TRY_EVERY + 2       # 시간 안에서 다시 해 보되 끝없이 하지 않음


def test_health_retries_until_expected_code(tmp_path):
    f = Fake(health=[(7, "connection refused"), (0, "503"), (0, "200")])
    r = f.go(tmp_path)
    assert r["status"] == "passed" and f.calls.count("health") == 3 and f.core[-1] == "down"


def test_late_success_after_deadline_is_not_pass(tmp_path):
    """90초를 넘겨 받은 200은 통과가 아님(기한을 성공에도 적용)."""
    f = Fake(overrun={"health"}, health=[(0, "500", 80), (0, "200", 30)])
    r = f.go(tmp_path)
    assert [s["code"] for s in r["steps"] if s["step"] == "health"] == [0, 0]   # 두 번째도 끊기지 않고 200을 받음
    assert "기한 뒤 받은 답: 200" in r["line"]
    assert r["status"] == "failed" and "건강 확인 실패" in r["line"] and "90초" in r["line"]
    assert f.core[-3:] == ["logs", "rm", "down"]


def test_health_command_limits_stay_within_remaining_time(tmp_path):
    f = Fake(health=[(7, "connection refused", 4)])
    r = f.go(tmp_path)
    assert r["status"] == "failed"
    limits = [s for k, s in f.timeouts if k == "health"]
    assert limits and all(1 <= s <= 90 for s in limits)
    assert limits == sorted(limits, reverse=True)                 # 남은 시간이 줄수록 제한도 줄어듦
    assert limits[0] == 90 and limits[-1] < 10                    # 첫 제한은 남은 시간 전부, 끝은 남은 만큼만
    probes = [s["command"] for s in r["steps"] if s["step"] == "health"]
    assert all(1 <= int(p[p.index("--max-time") + 1]) <= 5 for p in probes)


def test_health_timeout_fails_and_still_downs_with_logs(tmp_path):
    f = Fake(health=[(0, "500")])
    r = f.go(tmp_path)
    assert r["status"] == "failed" and exit_code(r) == 1
    assert "건강 확인 실패" in r["line"] and URL in r["line"] and "90초" in r["line"]
    assert f.core[-3:] == ["logs", "rm", "down"]
    assert f.t < 90 + 60                                          # 기다림이 wait_seconds 근처에서 끝남


def test_up_failure_still_downs(tmp_path):
    f = Fake(up=[(1, "pull access denied")])
    r = f.go(tmp_path)
    assert r["status"] == "failed" and "컨테이너를 띄우지 못함: pull access denied" in r["line"]
    assert "health" not in f.calls and f.core[-3:] == ["logs", "rm", "down"]


def test_timed_out_probe_fails_and_is_removed_once(tmp_path):
    """docker run이 시간을 넘기면 다시 부르지 않고 실패, 건강 확인 컨테이너는 정리에서 한 번만 지움."""
    f = Fake(health=[(0, "200", 10_000)])
    r = f.go(tmp_path)
    assert r["status"] == "failed" and "건강 확인 명령이 시간 안에 끝나지 않음" in r["line"]
    assert f.calls.count("health") == 1 and f.calls.count("rm") == 1
    assert f.core[-2:] == ["rm", "down"]


@pytest.mark.parametrize("slow", [
    {"up", "rm", "down", "left"},
    {"health", "rm", "down", "left"},
    {"rm"},
    {"down", "left"},
])
def test_cleanup_within_absolute_deadline(tmp_path, slow):
    """정리까지 포함해 시작 시각 + 기한 안에서 끝남. 지우기가 멈춰도 내리기와 남은 자원 확인은 돎."""
    f = Fake(**{k: [(0, "200" if k == "health" else "", 10_000)] for k in slow})
    r = f.go(tmp_path, budget=300)
    assert f.t <= 300
    assert r["status"] == "failed"
    assert f.calls.count("rm") == 1 and f.calls.count("down") == 1 and f.calls.count("left") == 4
    clean = [s for k, s in f.timeouts if k in ("rm", "down", "left")]
    assert sum(clean) <= up.CLEANUP


def test_cleanup_steps_not_run_when_no_time_left(tmp_path):
    """기한이 이미 지났으면(정리 앞 단계가 기한을 넘겨 버린 실행기) 정리 명령을 돌리지 않고 실패로 알림."""
    f = Fake(overrun={"up"}, up=[(0, "", 10_000)])
    r = f.go(tmp_path, budget=300)
    assert r["status"] == "failed"
    assert "rm" not in f.calls and "down" not in f.calls
    assert "정리 기한 넘음" in r["line"] and "남은 자원 확인 못 함" in r["line"]


@pytest.mark.parametrize("answer, ok", [
    ((0, "fogmap-up-7-8-probe"), True),
    ((1, "Error response from daemon: No such container: fogmap-up-7-8-probe"), True),
    ((1, "Error response from daemon: cannot remove container: device busy"), False),
])
def test_probe_removal_result(tmp_path, answer, ok):
    f = Fake(rm=[answer])
    r = f.go(tmp_path)
    assert f.core[-2:] == ["rm", "down"]
    assert (r["status"] == "passed") is ok
    if not ok:
        assert "건강 확인 컨테이너를 지우지 못함: Error response from daemon: cannot remove" in r["line"]


@pytest.mark.parametrize("answers, said", [
    ({"left": [(0, "3f2a1b\n")]}, "남은 자원: 컨테이너 1개"),
    ({"left": [(0, ""), (0, ""), (0, "net1\n"), (0, "")]}, "남은 자원: 네트워크 1개"),
    ({"left": [(0, ""), (0, ""), (0, ""), (0, "vol1\nvol2\n")]}, "남은 자원: 볼륨 2개"),
    ({"left": [(0, ""), (0, "p1\n"), (0, ""), (0, "")]}, "남은 자원: 건강 확인 컨테이너 1개"),
    ({"left": [(1, "Cannot connect")]}, "남은 자원 확인 못 함"),
])
def test_leftovers_after_down_fail_the_job(tmp_path, answers, said):
    f = Fake(**answers)
    r = f.go(tmp_path)
    assert r["status"] == "failed" and said in r["line"]


def test_leftover_checks_use_project_label_and_probe_name(tmp_path):
    r = Fake().go(tmp_path, project="fogmap-up-3-4")
    left = [s["command"] for s in r["steps"] if s["step"] == "left"]
    lab = "label=com.docker.compose.project=fogmap-up-3-4"
    assert left == [["docker", "ps", "-aq", "--filter", lab],
                    ["docker", "ps", "-aq", "--filter", "name=^fogmap-up-3-4-probe$"],
                    ["docker", "network", "ls", "-q", "--filter", lab],
                    ["docker", "volume", "ls", "-q", "--filter", lab]]


@pytest.mark.parametrize("slow", ["build", "check", "up", "health"])
def test_whole_run_ends_within_budget_with_cleanup_time(tmp_path, slow):
    """어느 단계가 끝없이 걸려도 정리까지 전체 기한 안에서 끝나고, 정리는 늘 함."""
    f = Fake(**{slow: [(0, "200" if slow == "health" else "", 10_000)]})
    r = f.go(tmp_path, budget=300)
    assert r["status"] == "failed"
    assert f.t <= 300
    if slow in ("up", "health"):
        assert f.core[-2:] == ["rm", "down"] and f.calls.count("left") == 4
    pre = [s for k, s in f.timeouts if k in ("docker", "compose", "build", "check", "up", "health", "logs")]
    assert all(s <= 300 - up.CLEANUP for s in pre)


def test_down_failure_turns_pass_into_fail(tmp_path):
    f = Fake(down=[(1, "network in use")])
    r = f.go(tmp_path)
    assert r["status"] == "failed" and "내리기 실패: network in use" in r["line"]


@pytest.mark.parametrize("step", ["build", "check"])
def test_bundle_failure_stops_before_starting(tmp_path, step):
    f = Fake(**{step: [(1, "거부: 무엇\n묶음을 만들지 않음: 문제 1개")]})
    r = f.go(tmp_path)
    assert r["status"] == "failed" and "up" not in f.calls and "down" not in f.calls


def test_runner_crash_still_downs(tmp_path):
    f = Fake()
    real = f.run

    def boom(cmd, timeout):
        if f.kind(cmd) == "health":
            f.calls.append("health")
            raise RuntimeError("러너가 끊김")
        return real(cmd, timeout)
    u = Up(SPEC, tmp_path / "out", "p1", run=boom, sleep=f.sleep, clock=f.clock, environ={}, resolve=lambda n: False)
    with pytest.raises(RuntimeError):
        u.go()
    assert f.core[-1] == "down"


# ---------------------------------------------------------------- 띄우기 정의

def _spec(tmp_path, **change):
    d = json.loads(SPEC.read_text(encoding="utf-8"))
    d.update(record=str(SPEC.parent / d["record"]), definition=str(SPEC.parent / d["definition"]))
    for k, v in change.items():
        if v is None:
            d.pop(k)
        else:
            d[k] = v
    p = tmp_path / "up.json"
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return p


def test_example_spec_loads():
    spec, rec, dfile, defn = load_spec(SPEC)
    assert rec.is_file() and dfile.is_file() and spec["checks"][0]["service"] == "whoami"


@pytest.mark.parametrize("change, said", [
    ({"extra": 1}, "모르는 칸 extra"),
    ({"checks": None}, "checks 칸이 없음"),
    ({"probe_image": "curlimages/curl:latest"}, "판을 고정한 이미지"),
    ({"probe_image": "curlimages/curl"}, "판을 고정한 이미지"),
    ({"wait_seconds": 0}, "1~300"),
    ({"wait_seconds": 301}, "1~300"),
    ({"wait_seconds": True}, "1~300"),
    ({"checks": []}, "비어 있지 않은 목록"),
    ({"checks": [{"service": "nope", "port": 80, "path": "/", "expect": 200}]}, "run.service에 없음"),
    ({"checks": [{"service": "whoami", "port": 0, "path": "/", "expect": 200}]}, "1~65535"),
    ({"checks": [{"service": "whoami", "port": 80, "path": "health", "expect": 200}]}, "/로 시작"),
    ({"checks": [{"service": "whoami", "port": 80, "path": "/a b", "expect": 200}]}, "/로 시작"),
    ({"checks": [{"service": "whoami", "port": 80, "path": "/", "expect": 99}]}, "100~599"),
    ({"checks": [{"service": "whoami", "port": 80, "path": "/"}]}, "칸만 가진 객체"),
    ({"record": "없는기록.jsonl"}, "기록 파일이 없음"),
])
def test_bad_spec_rejected(tmp_path, change, said):
    with pytest.raises(SpecError) as e:
        load_spec(_spec(tmp_path, **change))
    assert any(said in p for p in e.value.args[0]), e.value.args[0]


def test_definition_with_env_rejected(tmp_path):
    d = json.loads((SPEC.parent / "definition.json").read_text(encoding="utf-8"))
    d["components"][0]["run"]["env"] = ["SOME_KEY"]
    (tmp_path / "def.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(SpecError) as e:
        load_spec(_spec(tmp_path, definition=str(tmp_path / "def.json")))
    assert any("비밀값을 넣지 않음" in p for p in e.value.args[0])


def test_bad_spec_is_failure_exit_2_without_docker(tmp_path):
    f = Fake()
    r = f.go(tmp_path, spec=_spec(tmp_path, wait_seconds=0))
    assert r["status"] == "failed" and exit_code(r) == 2 and f.calls == []


# ---------------------------------------------------------------- 도커 위치

def test_docker_env_keeps_given_host_but_reports_only_the_mode():
    env, where = docker_env({"DOCKER_HOST": "tcp://ci:s3cretpw@dock.example:2376"}, resolve=lambda n: True)
    assert env["DOCKER_HOST"] == "tcp://ci:s3cretpw@dock.example:2376"
    assert where == "러너가 준 DOCKER_HOST"


def test_docker_env_uses_dind_service_when_name_resolves():
    env, where = docker_env({}, resolve=lambda n: n == "docker")
    assert env["DOCKER_HOST"] == DIND_HOST and where == "docker-in-docker 서비스"


def test_docker_env_local_otherwise():
    env, where = docker_env({"A": "1"}, resolve=lambda n: False)
    assert "DOCKER_HOST" not in env and env["A"] == "1"


def test_result_has_no_docker_host_or_credentials(tmp_path):
    """러너가 준 DOCKER_HOST 원문과 출력 속 인증정보는 결과(파일로 남는 것)에 들어가지 않음."""
    host = "tcp://ci:s3cretpw@dock.example:2376"
    f = Fake(up=[(1, f"error during connect to {host}: https://bob:hunter22@registry.example/v2/ denied\n"
                     "token=abcdef123456 ghp_" + "A" * 30)])
    u = Up(SPEC, tmp_path / "out", "p9", run=f.run, sleep=f.sleep, clock=f.clock,
           environ={"DOCKER_HOST": host}, resolve=lambda n: False, python="python")
    r = u.go()
    text = json.dumps(r, ensure_ascii=False)
    for secret in ("s3cretpw", "dock.example", "hunter22", "abcdef123456", "ghp_AAAA"):
        assert secret not in text, secret
    assert r["docker"] == "러너가 준 DOCKER_HOST" and "[가림]" in text and r["status"] == "failed"


@pytest.mark.parametrize("raw, gone, kept", [
    ("pull https://u:p4ss@reg.example/x failed", "p4ss", "reg.example/x"),
    ("API_TOKEN=zzz111 set", "zzz111", "API_TOKEN"),
    ("key sk-" + "b" * 24, "b" * 24, "key"),
    ("ref ${NASA_API_KEY} ok", None, "${NASA_API_KEY}"),
])
def test_redact(raw, gone, kept):
    out = up.redact(raw)
    assert kept in out and (gone is None or gone not in out)


def test_run_cmd_missing_program_is_127():
    assert run_cmd(["no-such-program-fogmap-85"], 5)[0] == 127


# ---------------------------------------------------------------- 명령

def test_dry_run_prints_order_without_running(tmp_path, capsys):
    assert main([str(SPEC), "--out", str(tmp_path / "o"), "--project", "fogmap-up-1-2", "--dry-run"]) == 0
    lines = capsys.readouterr().out.splitlines()
    heads = [ln.split()[1] if ln.startswith("docker ") else ln.split()[3] for ln in lines]
    assert heads == ["version", "compose", "build", "check", "compose", "run", "rm", "compose",
                     "ps", "ps", "network", "volume"]
    assert lines[4].endswith("up -d --quiet-pull") and "down -v" in lines[7]
    assert not (tmp_path / "o").exists()


@pytest.mark.parametrize("budget", [str(up.CLEANUP + 59), "3601"])
def test_bad_budget_exit_2(tmp_path, budget):
    assert main([str(SPEC), "--out", str(tmp_path / "o"), "--project", "p", "--budget", budget, "--dry-run"]) == 2


@pytest.mark.parametrize("name", ["Fogmap", "-x", "a b", "x" * 64, ""])
def test_bad_project_name_exit_2(tmp_path, name):
    assert main([str(SPEC), "--out", str(tmp_path / "o"), f"--project={name}", "--dry-run"]) == 2


def test_example_bundle_really_builds_and_checks(tmp_path):
    """build·check는 진짜로 돌리고 도커 명령만 가짜로(이 PC에서 컨테이너를 띄우지 않음)."""
    f = Fake()

    def mixed(cmd, timeout):
        if "fogmap.bundle" in cmd:
            f.calls.append(f.kind(cmd))
            return run_cmd([c for c in cmd if c != "--docker"], timeout)
        return f.run(cmd, timeout)
    u = Up(SPEC, tmp_path / "out", "fogmap-up-1-1", run=mixed, sleep=f.sleep, clock=f.clock,
           environ={}, resolve=lambda n: False, python=sys.executable)
    r = u.go()
    assert r["status"] == "passed", r
    compose = (tmp_path / "out" / "docker-compose.yml").read_text(encoding="utf-8")
    assert 'image: "traefik/whoami:v1.12.0"' in compose and "ports:" not in compose


# ---------------------------------------------------------------- CI 작업(결정 022 지킬 것)

def _rules(text, head):
    """.gitlab-ci.yml에서 head 블록(맨 앞 줄이 'head:') 바로 아래 rules의 if 글 목록."""
    lines = text.splitlines()
    i = lines.index(head + ":")
    out, inside = [], False
    for ln in lines[i + 1:]:
        if ln and not ln.startswith(" "):
            break
        if ln.strip() == "rules:":
            inside = True
            continue
        if inside:
            m = re.match(r"^\s+- if: (.+)$", ln)
            if not m:
                break
            out.append(m.group(1))
    return out


def _holds(cond, env):
    """GitLab 규칙 식 가운데 이 파일이 쓰는 꼴만: $A == "글" / $A == $B 를 && 로 이음. 다른 꼴이면 실패."""
    ok = True
    for part in cond.split("&&"):
        m = re.fullmatch(r'\s*\$(\w+) == (?:"([^"]*)"|\$(\w+))\s*', part)
        assert m, f"테스트가 모르는 규칙 꼴: {part}"
        right = m.group(2) if m.group(2) is not None else env.get(m.group(3))
        ok = ok and env.get(m.group(1)) == right
    return ok


def _runs(rules, env):
    return any(_holds(c, env) for c in rules)


MAIN = {"CI_DEFAULT_BRANCH": "main"}


@pytest.mark.parametrize("env, want", [
    ({"CI_PIPELINE_SOURCE": "push", "CI_COMMIT_BRANCH": "main"}, True),              # 기본 브랜치에 올라옴
    ({"CI_PIPELINE_SOURCE": "merge_request_event"}, True),                           # 병합 요청
    ({"CI_PIPELINE_SOURCE": "web", "CI_COMMIT_BRANCH": "ci/85"}, True),              # 수동 실행
    ({"CI_PIPELINE_SOURCE": "schedule", "CI_COMMIT_BRANCH": "main"}, False),         # 정기 실행 없음
    ({"CI_PIPELINE_SOURCE": "push", "CI_COMMIT_BRANCH": "ci/85"}, False),            # 다른 브랜치 push
    ({"CI_PIPELINE_SOURCE": "api", "CI_COMMIT_BRANCH": "main"}, False),
    ({"CI_PIPELINE_SOURCE": "trigger", "CI_COMMIT_BRANCH": "main"}, False),
    ({"CI_PIPELINE_SOURCE": "pipeline", "CI_COMMIT_BRANCH": "main"}, False),
])
def test_gitlab_run_conditions_decision_022(env, want):
    text = (ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")
    env = {**MAIN, **env}
    wf, job = _rules(text, "workflow"), _rules(text, "bundle-up")
    assert wf and job, "워크플로와 작업 모두에 rules가 있어야 함"
    assert (_runs(wf, env) and _runs(job, env)) is want


def _go_duration(s):
    """Go 시간 꼴(8m, 1m30s, 40s)을 초로."""
    assert re.fullmatch(r"(?:\d+h)?(?:\d+m)?(?:\d+s)?", s) and s, s
    n = dict((u, int(v)) for v, u in re.findall(r"(\d+)([hms])", s))
    return n.get("h", 0) * 3600 + n.get("m", 0) * 60 + n.get("s", 0)


def test_gitlab_job_follows_decision_022():
    text = (ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")
    job = text[text.index("\nbundle-up:"):]
    assert re.search(r"^  timeout: 10m$", job, re.M)
    assert "python3 -m fogmap.up examples/bundle-up/up.json" in job
    assert "${CI_PIPELINE_ID}" in job                                 # 겹치지 않는 이름
    after = re.search(r"after_script:\n((?:    .*\n)+)", job).group(1)  # 작업이 끊겨도 지우고 내림
    assert after.index('docker rm -f "${UP_PROJECT}-probe"') < after.index("down -v")
    assert re.search(r"exit_codes:\s*\[?\s*3", job)                   # 건너뜀은 경고(숨기지 않음)
    # 스크립트 + after_script 시간이 작업 시간(10분) 안: 그래야 시간이 넘어도 after_script가 내림
    dur = {k: _go_duration(re.search(rf"^    {k}: (\S+)$", job, re.M).group(1))
           for k in ("RUNNER_SCRIPT_TIMEOUT", "RUNNER_AFTER_SCRIPT_TIMEOUT")}
    assert dur["RUNNER_SCRIPT_TIMEOUT"] + dur["RUNNER_AFTER_SCRIPT_TIMEOUT"] < 600
    budget = int(re.search(r"--budget (\d+)", job).group(1))
    assert budget + 30 <= dur["RUNNER_SCRIPT_TIMEOUT"]                # fogmap.up이 러너보다 먼저 끝냄(설치 시간 여유)
    assert dur["RUNNER_AFTER_SCRIPT_TIMEOUT"] >= 60
    # after_script의 도커·파이썬 명령은 모두 timeout을 붙이고, 그 합이 after_script 시간 안
    cmds = [ln for ln in after.splitlines() if re.search(r"\b(?:docker|python3)\b", ln) and not ln.strip().startswith("#")]
    assert cmds and all(re.search(r"timeout \d+ (?:docker|python3)", ln) for ln in cmds), cmds
    assert sum(int(n) for n in re.findall(r"(?<!-)timeout (\d+) ", after)) <= dur["RUNNER_AFTER_SCRIPT_TIMEOUT"]
    assert 'name=^${UP_PROJECT}-probe$' in after                     # 건강 확인 컨테이너도 남았나 봄
    assert "when: always" in job                                      # 결과 파일은 실패해도 남김
