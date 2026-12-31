"""조사 건 만들기와 보기 (M02, FR-010~022·083). 범위안 모듈·승인·개입 기록을 차례로 부르는 조율자다.

언어 모델은 느려서 트랜잭션 밖에서 부르고, 받은 뒤 조사 건을 잠가 그 사이 바뀐 것이 없는지 다시 본다.
"""
from collections.abc import Callable

from ...api.errors import ApiError, Conflict, Invalid, NotFound
from ...db import Db, now, read, tx
from ...integrations import engine_recipe, llm
from ..m01_accounts import guest
from ..m03_scope import draft as scope_draft
from ..m03_scope import service as scope
from ..m03_scope import field_places, known, places, skip, slots
from ..m06_ledger import interventions, usage
from ..m16_approvals import service as approvals
from . import clarify, example, irreversible, level, project_type, state, summary

MAIN = ("want", "situation", "outcome")
PRACTICE = "[연습용] "  # 가짜 응답으로 만든 조사 건의 이름 앞에 붙는다


class NoEngine(ApiError):
    status, code, message = 503, "no_engine", "조사 엔진 판이 준비되지 않았습니다. 운영자에게 알려 주세요."


def create(owner_user_id: int, idea: dict[str, str | None], *, channel: str = "web",
           agent_client_label: str | None = None, org_id: int | None = None, only_slot: int | None = None,
           link: Callable[[Db, int], None] | None = None, research_mode: known.Mode | None = None,
           examples: list[str] = (), wanted_level: level.Level | None = None, wanted_types: list[str] | None = None) -> int:
    """only_slot: 이 자리만 조사(조직 서가의 빈 곳 의뢰). 되묻지 않고 바로 범위안으로 간다.
    link: 조사 건과 같은 트랜잭션에서 함께 적을 것. 예외를 내면 조사 건도 생기지 않는다.
    research_mode: 비면 처음 값(known.DEFAULT). 자리 하나만 맡긴 건은 그 자리를 채우려는 것이라 언제나 전부 조사.
    examples: "이런 것처럼" 하고 준 주소들.
    wanted_level: 비면 화면에서 온 것은 level.DEFAULT 로 짐작하고, 에이전트와 자리 하나만 맡긴 건은 정하지 않은 채로 둔다.
    wanted_types: 사람이 고른 종류. None 이면 글에서 짐작하고, 빈 목록이면 열에 없다는 뜻이라 비워 둔다."""
    given = {f: idea[f].strip() for f in clarify.FIELDS if (idea.get(f) or "").strip()}
    if not any(f in given for f in MAIN):
        raise Invalid({f"body.{f}": "missing" for f in MAIN}, "세 줄 가운데 하나는 적어 주세요.")
    first, seen = None, []
    with read() as db:
        engine, recipe = _engine(db)
        types = project_type.guessed(given) if wanted_types is None else wanted_types
        wanted = slots.to_draft(db, kinds=types) if examples else []
    chosen = {"level": wanted_level, "source": "human"} if wanted_level else \
        {"level": level.DEFAULT, "source": "guess"} if channel == "web" and not only_slot else None
    recipe = level.tuned(recipe, chosen)
    guest.take(owner_user_id, "research")
    with llm.meter() as used:
        if examples:
            seen = example.look(list(examples), wanted)
        plan = clarify.plan(given, recipe, example.facts(seen))
        # 에이전트와 빈 자리 하나만 맡긴 건에는 되묻지 않는다. 추천 답이 짐작으로 남는다
        questions = [] if only_slot or channel == "agent" else plan.questions
        if not questions:
            first = _draft(recipe, owner_user_id, {f: v for f, (v, _) in plan.inputs.items()}, [], only_slot, example.facts(seen), None, types)
    practice = PRACTICE if llm.provider().practice else ""
    with tx() as db:
        case_id = db.next_id("research_case")
        db.insert("research_case", case_id=case_id, channel=channel, owner_user_id=owner_user_id,
                  agent_client_label=agent_client_label, org_id=org_id,
                  idea_text=practice + "\n".join(given[f] for f in MAIN if f in given), status="scope_pending",
                  irreversible=plan.irreversible, engine_version_id=engine, created_at=now())
        for field, (value, source) in plan.inputs.items():
            db.insert("case_input", case_id=case_id, field=field, value=value, source=source)
        known.choose(db, case_id, "all" if only_slot else research_mode)
        if chosen:
            level.choose(db, case_id, **chosen)
        project_type.choose(db, case_id, types, "guess" if wanted_types is None else "human")
        example.save(db, case_id, seen)
        clarify.save(db, case_id, questions)
        usage.add(db, case_id, used)
        if link:
            link(db, case_id)
        if plan.irreversible:
            approvals.request(db, "research_case", case_id, owner_user_id, because=plan.because)
        if first:
            _start_scope(db, case_id, first, channel)
    return case_id


