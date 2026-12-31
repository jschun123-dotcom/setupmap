"""쓰던 AI 안에서 부르는 안개지도 도구 열(MCP, 이 PC 의 표준 입출력). 하는 일은 fogmap/toolbox.py, 순서는 fogmap/steps.py.

    fogmap-mcp                      AI 도구가 띄운다. 한 줄에 JSON-RPC 하나
    python -m fogmap.tools_server   저장소에서 바로

환경 변수(모두 없어도 된다)
- FOGMAP_AGENT_TOKEN   안개지도 웹의 [에이전트 토큰]. 링크를 올릴 때만 있어야 한다. 읽을 순서는 없어도 도구가 스스로 이어 묻는다(fogmap/link.py)
- FOGMAP_JUDGE         on = 보내도 된다고 미리 답함(화면 없는 실행), off = 판정 모델을 쓰지 않음. 비우면 보내기 전에 묻는다
- FOGMAP_SERVER        서버 주소(처음 값 https://setupmap.example.com)
- FOGMAP_BY            누가 했는지로 적을 이름(예 ai:opus-5.6)
"""

import json
import os
import sys

from . import rpc
from .steps import Refused
from .toolbox import INTENT, LEVELS, Toolbox, ToolError

NAME, VERSION = "fogmap", "0.11.1"
INSTRUCTIONS = (
    "안개지도: 만들고 싶은 것에 필요한 방법·데이터·도구를 넓게 찾고, 무엇을 왜 버리고 골랐는지 기록으로 증명하고, 고른 것을 셋업으로 묶는다. "
    "읽고 판단하는 일은 네가 하고, 순서와 검사는 도구가 한다. "
    "fogmap_start 로 시작해, 도구가 알려 주는 '지금 할 일'을 하고 fogmap_add 로 넣기를 '조사 끝'이 나올 때까지 되풀이한 뒤 fogmap_map, fogmap_setup 을 부른다. 셋업을 깔고 첫 예제를 돌렸으면 결과를 fogmap_fix 에 넣는다. "
    "끊겼으면 fogmap_next. 실제로 연 페이지만 읽었다고 적는다. 사람이 하지 않은 말을 사람의 말로 적지 않는다.")

TEXT = {"type": "string"}
RUN = {"type": "string", "description": "조사 이름. 비우면 마지막에 쓴 조사"}
APPROVE = {
    "approved": {"type": "string", "description": "미리보기가 준 번호. 사람이 보내도 된다고 한 뒤에만"},
    "answer": {"type": "string", "description": "사람이 허락하며 한 말 그대로"}}


def _tool(name, title, about, props=None, need=(), reads=False, outside=False):
    return {"name": name, "title": title, "description": about,
            "inputSchema": {"type": "object", "properties": props or {}, "required": list(need), "additionalProperties": False},
            "annotations": {"title": title, "readOnlyHint": reads, "destructiveHint": False, "idempotentHint": reads, "openWorldHint": outside}}


