"""서가와 출처 경로 읽기 (M08, FR-035·036·037·040·041·053).

모든 후보를 보인다. 숨기는 조건을 두지 않고, 순서는 흐름(목표 → 자료 → 방법 → 만들기 → 검증 → 내놓기) 안의 분류 자리
차례다(인기·검색 순위가 아님).
"""
from collections import defaultdict
from typing import Literal

from ...db import Db
from ...integrations.sources import epo, patents
from ..m02_cases import level
from ..m03_scope import slots as scope_slots
from ..m03_scope.draft import STAGE_OF, STAGES
from . import gloss, load, project_use, reasons, samples, used_by

LABEL_RANK = {"irrelevant": 0, "unknown": 1, "use": 2}  # 엇갈리면 낮은 쪽을 따른다(BR-EVD-05)
EXTRA = ("extra_scope_pending", "extra_researching")

# 그 후보 자신의, 같은 조사 건의 열기 사건으로 이어진 경로(v_gate_g2_live 와 같은 식)
EVIDENCE = """SELECT p.candidate_id, e.event_id, e.site, e.page_url, e.title_line, e.occurred_at
FROM source_path p JOIN research_event e ON e.event_id = p.open_event_id
JOIN candidate c ON c.candidate_id = p.candidate_id
WHERE e.event_kind = 'open' AND e.candidate_id = c.candidate_id AND e.case_id = c.case_id"""


def latest_bundle(db: Db, case_id: int) -> dict | None:
    return db.one("SELECT * FROM research_bundle WHERE case_id = %s ORDER BY version_no DESC LIMIT 1", case_id)


def shelf(db: Db, case: dict, view: Literal["all", "general", "domain"] = "all") -> dict:
    case_id = case["case_id"]
    from . import needs  # needs 가 이 파일의 items 를 쓴다

    every, first = items(db, case_id), needs.of_case(db, case_id)
    ours, left = gloss.of_case(db, case_id)
    mine = reasons.of_case(db, case_id, case["owner_user_id"])
    for i in every:
        i["needs"], i["gloss"] = first.get(i["candidate_id"], []), ours.get(i["candidate_id"])
        i["my_reason"] = mine.get(i["candidate_id"])
    counts = {g: sum(i["generality"] == g for i in every) for g in ("general", "domain")}
    bundle = latest_bundle(db, case_id)
    out = {"read_only": case["status"] in EXTRA, "counts": counts, "sample_size": samples.size(db), "gloss_left": len(left), "gloss_filling": bool(left) and bundle is not None and gloss.filling(db, case_id),
           "slots": [{"slot": s["slot_name"], "flow_stage": STAGE_OF.get(s["slot_id"], "method")} for s in slots_in_flow(db, case_id)],
           "late_slots": scope_slots.late(db, case_id),
           "level": level.of_case(db, case_id), "load_filling": load.filling(db, case_id),
           "prepare": needs.order([i["candidate_id"] for i in every], first) if first else [],
           "items": [i for i in every if view in ("all", i["generality"])], **_selection(db, case_id, bundle)}
    if bundle:
        out["bundle_version"] = bundle["version_no"]
    return out


def slots_in_flow(db: Db, case_id: int) -> list[dict]:
    """이 조사의 자리들을 흐름 차례로. 같은 단계 안은 보이는 차례 그대로."""
    return sorted(scope_slots.shown(db, case_id), key=lambda s: STAGES.index(STAGE_OF.get(s["slot_id"], "method")))


