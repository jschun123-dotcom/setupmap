"""진짜 셋업 하나를 체험으로 끝까지 돌려 본다 (결정 071, 074의 3번). 서비스가 쓰는 코드로 깔기, 막기, 불러오기, 짧은 예제까지.

서버에서(저장소의 service/ 에서, 방에 닿는 kubectl 이 있는 로그인 셸):
    uv run --frozen python scripts/trial_setup_check.py                     달 충돌구 셋업(0.1.12)으로
    uv run --frozen python scripts/trial_setup_check.py 셋업.json           웹에서 받은 셋업 json 으로
    uv run --frozen python scripts/trial_setup_check.py --example 예제.py   다른 예제로. 마지막에 JSON 객체 한 줄을 찍어야 함
    uv run --frozen python scripts/trial_setup_check.py --blank             범용 이미지 대신 빈 파이썬에서
    uv run --frozen python scripts/trial_net_check.py --clean 이름          중간에 끊겼을 때 그 이름의 것만 지움

웹과 DB 는 건드리지 않는다. 이름은 fogmap-netcheck- 로 시작하고, 끝나면(실패해도) 그 표시가 붙은 것만 지운다.
여유 메모리가 --min-free(기본 30%) 아래이거나 알 수 없으면 시작하지 않는다.
끝 코드: 0 모두 맞음 · 1 틀린 것이 있음 · 2 돌리지 못함
"""
import argparse
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx
import trial_net_check as net
from trial_net_check import say

from fogmap_web import layers
from fogmap_web.integrations import k8s
from fogmap_web.modules.m10_setups import example
from fogmap_web.modules.m11_scan import service as scan
from fogmap_web.worker import trial_net, trial_runner

LIMITS = {"cpu": "500m", "memory": "512Mi", "seconds": 900}  # 결정 074의 3번
MIN_FREE = 30
# 달충돌구_0.1.12_셋업.json 에서 설치되는 부품과 층
LUNAR = {"parts": [{"included": True, "source_url": f"https://pypi.org/project/{n}/"}
                   for n in ("numpy", "matplotlib", "opencv-python", "pandas", "scipy", "ultralytics")],
         "layers": [{"layer": "general"}, {"layer": "space"}, {"layer": "project"}]}
NEEDS = {"numpy", "opencv-python", "ultralytics"}  # 아래 예제가 부르는 것
CODE = '''
import json
import cv2
import numpy as np
from ultralytics import YOLO

rng = np.random.default_rng(7)
before = rng.normal(120, 4, (320, 320)).astype(np.uint8)
planted = [(80, 90, 18), (220, 70, 24), (170, 230, 30)]
after = before.copy()
for x, y, r in planted:
    cv2.circle(after, (x, y), r, 40, -1)
changed = cv2.threshold(cv2.medianBlur(cv2.absdiff(before, after), 5), 40, 255, cv2.THRESH_BINARY)[1]
outlines = cv2.findContours(changed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
found = [cv2.minEnclosingCircle(c)[0] for c in outlines]
matched = sum(any(abs(x - a) < 4 and abs(y - b) < 4 for a, b in found) for x, y, _ in planted)
seen = YOLO("yolov8n.yaml").predict(cv2.cvtColor(after, cv2.COLOR_GRAY2BGR), imgsz=320, device="cpu", verbose=False)
print(json.dumps({"found": len(found), "matched": matched, "yolo_images": len(seen)}))
'''
LUNAR_EXAMPLE = example.Example(
    setup_id=0, registry="pypi", title="두 때의 달 사진에서 새로 생긴 충돌구 찾기",
    explain="코드가 만든 사진에 충돌구 셋을 심고 OpenCV 로 달라진 곳을 찾는다. YOLO 는 배우지 않은 빈 모델이라 도는지만 본다.",
    code=CODE, expect=[{"key": k, "min": n, "max": n} for k, n in (("found", 3), ("matched", 3), ("yolo_images", 1))])
# 까는 글과 돌리는 글 앞에 붙인다. 끝날 때 가장 크게 쓴 프로그램 하나의 메모리를 적는다. 상자 전체의 값(memory.peak)은
# 파일을 읽어 둔 자리까지 세어 늘 한도에 닿으므로 쓰지 않는다(12-23 잼: 324MB 를 쓴 예제가 512MB 로 나옴)
MEASURE = '''
import atexit
def _peak():
    import resource
    print("== 가장 큰 메모리 ==", max(resource.getrusage(w).ru_maxrss for w in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)) // 1024, flush=True)
atexit.register(_peak)
'''
PEAK = re.compile(r"^== 가장 큰 메모리 == (\d+)$", re.M)
STEPS = {"fence": "사설 주소 막힘 재기", "npm": "노드 부품 설치", "pypi": "파이썬 부품 설치", "close": "모두 막힘 재기",
         "run-npm": "노드 부품 불러오기와 예제", "run-pypi": "파이썬 부품 불러오기와 예제"}


