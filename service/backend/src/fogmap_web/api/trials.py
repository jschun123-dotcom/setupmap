"""체험 실행 (UC_05). 요청만 적고, 띄우기와 지우기는 worker 가 한다(결정 056)."""
from typing import Annotated

from fastapi import APIRouter, Depends, Header
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from ..auth.policy import Principal, owned, require
from ..db import read, tx
from ..modules.m12_trials import access, service
from .errors import NotFound

router = APIRouter()
person = require("session")


@router.post("/setups/{setup_id}/trials", status_code=202)
def start_trial(setup_id: int, me: Principal = Depends(person)) -> dict:
    with tx() as db:
        owned(db, me, "setup", setup_id)
        return service.view(db, service.request(db, setup_id, me.user_id))


@router.get("/trials/{trial_id}")
def get_trial(trial_id: int, me: Principal = Depends(person)) -> dict:
    with read() as db:
        owned(db, me, "trial", trial_id)
        return service.view(db, trial_id)


@router.delete("/trials/{trial_id}")
def end_trial(trial_id: int, me: Principal = Depends(person)) -> dict:
    with tx() as db:
        owned(db, me, "trial", trial_id)
        service.end(db, trial_id)
        return service.view(db, trial_id)


@router.get("/trials/{trial_id}/view", response_class=HTMLResponse)
def open_view(trial_id: int, me: Principal = Depends(person)) -> HTMLResponse:
    """체험 화면을 감싸는 창. 주인만."""
    with read() as db:
        owned(db, me, "trial", trial_id)
        return HTMLResponse(access.around(db, trial_id, me.user_id), headers=access.AROUND)


@router.get("/trial-view/{ticket}/{path:path}", response_model=None)
async def view_file(ticket: str, path: str, sec_fetch_dest: Annotated[str | None, Header()] = None) -> access.Relay:
    """체험이 만든 파일. 로그인 대신 표로 연다(access.py). 브라우저가 창 전체로 열려는 것은 거절한다."""
    if sec_fetch_dest in (None, "document"):
        raise NotFound("체험 화면은 [열어 보기]로만 열 수 있습니다.")

    def enter() -> tuple[int, str, str]:
        with read() as db:
            return access.enter(db, ticket)

    def opened() -> None:
        with tx() as db:
            access.opened(db, trial_id)

    trial_id, ip, job_name = await run_in_threadpool(enter)
    answer = await access.fetch(ip, job_name, path)
    if not path:
        try:
            await run_in_threadpool(opened)
        except BaseException:
            await answer.close()
            raise
    return answer
