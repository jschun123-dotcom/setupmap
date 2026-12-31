"""띄우기 검사의 쿠버네티스 작업 방식: 묶음의 첫 작업 예제를 Job 하나로 한 번 돌려 기대 결과를 본다(이슈 #207).

    python -m fogmap.up 띄우기정의.json --out 묶음폴더/ --result 결과.json --project 이름 [--dry-run]
    (띄우기 정의에 "mode": "k8s-job" 이 있으면 이 방식. fogmap.up이 넘겨줌)

끝 코드: 0 통과, 1 실패, 2 띄우기 정의를 읽을 수 없음, 3 건너뜀(kubectl을 쓸 수 없음. 실패로 숨기지 않음)

띄우기 정의(JSON). 경로는 이 파일이 있는 폴더 기준
    {"mode": "k8s-job", "record": "record.jsonl", "definition": "definition.json", "namespace": "my-namespace"}
- definition은 형식 3 묶음 정의(첫 작업 예제 칸 example, fogmap/bundle_example.py)
- namespace: 돌릴 방(쿠버네티스 이름공간). 방은 만들지도 지우지도 않음

순서(--dry-run은 명령만 보이고 아무것도 돌리지 않음)
  1. kubectl 확인: kubectl version --client, kubectl auth can-i create jobs -n 방. 건너뜀(끝 코드 3)은 확인된 사용 불가만:
     kubectl 없음·권한 없음(no)·서버 연결 거부. 그 밖의 오류는 실패
  2. 묶음 만들기: python -m fogmap.bundle build, 이어서 check(폴더 대조)
  3. 만든 묶음(bundle.json, files/example/)에서 예제를 읽어 ConfigMap(예제 파일)과 Job 하나를 만듦(kubectl create)
     - initContainer install: 바탕 이미지에서 pip install --target /deps 고정 판 패키지(셸을 거치지 않음)
     - 본 컨테이너 example: 같은 이미지, 예제 명령 그대로, 작업 폴더 /work(빈 폴더)에 예제 파일을 하나씩 붙임
     - backoffLimit 0, activeDeadlineSeconds = 예제 시간 한도, ttlSecondsAfterFinished(검사가 죽어도 지워지게)
     - 만든 것마다 표시 fogmap.run=이름. 정리와 남은 것 확인은 이 이름·표시로만(방의 다른 것은 건드리지 않음)
  4. 기다리기: Job 상태를 짧게 거듭 조회해 완료(Complete) 또는 실패(Failed)까지, 예제 시간 한도 + 여유(GRACE) 안에서.
     kubectl wait --for=condition=complete 는 실패해도 끝나지 않아 쓰지 않음
  5. 로그와 시간: 지우기 전에 예제 컨테이너 로그를 받고(실패면 설치 로그도), Pod 상태에서 설치·실행 시간을 읽음
  6. 판정: 로그의 마지막 JSON 결과를 예제의 기대 결과(expect)와 견줌(bundle_example.judge). 완료이고 모두 맞아야 통과
  7. 정리: 3에 들어갔으면 결과와 상관없이 Job(Pod까지)·ConfigMap을 지우고, 이 표시로 남은 Job·ConfigMap·Pod가
     0개인지 확인(남으면 실패)
  결과: 사람이 읽는 한 줄(표준 출력 마지막 줄)과 결과 파일(--result). 결과 파일의 seconds에 걸린 시간
  (total 검사 전체 = 처음 성공까지, job 만들고 끝날 때까지, install 설치, run 예제 실행)
"""

import json
import math
import os
import re
import tempfile
import time
from pathlib import Path

from .bundle_example import judge, read_result
from .up import EXIT, FAILED, PASSED, SKIPPED, SpecError, redact, run_cmd

