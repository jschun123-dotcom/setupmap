"""MCP 입구 /api/v1/mcp (contracts/mcp-tools.md, FR-080~085). 툴 다섯은 REST(api/agent.py)와 같은 함수를 부른다.

인증은 main.GuardedMcp 가 먼저 하고 주체를 넘겨준다. 오류는 정해진 낱말 하나로만 답한다:
unauthorized · not_found · gate_G1 · gate_G4 · conflict · invalid · unavailable
"""
import json
import logging
import time
from collections.abc import Callable

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent
from starlette.applications import Starlette

from ..api.errors import ApiError, Conflict, GateBlocked, Invalid, NotFound
from ..auth.policy import Principal
from ..db import read, tx
from ..modules.m02_cases import agent
from ..modules.m02_cases.example import MAX_EXAMPLES
from ..modules.m02_cases.level import TEXT as LEVELS
from ..modules.m02_cases.project_type import TYPES
from ..modules.m03_scope.draft import clean_link

PATH = "/api/v1/mcp"
WORDS = {NotFound: "not_found", Conflict: "conflict", Invalid: "invalid"}
log = logging.getLogger("fogmap_web.mcp")


def http_app() -> Starlette:
    # 바깥 이름은 수업 nginx 가 정하고, 쿠키를 쓰지 않아 다른 사이트가 이 입구를 빌려 쓸 수 없다. 그래서 이름 검사를 끈다
    return build().streamable_http_app(streamable_http_path=PATH, json_response=True, stateless_http=True,
                                       transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))


