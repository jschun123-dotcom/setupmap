"""게이트 문구와 기록 (M17, FR-101·102·103·107). 판정은 각 모듈이 자기 뷰로 하고, 막힘을 알리고 적는 일만 한다.

    rows = db.all("SELECT candidate_id FROM v_gate_g2_live WHERE selection_id = %s", selection_id)
    if rows:
        gates.stop(db, "G2", "selection_item", [r["candidate_id"] for r in rows], case_id=case_id,
                   reason="근거 없는 항목", requested_by=me.user_id)
    gates.release(db, "G2", "selection_item", ids, case_id=case_id, kind="self", released_by=me.user_id)

stop 은 하던 일을 모두 되돌리고 409 로 끝낸다. 차단 기록은 되돌린 뒤 따로 남는다.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Literal, NoReturn

from ...api.errors import GateBlock, GateBlocked, NextAction
from ...db import Db, now

Kind = Literal["self", "other", "system"]

# 해제 주체는 역할명만(FR-007). gate_def.release_subject 는 self·other 같은 부호라 화면에 쓸 수 없다
SUBJECT = {
    "G1": "의뢰한 사람", "G2": "의뢰한 사람", "G3": "수집기", "G4": "서비스 운영자", "G5": "의뢰한 사람",
    "G6": "의뢰한 사람", "G7": "서가의 주인", "G8": "서비스 운영자", "G9": "서비스 운영자",
}
# SD_02 §11. 푸는 사람이 남이면 요청형만 둔다(FR-103)
ACTIONS: dict[str, list[tuple[str, str]]] = {
    "G1": [("범위안 승인", "self"), ("고치기", "self")],
    "G2": [("이 항목 빼기", "self"), ("더 가져오기", "self")],
    "G3": [("재수집 요청", "request"), ("다시 볼 곳으로 지정", "self")],
    "G4": [("운영자 승인 요청", "request")],
    "G5": [("다른 후보로 바꾸기", "self"), ("이 부품 빼기", "self")],
    "G6": [("도커 컴포즈 내려받기", "bypass")],
    "G7": [("열람 요청 보내기", "request")],
    "G8": [("재측정 지시", "self")],
    "G9": [("채점표 보기", "self")],
}
OPERATOR_ACTIONS = {"G4": [("승인", "self"), ("거절", "self")]}


def message(db: Db, gate_id: str, screen: str | None = None, variant: str = "default") -> str:
    """gate_message(화면·변형)가 먼저, 없으면 gate_def 의 기본 문구."""
    if screen:
        found = db.scalar("SELECT message FROM gate_message WHERE gate_id = %s AND screen = %s AND variant = %s",
                          gate_id, screen, variant)
        if found:
            return found
    found = db.scalar("SELECT block_message FROM gate_def WHERE gate_id = %s", gate_id)
    if found is None:
        raise LookupError(f"없는 게이트: {gate_id}")
    return found


def block(db: Db, gate_id: str, screen: str | None = None, variant: str = "default",
          targets: Iterable[int] | None = None, operator: bool = False) -> GateBlock:
    """화면에 그대로 그릴 차단 정보. 기록은 남기지 않는다(미리보기용). operator: 운영 콘솔에서 보는 사람인가."""
    actions = (OPERATOR_ACTIONS.get(gate_id) if operator else None) or ACTIONS[gate_id]
    return GateBlock(gate_id=gate_id, variant=variant, message=message(db, gate_id, screen, variant),
                     release_subject=SUBJECT[gate_id], targets=None if targets is None else list(targets),
                     next_actions=[NextAction(action=a, kind=k) for a, k in actions])


def stop(db: Db, gate_id: str, target_table: str, target_ids: Iterable[int], *, reason: str,
         case_id: int | None = None, screen: str | None = None, variant: str = "default",
         requested_by: int | None = None, operator: bool = False, show_targets: bool = True) -> NoReturn:
    """막는다. 대상마다 차단 한 줄을 남기고 409 GateBlock 으로 끝낸다. show_targets=False: 번호를 화면에 내보내지 않음."""
    ids = list(target_ids)
    shown = block(db, gate_id, screen, variant, ids if show_targets else None, operator)
    db.after_rollback(lambda fresh: blocked(fresh, gate_id, target_table, ids, reason=reason, case_id=case_id,
                                            requested_by=requested_by))
    raise GateBlocked(shown)


def _last(db: Db, gate_id: str, target_table: str, target_id: int) -> str | None:
    return db.scalar("SELECT status FROM gate_event WHERE gate_id = %s AND target_table = %s AND target_id = %s "
                     "ORDER BY gate_event_id DESC LIMIT 1", gate_id, target_table, target_id)


def blocked_reason(db: Db, gate_id: str, target_table: str, target_id: int | None) -> str | None:
    """처음 막힌 까닭. 막힌 적이 없으면 None."""
    return db.scalar("SELECT reason FROM gate_event WHERE gate_id = %s AND target_table = %s AND target_id = %s "
                     "AND status = 'blocked' ORDER BY gate_event_id LIMIT 1", gate_id, target_table, target_id)


def _write(db: Db, gate_id: str, target_table: str, target_id: int, status: str, reason: str, **more) -> None:
    db.insert("gate_event", gate_event_id=db.next_id("gate_event"), gate_id=gate_id, target_table=target_table,
              target_id=target_id, status=status, reason=reason[:1000], occurred_at=now(), **more)


def blocked(db: Db, gate_id: str, target_table: str, target_ids: Iterable[int], *, reason: str,
            case_id: int | None = None, requested_by: int | None = None) -> None:
    """막혔음을 적는다. 이미 막힌 대상은 다시 적지 않는다(같은 버튼을 여러 번 눌러도 한 줄)."""
    for target_id in target_ids:
        if _last(db, gate_id, target_table, target_id) not in ("blocked", "release_requested"):
            _write(db, gate_id, target_table, target_id, "blocked", reason, case_id=case_id,
                   requested_by=requested_by)


def request_release(db: Db, gate_id: str, target_table: str, target_id: int, *, requested_by: int, reason: str,
                    case_id: int | None = None) -> bool:
    """풀어 달라는 요청. 이미 요청했으면 거짓이고 다시 적지 않는다."""
    if _last(db, gate_id, target_table, target_id) == "release_requested":
        return False
    _write(db, gate_id, target_table, target_id, "release_requested", reason, case_id=case_id,
           requested_by=requested_by)
    return True


def release(db: Db, gate_id: str, target_table: str, target_ids: Iterable[int], *, kind: Kind, reason: str,
            released_by: int | None = None, case_id: int | None = None, only_if_blocked: bool = False) -> None:
    """풀렸음을 적는다. 남이 풀었으면(kind='other') 누가 풀었는지가 꼭 있어야 한다.

    only_if_blocked: 막힌 적이 있을 때만 적는다(막힘이 드문 게이트. G1 처럼 처음부터 닫혀 있는 것은 언제나 적는다).
    """
    if kind == "other" and released_by is None:
        raise ValueError("타인 해제는 released_by 가 있어야 함")
    for target_id in target_ids:
        last = _last(db, gate_id, target_table, target_id)
        if last != "released" and not (only_if_blocked and last is None):
            _write(db, gate_id, target_table, target_id, "released", reason, case_id=case_id,
                   released_by=released_by, release_kind=kind, released_at=now())
