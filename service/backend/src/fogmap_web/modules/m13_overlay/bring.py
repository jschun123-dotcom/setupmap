"""조직 서가의 부품을 내 조사로 가져오기 (M13, FR-072, 유스케이스 7).

그 부품과, 그것을 열어 본 공개 쪽의 주소를 내 조사에 옮겨 적는다. 앞사람이 왜 골랐는지는 그 사람의 구상이 비칠 수 있어 옮기지 않는다.
    서가를 고르는 중인 조사  → 서가에 넣고 고른 것에 담는다
    셋업을 고치는 중인 조사  → 서가에 넣고 셋업의 부품으로 더한다(검사를 통과해야 쓸 수 있음)
확정한 선택과 고정한 셋업은 바꾸지 않으므로 그런 조사는 고를 수 없다.
"""
from typing import Literal

from ...api.errors import Conflict
from ...db import Db
from ...integrations.sources import shut
from ..m02_cases import service as cases
from ..m02_cases import summary
from ..m04_collect import record as candidates
from ..m06_ledger import record
from ..m08_shelf import read as shelf
from ..m08_shelf import selection
from ..m10_setups import compose

REASON = "조직 서가의 부품을 가져옴"
Into = Literal["shelf", "setup"]


def targets(db: Db, user_id: int) -> list[dict]:
    """가져갈 수 있는 내 조사. 최근 것부터."""
    found = [(c, _into(db, c)) for c in db.all("SELECT * FROM research_case WHERE owner_user_id = %s AND status IN ('shelf','setup') "
                                               "ORDER BY created_at DESC, case_id DESC", user_id)]
    return [{"case_id": c["case_id"], "title": summary.title(c["idea_text"]), "into": into} for c, into in found if into]


def _into(db: Db, case: dict) -> Into | None:
    if case["status"] == "shelf":
        return "shelf" if shelf.latest_bundle(db, case["case_id"]) else None
    last = _setup(db, case["case_id"])
    return "setup" if case["status"] == "setup" and last and last["status"] == "draft" else None


def _setup(db: Db, case_id: int) -> dict | None:
    return db.one("SELECT setup_id, status FROM setup_version WHERE case_id = %s ORDER BY version_no DESC LIMIT 1", case_id)


def bring(db: Db, user_id: int, case_id: int, candidate_id: int) -> dict:
    """가져온 자리. 이미 있던 것이면 새로 만들지 않고 고르기만 한다."""
    case = cases.mine(db, case_id, user_id, lock=True)
    into = _into(db, case)
    if into is None:
        raise Conflict("이 조사에는 지금 부품을 넣을 수 없습니다. 서가를 고르는 중이거나 셋업을 고치는 중인 조사를 골라 주세요.")
    part = db.one("SELECT * FROM candidate WHERE candidate_id = %s", candidate_id)
    page = db.one(shelf.EVIDENCE + " AND c.candidate_id = %s ORDER BY e.event_id DESC LIMIT 1", candidate_id)
    if page is None or shut.shut(page["page_url"]):  # 평가에서 막은 곳은 앞 조사가 열어 둔 근거도 쓰지 않는다
        raise Conflict("열어 본 근거가 없는 부품이라 가져올 수 없습니다.")
    scope_id = shelf.latest_bundle(db, case_id)["scope_id"]
    number, fresh = candidates.add(db, case_id, scope_id, part["slot_id"], part["cand_name"], part["item_key"], origin="other_tool",
                                   generality=part["generality"], url=page["page_url"])
    seen = {"site": page["site"], "page_url": page["page_url"], "title_line": page["title_line"]}
    if fresh:  # 이 조사의 검색이 모은 것이 아니라서 collect 가 아니라 reopen 으로 적는다(숫자 증명의 경로 A 에서 빠짐)
        record.event(db, case_id, scope_id, "reopen", candidate_id=number, reason=REASON, **seen)
    mine = next(i for i in shelf.items(db, case_id) if i["candidate_id"] == number)
    if not mine["has_evidence"]:
        record.opened(db, case_id, scope_id, number, **seen)
    if not mine["selected"]:
        record.event(db, case_id, scope_id, "select", candidate_id=number, reason=REASON)
    setup_id = None
    if into == "shelf":
        selection.add(db, case_id, number)
    else:
        setup_id = _setup(db, case_id)["setup_id"]
        part = db.one("SELECT included FROM setup_part WHERE setup_id = %s AND candidate_id = %s", setup_id, number)
        if part is None or not part["included"]:
            compose.edit(db, setup_id, [{"op": "add" if part is None else "include", "candidate_id": number}], user_id)
    return {"case_id": case_id, "into": into, "setup_id": setup_id}
