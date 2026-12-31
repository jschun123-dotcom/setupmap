"""추가 조사와 더 가져오기 (I-40, FR-051·052)"""
from ..db import Db, read
from ..integrations import engine_recipe
from ..modules.m02_cases import level
from ..modules.m04_collect import fetch_more
from ..modules.m06_ledger import ingest
from . import claim, research_loop

IDLE_SECONDS = 5  # 할 일이 없을 때 쉬는 시간


def run_once() -> bool:
    """한 일이 있으면 참. 참이면 쉬지 않고 바로 다시 부른다."""
    # 앞 범위안과 같은 곳은 research_loop 이 건너뛰므로 더한 곳만 모은다
    return _fetch_more() or claim.work("extra_researching", research_loop.plan)


def _fetch_more() -> bool:
    with read() as db:
        jobs = fetch_more.waiting(db)
    return any(claim.attempt(("more", j["event_id"]), "SELECT candidate_id FROM candidate WHERE candidate_id = %s",
                             j["candidate_id"], lambda db, j=j: _still(db, j["event_id"]), _plan) for j in jobs)


def _still(db: Db, event_id: int) -> tuple | None:
    return next(((job,) for job in fetch_more.waiting(db, event_id)), None)


def _plan(db: Db, job: dict) -> claim.Step:
    """그 후보 하나만 다시 열고, 열렸으면 판정한다. 둘을 함께 적어야 서가에 반쯤 바뀐 것이 보이지 않는다."""
    research_loop.use_interval(db)
    n = job["candidate_id"]
    case = db.one("SELECT * FROM research_case WHERE case_id = %s", job["case_id"])
    inputs, url = research_loop.inputs_of(db, job["case_id"]), fetch_more.address(db, n)
    who = db.one("SELECT c.candidate_id, c.cand_name AS name, c.slot_id, t.slot_name FROM candidate c "
                 "JOIN taxonomy_slot t ON t.slot_id = c.slot_id WHERE c.candidate_id = %s", n)

    recipe = level.tuned(engine_recipe.of(db, case["engine_version_id"]), level.of_case(db, job["case_id"]))
    why, share = research_loop.over_limit(db, job["case_id"]), research_loop.read_share(db, job["case_id"], 1, recipe.read_tokens)

    def gather() -> list[dict]:
        if why:
            return [{"kind": "blocked", "blocked_kind": "blocked_rate", "candidate_id": n, "site": "열지 않음", "reason": why}]
        events = research_loop.read_one(n, url)
        if events[0]["kind"] == "open":
            events += research_loop.judge(recipe, [{**who, "line": events[0]["line"], "page_url": url}], inputs, share)
        return events

    return research_loop.metered(job["case_id"], gather, lambda d, events: ingest.take(d, case, job["scope_id"], events))
