"""진행 방법론 추천과 도입 템플릿 (M09, FR-023). 칸마다 지시문·기록 칸·검사·측정 네 벌이 모두 있어야 한다."""
from pydantic import BaseModel

from ...db import Db, now
from ...integrations import llm
from ..m03_scope import slots
from . import method_fit
from .method_catalog import CONDITIONS
from .method_fit import ALL

METHOD_SLOTS = (slots.WAYS, slots.OLD_WAYS)  # 둘째는 자리를 나누기 전의 조사에만
FOUR = ("instruction", "record_field", "check_rule", "measure")

_VALUES = "; ".join(f"{k}({label}) = " + ", ".join(f"{v}({t})" for v, t in values.items()) for k, (label, values) in ALL.items())

_SIX = ", ".join(CONDITIONS)
INSTRUCTION = f"""너는 만들고 싶은 것(inputs)에 맞는 진행 방법론을 골라 바로 따라 할 틀로 내주는 사람이다. methods 는 조사에서 찾은 방법론이다.
- method_name: 하나만. methods 가운데 맞는 것이 있으면 그것을 고른다. 책, 안내서, 표준은 방법론이 아니므로 고르지 않는다. 혼자 하는 작은 일에 무거운 방법을 권하지 않는다.
- spec_weight: 명세와 설계를 얼마나 무겁게 할지와 까닭 한 줄. verify_weight: 검증을 얼마나 무겁게 할지와 까닭 한 줄. 둘은 따로 정한다.
- cells: 처음부터 끝까지 네다섯 칸. 칸마다 cell_name, instruction(할 일), record_field(적을 것), check_rule(다 됐는지 보는 법), measure(잴 것).
- conditions: inputs 에서 짐작한 이 사람의 조건. 값은 다음에서만 고른다: {_VALUES}.
- found: methods 마다 맞는 조건(fits=true)과 안 맞는 조건(fits=false)을 합쳐 네 개까지. condition 은 {_SIX} 가운데 하나, value 는 위의 값, why 는 까닭 한 문장."""


class Cell(BaseModel):
    cell_name: str
    instruction: str
    record_field: str
    check_rule: str
    measure: str


class Reply(BaseModel):
    method_name: str
    spec_weight: str
    verify_weight: str
    cells: list[Cell]
    conditions: method_fit.Conditions
    found: list[method_fit.FoundFit]


def material(db: Db, case_id: int) -> list[dict]:
    return db.all("SELECT c.candidate_id, c.cand_name AS name, e.reason FROM candidate c JOIN research_event e ON e.candidate_id = c.candidate_id "
                  "WHERE c.case_id = %s AND c.slot_id IN (%s, %s) AND e.event_kind IN ('select','not_select') ORDER BY e.event_id",
                  case_id, *METHOD_SLOTS)


def make(inputs: dict, methods: list[dict]) -> dict | None:
    """DB 트랜잭션 밖에서 부른다. 네 벌이 다 차지 않은 칸은 버리고, 남는 칸이 없으면 None."""
    got = llm.provider().ask("method_template", INSTRUCTION, {"inputs": inputs, "methods": methods}, Reply).data
    head = {"method_name": got.method_name.strip()[:200], "spec_weight": got.spec_weight.strip()[:100],
            "verify_weight": got.verify_weight.strip()[:100]}
    cells = [{"cell_name": c.cell_name.strip()[:200], **{k: getattr(c, k).strip()[:1000] for k in FOUR}} for c in got.cells]
    cells = [c for c in cells if all(c.values())]
    fit = {"conditions": got.conditions.model_dump(), "found": method_fit.clean(got.found, {m["candidate_id"] for m in methods})}
    return {**head, "cells": cells, "fit": fit} if all(head.values()) and cells else None


def save(db: Db, case_id: int, made: dict | None) -> None:
    if made is None:
        return
    template_id = db.next_id("method_template")
    db.insert("method_template", template_id=template_id, case_id=case_id, created_at=now(),
              **{k: v for k, v in made.items() if k not in ("cells", "fit")})
    method_fit.save_guess(db, case_id, **made["fit"])
    for n, cell in enumerate(made["cells"], 1):
        db.insert("method_template_cell", template_id=template_id, cell_no=n, **cell)


def latest(db: Db, case_id: int) -> dict | None:
    head = db.one("SELECT template_id, method_name, spec_weight, verify_weight FROM method_template WHERE case_id = %s "
                  "ORDER BY template_id DESC LIMIT 1", case_id)
    if head is None:
        return None
    cells = db.all("SELECT cell_name, instruction, record_field, check_rule, measure FROM method_template_cell "
                   "WHERE template_id = %s ORDER BY cell_no", head.pop("template_id"))
    return {**head, "cells": cells}
