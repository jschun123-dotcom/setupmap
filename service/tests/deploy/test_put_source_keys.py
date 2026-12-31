"""찾는 곳의 열쇠를 넣는 스크립트: 값이 화면·명령 인자·파일에 남지 않고 Secret 하나만 건드린다 (결정 077)."""
import json
import os
import pathlib
import pty
import subprocess
import time

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "put-source-keys.sh"
GITHUB, PAPERS, KEY, SECRET = "github_pat_" + "Aa1" * 10, "openAlex" + "Dd4" * 6, "epoKey" + "Bb2" * 8, "epoSecret" + "Cc3" * 4
KUBECTL = r'''#!/usr/bin/env python3
import json, os, pathlib, sys
room = pathlib.Path(os.environ["FAKE_ROOM"])
args, body = sys.argv[1:], sys.stdin.read()
with (room / "calls").open("a") as f:
    f.write(json.dumps(args) + "\n")
kept = room / "secret.json"
if "create" in args:
    kept.write_text("{}")
elif "patch" in args:
    if os.environ.get("FAKE_FAIL"):
        sys.exit("cannot patch: " + body)
    kept.write_text(json.dumps(json.loads(kept.read_text()) | json.loads(body)["stringData"]))
elif "name" in args:
    print("secret/x" if kept.exists() else "")
else:
    print(" ".join(json.loads(kept.read_text())))
'''


@pytest.fixture
def put(tmp_path):
    room = tmp_path / "room"
    (tmp_path / "bin").mkdir()
    room.mkdir()
    fake = tmp_path / "bin" / "kubectl"
    fake.write_text(KUBECTL)
    fake.chmod(0o755)

    def go(*lines, script=SCRIPT, **env):
        """진짜 터미널처럼 묻는 말이 나올 때마다 한 줄씩 친다. (끝 코드, 화면에 나온 것 모두)"""
        ours, theirs = pty.openpty()
        p = subprocess.Popen(["bash", str(script)], stdin=theirs, stdout=theirs, stderr=theirs, start_new_session=True,
                             env={"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "HOME": str(tmp_path), "FAKE_ROOM": str(room), "LANG": "en_US.UTF-8", **env})
        os.close(theirs)
        shown, left, until = b"", list(lines), time.monotonic() + 30
        while time.monotonic() < until:
            try:
                got = os.read(ours, 4096)
            except OSError:
                break
            if not got:
                break
            shown += got
            if left and shown.endswith(b"Enter): "):
                time.sleep(0.05)
                os.write(ours, left.pop(0).encode() + b"\n")
        os.close(ours)
        return p.wait(10), shown.decode()

    go.room = room
    go.kept = lambda: json.loads((room / "secret.json").read_text()) if (room / "secret.json").exists() else None
    go.calls = lambda: [json.loads(x) for x in (room / "calls").read_text().splitlines()] if (room / "calls").exists() else []
    return go


def clean(put, shown):
    said = shown + json.dumps(put.calls())
    return not any(v in said for v in (GITHUB, PAPERS, KEY, SECRET))


def test_all_keys_go_to_one_secret_and_never_show(put):
    code, shown = put(GITHUB, PAPERS, f" {KEY} ", SECRET)
    assert code == 0 and put.kept() == {"FOGMAP_GITHUB_TOKEN": GITHUB, "FOGMAP_OPENALEX_KEY": PAPERS, "FOGMAP_EPO_KEY": KEY, "FOGMAP_EPO_SECRET": SECRET}
    assert shown.count("있음") == 4 and clean(put, shown)
    assert all(c[:2] == ["-n", "my-namespace"] and "fogmap-source-keys" in c and "secret" in c for c in put.calls())


def test_blank_skips_and_keeps_what_was_there(put):
    assert put(GITHUB, "", "")[0] == 0
    code, shown = put("", "", KEY, SECRET)
    assert code == 0 and put.kept()["FOGMAP_GITHUB_TOKEN"] == GITHUB and put.kept()["FOGMAP_EPO_KEY"] == KEY
    assert sum("create" in c for c in put.calls()) == 1


def test_openalex_alone_is_enough(put):
    code, shown = put("", PAPERS, "")
    assert code == 0 and put.kept() == {"FOGMAP_OPENALEX_KEY": PAPERS} and clean(put, shown)


def test_one_key_only_says_the_other_is_missing(put):
    code, shown = put(GITHUB, "", "")
    assert code == 0 and "FOGMAP_EPO_KEY: 없음" in shown and "FOGMAP_GITHUB_TOKEN: 있음" in shown


@pytest.mark.parametrize("lines", [("", "", ""), ("ghp_" + "x" * 30,), ("github_pat_a'b$(id)",), ("", "", KEY, ""), ("", "짧음"), ("", "abc"), ("", "", "abc")])
def test_nothing_or_wrong_never_reaches_the_room(put, lines):
    code, shown = put(*lines)
    assert (code == 0) == (lines == ("", "", "")) and put.calls() == []


def test_an_error_does_not_show_the_key(put):
    code, shown = put(GITHUB, PAPERS, "", FAKE_FAIL="1")
    assert code != 0 and "넣지 못함" in shown and clean(put, shown)


RETRAIN, CALL = SCRIPT.with_name("put-retrain-key.sh"), "callKey" + "Ee5" * 12


def test_retrain_key_goes_to_its_own_secret(put):
    code, shown = put(f" {CALL} ", script=RETRAIN)
    assert code == 0 and put.kept() == {"FOGMAP_GITLAB_TRIGGER_TOKEN": CALL} and shown.count("(건너뛰려면 Enter)") == 1 and "프로젝트 번호" not in shown
    assert shown.count("있음") == 1 and CALL not in shown + json.dumps(put.calls())
    assert all("fogmap-retrain-key" in c for c in put.calls())
    assert put("", script=RETRAIN)[0] == 0 and put.kept() == {"FOGMAP_GITLAB_TRIGGER_TOKEN": CALL}


def test_a_project_number_already_in_the_secret_is_left_alone(put):
    """번호는 배포 설정의 것을 씀(#620). 앞서 넣은 칸은 읽지도 고치지도 지우지도 않음"""
    (put.room / "secret.json").write_text(json.dumps({"FOGMAP_GITLAB_PROJECT": "7", "FOGMAP_GITLAB_TRIGGER_TOKEN": "old"}))
    assert put(CALL, script=RETRAIN)[0] == 0 and put.kept() == {"FOGMAP_GITLAB_PROJECT": "7", "FOGMAP_GITLAB_TRIGGER_TOKEN": CALL}


@pytest.mark.parametrize("lines", [("short",), ("91",), ("$(id)" + "x" * 20,)])
def test_a_wrong_retrain_key_never_reaches_the_room(put, lines):
    assert put(*lines, script=RETRAIN)[0] != 0 and put.calls() == []


def test_a_retrain_error_does_not_show_the_key(put):
    code, shown = put(CALL, script=RETRAIN, FAKE_FAIL="1")
    assert code != 0 and "넣지 못함" in shown and CALL not in shown


def test_only_from_a_terminal():
    r = subprocess.run(["bash", str(SCRIPT)], input=GITHUB, capture_output=True, text=True)
    assert r.returncode == 1 and "터미널" in r.stderr and GITHUB not in r.stdout + r.stderr
