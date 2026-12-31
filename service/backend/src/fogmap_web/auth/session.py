"""사람 세션 (research R-10). 쿠키에는 무작위 값, DB 에는 그 값의 해시만 둔다.

해시에 FOGMAP_SESSION_SECRET 을 섞는다. DB 를 읽힌 것만으로는 쿠키를 맞춰 볼 수 없고, 값을 바꾸면 모두 다시 로그인한다.
"""
import hashlib
import hmac
import secrets
from datetime import timedelta

from .. import settings
from ..api.errors import ApiError
from ..db import Db, now

# __Host-: 이웃 주소(*.example.com)가 같은 이름의 쿠키를 심지 못한다. Secure·Path=/·Domain 없음이어야 브라우저가 받는다
COOKIE = "__Host-fogmap_session"
LIFETIME = timedelta(hours=12)  # 근거 자료 없는 시작값 [추론]. 하루 일하는 동안 한 번 로그인

# 공개 체험 계정의 번호를 내는 SQL. 정한 적이 없으면 NULL (m01_accounts/guest.py)
GUEST = ("(SELECT gc.user_id FROM app_credential gc JOIN service_setting gs ON gs.setting_value = gc.login_id "
         "WHERE gs.setting_key = 'guest.login_id')")


class LoginNotReady(ApiError):
    status, code, message = 503, "login_not_ready", "로그인 설정이 비어 있습니다. 운영자에게 알려 주세요."


def _hash(raw: str) -> str:
    key = settings.load().session_secret
    if not key:
        raise LoginNotReady()
    return hmac.new(key.encode(), raw.encode(), hashlib.sha256).hexdigest()


def start(db: Db, user_id: int) -> str:
    """새 세션을 만들고 쿠키에 넣을 값을 돌려준다."""
    raw = secrets.token_urlsafe(32)
    db.insert("app_session", session_hash=_hash(raw), user_id=user_id, created_at=now(), expires_at=now() + LIFETIME)
    return raw


def find(db: Db, raw: str) -> dict | None:
    """살아 있는 세션의 주인(user_id·user_role·guest). 만료됐거나 폐기했으면 None."""
    return db.one(f"SELECT u.user_id, u.user_role, u.user_id = {GUEST} AS guest FROM app_session s JOIN app_user u ON u.user_id = s.user_id "
                  "WHERE s.session_hash = %s AND s.revoked_at IS NULL AND s.expires_at > %s", _hash(raw), now())


def end(db: Db, raw: str) -> None:
    db.run("UPDATE app_session SET revoked_at = %s WHERE session_hash = %s AND revoked_at IS NULL", now(), _hash(raw))


def end_all(db: Db, user_id: int) -> None:
    """비밀번호를 새로 냈을 때. 먼저 열린 화면이 계속 쓰이지 않게 한다."""
    db.run("UPDATE app_session SET revoked_at = %s WHERE user_id = %s AND revoked_at IS NULL", now(), user_id)
