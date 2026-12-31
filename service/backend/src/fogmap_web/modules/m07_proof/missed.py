"""조사가 놓쳤을 정도: 다른 목록과 겹쳐 본 비율과 우리에게 없던 것의 수 (M07, 이슈 #446·#499).

조사 전체의 수는 묶음 판에 고정한 것(route_b, common_found)만 읽는다. 자리마다의 수는 묶음을 만들 때 적어 둔 자리(other_tool_result.slot_id)로 낸다.
"""
from ...db import Db
from ..m03_scope import slots

NO_LIST = "견줄 목록 없음"
NOT_CONFIDENCE = "확신은 찾은 것 하나가 맞을 가능성이고, 이것은 있는 것 가운데 얼마나 찾았는지입니다."
NONE_KNOWN = "다른 목록에서 이 자리의 것으로 알 수 있는 것이 없음"


def of_bundle(db: Db, bundle: dict) -> dict:
    """bundle: bundle_proof 를 이은 줄. 견준 목록이 비었으면 수를 None 으로 둔다(0 이 아님)."""
    listed, found = bundle["n_route_b"], bundle["common_found"]
    if not listed:
        return {"status": "no_list", "listed": None, "found": None, "not_found": None, "percent": None, "line": NO_LIST, "note": NOT_CONFIDENCE,
                "slots": None, "slot_unknown": None}
    percent = (200 * found + listed) // (2 * listed)  # 0.5 는 올림
    return {"status": "compared", "listed": listed, "found": found, "not_found": listed - found, "percent": percent,
            "line": f"다른 목록의 {listed}개 가운데 {found}개({percent}%)를 우리 검색도 찾음. {listed - found}개는 우리에게 없던 것", "note": NOT_CONFIDENCE,
            **_by_slot(db, bundle)}


def _by_slot(db: Db, bundle: dict) -> dict:
    """자리마다의 수와, 어느 자리인지 모르는 것의 수. 적어 둔 자리가 없거나(끝난 조사) 묶음에 고정한 수와 맞지 않으면 둘 다 None(값 없음).

    맞지 않는 때: 보관 기한이 지나 이름을 지웠을 때, 자리를 적지 않는 옛 판이 추가 조사의 묶음을 만들었을 때."""
    n, at = bundle["case_id"], bundle["created_at"]
    slot_of = {r["item_key"]: r["slot_id"] for r in db.all("SELECT item_key, slot_id FROM other_tool_result WHERE case_id = %s AND slot_id IS NOT NULL", n)}
    ours = {r["item_key"] for r in db.all("SELECT c.item_key FROM candidate c JOIN research_event e ON e.candidate_id = c.candidate_id "
                                          "WHERE c.case_id = %s AND e.event_kind = 'collect' AND e.occurred_at <= %s", n, at)}
    if not slot_of or len(slot_of.keys() & ours) != bundle["common_found"] or len(slot_of) > bundle["n_route_b"]:
        return {"slots": None, "slot_unknown": None}
    out = []
    for s in slots.shown(db, n):
        here = {key for key, slot_id in slot_of.items() if slot_id == s["slot_id"]}
        found = len(here & ours)
        out.append({"slot": s["slot_name"], "listed": len(here), "found": found, "not_found": len(here) - found, "line": _line(len(here), found)})
    return {"slots": out, "slot_unknown": bundle["n_route_b"] - len(slot_of)}


def _line(listed: int, found: int) -> str:
    if not listed:
        return NONE_KNOWN
    gone = f"{listed - found}개는 놓쳤다가 그 목록을 보고 찾음" if listed > found else "이 가운데 놓친 것은 없음"
    return f"다른 목록에서 이 자리의 것으로 알 수 있는 {listed}개 가운데 {found}개를 우리 검색도 찾음. {gone}"
