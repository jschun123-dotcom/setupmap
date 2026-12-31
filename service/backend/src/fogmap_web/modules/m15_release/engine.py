"""조사 엔진 판의 등록·승격·되돌리기 (M15, research R-09·R-14, FR-090·092~094).

엔진은 여러 판이 웹 이미지에 함께 들어 있어, 현행 판을 바꾸는 일이 champion 한 줄로 끝난다. 파드는 바뀌지 않고,
진행 중인 조사는 시작할 때의 판(research_case.engine_version_id)으로 끝난다.
"""
from pathlib import Path

from ...api.errors import Conflict, Invalid
from ...db import Db, now
from ..m14_scoring import engine_gate
from ..m17_gates import service as gates
from . import service

PACKED = "deploy/web"  # 이미지에서는 /app, 개발 PC 에서는 service/ 아래. 둘 다 실행 폴더에서 본다


def packed_lines(name: str) -> list[str]:
    """이미지에 고정해 넣은 목록 파일. 빈 줄과 # 설명은 뺀다. 없으면 빈 목록(그러면 보류·승격 거부로 이어진다)."""
    here = Path(__file__).resolve()
    for root in (Path.cwd(), *here.parents):
        path = root / PACKED / name
        if path.is_file():
            lines = (line.split("#")[0].strip() for line in path.read_text(encoding="utf-8").splitlines())
            return [line for line in lines if line]
    return []


def packed(row: dict) -> bool:
    return row["version_label"].removeprefix("sd@") in packed_lines("engines.txt")


def _check_packed(row: dict) -> None:
    if not packed(row):
        raise Conflict("지금 배포된 웹에 이 엔진 판이 들어 있지 않습니다. 웹을 먼저 배포해야 합니다.")


def current(db: Db) -> dict:
    """채점 작업이 견줄 판을 고를 때 본다."""
    version_id = service.champion_id(db, "engine")
    return {"version_id": version_id, "version_label": version_id and service.version(db, version_id)["version_label"],
            "versions": db.all("SELECT version_label, status FROM engine_version WHERE kind = 'engine' ORDER BY engine_version_id")}


def report(db: Db, body: dict) -> dict:
    """새 판 등록. 상태는 채점표를 보고 서버가 정한다."""
    if body["version_label"] != f"sd@{body['code_commit']}":
        raise Invalid({"body.version_label": "sd@<커밋> 이어야 함"})
    service.hold_lock(db)
    service.version(db, body["base_version_id"], kind="engine")
    row = db.one("SELECT * FROM engine_version WHERE kind = 'engine' AND version_label = %s", body["version_label"], lock=True)
    if row and row["status"] != "held":
        raise Conflict("이미 등록된 판입니다.")
    if row:  # 보류한 판을 다시 잼(결정 033). 견준 판도 이번 것으로 바꾼다
        version_id = row["engine_version_id"]
        service.rebase(db, version_id, body["irreversible"], body["base_version_id"])
    else:
        version_id = service.new_version(db, "engine", body["version_label"], body["irreversible"], body["base_version_id"])
    verdict = engine_gate.save(db, version_id, body, packed_lines("eval_domains.txt"), now())
    warning = engine_gate.result(db, version_id)["warning"]
    return {"engine_version_id": version_id,
            "status": service.settle(db, version_id, body["version_label"], verdict, body["irreversible"], f" {warning}." if warning else "")}


def promote_at(db: Db, row: dict):
    """저절로 올라갈 때. 배포된 웹에 들어 있지 않은 판은 올릴 수 없으므로 None."""
    return service.promote_at(db, row) if packed(row) and not (row["status"] == "passed" and engine_gate.ratio_missing(db, row["engine_version_id"])) else None


def promote_due(db: Db) -> dict | None:
    """때가 된 판 하나를 올린다. 여럿이면 먼저 통과한 것만 오르고, 나머지는 견준 판이 바뀌어 더 오르지 않는다."""
    waiting = db.all("SELECT * FROM engine_version WHERE kind = 'engine' AND status = 'passed' ORDER BY engine_version_id")
    if any(engine_gate.ratio_missing(db, row["engine_version_id"]) for row in waiting):
        _hold_ratio_missing(db, waiting)
    if not any(_due(db, row) for row in waiting):
        return None  # 대부분의 때. 배포 잠금 줄을 건드리지 않는다
    service.hold_lock(db)
    for row in waiting:
        if _due(db, service.version(db, row["engine_version_id"], lock=True)):
            return promote(db, row["engine_version_id"], None, "관문을 통과하고 기다리는 시간이 지나 저절로 승격")
    return None


def _hold_ratio_missing(db: Db, waiting: list[dict]) -> None:
    """옛 코드가 비율 없이 통과로 적은 판을 보류로 고친다. 보류여야 다시 잴 수 있다."""
    service.hold_lock(db)
    for row in waiting:
        row = service.version(db, row["engine_version_id"], lock=True)
        if row["status"] == "passed" and engine_gate.ratio_missing(db, row["engine_version_id"]):
            service.settle(db, row["engine_version_id"], row["version_label"], "held", bool(row["irreversible"]))


def _due(db: Db, row: dict) -> bool:
    at = promote_at(db, row)
    return at is not None and at <= now()


def promote(db: Db, version_id: int, actor_user_id: int | None, reason: str | None) -> dict:
    service.hold_lock(db)
    row = service.version(db, version_id, kind="engine", lock=True)
    service.check_promotable(db, row)
    if engine_gate.ratio_missing(db, version_id):
        gates.stop(db, "G8", "engine_version", [version_id], reason="재지 못한 관문이 있음", operator=True)
    _check_packed(row)
    action_id = service.act(db, version_id, "promote", actor_user_id, reason)
    service.set_champion(db, "engine", version_id)
    service.set_status(db, version_id, "promoted")
    gates.release(db, "G9", "engine_version", [version_id], kind="self" if actor_user_id else "system", released_by=actor_user_id,
                  reason="승격", only_if_blocked=True)
    return {"engine_version_id": version_id, "status": "promoted", "action_id": action_id}


def rollback(db: Db, version_id: int, actor_user_id: int, reason: str | None) -> dict:
    service.hold_lock(db)
    row = service.version(db, version_id, kind="engine", lock=True)
    if service.champion_id(db, "engine") != version_id:
        raise Conflict("지금 쓰는 판만 되돌릴 수 있습니다.")
    previous = service.previous_id(db, "engine")
    if previous is None:
        raise Conflict("돌아갈 직전 판이 없습니다.")
    _check_packed(service.version(db, previous))
    action_id = service.act(db, version_id, "manual_rollback", actor_user_id, reason)
    service.set_champion(db, "engine", previous)
    service.set_status(db, version_id, "rolled_back")
    gates.blocked(db, "G9", "engine_version", [version_id], reason=reason or "운영자가 되돌림")
    service.notify(db, "rolled_back", f"{row['version_label']} 을 이전 판으로 되돌렸습니다(운영자).", version_id)
    return {"engine_version_id": version_id, "status": "rolled_back", "action_id": action_id, "champion_version_id": previous}
