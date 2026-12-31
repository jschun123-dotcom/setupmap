"""에이전트 입구 (M02, FR-080~085). REST 와 MCP 가 함께 부르고, 웹과 같은 함수와 같은 게이트를 쓴다.

의뢰의 주인은 언제나 토큰의 계정이다. 남의 의뢰와 없는 의뢰는 똑같이 NotFound 다.
"""
from typing import Literal

from ...api.errors import Conflict
from ...db import Db, now, read, tx
from ..m03_scope import known
from ..m03_scope import service as scope
from ..m03_scope import slots
from ..m06_ledger import interventions
from ..m07_proof import service as proof
from ..m08_shelf import read as shelf
from ..m10_setups import handoff
from . import example, left_out, level, project_type, service, state

Channel = Literal["api", "mcp"]
STATUS_TEXT = {
    "awaiting_operator": "운영자 승인 대기", "scope_pending": "범위안 확인 대기", "researching": "조사 중", "shelf": "조사 완료",
    "extra_scope_pending": "바뀐 범위안 확인 대기", "extra_researching": "추가 조사 중", "selected": "선택 확정",
    "setup": "셋업 구성", "aborted": "중단"}
DONE = ("shelf", "selected", "setup")
PATH = ("field", "query", "site", "page_url")  # 넘기는 항목마다 모두 있어야 한다


def start(user_id: int, token_id: int, idea: dict[str, str | None], examples: list[str] = (), wanted_level: level.Level | None = None,
          wanted_types: list[str] | None = None) -> dict:
    with read() as db:
        label = db.scalar("SELECT label FROM agent_token WHERE token_id = %s", token_id)
    case_id = service.create(user_id, idea, channel="agent", agent_client_label=label or "이름 없는 에이전트", examples=examples, wanted_level=wanted_level,
                             wanted_types=wanted_types)
    with read() as db:
        return {"job_id": case_id, **_status(db, service.mine(db, case_id, user_id)),
                "scope": scope.view(db, scope.current(db, case_id)), "examples": example.of_case(db, case_id),
                "level": wanted_level, "level_text": level.TEXT[wanted_level] if wanted_level else level.NOT_CHOSEN}


def confirm(user_id: int, case_id: int, skip_reason: str | None, types: list[str] | None = None) -> dict:
    """까닭이 없으면 확인으로, 있으면(빈칸만 있어도) 확인 생략으로 본다. 운영자 승인 대기가 언제나 먼저다.
    types: 고친 종류. None 이면 그대로 둔다. 확인을 생략하면 사람이 보지 않은 것이라 짐작으로 적는다. 거절되면(모두 되돌린다) 종류도 바뀌지 않는다.
    종류가 바뀌면 그 종류에서만 찾는 자리를 더하거나 빼고 바로 시작한다(Q128). 다시 묻지 않는 대신, 처음 준 범위안의 project_types.more 로 미리 알린다."""
    skipping = skip_reason is not None
    with tx() as db:
        case = service.mine(db, case_id, user_id, lock=True)
        if case["status"] != "scope_pending":
            raise Conflict("확인을 기다리는 범위안이 없습니다.")
        state.check_operator(db, case_id, user_id)
        plan = scope.current(db, case_id, lock=True)
        if types is not None:
            project_type.choose(db, case_id, types, "guess" if skipping else "human")
            scope.follow_kinds(db, plan, late=True)
        scope.fix(db, plan, "system_skip" if skipping else "agent", user_id=user_id,
                  skip_reason=skip_reason)
        interventions.record(db, case_id, "scope_skip" if skipping else "scope_confirm",
                             reason=skip_reason.strip()[:1000] if skipping else None)
        state.move(db, case_id, "researching", user_id)
    return {"job_id": case_id, "status": "researching", "status_text": STATUS_TEXT["researching"]}


def progress(db: Db, user_id: int, case_id: int) -> dict:
    now_at = _status(db, service.mine(db, case_id, user_id))
    used = db.one("SELECT search_count, opened_pages, tokens_used FROM v_case_usage WHERE case_id = %s", case_id) or {}
    return {"job_id": case_id, "stage": now_at["status"], "status_text": now_at["status_text"],
            "usage": {"searches": int(used.get("search_count") or 0), "pages": int(used.get("opened_pages") or 0),
                      "tokens": int(used.get("tokens_used") or 0)}}


def result(db: Db, user_id: int, case_id: int, channel: Channel, token_id: int | None) -> dict:
    """고른 항목과 고른 이유, 출처 경로. 하나라도 빠진 항목은 items 에 내지 않고, 넘기지 않은 까닭과 함께 not_handed 에 둔다. 넘긴 사실을 부를 때마다 남긴다."""
    case = service.mine(db, case_id, user_id)
    bundle = shelf.latest_bundle(db, case_id)
    if case["status"] not in DONE or bundle is None:
        raise Conflict("아직 끝나지 않은 조사입니다.")
    items, handed, every, late = [], set(), shelf.items(db, case_id), slots.late(db, case_id)
    for i in every:
        if i["selected"] and i["has_evidence"] and i.get("reason"):
            path = {k: v for k, v in shelf.trace(db, i["candidate_id"]).items() if k in PATH}
            path["field"] = slots.noted(path["field"], late)
            if all(path.get(k) for k in PATH):
                items.append({"name": i["name"], "reason": i["reason"], "source_path": path, "used_by": i["used_by"]})
                handed.add(i["candidate_id"])
    _delivered(db, case_id, bundle["bundle_id"], channel, token_id)
    return {"job_id": case_id, "bundle_version": bundle["version_no"], "items": items,
            "missed": proof.proof(db, case_id).get("missed"),
            "not_handed": left_out.items(db, case_id, every, handed),
            "model_known": {"label": known.LABEL, "items": [{**k, "slot": slots.noted(k["slot"], late)} for k in known.unchecked(db, case_id)]}}


def design_files(db: Db, user_id: int, case_id: int, channel: Channel, token_id: int | None) -> dict[str, str]:
    """설계로 이어 갈 파일 넷. 웹에서 받는 것과 같은 함수다. 고른 것이 나가므로 결과처럼 넘긴 사실을 남긴다."""
    made = handoff.files(db, service.mine(db, case_id, user_id))
    _delivered(db, case_id, shelf.latest_bundle(db, case_id)["bundle_id"], channel, token_id)
    return made


def _delivered(db: Db, case_id: int, bundle_id: int, channel: Channel, token_id: int | None) -> None:
    db.insert("result_delivery", delivery_id=db.next_id("result_delivery"), case_id=case_id, bundle_id=bundle_id,
              channel=channel, token_id=token_id, delivered_at=now())


def _status(db: Db, case: dict) -> dict:
    waiting = db.scalar("SELECT COUNT(*) FROM approval_request WHERE case_id = %s AND status = 'pending'", case["case_id"])
    status = "awaiting_operator" if waiting else case["status"]
    return {"status": status, "status_text": STATUS_TEXT[status]}
