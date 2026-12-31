"""함께 쓰는 방에서 파드를 만들고 지우는 스크립트의 계약(이슈 #233, PR #402 검토 2/2). kubectl은 서버처럼 구는 가짜로 바꿈.

- 이번에 만든 파드만, 이름이 아니라 UID로 지움
- 같은 이름이 이미 있으면(앞선 것이나 남의 것) 건드리지 않고 멈춤. 도는 사이 같은 이름의 다른 파드로 바뀌었어도 그것은 지우지 않음
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(os.name != "posix" or shutil.which("bash") is None, reason="셸 스크립트")
FAKE = r"""#!%s
import json, os, re, sys
room = os.environ["ROOM"]; a = sys.argv[1:]; live = json.load(open(room))
def save(): json.dump(live, open(room, "w"))
with open(room + ".calls", "a") as f: f.write(" ".join(a) + "\n")
if a[:1] == ["-n"]: a = a[2:]
if a[0] == "create":
    text = sys.stdin.read(); name = re.search(r'"?name"?: ?"?(fogmap[\w-]*|mine[\w-]*)', text).group(1)
    if name in live: sys.exit("Error from server (AlreadyExists): pods already exists")
    live[name] = "uid-new-" + name; save(); print(live[name], end="")
elif a[0] == "delete":
    if a[1] == "--raw":
        name = a[2].split("/")[-1]; want = json.load(sys.stdin)["preconditions"]["uid"]
        if live.get(name) != want: sys.exit("Error from server (Conflict)")
    else: name = a[2]
    live.pop(name, None); save()
elif a[0] == "apply": sys.exit("apply는 앞선 파드를 이어받음")
else:
    if os.environ.get("SWAP"): live = {k: "uid-other" for k in live}; save()
    sys.exit(1)
""" % sys.executable
SCRIPTS = {
    "service/scripts/presmoke.sh": ("bash", ["0.0.1", "abc"], ["fogmap-presmoke"]),
    "service/scripts/pretest.sh": ("bash", ["HEAD", "SAFE"], ["fogmap-pretest-SAFE-web", "fogmap-pretest-SAFE-root"]),
}


def go(tmp_path, script, live, **env):
    """가짜 방에서 스크립트를 돌림. 만든 뒤의 첫 kubectl(wait)이 실패하므로 거기서 끝남. (끝 코드, 남은 파드, kubectl에 준 것, 화면 글)"""
    shell, args, _ = SCRIPTS[script]
    if shutil.which(shell) is None:
        pytest.skip(f"{shell}이 없음")
    tools, room = tmp_path / "bin", tmp_path / "room.json"
    tools.mkdir()
    (tmp_path / "made").mkdir()
    for name, text in (("kubectl", FAKE), ("git", "#!/bin/sh\nexit 0\n")):
        (tools / name).write_text(text, encoding="utf-8")
        (tools / name).chmod(0o755)
    room.write_text(json.dumps(live), encoding="utf-8")
    args = [{"MADE": str(tmp_path / "made"), "OUT": str(tmp_path / "out"), "SAFE": SAFE}.get(x, x) for x in args]
    p = subprocess.run([shell, str(ROOT / script), *args], env={**os.environ, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", "ROOM": str(room), **env}, capture_output=True, text=True, timeout=60)
    calls = Path(f"{room}.calls")
    return p.returncode, json.loads(room.read_text(encoding="utf-8")), calls.read_text(encoding="utf-8") if calls.exists() else "", p.stdout + p.stderr


SAFE = f"test{os.getpid()}"                                 # /tmp/pretest_<이름>이 진짜 시험의 기록과 겹치지 않게


@pytest.fixture(autouse=True)
def no_leftover():
    yield
    shutil.rmtree(f"/tmp/pretest_{SAFE}", ignore_errors=True)


def names(script):
    return [n.replace("SAFE", SAFE) for n in SCRIPTS[script][2]]


@pytest.mark.parametrize("script", SCRIPTS)
def test_a_pod_that_was_there_before_is_left_alone(tmp_path, script):
    old = {names(script)[-1]: "uid-old", "fogmap-web": "uid-web"}      # pretest는 둘째 이름이 막힌 때: 먼저 만든 첫째만 지움
    code, live, calls, said = go(tmp_path, script, old)
    assert code != 0 and live == old and "이미 있는 것이면" in said
    assert "exec" not in calls and "wait" not in calls                 # 남의 파드에 들어가지도 않음


@pytest.mark.parametrize("script", SCRIPTS)
def test_only_the_pod_made_by_this_run_is_removed(tmp_path, script):
    code, live, calls, _ = go(tmp_path, script, {"fogmap-web": "uid-web"})
    assert code != 0 and live == {"fogmap-web": "uid-web"} and " create " in calls


@pytest.mark.parametrize("script", SCRIPTS)
def test_a_pod_that_took_the_name_meanwhile_is_left_alone(tmp_path, script):
    _, live, _, _ = go(tmp_path, script, {}, SWAP="1")
    assert live == dict.fromkeys(names(script), "uid-other")


def test_no_script_deletes_a_pod_by_name():
    """셸 스크립트에서 이름만으로 파드를 지우거나 지우기를 새로 들이면 여기서 걸림."""
    found = [f"{p.relative_to(ROOT)}: {line.strip()[:80]}" for folder in ("eval", "scripts", "service") for p in (ROOT / folder).rglob("*.sh") if "node_modules" not in p.parts
             for line in p.read_text(encoding="utf-8", errors="replace").splitlines() if re.search(r"(?<!=)\bdelete +(?:-\S+ +)*pods?\b", line) and not line.lstrip().startswith("#")]
    assert found == []
