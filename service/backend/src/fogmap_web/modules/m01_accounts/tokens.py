"""에이전트·CI 토큰 (M01, FR-084·121). 원문은 발급 응답에서 한 번만 나가고 DB 에는 해시만 둔다."""
import hashlib
import secrets
from typing import Literal

from ...api.errors import Forbidden, NotFound
from ...auth.session import GUEST
from ...db import Db, now
from . import audit

Kind = Literal["agent", "ci"]
PREFIX = {"agent": "fgm_agent_", "ci": "fgm_ci_"}  # 새어 나갔을 때 비밀값 검사가 알아보게


def _hash(raw: str) -> str:
    # 256비트 무작위 값이라 느린 해시나 소금이 필요 없다. 요청마다 찾으므로 빨라야 한다
    return hashlib.sha256(raw.encode()).hexdigest()


def find(db: Db, raw: str) -> dict | None:
    return db.one("SELECT t.token_id, t.kind, u.user_id, u.user_role FROM agent_token t "
                  "JOIN app_user u ON u.user_id = t.user_id WHERE t.token_hash = %s AND t.revoked_at IS NULL "
                  "AND (t.kind <> 'ci' OR u.user_role = 'operator') "  # 운영자에서 내려오면 ci 토큰도 멈춘다
                  f"AND u.user_id <> COALESCE({GUEST}, 0)",  # 공개 체험 계정은 토큰을 쓰지 못한다
                  _hash(raw))


def list_mine(db: Db, user_id: int) -> list[dict]:
    return db.all("SELECT token_id, label, kind, created_at, revoked_at FROM agent_token WHERE user_id = %s "
                  "ORDER BY token_id DESC", user_id)


def issue(db: Db, user_id: int, role: str, kind: Kind, label: str) -> dict:
    if kind == "ci" and role != "operator":
        raise Forbidden()
    raw = PREFIX[kind] + secrets.token_urlsafe(32)
    token_id = db.next_id("agent_token")
    db.insert("agent_token", token_id=token_id, user_id=user_id, kind=kind, token_hash=_hash(raw), label=label,
              created_at=now())
    audit.record(db, user_id, "token_issue", "agent_token", token_id, after=kind)
    return {"token_id": token_id, "token": raw}


def revoke(db: Db, user_id: int, token_id: int) -> None:
    """남의 토큰은 없는 것과 같다. 이미 폐기한 것은 그대로 두고 기록도 더하지 않는다."""
    row = db.one("SELECT revoked_at FROM agent_token WHERE token_id = %s AND user_id = %s", token_id, user_id, lock=True)
    if row is None:
        raise NotFound()
    if row["revoked_at"] is None:
        db.run("UPDATE agent_token SET revoked_at = %s WHERE token_id = %s", now(), token_id)
        audit.record(db, user_id, "token_revoke", "agent_token", token_id)


def revoke_all(db: Db, user_id: int, actor_user_id: int) -> None:
    """비밀번호를 새로 냈을 때. 먼저 새어 나간 토큰이 계속 쓰이지 않게 한다."""
    for r in db.all("SELECT token_id FROM agent_token WHERE user_id = %s AND revoked_at IS NULL ORDER BY token_id", user_id, lock=True):
        db.run("UPDATE agent_token SET revoked_at = %s WHERE token_id = %s", now(), r["token_id"])
        audit.record(db, actor_user_id, "token_revoke", "agent_token", r["token_id"])