TOOLS = [
    _tool("fogmap_start", "조사 시작",
          "만들고 싶은 것을 적어 조사를 시작한다. 기록은 작업 폴더에만 생기고 어디에도 보내지 않는다. 첫 할 일을 돌려준다.",
          {"purpose": {"type": "string", "description": "사람이 말한 그대로: 어떤 상황인가, 무엇을 하고 싶은가, 어떻게 되면 좋은가"},
           "intent": {"type": "object", "description": "사람이 칸마다 말한 것이 있으면. 말하지 않은 칸은 짐작해 채우지 말고 뺀다", "additionalProperties": False,
                      "properties": {k: {"type": "string", "description": v} for k, v in INTENT.items()}},
           "level": {"enum": list(LEVELS), "description": "어느 정도로 만들지: " + ", ".join(f"{k}({v})" for k, v in LEVELS.items()) + ". 사람이 골랐을 때만"},
           "name": {"type": "string", "description": "조사 이름(글자·숫자·-·_ 40자까지). 비우면 날짜"},
           "asked_by": {"type": "string", "description": "사람이 말했으면 human:사용자(처음 값), 다른 AI 의 지시면 ai:누구. 시작한 뒤에는 고칠 수 없음"}}, ["purpose"]),
    _tool("fogmap_tools", "쓰던 도구 알아보기",
          "작업 폴더에서 쓰는 언어, Python 판, 깔린 도구, 그래픽카드를 알아본다. 도구 목록 파일과 폴더 안 가상환경의 꾸러미 이름만 읽고, 폴더 밖은 읽지 않으며, 어디에도 보내지 않는다. "
          "처음 부르면 알아낸 것을 보여 주기만 한다. 사람이 맞다고 하면 approved 와 answer 를 넣어 다시 부른다. 안 해도 조사된다.",
          {"approved": {"type": "string", "description": "보여 준 글에 있던 번호. 사람이 맞다고 한 뒤에만"},
           "answer": {"type": "string", "description": "사람이 맞다고 하며 한 말 그대로"},
           "fix": {"type": "string", "description": "사람이 틀렸다고 고쳐 준 말 그대로"}}),
    _tool("fogmap_places", "볼 곳 목록",
          "미리 열어 확인해 둔 볼 곳(범용과 우주 분야). 이 PC 에 든 목록이라 인터넷에 묻지 않는다.",
          {"words": {"type": "string", "description": "만들고 싶은 것의 낱말. 분야 목록을 고르는 데만 쓴다"}}, reads=True),
    _tool("fogmap_next", "지금 할 일", "지금 단계에서 할 일, 남은 것, 넣을 꼴을 알려 준다. 기록에서 계산하므로 끊긴 조사도 이어진다.", {"run": RUN}, reads=True),
    _tool("fogmap_add", "기록 넣고 검사받기",
          "한 일을 기록에 넣는다. 모으기의 query 는 실제로 넣은 검색어를 그대로 적는다. 기록된 검색어와 실제 검색어가 다르면 안 된다. from_memory 는 찾기 전에 네가 이미 "
          "알던 이름이면 true 다(이름을 검색어에 넣어 찾은 것도). 앞 단계가 남았거나 이유·출처가 빠지면 까닭을 말하고 하나도 넣지 않는다. 넣으면 다음 할 일을 돌려준다. 여러 사건을 한 번에 넣어도 된다.",
          {"events": {"type": "array", "items": {"type": "object"}, "description": "사건 목록. 꼴은 '지금 할 일'에 나온다. seq·run·at 은 적지 않는다"},
           "run": RUN, "by": {"type": "string", "description": "누가 했나. ai:모델(판)"}}, ["events"]),
    _tool("fogmap_order", "읽을 순서",
          "거르기를 지난 후보를 읽을 차례로 세운다. 판정 모델에게 물으려면 목적 글과 후보 이름, 종류가 서버로 나가므로, 처음 부르면 보낼 것을 보여 주기만 한다. "
          "사람이 보내도 된다고 할 때만 approved 와 answer 를 넣어 다시 부른다. 토큰은 도구가 스스로 받는다. 보내지 않으면 이 PC 에서 목적과 낱말이 겹치는 것부터 세운다. "
          "읽기 시작하기 전에 한 번 부른다. 후보가 적어도 부른다.",
          {"run": RUN, "purpose": {"type": "string", "description": "보낼 목적 글. 상황, 하고 싶은 것, 바라는 결과를 한 줄씩 세 줄로 적으면 웹과 같은 글이 되어 바라는 결과까지 보고 순서를 매긴다. "
                                                             "사람이 말한 것만 적고, approved 를 넣어 다시 부를 때도 같은 글을 넣는다. 비우면 범위안의 목적(한 줄)"}, **APPROVE}, outside=True),
    _tool("fogmap_map", "안개지도 만들기", "끝난 조사를 한 장짜리 HTML 과 고른 것 정리 글로 작업 폴더에 만든다. 세어 낸 숫자도 돌려준다.", {"run": RUN}),
    _tool("fogmap_setup", "셋업 묶음 만들기",
          "고른 것을 작업 폴더에 셋업으로 묶는다(까는 법, 첫 작업 예제, 필요한 키, 컴포즈 파일, 고른 이유, 증명). 꾸러미와 판이 공식 등록소에 있는지, 파이썬 꾸러미 판들이 "
          "함께 풀리는지 깔지 않고 확인한다(uv 가 없으면 못 봤다고 적음). 안 풀리면 만들지 않고 부딪치는 것과 낮추면 되는 판을 알려 준다. 사용자의 파이썬에 맞는 설치 파일이 없으면 되는 파이썬 판을 알려 준다. "
          "깔거나 띄우거나 예제를 돌리지는 않는다. 꾸러미가 있으면 example 을 써서 넣고, 쓸 수 없으면 no_example 에 까닭을 적는다.",
          {"components": {"type": "array", "items": {"type": "object", "properties": {
              "item": {"type": "integer", "description": "고른 항목 번호"},
              "package": {"type": "object", "properties": {"registry": {"enum": ["pypi", "npm"]}, "name": TEXT, "version": TEXT},
                          "required": ["registry", "name", "version"], "description": "코드에 넣어 쓰는 것. 정확한 판"},
              "run": {"type": "object", "description": "컨테이너로 띄우는 것: service, image(판까지), origin_url(이미지를 확인한 공식 주소), ports(예 8080:8080. 이 PC 에서만 열림), env(이름만), command, volumes(예 [{\"name\": \"app-data\", \"target\": \"/data\"}]. 이 PC 의 폴더는 붙이지 않음)"},
              "parts": {"type": "array", "description": "이 고른 것이 돌려면 함께 떠야 하는 컨테이너. 예: 작업 기록을 남길 Postgres. 공식 페이지에 필요하다고 적힌 것만. 따로 파일을 손으로 더하지 않는다",
                        "items": {"type": "object", "properties": {"name": TEXT, "why": {"type": "string", "description": "왜 함께 떠야 하나 한 줄"},
                                  "run": {"type": "object", "description": "위의 run 과 같은 꼴"}}, "required": ["name", "why", "run"]}},
              "use": {"type": "string", "description": "무엇에 어떻게 쓰는지 한 줄"},
              "keys": {"type": "array", "description": "쓰려면 있어야 하는 키나 토큰. 이름과 받는 곳만 적고 값은 절대 적지 않는다. 없어도 쓰는 것을 확인했으면 빈 목록, 모르면 칸을 뺀다",
                       "items": {"type": "object", "properties": {
                           "name": {"type": "string", "description": "환경 변수 이름. 대문자, 숫자, _ (예 NASA_API_KEY)"},
                           "url": {"type": "string", "description": "가입하거나 키를 받는 공식 페이지"},
                           "note": {"type": "string", "description": "무료인지, 어디를 누르면 나오는지"}}, "required": ["name", "url"]}},
              "form": {"enum": ["app", "data_script", "mcp_server", "skill"],
                       "description": "package 도 run 도 없는 것의 종류. 프로그램·웹 서비스는 app, 내려받는 자료는 data_script(비우면 이것)"},
              "grade": {"enum": ["official", "community", "unverified"]}}, "required": ["item"]}},
           "run": RUN, "folder": {"type": "string", "description": "만들 폴더(처음 값 fogmap-setup). 작업 폴더 안"},
           "name": {"type": "string", "description": "묶음 이름"},
           "example": {"type": "object", "description": "깐 뒤 바로 돌려 보는 첫 작업 예제. 고른 꾸러미로 이 프로젝트의 가장 작은 일을 한 번 한다", "properties": {
               "title": {"type": "string", "description": "무엇을 해 보는지 한 줄. 처음 보는 사람이 읽는 말로"},
               "explain": {"type": "string", "description": "어떤 연습 자료로 무엇을 하고 결과를 어떻게 읽는지 두세 문장"},
               "code": {"type": "string", "description": "파일 하나. 셋업의 꾸러미와 표준 라이브러리만 쓰고, 일의 중심이 되는 꾸러미를 실제로 부른다. "
                        "인터넷, 키, 환경 변수, 입력 받기, 화면 창, 다른 프로그램 없이 1분 안에 끝난다. 자료는 코드 안에서 작게 만들고 난수는 씨앗을 고정한다. "
                        "마지막에 결과를 JSON 객체 한 줄로 찍는다(값은 수, 이름은 영어)"},
               "expect": {"type": "array", "description": "일이 제대로 됐으면 꼭 지켜질 칸과 범위. 코드가 심어 둔 답에서 셈할 수 있는 것만", "items": {
                   "type": "object", "properties": {"key": TEXT, "min": {"type": "number"}, "max": {"type": "number"}}, "required": ["key", "min", "max"]}},
               "uses": {"type": "object", "description": "부르는 이름과 꾸러미 이름이 다를 때만. 예 {\"PIL\": \"pillow\"}"},
               "language": {"enum": ["python", "node"], "description": "비우면 셋업의 꾸러미를 보고 정함. node 는 import 를 쓰는 모듈"}},
               "required": ["title", "explain", "code", "expect"]},
           "no_example": {"type": "string", "description": "예제를 쓸 수 없는 까닭. 예: 키가 있어야만 도는 꾸러미뿐임"}}, ["components"], outside=True),
    _tool("fogmap_fix", "첫 예제 가리고 고치기",
          "셋업을 깔고 첫 작업 예제를 돌린 결과를 넣으면 기대 결과와 맞는지 가린다. 다르면 원인과 고친 코드를 받아 셋업의 예제 파일을 바꾼다. 다시 돌려 또 넣는다. 세 번까지. "
          "이 도구는 명령을 돌리거나 깔지 않는다. 한 번에 셋 가운데 하나만 넣는다: ① output 과 exit_code(돌린 결과) ② cause 와 change, 코드를 고치면 code ③ stop(고칠 수 없는 까닭). "
          "기대 결과는 바꿀 수 없다. 예제 파일을 직접 고치지 않는다. 고친 앞뒤와 까닭은 셋업의 FIXES.md 에 남는다. "
          "기대한 값을 그대로 적어 넣는 흔한 꼴은 거절하고, 숨긴 것은 못 막는다. 그래서 고쳐서 돈 것은 '고쳐서 돎(고친 곳 n군데, 확인하세요)'으로 끝난다.",
          {"run": RUN, "folder": {"type": "string", "description": "셋업 폴더(처음 값 fogmap-setup)"},
           "output": {"type": "string", "description": "GUIDE.md 의 줄로 돌려 화면에 나온 글 그대로, 오류까지. 까는 데서 막혔으면 그 오류. 돌리지 않은 것을 적지 않는다"},
           "exit_code": {"type": "integer", "description": "그 명령의 끝 코드. 시간 한도(60초)를 넘어 멈췄으면 124"},
           "cause": {"type": "string", "description": "오류를 읽고 짚은 원인 하나"},
           "change": {"type": "string", "description": "무엇을 바꾸나 한 줄"},
           "code": {"type": "string", "description": "고친 예제 파일 전체. 규칙은 fogmap_setup 의 example.code 와 같다. 꾸러미를 다시 까는 것처럼 파일을 바꾸지 않으면 뺀다. Node 예제의 코드는 받지 않는다"},
           "uses": {"type": "object", "description": "고친 코드가 부르는 이름과 꾸러미 이름이 다를 때만. fogmap_setup 의 example.uses 와 같다"},
           "stop": {"type": "string", "description": "고칠 수 없는 까닭: 자료 주소가 죽음, 돈이 드는 열쇠나 가입이 필요함, 옳게 셈해도 기대 결과가 나올 수 없음"}}),
    _tool("fogmap_share", "링크로 보이기(고를 때만)",
          "지도를 서버에 올려 링크를 받는다. 사람이 링크를 원할 때만 쓴다. 처음 부르면 무엇이 올라가는지 보여 주기만 하고, 사람이 허락하면 approved 와 answer 를 넣어 다시 부른다.",
          {"run": RUN, **APPROVE}, outside=True),
]


