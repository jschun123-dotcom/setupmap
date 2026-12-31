"""방법론 추천과 도입 템플릿 (FR-023)."""
from fastapi import APIRouter, Depends

from ..api.errors import NotFound
from ..auth.policy import Principal, own_case, require
from ..db import read
from ..modules.m09_concepts import method_template

router = APIRouter()


@router.get("/cases/{case_id}/method-template")
def get_template(case_id: int, me: Principal = Depends(require("session"))) -> dict:
    with read() as db:
        own_case(db, me, case_id)
        found = method_template.latest(db, case_id)
    if found is None:
        raise NotFound("아직 추천한 방법론이 없습니다.")
    return found
