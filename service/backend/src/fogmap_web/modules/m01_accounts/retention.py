"""서비스 전체 보관 기간 (M01, FR-009). 비면 만료 처리를 하지 않는다. 조직별 값은 org_policy.py."""
from ...db import Db, now
from . import audit

KINDS = ("idea_text", "env_card", "shelf")


def values(db: Db) -> dict[str, int | None]:
    stored = {r["data_kind"]: r["retention_days"] for r in db.all("SELECT data_kind, retention_days FROM retention_service")}
    return {kind: stored.get(kind) for kind in KINDS}


def save(db: Db, changes: dict[str, int | None], actor_user_id: int) -> dict[str, int | None]:
    """보낸 것만 바꾼다. 바뀐 것마다 앞뒤 값을 남긴다."""
    for kind in sorted(changes):
        before = db.one("SELECT retention_days FROM retention_service WHERE data_kind = %s", kind, lock=True)["retention_days"]
        if before != changes[kind]:
            db.run("UPDATE retention_service SET retention_days = %s, updated_by = %s, updated_at = %s WHERE data_kind = %s",
                   changes[kind], actor_user_id, now(), kind)
            audit.record(db, actor_user_id, "retention_set", "retention_service", kind, before=before, after=changes[kind])
    return values(db)
