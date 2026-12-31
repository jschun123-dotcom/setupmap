"""쓰던 AI 안에서 한 조사의 지도를 링크로 보이기 (M13, 결정 069, #295).

HTML 을 받지 않는다. 기록을 받아 서버의 엔진이 검사하고 그린다. 남이 만든 글을 우리 주소에서 그대로 열어 주지 않기 위함이다.
링크를 아는 사람은 로그인 없이 보므로 열쇠는 추측할 수 없게 길고, DB 에는 해시만 둔다.
"""
import hashlib
import secrets
from datetime import timedelta

from ...api.errors import Conflict, Invalid, NotFound
from ...db import Db, now
from ...integrations import engine_home, engine_runner

KEEP_DAYS = 30  # 지나면 열리지 않고 지워진다. 근거 자료 없는 시작값 [추론]
MAX_MAPS = 20  # 한 사람이 함께 둘 수 있는 수. 근거 자료 없는 시작값 [추론]


def draw(events: list[dict]) -> str:
    """검사를 지난 기록의 지도. 하위 프로세스라 DB 거래 밖에서 부른다.
    웹의 조사에 쓰는 판(champion)이 아니라 이미지의 가장 뒤 판으로 본다. 앞의 판은 새 도구가 적은 칸을 모르는 칸이라며 거절한다."""
    label = engine_home.latest()
    try:
        if wrong := engine_runner.check(label, events):
            raise Invalid({"body.events": wrong[0][0]}, f"조사 기록이 검사를 지나지 못했습니다({len(wrong)}건).")
        return engine_runner.draw(label, events)
    except engine_runner.EngineFailed:  # 꼴이 아주 틀린 기록은 엔진이 멈춘다
        raise Invalid({"body.events": "unreadable"}, "조사 기록을 읽지 못했습니다.") from None


def add(db: Db, user_id: int, page: str) -> dict:
    sweep(db)
    if db.scalar("SELECT COUNT(*) FROM shared_map WHERE user_id = %s", user_id) >= MAX_MAPS:
        raise Conflict(f"링크는 한 사람이 {MAX_MAPS}개까지 둘 수 있습니다. 앞의 것을 지운 뒤 다시 올려 주세요.")
    key, map_id, at = secrets.token_urlsafe(32), db.next_id("shared_map"), now()
    db.insert("shared_map", map_id=map_id, user_id=user_id, key_hash=_hash(key), body=page, created_at=at,
              expires_at=at + timedelta(days=KEEP_DAYS))
    return {"map_id": map_id, "path": f"/api/v1/maps/{key}", "expires_at": at + timedelta(days=KEEP_DAYS)}


def remove(db: Db, user_id: int, map_id: int) -> None:
    if db.scalar("SELECT user_id FROM shared_map WHERE map_id = %s", map_id) != user_id:
        raise NotFound()
    db.run("DELETE FROM shared_map WHERE map_id = %s", map_id)


def page(db: Db, key: str) -> str:
    body = db.scalar("SELECT body FROM shared_map WHERE key_hash = %s AND expires_at > %s", _hash(key), now())
    if body is None:
        raise NotFound()
    return body


def sweep(db: Db) -> None:
    db.run("DELETE FROM shared_map WHERE expires_at <= %s", now())


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()
