"""셋업 폴더를 열면 쓰던 AI가 저절로 읽는 파일 셋(이슈 #581, 결정 147). 쓰던 AI 쪽의 묶음(bundle.py, 형식 7)과 웹의 셋업(m10_setups)이 함께 쓴다.

    build(...)        {"AGENTS.md": 글, "CLAUDE.md": 한 줄, ".mcp.json": 이을 MCP 서버가 있을 때만}
    guide_lines(...)  안내 글에 넣는 절: 무엇이 저절로 읽히고, 셋업이 작업 폴더의 아래에 있으면 무엇을 하나

공식 문서에서 확인한 것(2026-12-28)
- code.claude.com/docs/en/memory: 켤 때 읽는 것은 지금 폴더와 그 위의 CLAUDE.md. 아래 폴더의 것은 그 폴더의 파일을 다룰 때 읽는다. 맨글의 @경로 는 그 파일을
  끌어오고(적힌 파일의 자리에서 셈), 코드 표시와 코드 울타리 안의 것은 끌어오지 않는다. AGENTS.md 는 CLAUDE.md 가 없을 때만 읽어, CLAUDE.md 에서 끌어오라고 한다
- code.claude.com/docs/en/mcp: .mcp.json 은 프로젝트 맨 위에 두고 mcpServers 아래에 command, args, env. ${이름} 은 환경 변수로 바뀐다. 켤 때 써도 되는지 묻는다
- agents.md: 꼭 있어야 하는 칸이 없는 마크다운

지킬 것
- 이 글은 AI가 지시로 읽는다. 목적, 이름, 쓰는 법처럼 기록에서 온 글은 모두 코드 표시나 울타리 안에 넣어 @org/name 같은 이름이 파일을 끌어오지 않게 한다
- 비밀값은 받지도 적지도 않는다. 키는 이름만, 연결 설정에는 ${이름} 으로
- 모르는 것은 짓지 않는다. 종류가 MCP 서버라고 적힌 것만 서버로 보고, 실행 명령과 인자가 셋업에 적힌 것만 연결 설정에 넣는다.
  나머지는 손으로 이을 까닭과 볼 곳을 적는다
"""

import json
import re

AGENTS, CLAUDE, MCP = "AGENTS.md", "CLAUDE.md", ".mcp.json"
SERVER = "mcp_server"      # 고른 것의 form
MCP_DOC = "https://code.claude.com/docs/en/mcp"
_VENV = ".venv\\Scripts\\python"


def _code(text):
    from .bundle import _code as code
    return code(" ".join(str(text).split()))


def _fence(text):
    marks = "`" * max(3, max((len(m) for m in re.findall(r"`+", text)), default=0) + 1)
    return [f"{marks}text", text, marks]


def connection(run=None, keys=()):
    """(.mcp.json 에 넣을 것, None) 또는 (None, 넣지 못한 까닭). 실행 명령과 인자가 셋업에 적혀 있는 컨테이너만 넣는다.
    꾸러미의 이름은 실행 명령이 아니고, 등록소의 답만으로는 명령과 꼭 줄 인자를 알 수 없다."""
    if not run:
        return None, "실행 명령과 인자를 확인하지 못함"
    if run.get("ports"):
        return None, "포트로 여는 서버라 연결할 주소의 경로를 확인하지 못함"
    if not run.get("command"):
        return None, "컨테이너에 줄 실행 명령과 인자를 확인하지 못함"
    names = list(dict.fromkeys([*(run.get("env") or []), *keys]))
    args = ["run", "-i", "--rm", *(x for n in names for x in ("-e", n)), *(x for v in run.get("volumes") or [] for x in ("-v", f"{v['name']}:{v['target']}")),
            run["image"], *run["command"]]
    return {"type": "stdio", "command": "docker", "args": args, **({"env": {n: f"${{{n}}}" for n in names}} if names else {})}, None


def connect(servers):
    """servers: 고른 것 가운데 종류가 MCP 서버(form 이 SERVER)인 것 [{name, url, run, keys}]. 이름으로 짐작하지 않는다: mcp 라는 이름의 라이브러리와 클라이언트도 있다.
    ({연결 이름: 설정}, 손으로 이을 것 [{name, url, why}])."""
    made, by_hand = {}, []
    for s in servers:
        entry, why = connection(s.get("run"), s.get("keys") or ())
        if entry:
            made[s["run"]["service"]] = entry      # 서비스 이름은 셋업 안에서 겹치지 않는다(묶음 검사)
        else:
            by_hand.append({"name": s["name"], "url": s.get("url"), "why": why})
    return made, by_hand


def _hand_lines(by_hand):
    return [f"- 손으로 이어야 하는 MCP 서버: {_code(x['name'])}. 까닭: {x['why']}. 실행 줄을 볼 곳: " + (_code(x["url"]) if x.get("url") else "그 서버의 공식 문서")
            + f". 연결 설정의 꼴: `{MCP_DOC}`" for x in by_hand]