def free_percent() -> int | None:
    """이 서버의 여유 메모리(%). 맥과 리눅스만 안다."""
    try:
        if sys.platform == "darwin":
            said = subprocess.run(["memory_pressure", "-Q"], capture_output=True, text=True, timeout=20).stdout
            found = re.search(r"free percentage: (\d+)%", said)
            return int(found[1]) if found else None
        kb = dict(re.findall(r"^(\w+):\s+(\d+) kB", Path("/proc/meminfo").read_text(), re.M))
        return int(kb["MemAvailable"]) * 100 // int(kb["MemTotal"])
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        return None


def asked_for(setup: dict, first: example.Example | None) -> dict:
    """셋업 json 을 서비스가 체험에 넘기는 모양으로. 판은 띄워 보기 검사와 같은 길로 정한다(층에 고정된 판, 없으면 최신)."""
    wanted = sorted({p for part in setup["parts"] if part.get("included", True) and (p := scan.package_of(part.get("source_url")))})
    with httpx.Client(timeout=scan.TIMEOUT, headers=scan.AGENT, follow_redirects=True) as client:
        found = [scan._package(client, *p)[0] for p in wanted]
    packages: dict[str, list[tuple[str, str]]] = {}
    for p in found:
        packages.setdefault(p["registry"], []).append((p["name"], p["version"]))
    fields = frozenset(x["layer"] for x in setup.get("layers") or [])
    return {**LIMITS, "owner_label": "netcheck", "packages": packages, "layers": layers.plan(found, fields),
            "python": layers.picked(found), "example": first}


def manifest(name: str, asked: dict) -> dict:
    job = trial_runner.manifest(name, asked)
    pod = job["spec"]["template"]["spec"]
    for box in pod["initContainers"] + pod["containers"]:
        if box["name"] in ("pypi", "run-pypi"):
            box["command"][2] = MEASURE + box["command"][2]
    return job


def boxes(name: str) -> dict[str, dict]:
    """끝난 단계마다 {걸린 초, 끝 코드, 까닭}. 볼 수 없으면 비어 있다."""
    try:
        pods = json.loads(net.kubectl("get", "pods", "-l", f"{k8s.LABEL}={name}", "-o", "json"))["items"]
        status = pods[0]["status"]
    except (ValueError, KeyError, IndexError):
        return {}
    found = {}
    for box in [*(status.get("initContainerStatuses") or []), *(status.get("containerStatuses") or [])]:
        end = (box.get("state") or {}).get("terminated")
        if end and end.get("startedAt") and end.get("finishedAt"):
            took = datetime.fromisoformat(end["finishedAt"]) - datetime.fromisoformat(end["startedAt"])
            found[box["name"]] = {"seconds": int(took.total_seconds()), "code": end.get("exitCode"), "why": end.get("reason")}
    return found


def log_of(name: str, box: str) -> str:
    try:
        return k8s.logs(name, box, trial_runner.LOG_BYTES)
    except (k8s.Unavailable, k8s.Unsure):  # 시작하지 않은 단계는 400 으로 답한다
        return ""


