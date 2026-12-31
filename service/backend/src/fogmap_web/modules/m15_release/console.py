"""운영 콘솔에 보일 판 목록 (M15, FR-090·091). 읽기만 한다."""
from ...db import Db
from ..m14_scoring import engine_gate, judge_gate
from ..m17_gates import service as gates
from . import engine, service


def versions(db: Db) -> dict:
    """종류별 현행 판, 모든 판과 채점표, 배포 잠금, 읽지 않은 알림."""
    current = {kind: service.champion_id(db, kind) for kind in ("engine", "judge_model")}
    rows = db.all("SELECT * FROM engine_version ORDER BY created_at DESC, engine_version_id DESC")
    items = [_item(db, row, current) for row in rows]
    by_id = {i["engine_version_id"]: i for i in items}
    state, lock = service.lock_state(db)
    return {
        "current": {kind: by_id.get(version_id) for kind, version_id in current.items()},
        "versions": items,
        "deploying": None if state == "free" else {
            "state": state, **{k: lock[k] for k in ("version_id", "step", "stop_requested", "expires_at")}},
        "waiting": service.pressed(db),
        "notifications": db.all("SELECT note_id, engine_version_id, kind, message, created_at FROM ops_notification "
                                "WHERE read_at IS NULL ORDER BY created_at DESC, note_id DESC LIMIT 50"),
    }


def releases(db: Db) -> list[dict]:
    """R1~R5 재현 기록. 배포하지 않은 판도 보인다(deployed=false)."""
    rows = db.all("SELECT r.*, ev.version_label, ev.status, a.acted_at AS approved_at FROM release_record r "
                  "JOIN engine_version ev ON ev.engine_version_id = r.engine_version_id "
                  "LEFT JOIN ops_action a ON a.action_id = r.approval_ref ORDER BY r.created_at DESC, r.release_id DESC")
    return [{**r, "deployed": bool(r["deployed"])} for r in rows]


def notifications(db: Db) -> list[dict]:
    return db.all("SELECT n.note_id, n.engine_version_id, ev.version_label, n.kind, n.message, n.created_at, n.read_at "
                  "FROM ops_notification n LEFT JOIN engine_version ev ON ev.engine_version_id = n.engine_version_id "
                  "ORDER BY n.created_at DESC, n.note_id DESC LIMIT 200")


def _item(db: Db, row: dict, current: dict) -> dict:
    version_id = row["engine_version_id"]
    release = service.release_of(db, version_id) or {}
    gate = (judge_gate if row["kind"] == "judge_model" else engine_gate).result(db, version_id)
    score = gate.pop("scorecard", None) if gate else None
    if gate:
        gate.pop("warning", None)  # 까닭(reasons)에 이미 들어 있음
    return {**row, "irreversible": bool(row["irreversible"]), "is_current": current[row["kind"]] == version_id,
            "gate": gate, "scorecard": score,
            "blocked": _blocked(db, row),
            "promote_at": (engine if row["kind"] == "engine" else service).promote_at(db, row),
            "release": {k: release.get(k) for k in ("change_kind", "code_commit", "model_version", "image_tag", "data_hash")}
            | {"deployed": bool(release.get("deployed")), "promote_requested": release.get("approval_ref") is not None}
            if release else None}


def _blocked(db: Db, row: dict) -> dict | None:
    """[승격 진행]이 잠긴 까닭. 화면이 그대로 그린다."""
    found = {"awaiting_approval": ("G4", None, "default"), "held": ("G8", None, "default"),
             "failed": ("G9", "S0", "not_deployed"), "rolled_back": ("G9", "S0", "rolled_back")}.get(row["status"])
    if found is None:
        return None
    gate_id, screen, variant = found
    return gates.block(db, gate_id, screen, variant, [row["engine_version_id"]], operator=True).model_dump(exclude_none=True)
