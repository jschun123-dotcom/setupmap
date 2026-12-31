"""조사 건의 상태를 바꾸는 유일한 자리 (M02, data-model §2-1, FR-083·107).

    state.move(db, case_id, "shelf")        갈 수 있는 상태인지, 지나는 게이트가 열렸는지 다시 본 뒤 바꾼다
"""
from ...api.errors import Conflict, NotFound
from ...db import Db
from ..m01_accounts import guest
from ..m16_approvals import service as approvals
from ..m17_gates import service as gates

NEXT = {
    "scope_pending": {"researching", "aborted"},
    "researching": {"shelf"},
    "shelf": {"selected", "extra_scope_pending"},
    "selected": {"setup", "extra_scope_pending"},
    "setup": {"extra_scope_pending"},
    "extra_scope_pending": {"extra_researching", "shelf", "selected", "setup"},
    "extra_researching": {"shelf"},
    "aborted": set(),
}


def lock(db: Db, case_id: int) -> dict:
    """조사 건 줄을 잠그고 돌려준다. 상태를 보고 바꾸는 일은 모두 이것부터 부른다."""
    row = db.one("SELECT * FROM research_case WHERE case_id = %s", case_id, lock=True)
    if row is None:
        raise NotFound()
    return row


def move(db: Db, case_id: int, to: str, by: int | None = None) -> None:
    case = lock(db, case_id)
    if to not in NEXT[case["status"]]:
        raise Conflict()
    if to in ("researching", "extra_researching"):
        check_operator(db, case_id, by)
        check_scope(db, case_id, "S1" if to == "researching" else "S4", by)
        guest.check_running(db, case["owner_user_id"], case_id)
    elif to == "selected":
        _check_evidence(db, case_id, by)
    db.run("UPDATE research_case SET status = %s WHERE case_id = %s", to, case_id)


def check_operator(db: Db, case_id: int, by: int | None = None) -> None:
    """G4: 운영자 승인을 기다리는 동안에는 범위 확정도 수집도 하지 않는다."""
    waiting = approvals.pending(db, "research_case", case_id)
    if waiting is not None:
        gates.stop(db, "G4", "approval_request", [waiting], case_id=case_id, requested_by=by,
                   reason="운영자 승인 대기")


def check_scope(db: Db, case_id: int, screen: str, by: int | None = None) -> None:
    """G1: 취소한 초안을 뺀 마지막 범위안이 고정돼 있어야 한다."""
    scope = db.one("SELECT scope_id, is_open FROM v_gate_g1_live WHERE case_id = %s", case_id)
    if scope is None:
        raise Conflict("아직 범위안이 없습니다. 되묻는 질문에 먼저 답해 주세요.")
    if not scope["is_open"]:
        gates.stop(db, "G1", "scope_plan", [scope["scope_id"]], case_id=case_id, screen=screen, requested_by=by,
                   reason="범위안 확인 전")


def _check_evidence(db: Db, case_id: int, by: int | None) -> None:
    """G2: 마지막 묶음 판의 확정한 선택에 근거 없는 항목이 없어야 한다."""
    chosen = db.one("SELECT selection_id FROM selection WHERE case_id = %s AND status = 'confirmed' "
                    "ORDER BY selection_id DESC LIMIT 1", case_id)
    if chosen is None:
        raise Conflict("확정한 선택이 없습니다.")
    bad = db.all("SELECT DISTINCT candidate_id FROM v_gate_g2_live WHERE selection_id = %s", chosen["selection_id"])
    if bad:
        gates.stop(db, "G2", "selection_item", [r["candidate_id"] for r in bad], case_id=case_id, screen="S2",
                   requested_by=by, reason="근거 없는 항목")


def on_approval(db: Db, target_id: int, approved: bool, decided_by: int) -> None:
    """운영자 결정을 이어 받는다(m16_approvals HANDLERS). 승인이면 범위안 확인으로 이어지고, 거절이면 중단."""
    if not approved:
        move(db, target_id, "aborted", decided_by)


def before_extra(db: Db, case_id: int) -> str:
    """볼 곳 추가를 취소하면 돌아갈 상태. 따로 적어 두지 않고 지금 묶음 판의 선택과 셋업으로 정한다(data-model §2-1)."""
    chosen = db.scalar("SELECT s.selection_id FROM selection s WHERE s.case_id = %s AND s.status = 'confirmed' AND s.bundle_id = "
                       "(SELECT b.bundle_id FROM research_bundle b WHERE b.case_id = s.case_id ORDER BY b.version_no DESC LIMIT 1) "
                       "ORDER BY s.selection_id DESC LIMIT 1", case_id)
    if chosen is None:
        return "shelf"
    return "setup" if db.scalar("SELECT COUNT(*) FROM setup_version WHERE selection_id = %s", chosen) else "selected"