SPEC_KEYS = {"mode", "record", "definition", "namespace"}
NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,50}[a-z0-9])?$")      # Job·ConfigMap 이름(DNS-1123, 짧게)
LABEL = "fogmap.run"
GRACE = 180               # 예제 시간 한도 위에 이미지 받기·Pod 일정 잡기 여유(초)
POLL = 5                  # 상태 조회 사이(초)
TTL = 600                 # 검사가 정리하지 못해도 쿠버네티스가 지우는 때(끝난 뒤 초)
CONFIGMAP_LIMIT = 900 * 1024      # ConfigMap 한도 1 MiB 아래로
LEFT_TRIES = 18           # 지운 뒤 남은 것 확인을 몇 번까지(POLL초마다. 지우기 요청은 기다리지 않아 Pod가 끝나며 사라지는 시간)
API_PATH = {"job": "/apis/batch/v1/namespaces/{ns}/jobs/{name}",
            "configmap": "/api/v1/namespaces/{ns}/configmaps/{name}"}
REQUESTS = {"cpu": "1", "memory": "2Gi"}           # #202 파드와 같은 값
LIMITS = {"cpu": "2", "memory": "6Gi"}
# 서버가 분명히 거절한 답(만들어지지 않음)만. 그 밖의 실패는 만들어졌을 수 있다고 보고 다시 조회함(검토 3/3 지적 1:
# Error from server (Timeout)·(InternalError)·(ServiceUnavailable)는 서버에서 만들어진 뒤에도 올 수 있음)
SERVER_SAID = re.compile(r"Error from server \((?:AlreadyExists|Forbidden|Invalid|BadRequest|NotFound|Unauthorized|"
                         r"Conflict|RequestEntityTooLarge|UnsupportedMediaType|MethodNotAllowed)\)|"
                         r"error: error validating|error: unable to recognize", re.I)
FIND = 'jsonpath={range .items[*]}{.metadata.name} {.metadata.uid}{"\\n"}{end}'
UNREACHABLE = re.compile(r"Unable to connect to the server|connection refused|no such host", re.I)


def load_spec(path):
    """(정의, 기록 경로, 묶음 정의 경로). 문제가 있으면 SpecError(문제 목록)."""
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
    if spec["mode"] != "k8s-job":
        problems.append(f"mode {spec['mode']!r}가 k8s-job이 아님")
    ns = spec["namespace"]
    if not (isinstance(ns, str) and NAME_RE.match(ns)):
        problems.append(f"namespace {ns!r}가 쿠버네티스 이름(소문자·숫자·-)이 아님")
    base = Path(path).resolve().parent
    rec, dfile = base / str(spec["record"]), base / str(spec["definition"])
    for label, p in (("기록", rec), ("묶음 정의", dfile)):
        if not p.is_file():
            problems.append(f"{label} 파일이 없음: {p}")
    if dfile.is_file():
        try:
            with open(dfile, encoding="utf-8") as f:
                defn = json.load(f)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            problems.append(f"묶음 정의를 읽을 수 없음: {e}")
        else:
            if not (isinstance(defn, dict) and defn.get("format") in (3, 4) and isinstance(defn.get("example"), dict)
                    and "service" in defn["example"]):
                problems.append("묶음 정의가 첫 작업 예제 칸(example)이 있는 형식 3이 아님(형식 4는 바탕 이미지 service가 있는 예제만)")
    if problems:
        raise SpecError(problems)
    return spec, rec, dfile


def read_example(out_dir):
    """만든 묶음에서 예제: (예제 칸, 이미지, 설치할 패키지 [이름==판], 파일 {묶음 안 경로 뒤: 글}). 묶음 검사를 통과한 폴더."""
    with open(os.path.join(out_dir, "bundle.json"), encoding="utf-8") as f:
        b = json.load(f)
    ex = b["example"]
    comps = b["components"]
    image = next(c["run"]["image"] for c in comps if (c.get("run") or {}).get("service") == ex["service"])
    pk = {c["package"]["name"]: c["package"] for c in comps if c.get("package")}
    pkgs = [f"{n}=={pk[n]['version']}" for n in ex["packages"]]
    files = {}
    for p in ex["files"]:
        rel = p[len("files/example/"):]
        with open(os.path.join(out_dir, *p.split("/")), encoding="utf-8") as f:
            files[rel] = f.read()
    return ex, image, pkgs, files


