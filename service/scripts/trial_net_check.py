"""체험의 네트워크 막기를 방에서 확인한다 (결정 071). 서비스가 쓰는 코드로 진짜 체험 하나를 띄워 끝까지 본다.

서버에서(저장소의 service/ 에서, 방에 닿는 kubectl 이 있는 로그인 셸):
    uv run --frozen python scripts/trial_net_check.py            권한 확인 → 체험 하나 → 남은 것 0 확인. 3분 안팎 [추론]
    uv run --frozen python scripts/trial_net_check.py --blank    범용 이미지 대신 빈 파이썬에서
    uv run --frozen python scripts/trial_net_check.py --clean 이름   중간에 끊겼을 때 그 이름의 것만 지움

웹과 DB 는 건드리지 않는다. 이름은 fogmap-netcheck- 로 시작하고, 끝나면(실패해도) 그 표시가 붙은 것만 지운다.
서비스와 다른 점: 방에는 kubectl proxy 로 닿는다. 그래서 worker 의 서비스 계정(my-serviceaccount) 권한은 can-i 로 따로 본다.
끝 코드: 0 모두 맞음 · 1 틀린 것이 있음 · 2 돌리지 못함
"""
import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))
import httpx  # noqa: E402

from fogmap_web import layers  # noqa: E402
from fogmap_web.integrations import k8s  # noqa: E402
from fogmap_web.worker import trial_net, trial_runner  # noqa: E402

NS, PART = "my-namespace", ("six", "1.17.0")
LIMIT_S = 420
# 예제 자리에서 도는 글: 바깥, 우리 웹, 쿠버네티스 API, 이름 찾기가 모두 막혔는지
INSIDE = '''
import json, os, socket
def opened(host, port):
    try:
        socket.create_connection((host, port), 3).close()
        return 1
    except OSError:
        return 0
def named(host):
    try:
        socket.getaddrinfo(host, 443)
        return 1
    except OSError:
        return 0
print(json.dumps({"internet": opened("1.1.1.1", 443), "api": opened(os.environ["KUBERNETES_SERVICE_HOST"], 443),
                  "web": opened(WEB, 80), "names": named("pypi.org")}))
'''
bad: list[str] = []


def say(ok: bool, what: str) -> None:
    print(("맞음  " if ok else "틀림  ") + what, flush=True)
    if not ok:
        bad.append(what)


def kubectl(*args: str) -> str:
    r = subprocess.run(["kubectl", "-n", NS, *args], capture_output=True, text=True, encoding="utf-8")
    return r.stdout.strip()


def allowed() -> None:
    for verb, kind in (("create", "networkpolicies.networking.k8s.io"), ("get", "networkpolicies.networking.k8s.io"),
                       ("list", "networkpolicies.networking.k8s.io"), ("delete", "networkpolicies.networking.k8s.io"),
                       ("create", "configmaps"), ("list", "configmaps"), ("delete", "configmaps"), ("create", "jobs.batch")):
        got = kubectl("auth", "can-i", verb, kind, f"--as=system:serviceaccount:{NS}:my-serviceaccount")
        # 남의 이름으로 물어볼 권한이 없으면 답이 비어 있다. 그때는 모른다고 적는다
        print(f"모름  서비스 계정의 {verb} {kind}(--as 를 쓸 수 없음)") if got not in ("yes", "no") else say(got == "yes", f"서비스 계정이 {verb} {kind}")


def clean(name: str) -> int:
    left = 1
    for _ in range(40):
        try:
            left = k8s.delete_job(name)
        except (k8s.Unavailable, k8s.Unsure):  # 한 번 답이 없다고 지우기를 그만두지 않는다
            left = max(left, 1)
        if left == 0:
            return 0
        time.sleep(3)
    return left


@contextmanager
def room():
    """서비스 코드가 부르는 주소를 kubectl proxy 로 돌린다. 방에 닿지 못하면 OSError."""
    # 따로 묶어 띄운다. 같이 있으면 Ctrl+C 에 proxy 도 멈춰 지우지 못한다
    proxy = subprocess.Popen(["kubectl", "proxy", "--port=0"], stdout=subprocess.PIPE, text=True, start_new_session=True)
    try:
        port = re.search(r":(\d+)", proxy.stdout.readline() or "")
        if not port:
            raise OSError("방에 닿지 못함(kubectl proxy)")
        base = httpx.URL(f"http://127.0.0.1:{port[1]}")

        class Through(httpx.BaseTransport):
            real = httpx.HTTPTransport()

            def handle_request(self, request):
                headers = {k: v for k, v in request.headers.items() if k.lower() not in ("host", "authorization")}
                return self.real.handle_request(httpx.Request(request.method, request.url.copy_with(scheme="http", host=base.host, port=base.port),
                                                              headers=headers, content=request.read()))

        k8s.transport = Through()
        os.environ["FOGMAP_K8S_NAMESPACE"] = NS
        yield
    finally:
        proxy.terminate()


