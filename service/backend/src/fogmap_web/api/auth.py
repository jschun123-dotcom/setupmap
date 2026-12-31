"""로그인·로그아웃·내 계정."""
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from ..api.errors import NotFound, Unauthenticated
from ..auth import session, tour
from ..auth.policy import Principal, current_principal
from ..db import read, tx
from ..modules.m01_accounts import guest, users

router = APIRouter()
WRONG = "아이디 또는 비밀번호가 맞지 않습니다."


class LoginIn(BaseModel):
    login_id: str = Field(max_length=200)
    password: str = Field(max_length=1000)


@router.post("/auth/login", status_code=204)
def login(body: LoginIn, request: Request, response: Response) -> None:
    with read() as db:
        seen = users.check_password(db, body.login_id, body.password)
    if seen is None:
        raise Unauthenticated(WRONG)
    with tx() as db:
        if not users.still_valid(db, seen):  # 확인하는 사이 비밀번호가 바뀜
            raise Unauthenticated(WRONG)
        raw = session.start(db, seen["user_id"])
    response.set_cookie(session.COOKIE, raw, max_age=int(session.LIFETIME.total_seconds()), path="/",
                        httponly=True, secure=True, samesite="lax")
    if tour.COOKIE in request.cookies:
        response.delete_cookie(tour.COOKIE, path="/", httponly=True, secure=True, samesite="lax")


@router.get("/auth/tour")
def tour_open() -> dict:
    """로그인 화면이 [로그인 없이 둘러보기]를 보일지 묻는다."""
    with read() as db:
        return {"open": tour.is_open(db)}


@router.post("/auth/tour", status_code=204)
def start_tour(response: Response) -> None:
    with read() as db:
        if not tour.is_open(db):
            raise NotFound()
    response.set_cookie(tour.COOKIE, tour.issue(), max_age=tour.LIFETIME_S, path="/", httponly=True, secure=True, samesite="lax")


@router.get("/auth/guest")
def guest_account() -> dict:
    """로그인 화면에 적는 공개 체험 계정(결정 073). 꺼져 있으면 open 만 준다."""
    with read() as db:
        found = guest.shown(db)
    return {"open": True, **found} if found else {"open": False}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, _: Principal = Depends(current_principal)) -> None:
    raw = request.cookies.get(session.COOKIE)
    if raw:
        with tx() as db:
            session.end(db, raw)
    response.delete_cookie(session.COOKIE, path="/", httponly=True, secure=True, samesite="lax")


@router.get("/me")
def me(who: Principal = Depends(current_principal)) -> dict:
    with read() as db:
        if who.kind == "tour":
            return tour.me(db)
        return {**users.me(db, who.user_id), **({"guest": True} if who.guest else {})}
