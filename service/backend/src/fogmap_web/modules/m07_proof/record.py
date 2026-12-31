"""비교 목록과 묶음 판을 적는 유일한 자리 (M07, FR-029·030·039). 묶음의 숫자는 한 번 세어 고정한다."""
from ...db import Db, now
from . import estimate

NOTE = f"{estimate.OPTIMISTIC_NOTE} - 두 경로가 서로 기대면 적게 나옴"


def other_list(db: Db, case_id: int, alias: str, keys: list[str]) -> None:
    """다른 조사가 찾은 것들. 같은 이름의 목록이 이미 있으면 다음 차례로 더한다."""
    run_no = 1 + (db.scalar("SELECT MAX(run_no) FROM other_tool_result WHERE case_id = %s AND tool_alias = %s",
                            case_id, alias) or 0)
    for key in keys:
        db.insert("other_tool_result", otr_id=db.next_id("other_tool_result"), case_id=case_id, tool_alias=alias,
                  run_no=run_no, item_key=key)


def count(db: Db, case_id: int, scope_id: int) -> estimate.Proof:
    """지금까지의 기록으로 센 네 숫자. 저장하지 않는다."""
    slots = {r["slot_id"] for r in db.all("SELECT slot_id FROM scope_slot WHERE scope_id = %s AND included = TRUE", scope_id)}
    return estimate.count_proof(
        db.all("SELECT candidate_id, slot_id, item_key, created_at FROM candidate WHERE case_id = %s", case_id),
        db.all("SELECT candidate_id, event_kind, occurred_at FROM research_event WHERE case_id = %s "
               "AND candidate_id IS NOT NULL", case_id),
        db.all("SELECT item_key FROM other_tool_result WHERE case_id = %s", case_id), slots, now())


def bundle(db: Db, case_id: int, scope_id: int, engine_version_id: int, proof: estimate.Proof) -> int:
    """묶음 판을 새로 고정한다. 앞 판은 그대로 남는다."""
    version_no = 1 + (db.scalar("SELECT MAX(version_no) FROM research_bundle WHERE case_id = %s", case_id) or 0)
    bundle_id, est = db.next_id("research_bundle"), proof.estimate
    db.insert("research_bundle", bundle_id=bundle_id, case_id=case_id, version_no=version_no, scope_id=scope_id,
              engine_version_id=engine_version_id, seen_count=proof.seen, overlap_count=proof.overlap,
              outside_count=proof.outside, est_missing=est.value, est_low=est.low, est_high=est.high, created_at=now())
    db.insert("bundle_proof", bundle_id=bundle_id, n_route_a=proof.route_a, n_route_b=proof.route_b,
              common_found=proof.common_found, est_status=est.status, formula=estimate.FORMULA, optimistic_note=NOTE)
    _keep_slots(db, case_id)
    return bundle_id


def _keep_slots(db: Db, case_id: int) -> None:
    """견준 목록의 것마다 이름이 같은 후보의 자리를 적어 둔다(결정 112). 후보가 없으면 어느 자리인지 모르므로 비워 둔다. 한 번 적은 자리는 고치지 않는다."""
    slot_of = {c["item_key"]: c["slot_id"] for c in db.all("SELECT item_key, slot_id FROM candidate WHERE case_id = %s ORDER BY candidate_id DESC", case_id)}
    for r in db.all("SELECT otr_id, item_key FROM other_tool_result WHERE case_id = %s AND slot_id IS NULL", case_id):
        if r["item_key"] in slot_of:
            db.run("UPDATE other_tool_result SET slot_id = %s WHERE otr_id = %s AND slot_id IS NULL", slot_of[r["item_key"]], r["otr_id"])
