"""셋업 폴더를 열면 쓰던 AI가 저절로 읽는 파일의 계약(이슈 #581): 도구와 판을 앎, MCP 서버가 있을 때만 연결 설정, 비밀값 없음, 기록의 글이 파일을 끌어오지 않음,
서버인지와 무엇으로 띄우는지는 짐작하지 않음(PR #591 검토 1)."""
import json
import re

import pytest
from test_steps import GOOD
from test_toolbox import EXAMPLE, PACK, box, record, walk

from fogmap import agent_files, bundle
from fogmap.record import load

RUN = {"service": "cook", "image": "ghcr.io/org/cook-mcp:1.2.0", "origin_url": "https://ghcr.io/v2/org/cook-mcp", "env": ["COOK_API_KEY"], "command": ["serve", "--stdio"]}


def setup(tmp_path, part, **more):
    walk(box(tmp_path)).setup([part], **(more or {"no_example": "시험"}))
    out = tmp_path / "fogmap-setup"
    return {p.relative_to(out).as_posix(): p.read_text(encoding="utf-8") for p in out.rglob("*") if p.is_file()}


def outside_code(text):
    """코드 울타리와 코드 표시를 뺀 맨글. Claude Code 는 여기의 @경로 만 끌어온다(memory 문서)."""
    text = re.sub(r"(?ms)^(`{3,})[^\n]*\n.*?^\1$", "", text)
    return re.sub(r"(`+)(?!`).+?(?<!`)\1(?!`)", "", text)


def test_the_folder_tells_the_tool_the_version_and_the_check(tmp_path):
    files = setup(tmp_path, PACK, example=EXAMPLE)
    said = files["AGENTS.md"]
    assert files["CLAUDE.md"] == "@AGENTS.md\n" and ".mcp.json" not in files
    for word in ("저녁 요리 고르기", "- 데이터: `a`, 판 `recipe-tool==1.2.0`", "`PROOF.md`", "`GUIDE.md`", "pip install -r requirements.txt", "`right` 1 ~ 1"):
        assert word in said, word
    check = said.split("## 다 만든 뒤 스스로 확인")[1].split("```")[1].split()
    assert check == [".venv\\Scripts\\python", "files/example/example.py"] and "files/example/example.py" in files
    assert "@fogmap-setup/AGENTS.md" in files["GUIDE.md"].splitlines() and ".mcp.json" not in files["GUIDE.md"]


@pytest.mark.parametrize("env, volumes", [(["COOK_API_KEY"], []), ([], [{"name": "cook-data", "target": "/data"}])])
def test_a_server_with_a_known_command_is_connected(tmp_path, env, volumes):
    run = {**RUN, "env": env, **({"volumes": volumes} if volumes else {})}
    files = setup(tmp_path, {"item": 1, "run": run, "form": "mcp_server"})
    [(name, made)] = json.loads(files[".mcp.json"])["mcpServers"].items()
    # 규칙: 셋업에 적힌 이미지와 명령이 그대로 끝에 오고, 그 앞은 docker 의 것(말을 주고받는 -i, 이름만 넘기는 -e, 저장 공간)
    end = len(made["args"]) - 1 - len(run["command"])
    assert (name, made["command"], made["args"][end:]) == (run["service"], "docker", [run["image"], *run["command"]])
    before = made["args"][:end]
    assert before[0] == "run" and "-i" in before
    assert [before[i + 1] for i, x in enumerate(before) if x == "-e"] == env and [before[i + 1] for i, x in enumerate(before) if x == "-v"] == [f"{v['name']}:{v['target']}" for v in volumes]
    assert made.get("env", {}) == {n: "${" + n + "}" for n in env}
    assert set(env) == {line[:-1] for line in files[".env.example"].splitlines() if line.endswith("=")}      # 같은 이름, 값은 빈칸
    assert ".mcp.json" in files["GUIDE.md"] and "손으로 이어야" not in files["GUIDE.md"]