def manifest(name, ex, image, pkgs, files, job_uid=None):
    """[ConfigMap, Job](쿠버네티스 목록 객체). 셸을 거치지 않음. job_uid를 주면 ConfigMap이 그 Job의 종속 자원
    (ownerReferences)이 되어, 검사가 죽어도 Job이 TTL로 지워질 때 함께 지워짐(검토 1/2 지적 2)."""
    labels = {LABEL: name, "app.kubernetes.io/managed-by": "fogmap-up"}
    keys = {rel: f"f{i}" for i, rel in enumerate(files)}             # ConfigMap 키에는 / 가 올 수 없음
    res = {"requests": dict(REQUESTS), "limits": dict(LIMITS)}
    mounts = [{"name": "work", "mountPath": "/work"}]
    mounts += [{"name": "example", "mountPath": f"/work/{rel}", "subPath": keys[rel], "readOnly": True}
               for rel in files]
    main = {"name": "example", "image": image, "command": list(ex["command"]), "workingDir": "/work",
            "env": [{"name": "PYTHONUNBUFFERED", "value": "1"}], "volumeMounts": mounts, "resources": res}
    volumes = [{"name": "work", "emptyDir": {}},
               {"name": "example", "configMap": {"name": name, "items": [{"key": k, "path": k} for k in keys.values()]}}]
    init = []
    if pkgs:
        init = [{"name": "install", "image": image,
                 "command": ["python", "-m", "pip", "install", "--no-cache-dir", "--disable-pip-version-check",
                             "--root-user-action=ignore", "--target", "/deps", *pkgs],
                 "volumeMounts": [{"name": "deps", "mountPath": "/deps"}], "resources": res}]
        main["env"].append({"name": "PYTHONPATH", "value": "/deps"})
        main["volumeMounts"].append({"name": "deps", "mountPath": "/deps", "readOnly": True})
        volumes.append({"name": "deps", "emptyDir": {}})
    pod = {"restartPolicy": "Never", "containers": [main], "volumes": volumes}
    if init:
        pod["initContainers"] = init
    cm_meta = {"name": name, "labels": labels}
    if job_uid:
        cm_meta["ownerReferences"] = [{"apiVersion": "batch/v1", "kind": "Job", "name": name, "uid": job_uid}]
    return {"apiVersion": "v1", "kind": "List", "items": [
        {"apiVersion": "v1", "kind": "ConfigMap", "metadata": cm_meta,
         "data": {keys[rel]: text for rel, text in files.items()}},
        {"apiVersion": "batch/v1", "kind": "Job", "metadata": {"name": name, "labels": labels},
         "spec": {"backoffLimit": 0, "activeDeadlineSeconds": ex["seconds"], "ttlSecondsAfterFinished": TTL,
                  "template": {"metadata": {"labels": labels}, "spec": pod}}}]}


# Pod 상태에서 컨테이너마다 "이름 시작 끝" 한 줄. Pod JSON 전체를 받으면 출력 가림(redact)이 serviceAccountToken 같은
# 칸을 비밀값 대입으로 보고 고쳐 JSON이 깨져서, 필요한 시각만 jsonpath로 받음
TIMES = ('jsonpath={range .items[*].status.initContainerStatuses[*]}{.name} {.state.terminated.startedAt} '
         '{.state.terminated.finishedAt}{"\\n"}{end}{range .items[*].status.containerStatuses[*]}{.name} '
         '{.state.terminated.startedAt} {.state.terminated.finishedAt}{"\\n"}{end}')


def pod_seconds(text):
    """TIMES 출력에서 (설치 초, 실행 초). 모르면 None."""
    from datetime import datetime
    got = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 3 or parts[0] in got:
            continue
        try:
            a, b = (datetime.strptime(x, "%Y-%m-%dT%H:%M:%SZ") for x in parts[1:])
        except ValueError:
            continue
        got[parts[0]] = (b - a).total_seconds()
    return got.get("install"), got.get("example")


