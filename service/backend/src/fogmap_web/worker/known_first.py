"""조사에 앞서 모델이 아는 것으로 항목 초안을 만드는 단계 (결정 063). research_loop 이 부른다."""
from ..db import Db
from ..integrations.engine_recipe import Recipe
from ..modules.m03_scope import known, slots
from ..modules.m03_scope import service as scope_service
from ..modules.m06_ledger import ingest
from . import claim, compare_list

queue = known.queue


def step(db: Db, case: dict, scope: dict, inputs: dict, recipe: Recipe) -> claim.Step | None:
    """첫 범위안에서 먼저 할 일. 없으면 None 이고 조사가 이어진다."""
    if scope["base_scope_id"]:
        return None
    n = case["case_id"]
    if known.needs_draft(db, n):
        names = {s["slot_id"]: s["slot_name"] for s in slots.shown(db, n)}
        places = [{**i, "slot_name": slots.told(i["slot_id"], names.get(i["slot_id"], ""))} for i in scope_service.items(db, scope["scope_id"]) if i["included"]]
        return (lambda: known.make(recipe, inputs, places, bool(case["irreversible"]))), lambda d, made: known.save(d, scope, made)
    if known.mode_of(db, n) == "none" and not db.scalar(
            "SELECT COUNT(*) FROM research_event WHERE case_id = %s AND event_kind = 'compare'", n):
        # 조사 없이에서는 비교 목록도 묻지 않는다. 견줄 우리 쪽 목록이 없다
        nothing = {"kind": "compare", "alias": compare_list.ALIAS, "names": [], "reason": "비교 목록 없음 - 조사 없이로 고름"}
        return (lambda: [nothing]), lambda d, events: ingest.take(d, case, scope["scope_id"], events)
    return None
