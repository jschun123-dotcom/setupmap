"""운영자가 정하는 값 (M01, data-model §3-2, FR-026·063). 빈 값(None)은 "정하지 않음"이고 지어내지 않는다.

    from ..m01_accounts import settings
    settings.number(db, "shelf.sample_size")   # 없으면 None
"""
import re

from ...api.errors import Invalid
from ...db import Db, now
from . import audit

COUNT = (re.compile(r"[1-9]\d{0,8}"), "1 이상의 정수")
COUNT0 = (re.compile(r"0|[1-9]\d{0,8}"), "0 이상의 정수")
RATIO = (re.compile(r"0(\.\d{1,6})?|1(\.0{1,6})?"), "0~1 사이의 수")
KEYS = {
    "trial.max_concurrent": COUNT,
    "trial.expire_seconds": COUNT,
    # 쿠버네티스가 그대로 받는 꼴. 단위 없는 메모리는 거기서 바이트로 읽히므로, 숫자만 오면 Mi 를 붙여 둔다
    "trial.cpu": (re.compile(r"(?!0+(\.0+)?$)\d{1,3}(\.\d{1,3})?|[1-9]\d{0,5}m"), "코어 수. 예: 0.5 또는 500m"),
    "trial.memory": (re.compile(r"[1-9]\d{0,6}(Mi|Gi)"), "숫자만 쓰면 Mi. 예: 512 또는 1Gi"),
    "crawl.min_interval_ms": COUNT0,
    "scope.skip_confidence": RATIO,
    "shelf.sample_size": COUNT,
    "gate.engine.min_gain": RATIO,
    "gate.engine.missed_ask_max": RATIO,
    "judge.watch_window_s": COUNT,
    "judge.min_calls": COUNT0,
    "judge.error_rate_max": RATIO,
    "agent.rate_limit": COUNT,
    "agent.scope_wait_seconds": COUNT,
    "llm.case_token_max": COUNT,
    # GitLab 의 judge-release 가 10분 뒤에 시작하고, 더 길면 그 안에서 기다린다. 그래서 10분보다 짧게는 받지 않는다
    "ops.promote_wait_minutes": (re.compile(r"[1-5]\d|60"), "10~60 사이의 정수(분)"),
    # 공개 체험 계정(결정 073). 비면 guest.py 의 처음 값으로 막는다
    "guest.login_id": (re.compile(r".+"), ""),
    "guest.password": (re.compile(r".+"), ""),
    "guest.max_running": COUNT,
    "guest.per_day": COUNT,
    # 로그인 없이 받는 기기 토큰(이슈 #607). 비면 devices.py 의 처음 값, 0 이면 멈춤
    "device.per_day": COUNT0,
    "device.per_address": COUNT0,
    "device.calls_each": COUNT0,
    "device.calls_all": COUNT0,
}
# 계정과 함께 바뀌어야 하는 값. 화면에서 고치면 남의 계정이 공개될 수 있다
BY_COMMAND = {"guest.login_id", "guest.password"}


def get(db: Db, key: str) -> str | None:
    if key not in KEYS:
        raise LookupError(f"모르는 설정 키: {key}")
    return db.scalar("SELECT setting_value FROM service_setting WHERE setting_key = %s", key)


def number(db: Db, key: str) -> float | None:
    value = get(db, key)
    return None if value is None else float(value)


def changed_at(db: Db, key: str):
    return db.scalar("SELECT updated_at FROM service_setting WHERE setting_key = %s", key)


def all_values(db: Db) -> dict[str, str | None]:
    stored = {r["setting_key"]: r["setting_value"]
              for r in db.all("SELECT setting_key, setting_value FROM service_setting")}
    return {key: stored.get(key) for key in KEYS}


def save(db: Db, values: dict[str, str | None], actor_user_id: int) -> dict[str, str | None]:
    """보낸 키만 바꾼다. 하나라도 틀리면 모두 바꾸지 않는다. 바뀐 키마다 앞뒤 값을 기록에 남긴다."""
    clean = {k: (v.strip() or None) if isinstance(v, str) else v for k, v in values.items()}
    if (clean.get("trial.memory") or "").isdigit():
        clean["trial.memory"] += "Mi"
    wrong = {f"body.{k}": "모르는 키" for k in clean if k not in KEYS}
    wrong |= {f"body.{k}": KEYS[k][1] for k, v in clean.items()
              if k in KEYS and v is not None and not KEYS[k][0].fullmatch(v)}
    wrong |= {f"body.{k}": "python -m fogmap_web.guest_user 로만 바꿈" for k in clean if k in BY_COMMAND}
    if wrong:
        raise Invalid(wrong)
    for key in sorted(clean):
        put(db, key, clean[key], actor_user_id)
    return all_values(db)


def put(db: Db, key: str, value: str | None, actor_user_id: int) -> None:
    row = db.one("SELECT setting_value FROM service_setting WHERE setting_key = %s", key, lock=True)
    before = row and row["setting_value"]
    if row is None:
        db.insert("service_setting", setting_key=key, setting_value=value, updated_by=actor_user_id, updated_at=now())
    elif before == value:
        return
    else:
        db.run("UPDATE service_setting SET setting_value = %s, updated_by = %s, updated_at = %s "
               "WHERE setting_key = %s", value, actor_user_id, now(), key)
    if key == "guest.password":  # 기록에는 비밀번호를 적지 않는다
        before, value = before and "있음", value and "있음"
    audit.record(db, actor_user_id, "setting_set", "service_setting", key, before=before, after=value)