class KubeJob:
    """한 번의 쿠버네티스 작업 검사. run(cmd, timeout)·sleep·clock을 바꿔 끼워 클러스터 없이 순서를 시험한다."""

    def __init__(self, spec_path, out_dir, project, run=None, sleep=time.sleep, clock=time.monotonic,
                 python=None, tmpdir=None, suffix=None):
        import secrets
        import sys
        # 실행마다 고유 이름(검토 1/2 지적 1): 같은 이름의 남의 자원과 부딪히지 않게. 지우기는 만든 UID와 같을 때만
        self.spec_path, self.out_dir, self.project = spec_path, str(out_dir), project
        self.name = f"{project}-{suffix or secrets.token_hex(3)}"
        self.owned = {}                            # 이 실행이 만든 것: 종류 → UID
        self.unsure = set()                        # 만들기 응답이 불확실한 종류
        self.tmp = None                            # 매니페스트·지우기 조건 파일을 두는 임시 폴더
        self._run = run or (lambda cmd, timeout: run_cmd(cmd, timeout))
        self.sleep, self.clock, self.python = sleep, clock, python or sys.executable
        self.tmpdir = tmpdir
        self.steps = []
        self.ns = None

    def step(self, name, cmd, timeout, keep=2000):
        start = self.clock()
        code, out = self._run(cmd, timeout)
        out = redact(out)
        self.steps.append({"step": name, "command": cmd, "code": code,
                           "seconds": round(self.clock() - start, 1), "output": out[-keep:] if keep else ""})
        return code, out

    def k(self, *args):
        return ["kubectl", "-n", self.ns, *args]

    def ready(self):
        """(상태, 이유). ok | skip(확인된 사용 불가) | fail."""
        code, out = self.step("kubectl", ["kubectl", "version", "--client"], 20)
        if code == 127:
            return "skip", "kubectl 명령이 없음(로그인 셸에서 돌렸는지 확인)"
        if code != 0:
            return "fail", f"kubectl 확인 오류: {_last(out, code)}"
        code, out = self.step("can-i", self.k("auth", "can-i", "create", "jobs"), 30)
        word = out.strip().splitlines()[-1].strip() if out.strip() else ""
        if code == 0 and word == "yes":
            return "ok", ""
        if word == "no":
            return "skip", f"방 {self.ns}에 Job을 만들 권한 없음"
        if UNREACHABLE.search(out):
            return "skip", f"쿠버네티스 서버에 닿지 않음: {_last(out, code)}"
        return "fail", f"권한 확인 오류: {_last(out, code)}"

    def wait(self, seconds):
        """Job이 끝날 때까지 조회: (Complete|Failed|None, 걸린 초)."""
        start = self.clock()
        deadline = start + seconds + GRACE
        q = '{.status.conditions[?(@.status=="True")].type}'
        while True:
            code, out = self.step("status", self.k("get", "job", self.name, "-o", f"jsonpath={q}"), 30)
            words = out.split() if code == 0 else []
            for w in ("Failed", "Complete"):
                if w in words:
                    return w, round(self.clock() - start, 1)
            if self.clock() >= deadline:
                return None, round(self.clock() - start, 1)
            self.sleep(max(0, min(POLL, deadline - self.clock())))

    def adopt(self, what):
        """만들기 결과가 불확실할 때(검토 2/2 지적 1): 이 실행의 고유 이름·표시로 다시 조회해, 있으면 이 실행이 만든
        것으로 owned에 적음. 이름 끝 무작위 6자와 표시가 모두 같은 것은 이 실행만 만들 수 있음. 조회 성공이면 True."""
        code, out = self.step("find", self.k("get", what, "-l", f"{LABEL}={self.name}", "-o", FIND), 30)
        if code != 0:
            return False
        for line in out.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[0] == self.name:
                self.owned[what] = parts[1]
        self.unsure.discard(what)
        return True

    def uid_of(self, what):
        """(끝 코드, 지금 그 이름의 UID 또는 빈 글)."""
        code, out = self.step("uid", self.k("get", what, self.name, "--ignore-not-found", "-o",
                                            "jsonpath={.metadata.uid}"), 30)
        return code, out.strip()

    def cleanup(self):
        """이 실행이 만든 것만 지우고 남은 것 확인: 문제 설명 목록. 만든 것이 없으면(만들기 실패·이름 겹침) 아무것도
        지우지 않음. 지우기 전에 그 이름의 UID가 만든 때와 같은지 봄(다르면 남의 것이라 두고 실패로 알림)."""
        bad = []
        for what in sorted(self.unsure):            # 만들 때 확인 못 한 것: 정리 전에 한 번 더 조회
            if not self.adopt(what):
                bad.append(f"{what} {self.name}를 만들었는지 확인 못 함(남았을 수 있음)")
        if not self.owned:
            return bad
        for what in ("job", "configmap"):
            if what not in self.owned:
                continue
            code, now = self.uid_of(what)
            if code != 0:
                bad.append(f"{what} UID 확인 실패: {_last(now, code)}")
                continue
            if now == "":
                continue                           # 이미 없음(ConfigMap은 Job을 지울 때 함께 지워질 수 있음)
            if now != self.owned[what]:
                bad.append(f"{what} {self.name}의 UID가 만든 것과 달라 지우지 않음(다른 자원)")
                continue
            # 지우기에 UID 전제 조건(검토 3/3 지적 2): 위 조회와 지우기 사이에 이름이 다른 자원으로 바뀌어도
            # 서버가 Conflict로 거절해 남의 것을 지우지 않음
            body = os.path.join(self.tmp or tempfile.gettempdir(), f"delete-{what}.json")
            with open(body, "w", encoding="utf-8") as f:
                json.dump({"kind": "DeleteOptions", "apiVersion": "v1", "propagationPolicy": "Foreground",
                           "preconditions": {"uid": self.owned[what]}}, f)
            code, out = self.step("delete", self.k("delete", "--raw", API_PATH[what].format(ns=self.ns, name=self.name),
                                                   "-f", body), 60)
            try:
                os.remove(body)
            except OSError:
                pass
            if code == 0 or "(NotFound)" in out:
                continue
            if "(Conflict)" in out and "precondition" in out.lower():
                bad.append(f"{what} {self.name}의 UID가 만든 것과 달라 지우지 않음(다른 자원)")
            else:
                bad.append(f"{what} 지우기 실패: {_last(out, code)}")
        left = None
        for i in range(LEFT_TRIES):
            code, out = self.step("left", self.k("get", "jobs,configmaps,pods", "-l", f"{LABEL}={self.name}",
                                                 "-o", "name"), 30)
            left = out.split() if code == 0 else None
            if left == []:
                break
            if i < LEFT_TRIES - 1:
                self.sleep(POLL)
        if left is None:
            bad.append("남은 것 확인 못 함")
        elif left:
            bad.append("남은 자원: " + ", ".join(left))
        return bad

    def go(self):
        start = self.clock()
        result = {"mode": "k8s-job", "project": self.project, "name": self.name, "spec": str(self.spec_path),
                  "seconds": {}}
        try:
            spec, rec, dfile = load_spec(self.spec_path)
        except SpecError as e:
            return self.finish(result, FAILED, "띄우기 정의 문제: " + "; ".join(e.args[0]), start, spec_error=True)
        if not (NAME_RE.match(self.project) and NAME_RE.match(self.name)):
            return self.finish(result, FAILED, f"--project {self.project!r}가 쿠버네티스 이름(소문자·숫자·-, 45자 이하. "
                               "뒤에 실행마다 고유 글자 7자가 붙음)이 아님", start, spec_error=True)
        self.ns = result["namespace"] = spec["namespace"]
        state, why = self.ready()
        if state != "ok":
            return self.finish(result, SKIPPED if state == "skip" else FAILED, f"건너뜀 — {why}" if state == "skip"
                               else why, start)
        code, out = self.step("build", [self.python, "-m", "fogmap.bundle", "build", str(rec), str(dfile),
                                        self.out_dir], 120)
        if code != 0:
            return self.finish(result, FAILED, f"묶음을 만들지 못함: {_last(out, code)}", start)
        code, out = self.step("check", [self.python, "-m", "fogmap.bundle", "check", str(rec), str(dfile),
                                        self.out_dir], 120)
        if code != 0:
            return self.finish(result, FAILED, f"묶음 검사 실패: {_last(out, code)}", start)
        try:
            ex, image, pkgs, files = read_example(self.out_dir)
        except (OSError, KeyError, StopIteration, ValueError) as e:
            return self.finish(result, FAILED, f"묶음에서 예제를 읽지 못함: {e!r}", start)
        if sum(len(t.encode("utf-8")) for t in files.values()) > CONFIGMAP_LIMIT:
            return self.finish(result, FAILED, f"예제 파일 합이 ConfigMap 한도({CONFIGMAP_LIMIT // 1024}KB)를 넘음", start)
        result.update(image=image, packages=pkgs, command=ex["command"], limit_seconds=ex["seconds"])
        tmp = self.tmp = tempfile.mkdtemp(prefix="fogmap-k8s-", dir=self.tmpdir)
        paths = {w: os.path.join(tmp, f"{w}.json") for w in ("job", "configmap")}

        def create(what, obj):
            """만들고 UID를 받음. 만들었으면 owned에 적음. (끝 코드, 출력)."""
            with open(paths[what], "w", encoding="utf-8") as f:
                json.dump(obj, f, ensure_ascii=False)
            code, out = self.step("create", self.k("create", "-f", paths[what], "-o", "jsonpath={.metadata.uid}"), 60)
            if code == 0 and out.strip():
                self.owned[what] = out.strip()
            elif not SERVER_SAID.search(out):
                self.unsure.add(what)              # 응답이 끊김·시간 넘김: 만들어졌을 수 있음
                self.adopt(what)
            return code, out

        status, line, log = FAILED, "띄우는 중 멈춤", ""
        try:
            # Job을 먼저 만들어 UID를 받고, ConfigMap을 그 Job의 종속 자원으로 만듦(Pod는 ConfigMap이 생길 때까지 기다림)
            code, out = create("job", manifest(self.name, ex, image, pkgs, files)["items"][1])
            if code == 0 and "job" in self.owned:
                cm = manifest(self.name, ex, image, pkgs, files, job_uid=self.owned["job"])["items"][0]
                code, out = create("configmap", cm)
            if code != 0 or set(self.owned) != {"job", "configmap"}:
                status, line = FAILED, f"Job·ConfigMap을 만들지 못함: {_last(out, code)}"
            else:
                state, took = self.wait(ex["seconds"])
                result["seconds"]["job"] = took
                code, log = self.step("logs", self.k("logs", f"job/{self.name}", "-c", "example", "--tail=-1"), 60)
                _, pods = self.step("pods", self.k("get", "pods", "-l", f"{LABEL}={self.name}", "-o", TIMES), 30)
                install, run = pod_seconds(pods)
                result["seconds"].update(install=install, run=run)
                got = judge(ex["expect"], read_result(log) if code == 0 else None)
                result["expect"] = got
                okays = [f"{g['key']} {g['value']}" for g in got if g["ok"]]
                bads = [f"{g['key']} {g['value']}({g['why']}, 기대 {g['min']:g}~{g['max']:g})" for g in got if not g["ok"]]
                if state is None:
                    status, line = FAILED, f"Job이 시간 한도({ex['seconds']}초 + 여유 {GRACE}초) 안에 끝나지 않음"
                elif state == "Failed":
                    status, line = FAILED, "Job 실패(예제가 0이 아닌 끝 코드거나 시간 한도 넘음)"
                elif bads:
                    status, line = FAILED, "기대 결과와 다름 — " + ", ".join(bads)
                else:
                    status, line = PASSED, "통과 — " + ", ".join(okays)
                if status == FAILED and pkgs:
                    self.step("logs", self.k("logs", f"job/{self.name}", "-c", "install", "--tail=50"), 60)
        finally:
            bad = self.cleanup()
            for p in paths.values():
                try:
                    os.remove(p)
                except OSError:
                    pass
            try:
                os.rmdir(tmp)
            except OSError:
                pass
        if bad:
            status, line = FAILED, f"{line} / " + " / ".join(bad)
        result["seconds"]["total"] = round(self.clock() - start, 1)
        if status == PASSED:
            result["seconds"]["to_first_success"] = result["seconds"]["total"]
        return self.finish(result, status, line, start)

    def finish(self, result, status, line, start, spec_error=False):
        result.update(status=status, line=f"쿠버네티스 작업 {line} ({round(self.clock() - start)}초)", steps=self.steps)
        if spec_error:
            result["spec_error"] = True
        return result