def make_call(box):
    def call(name, args):
        known = next(t for t in TOOLS if t["name"] == name)["inputSchema"]
        if extra := set(args) - set(known["properties"]):
            return f"모르는 칸: {', '.join(sorted(extra))}. 쓸 수 있는 칸: {', '.join(known['properties'])}", True
        if lack := [k for k in known["required"] if k not in args]:
            return f"빠진 칸: {', '.join(lack)}", True
        for k, v in args.items():                    # 글이어야 할 칸에 다른 것이 오면 도구 안에서 죽지 않게
            if known["properties"][k].get("type") == "string" and v is not None and not isinstance(v, str):
                return f"{k} 는 글이어야 함", True
        try:
            said = getattr(box, name.removeprefix("fogmap_"))(**args)
            return said, False, getattr(said, "fields", None)
        except Refused as e:
            return "넣지 않음. 고쳐서 다시 넣을 것:\n" + "\n".join(f"- {p}" for p in e.problems), True
        except ToolError as e:
            return str(e), True
        except OSError as e:
            return f"파일을 쓰거나 읽지 못함: {e.strerror}", True
    return call


def serve(box, lines, out):
    """한 줄에 요청 하나, 한 줄에 답 하나. 답 말고는 표준 출력에 쓰지 않는다."""
    call = make_call(box)
    for line in lines:
        if not line.strip():
            continue
        try:
            msg = json.loads(line.decode("utf-8"))
        except ValueError:
            reply = rpc.error(None, -32700, "JSON을 읽지 못함")
        else:
            try:
                reply = rpc.handle(msg, TOOLS, call, NAME, VERSION, INSTRUCTIONS)
            except Exception as e:                   # 도구 하나의 잘못으로 서버가 꺼지면 조사가 끊긴다
                print(f"{type(e).__name__}: {e}", file=sys.stderr)
                reply = rpc.error(msg.get("id") if isinstance(msg, dict) else None, -32603, f"도구 안의 오류({type(e).__name__})")
        if reply is not None:
            out.write(json.dumps(reply, ensure_ascii=False).encode("utf-8") + b"\n")
            out.flush()


def main():
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    serve(Toolbox(by=os.environ.get("FOGMAP_BY")), sys.stdin.buffer, sys.stdout.buffer)
    return 0


if __name__ == "__main__":
    sys.exit(main())
