"""목록·상세의 진행 레일과 막힘 수 (M02, FR-010·100, SD_02 §2-3). 읽기만 한다.

여러 건을 한 번에 센다(건마다 묻지 않음). 막힘 수는 화면의 안내이고, 최종 판정은 조작할 때 다시 한다.
"""
from collections import defaultdict

from ...db import Db
from ...db.connection import utc
from ..m08_shelf import read as shelf

TITLE_LENGTH = 80
TRIAL_KEYS = ("trial.max_concurrent", "trial.expire_seconds", "trial.cpu", "trial.memory")
SCOPE = {"scope_pending": "확인 대기", "extra_scope_pending": "확인 대기", "aborted": "중단"}
RESEARCH = {"scope_pending": "대기", "aborted": "대기", "researching": "진행 중", "extra_researching": "추가 조사 중"}
SHELF = {"shelf": "열람", "extra_scope_pending": "열람", "extra_researching": "열람", "selected": "선택 확정",
         "setup": "선택 확정"}


def title(idea_text: str) -> str:
    return idea_text.splitlines()[0][:TITLE_LENGTH]


def of_owner(db: Db, user_id: int) -> list[dict]:
    """내 조사 건. 운영자도 자기 것만."""
    cases = db.all("SELECT * FROM research_case WHERE owner_user_id = %s", user_id)
    ids = [c["case_id"] for c in cases]
    made, said, results = _facts(db, cases), _said(db, ids), shelf.results(db, ids)
    rows = [{"case_id": c["case_id"], "title": title(c["idea_text"]), "status": c["status"], **said[c["case_id"]],
             "result": results.get(c["case_id"]), **made[c["case_id"]]} for c in cases]
    return sorted(rows, key=lambda r: (r["updated_at"], r["case_id"]), reverse=True)


def _said(db: Db, ids: list[int]) -> dict[int, dict]:
    """조사 건 → 사람이 적은 글(하고 싶은 일, 상황, 바라는 모습 차례)과 아직 답하지 않은 질문 수. 짐작은 넣지 않는다."""
    out = {n: {"asked": "", "questions_left": 0} for n in ids}
    if not ids:
        return out
    some = f"({', '.join(['%s'] * len(ids))})"
    text = {(r["case_id"], r["field"]): r["value"] for r in db.all(
        f"SELECT case_id, field, value FROM case_input WHERE source = 'human' AND case_id IN {some}", *ids)}
    left = {r["case_id"]: r["n"] for r in db.all(
        f"SELECT case_id, COUNT(*) AS n FROM clarify_question WHERE answered_at IS NULL AND case_id IN {some} GROUP BY case_id", *ids)}
    for n in ids:
        out[n] = {"asked": "\n".join(text[n, f] for f in ("want", "situation", "outcome") if (n, f) in text),
                  "questions_left": left.get(n, 0)}
    return out


def of_case(db: Db, case: dict) -> dict:
    return _facts(db, [case])[case["case_id"]]