def _last(out, code):
    return out.strip().splitlines()[-1] if out.strip() else str(code)


def exit_code(result):
    return 2 if result.get("spec_error") else EXIT[result["status"]]


def dry_run(spec_path, out_dir, project):
    """돌릴 명령을 순서대로(아무것도 돌리지 않음, 묶음 만들기도 하지 않음)."""
    seen = []

    def fake(cmd, timeout):
        seen.append(cmd)
        if "can-i" in cmd:
            return 0, "yes"
        if "jsonpath={.metadata.uid}" in cmd:
            return 0, "<uid>"
        if any(x.startswith("jsonpath=") for x in cmd):
            return 0, "Complete"
        return 0, ""

    class Dry(KubeJob):
        def go(self):
            spec, rec, dfile = load_spec(self.spec_path)
            self.ns = spec["namespace"]
            self.ready()
            for sub in ("build", "check"):
                self.step(sub, [self.python, "-m", "fogmap.bundle", sub, str(rec), str(dfile), self.out_dir], 120)
            for what in ("job", "configmap"):
                self.step("create", self.k("create", "-f", f"<만든 {what} 매니페스트>", "-o", "jsonpath={.metadata.uid}"), 60)
                self.owned[what] = "<uid>"
            self.wait(1)
            self.step("logs", self.k("logs", f"job/{self.name}", "-c", "example", "--tail=-1"), 60)
            self.cleanup()

    Dry(spec_path, out_dir, project, run=fake, sleep=lambda s: None, suffix="xxxxxx").go()   # 실제로는 실행마다 무작위
    return seen


