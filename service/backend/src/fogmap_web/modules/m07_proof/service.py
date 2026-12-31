"""숫자 증명 읽기 (M07, FR-039·045). 묶음 판을 만들 때 저장한 값만 읽고 다시 세지 않는다(쓰는 쪽은 record.py)."""
from ...db import Db
from . import missed
from .estimate import FORMULA, LIMIT_NOTE, name_only_places


def proof(db: Db, case_id: int) -> dict:
    """마지막 묶음 판의 네 숫자와 못 본 곳. 묶음 판이 아직 없으면 숫자 칸이 없다(조사 중)."""
    bundle = db.one("SELECT b.*, p.n_route_a, p.n_route_b, p.common_found, p.est_status, p.optimistic_note "
                    "FROM research_bundle b LEFT JOIN bundle_proof p ON p.bundle_id = b.bundle_id "
                    "WHERE b.case_id = %s ORDER BY b.version_no DESC LIMIT 1", case_id)
    scope_id = bundle["scope_id"] if bundle else db.scalar("SELECT scope_id FROM v_gate_g1_live WHERE case_id = %s", case_id)
    out = {"name_only": _name_only(db, scope_id), "unseen": _unseen(db, case_id)}
    if bundle is None:
        return out
    out |= {"bundle_version": bundle["version_no"], "seen": bundle["seen_count"], "overlap": bundle["overlap_count"],
            "outside": bundle["outside_count"]}
    if bundle["est_status"] is not None:
        out |= {"route_a": bundle["n_route_a"], "route_b": bundle["n_route_b"], "common_found": bundle["common_found"],
                "estimate": {"status": bundle["est_status"], "value": bundle["est_missing"], "low": bundle["est_low"],
                             "high": bundle["est_high"], "formula": FORMULA, "optimistic_note": bundle["optimistic_note"],
                             "limit_note": LIMIT_NOTE},
                "missed": missed.of_bundle(db, bundle)}
    return out


def _name_only(db: Db, scope_id: int | None) -> dict:
    """이름만 아는 곳(사람 확인 전). 네 숫자에는 더하지 않는다."""
    rows = db.all("SELECT revision_no, site_name, link_url, reason FROM scope_item WHERE scope_id = %s ORDER BY item_no",
                  scope_id)
    places = [{"site_name": r["site_name"], "reason": r["reason"]} for r in name_only_places(rows)]
    return {"count": len(places), "places": places}


def _unseen(db: Db, case_id: int) -> list[dict]:
    asked = {r["target_id"] for r in db.all("SELECT target_id FROM gate_event WHERE gate_id = 'G3' AND case_id = %s "
                                            "AND target_table = 'research_event' AND status = 'release_requested'", case_id)}
    rows = db.all("SELECT event_id, site, reason, block_kind FROM v_unseen_place WHERE case_id = %s ORDER BY event_id", case_id)
    return [{**r, "requested": r["event_id"] in asked} for r in rows]