def build(title, purposes, rows, commands, check, servers=(), reasons="PROOF.md", guide="GUIDE.md", left=()):
    """title: 셋업의 이름과 판, purposes: 만들려는 것(글들. 비면 적지 않았다고 함), rows: 고른 것 [{place, name, version, use}](판이 없으면 깔지 않는 것),
    commands: 깔고 띄우는 줄들, check: {"command", "expect": 맞는 결과 한 줄} 또는 {"why": 없는 까닭},
    servers: connect 에 넣는 것, left: 셋업에 넣지 않은 고른 것 [{place, name}]"""
    config, by_hand = connect(servers)
    out = ["# 이 폴더에서 만들 때 지킬 것", "", f"안개지도가 조사해 고른 셋업 {_code(title)}. 여기서 만들 때는 아래의 고른 것과 판을 쓴다. 경로와 명령은 이 파일이 있는 폴더 기준.", ""]
    said = [p.strip() for p in purposes if p and p.strip()]
    out += ["## 만들려는 것", "", *([x for p in said for x in (*_fence(p), "")] or ["이 셋업에는 적지 않음. 만들기 전에 사람에게 묻는다.", ""])]
    out += ["## 고른 것과 판", ""]
    for r in rows:
        out.append(f"- {r['place']}: {_code(r['name'])}, " + (f"판 {_code(r['version'])}" if r.get("version") else "꾸러미가 아님")
                   + (f". 쓰는 법: {_code(r['use'])}" if r.get("use") else ""))
    out += ["", f"고른 까닭은 `{reasons}`."]
    if left:
        out += ["", "고르기는 했으나 셋업에 넣지 않은 것(방법, 지표처럼 깔지 않는 것):", "", *(f"- {x['place']}: {_code(x['name'])}" for x in left)]
    lines = [*commands, check.get("command") or ""]
    out += ["", "## 돌리는 명령", "", *(["```", *commands, "```"] if commands else [f"깔거나 띄울 것이 없음. 받는 법은 `{guide}`."])]
    if any(_VENV in x for x in lines):
        out += ["", f"macOS와 Linux에서는 `{_VENV}` 자리에 `.venv/bin/python`."]
    out += ["", "## 다 만든 뒤 스스로 확인", ""]
    if check.get("command"):
        out += ["```", check["command"], "```", "", *([check["expect"]] if check.get("expect") else []),
                "이 줄은 셋업이 그대로 도는지만 본다. 새로 만든 것은 그것의 시험을 따로 돌려 확인한다."]
    else:
        out.append(f"셋업에 확인하는 명령이 없음. 까닭: {_code(check['why'])}. 만든 것의 시험을 써서 돌린다.")
    if config or by_hand:
        out += ["", "## MCP 서버", ""]
        if config:
            out.append(f"`{MCP}`에 이어 둠: " + ", ".join(_code(n) for n in config) + ". 셋업에 적힌 이미지와 명령으로 만든 설정이고 띄워 보지는 않음. 안 뜨면 공식 페이지의 실행 줄로 고친다.")
        out += _hand_lines(by_hand)
    out += ["", "## 하지 말 것", "",
            "- 고른 것과 판을 까닭 없이 바꾸지 않는다. 같은 일을 하는 다른 것을 더하지도 않는다. 바꿔야 하면 무엇을 왜 바꿨는지 `CHANGES.md`에 남긴다",
            "- 비밀값을 코드, 이 파일, 연결 설정에 적지 않는다. 환경 변수의 이름만 쓴다",
            "", f"까는 법과 처음 해 볼 것, 필요한 키, 확인하지 않은 것은 `{guide}`를 먼저 읽는다."]
    files = {AGENTS: "\n".join(out) + "\n", CLAUDE: f"@{AGENTS}\n"}
    if config:
        files[MCP] = json.dumps({"mcpServers": config}, ensure_ascii=False, indent=2) + "\n"
    return files


def guide_lines(servers=(), purpose=True, folder="fogmap-setup"):
    """servers: build 에 넣은 것. purpose: AGENTS.md 에 목적을 적었나. folder: 셋업 폴더의 처음 이름."""
    config, by_hand = connect(servers)
    out = ["## 쓰던 AI가 저절로 읽는 파일", "",
           f"- `{AGENTS}`: {'만들려는 것, ' if purpose else ''}고른 것과 판, 돌리고 확인하는 명령. `{CLAUDE}`: Claude Code가 그 글을 끌어와 읽게 하는 한 줄",
           "- 이 폴더를 바로 열어 AI를 켜면 더 할 일이 없음",
           f"- 이 폴더가 작업 폴더의 아래에 있으면 켤 때 읽히지 않음. 작업 폴더 맨 위의 `{CLAUDE}`에 아래 한 줄을 더함(없으면 새로 만들고, 있으면 있던 글은 그대로 둠. 폴더 이름이 다르면 그 이름으로)",
           "", "```", f"@{folder}/{AGENTS}", "```", "",
           f"- `{AGENTS}`를 읽는 다른 도구(Codex 등)는 작업 폴더 맨 위의 `{AGENTS}`에 '`{folder}/{AGENTS}`를 먼저 읽고 따름'이라고 한 줄 더함"]
    if config:
        out += [f"- `{MCP}`: 고른 MCP 서버의 연결 설정. 이 폴더가 작업 폴더의 아래에 있으면 작업 폴더 맨 위로 옮김(이미 있으면 `mcpServers` 안의 것만 더함). 처음 켤 때 써도 되는지 물음",
                "- 연결 설정에는 값이 없음. 키가 필요한 서버면 환경 변수의 이름만 적고, `.env`는 저절로 읽히지 않으니 AI를 켜기 전에 환경 변수로 넣음"]
    out += _hand_lines(by_hand)
    if purpose:
        out.append(f"- 이 폴더를 남에게 건넬 때는 `{AGENTS}`의 '만들려는 것'을 먼저 봄. 조사할 때 적은 목적이 그대로 들어 있음")
    return [*out, ""]
