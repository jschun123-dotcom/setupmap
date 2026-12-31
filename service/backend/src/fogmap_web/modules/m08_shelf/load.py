"""후보마다의 사용 난이도와 그것으로 정하는 차례 (M08, 결정 078). 재는 일은 worker/load_loop 이 하고 규칙은 load_rules 에 있다."""
from ...db import Db, now
from . import load_rules as rules

FACTS = ("size_mb", "part_count", "gpu", "access_need", "upkeep", "license_name")
SHOWN = ("size_mb", "part_count", "gpu", "access_need")

LEFT = """FROM candidate c JOIN case_level l ON l.case_id = c.case_id JOIN research_case r ON r.case_id = c.case_id
WHERE r.status IN ('shelf','selected','setup') AND EXISTS (SELECT 1 FROM source_path p WHERE p.candidate_id = c.candidate_id)
AND NOT EXISTS (SELECT 1 FROM candidate_load d WHERE d.candidate_id = c.candidate_id)"""


def next_one(db: Db) -> dict | None:
    """수준이 정해진 조사에서 읽었는데 아직 재지 않은 후보 하나: candidate_id · case_id · urls(연 주소들)."""
    row = db.one(f"SELECT c.candidate_id, c.case_id {LEFT} ORDER BY c.case_id, c.candidate_id LIMIT 1")
    return row and {**row, "urls": [r["page_url"] for r in db.all(
        "SELECT e.page_url FROM source_path p JOIN research_event e ON e.event_id = p.open_event_id WHERE p.candidate_id = %s "
        "AND e.page_url IS NOT NULL ORDER BY e.event_id", row["candidate_id"])]}


def filling(db: Db, case_id: int) -> bool:
    return db.scalar(f"SELECT COUNT(*) {LEFT} AND c.case_id = %s", case_id) > 0


def save(db: Db, candidate_id: int, facts: dict) -> None:
    """facts 에 없는 것은 모름."""
    db.run("DELETE FROM candidate_load WHERE candidate_id = %s", candidate_id)
    db.insert("candidate_load", candidate_id=candidate_id, measured_at=now(), **{k: facts.get(k) for k in FACTS})


def of_cases(db: Db, case_ids: list[int]) -> dict[int, dict]:
    """후보 → {화면에 보일 것, over, against}. 수준이 없는 조사와 재지 않은 후보는 없다."""
    if not case_ids:
        return {}
    some = f"({', '.join(['%s'] * len(case_ids))})"
    cannot = {r["case_id"]: r["value"] for r in db.all(
        f"SELECT case_id, value FROM case_input WHERE field = 'cannot' AND source <> 'guess' AND case_id IN {some}", *case_ids)}
    out = {}
    for r in db.all("SELECT c.case_id, l.level, d.* FROM candidate_load d JOIN candidate c ON c.candidate_id = d.candidate_id "
                    f"JOIN case_level l ON l.case_id = c.case_id WHERE c.case_id IN {some}", *case_ids):
        said = cannot.get(r["case_id"], "")
        out[r["candidate_id"]] = {**{k: r[k] for k in SHOWN}, "over": rules.over(r["level"], r, said), "against": rules.against(r["level"], r, said)}
    return out


def put_back(picked: dict[int, int], loads: dict[int, dict]) -> set[int]:
    """처음에 골라 두지 않을 것. picked: 조사가 고른 후보 → 자리. 그 자리에 걸리지 않은 것이 있을 때만 뺀다."""
    hard = {n for n in picked if loads.get(n, {}).get("against")}
    fine = {slot for n, slot in picked.items() if n not in hard}
    return {n for n in hard if picked[n] in fine}
