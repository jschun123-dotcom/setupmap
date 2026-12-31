"""고르기와 확정 (M08, FR-027·043·044·053, data-model §2-1). 선택 표를 바꾸는 유일한 자리다.

확정한 선택은 고치지도 지우지도 않는다. 묶음 판이 새로 생기면 새 초안을 한 줄 더 만든다.
"""
from ...api.errors import Conflict, NotFound
from ...db import Db, now
from ..m02_cases import state
from ..m17_gates import service as gates
from .read import EXTRA, items, latest_bundle


def _open(db: Db, case: dict) -> tuple[dict, dict | None]:
    """(지금 묶음 판, 그 판의 초안). 고를 수 없는 때면 409."""
    if case["status"] in EXTRA:
        raise Conflict("추가 조사 중에는 서가를 읽기만 할 수 있습니다.")
    bundle = latest_bundle(db, case["case_id"])
    if bundle is None or case["status"] not in ("shelf", "selected", "setup"):
        raise Conflict("아직 고를 수 있는 서가가 없습니다.")
    rows = db.all("SELECT * FROM selection WHERE case_id = %s AND bundle_id = %s ORDER BY selection_id",
                  case["case_id"], bundle["bundle_id"])
    if any(r["status"] == "confirmed" for r in rows):
        raise Conflict("이미 확정한 선택은 바꿀 수 없습니다.")
    return bundle, rows[-1] if rows else None


def save(db: Db, case_id: int, candidate_ids: list[int]) -> dict:
    """초안 저장. 근거 없는 항목이 섞여도 저장은 하고, 확정이 막힐 까닭을 함께 돌려준다."""
    bundle, draft = _open(db, state.lock(db, case_id))
    ids = sorted(set(candidate_ids))
    mine = {r["candidate_id"] for r in db.all("SELECT candidate_id FROM candidate WHERE case_id = %s", case_id)}
    if not mine.issuperset(ids):
        raise NotFound()
    selection_id = draft["selection_id"] if draft else _new(db, case_id, bundle["bundle_id"])
    _fill(db, selection_id, ids)
    bad = _without_evidence(db, selection_id)
    return {"selection_id": selection_id, "status": "draft", "bundle_version": bundle["version_no"], "candidate_ids": ids,
            "gate_g2": gates.block(db, "G2", "S2", targets=bad).model_dump(exclude_none=True) if bad else None}


def add(db: Db, case_id: int, candidate_id: int) -> None:
    """초안에 하나 더 담는다. 아직 초안이 없으면 조사가 고른 것에 더한다(화면이 처음 보여 주는 것과 같게)."""
    _, draft = _open(db, state.lock(db, case_id))
    have = [r["candidate_id"] for r in db.all("SELECT candidate_id FROM selection_item WHERE selection_id = %s", draft["selection_id"])] \
        if draft else [i["candidate_id"] for i in items(db, case_id) if i["selected"]]
    save(db, case_id, [*have, candidate_id])


def confirm(db: Db, case_id: int, user_id: int) -> dict:
    """확정 직전에 이 선택의 근거를 다시 본다(G2). 막히면 아무것도 바뀌지 않는다."""
    bundle, draft = _open(db, state.lock(db, case_id))
    chosen = [r["candidate_id"] for r in db.all("SELECT candidate_id FROM selection_item WHERE selection_id = %s",
                                               draft["selection_id"])] if draft else []
    if not chosen:
        raise Conflict("고른 항목이 없습니다.")
    if bad := _without_evidence(db, draft["selection_id"]):
        gates.stop(db, "G2", "selection_item", bad, reason="근거 없는 항목", case_id=case_id, screen="S2", requested_by=user_id)
    db.run("UPDATE selection SET status = 'confirmed', confirmed_at = %s WHERE selection_id = %s", now(), draft["selection_id"])
    state.move(db, case_id, "selected", user_id)
    gates.release(db, "G2", "selection_item", chosen, kind="self", released_by=user_id, case_id=case_id,
                  reason="근거 있는 항목만 남음", only_if_blocked=True)
    return {"case_id": case_id, "status": "selected", "selection_id": draft["selection_id"],
            "bundle_version": bundle["version_no"]}


def carry_over(db: Db, case_id: int, bundle_id: int) -> int:
    """추가 조사가 합쳐진 뒤(H4) 새 묶음 판의 초안을 만들고 옛 선택을 미리 담는다. 볼 곳 추가(I-40)가 부른다."""
    last = db.one("SELECT s.selection_id FROM selection s JOIN research_bundle b ON b.bundle_id = s.bundle_id "
                  "WHERE s.case_id = %s ORDER BY b.version_no DESC, s.selection_id DESC LIMIT 1", case_id)
    selection_id = _new(db, case_id, bundle_id)
    if last:
        _fill(db, selection_id, [r["candidate_id"] for r in db.all(
            "SELECT candidate_id FROM selection_item WHERE selection_id = %s", last["selection_id"])])
    return selection_id


def _new(db: Db, case_id: int, bundle_id: int) -> int:
    selection_id = db.next_id("selection")
    db.insert("selection", selection_id=selection_id, case_id=case_id, bundle_id=bundle_id, status="draft")
    return selection_id


def _fill(db: Db, selection_id: int, candidate_ids: list[int]) -> None:
    db.run("DELETE FROM selection_item WHERE selection_id = %s", selection_id)
    for candidate_id in candidate_ids:
        db.insert("selection_item", selection_id=selection_id, candidate_id=candidate_id)


def _without_evidence(db: Db, selection_id: int) -> list[int]:
    return [r["candidate_id"] for r in db.all(
        "SELECT DISTINCT candidate_id FROM v_gate_g2_live WHERE selection_id = %s ORDER BY candidate_id", selection_id)]
