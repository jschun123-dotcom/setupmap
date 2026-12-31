"""설계로 이어 가기 (M10, 결정 074의 22번): 조사 결과를 DDBM 캔버스와 speckit 에 넣는 파일 넷으로 내보낸다.

웹, 에이전트 REST, MCP 가 모두 files 하나를 부른다. 이미 저장된 것만 읽고, AI를 부르거나 DB 에 쓰지 않는다.
글 셋(handoff_text.py)은 record 하나에서 나와 서로 어긋나지 않는다. 저장된 적 없는 칸은 지어내지 않고 EMPTY 로 둔다.
파일을 남겨 두지 않으므로, 보관 기한이 지나 원문을 지운 조사는 그 자리가 EMPTY 로 나온다.
"""
import json

from ...api.errors import Conflict
from ...db import Db
from ...names import SERVICE
from ...redact import MARK
from ..m02_cases import clarify, example, summary
from ..m03_scope import known, slots
from ..m03_scope import service as scope
from ..m06_ledger import usage
from ..m07_proof import service as proof
from ..m08_shelf import alike
from ..m08_shelf import read as shelf
from ..m09_concepts import method_template
from . import alike_text, bundle, compose, handoff_text, picks
from .handoff_text import EMPTY, LABELS

FINISHED = ("shelf", "selected", "setup")


def files(db: Db, case: dict) -> dict[str, str]:
    """{파일 이름: 글}. 같은 조사와 같은 선택이면 언제나 같은 글. 부르는 쪽이 조사 건의 주인을 먼저 확인한다."""
    made = record(db, case)
    # 글에만 넣는다. 내보내기 json 의 칸은 늘리지 않는다
    similar = alike_text.lines(alike.of_case(db, case["case_id"], {c["id"] for c in made["chosen"]}), handoff_text._md())
    kept = {k: v for k, v in made.items() if k != "late_slots"}
    return {**handoff_text.files(made, similar), f"{SERVICE}_내보내기.json": json.dumps(kept, ensure_ascii=False, indent=1, default=str) + "\n"}


def zipped(db: Db, case: dict) -> bytes:
    return bundle.pack(files(db, case))


def record(db: Db, case: dict) -> dict:
    n = case["case_id"]
    found = shelf.latest_bundle(db, n)
    if case["status"] not in FINISHED or found is None:
        raise Conflict("조사가 끝난 뒤에 설계로 이어 갈 수 있습니다.")
    seen = shelf.shelf(db, case)
    every, mine = seen["items"], seen["selection"]
    picked = set(mine["candidate_ids"]) if mine else {i["candidate_id"] for i in every if i["selected"]}
    setup = _setup(db, mine["selection_id"]) if mine else None
    split = picks.split(db, n, every, picked, setup["grades"] if setup else {}, setup["left"] if setup else {})
    proved = proof.proof(db, n)
    method = method_template.latest(db, n)
    made = {
        "format": "design-handoff/1", "made_by": SERVICE,
        "case": {"case_id": n, "title": summary.title(case["idea_text"]), "bundle_version": found["version_no"]},
        "idea": _idea(db, n), "asked": clarify.answers(db, n),
        "examples": [{"url": e["url"], "does": e["does"] or EMPTY} for e in example.of_case(db, n)],
        "selection": {"status": mine["status"] if mine else "suggested", "stale": bool(mine) and mine["bundle_version"] != found["version_no"]},
        **split,
        "places": {
            "opened": [r["site"] for r in db.all("SELECT DISTINCT site FROM research_event WHERE case_id = %s AND event_kind = 'open' "
                                                 "AND site IS NOT NULL ORDER BY site", n)],
            "skipped": [{"site": i["site_name"] or EMPTY, "reason": i["reason"]} for i in scope.items(db, found["scope_id"]) if not i["included"]],
            "unseen": [{"site": u["site"], "reason": u["reason"] or EMPTY} for u in proved.pop("unseen")],
            "name_only": proved.pop("name_only")["places"]},
        "proof": proved, "method": method or EMPTY,
        "concepts": [r["title"] for r in db.all("SELECT title FROM concept_card WHERE case_id = %s ORDER BY concept_id", n)],
        "setup": setup and {"version_no": setup["version_no"], "status": setup["status"], "install_by_hand": setup["by_hand"],
                            "excluded": setup["excluded"]} or EMPTY,
        "model_known": known.unchecked(db, n), "model_note": usage.told(usage.of_case(db, n)["models"]),
    }
    made["unresolved"] = _unresolved(made)
    return picks.clean(made)


