"""서가와 출처 드로어 (UC_02)."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import AfterValidator, BaseModel, StringConstraints

from ..api.errors import Conflict
from ..auth.policy import Principal, current_principal, own_case, owned, require
from ..db import read, tx
from ..integrations import llm
from ..modules.m06_ledger import usage
from ..modules.m08_shelf import gloss, reasons
from ..modules.m08_shelf import read as shelf
from ..modules.m10_setups import handoff

router = APIRouter()


class MyReasonIn(BaseModel):
    """null 이면 AI 초안으로 되돌린다. 문서의 한 줄에 그대로 들어가게 줄바꿈은 편다."""
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500), AfterValidator(lambda s: " ".join(s.split()))] | None


@router.get("/cases/{case_id}/shelf")
def get_shelf(case_id: int, view: Literal["all", "general", "domain"] = "all",
              me: Principal = Depends(current_principal)) -> dict:
    with read() as db:
        return shelf.shelf(db, own_case(db, me, case_id), view)


@router.post("/cases/{case_id}/gloss")
def make_gloss(case_id: int, me: Principal = Depends(require("session"))) -> dict:
    """옛 조사의 영어 이름 한 묶음(열 개)의 우리말 풀이. 앞의 프록시가 100초에 끊어 한 번에 다 만들지 않고, 화면이 남은 수가 0 일 때까지 부른다."""
    with read() as db:
        own_case(db, me, case_id)
        if gloss.spent(db, case_id):
            raise Conflict("이 조사가 쓸 수 있는 언어 모델의 양을 다 써서 더 만들지 않습니다.")
    with llm.meter() as used:
        try:
            return {"left": gloss.more(case_id)}
        finally:
            if used:
                with tx() as db:
                    usage.add(db, case_id, used)


@router.get("/cases/{case_id}/handoff")
def get_handoff(case_id: int, me: Principal = Depends(current_principal)) -> Response:
    """설계로 이어 갈 파일 넷. 읽기만 한다. 둘러보기에는 열지 않는다(auth/tour.py SCREENS)."""
    with read() as db:
        body = handoff.zipped(db, own_case(db, me, case_id))
    return Response(body, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="design-{case_id}.zip"'})


@router.get("/candidates/{candidate_id}/trace")
def get_trace(candidate_id: int, me: Principal = Depends(current_principal)) -> dict:
    with read() as db:
        owned(db, me, "candidate", candidate_id)
        return shelf.trace(db, candidate_id)


@router.put("/candidates/{candidate_id}/my-reason", status_code=204)
def put_my_reason(candidate_id: int, body: MyReasonIn, me: Principal = Depends(require("session"))) -> None:
    with tx() as db:
        case_id = owned(db, me, "candidate", candidate_id)
        own_case(db, me, case_id, lock=True)
        reasons.save(db, case_id, candidate_id, me.user_id, body.reason)