def mine(db: Db, case_id: int, user_id: int, lock: bool = False) -> dict:
    """내 조사 건. 없거나 남의 것이면 같은 404."""
    case = db.one("SELECT * FROM research_case WHERE case_id = %s", case_id, lock=lock)
    if case is None or case["owner_user_id"] != user_id:
        raise NotFound()
    return case


def detail(db: Db, case: dict) -> dict:
    n = case["case_id"]
    facts = summary.of_case(db, case)
    inputs = {r["field"]: r for r in db.all("SELECT field, value, source FROM case_input WHERE case_id = %s", n)}
    return {
        "case_id": n, "title": summary.title(case["idea_text"]), "status": case["status"],
        "awaiting_operator": facts["awaiting_operator"],
        "irreversible_because": approvals.because(db, "research_case", n) if facts["awaiting_operator"] else None,
        "blocked_gates": facts["blocked_gates"], "research_mode": known.mode_of(db, n), "level": level.of_case(db, n),
        "inputs": [inputs[f] for f in clarify.FIELDS if f in inputs], "clarify": clarify.left(db, n),
        "examples": example.of_case(db, n), "rail": facts["rail"], "setup_id": facts["setup_id"],
        "progress": {"collected": db.scalar("SELECT collected FROM v_prisma_counts WHERE case_id = %s", n) or 0,
                     "unseen": facts["rail"]["research"]["unseen"]},
        "engine_version": db.scalar("SELECT version_label FROM engine_version WHERE engine_version_id = %s",
                                    case["engine_version_id"]),
        "usage": {k: v for k, v in usage.of_case(db, n).items() if k != "by_task"},
    }


def set_input(case_id: int, user_id: int, field: str, value: str) -> dict:
    """짐작을 고친다. 아직 사람이 고치지 않은 초안은 새 값으로 다시 만든다."""
    with tx() as db:
        _open_for_input(db, case_id, user_id)
        done = db.run("UPDATE case_input SET value = %s, source = 'human' WHERE case_id = %s AND field = %s",
                      value, case_id, field)
        if not done:
            db.insert("case_input", case_id=case_id, field=field, value=value, source="human")
        _guard_irreversible(db, case_id, user_id, {field: value})
        plan = scope.current(db, case_id)
        again = plan is not None and not scope.edited(db, plan["scope_id"])
        if again:
            guest.use(db, user_id, "rework")
    if again:
        _refresh_scope(case_id)
    return {"field": field, "value": value, "source": "human"}


def set_level(case_id: int, user_id: int, wanted: level.Level) -> dict:
    """언제든 바꿀 수 있다. 범위안을 확인하기 전이면 볼 곳을 다시 고르고, 그 뒤에는 찾은 것의 차례만 바뀐다. 확정한 선택은 그대로다."""
    with tx() as db:
        case = mine(db, case_id, user_id, lock=True)
        if case["status"] == "aborted":
            raise Conflict("중단된 조사의 수준은 바꿀 수 없습니다.")
        before = level.of_case(db, case_id)
        level.choose(db, case_id, wanted, "human")
        plan = scope.current(db, case_id) if case["status"] == "scope_pending" and (before or {}).get("level") != wanted else None
        again = plan is not None and not scope.edited(db, plan["scope_id"])
        if again:
            guest.use(db, user_id, "rework")
    if again:
        _refresh_scope(case_id)
    return {"level": wanted, "source": "human"}


