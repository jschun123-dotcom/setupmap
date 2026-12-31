"""fogmap.jobcmd 계약(PR #210 검토 3/3 지적 1): MCP 엔진이 부르는 명령의 경로 인자는 작업 폴더 안만. 밖이면 아무것도 부르지 않고 끝 코드 2."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "record.jsonl"


def run(work, *args, env_dir=True):
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    env.pop("FOGMAP_JOB_DIR", None)
    if env_dir:
        env["FOGMAP_JOB_DIR"] = str(work)
    return subprocess.run([sys.executable, "-m", "fogmap.jobcmd", *args], cwd=work, env=env,
                          capture_output=True, text=True, encoding="utf-8")


@pytest.fixture
def work(tmp_path):
    w = tmp_path / "work"
    w.mkdir()
    shutil.copyfile(EXAMPLE, w / "record.jsonl")
    (tmp_path / "secret.jsonl").write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")  # 작업 폴더 밖 기록
    return w


@pytest.mark.parametrize("path", ["record.jsonl", "./record.jsonl"])
def test_inside_path_runs_the_command(work, path):
    r = run(work, "check", path)
    assert r.returncode == 0, r.stderr
    r = run(work, "count", path)
    assert r.returncode == 0 and "범위 안에서 본 수" in r.stdout


@pytest.mark.parametrize("args", [["check", "../secret.jsonl"], ["count", "{abs}"], ["sample", "sub/../../secret.jsonl"],
                                  ["count", "--json", "../secret.jsonl"], ["history", "show", "record.jsonl", "../secret.jsonl"],
                                  ["directive", "plan", "--out=../x.json", "record.jsonl"], ["check", "~/secret.jsonl"]])
def test_outside_path_is_refused(work, args):
    args = [a.replace("{abs}", str(work.parent / "secret.jsonl")) for a in args]
    r = run(work, *args)
    assert r.returncode == 2 and "작업 폴더 밖" in r.stderr and r.stdout == ""


def test_unknown_command_and_missing_job_dir_are_refused(work):
    assert run(work, "view", "record.jsonl").returncode == 2
    r = run(work, "check", "record.jsonl", env_dir=False)
    assert r.returncode == 2 and "FOGMAP_JOB_DIR" in r.stderr
