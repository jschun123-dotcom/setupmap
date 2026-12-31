"""계정 만들기와 로그인 확인 (M01, FR-001·003·006·008). 스스로 가입하는 길은 없다.

비밀번호는 argon2id 해시로만 두고, 임시 비밀번호는 만든 자리에서 한 번만 돌려준다.
"""
import re
import secrets
import threading
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from ...api.errors import ApiError, Conflict, Invalid
from ...auth import session
from ...db import Db, now
from . import audit, tokens

Role = Literal["user", "operator"]
LOGIN_ID = re.compile(r"[a-z0-9][a-z0-9._@-]{1,99}")

# OWASP 권장값 가운데 메모리를 적게 쓰는 것(19MiB). 파드 메모리가 작아 한꺼번에 넷까지만 센다
_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_hashing = threading.BoundedSemaphore(4)
_unused_hash: str | None = None


class LoginBusy(ApiError):
    status, code, message = 503, "busy", "로그인 요청이 몰렸습니다. 잠시 뒤 다시 해 주세요."


def _hash(password: str) -> str:
    with _hashing:
        return _hasher.hash(password)


def _matches(stored: str | None, password: str) -> bool:
    """로그인 없이 부를 수 있는 계산이라 줄을 세우지 않는다. 자리가 차면 바로 503 — 기다리면 요청 스레드를 다 차지한다."""
    global _unused_hash
    if not _hashing.acquire(blocking=False):
        raise LoginBusy()
    try:
        if stored is None:
            stored = _unused_hash = _unused_hash or _hasher.hash(secrets.token_urlsafe(16))
        return _hasher.verify(stored, password)
    except (VerificationError, InvalidHashError):
        return False
    finally:
        _hashing.release()


def clean_login_id(login_id: str) -> str:
    return login_id.strip().lower()


def check_password(db: Db, login_id: str, password: str) -> dict | None:
    """맞으면 확인한 인증 줄(user_id·password_hash). 세션을 만들기 전에 still_valid 로 다시 본다.
    아이디가 없어도 같은 만큼 계산해, 걸린 시간으로 아이디가 있는지 알 수 없게 한다."""
    row = db.one("SELECT user_id, password_hash FROM app_credential WHERE login_id = %s", clean_login_id(login_id))
    matched = _matches(row and row["password_hash"], password)
    return row if row and matched else None


def still_valid(db: Db, seen: dict) -> bool:
    """세션을 만드는 트랜잭션에서 인증 줄을 잠그고, 확인했던 비밀번호 그대로인지 본다. 재설정도 이 줄부터 고친다."""
    row = db.one("SELECT password_hash FROM app_credential WHERE user_id = %s", seen["user_id"], lock=True)
    return row is not None and row["password_hash"] == seen["password_hash"]


def create(db: Db, login_id: str, display_name: str, role: Role, actor_user_id: int | None) -> tuple[int, str]:
    """(user_id, 임시 비밀번호). actor 가 None 인 것은 운영자가 아무도 없을 때 만드는 첫 운영자뿐이다."""
    login_id, display_name = clean_login_id(login_id), display_name.strip()
    wrong = _wrong_login_id(login_id)
    if not 1 <= len(display_name) <= 100:
        wrong["body.display_name"] = "1~100자"
    if wrong:
        raise Invalid(wrong)
    user_id = db.next_id("app_user")  # 이 줄을 쥔 동안 다른 계정 만들기는 기다린다. 아래 두 확인이 겹치지 않는다
    if actor_user_id is None and (role != "operator" or has_operator(db)):
        raise Conflict("첫 운영자가 아니면 누가 만드는지 있어야 합니다.")
    db.insert("app_user", user_id=user_id, display_name=display_name, user_role=role, created_at=now())
    password = _credential(db, user_id, login_id)
    audit.record(db, actor_user_id or user_id, "issue_user", "app_user", user_id, after=role)
    return user_id, password


def _wrong_login_id(login_id: str) -> dict[str, str]:
    return {} if LOGIN_ID.fullmatch(login_id) else {"body.login_id": "영문 소문자·숫자·._@- 로 2~100자"}