def _facts(db: Db, cases: list[dict]) -> dict[int, dict]:
    if not cases:
        return {}
    ids = [c["case_id"] for c in cases]
    some = f"({', '.join(['%s'] * len(ids))})"

    def group(sql: str) -> dict[int, dict]:
        return {r["case_id"]: r for r in db.all(sql.replace("(:ids)", some), *ids)}

    waiting = group("SELECT case_id FROM approval_request WHERE status = 'pending' AND case_id IN (:ids)")
    scopes = group("SELECT g.case_id, g.version_no, g.is_open, g.approved_by_kind, s.skip_reason, s.fixed_at "
                   "FROM v_gate_g1_live g JOIN scope_plan s ON s.scope_id = g.scope_id WHERE g.case_id IN (:ids)")
    edits = group("SELECT s.case_id, MAX(r.created_at) AS at FROM scope_plan s JOIN scope_revision r "
                  "ON r.scope_id = s.scope_id WHERE s.case_id IN (:ids) GROUP BY s.case_id")
    unseen = group("SELECT case_id, COUNT(*) AS n FROM v_unseen_place WHERE case_id IN (:ids) GROUP BY case_id")
    events = group("SELECT case_id, MAX(occurred_at) AS at FROM research_event WHERE case_id IN (:ids) GROUP BY case_id")
    bundles = group("SELECT case_id, MAX(created_at) AS at FROM research_bundle WHERE case_id IN (:ids) GROUP BY case_id")
    chosen = group("SELECT se.case_id, se.confirmed_at AS at, (SELECT COUNT(DISTINCT g.candidate_id) FROM v_gate_g2_live g "
                   "WHERE g.selection_id = se.selection_id) AS n FROM selection se WHERE se.case_id IN (:ids) "
                   "AND se.selection_id = (SELECT MAX(s2.selection_id) FROM selection s2 WHERE s2.case_id = se.case_id)")
    setups = group("SELECT sv.case_id, sv.setup_id, sv.version_no, sv.status, sv.fixed_at AS at, "
                   "(SELECT COUNT(*) FROM v_gate_g5_live g WHERE g.setup_id = sv.setup_id AND g.scan_state = 'failed') AS failed, "
                   "(SELECT COUNT(*) FROM v_gate_g5_live g WHERE g.setup_id = sv.setup_id) AS closed "
                   "FROM setup_version sv WHERE sv.case_id IN (:ids) AND sv.version_no = "
                   "(SELECT MAX(s2.version_no) FROM setup_version s2 WHERE s2.case_id = sv.case_id)")
    trials_unset = db.scalar(f"SELECT COUNT(*) FROM service_setting WHERE setting_value IS NOT NULL AND setting_value <> '' "
                             f"AND setting_key IN ({', '.join(['%s'] * len(TRIAL_KEYS))})", *TRIAL_KEYS) < len(TRIAL_KEYS)
    empty: dict = defaultdict(int)
    made = {}
    for c in cases:
        n, status = c["case_id"], c["status"]
        scope, setup = scopes.get(n), setups.get(n)
        operator = n in waiting
        no_evidence, places = chosen.get(n, empty)["n"], unseen.get(n, empty)["n"]
        gates = []
        if status in ("scope_pending", "extra_scope_pending"):
            gates.append("G1")
        if no_evidence:
            gates.append("G2")
        if places:
            gates.append("G3")
        if operator:
            gates.append("G4")
        if setup and setup["closed"]:
            gates.append("G5")
        if setup and trials_unset:
            gates.append("G6")
        at = [c["created_at"], scope and scope["fixed_at"], *(g.get(n) and g[n]["at"] for g in
                                                              (edits, events, bundles, chosen, setups))]
        made[n] = {
            "awaiting_operator": operator, "blocked_gates": gates, "updated_at": max(utc(t) for t in at if t),
            "setup_id": setup["setup_id"] if setup else None,
            "rail": {
                "scope": {"state": _scope_state(status, scope, operator), "version_no": scope["version_no"] if scope else 0},
                "research": {"state": RESEARCH.get(status, "완료"), "unseen": places},
                "shelf": {"state": SHELF.get(status, "대기"), "no_evidence": no_evidence},
                "setup": {"state": _setup_state(setup), "scan_failed": setup["failed"] if setup else 0,
                          "trial_blocked": bool(setup) and (trials_unset or bool(setup["closed"]))},
            },
        }
    return made


def _scope_state(status: str, scope: dict | None, operator: bool) -> str:
    if operator:
        return "운영자 승인 대기"
    if status in SCOPE:
        return SCOPE[status]
    if scope and scope["approved_by_kind"] == "system_skip":
        return f"건너뜀({scope['skip_reason']})"
    return "고정"


def _setup_state(setup: dict | None) -> str:
    if not setup:
        return "대기"
    return "판 고정" if setup["status"] == "fixed" else "미리보기"
