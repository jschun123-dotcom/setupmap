"""조직 서가 겹쳐 보기 (M13, FR-070~072·076·077·120). 보이는지는 _live 뷰만 믿고, 이름은 가린 뷰로만 읽는다."""
from ...api.errors import Conflict, NotFound
from ...db import Db, now, read
from ..m02_cases import service as cases
from ..m03_scope import slots as scope_slots
from ..m17_gates import service as gates
from . import bring


def overlay(db: Db, org_id: int, viewer_id: int, log: bool = True) -> dict:
    """구성원 × 자리. 연 사실을 함께 적는다: 보이는 서가의 주인마다 한 줄, 가려진 서가는 적지 않는다.

    log=False 는 둘러보기다. 사람이 연 것이 아니라 적지 않는다."""
    members = db.all("SELECT m.user_id AS owner_id, v.masked_name AS name FROM org_member m "
                     "JOIN v_user_masked v ON v.user_id = m.user_id WHERE m.org_id = %s ORDER BY m.user_id", org_id)
    cells: dict[int, list] = {}
    for r in db.all("SELECT slot_id, owner_id, cell_state AS state, chosen_count FROM v_org_overlay_live "
                    "WHERE org_id = %s AND viewer_id = %s ORDER BY owner_id", org_id, viewer_id):
        cells.setdefault(r.pop("slot_id"), []).append(r)
    parts = _parts(db, org_id, viewer_id)
    slots = scope_slots.of(db)
    now_ids = {s["slot_id"] for s in slots}  # 지금 묶음에 없는 옛 자리는 그 자리에 무엇이 있을 때만 보인다
    slots += [s for s in db.all("SELECT slot_id, slot_name FROM taxonomy_slot ORDER BY slot_id") if s["slot_id"] not in now_ids
              and any(c["state"] != "empty" for c in cells.get(s["slot_id"], []))]
    for r in db.all("SELECT DISTINCT owner_id FROM v_shelf_visibility_live WHERE org_id = %s AND viewer_id = %s "
                    "AND owner_id <> %s AND visible = TRUE", org_id, viewer_id, viewer_id) if log else ():
        db.insert("shelf_view_log", view_id=db.next_id("shelf_view_log"), org_id=org_id, viewer_id=viewer_id,
                  owner_id=r["owner_id"], viewed_at=now())
    return {"members": members, "targets": bring.targets(db, viewer_id), "slots": [{**s, "cells": cells.get(s["slot_id"], []), "parts": parts.get(s["slot_id"], [])}
                                          for s in slots]}


def _parts(db: Db, org_id: int, viewer_id: int) -> dict[int, list[dict]]:
    """자리마다 가져다 쓸 수 있는 부품: 보이는 서가의, 열어 본 근거가 있는 후보. 고른 것이 있는 자리는 고른 것만."""
    found: dict[int, list[dict]] = {}
    for r in db.all("SELECT cs.slot_id, cs.candidate_id, cs.cand_name AS name, cs.decision, sv.owner_id FROM v_candidate_state cs "
                    "JOIN v_shelf_visibility_live sv ON sv.case_id = cs.case_id "
                    "WHERE sv.org_id = %s AND sv.viewer_id = %s AND sv.visible = TRUE AND cs.chip_state = 'linked' "
                    "ORDER BY cs.candidate_id", org_id, viewer_id):
        found.setdefault(r["slot_id"], []).append(r)
    return {slot: [{"candidate_id": r["candidate_id"], "name": r["name"], "owner_id": r["owner_id"]} for r in rows
                   if r["decision"] == "select" or all(x["decision"] != "select" for x in rows)]
            for slot, rows in found.items()}


def _check_gap(db: Db, org_id: int, viewer_id: int, slot_id: int) -> str:
    """빈 곳이 맞는가. 맞으면 자리 이름."""
    name = db.scalar("SELECT slot_name FROM taxonomy_slot WHERE slot_id = %s", slot_id)
    if name is None:
        raise NotFound()
    old = slot_id not in {s["slot_id"] for s in scope_slots.of(db)}
    states = {r["cell_state"] for r in db.all("SELECT cell_state FROM v_org_overlay_live WHERE org_id = %s AND viewer_id = %s "
                                             "AND slot_id = %s", org_id, viewer_id, slot_id)}
    if "chosen" in states:
        raise Conflict("이미 조사한 자리입니다. 부품만 가져다 쓸 수 있습니다.")
    if "hidden" in states:
        _stop(db, org_id, viewer_id)
    if old:  # 자리를 나누기 전의 것이라 새로 맡길 수 없다
        raise NotFound()
    return name


def _stop(db: Db, org_id: int, viewer_id: int, case_id: int | None = None):
    """G7. 기록의 대상은 가려진 조사 건의 후보다(gate_event 가 조사 건을 직접 가리키지 못함). 번호는 화면에 내보내지 않는다."""
    only = " AND g.case_id = %s" if case_id else ""
    ids = [r["candidate_id"] for r in db.all(
        "SELECT MIN(c.candidate_id) AS candidate_id FROM v_gate_g7_live g JOIN candidate c ON c.case_id = g.case_id "
        f"WHERE g.org_id = %s AND g.viewer_id = %s{only} GROUP BY g.case_id", org_id, viewer_id, *([case_id] if case_id else []))]
    gates.stop(db, "G7", "candidate", ids, reason="가려진 서가가 걸린 자리", screen="S6-M", requested_by=viewer_id, show_targets=False)


def ask_gap(org_id: int, user_id: int, slot_id: int) -> int:
    """[이 자리만 조사 맡기기] → 조사 건 번호. 범위안에는 이 자리 하나만 들어간다."""
    with read() as db:  # 언어 모델을 부르기 전에 먼저 거른다
        name = _check_gap(db, org_id, user_id, slot_id)

    def link(db: Db, case_id: int) -> None:
        _check_gap(db, org_id, user_id, slot_id)  # 범위안을 만드는 사이 남이 채웠거나 가려졌을 수 있다
        db.insert("org_gap_request", gap_request_id=db.next_id("org_gap_request"), org_id=org_id, member_id=user_id,
                  slot_id=slot_id, case_id=case_id, created_at=now())

    return cases.create(user_id, {"want": f"우리 조직 서가의 빈 자리 '{name}' 채우기"}, channel="org_gap", org_id=org_id,
                        only_slot=slot_id, link=link)


def reuse(db: Db, org_id: int, user_id: int, slot_id: int, candidate_id: int, into_case: int) -> dict:
    """부품만 가져다 쓰기: 내 조사에 넣고, 가져온 것을 기록한다."""
    case_id = db.scalar("SELECT c.case_id FROM candidate c JOIN research_case rc ON rc.case_id = c.case_id "
                        "WHERE c.candidate_id = %s AND c.slot_id = %s AND rc.org_id = %s", candidate_id, slot_id, org_id)
    if case_id is None:
        raise NotFound()
    if not db.scalar("SELECT visible FROM v_shelf_visibility_live WHERE org_id = %s AND viewer_id = %s AND case_id = %s",
                     org_id, user_id, case_id):
        _stop(db, org_id, user_id, case_id)
    brought = bring.bring(db, user_id, into_case, candidate_id)
    reuse_id = db.next_id("part_reuse_log")
    db.insert("part_reuse_log", reuse_id=reuse_id, org_id=org_id, user_id=user_id, candidate_id=candidate_id, slot_id=slot_id,
              reused_at=now())
    return {"reuse_id": reuse_id, "candidate_id": candidate_id, "slot_id": slot_id, **brought}
