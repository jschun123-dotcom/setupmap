"""작은 환경 묶음을 컨테이너로 띄워 건강 확인까지 보는 검사(CT 첫걸음, 이슈 #85, 결정 022).

    python -m fogmap.up 띄우기정의.json --out 묶음폴더/ --result 결과.json --project 이름 [--dry-run]

끝 코드: 0 통과, 1 실패, 2 띄우기 정의를 읽을 수 없음, 3 건너뜀(도커를 쓸 수 없음. 실패로 숨기지 않음)

띄우기 정의에 "mode": "k8s-job"이 있으면 컴포즈 대신 쿠버네티스 Job으로 묶음의 첫 작업 예제를 한 번 돌려 기대 결과를
봄(이슈 #207, fogmap/up_k8s.py 머리말). --budget은 그 방식에서 쓰지 않음(예제의 시간 한도를 씀)

띄우기 정의(JSON). 경로는 이 파일이 있는 폴더 기준
    {"record": "record.jsonl", "definition": "definition.json",
     "probe_image": "curlimages/curl:8.24.0", "wait_seconds": 90,
     "checks": [{"service": "whoami", "port": 80, "path": "/health", "expect": 200}]}
- checks의 service는 묶음 정의의 run.service 가운데 하나
- probe_image: 건강 확인을 하는 작은 이미지(판 고정, latest 거부). 묶음과 같은 네트워크에 붙여 주소를 부름.
  호스트 포트를 열지 않아 공용 러너에서 다른 작업과 포트가 겹치지 않음
- wait_seconds: 건강 확인을 기다리는 최대 시간(1~300초)

순서(--dry-run은 명령만 보이고 아무것도 돌리지 않음)
  1. 도커 확인: docker version(서버까지), docker compose version. 건너뜀(끝 코드 3)은 확인된 사용 불가만:
     docker 명령 없음·권한 없음·데몬 연결 거부(기다린 뒤)·compose 플러그인 없음. TLS·설정 오류·원인 모를 시간 초과는 실패
     DOCKER_HOST가 없고 이름 docker가 풀리면(GitLab docker-in-docker 서비스) tcp://docker:2375를 씀
  2. 묶음 만들기: python -m fogmap.bundle build, 이어서 check --docker(docker compose config -q)
  3. 띄우기: docker compose -p 이름 -f 묶음폴더/docker-compose.yml up -d
  4. 건강 확인: 정해진 시간 안에 probe_image로 http://서비스:포트/경로 를 불러 기대한 상태 코드인지
  절대 기한 하나(시작 시각 + --budget, 기본 360초) 안에서 정리까지 끝남: 1~4는 정리 시간(CLEANUP 100초)을 뺀 시간
  안에서만, 정리 명령도 하나하나 그 기한까지 남은 시간으로 제한(남은 시간이 없으면 그 명령은 돌리지 않고 실패로 알림)
  5. 내리기: 3에 들어갔으면 결과와 상관없이 건강 확인 컨테이너(이름-probe)를 docker rm -f로 지우고
     docker compose -p 이름 down -v --remove-orphans. 이어서 이 이름의 컨테이너·네트워크·볼륨이 남았는지 확인(남으면 실패)
  결과: 사람이 읽는 한 줄(표준 출력 마지막 줄)과 기계가 읽는 결과 파일(--result)

지킬 것: 비밀값 없음(묶음 정의에 env가 있으면 거부: 값을 넣을 곳이 없음). 이름에 파이프라인 번호를 붙여 겹치지 않게.
"""

import argparse
import json
import math
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

from .bundle import ASSIGN_RE, SECRET_RES