def run(blank: bool) -> None:
    if blank:
        trial_runner._no_base[layers.image()] = time.monotonic()
    name = f"fogmap-netcheck-{secrets.token_hex(3)}"
    print(f"이름 {name} (끊기면 --clean {name})", flush=True)
    labels = trial_runner._labels(name, "netcheck")
    web = kubectl("get", "service", "fogmap-web", "-o", "jsonpath={.spec.clusterIP}") or "10.255.255.1"
    asked = {"cpu": "500m", "memory": "512Mi", "seconds": LIMIT_S, "owner_label": "netcheck", "packages": {"pypi": [PART]}, "example": None,
             "layers": [{**layers.PROJECT, "locked": [{"name": PART[0], "version": PART[1]}]}],
             "python": [{"name": PART[0], "version": PART[1]}]}
    try:
        for rule in (trial_net.wall(name, labels), trial_net.opening(name, labels)):
            k8s.create_policy(rule)
            k8s.confirm_policy(rule)
        say(True, "규칙 둘이 보낸 그대로 들어감")
        k8s.create_job(trial_runner.manifest(name, asked))
        began, gone_at, state = time.monotonic(), None, "running"
        while state in ("running", "missing") and time.monotonic() - began < LIMIT_S:
            time.sleep(3)
            state = k8s.job_state(name)
            if k8s.image_missing(name):
                say(False, "이미지가 이 서버에 없음(범용 이미지면 --blank 로 다시)")
                break
            if gone_at is None and k8s.at_gate(name, trial_runner.CLOSE):
                say(True, f"다 깔고 문 앞에서 기다림({time.monotonic() - began:.0f}초)")
                try:
                    early = k8s.logs(name, "run-pypi", 1000)
                except k8s.Unavailable as e:  # 시작하지 않은 컨테이너의 기록을 물으면 쿠버네티스가 400 으로 답한다
                    early = "" if "(400)" in str(e) else str(e)
                say(early == "", "그때까지 돌리는 단계는 시작하지 않음")
                codes = {r: INSIDE.replace("WEB", repr(web)) if r == "pypi" else "" for r in trial_runner.RUN}
                k8s.close_and_go(trial_net.open_name(name), trial_net.wall(name, labels), trial_net.gate(name, labels, codes))
                gone_at = time.monotonic()
        say(gone_at is not None, "까는 단계가 끝남(사설 주소가 막힌 것을 재고, PyPI 에서 받음)")
        said = {box: k8s.logs(name, box, 20_000) for box in ("fence", "pypi", "close", "run-pypi")}
        say(state == "done", f"Job 이 끝까지 돎(상태 {state}, 전체 {time.monotonic() - began:.0f}초"
            + (f", 문이 열린 뒤 {time.monotonic() - gone_at:.0f}초)" if gone_at else ")"))
        found = re.search(r"\{.*\}", said["run-pypi"])
        seen = json.loads(found[0]) if found else {}
        say("설치하고 불러옴" in said["run-pypi"], "막힌 채로 꾸러미를 불러옴")
        for key, what in (("internet", "바깥 인터넷"), ("api", "쿠버네티스 API"), ("web", "우리 웹"), ("names", "이름 찾기")):
            say(seen.get(key) == 0, f"돌리는 단계에서 {what} 막힘")
        if bad:
            for box, text in said.items():
                print(f"--- {box}\n{text[-1500:]}")
            print(kubectl("get", "pods", "-l", f"{k8s.LABEL}={name}", "-o", "wide"))
            print(kubectl("get", "events", "--sort-by=.lastTimestamp")[-1500:])
    finally:
        left = clean(name)
        say(left == 0, f"남은 Job·파드·ConfigMap·규칙 {left}")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--blank", action="store_true")
    ap.add_argument("--clean", metavar="이름")
    a = ap.parse_args(argv)
    if a.clean and not a.clean.startswith("fogmap-netcheck-"):
        print("fogmap-netcheck- 로 시작하는 이름만 지움", file=sys.stderr)
        return 2
    try:
        with room():
            if a.clean:
                say(clean(a.clean) == 0, f"{a.clean} 의 남은 것 0")
            else:
                allowed()
                run(a.blank)
    except OSError as e:
        print(f"돌리지 못함: {e}", file=sys.stderr)
        return 2
    except (k8s.Unavailable, k8s.Unsure) as e:
        say(False, f"방의 답: {e}")
    print("모두 맞음" if not bad else f"틀린 것 {len(bad)}개: " + " / ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main(sys.argv[1:]))