def items(db: Db, case_id: int) -> list[dict]:
    rows = db.all("SELECT c.candidate_id, c.slot_id, c.cand_name, c.origin, c.generality, s.slot_name, p.version_no "
                  "FROM candidate c JOIN taxonomy_slot s ON s.slot_id = c.slot_id "
                  "JOIN scope_plan p ON p.scope_id = c.first_scope_id WHERE c.case_id = %s "
                  "ORDER BY c.slot_id, c.candidate_id", case_id)
    rows = [{**r, "stage": STAGE_OF.get(r["slot_id"], "method")} for r in rows]
    order = {s["slot_id"]: n for n, s in enumerate(slots_in_flow(db, case_id))}
    rows.sort(key=lambda r: (STAGES.index(r["stage"]), order.get(r["slot_id"], len(order))))
    linked = {r["candidate_id"] for r in db.all(EVIDENCE + " AND c.case_id = %s", case_id)}
    verdicts = _verdicts(db, "c.case_id = %s", case_id)
    decisions = _decisions(db, "e.case_id = %s", case_id)
    used, evidence = project_use.of_case(db, case_id), used_by.of_case(db, case_id)
    patented = {r["candidate_id"] for r in db.all("SELECT DISTINCT candidate_id FROM research_event WHERE case_id = %s AND candidate_id IS NOT NULL "
                                                  "AND (page_url LIKE %s OR page_url LIKE %s)", case_id, patents.PREFIX + "%", epo.SCREEN + "%")}
    sample, checked = samples.picked(db, case_id), samples.answers(db, case_id)
    out = []
    for r in rows:
        n = r["candidate_id"]
        said, (decision, reason) = verdicts.get(n, []), decisions.get(n, (None, None))
        conflict = _conflict(said)
        picked = _is_picked(decision, conflict)
        item = {"candidate_id": n, "name": r["cand_name"], "slot": r["slot_name"], "flow_stage": r["stage"], "generality": r["generality"],
                "selected": picked, "badge": _badge(r["origin"], n in linked, said, conflict),
                "conflict": conflict and {"a": conflict[0], "b": conflict[1]}, "has_evidence": n in linked,
                "is_extra": r["version_no"] > 1, "is_sample": n in sample, "sample_answer": checked.get(n),
                "project_use": used.get(n), "used_by": evidence.get(n), "note": patents.NOTE if n in patented else None}
        if reason:
            item["reason"] = reason
        out.append(item)
    return _by_level(out, load.of_cases(db, [case_id]), {r["candidate_id"]: r["slot_id"] for r in rows})


def _by_level(items: list[dict], loads: dict[int, dict], slots: dict[int, int]) -> list[dict]:
    """정한 수준에 걸린 것을 그 자리의 뒤로. 아무것도 빼지 않는다. 수준이 없는 조사는 그대로다."""
    back = load.put_back({i["candidate_id"]: slots[i["candidate_id"]] for i in items if i["selected"]}, loads)
    for i in items:
        found = loads.get(i["candidate_id"])
        i["against"], i["put_back"] = found and found["against"], i["candidate_id"] in back
        i["load"] = found and {k: v for k, v in found.items() if k != "against"}
        i["selected"] = i["selected"] and not i["put_back"]
    first = {slot: n for n, slot in enumerate(dict.fromkeys(slots[i["candidate_id"]] for i in items))}
    return sorted(items, key=lambda i: (first[slots[i["candidate_id"]]], bool(i["against"]) and not i["selected"]))


def _is_picked(decision: str | None, conflict: list | None) -> bool:
    return decision == "select" and not (conflict and conflict[0]["label"] != "use")


