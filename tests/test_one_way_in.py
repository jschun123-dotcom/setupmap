"""쓰던 AI에 넣는 길은 하나(이슈 #612): 넣는 스킬 글이 한 벌이고, 사람이 보는 안내가 그 하나를 가리키고, 의도의 칸이 웹과 같다."""
import ast
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from test_steps import GOOD
from test_toolbox import PURPOSE, box

from fogmap import mcp_jobs, tools_server
from fogmap.steps import read_events
from fogmap.toolbox import INTENT, LEVELS, ToolError

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "service/backend/src/fogmap_web/modules/m02_cases"
read = lambda path: (ROOT / path).read_text(encoding="utf-8")  # noqa: E731


def value(path, name):
    """파이썬 파일의 맨 위 값. 웹의 모듈을 부르지 않고 글로 읽는다."""
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        target = node.target if isinstance(node, ast.AnnAssign) else node.targets[0] if isinstance(node, ast.Assign) else None
        if getattr(target, "id", None) == name:
            return ast.literal_eval(node.value)
    raise LookupError(name)


ONE = "plugin/skills/research/SKILL.md"


def instructs(text):
    """조사를 시키는 글인가: 차례가 있거나, 넣을 사건의 꼴이 있거나, 도구를 부르라고 하는 글."""
    return bool(re.search(r'^## (?:차례|순서|도구가 없을 때)|"step": ?"|fogmap_(?:start|add|next)|fogmap\.(?:steps|check|count)\b', text, re.M))


