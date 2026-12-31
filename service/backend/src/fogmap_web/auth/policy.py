"""누가 무엇을 할 수 있나 (contracts/openapi.yaml x-auth·x-match). /api/v1 의 모든 요청이 guard 를 거친다.

guard 가 먼저 주소로 크게 가른다. 새 조작이 역할 확인을 빠뜨려도 여기서 막힌다.
    /ops/pipeline/*                ci 토큰만
    /ops/* · /admin/*              운영자 세션만
    /agent/cases* · /agent/rank · /agent/maps* · /mcp   에이전트 토큰만
    기기 토큰(로그인 없이 받음)      POST /agent/rank 하나만. 나머지는 모두 없는 토큰과 같다
    GET /maps/{열쇠}               누구나(열쇠를 아는 사람)
    GET /trial-view/{표}/…         그 체험의 표를 가진 요청(m12_trials/access.py)
    GET /judge/check               사람 세션과 ci 토큰
    그 밖                          사람 세션만
    공개 체험 계정                  바꾸기는 auth/guest.py WRITES 만
    둘러보기(tour)                  auth/tour.py SCREENS 의 읽기만, 시연 자료만

자원의 주인과 조직 역할은 조작이 자기 트랜잭션 안에서 부른다.
    def get_case(case_id: int, me: Principal = Depends(current_principal)):
        with read() as db:
            case = own_case(db, me, case_id)                 # 없거나 남의 것이면 똑같이 404. 운영자도 예외 없음
            owned(db, me, "candidate", candidate_id, case_id)  # 번호 둘이 같은 조사 건인지까지
            org_role(db, me, org_id, admin=True)             # 그 조직의 관리자가 아니면 403
시험에서 사람을 흉내 내는 법:
    app.dependency_overrides[authenticate] = lambda: Principal("session", user_id=1)
"""
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from fastapi import Depends, Request

from ..api.errors import Forbidden, NotFound, Unauthenticated
from ..db import Db, read
from . import guest, session, tour

Kind = Literal["session", "agent", "ci", "tour", "device"]
Role = Literal["user", "operator"]

ROOT = "/api/v1"
# 로그인 없이 열리는 조작 (메서드, 전체 경로)
PUBLIC: frozenset[tuple[str, str]] = frozenset({("GET", ROOT + "/health"), ("POST", ROOT + "/auth/login"),
                                              ("GET", ROOT + "/auth/tour"), ("POST", ROOT + "/auth/tour"),
                                              ("GET", ROOT + "/auth/guest"), ("POST", ROOT + "/agent/devices")})
FOR_DEVICE = ("POST", ROOT + "/agent/rank")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass(frozen=True)
class Principal:
    """요청한 주체. session = 사람, agent·ci = 토큰(openapi.yaml x-auth.principal). device = 사람이 없는 기기 토큰(user_id 0, token_id 는 device_id)."""

    kind: Kind
    user_id: int
    role: Role = "user"
    token_id: int | None = None
    guest: bool = False  # 공개 체험 계정


def authenticate(request: Request) -> Principal | None:
    """요청에서 주체를 알아낸다. 모르면 None. MCP 입구도 부르므로 동기 함수, 인자는 request 하나."""
    if (request.method, request.url.path) in PUBLIC:
        return None  # DB 가 죽어도 상태 확인은 답해야 한다
    header = request.headers.get("authorization")
    if header is not None:  # 토큰을 보냈으면 토큰으로만 본다. 틀린 토큰이 쿠키로 통하지 않게
        from ..modules.m01_accounts import devices, tokens

        scheme, _, raw = header.partition(" ")
        if scheme.lower() != "bearer" or not raw.strip():
            return None
        with read() as db:
            if raw.strip().startswith(devices.PREFIX):
                device_id = devices.find(db, raw.strip())
                return device_id and Principal("device", 0, token_id=device_id)
            row = tokens.find(db, raw.strip())
        return row and Principal(row["kind"], row["user_id"], row["user_role"], row["token_id"])
    raw = request.cookies.get(session.COOKIE)
    row = None
    if raw:
        with read() as db:
            row = session.find(db, raw)
    if row:  # 로그인이 언제나 먼저다
        return Principal("session", row["user_id"], row["user_role"], guest=bool(row["guest"]))
    return Principal("tour", tour.USER, "operator") if tour.valid(request.cookies.get(tour.COOKIE)) else None


def _under(path: str, *roots: str) -> bool:
    return any(path == ROOT + r or path.startswith(ROOT + r + "/") for r in roots)