def build() -> MCPServer:
    server = MCPServer("fogmap", instructions="만들고 싶은 것을 말하면 찾아볼 범위안을 돌려주고, 확인하면 조사를 시작한다. "
                                              "start_research → confirm_scope → get_progress → get_result_summary 차례로 부른다.")

    @server.tool()
    def start_research(ctx: Context, situation: str | None = None, want: str | None = None, outcome: str | None = None,
                       who_where: str | None = None, scope_when: str | None = None, have: str | None = None,
                       cannot: str | None = None, examples: list[str] | None = None, level: str | None = None) -> CallToolResult:
        """조사를 맡긴다. situation(상황)·want(하려는 것)·outcome(바라는 모습) 가운데 하나는 적는다.
        examples 에는 "이런 것처럼" 하고 싶은 서비스나 저장소의 주소를 셋까지. 작업 번호와 범위안을 돌려준다.
        level 은 어느 정도로 만들지: light(가볍게 체험이나 발표용), service(실제로 쓸 서비스), expert(전문가나 연구 수준). 사람에게 물어 정하고, 모르면 비운다."""
        idea = dict(situation=situation, want=want, outcome=outcome, who_where=who_where, scope_when=scope_when, have=have,
                    cannot=cannot)

        def go(me: Principal) -> dict:
            long = {f"body.{k}": "too_long" for k, v in idea.items() if v and len(v) > 1000}
            if examples and (len(examples) > MAX_EXAMPLES or any(clean_link(u) is None for u in examples)):
                long["body.examples"] = "bad_address"
            if level is not None and level not in LEVELS:
                long["body.level"] = "unknown"
            if long:
                raise Invalid(long)
            return agent.start(me.user_id, me.token_id, idea, examples or [], level)
        return _run(ctx, "start_research", go)

    @server.tool()
    def confirm_scope(ctx: Context, job_id: int, skip_reason: str | None = None, project_types: list[str] | None = None) -> CallToolResult:
        """범위안을 확인하고 조사를 시작한다. 확인을 건너뛰려면 skip_reason 에 까닭을 적는다(확신이 기준 이상일 때만 됨).
        범위안을 보일 때 scope.project_types 의 짐작한 종류(chosen)도 함께 보이고, 사람이 고쳤을 때만 project_types 에 그 key 를 적는다: web, desktop, mobile, library, research, data, cli(명령줄 도구), plugin(플러그인·확장·스킬·MCP 서버), server(서버와 API), notebook(분석 노트북). 열에 없다고 하면 빈 목록.
        scope.project_types.more 에 글이 있으면(종류를 고치면 더 찾는 자리) 그 줄도 보인다. 종류를 고쳐 보내면 그 자리가 더해지고 바로 시작한다."""
        def go(me: Principal) -> dict:
            if project_types and (len(project_types) > len(TYPES) or set(project_types) - set(TYPES)):
                raise Invalid({"body.project_types": "unknown"})
            return agent.confirm(me.user_id, job_id, skip_reason, project_types)
        return _run(ctx, "confirm_scope", go)

    @server.tool()
    def get_progress(ctx: Context, job_id: int) -> CallToolResult:
        """지금 단계와 쓴 양(검색 수, 연 화면 수, 토큰)."""
        def go(me: Principal) -> dict:
            with read() as db:
                return agent.progress(db, me.user_id, job_id)
        return _run(ctx, "get_progress", go)

    @server.tool()
    def get_result_summary(ctx: Context, job_id: int) -> CallToolResult:
        """고른 것마다 이유와 출처 경로, 고르지 않은 것(not_handed)과 그 까닭. 조사가 끝난 뒤에 부른다.
        field 와 model_known 의 slot 의 자리 이름 뒤에 '(범위 확인 때 종류를 고쳐 더해진 자리)'가 붙은 것은 처음 보인 범위안에 없던 자리라고 함께 말한다. 사람에게 옮길 때는 get_design_files 의 반영지침 맨 위에 있는 '이미 있는 비슷한 프로젝트'와 '무엇이 다른가'를 먼저 보인다."""
        def go(me: Principal) -> dict:
            with tx() as db:
                return agent.result(db, me.user_id, job_id, "mcp", me.token_id)
        return _run(ctx, "get_result_summary", go)

    @server.tool()
    def get_design_files(ctx: Context, job_id: int) -> CallToolResult:
        """조사 결과를 설계 도구에 넣을 파일 넷(files 의 name 과 text). Intent-Specify.md 는 캔버스와 speckit 명세, 반영지침은 설계 전 단계(맨 위에 이미 있는 비슷한 프로젝트와 다른 점의 AI 초안),
        고른것은 speckit 계획에 쓴다. '자료 없음 — 확인 필요'인 칸은 채우지 말고 사람에게 묻는다. 조사가 끝난 뒤에 부른다."""
        def go(me: Principal) -> dict:
            with tx() as db:
                made = agent.design_files(db, me.user_id, job_id, "mcp", me.token_id)
            return {"job_id": job_id, "files": [{"name": k, "text": v} for k, v in made.items()]}
        return _run(ctx, "get_design_files", go)

    return server


def _run(ctx: Context, name: str, go: Callable[[Principal], dict]) -> CallToolResult:
    """주체를 확인하고, 걸린 시간을 남기고, 오류를 낱말로 바꾼다."""
    began, word = time.perf_counter(), None
    try:
        me = ctx.request_context.request.scope["state"]["principal"]
        if me.kind != "agent":
            word = "unauthorized"
        else:
            body = json.loads(json.dumps(go(me), ensure_ascii=False, default=str))
    except GateBlocked as e:
        word = f"gate_{e.block.gate_id}"
    except ApiError as e:
        word = next((w for kind, w in WORDS.items() if isinstance(e, kind)), "unavailable")
    except Exception:
        log.exception("툴 %s 오류", name)  # 까닭은 로그에만 둔다
        word = "unavailable"
    log.info("tool=%s ms=%.1f result=%s", name, (time.perf_counter() - began) * 1000, word or "ok")
    if word:
        return CallToolResult(content=[TextContent(type="text", text=word)], is_error=True)
    return CallToolResult(content=[TextContent(type="text", text=json.dumps(body, ensure_ascii=False))], structured_content=body)
