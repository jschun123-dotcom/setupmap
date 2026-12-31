"""오류 응답의 모양을 정하는 한 곳.

    401·403·404·405·409(상태)·422  {"code": "...", "message": "..."}   422 는 fields 를 더함
    409(게이트)                    openapi.yaml GateBlock 그대로. gate_id 가 있으면 게이트다

조작은 아래 예외를 던지기만 한다. 남의 자원과 없는 자원은 둘 다 NotFound() 로, 응답이 같다.
"""
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException


class NextAction(BaseModel):
    action: str
    kind: Literal["self", "request", "bypass"]


class GateBlock(BaseModel):
    gate_id: Literal["G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9"]
    variant: str | None = None
    message: str
    release_subject: str
    next_actions: list[NextAction]
    targets: list[int] | None = None


class ApiError(Exception):
    status = 500
    code = "error"
    message = "처리하지 못했습니다."

    def __init__(self, message: str | None = None):
        super().__init__(message or self.message)
        self.message = message or self.message


class Unauthenticated(ApiError):
    status, code, message = 401, "unauthenticated", "로그인이 필요합니다."


class Forbidden(ApiError):
    status, code, message = 403, "forbidden", "권한이 없습니다."


class NotFound(ApiError):
    status, code, message = 404, "not_found", "찾을 수 없습니다."


class Conflict(ApiError):
    """게이트가 아닌 상태 거부(이미 고정된 판, 두 번째 결정 등)."""

    status, code, message = 409, "conflict", "지금 상태에서는 할 수 없습니다."


class Invalid(ApiError):
    """직접 던질 때도 어느 칸이 왜 틀렸는지 적는다. 예: Invalid({"body.title": "too_long"})"""

    status, code, message = 422, "invalid", "입력을 확인해 주세요."

    def __init__(self, fields: dict[str, str], message: str | None = None):
        super().__init__(message)
        self.fields = [{"field": field, "reason": reason} for field, reason in fields.items()]


class GateBlocked(Exception):
    def __init__(self, block: GateBlock):
        super().__init__(block.gate_id)
        self.block = block


_HTTP = {401: Unauthenticated, 403: Forbidden, 404: NotFound, 409: Conflict, 422: Invalid}


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError):
        body = {"code": exc.code, "message": exc.message}
        if isinstance(exc, Invalid):
            body["fields"] = exc.fields
        return JSONResponse(body, exc.status)

    @app.exception_handler(GateBlocked)
    async def gate_blocked(_: Request, exc: GateBlocked):
        return JSONResponse(exc.block.model_dump(exclude_none=True), 409)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException):
        """라우터가 내는 404·405 도 같은 모양으로. Allow 같은 머리말은 지킨다."""
        if exc.status_code == 405:
            code, message = "method_not_allowed", "이 주소에서 쓸 수 없는 방법입니다."
        else:
            kind = _HTTP.get(exc.status_code, ApiError)
            code, message = kind.code, kind.message
        return JSONResponse({"code": code, "message": message}, exc.status_code, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError):
        """어느 칸이 왜 틀렸는지만. 기본 응답은 입력값(비밀번호 포함)을 되돌려 주므로 쓰지 않는다."""
        fields = [{"field": ".".join(str(p) for p in e["loc"]), "reason": e["type"]} for e in exc.errors()]
        return JSONResponse({"code": Invalid.code, "message": Invalid.message, "fields": fields}, 422)
