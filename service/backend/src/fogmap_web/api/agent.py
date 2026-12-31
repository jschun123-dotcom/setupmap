"""에이전트 입구 REST (UC_06). MCP 툴(mcp/server.py)과 같은 함수를 부른다."""
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, StringConstraints

from ..auth.policy import Principal, require
from ..db import read, tx
from ..modules.m02_cases import agent
from ..modules.m10_setups import bundle
from .cases import IdeaIn, Types

router = APIRouter()
machine = require("agent")


class ConfirmIn(BaseModel):
    # 빈칸만 있는 까닭도 받는다. 틀린 입력(422)이 아니라 확인 생략의 거절(G1)이라 기록이 남아야 한다
    skip_reason: Annotated[str, StringConstraints(max_length=1000)] | None = None
    project_types: Types | None = None


@router.post("/agent/cases", status_code=201)
def start(body: IdeaIn, me: Principal = Depends(machine)) -> dict:
    return agent.start(me.user_id, me.token_id, body.model_dump(exclude={"form_opened_at", "examples", "level", "project_types"}), body.examples or [], body.level,
                       body.project_types)


@router.post("/agent/cases/{case_id}/confirm")
def confirm(case_id: int, body: ConfirmIn | None = None, me: Principal = Depends(machine)) -> dict:
    return agent.confirm(me.user_id, case_id, body and body.skip_reason, body and body.project_types)


@router.get("/agent/cases/{case_id}/progress")
def progress(case_id: int, me: Principal = Depends(machine)) -> dict:
    with read() as db:
        return agent.progress(db, me.user_id, case_id)


@router.get("/agent/cases/{case_id}/result")
def result(case_id: int, me: Principal = Depends(machine)) -> dict:
    with tx() as db:
        return agent.result(db, me.user_id, case_id, "api", me.token_id)


@router.get("/agent/cases/{case_id}/handoff")
def handoff(case_id: int, me: Principal = Depends(machine)) -> Response:
    with tx() as db:
        body = bundle.pack(agent.design_files(db, me.user_id, case_id, "api", me.token_id))
    return Response(body, media_type="application/zip")