def results(db: Db, case_ids: list[int]) -> dict[int, dict]:
    """조사 건 → 마지막 묶음 판에서 본 수와 고른 수(조사 목록의 결과 한 줄). 묶음 판이 없는 건은 빠진다.
    사람이 그 판에서 고른 것이 있으면 그 수, 없으면 서가에 골라 둔 것으로 보이는 수."""
    if not case_ids:
        return {}
    some = f"({', '.join(['%s'] * len(case_ids))})"
    bundles = {r["case_id"]: r for r in db.all(
        f"SELECT case_id, bundle_id, seen_count FROM research_bundle WHERE case_id IN {some} ORDER BY version_no", *case_ids)}
    chosen = {r["bundle_id"]: r for r in db.all(
        "SELECT s.bundle_id, s.status, (SELECT COUNT(*) FROM selection_item i WHERE i.selection_id = s.selection_id) AS n "
        f"FROM selection s WHERE s.case_id IN {some} ORDER BY s.selection_id", *case_ids)}
    left = [n for n, b in bundles.items() if b["bundle_id"] not in chosen]
    ours: dict[int, int] = defaultdict(int)
    if left:
        some = f"({', '.join(['%s'] * len(left))})"
        verdicts, decisions = _verdicts(db, f"c.case_id IN {some}", *left), _decisions(db, f"e.case_id IN {some}", *left)
        loads = load.of_cases(db, left)
        picked: dict[int, dict[int, int]] = defaultdict(dict)
        for r in db.all(f"SELECT candidate_id, case_id, slot_id FROM candidate WHERE case_id IN {some}", *left):
            if _is_picked(decisions.get(r["candidate_id"], (None,))[0], _conflict(verdicts.get(r["candidate_id"], []))):
                picked[r["case_id"]][r["candidate_id"]] = r["slot_id"]
        ours |= {n: len(mine) - len(load.put_back(mine, loads)) for n, mine in picked.items()}
    return {n: {"seen": b["seen_count"], "picked": mine["n"] if mine else ours[n],
                "confirmed": bool(mine) and mine["status"] == "confirmed"}
            for n, b in bundles.items() for mine in [chosen.get(b["bundle_id"])]}


def _badge(origin: str, linked: bool, said: list[dict], conflict: list | None) -> str:
    if conflict:
        return "conflict"
    if linked:
        return "verified"
    if origin == "model_memory":
        return "model_memory"
    return "inferred" if said else "unverified"


def _verdicts(db: Db, where: str, *values: int) -> dict[int, list[dict]]:
    """후보 → 판정한 쪽마다 마지막 판정 하나."""
    last: dict[int, dict[str, dict]] = defaultdict(dict)
    for r in db.all("SELECT j.candidate_id, j.judge_kind, j.label, j.confidence FROM judgement j "
                    f"JOIN candidate c ON c.candidate_id = j.candidate_id WHERE {where} "
                    "ORDER BY j.judged_at, j.judgement_id", *values):
        last[r["candidate_id"]][r["judge_kind"]] = r
    return {n: list(by.values()) for n, by in last.items()}


def _conflict(said: list[dict]) -> list[dict] | None:
    """라벨이 갈리면 [낮은 쪽, 높은 쪽]."""
    ranked = sorted(said, key=lambda j: LABEL_RANK[j["label"]])
    if len({j["label"] for j in ranked}) < 2:
        return None
    return [{"judge": j["judge_kind"], "label": j["label"]} for j in (ranked[0], ranked[-1])]


def _decisions(db: Db, where: str, *values: int) -> dict[int, tuple[str | None, str | None]]:
    """후보 → (마지막 결정, 이유). 결정이 없으면 마지막으로 남은 까닭(되살림·막힘 등)."""
    out: dict[int, tuple[str | None, str | None]] = {}
    for r in db.all("SELECT e.candidate_id, e.event_kind, e.reason FROM research_event e "
                    f"WHERE {where} AND e.candidate_id IS NOT NULL AND e.reason IS NOT NULL "
                    "ORDER BY e.occurred_at, e.event_id", *values):
        decided = r["event_kind"] in ("select", "not_select", "discard")
        if decided or out.get(r["candidate_id"], (None,))[0] is None:
            out[r["candidate_id"]] = (r["event_kind"] if decided else None, r["reason"])
    return out