def guard(request: Request, principal: Principal | None = Depends(authenticate)) -> None:
    path = request.url.path
    if request.method not in SAFE_METHODS and (principal is None or principal.kind == "session"):
        _same_site(request)
    if (request.method, path) in PUBLIC or (request.method == "GET" and _under(path, "/maps", "/trial-view")):
        return
    if principal is None:
        raise Unauthenticated()
    if principal.kind == "device":
        if (request.method, path) != FOR_DEVICE:
            raise Unauthenticated()
        return
    if principal.kind == "tour":
        return _tour(request.method, path)
    if principal.guest and not guest.allows(request.method, path.removeprefix(ROOT)):
        raise Forbidden(guest.REFUSED)
    if _under(path, "/agent/cases", "/agent/rank", "/agent/maps", "/mcp"):
        if principal.kind != "agent":
            raise Unauthenticated()  # 사람 세션과 ci 토큰도 이 입구에서는 없는 토큰과 같다
    elif _under(path, "/ops/pipeline"):
        if principal.kind != "ci":
            raise Forbidden()
    elif principal.kind == "ci":
        if (request.method, path) != ("GET", ROOT + "/judge/check"):
            raise Forbidden()
    elif principal.kind != "session" or (_under(path, "/ops", "/admin") and principal.role != "operator"):
        raise Forbidden()


def _tour(method: str, path: str) -> None:
    numbers = tour.allows(method, path.removeprefix(ROOT))
    if numbers is None:
        raise Forbidden(tour.ONLY_LOOK)
    if any(not tour.is_example(int(numbers[k])) for k in ("case_id", "setup_id", "org_id") if k in numbers):
        raise NotFound()


def _same_site(request: Request) -> None:
    """다른 사이트의 화면이 이 사람의 쿠키로 값을 바꾸지 못하게 한다(FR-001).

    브라우저가 스스로 붙이는 Sec-Fetch-Site 를 먼저 본다. 중계를 거치며 Host 가 바뀌어도 맞다.
    둘 다 없으면 브라우저가 아니다(명령줄·시험).
    """
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        if site not in ("same-origin", "none"):
            raise Forbidden("다른 사이트에서 보낸 요청입니다.")
        return
    origin = request.headers.get("origin")
    if origin is not None and urlsplit(origin).netloc != request.headers.get("host"):
        raise Forbidden("다른 사이트에서 보낸 요청입니다.")


def current_principal(principal: Principal | None = Depends(authenticate)) -> Principal:
    if principal is None:
        raise Unauthenticated()
    return principal


def require(*kinds: Kind, role: Role | None = None) -> Callable[..., Principal]:
    """허용할 주체 종류와 서비스 역할."""
    if not kinds:
        raise ValueError("허용할 주체 종류를 하나 이상 적어야 함")

    def check(principal: Principal = Depends(current_principal)) -> Principal:
        if principal.kind == "tour" and "session" in kinds:
            return principal  # 이 조작을 열지는 guard 가 이미 정했다
        if principal.kind not in kinds or (role is not None and principal.role != role):
            raise Forbidden()
        return principal

    return check


# --- 자원의 주인과 번호 짝 -------------------------------------------------

def own_case(db: Db, me: Principal, case_id: int, *, lock: bool = False) -> dict:
    """내 조사 건 한 줄. 상태를 보고 바꿀 때는 lock=True."""
    row = db.one("SELECT * FROM research_case WHERE case_id = %s", case_id, lock=lock)
    if row is None or row["owner_user_id"] != me.user_id or (me.kind == "tour" and not tour.is_example(case_id)):
        raise NotFound()
    return row


# 자원 → 그 자원이 딸린 조사 건
_CASE_OF = {
    "candidate": "SELECT case_id FROM candidate WHERE candidate_id = %s",
    "event": "SELECT case_id FROM research_event WHERE event_id = %s",
    "question": "SELECT case_id FROM clarify_question WHERE question_id = %s",
    "concept": "SELECT case_id FROM concept_card WHERE concept_id = %s",
    "setup": "SELECT case_id FROM setup_version WHERE setup_id = %s",
    "trial": "SELECT s.case_id FROM trial_run t JOIN setup_version s ON s.setup_id = t.setup_id WHERE t.trial_id = %s",
    "proposal": "SELECT s.case_id FROM update_proposal p JOIN setup_version s ON s.setup_id = p.setup_id "
                "WHERE p.proposal_id = %s",
}
Resource = Literal["candidate", "event", "question", "concept", "setup", "trial", "proposal"]


def owned(db: Db, me: Principal, resource: Resource, resource_id: int, case_id: int | None = None) -> int:
    """내 자원이면 그 조사 건 번호. case_id 를 주면 그 조사 건의 것인지도 본다(번호 섞기 거부)."""
    found = db.scalar(_CASE_OF[resource], resource_id)
    if found is None or (case_id is not None and found != case_id):
        raise NotFound()
    own_case(db, me, found)
    return found


def org_role(db: Db, me: Principal, org_id: int, *, admin: bool = False) -> str:
    """그 조직에서의 내 역할. 소속이 아니거나(admin=True 면 관리자가 아니거나) 없는 조직이면 똑같이 403."""
    if me.kind == "tour" and (org_id != tour.ORG or not tour.org_is_clean(db)):
        raise NotFound()
    role = db.scalar("SELECT member_role FROM org_member WHERE org_id = %s AND user_id = %s", org_id, me.user_id)
    if role is None or (admin and role != "admin"):
        raise Forbidden()
    return role