def answer(case_id: int, user_id: int, question_id: int, text: str | None) -> dict:
    """되묻기 답. 남은 질문이 없으면 범위안 초안을 만든다."""
    with tx() as db:
        _open_for_input(db, case_id, user_id)
        said = clarify.answer(db, case_id, question_id, text)
        _guard_irreversible(db, case_id, user_id, {"answer": said})
        if not clarify.left(db, case_id):  # 이제 범위안을 만든다. 못 하면 답도 남기지 않아 나중에 다시 할 수 있다
            guest.use(db, user_id, "rework")
    _refresh_scope(case_id)
    with read() as db:
        plan = scope.current(db, case_id)
        return {"clarify": clarify.left(db, case_id), "scope": scope.view(db, plan) if plan else None}


def current_scope(case_id: int, user_id: int) -> dict:
    with read() as db:
        status = mine(db, case_id, user_id)["status"]
        waiting, plan = clarify.left(db, case_id), scope.current(db, case_id)
        empty = plan is None or not scope.items(db, plan["scope_id"])  # 줄이 없는 초안은 모르는 자리를 맡은 옛 판이 만든 것
    if empty and not waiting and status == "scope_pending":  # 답은 받았는데 초안을 만들다 실패한 건을 여기서 잇는다
        guest.take(user_id, "rework")
        _refresh_scope(case_id)
    with read() as db:
        plan = scope.current(db, case_id)
        if plan is None:
            raise NotFound("아직 범위안이 없습니다. 되묻는 질문에 먼저 답해 주세요.")
        return scope.view(db, plan)


def edit_scope(case_id: int, user_id: int, changes: list[dict]) -> dict:
    with tx() as db:
        plan = _scope_to_confirm(db, case_id, user_id)
        scope.edit(db, plan, changes, user_id)
        return scope.view(db, plan)


def set_project_types(case_id: int, user_id: int, types: list[str]) -> dict:
    """종류를 사람이 고침. 권하는 말이 바뀌고, 그 종류에서만 찾는 자리(결정 138)를 더하거나 뺀다. 나머지 항목은 그대로다."""
    with tx() as db:
        plan = _scope_to_confirm(db, case_id, user_id)
        project_type.choose(db, case_id, types, "human")
        scope.follow_kinds(db, plan)
        return scope.view(db, plan)


def approve_scope(case_id: int, user_id: int) -> dict:
    with tx() as db:
        plan = _scope_to_confirm(db, case_id, user_id)
        scope.fix(db, plan, "user", user_id=user_id)
        interventions.record(db, case_id, "scope_confirm")
        state.move(db, case_id, "researching", user_id)
    return {"case_id": case_id, "status": "researching"}


def _scope_to_confirm(db: Db, case_id: int, user_id: int) -> dict:
    """첫 범위안을 고치거나 승인할 수 있는가. 추가 범위안은 볼 곳 추가 쪽에서 다룬다."""
    case = mine(db, case_id, user_id, lock=True)
    if case["status"] != "scope_pending":
        raise Conflict("고정된 범위안은 고칠 수 없습니다. 볼 곳 추가를 써 주세요.")
    state.check_operator(db, case_id, user_id)
    plan = scope.current(db, case_id, lock=True)
    if plan is None:
        raise Conflict("아직 범위안이 없습니다. 되묻는 질문에 먼저 답해 주세요.")
    return plan


def _open_for_input(db: Db, case_id: int, user_id: int) -> None:
    if mine(db, case_id, user_id, lock=True)["status"] != "scope_pending":
        raise Conflict("범위안을 고정한 뒤에는 구상을 고칠 수 없습니다.")


def _guard_irreversible(db: Db, case_id: int, user_id: int, said: dict[str, str]) -> None:
    """나중에 적은 글에 되돌릴 수 없는 일이 들어와도 운영자 승인을 거친다. 이미 승인받은 건은 다시 묻지 않는다."""
    because = irreversible.by_rule(said)
    if because and db.run(
            "UPDATE research_case SET irreversible = TRUE WHERE case_id = %s AND irreversible = FALSE", case_id):
        approvals.request(db, "research_case", case_id, user_id, because=because)


def _engine(db: Db) -> tuple[int, engine_recipe.Recipe]:
    """새 조사가 쓸 판과 그 조사 방법. 되묻기부터 이 판으로 하므로, 그 사이 현행 판이 바뀌어도 시작한 판으로 적는다."""
    engine = db.scalar("SELECT engine_version_id FROM champion WHERE kind = 'engine'")
    if engine is None:
        raise NoEngine()
    return engine, engine_recipe.of(db, engine)


