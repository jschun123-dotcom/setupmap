"""순서도 (M07, FR-038). 수는 사건 기록에서 센 그대로, 줄은 검색어 → 들어온 것 → 빠진 이유 → 고른 것.

들어온 길(source)은 따로 적힌 칸이 없다. 조사 한 단계가 검색, 그 검색이 찾은 것 차례로 적히므로(m06_ledger/ingest)
모으기 바로 앞의 검색이나 볼 곳 열기가 그 후보의 길이다. 여러 검색에 나온 것은 처음 찾은 검색에만 있다.
"""
from ...db import Db
from ..m03_scope import slots
from ..m06_ledger import record
from ..m08_shelf import read as shelf

BOXES = ("collected", "discarded", "not_selected", "selected", "reopened")
OUT = {"discard": "discarded", "blocked_robots": "blocked", "blocked_rate": "blocked", "not_select": "not_selected",
       "select": "selected"}
SPLIT = "판정이 엇갈려 낮은 쪽을 따름"


def flow(db: Db, case_id: int) -> dict:
    row = db.one("SELECT * FROM v_prisma_counts WHERE case_id = %s", case_id) or {}
    sources, came, ended = _walk(db.all(
        "SELECT event_id, candidate_id, event_kind, field_label, query_text, site, title_line, reason FROM research_event "
        "WHERE case_id = %s ORDER BY occurred_at, event_id", case_id))
    items = []
    for i in shelf.items(db, case_id):
        n = i["candidate_id"]
        outcome = ended.get(n, "waiting")
        reason = i.get("reason")
        if outcome == "selected" and not i["selected"]:
            outcome, reason = "not_selected", i["against"] if i["put_back"] else SPLIT
        items.append({"candidate_id": n, "name": i["name"], "slot": i["slot"], "badge": i["badge"], "outcome": outcome,
                      "source_no": came.get(n), **({"reason": reason} if reason else {})})
    return {**{box: row.get(box, 0) for box in BOXES}, "sources": sources, "items": items, "late_slots": slots.late(db, case_id)}


def _walk(events: list[dict]) -> tuple[list[dict], dict[int, int], dict[int, str]]:
    """(들어온 길들, 후보 → 길 번호, 후보 → 마지막 결과)"""
    sources: list[dict] = []
    came: dict[int, int] = {}
    ended: dict[int, str] = {}

    def start(kind: str, e: dict, text: str | None) -> int:
        sources.append({"source_no": len(sources) + 1, "kind": kind, "text": text or "", "field": e["field_label"] or "",
                        "site": e["site"] or "", "blocked": []})
        return len(sources)

    current = rescued = None
    for e in events:
        n, kind = e["candidate_id"], e["event_kind"]
        if n is None:
            if kind == "search" and (e["reason"] or "").endswith(record.REUSED):
                continue  # 실제로 묻지 않음
            if kind == "search":
                current = start("search", e, e["query_text"])
            elif kind == "open":
                current = start("page", e, e["title_line"] or e["site"])
            elif kind in ("blocked_robots", "blocked_rate") and current and sources[current - 1]["field"] == e["field_label"]:
                sources[current - 1]["blocked"].append({"site": e["site"], "reason": e["reason"]})
            continue
        if kind == "collect" and current:
            came.setdefault(n, current)
        elif kind == "reopen":
            if n not in came:  # 검색이 아니라 비교 목록이나 사람이 되살려 들어온 것
                rescued = rescued or start("reopen", {"field_label": None, "site": None}, None)
                came[n] = rescued
            if ended.get(n) in ("discarded", "blocked"):  # 다시 읽기로 함. 이미 판정한 것은 새 판정이 날 때까지 그대로
                del ended[n]
        elif kind in OUT:
            ended[n] = OUT[kind]
    return sources, came, ended
