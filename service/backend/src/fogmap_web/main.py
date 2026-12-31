"""백엔드 앱. 실행: uvicorn fogmap_web.main:app --port 8000

파일이 생기면 저절로 꽂히는 자리 둘(없으면 건너뛰고, 있는데 약속한 이름이 없으면 뜨지 않는다):
    fogmap_web/db/startup.py  on_startup() -> None      요청을 받기 전에 한 번. 예외를 내면 앱이 뜨지 않는다
    fogmap_web/mcp/server.py  http_app() -> Starlette   /api/v1/mcp. 안쪽 앱의 경로도 "/api/v1/mcp" 로 만든다
"""
from collections.abc import Callable
from contextlib import AsyncExitStack, asynccontextmanager
from importlib import import_module
from importlib.util import find_spec

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from starlette.concurrency import run_in_threadpool
from starlette.routing import Route

from . import access_log
from .api import build_router, errors
from .auth.policy import Forbidden, Unauthenticated, authenticate
from .db import read
from .modules.m15_release import prom
from .modules.m15_release.metrics import Timing
from .settings import build_info, load

MCP_PATH = "/api/v1/mcp"


def plug(module: str, attr: str) -> Callable | None:
    parent = module.rpartition(".")[0]
    if find_spec(parent) is None or find_spec(module) is None:
        return None
    return getattr(import_module(module), attr)


class GuardedMcp:
    """MCP 도 다른 조작과 같은 인증을 거친다. 주체는 scope["state"]["principal"] 로 넘긴다."""

    def __init__(self, app: FastAPI, inner: Callable):
        self.app, self.inner = app, inner

    async def __call__(self, scope, receive, send):
        who = self.app.dependency_overrides.get(authenticate)
        principal = who() if who else await run_in_threadpool(authenticate, Request(scope))
        if principal is None:
            raise Unauthenticated()
        if principal.kind != "agent":  # 사람 세션과 ci 토큰은 이 입구로 들어오지 못한다
            raise Forbidden()
        state = {**scope.get("state", {}), "principal": principal}
        await self.inner({**scope, "state": state}, receive, send)


def check_settings() -> None:
    """DB 를 쓰는 판인데 세션 비밀값이 비면 뜨지 않는다. 뜨면 아무도 로그인하지 못한다."""
    s = load()
    if (s.db_host or s.db_sqlite) and not s.session_secret.strip():
        raise RuntimeError("FOGMAP_SESSION_SECRET 이 비어 있음")


async def alive() -> dict[str, str]:
    """살아 있음. async 라서 요청 스레드가 다 차 있어도 답한다(파드 준비 확인이 이것을 본다)."""
    return build_info()


def machine_metrics() -> PlainTextResponse:
    """방 안의 기계가 읽는 숫자(이슈 #675). nginx 가 바깥 문(8080)에서는 이 주소로 보내지 않고, 파드의 9102 에서만 연다."""
    try:
        with read() as db:
            body = prom.text(db)
    except Exception:  # DB 에 닿지 않아도 첫 층은 답한다
        body = prom.text(None)
    return PlainTextResponse(body, media_type=prom.TYPE)


def create_app() -> FastAPI:
    access_log.install()
    on_startup = plug("fogmap_web.db.startup", "on_startup")
    make_mcp = plug("fogmap_web.mcp.server", "http_app")
    mcp_app = make_mcp() if make_mcp else None

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        check_settings()
        if on_startup:
            await run_in_threadpool(on_startup)
        async with AsyncExitStack() as stack:
            if mcp_app:
                await stack.enter_async_context(mcp_app.router.lifespan_context(mcp_app))
            yield

    # 설명 화면(/docs·/openapi.json)은 로그인 없이 열리므로 끈다. 계약은 contracts/openapi.yaml
    app = FastAPI(title="FogMap", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    errors.install(app)
    app.add_middleware(Timing)  # 입구별 응답 시간(GET /ops/metrics)
    app.include_router(import_module("fogmap_web.api.health").public, prefix="/api/v1")  # 로그인 확인(스레드를 씀)을 거치지 않게 따로 꽂는다
    app.include_router(build_router())
    app.add_api_route("/health", alive, methods=["GET"])
    app.add_api_route("/api/health", alive, methods=["GET"])
    app.add_api_route("/metrics", machine_metrics, methods=["GET"])
    if mcp_app:
        app.router.routes.append(Route(MCP_PATH, endpoint=GuardedMcp(app, mcp_app)))
    return app


app = create_app()