PASSED, FAILED, SKIPPED = "passed", "failed", "skipped"
EXIT = {PASSED: 0, FAILED: 1, SKIPPED: 3}
SPEC_KEYS = {"record", "definition", "probe_image", "wait_seconds", "checks"}
CHECK_KEYS = {"service", "port", "path", "expect"}
PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
DIND_HOST = "tcp://docker:2375"
DOCKER_WAIT = 30          # docker-in-docker 서비스가 뜨기를 기다리는 시간(초)
TRY_EVERY = 3             # 건강 확인 사이 쉬는 시간(초)
BUDGET = 360              # 기본 전체 기한(초). 정리 시간까지 이 안에서 끝남
CLEANUP = 100             # 전체 기한 안에서 정리(지우기 20 + 내리기 40 + 남은 자원 확인 10×4)에 따로 남겨 두는 시간(초)
# 도커 확인에서 "건너뜀"으로 보는 것: 확인된 사용 불가만. 그 밖의 오류는 실패(허용 실패로 숨기지 않음)
# 데몬 연결 거부: 서버가 없거나 아직 안 뜸(docker-in-docker 서비스가 뜨는 중이면 기다림). TLS·인증서·이름 풀이·
# 설정 오류는 이 꼴이어도 건너뜀이 아님(BROKEN이 먼저). 원인 모를 시간 초과(124)도 실패
UNREACHABLE = re.compile(r"Cannot connect to the Docker daemon|connect: connection refused", re.I)
BROKEN = re.compile(r"x509|tls|certificate|no such host|invalid|unable to parse|context", re.I)
NO_PERMISSION = re.compile(r"permission denied while trying to connect|Got permission denied", re.I)
NO_SUCH = re.compile(r"No such container", re.I)
NO_COMPOSE = re.compile(r"'compose' is not a docker command|unknown command:? \"?compose", re.I)


class SpecError(Exception):
    pass


def load_spec(path):
    """띄우기 정의를 읽어 검사: (정의, 기록 경로, 묶음 정의 경로, 묶음 정의). 문제가 있으면 SpecError(문제 목록)."""
    try:
        with open(path, encoding="utf-8") as f:
            spec = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise SpecError([f"띄우기 정의를 읽을 수 없음: {e}"])
    if not isinstance(spec, dict):
        raise SpecError(["띄우기 정의가 JSON 객체가 아님"])
    problems = [f"모르는 칸 {k}" for k in sorted(set(spec) - SPEC_KEYS)]
    problems += [f"{k} 칸이 없음" for k in sorted(SPEC_KEYS - set(spec))]
    if problems:
        raise SpecError(problems)
    base = Path(path).resolve().parent
    rec, dfile = base / str(spec["record"]), base / str(spec["definition"])
    for label, p in (("기록", rec), ("묶음 정의", dfile)):
        if not p.is_file():
            problems.append(f"{label} 파일이 없음: {p}")
    img = spec["probe_image"]
    if not isinstance(img, str) or ":" not in img.rsplit("/", 1)[-1] or img.endswith(":latest"):
        problems.append(f"probe_image {img!r}는 판을 고정한 이미지여야 함(latest·판 없음 거부)")
    w = spec["wait_seconds"]
    if not (isinstance(w, int) and not isinstance(w, bool) and 1 <= w <= 300):
        problems.append(f"wait_seconds {w!r}는 1~300 사이 정수여야 함")
    defn = None
    if dfile.is_file():
        try:
            with open(dfile, encoding="utf-8") as f:
                defn = json.load(f)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            problems.append(f"묶음 정의를 읽을 수 없음: {e}")
    services = set()
    if isinstance(defn, dict):
        for c in defn.get("components") or []:
            r = c.get("run") if isinstance(c, dict) else None
            if isinstance(r, dict):
                services.add(r.get("service"))
                if r.get("env"):
                    problems.append(f"서비스 {r.get('service')}에 설정 이름(env)이 있음: 이 검사는 비밀값을 넣지 않음")
    checks = spec["checks"]
    if not isinstance(checks, list) or not checks:
        problems.append("checks는 비어 있지 않은 목록이어야 함")
        checks = []
    for i, c in enumerate(checks, 1):
        if not isinstance(c, dict) or set(c) != CHECK_KEYS:
            problems.append(f"checks {i}번은 service·port·path·expect 칸만 가진 객체여야 함")
            continue
        if defn is not None and c["service"] not in services:
            problems.append(f"checks {i}번의 서비스 {c['service']!r}가 묶음 정의의 run.service에 없음")
        if not (isinstance(c["port"], int) and not isinstance(c["port"], bool) and 1 <= c["port"] <= 65535):
            problems.append(f"checks {i}번의 port {c['port']!r}는 1~65535 정수여야 함")
        if not (isinstance(c["path"], str) and c["path"].startswith("/") and not re.search(r"\s", c["path"])):
            problems.append(f"checks {i}번의 path {c['path']!r}는 /로 시작하고 빈칸 없는 글이어야 함")
        if not (isinstance(c["expect"], int) and not isinstance(c["expect"], bool) and 100 <= c["expect"] <= 599):
            problems.append(f"checks {i}번의 expect {c['expect']!r}는 HTTP 상태 코드(100~599)여야 함")
    if problems:
        raise SpecError(problems)
    return spec, rec, dfile, defn


