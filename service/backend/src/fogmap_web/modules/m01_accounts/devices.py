"""기기 토큰 (M01, 이슈 #607). 로그인하지 않은 사람의 쓰던 AI가 판정 모델에게 읽을 차례만 물을 수 있는 좁은 토큰.

도구가 처음 물을 때 스스로 받아 간다. 되는 것은 POST /agent/rank 하나뿐이고 auth/policy.py 의 guard 가 막는다.
사람과 잇지 않는다. 묻는 글(의도와 후보 이름)은 적지 않고 부른 수만 센다.
"""
import hashlib
import hmac
import ipaddress
import secrets

from ... import settings as service
from ...api.errors import ApiError, NotFound
from ...db import Db, now
from . import audit, settings
from .guest import today

PREFIX = "fgm_device_"
# 설정이 비었을 때. 제한 없이 열리는 일은 없게. 0 은 멈춤
LIMITS = {"device.per_day": 200, "device.per_address": 50, "device.calls_each": 100, "device.calls_all": 2000}


class Spent(ApiError):
    status, code = 429, "device_limit"


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _day() -> str:
    return today(now()).strftime("%Y-%m-%d")


def limits(db: Db) -> dict[str, int]:
    found = {key: settings.number(db, key) for key in LIMITS}
    return {key: LIMITS[key] if value is None else int(value) for key, value in found.items()}


def _lock(db: Db) -> None:
    """발급과 세기가 모두 이 줄에 선다. 동시에 와도 하나씩 센다."""
    db.one("SELECT setting_value FROM service_setting WHERE setting_key = 'device.per_day'", lock=True)


def address_of(forwarded: str | None) -> str | None:
    """중계들이 적은 주소 가운데 오른쪽에서 첫 바깥 주소. 앞쪽은 부르는 쪽이 지어낼 수 있다. 없으면 None 이고 그때는 하루 전체 한도로만 막는다."""
    for part in reversed((forwarded or "").split(",")):
        try:
            found = ipaddress.ip_address(part.strip())
        except ValueError:
            continue
        if found.is_global:
            # 한 집이 주소를 수없이 가지므로 IPv6 은 앞 64 자리로 묶는다
            return str(ipaddress.ip_network((found, 64), strict=False)) if found.version == 6 else str(found)
    return None


def issue(db: Db, address: str | None) -> dict:
    _lock(db)
    day, most = _day(), limits(db)
    db.run("UPDATE device_token SET made_from = NULL WHERE made_on <> %s AND made_from IS NOT NULL", day)
    mixed = address and hmac.new(service.load().judge_token.encode(), f"{day} {address}".encode(), "sha256").hexdigest()
    if db.scalar("SELECT COUNT(*) FROM device_token WHERE made_on = %s", day) >= most["device.per_day"] or \
            mixed and db.scalar("SELECT COUNT(*) FROM device_token WHERE made_on = %s AND made_from = %s", day, mixed) >= most["device.per_address"]:
        raise Spent("오늘 새로 이을 수 있는 수를 다 썼습니다. 내일 0시(한국 시간)부터 다시 이어집니다.")
    raw = PREFIX + secrets.token_urlsafe(32)
    db.insert("device_token", device_id=db.next_id("device_token"), token_hash=_hash(raw), made_on=day, made_from=mixed, created_at=now(), used_today=0, used_total=0)
    return {"token": raw}


def find(db: Db, raw: str) -> int | None:
    return db.scalar("SELECT device_id FROM device_token WHERE token_hash = %s AND revoked_at IS NULL", _hash(raw))


def use(db: Db, device_id: int) -> None:
    """부르기 전에 하나 쓴다. 다 썼으면 429. 부른 뒤 실패해도 돌려주지 않는다."""
    _lock(db)
    day, most = _day(), limits(db)
    row = db.one("SELECT used_on, used_today FROM device_token WHERE device_id = %s", device_id, lock=True)
    mine = row["used_today"] if row["used_on"] == day else 0
    everyone = db.scalar("SELECT COALESCE(SUM(used_today), 0) FROM device_token WHERE used_on = %s", day)
    if mine >= most["device.calls_each"] or everyone >= most["device.calls_all"]:
        raise Spent("오늘 판정 모델에게 물을 수 있는 수를 다 썼습니다. 내일 0시(한국 시간)부터 다시 물을 수 있습니다.")
    db.run("UPDATE device_token SET used_on = %s, used_today = %s, used_total = used_total + 1 WHERE device_id = %s", day, mine + 1, device_id)


def seen(db: Db) -> dict:
    """운영 화면이 보이는 수. 토큰, 주소, 물은 글은 없다."""
    day = _day()
    return {
        "devices": db.scalar("SELECT COUNT(*) FROM device_token WHERE revoked_at IS NULL"),
        "made_today": db.scalar("SELECT COUNT(*) FROM device_token WHERE made_on = %s", day),
        "used_today": db.scalar("SELECT COUNT(*) FROM device_token WHERE used_on = %s", day),
        "calls_today": db.scalar("SELECT COALESCE(SUM(used_today), 0) FROM device_token WHERE used_on = %s", day),
        "limits": limits(db),
        "most_used": db.all("SELECT device_id, created_at, used_today, used_total FROM device_token WHERE used_on = %s AND revoked_at IS NULL "
                            "ORDER BY used_today DESC, device_id LIMIT 20", day),
    }


def revoke(db: Db, device_id: int, actor_user_id: int) -> None:
    row = db.one("SELECT revoked_at FROM device_token WHERE device_id = %s", device_id, lock=True)
    if row is None:
        raise NotFound()
    if row["revoked_at"] is None:
        db.run("UPDATE device_token SET revoked_at = %s WHERE device_id = %s", now(), device_id)
        audit.record(db, actor_user_id, "token_revoke", "device_token", device_id)