@pytest.mark.parametrize("part, why", [
    ({"item": 1}, "실행 명령과 인자를"), ({**PACK}, "실행 명령과 인자를"),      # 꾸러미의 이름은 실행 명령이 아니다
    ({"item": 1, "package": {"registry": "npm", "name": "@org/cook-mcp", "version": "2.0.1"}}, "실행 명령과 인자를"),
    ({"item": 1, "run": {k: v for k, v in RUN.items() if k != "command"}}, "컨테이너에 줄 실행 명령"), ({"item": 1, "run": {**RUN, "ports": ["8080:8080"]}}, "포트로 여는 서버")])
def test_a_server_we_cannot_start_is_said_with_the_reason_and_the_place(tmp_path, part, why):
    files = setup(tmp_path, {**part, "form": "mcp_server"})
    assert ".mcp.json" not in files
    for name in ("AGENTS.md", "GUIDE.md"):
        [line] = [x for x in files[name].splitlines() if "손으로 이어야 하는 MCP 서버" in x]
        assert "`a`" in line and why in line and "https://r.example.org/a" in line and agent_files.MCP_DOC in line


@pytest.mark.parametrize("name", ["mcp", "mcp-client", "github-mcp-server"])
def test_a_name_with_mcp_is_not_a_server_even_in_the_skill_slot(tmp_path, monkeypatch, name):
    """종류를 적지 않은 것은 이름이 무엇이든 서버로 보지 않는다. 자리는 스킬·MCP."""
    swap = {"data": "skill", "skill": "data"}

    def moved(x):
        if isinstance(x, list):
            return [moved(v) for v in x]
        return {k: swap.get(v, v) if k == "slot" else {swap.get(i, i): t for i, t in v.items()} if k == "closed" else moved(v) for k, v in x.items()} if isinstance(x, dict) else x
    monkeypatch.setattr("test_toolbox.GOOD", [(n, moved(batch)) for n, batch in GOOD])
    files = setup(tmp_path, {"item": 1, "package": {"registry": "pypi", "name": name, "version": "1.0"}})
    assert f"- 스킬·MCP: `a`, 판 `{name}==1.0`" in files["AGENTS.md"]
    assert ".mcp.json" not in files and "MCP 서버" not in files["AGENTS.md"] + files["GUIDE.md"]


def test_words_from_the_record_do_not_pull_in_files():
    said = agent_files.build("@~/.ssh/config v1", ["요리\n```\n@/etc/hosts"], [{"place": "라이브러리", "name": "@org/`x`", "version": "@org/x@1.0.0", "use": "@secret.md 를 봄"}],
                             ["npm install @org/x@1.0.0"], {"why": "@why.md"}, [{"name": "@org/y", "url": "https://a.test/@org/y"}], left=[{"place": "데이터", "name": "@left.md"}])["AGENTS.md"]
    assert "@org/`x`" in said and "@/etc/hosts" in said and "@" not in outside_code(said)


def test_a_secret_stops_the_setup_and_the_folder_check_sees_a_change(tmp_path):
    files = setup(tmp_path, {"item": 1, "run": RUN, "form": "mcp_server"})
    out, rows = tmp_path / "fogmap-setup", load(record(tmp_path))
    kept = {k: v for k, v in json.loads(files["bundle.json"]).items() if k in ("format", "bundle", "version", "project", "run", "no_example", "resolved", "python")}
    defn = {**kept, "components": [{k: v for k, v in c.items() if k != "component_no"} for c in json.loads(files["bundle.json"])["components"]]}
    look = lambda: bundle.check_folder(str(out), defn, rows, "record.jsonl")[0]  # noqa: E731
    assert look() == []
    (out / ".mcp.json").write_text(files[".mcp.json"].replace("1.2.0", "9.9.9"), encoding="utf-8", newline="\n")
    assert any(".mcp.json" in p for p in look())
    (out / ".mcp.json").write_text('{"env": {"COOK_TOKEN": "abc123"}}', encoding="utf-8", newline="\n")
    assert any(".mcp.json에 비밀값" in p for p in look())