def run_cmd(cmd, timeout, env=None):
    """명령 하나를 돌려 (끝 코드, 출력). 실행 파일이 없으면 127, 시간이 넘으면 124."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=env)
    except FileNotFoundError as e:
        return 127, str(e)
    except subprocess.TimeoutExpired:
        return 124, f"{timeout}초 안에 끝나지 않음"
    return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()


def resolves(name):
    try:
        socket.gethostbyname(name)
        return True
    except OSError:
        return False


def docker_env(environ, resolve=resolves):
    """(돌릴 때 쓸 환경, 도커 접속 방식). DOCKER_HOST가 없고 docker 이름이 풀리면 docker-in-docker 서비스로 봄.
    접속 방식만 돌려줌: 러너가 준 DOCKER_HOST 원문(사용자 정보가 들 수 있음)은 결과·출력에 남기지 않음."""
    env = dict(environ)
    if env.get("DOCKER_HOST"):
        return env, "러너가 준 DOCKER_HOST"
    if resolve("docker"):
        env["DOCKER_HOST"] = DIND_HOST
        return env, "docker-in-docker 서비스"
    return env, "이 기계의 도커"


def redact(text, extra=()):
    """출력에서 인증정보 모양을 가림: 주소의 사용자 정보, 토큰·키 꼴, 비밀 이름에 값 대입, 그리고 extra 글(DOCKER_HOST 원문)."""
    for s in extra:
        if s:
            text = text.replace(s, "[가림]")
    text = re.sub(r"([A-Za-z][A-Za-z0-9+.-]*://)[^\s/@\"'<>]+@", r"\1[가림]@", text)
    for _, rx in SECRET_RES:
        text = rx.sub("[가림]", text)
    return ASSIGN_RE.sub(lambda m: f"{m.group(1)}=[가림]" if m.group(2) and not m.group(2).startswith("${") else m.group(0),
                         text)


class Up:
    """한 번의 띄우기 검사. run(cmd, timeout)과 sleep·clock을 바꿔 끼워 컨테이너 없이 순서를 시험한다."""

    def __init__(self, spec_path, out_dir, project, run=None, sleep=time.sleep, clock=time.monotonic,
                 environ=None, resolve=resolves, python=sys.executable, budget=BUDGET):
        self.spec_path, self.out_dir, self.project = spec_path, str(out_dir), project
        self.budget, self.run_deadline, self.end = budget, None, None
        self.env, self.where = docker_env(os.environ if environ is None else environ, resolve)
        self._run = run or (lambda cmd, timeout: run_cmd(cmd, timeout, self.env))
        self.sleep, self.clock, self.python = sleep, clock, python
        self.steps = []

    def step(self, name, cmd, timeout):
        start = self.clock()
        code, out = self._run(cmd, timeout)
        out = redact(out, (self.env.get("DOCKER_HOST", ""),) if self.env.get("DOCKER_HOST") != DIND_HOST else ())
        self.steps.append({"step": name, "command": cmd, "code": code,
                           "seconds": round(self.clock() - start, 1), "output": out[-2000:]})
        return code, out

    def lim(self, own):
        """명령 제한: 제 몫과 정리 시간 전까지 남은 시간 가운데 작은 것(적어도 1초)."""
        if self.run_deadline is None:
            return own
        return max(1, min(own, math.ceil(self.run_deadline - self.clock())))

    def clean_lim(self, own):
        """정리 명령 제한: 제 몫과 절대 기한까지 남은 시간 가운데 작은 것. 남은 시간이 1초 아래면 None(돌리지 않음)."""
        if self.end is None:
            return own
        left = math.floor(self.end - self.clock())
        return min(own, left) if left >= 1 else None

    def out_of_time(self):
        return self.run_deadline is not None and self.clock() >= self.run_deadline

    def leftovers(self):
        """내린 뒤 이 이름으로 남은 컨테이너·네트워크·볼륨. (문제 설명 또는 빈 글)."""
        lab = f"label=com.docker.compose.project={self.project}"
        found, broken = [], []
        for what, cmd in (("컨테이너", ["docker", "ps", "-aq", "--filter", lab]),
                          ("건강 확인 컨테이너", ["docker", "ps", "-aq", "--filter", f"name=^{self.probe_name}$"]),
                          ("네트워크", ["docker", "network", "ls", "-q", "--filter", lab]),
                          ("볼륨", ["docker", "volume", "ls", "-q", "--filter", lab])):
            lim = self.clean_lim(10)
            if lim is None:
                broken.append(f"{what}(기한 넘음)")
                continue
            code, out = self.step("left", cmd, lim)
            if code != 0:
                broken.append(what)
            elif out.split():
                found.append(f"{what} {len(out.split())}개")
        if found:
            return "남은 자원: " + ", ".join(found)
        if broken:
            return "남은 자원 확인 못 함: " + ", ".join(broken)
        return ""

    @property
    def probe_name(self):
        """건강 확인 컨테이너 이름. 컴포즈 관리 밖이라 이름으로 찾아 지움(네트워크 삭제를 막지 않게)."""
        return f"{self.project}-probe"

    def remove_probe(self):
        """건강 확인 컨테이너 강제 삭제(정리에서 한 번만). (지웠거나 없음이면 True, 출력)."""
        lim = self.clean_lim(20)
        if lim is None:
            return False, "정리 기한 넘음"
        code, out = self.step("probe-rm", ["docker", "rm", "-f", self.probe_name], lim)
        return code == 0 or NO_SUCH.search(out) is not None, out

    def compose(self, *args):
        return ["docker", "compose", "-p", self.project, "-f",
                os.path.join(self.out_dir, "docker-compose.yml"), *args]

    def docker_ready(self):
        """(상태, 이유). 상태 ok | skip(확인된 사용 불가) | fail(그 밖의 오류는 숨기지 않고 실패).
        서버에 닿지 않는 것은 docker-in-docker 서비스가 뜨기를 DOCKER_WAIT초까지 기다린 뒤 건너뜀."""
        deadline = self.clock() + DOCKER_WAIT
        if self.run_deadline is not None:
            deadline = min(deadline, self.run_deadline)
        while True:
            code, out = self.step("docker", ["docker", "version", "--format", "{{.Server.Version}}"], self.lim(20))
            if code == 0:
                break
            if code == 127:
                return "skip", "docker 명령이 없음"
            if NO_PERMISSION.search(out):
                return "skip", f"도커 서버 권한 없음({self.where})"
            if code == 124:
                return "fail", f"도커 확인이 시간 안에 끝나지 않음({self.where}, 원인 모름)"
            if BROKEN.search(out) or not UNREACHABLE.search(out):
                return "fail", f"도커 확인 오류: {_last(out, code)}"
            if self.clock() >= deadline:
                return "skip", f"도커 데몬 연결 거부({self.where})"
            self.sleep(max(0, min(TRY_EVERY, deadline - self.clock())))
        code, out = self.step("compose", ["docker", "compose", "version"], self.lim(20))
        if code == 0:
            return "ok", ""
        if NO_COMPOSE.search(out):
            return "skip", "docker compose 플러그인이 없음"
        return "fail", f"docker compose 확인 오류: {_last(out, code)}"

    def probe(self, c, probe_image, max_time=5):
        url = f"http://{c['service']}:{c['port']}{c['path']}"
        cmd = ["docker", "run", "--rm", "--name", self.probe_name, "--network", f"{self.project}_default", probe_image,
               "-sS", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", str(max_time), url]
        return url, cmd

    def health(self, spec):
        """checks를 차례로, 모두 합쳐 wait_seconds 안에. (통과했나, 설명).
        기한은 부르기 전과 뒤 모두 봄: 기한이 지난 뒤 받은 기대 코드도 통과가 아님. 명령 제한·쉬는 시간은 남은 시간 안에서."""
        deadline = self.clock() + spec["wait_seconds"]
        if self.run_deadline is not None:
            deadline = min(deadline, self.run_deadline)          # 전체 기한(정리 시간 앞)을 넘지 않음
        wait = max(0, round(deadline - self.clock()))
        done = []
        for c in spec["checks"]:
            got, out, code = None, "", None
            while True:
                left = deadline - self.clock()
                if left <= 0:
                    url = self.probe(c, spec["probe_image"])[0]
                    return False, f"{url} 가 {wait}초 안에 {c['expect']}로 답하지 않음(마지막: {got or out[-200:] or code or '부르지 못함'})"
                url, cmd = self.probe(c, spec["probe_image"], max(1, min(5, int(left))))
                code, out = self.step("health", cmd, max(1, math.ceil(left)))
                if code == 124:                          # 컨테이너가 남았을 수 있음: 다시 부르지 않고 정리에서 한 번 지움
                    return False, f"{url} 건강 확인 명령이 시간 안에 끝나지 않음"
                got = out.strip()[-3:] if code == 0 else None
                if self.clock() > deadline:
                    return False, f"{url} 가 {wait}초 안에 {c['expect']}로 답하지 않음(기한 뒤 받은 답: {got or code})"
                if got == str(c["expect"]):
                    done.append(f"{c['service']} {c['path']} {got}")
                    break
                self.sleep(max(0, min(TRY_EVERY, deadline - self.clock())))
        return True, ", ".join(done)

    def go(self):
        """검사 전체. 결과 dict(status, line, ...)."""
        start = self.clock()
        result = {"project": self.project, "spec": str(self.spec_path), "docker": self.where, "checks": []}
        try:
            spec, rec, dfile, _ = load_spec(self.spec_path)
        except SpecError as e:
            return self.finish(result, FAILED, "띄우기 정의 문제: " + "; ".join(e.args[0]), start, spec_error=True)
        result["checks"] = spec["checks"]
        self.end = start + self.budget                     # 절대 기한(정리 포함)
        self.run_deadline = self.end - CLEANUP
        state, why = self.docker_ready()
        if state == "skip":
            return self.finish(result, SKIPPED, f"건너뜀 — {why}", start)
        if state == "fail":
            return self.finish(result, FAILED, why, start)
        late = f"전체 기한({self.budget}초, 정리 {CLEANUP}초 포함)을 넘음"
        code, out = self.step("build", [self.python, "-m", "fogmap.bundle", "build", str(rec), str(dfile),
                                        self.out_dir], self.lim(120))
        if code != 0 or self.out_of_time():
            return self.finish(result, FAILED, f"묶음을 만들지 못함: {late if code == 0 else _last(out, code)}", start)
        code, out = self.step("config", [self.python, "-m", "fogmap.bundle", "check", str(rec), str(dfile),
                                         self.out_dir, "--docker"], self.lim(120))
        if code != 0 or self.out_of_time():
            return self.finish(result, FAILED, f"묶음 검사 실패: {late if code == 0 else _last(out, code)}", start)
        status, line = FAILED, "띄우는 중 멈춤"
        try:
            code, out = self.step("up", self.compose("up", "-d", "--quiet-pull"), self.lim(300))
            if code != 0:
                status, line = FAILED, f"컨테이너를 띄우지 못함: {_last(out, code)}"
            elif self.out_of_time():
                status, line = FAILED, f"컨테이너를 띄우지 못함: {late}"
            else:
                ok, why = self.health(spec)
                status, line = (PASSED, f"통과 — {why}") if ok else (FAILED, f"건강 확인 실패 — {why}")
            if status == FAILED and not self.out_of_time():
                self.step("logs", self.compose("logs", "--no-color", "--tail", "50"), self.lim(60))
        finally:
            # 정리는 남겨 둔 시간(CLEANUP) 안에서, 명령마다 절대 기한까지 남은 시간으로:
            # 컴포즈 밖 컨테이너부터 지워야 네트워크가 내려감. 지우기가 멈춰도 내리기는 제 몫으로 함
            rm_ok, rm_out = self.remove_probe()
            lim = self.clean_lim(40)
            code, out = (self.step("down", self.compose("down", "-v", "--remove-orphans", "--timeout", "10"), lim)
                         if lim is not None else (124, "정리 기한 넘음"))
            left = self.leftovers()
        if not rm_ok:
            status, line = FAILED, f"{line} / 건강 확인 컨테이너를 지우지 못함: {_last(rm_out, 1)}"
        if code != 0:
            status, line = FAILED, f"{line} / 내리기 실패: {_last(out, code)}"
        if left:
            status, line = FAILED, f"{line} / {left}"
        return self.finish(result, status, line, start)

    def finish(self, result, status, line, start, spec_error=False):
        result.update(status=status, line=f"묶음 띄우기 {line} ({round(self.clock() - start)}초)",
                      steps=self.steps)
        if spec_error:
            result["spec_error"] = True
        return result


def _last(out, code):
    """출력의 마지막 줄(없으면 끝 코드)."""
    return out.strip().splitlines()[-1] if out.strip() else str(code)


def exit_code(result):
    return 2 if result.get("spec_error") else EXIT[result["status"]]


def dry_run(spec_path, out_dir, project):
    """돌릴 명령을 순서대로(아무것도 돌리지 않음). 건강 확인·도커 확인은 한 번씩만 보임."""
    want = {f"http://{c['service']}:{c['port']}{c['path']}": str(c["expect"])
            for c in load_spec(spec_path)[0]["checks"]}
    seen = []

    def fake(cmd, timeout):
        seen.append(cmd)
        return 0, want.get(cmd[-1], "")
    Up(spec_path, out_dir, project, run=fake, sleep=lambda s: None, environ={}, resolve=lambda n: False).go()
    return seen


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.up", description="작은 환경 묶음을 띄워 건강 확인")
    ap.add_argument("spec", help="띄우기 정의(JSON)")
    ap.add_argument("--out", required=True, help="묶음을 만들 폴더")
    ap.add_argument("--result", help="결과 파일(JSON). 주지 않으면 쓰지 않음")
    ap.add_argument("--project", required=True, help="컴포즈 이름(소문자·숫자·_-, 파이프라인 번호를 붙임)")
    ap.add_argument("--budget", type=int, default=BUDGET,
                    help=f"전체 기한(초, 기본 {BUDGET}). 정리 시간 {CLEANUP}초를 포함. 러너 스크립트 시간 제한보다 짧게")
    ap.add_argument("--dry-run", action="store_true", help="돌릴 명령만 보이고 아무것도 돌리지 않음")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    if not PROJECT_RE.match(a.project):
        print(f"--project {a.project!r}는 소문자·숫자로 시작하는 소문자·숫자·_- 63자 이하여야 함", file=sys.stderr)
        return 2
    from . import up_k8s                  # 쿠버네티스 작업 방식(이슈 #207): 띄우기 정의의 "mode": "k8s-job"
    if up_k8s.is_k8s_spec(a.spec):
        return up_k8s.main(a)
    if not CLEANUP + 60 <= a.budget <= 3600:
        print(f"--budget {a.budget}는 {CLEANUP + 60}~3600초여야 함(정리 {CLEANUP}초 + 띄우기 시간)", file=sys.stderr)
        return 2
    if a.dry_run:
        try:
            load_spec(a.spec)
        except SpecError as e:
            for p in e.args[0]:
                print(f"거부: {p}")
            return 2
        for cmd in dry_run(a.spec, a.out, a.project):
            print(" ".join(cmd))
        return 0
    result = Up(a.spec, a.out, a.project, budget=a.budget).go()
    for s in result["steps"]:
        print(f"[{s['step']}] 끝 코드 {s['code']} ({s['seconds']}초): {' '.join(s['command'])}")
        if s["code"] != 0 and s["output"]:
            print("    " + s["output"][-600:].replace("\n", "\n    "))
    if a.result:
        os.makedirs(os.path.dirname(os.path.abspath(a.result)), exist_ok=True)
        with open(a.result, "w", encoding="utf-8", newline="\n") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
            f.write("\n")
    print(result["line"])
    return exit_code(result)


if __name__ == "__main__":
    sys.exit(main())