def _selection(db: Db, case_id: int, bundle: dict | None) -> dict:
    """내 선택과, 그것이 옛 묶음 판의 것인지(FR-053). 옛 판이면 그 뒤로 바뀐 자리 수도."""
    rows = db.all("SELECT s.selection_id, s.status, s.bundle_id, s.confirmed_at, b.version_no, b.created_at "
                  "FROM selection s JOIN research_bundle b ON b.bundle_id = s.bundle_id "
                  "WHERE s.case_id = %s ORDER BY b.version_no, s.selection_id", case_id)
    if not rows:
        return {"selection": None, "stale_selection": False, "changed_slots": 0}
    last = rows[-1]
    confirmed = [r for r in rows if r["status"] == "confirmed"]
    old = confirmed[-1] if confirmed and confirmed[-1]["bundle_id"] != bundle["bundle_id"] else None
    ids = [r["candidate_id"] for r in db.all(
        "SELECT candidate_id FROM selection_item WHERE selection_id = %s ORDER BY candidate_id", last["selection_id"])]
    return {
        "selection": {"selection_id": last["selection_id"], "status": last["status"], "bundle_version": last["version_no"],
                      "confirmed_at": last["confirmed_at"], "candidate_ids": ids},
        "stale_selection": old is not None,
        "changed_slots": db.scalar("SELECT COUNT(DISTINCT slot_id) FROM candidate WHERE case_id = %s AND created_at > %s",
                                   case_id, old["created_at"]) if old else 0,
    }


def trace(db: Db, candidate_id: int) -> dict:
    """분야 → 검색어 → 사이트 → 페이지 → 이유. 없는 칸은 빼고 보낸다."""
    c = db.one("SELECT c.candidate_id, c.case_id, c.cand_name, c.created_at, s.slot_name FROM candidate c "
               "JOIN taxonomy_slot s ON s.slot_id = c.slot_id WHERE c.candidate_id = %s", candidate_id)
    opened = db.one(EVIDENCE + " AND c.candidate_id = %s ORDER BY e.occurred_at DESC, e.event_id DESC LIMIT 1", candidate_id)
    collected = db.one("SELECT event_id, occurred_at FROM research_event WHERE candidate_id = %s AND event_kind = 'collect' "
                          "ORDER BY occurred_at, event_id LIMIT 1", candidate_id)
    # 검색 사건에는 후보 번호가 없다. 모으기 직전의, 같은 분야를 먼저 본 검색을 그 후보의 검색으로 본다
    search = collected and db.one(
        "SELECT query_text, site FROM research_event WHERE case_id = %s AND event_kind = 'search' "
        "AND (occurred_at < %s OR (occurred_at = %s AND event_id < %s)) "
        "ORDER BY CASE WHEN field_label = %s THEN 0 ELSE 1 END, occurred_at DESC, event_id DESC LIMIT 1",
        c["case_id"], collected["occurred_at"], collected["occurred_at"], collected["event_id"], c["slot_name"])
    # 판정 사건의 title_line 에는 무엇을 읽고 판정했는지가 있다. 옛 조사와 시연 자료에는 없다
    judged_from = db.scalar("SELECT title_line FROM research_event WHERE candidate_id = %s AND event_kind IN "
                            "('select','not_select') ORDER BY occurred_at DESC, event_id DESC LIMIT 1", candidate_id)
    _, reason = _decisions(db, "e.candidate_id = %s", candidate_id).get(candidate_id, (None, None))
    late = scope_slots.late(db, c["case_id"])
    found = {"candidate_id": candidate_id, "name": c["cand_name"], "field": c["slot_name"],
             "field_note": late["label"] if late and c["slot_name"] in late["slots"] else None,
             "query": search and search["query_text"], "site": opened and opened["site"],
             "page_url": opened and opened["page_url"], "title_line": opened and opened["title_line"],
             "opened_at": opened and opened["occurred_at"], "reason": reason, "judged_from": judged_from,
             "judgements": [{k: v for k, v in j.items() if k != "candidate_id" and v is not None}
                            for j in _verdicts(db, "c.candidate_id = %s", candidate_id).get(candidate_id, [])]}
    return {k: v for k, v in found.items() if v is not None}