def test_only_one_text_tells_an_ai_how_to_research():
    listed = subprocess.run(["git", "ls-files", "*SKILL.md"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout.split("\n")
    # eval/old_skill 은 앞선 견줌의 기준으로 남긴 돌지 않는 글이고, 아래 시험이 어디서도 부르지 않는 것을 본다
    ours = [p for p in listed if p and ".claude/" not in p and not p.startswith(("eval/", "examples/", "tests/"))]
    assert [p for p in ours if instructs(read(p))] == [ONE]
    for p in set(ours) - {ONE}:      # 옛 자리는 가리키기만 한다
        assert ONE in read(p) and len(read(p)) < 1000
    assert instructs(read("eval/old_skill/SKILL.md")) and "돌지 않는 옛 글" in read("eval/old_skill/SKILL.md")      # 가리는 법이 옛 글도 알아본다


def test_every_way_that_runs_gets_that_same_text(tmp_path):
    """글이 아니라 도는 것을 본다: 까는 묶음에 드는 글, 시험판 서버가 엔진에게 주는 글이 바이트까지 하나이고, 옛 글은 어느 프로그램도 부르지 않는다."""
    one = (ROOT / ONE).read_bytes()
    work = Path(mcp_jobs.prepare_work(str(tmp_path)))
    given = [p for p in work.rglob("*") if p.is_file()]
    assert [p.relative_to(work).as_posix() for p in given] == [ONE] and given[0].read_bytes() == one
    spec = importlib.util.spec_from_file_location("install_files_one", ROOT / "service/scripts/install_files.py")
    made = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(made)
    with zipfile.ZipFile(io.BytesIO(made.pack_plugin(ROOT / "plugin", ROOT / "plugin-map", "x.whl", b"", "0"))) as z:
        texts = {n: z.read(n) for n in z.namelist() if n.endswith("SKILL.md")}
    assert texts == {"skills/research/SKILL.md": one}
    for p in [*(ROOT / "fogmap").rglob("*.py"), *(ROOT / "service/backend/src").rglob("*.py"), *(ROOT / "service/scripts").rglob("*.py")]:
        assert "old_skill" not in p.read_text(encoding="utf-8"), p


def job(tmp_path, *args):
    env = {**os.environ, "FOGMAP_JOB_DIR": str(tmp_path), "PYTHONPATH": str(ROOT), "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-m", "fogmap.jobcmd", *args], cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8")


def test_the_trial_server_walks_the_same_steps_as_the_tools(tmp_path):
    """시험판 서버의 엔진이 부르는 next 와 add 가 쓰던 AI의 fogmap_next, fogmap_add 와 같은 순서와 검사다."""
    assert ONE in mcp_jobs.PROMPT and all(f"python -m fogmap.jobcmd {c} " in mcp_jobs.PROMPT for c in ("next", "add", "check", "count"))
    b = box(tmp_path / "tools")
    b.start(PURPOSE, "r")
    (tmp_path / "events.json").write_text(json.dumps({"step": "human", "result": "asked", "by": "ai:에이전트 입구", "source": "MCP 툴", "quote": PURPOSE}), encoding="utf-8")
    assert job(tmp_path, "add", "record.jsonl", "events.json", "--run", "r").returncode == 0
    for name, batch in GOOD:
        same = job(tmp_path, "next", "record.jsonl").stdout.strip()
        assert same and same in b.next(), name
        (tmp_path / "events.json").write_text(json.dumps(batch, ensure_ascii=False), encoding="utf-8")
        assert job(tmp_path, "add", "record.jsonl", "events.json").returncode == 0, name
        b.add(batch)
    assert "조사 끝" in job(tmp_path, "next", "record.jsonl").stdout
    (tmp_path / "events.json").write_text('[{"step": "pick", "result": "picked", "item": 99}]', encoding="utf-8")
    assert job(tmp_path, "add", "record.jsonl", "events.json").returncode == 1
    assert job(tmp_path, "next", "../밖.jsonl").returncode == 2      # 작업 폴더 밖은 그대로 막힌다


@pytest.mark.parametrize("path", ["plugin/README.md", "plugin-map/README.md", "plugin/skills/research/SKILL.md", "service/frontend/src/components/InYourAi.tsx"])
def test_no_guide_shows_the_old_ways(path):
    text = read(path)
    assert not re.search(r"claude mcp add --scope|claude --plugin-url", text)


def test_guides_say_the_same_two_lines():
    for path in ("plugin/README.md", "plugin-map/README.md"):
        assert "claude plugin marketplace add https://setupmap.example.com/install/setupmap.json\nclaude plugin install setupmap@setupmap\n" in read(path)
    assert "claude plugin update fogmap@fogmap" in read("plugin/README.md")      # 이름을 바꾸기 전에 넣은 사람이 새 판을 받는 법
    assert "claude mcp remove --scope user fogmap" in read("plugin/README.md")      # 앞의 길로 넣은 사람이 옮기는 법


def test_intent_fields_are_the_ones_on_the_web():
    assert tuple(INTENT) == value(WEB / "clarify.py", "FIELDS") and LEVELS == value(WEB / "level.py", "TEXT")
    shown = dict(re.findall(r"field: '(\w+)', label: '([^']+)'", read("service/frontend/src/pages/cases/NewCase.tsx")))
    assert {k: v.split("(")[0] for k, v in shown.items()} == INTENT


def test_what_the_person_said_in_each_field_is_kept(tmp_path):
    b = box(tmp_path)
    b.start(PURPOSE, "r", intent={"cannot": " 돈이 드는 것 ", "who_where": "혼자 집에서", "have": " "}, level="light")
    [asked] = read_events(str(tmp_path / "fogmap-runs/r/record.jsonl"))
    assert asked["quote"] == f"{PURPOSE} / 누가, 어디서: 혼자 집에서 / 쓸 수 없는 것: 돈이 드는 것 / 정도: 가볍게 체험이나 발표용"
    b.start(PURPOSE, "plain")
    assert read_events(str(tmp_path / "fogmap-runs/plain/record.jsonl"))[0]["quote"] == PURPOSE      # 칸을 쓰지 않으면 앞과 같다


@pytest.mark.parametrize("wrong", [{"intent": {"color": "x"}}, {"intent": {"have": 3}}, {"intent": {"have": None}}, {"intent": ["x"]}, {"intent": []}, {"intent": ""}, {"intent": "x"}, {"intent": 0}, {"intent": 1}, {"intent": False}, {"intent": True},
                                   {"level": "best"}, {"level": ""}, {"level": 0}, {"level": False}, {"level": ["light"]}])
def test_unknown_fields_are_refused_and_nothing_starts(tmp_path, wrong):
    with pytest.raises(ToolError):
        box(tmp_path).start(PURPOSE, "r", **wrong)
    assert not (tmp_path / "fogmap-runs").exists()


def test_no_intent_at_all_is_fine(tmp_path):
    b = box(tmp_path)
    for name, given in (("a", {}), ("b", {"intent": None}), ("c", {"intent": {}})):
        b.start(PURPOSE, name, **given)
        assert read_events(str(tmp_path / f"fogmap-runs/{name}/record.jsonl"))[0]["quote"] == PURPOSE


def test_the_tool_offers_the_fields():
    start = next(t for t in tools_server.TOOLS if t["name"] == "fogmap_start")["inputSchema"]["properties"]
    assert list(start["intent"]["properties"]) == list(INTENT) and start["level"]["enum"] == list(LEVELS) and json.dumps(start)
