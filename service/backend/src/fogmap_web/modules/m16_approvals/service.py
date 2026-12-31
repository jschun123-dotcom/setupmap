"""되돌릴 수 없는 일의 운영자 승인 (M16, G4, FR-083·095).

결정한 뒤의 일은 대상의 주인 모듈이 이어 받는다. 받는 함수의 자리는 HANDLERS 에 적혀 있다:

    def on_approval(db: Db, target_id: int, approved: bool, decided_by: int) -> None

결정과 한 트랜잭션에서 불리므로, 이어 받는 함수가 예외를 내면 결정도 남지 않는다.
"""
from importlib import import_module
from typing import Literal

from ...api.errors import Conflict, NotFound
from ...db import Db, now
from ..m17_gates import service as gates

TargetKind = Literal["engine_version", "research_case"]
Decision = Literal["approved", "rejected"]

# 부를 때 불러온다. 승인 모듈이 조사 건·판 모듈에 기대지 않게 하기 위함(SD_04 §6-1)
HANDLERS: dict[str, str] = {
    "research_case": "fogmap_web.modules.m02_cases.state:on_approval",
    "engine_version": "fogmap_web.modules.m15_release.service:on_approval",
}
REASON = "되돌릴 수 없는 일이 들어 있음"
_TARGET_COLUMN = {"research_case": "case_id", "engine_version": "engine_version_id"}


def request(db: Db, target_kind: TargetKind, target_id: int, requested_by: int | None = None, because: str | None = None) -> int:
    """승인을 요청한다. 이미 기다리는 요청이 있으면 그 번호. because: 까닭이 된 말. 구상에서 온 글이라 운영자 목록에는 내지 않는다(FR-005)."""
    waiting = pending(db, target_kind, target_id)
    if waiting is not None:
        return waiting
    approval_id = db.next_id("approval_request")
    db.insert("approval_request", approval_id=approval_id, target_kind=target_kind, status="pending",
              requested_at=now(), **{_TARGET_COLUMN[target_kind]: target_id})
    gates.blocked(db, "G4", "approval_request", [approval_id], reason=f"{REASON}: {because}" if because else REASON,
                  case_id=target_id if target_kind == "research_case" else None, requested_by=requested_by)
    return approval_id


def pending(db: Db, target_kind: TargetKind, target_id: int) -> int | None:
    """기다리는 요청의 번호. 없으면 None."""
    return db.scalar(f"SELECT approval_id FROM approval_request WHERE status = 'pending' "
                     f"AND {_TARGET_COLUMN[target_kind]} = %s ORDER BY requested_at DESC, approval_id DESC LIMIT 1", target_id)


def because(db: Db, target_kind: TargetKind, target_id: int) -> str | None:
    """기다리는 요청의 까닭이 된 말. 까닭을 적기 전에 막힌 건은 None."""
    reason = gates.blocked_reason(db, "G4", "approval_request", pending(db, target_kind, target_id)) or ""
    return reason.removeprefix(f"{REASON}: ") if reason.startswith(f"{REASON}: ") else None


def last_decision(db: Db, target_kind: TargetKind, target_id: int) -> str | None:
    """가장 최근 요청의 상태(pending·approved·rejected). 요청한 적이 없으면 None."""
    return db.scalar(f"SELECT status FROM approval_request WHERE {_TARGET_COLUMN[target_kind]} = %s "
                     "ORDER BY requested_at DESC, approval_id DESC LIMIT 1", target_id)


def withdraw(db: Db, target_kind: TargetKind, target_id: int, decided_by: int) -> None:
    """운영자가 대상을 멈춰 기다릴 까닭이 없어진 요청을 닫는다. 이어 받는 함수는 부르지 않는다."""
    db.run(f"UPDATE approval_request SET status = 'rejected', decided_by = %s, decided_at = %s "
           f"WHERE status = 'pending' AND {_TARGET_COLUMN[target_kind]} = %s", decided_by, now(), target_id)


def waiting_list(db: Db) -> list[dict]:
    """운영자 화면의 승인 대기 목록. 조사 건은 번호와 가린 이름만 보인다(운영자도 남의 조사 건은 못 봄, FR-005)."""
    rows = db.all(
        "SELECT a.approval_id, a.target_kind, a.engine_version_id, a.case_id, a.status, a.requested_at, "
        "ev.kind AS version_kind, ev.version_label, rc.channel, m.masked_name AS requester "
        "FROM approval_request a "
        "LEFT JOIN engine_version ev ON ev.engine_version_id = a.engine_version_id "
        "LEFT JOIN research_case rc ON rc.case_id = a.case_id "
        "LEFT JOIN v_user_masked m ON m.user_id = rc.owner_user_id "
        "WHERE a.status = 'pending' ORDER BY a.requested_at, a.approval_id")
    return [{**r, "target_id": r[_TARGET_COLUMN[r["target_kind"]]]} for r in rows]


def decide(db: Db, approval_id: int, decision: Decision, decided_by: int) -> dict:
    row = db.one("SELECT * FROM approval_request WHERE approval_id = %s", approval_id, lock=True)
    if row is None:
        raise NotFound()
    if row["status"] != "pending":
        raise Conflict("이미 결정한 요청입니다.")
    db.run("UPDATE approval_request SET status = %s, decided_by = %s, decided_at = %s WHERE approval_id = %s",
           decision, decided_by, now(), approval_id)
    target_id = row[_TARGET_COLUMN[row["target_kind"]]]
    if decision == "approved":
        gates.release(db, "G4", "approval_request", [approval_id], kind="other", released_by=decided_by,
                      case_id=row["case_id"], reason="운영자 승인")
    _handler(row["target_kind"])(db, target_id, decision == "approved", decided_by)
    return {"approval_id": approval_id, "target_kind": row["target_kind"], "target_id": target_id,
            "status": decision}


def _handler(target_kind: str):
    module, _, name = HANDLERS[target_kind].partition(":")
    return getattr(import_module(module), name)