def _idea(db: Db, case_id: int) -> list[dict]:
    """일곱 칸 모두. source: human · clarify · guess, 비었으면 None."""
    rows = {r["field"]: r for r in db.all("SELECT field, value, source FROM case_input WHERE case_id = %s", case_id)
            if r["value"].strip() not in ("", MARK, clarify.UNKNOWN)}
    return [{"field": f, "label": LABELS[f], "value": rows[f]["value"] if f in rows else EMPTY,
             "source": rows[f]["source"] if f in rows else None} for f in clarify.FIELDS]


def _setup(db: Db, selection_id: int) -> dict | None:
    """이 선택으로 만든 마지막 셋업. 옛 선택의 셋업은 고른 것이 달라 쓰지 않는다."""
    row = db.one("SELECT setup_id, version_no, status FROM setup_version WHERE selection_id = %s ORDER BY version_no DESC LIMIT 1", selection_id)
    if row is None:
        return None
    inside = bundle.packages(db, row["setup_id"])
    every = compose.parts(db, row["setup_id"])
    return {**row, "grades": picks.graded(inside), "left": picks.left(every),
            "by_hand": [p["cand_name"] for p in inside if not p["package"]],
            "excluded": [{"name": p["cand_name"], "reason": p["conflict_warning"] or EMPTY}
                         for p in every if not p["included"]]}


def _unresolved(made: dict) -> list[dict]:
    """내려가지 못한 것 목록. 조용히 사라지지 않게 번호를 붙인다."""
    rows: list[tuple[str, str]] = []
    if made["selection"]["status"] != "confirmed":
        rows.append(("고른 것 전체", "아직 확정하지 않은 선택"))
    if made["selection"]["stale"]:
        rows.append(("고른 것 전체", "추가 조사 전의 선택. 새 결과로 다시 골라야 함"))
    rows += [(i["name"], "골랐지만 열어 본 쪽이 없어 고른 것에서 뺌") for i in made["no_source"]]
    rows += [(f"구상의 '{i['label']}'", "적지 않았거나 보관 기한이 지나 지움" if i["source"] is None else f"짐작으로 채움: {i['value']}")
             for i in made["idea"] if i["source"] in (None, "guess")]
    if made["setup"] == EMPTY:
        rows.append(("셋업", "이 선택으로 만든 셋업이 없어 등급과 판을 모름"))
    else:
        rows += [(p["name"], f"셋업에서 뺌: {p['reason']}") for p in made["setup"]["excluded"]]
        rows += [(name, "셋업에 들어 있지 않아 직접 받아야 함") for name in made["setup"]["install_by_hand"]]
    rows += [(p["site"], f"못 본 곳: {p['reason']}") for p in made["places"]["unseen"]]
    rows += [(p["site_name"], f"이름만 아는 곳: {p['reason']}") for p in made["places"]["name_only"]]
    rows += [(k["name"], f"{known.LABEL} ({slots.noted(k['slot'], made['late_slots'])})") for k in made["model_known"]]
    if made["chosen"]:
        rows.append(("고른 것마다 구상의 어느 줄을 위한 것인지, 지킬 것과 확인하는 법, 쓰는 조건과 바꾸면 달라지는 것", "조사가 아직 묻지 않는 칸"))
    return [{"no": f"U{n}", "what": what, "why": why} for n, (what, why) in enumerate(rows, 1)]
