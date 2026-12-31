"""검증된 셋업의 자리별 조각 (M10, FR-069). 판을 고정할 때 쌓고, 다음 구성의 출발점으로 쓴다.

같은 사람의 같은 것(자리와 item_key 가 같음)이면 새 조각을 만들지 않고 그 조각에 쓴 기록만 더한다. 남의 조각은 보지 않는다.
"""
from ...db import Db, now
from ..m11_scan import service as scan


def known(db: Db, user_id: int) -> dict[tuple[int, str], dict]:
    """(자리, 그것의 열쇠) → 이 사람이 전에 쓴 조각과 그때의 등급."""
    rows = db.all(
        "SELECT f.fragment_id, f.slot_id, c.item_key, p.grade FROM setup_fragment f "
        "JOIN candidate c ON c.candidate_id = f.candidate_id JOIN research_case r ON r.case_id = c.case_id "
        "JOIN scan_result s ON s.scan_id = f.scan_id "
        "JOIN setup_part p ON p.setup_id = s.setup_id AND p.candidate_id = s.candidate_id "
        "WHERE r.owner_user_id = %s ORDER BY f.created_at, f.fragment_id", user_id)
    return {(r["slot_id"], r["item_key"]): r for r in rows}


def keep(db: Db, setup_id: int) -> None:
    """고정한 판의 포함 부품마다 조각 하나를 가리키게 한다. 검사를 통과한 것만."""
    owner = db.scalar("SELECT r.owner_user_id FROM setup_version v JOIN research_case r ON r.case_id = v.case_id "
                      "WHERE v.setup_id = %s", setup_id)
    past, scans = known(db, owner), scan.latest(db, setup_id)
    for p in db.all(
            "SELECT c.candidate_id, c.slot_id, c.item_key, "
            "(SELECT MIN(s.open_event_id) FROM source_path s WHERE s.candidate_id = c.candidate_id) AS event_id, "
            "(SELECT e.reason FROM research_event e WHERE e.candidate_id = c.candidate_id AND e.event_kind = 'select' "
            " ORDER BY e.event_id DESC LIMIT 1) AS reason "
            "FROM setup_part p JOIN candidate c ON c.candidate_id = p.candidate_id "
            "WHERE p.setup_id = %s AND p.included = TRUE ORDER BY c.candidate_id", setup_id):
        seen = scans.get(p["candidate_id"])
        if seen is None or not seen["passed"] or p["event_id"] is None:
            continue
        had = past.get((p["slot_id"], p["item_key"]))
        fragment_id = had["fragment_id"] if had else db.next_id("setup_fragment")
        if had is None:
            db.insert("setup_fragment", fragment_id=fragment_id, slot_id=p["slot_id"], candidate_id=p["candidate_id"],
                      source_event_id=p["event_id"], scan_id=seen["scan_id"], reason=p["reason"] or "사람이 고름",
                      created_at=now())
            past[p["slot_id"], p["item_key"]] = {"fragment_id": fragment_id}
        if not db.scalar("SELECT COUNT(*) FROM fragment_use WHERE fragment_id = %s AND setup_id = %s", fragment_id, setup_id):
            db.insert("fragment_use", fragment_id=fragment_id, setup_id=setup_id, used_at=now())