def _draft(recipe: engine_recipe.Recipe, user_id: int, inputs: dict[str, str], answers: list[dict], only_slot: int | None = None,
           examples: list[dict] = (), case_id: int | None = None, kinds: tuple[str, ...] | list[str] = ()) -> scope_draft.Draft:
    """kinds: 아직 조사 건이 없을 때의 종류. 있으면 적힌 것을 쓴다."""
    with read() as db:
        every = slots.to_draft(db, case_id, kinds)
        now_ids = {s["slot_id"] for s in every}
        only = only_slot and slots.home(only_slot, now_ids)  # 자리를 나누기 전에 맡긴 것일 수 있다
        wanted = [s for s in every if only in (None, s["slot_id"])]
        known = [{**p, "slot_id": slots.home(p["slot_id"], now_ids)} for p in places.confirmed(db, user_id, inputs)]
        known = [p for p in known if only in (None, p["slot_id"]) and (p["slot_id"] in now_ids or p["slot_id"] not in slots.FOR_KINDS)]
    return scope_draft.make(recipe, inputs, answers, wanted, known, field_places.matching(inputs, {s["slot_id"] for s in wanted}), examples)


def _asked(db: Db, case_id: int) -> tuple[dict[str, str], list[dict]]:
    rows = db.all("SELECT field, value FROM case_input WHERE case_id = %s ORDER BY field", case_id)
    return {r["field"]: r["value"] for r in rows}, clarify.answers(db, case_id)


def _refresh_scope(case_id: int) -> None:
    """질문에 모두 답했으면 초안을 만들거나 다시 만든다. 사람이 고친 초안은 건드리지 않는다."""
    with read() as db:
        if clarify.left(db, case_id):
            return
        asked, plan = _asked(db, case_id), scope.current(db, case_id)
        case = db.one("SELECT owner_user_id, engine_version_id FROM research_case WHERE case_id = %s", case_id)
        chosen = level.of_case(db, case_id)
        recipe = level.tuned(engine_recipe.of(db, case["engine_version_id"]), chosen)
        seen = example.facts(example.of_case(db, case_id))
        only_slot = db.scalar("SELECT slot_id FROM org_gap_request WHERE case_id = %s", case_id)
        if plan and scope.edited(db, plan["scope_id"]):
            return
    with llm.meter() as used:
        made = _draft(recipe, case["owner_user_id"], *asked, only_slot, seen, case_id)
    with tx() as db:
        usage.add(db, case_id, used)
        if state.lock(db, case_id)["status"] != "scope_pending" or _asked(db, case_id) != asked or level.of_case(db, case_id) != chosen:
            return  # 그 사이 확정했거나 입력이 또 바뀜. 뒤의 요청이 다시 만든다
        plan = scope.current(db, case_id, lock=True)
        if plan is None:
            _start_scope(db, case_id, made)
        elif not scope.edited(db, plan["scope_id"]):
            scope.redraft(db, plan, made)
            scope.follow_kinds(db, plan)  # 초안을 만드는 동안 종류를 고쳤을 수 있다


def _start_scope(db: Db, case_id: int, made: scope_draft.Draft, channel: str = "web") -> None:
    """초안을 넣는다. 확신이 기준값 이상이면 까닭을 적고 확인을 건너뛴다(기준값이 비어 있으면 언제나 확인).
    공개 체험 계정도 언제나 확인한다. 다른 조사가 도는 동안 저절로 시작할 수는 없다.
    에이전트에게는 언제나 범위안을 돌려주고, 건너뛸지는 에이전트가 까닭과 함께 정한다."""
    scope_id = scope.start(db, case_id, made)
    if channel != "agent" and skip.allowed(db, scope_id, made.confidence_reason) \
            and not guest.is_guest(db, state.lock(db, case_id)["owner_user_id"]) \
            and approvals.pending(db, "research_case", case_id) is None:
        scope.fix(db, scope.current(db, case_id), "system_skip", skip_reason=made.confidence_reason)
        interventions.record(db, case_id, "scope_skip", reason=made.confidence_reason)
        state.move(db, case_id, "researching")
