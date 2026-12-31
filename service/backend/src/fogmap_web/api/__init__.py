"""API 등록 자리. 파일마다 router 하나이고, 앞 경로 /api/v1 은 여기서 한 번만 붙인다.

뒤 이슈는 자기 파일의 router 에 조작을 더하기만 한다. 이 파일은 고치지 않는다.
라우터는 앱을 만들 때 불러온다. 여기서 바로 불러오면 api/errors.py 를 쓰는 다른 모듈과 서로 물린다.
"""
from importlib import import_module

from fastapi import APIRouter, Depends

MODULES = (
    "agent",
    "approvals",
    "auth",
    "cases",
    "concepts",
    "devices",
    "engine_report",
    "env",
    "evidence",
    "extra",
    "flow",
    "gates",
    "health",
    "known",
    "method",
    "methods",
    "ops",
    "ops_more",
    "orgs",
    "overlay",
    "pipeline",
    "proof",
    "proposals",
    "questions",
    "recrawl",
    "retention",
    "samples",
    "selection",
    "settings",
    "setups",
    "shelf",
    "tokens",
    "toolbox",
    "training",
    "trials",
    "users",
)


def build_router() -> APIRouter:
    from ..auth.policy import guard

    root = APIRouter(prefix="/api/v1", dependencies=[Depends(guard)])
    for name in MODULES:
        root.include_router(import_module(f"{__name__}.{name}").router)
    return root
