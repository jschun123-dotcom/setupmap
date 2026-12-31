"""고른 것마다의 이유, 출처, 버린 것 (M10, 결정 087). 설계 파일과 셋업의 고른 이유 문서가 함께 쓴다."""
from ...db import Db
from ...redact import MARK
from ..m02_cases import left_out
from ..m03_scope import slots as scope_slots
from ..m08_shelf import needs
from ..m08_shelf import read as shelf
from . import handoff_text
from .handoff_text import EMPTY

BY_PERSON = "사람이 직접 고름. 조사가 고른 이유 없음"
# 서가의 확신 배지 → 설계서가 쓰는 세 낱말. 판정이 엇갈린 것은 확인으로 올리지 않는다
CERTAINTY = {"verified": "확인", "inferred": "추론", "conflict": "추론"}
# 조사가 아직 묻지 않는 칸(분석 문서 5절의 10~12번)
NOT_ASKED = ("idea_line", "rule_and_check", "terms_and_impact")


def split(db: Db, case_id: int, every: list[dict], picked: set[int], grades: dict[int, dict], excluded: dict[int, str]) -> dict:
    """every: 서가의 항목들, grades: 셋업에 든 부품의 등급과 판, excluded: 셋업에서 뺀 부품과 까닭."""
    slots = {r["candidate_id"]: r["slot_id"] for r in db.all("SELECT candidate_id, slot_id FROM candidate WHERE case_id = %s", case_id)}
    others = [{"id": i["candidate_id"], "name": i["name"], "gloss": i["gloss"], "slot": i["slot"], "opened": i["has_evidence"], "reason": _left(i)}
              for i in every if i["candidate_id"] not in picked]
    by_id = {i["candidate_id"]: i for i in every}
    ready = needs.order([n for n, i in by_id.items() if n in picked and i["has_evidence"]], {n: i["needs"] for n, i in by_id.items()})
    return {"slots": [r["slot_name"] for r in shelf.slots_in_flow(db, case_id)], "late_slots": scope_slots.late(db, case_id),
            "chosen": [_chosen(db, by_id[n], slots[n], grades.get(n), others, excluded.get(n)) for n in ready], "not_chosen": others,
            "no_source": [{"id": n, "name": i["name"], "slot": i["slot"], **_reason(i)} for n, i in by_id.items() if n in picked and not i["has_evidence"]]}


def of_setup(db: Db, setup: dict, every: list[dict], packages: list[dict], parts: list[dict]) -> str:
    """셋업에 넣는 고른 이유 문서. 이 셋업의 선택에 셋업에서 더한 부품까지. every: 서가의 항목들, packages: 넣은 부품(bundle.packages), parts: 뺀 것까지 모두.
    셋업을 만들기 전의 설계도에는 선택이 없다. 그때는 고른 것이 없다고 적는다."""
    selection = setup.get("selection_id")
    picked = {r["candidate_id"] for r in db.all("SELECT candidate_id FROM selection_item WHERE selection_id = %s", selection)}
    picked |= {p["candidate_id"] for p in packages}
    made = {"case": {"case_id": setup["case_id"]}, "setup_version": setup["version_no"],
            "selection": {"status": "confirmed" if selection else "suggested"},
            **split(db, setup["case_id"], every, picked, graded(packages), left(parts))}
    return handoff_text.chosen(clean(made))


def said(every: list[dict]) -> dict[int, str]:
    """후보 → 고른 이유. 셋업의 안내 글(README.md)이 고른 이유 문서와 같은 규칙으로 고른 글을 쓰게 한다."""
    return {i["candidate_id"]: clean(_reason(i)["reason"]) for i in every}


def graded(packages: list[dict]) -> dict[int, dict]:
    return {p["candidate_id"]: {"grade": p["grade"], "version": p["package"] and p["package"].get("version")} for p in packages}


def left(parts: list[dict]) -> dict[int, str]:
    return {p["candidate_id"]: p["conflict_warning"] or EMPTY for p in parts if not p["included"]}


def _chosen(db: Db, item: dict, slot_id: int, part: dict | None, others: list[dict], excluded: str | None) -> dict:
    """분석 문서 5절의 열두 칸. 앞의 아홉은 저장된 것이고 뒤의 셋은 비어 있다."""
    path = shelf.trace(db, item["candidate_id"])
    return {
        "id": item["candidate_id"], "name": item["name"], "gloss": item["gloss"], "version": part and part["version"] or EMPTY,
        "slot_id": slot_id, "slot": item["slot"], "grade": part["grade"] if part else EMPTY, "excluded": excluded, **_reason(item),
        "against": None if item["selected"] else left_out.why(item),
        "used_by": item["used_by"],
        "source": {k: path.get(k) or EMPTY for k in ("field", "query", "site", "page_url", "opened_at")},
        "certainty": CERTAINTY.get(item["badge"], "미확인"), "badge": item["badge"],
        "alternatives": [{k: o[k] for k in ("id", "name", "gloss", "opened", "reason")} for o in others if o["slot"] == item["slot"]],
        "needs": [{"id": x["needs_candidate_id"], "name": x["name"], "why": x["why"]} for x in item["needs"]],
        **dict.fromkeys(NOT_ASKED, EMPTY),
    }


def _reason(item: dict) -> dict:
    """사람이 고친 글이 먼저다. reason_by: person · ai, 적힌 이유가 없으면 None."""
    if item["my_reason"]:
        return {"reason": item["my_reason"], "reason_by": "person"}
    if not item["selected"]:  # 사람이 고른 것에 남아 있는 까닭은 고르지 않은 쪽의 말이라 이유로 쓰지 않는다
        return {"reason": BY_PERSON, "reason_by": None}
    said = item.get("reason")
    return {"reason": said or EMPTY, "reason_by": "ai" if said and said != MARK else None}


def _left(item: dict) -> str:
    """고르지 않은 까닭. 조사는 골랐는데 사람이 뺀 것에는 고른 이유가 남아 있어 그대로 옮기면 뜻이 뒤집힌다."""
    return "조사는 골랐지만 사람이 고르지 않음" if item["selected"] else left_out.why(item)


def clean(value):
    """줄바꿈을 펴서 남이 쓴 글이 칸이나 제목을 흉내 내지 못하게 하고, 지운 원문은 EMPTY 로 바꾼다."""
    if isinstance(value, str):
        text = " ".join(value.split())
        return EMPTY if text in ("", MARK) else text.replace(MARK, "(지운 글)")
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    return [clean(v) for v in value] if isinstance(value, list) else value
