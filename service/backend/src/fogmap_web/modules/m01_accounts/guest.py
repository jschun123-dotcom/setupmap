"""공개 체험 계정 (M01, 결정 073). 로그인 화면에 아이디와 비밀번호를 적어 두는 계정 하나.

켜져 있음 = 설정 줄 guest.login_id 와 guest.password 가 모두 있음. 끄면 비밀번호만 비운다. 아이디 줄은 남아,
꺼진 동안에도 그 계정은 체험 계정으로 본다(제한이 풀리지 않게).
무엇을 막는지는 auth/guest.py, 얼마나 쓰는지는 여기.
"""
from datetime import datetime, timedelta, timezone
from typing import Literal

from ...api.errors import ApiError, Conflict
from ...auth.session import GUEST
from ...db import Db, now, read, tx
from . import settings, users

KST = timezone(timedelta(hours=9))  # 서머타임이 없다
MAX_RUNNING, PER_DAY = 1, 10  # 설정이 비었을 때. 제한 없이 열리는 일은 없게
# 범위안·셋업 다시 만들기, 후보 하나 더 가져오기. 조사 한 건에 다섯 번꼴로 하루치를 정한다 [추론]
REWORKS_PER_RESEARCH = 5
NAME = "체험 계정"
Kind = Literal["research", "rework"]


class Spent(ApiError):
    status, code = 429, "guest_limit"


# --- 켜기와 끄기(guest_user.py) ------------------------------------------------

def shown(db: Db) -> dict | None:
    """로그인 화면에 적을 아이디와 비밀번호. 꺼져 있거나 보통 사용자 계정이 아니면 None."""
    return db.one("SELECT c.login_id, p.setting_value AS password FROM app_user u JOIN app_credential c ON c.user_id = u.user_id "
                  f"JOIN service_setting p ON p.setting_key = 'guest.password' WHERE u.user_id = {GUEST} "
                  "AND u.user_role = 'user' AND p.setting_value IS NOT NULL")


def is_guest(db: Db, user_id: int | None) -> bool:
    return user_id is not None and db.scalar(f"SELECT {GUEST}") == user_id


def turn_on(db: Db, login_id: str, actor_user_id: int) -> str:
    """새 비밀번호를 만들어 해시와 설정 줄에 함께 넣는다. 켜져 있으면 비밀번호만 바뀌고, 다른 아이디면 앞 계정을 닫는다."""
    login_id = users.clean_login_id(login_id)
    before = _lock(db)
    found = users.by_login_id(db, login_id)
    if found and found["user_role"] != "user":
        raise Conflict("운영자 계정은 공개 체험 계정으로 정할 수 없습니다.")
    if found and login_id != before:
        raise Conflict("이미 다른 사람이 쓰는 아이디입니다. 그 사람의 조사가 공개되지 않게 새 아이디로만 엽니다.")
    if found:
        password = users.reset_password(db, found["user_id"], actor_user_id)
    else:
        if before and (old := users.by_login_id(db, before)):
            users.reset_password(db, old["user_id"], actor_user_id)
        _, password = users.create(db, login_id, NAME, "user", actor_user_id)
    settings.put(db, "guest.login_id", login_id, actor_user_id)
    settings.put(db, "guest.password", password, actor_user_id)
    return password


def renew(db: Db, actor_user_id: int) -> tuple[str, str]:
    login_id = _lock(db)
    if not login_id or not shown(db):
        raise Conflict("공개 체험 계정이 꺼져 있습니다. on 으로 먼저 켭니다.")
    return login_id, turn_on(db, login_id, actor_user_id)


def turn_off(db: Db, actor_user_id: int) -> None:
    """화면에서 지우고, 알려진 비밀번호와 열려 있던 화면을 모두 끊는다. 하던 조사는 남는다."""
    login_id = _lock(db)
    settings.put(db, "guest.password", None, actor_user_id)
    if login_id and (found := users.by_login_id(db, login_id)):
        users.reset_password(db, found["user_id"], actor_user_id)  # 새 비밀번호는 아무에게도 알리지 않는다


def _lock(db: Db) -> str | None:
    """켜고 끄기와 세기가 모두 이 줄에 선다. 동시에 눌러도 하나씩 센다."""
    row = db.one("SELECT setting_value FROM service_setting WHERE setting_key = 'guest.login_id'", lock=True)
    return row and row["setting_value"]


# --- 얼마나 쓰나 ----------------------------------------------------------------

def take(user_id: int, kind: Kind) -> None:
    """언어 모델을 부르기 전에, 트랜잭션 밖에서 부른다. 체험 계정이 아니면 아무것도 하지 않는다.
    부른 뒤 실패해도 돌려주지 않는다. 서버는 이미 일했다."""
    with read() as db:
        if not is_guest(db, user_id):
            return
    with tx() as db:
        use(db, user_id, kind)


def use(db: Db, user_id: int, kind: Kind) -> None:
    """오늘 몫에서 하나 쓴다. 다 썼으면 429. 이미 트랜잭션 안일 때는 이것을 바로 부른다."""
    if not is_guest(db, user_id):
        return
    _lock(db)
    if kind == "research":
        _running(db, user_id, None)
    per_day = _limit(db, "guest.per_day", PER_DAY)
    limit = per_day if kind == "research" else per_day * REWORKS_PER_RESEARCH
    # 계정을 바꿔도 하루치는 그대로라 계정으로 가르지 않는다
    if db.scalar("SELECT COUNT(*) FROM guest_use WHERE kind = %s AND used_at >= %s", kind, today(now())) >= limit:
        what = f"오늘 체험 계정으로 할 수 있는 조사 {limit}건을" if kind == "research" else f"오늘 체험 계정으로 다시 만들 수 있는 {limit}번을"
        raise Spent(f"{what} 모두 썼습니다. 내일 0시(한국 시간)부터 다시 할 수 있습니다.")
    db.insert("guest_use", use_id=db.next_id("guest_use"), user_id=user_id, kind=kind, used_at=now())


def check_running(db: Db, user_id: int | None, case_id: int) -> None:
    """조사가 돌기 시작하는 순간(m02_cases/state.py). 다른 조사가 한도만큼 돌고 있으면 429."""
    if is_guest(db, user_id):
        _lock(db)
        _running(db, user_id, case_id)


def _running(db: Db, user_id: int, but: int | None) -> None:
    limit = _limit(db, "guest.max_running", MAX_RUNNING)
    if db.scalar("SELECT COUNT(*) FROM research_case WHERE owner_user_id = %s AND case_id <> %s "
                 "AND status IN ('researching','extra_researching')", user_id, but or 0) >= limit:
        raise Spent(f"체험 계정에서는 조사를 한 번에 {limit}건만 돌립니다. 지금 도는 조사가 끝나면 다시 할 수 있습니다.")


def _limit(db: Db, key: str, default: int) -> int:
    return int(settings.number(db, key) or default)


def today(at: datetime) -> datetime:
    """그때가 든 한국 날짜의 0시."""
    return at.astimezone(KST).replace(hour=0, minute=0, second=0, microsecond=0)