def watch(name: str, labels: dict, first: example.Example | None) -> tuple[str, bool]:
    """끝까지 지켜본다. (상태, 시간이 다 됐나). worker 처럼 다 깔렸으면 막고 문을 연다."""
    began, told, opened, state = time.monotonic(), 0, False, "running"
    while (spent := time.monotonic() - began) < LIMITS["seconds"]:
        time.sleep(3)
        if spent >= (told + 1) * 60:
            told = int(spent // 60)
            print(f"{told}분째  " + ("불러오고 예제를 돌리는 중" if opened else "까는 중"), flush=True)
        try:
            state = k8s.job_state(name)
            if state in ("done", "failed"):
                return state, False
            if state == "missing" and spent > trial_runner.MISSING_SECONDS:
                return state, False
            if k8s.image_missing(name):
                say(False, "이미지가 이 서버에 없음(범용 이미지면 --blank 로 다시)")
                return state, False
            if not opened and k8s.at_gate(name, trial_runner.CLOSE):
                codes = {r: first.code if first and first.registry == r else "" for r in trial_runner.RUN}
                k8s.close_and_go(trial_net.open_name(name), trial_net.wall(name, labels), trial_net.gate(name, labels, codes))
                opened = True
                print(f"다 깔고 바깥을 막음({spent:.0f}초)", flush=True)
        except k8s.Unsure as e:  # 답을 못 받았을 뿐이다. 다음 차례에 다시 본다
            print(f"방의 답을 못 받아 다시 봄({e})", flush=True)
    return state, True


def report(name: str, asked: dict, state: str, over: bool) -> None:
    first, ended = asked["example"], boxes(name)
    said = {box: log_of(name, box) for box in STEPS}
    result = PEAK.sub("", trial_runner._result(name, state, over, first))
    head = result.partition("\n")[0]
    ran = said["run-pypi"] + said["run-npm"]
    say(state == "done", "깔고 불러오기까지 끝남" + (" (시간이 다 됨)" if over else ""))
    say(bool(ran), "바깥, 쿠버네티스 API 가 모두 막힌 것을 잰 뒤에 돌리기를 시작함")  # close 가 통과해야만 시작한다
    if first:
        say(head.startswith("통과") and trial_runner.BEGIN in ran, f"예제: {first.title}")
    else:
        print("안 함  예제(고정된 예제가 쓰는 꾸러미가 이 셋업에 없음. --example 로 줄 수 있음)")
    print("\n[걸린 시간과 가장 큰 메모리]")
    for box, what in STEPS.items():
        if box in ended or said[box]:
            e, peak = ended.get(box, {}), PEAK.findall(said[box])
            print(f"{what}: {e.get('seconds', '모름')}초" + (f", 한 프로그램이 가장 많이 쓴 것 {peak[-1]}MB" if peak else "")
                  + (f", 멈춘 까닭 {e['why']}({e['code']})" if e.get("code") else ""))
            if e.get("why") == "OOMKilled":
                say(False, f"{what} 에서 메모리 {LIMITS['memory']} 가 모자람")
    print("\n[뺀 것과 바꾼 것]")
    lines = [x for x in ran.splitlines() if trial_runner.LEFT_OUT.match(x) or ": 바꿔 돌림(" in x]
    print("\n".join(lines) or ("없음" if ran else "모름(돌리기 전에 멈춤)"))
    print(f"\n[쓰는 사람이 볼 결과 글]\n{result}\n", flush=True)


def run(asked: dict, blank: bool) -> None:
    if blank:
        trial_runner._no_base[layers.image()] = time.monotonic()
    name = f"fogmap-netcheck-{secrets.token_hex(3)}"
    print(f"이름 {name} (끊기면 trial_net_check.py --clean {name})", flush=True)
    labels, began = trial_runner._labels(name, asked["owner_label"]), time.monotonic()
    try:
        for rule in (trial_net.wall(name, labels), trial_net.opening(name, labels)):
            k8s.create_policy(rule)
            k8s.confirm_policy(rule)
        k8s.create_job(manifest(name, asked))
        state, over = watch(name, labels, asked["example"])
        report(name, asked, state, over)
    finally:
        print(f"전체 {time.monotonic() - began:.0f}초. 지우는 중", flush=True)
        left = net.clean(name)
        say(left == 0, f"남은 Job·파드·ConfigMap·규칙 {left}")


def pick_example(path: str | None, setup: dict) -> example.Example | None:
    if path:
        code = Path(path).read_text(encoding="utf-8")
        compile(code, path, "exec")
        # 기대값은 없다. 끝까지 돌고 JSON 객체 한 줄을 찍으면 맞음
        return example.Example.model_construct(setup_id=0, registry="pypi", title=Path(path).name, explain="인자로 받은 예제", code=code, expect=[])
    have = {p[1] for part in setup["parts"] if part.get("included", True) and (p := scan.package_of(part.get("source_url")))}
    return LUNAR_EXAMPLE if NEEDS <= {layers.plain(n) for n in have} else None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("setup", nargs="?", metavar="셋업.json")
    ap.add_argument("--example", metavar="예제.py")
    ap.add_argument("--blank", action="store_true")
    ap.add_argument("--min-free", type=int, default=MIN_FREE, metavar="퍼센트")
    a = ap.parse_args(argv)
    free = free_percent()
    print(f"여유 메모리 {'모름' if free is None else f'{free}%'} (시작하는 기준 {a.min_free}%)", flush=True)
    if a.min_free > 0 and (free is None or free < a.min_free):
        print("여유가 모자라거나 알 수 없어 시작하지 않음", file=sys.stderr)
        return 2
    # 체험 화면을 켜 두면 파드가 끝나지 않는다. 예제는 늘 돌린다
    os.environ.update(FOGMAP_TRIAL_VIEW="", FOGMAP_TRIAL_EXAMPLE="on")
    for sign in ("SIGTERM", "SIGHUP"):  # 창이 닫혀도 지우고 끝난다
        if hasattr(signal, sign):
            signal.signal(getattr(signal, sign), lambda *_: sys.exit(1))
    try:
        setup = json.loads(Path(a.setup).read_text(encoding="utf-8")) if a.setup else LUNAR
        asked = asked_for(setup, pick_example(a.example, setup))
        if not asked["packages"]:
            raise ValueError("셋업에 설치되는 꾸러미가 없음")
        print("깔 것  " + ", ".join(f"{n} {v}" for names in asked["packages"].values() for n, v in names))
        print("층  " + ", ".join(x["title"] for x in asked["layers"]), flush=True)
        with net.room():
            run(asked, a.blank)
    except (OSError, ValueError, KeyError, TypeError, SyntaxError, scan.NotRun) as e:
        print(f"돌리지 못함: {type(e).__name__} {e}", file=sys.stderr)
        return 2
    except (k8s.Unavailable, k8s.Unsure) as e:
        say(False, f"방의 답: {e}")
    print("모두 맞음" if not net.bad else f"틀린 것 {len(net.bad)}개: " + " / ".join(net.bad))
    return 1 if net.bad else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main(sys.argv[1:]))