def is_k8s_spec(path):
    """띄우기 정의가 쿠버네티스 작업 방식인지(읽지 못하면 False: 원래 방식이 문제를 알림)."""
    try:
        with open(path, encoding="utf-8") as f:
            spec = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    return isinstance(spec, dict) and spec.get("mode") == "k8s-job"


def main(a):
    """fogmap.up.main이 넘겨준 인자(spec, out, result, project, dry_run)로."""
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
    result = KubeJob(a.spec, a.out, a.project).go()
    steps = result["steps"]
    for i, s in enumerate(steps):
        if s["step"] == "status" and i + 1 < len(steps) and steps[i + 1]["step"] == "status":
            continue                               # 상태 조회는 마지막 것만(앞의 조회 수를 붙임)
        n = 1
        while s["step"] == "status" and i - n >= 0 and steps[i - n]["step"] == "status":
            n += 1
        more = f" (상태 조회 {n}번째, {POLL}초마다)" if n > 1 else ""
        print(f"[{s['step']}] 끝 코드 {s['code']} ({s['seconds']}초): {' '.join(s['command'])}{more}")
        if s["output"] and (s["code"] != 0 or s["step"] in ("status", "pods", "left", "create")):
            print("    " + s["output"][-600:].replace("\n", "\n    "))
    log = next((s["output"] for s in result["steps"] if s["step"] == "logs"), "")
    if log:
        print("[예제 출력 끝부분]\n    " + log[-1500:].replace("\n", "\n    "))
    if a.result:
        os.makedirs(os.path.dirname(os.path.abspath(a.result)), exist_ok=True)
        with open(a.result, "w", encoding="utf-8", newline="\n") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
            f.write("\n")
    print(result["line"])
    return exit_code(result)