def _credential(db: Db, user_id: int, login_id: str) -> str:
    if db.one("SELECT 1 AS x FROM app_credential WHERE login_id = %s", login_id):
        raise Conflict("이미 있는 아이디입니다.")
    password = secrets.token_urlsafe(12)
    db.insert("app_credential", user_id=user_id, login_id=login_id, password_hash=_hash(password), updated_at=now())
    return password


def attach(db: Db, user_id: int, login_id: str, actor_user_id: int) -> str:
    """로그인 정보가 없는 계정(시연 자료의 사람)에 아이디를 붙인다. 임시 비밀번호를 돌려준다."""
    login_id = clean_login_id(login_id)
    if wrong := _wrong_login_id(login_id):
        raise Invalid(wrong)
    db.next_id("app_user")  # 계정 만들기와 같은 줄에 선다(번호 하나는 건너뛴다)
    row = db.one("SELECT user_role FROM app_user WHERE user_id = %s", user_id)
    if row is None or db.one("SELECT 1 AS x FROM app_credential WHERE user_id = %s", user_id):
        raise Conflict("없는 계정이거나 이미 아이디가 있습니다.")
    password = _credential(db, user_id, login_id)
    audit.record(db, actor_user_id, "issue_user", "app_user", user_id, after=row["user_role"])
    return password


def reset_password(db: Db, user_id: int, actor_user_id: int) -> str:
    """새 임시 비밀번호. 열려 있던 세션과 그 계정의 토큰(에이전트·CI)은 모두 끊는다."""
    password = secrets.token_urlsafe(12)
    if db.run("UPDATE app_credential SET password_hash = %s, updated_at = %s WHERE user_id = %s",
              _hash(password), now(), user_id) != 1:
        raise Conflict("로그인 아이디가 없는 계정입니다.")
    session.end_all(db, user_id)
    tokens.revoke_all(db, user_id, actor_user_id)
    audit.record(db, actor_user_id, "reset_password", "app_user", user_id)
    return password


def has_operator(db: Db) -> bool:
    """로그인할 수 있는 운영자가 있는가. 시연 자료의 운영자는 로그인 정보가 없어 세지 않는다."""
    return db.one("SELECT 1 AS x FROM app_user u JOIN app_credential c ON c.user_id = u.user_id "
                  "WHERE u.user_role = 'operator' LIMIT 1") is not None


def by_login_id(db: Db, login_id: str) -> dict | None:
    return db.one("SELECT u.user_id, u.user_role FROM app_user u JOIN app_credential c ON c.user_id = u.user_id "
                  "WHERE c.login_id = %s", clean_login_id(login_id))


def everyone(db: Db) -> list[dict]:
    """운영자의 계정 관리 목록. 원본 이름을 읽는 세 기능 가운데 하나(R-16)."""
    orgs: dict[int, list] = {}
    for r in db.all("SELECT m.user_id, m.org_id, o.org_name, m.member_role FROM org_member m "
                    "JOIN organization o ON o.org_id = m.org_id ORDER BY m.org_id"):
        orgs.setdefault(r.pop("user_id"), []).append(r)
    rows = db.all("SELECT u.user_id, c.login_id, u.display_name, u.user_role, u.created_at FROM app_user u "
                  "LEFT JOIN app_credential c ON c.user_id = u.user_id ORDER BY u.user_id")
    return [{**r, "orgs": orgs.get(r["user_id"], [])} for r in rows]


def me(db: Db, user_id: int) -> dict:
    """원본 이름을 읽는 세 기능 가운데 하나(R-16)."""
    row = db.one("SELECT user_id, display_name, user_role FROM app_user WHERE user_id = %s", user_id)
    row["orgs"] = db.all("SELECT m.org_id, o.org_name, m.member_role FROM org_member m JOIN organization o "
                         "ON o.org_id = m.org_id WHERE m.user_id = %s ORDER BY m.org_id", user_id)
    return row
