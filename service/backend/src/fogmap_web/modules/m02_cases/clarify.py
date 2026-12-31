"""짐작 채우기와 되묻기 (M02, FR-012·013·021). 한 차례 5개까지, 추천 답은 꼭, 사실은 묻지 않는다.

나눠 묻는 작은 모델에는 질문을 짓게 하지 않는다. 써 둔 쉬운 질문과 보기(integrations/recipe_small.toml 의 split.cards)에서 칸과 번호만 고르게 한다.
"""
import logging
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from ...api.errors import Conflict, NotFound
from ...db import Db, now
from ...integrations import llm
from ...integrations import engine_home, engine_recipe
from ...integrations.engine_recipe import Card, Recipe
from . import irreversible

Field = Literal["situation", "want", "outcome", "who_where", "scope_when", "have", "cannot"]
FIELDS: tuple[str, ...] = ("situation", "want", "outcome", "who_where", "scope_when", "have", "cannot")
MAX_TEXT = 1000
UNKNOWN = "아직 모름"
EASY_MOST = 3  # 써 둔 질문에서 고를 때 한 번에 묻는 수
log = logging.getLogger(__name__)

# 언어 모델이 놓쳐도 묻지 않게 하는 규칙. 찾아보면 나오는 것들
FACT = re.compile(r"무료|유료|가격|요금|얼마(?:인|예|에|나|죠|입)|라이선스|지원(?:하|되)|제공(?:하|되)|공개(?:돼|되어|된)|"
                  r"존재하|출시|버전이|최신|사용법|차이가 뭐|무엇인지 아|뜻이 (?:뭐|무엇)")


class Guess(BaseModel):
    field: Field
    value: str


class Question(BaseModel):
    field: Field | None
    question: str
    suggested_answer: str
    asks_fact: bool
    changes_scope: bool
    hard_to_guess: bool


class Reply(BaseModel):
    guesses: list[Guess]
    questions: list[Question]
    irreversible_because: str = ""  # 구상에서 옮긴 말. 빠져도 답을 버리지 않는다. 버리면 true 도 함께 사라진다
    irreversible: bool


class Guesses(BaseModel):
    guesses: list[Guess]


class Asks(BaseModel):
    questions: list[Question]
    irreversible_because: str = ""
    irreversible: bool


class Chosen(BaseModel):
    field: str
    no: int


class Easy(BaseModel):
    guesses: list[Chosen]
    ask: list[str]
    irreversible_because: str = ""
    irreversible: bool


@dataclass(frozen=True)
class Plan:
    inputs: dict[str, tuple[str, str]]  # 칸 → (값, 출처)
    questions: list[tuple[str, str]]  # (물음, 추천 답)
    because: str | None  # 되돌릴 수 없는 일로 본 구상의 말. 없으면 None

    @property
    def irreversible(self) -> bool:
        return self.because is not None


def is_fact(question: str) -> bool:
    return bool(FACT.search(question))


def plan(given: dict[str, str], recipe: Recipe, examples: list[dict] = ()) -> Plan:
    """언어 모델을 부른다. DB 트랜잭션 밖에서 부를 것."""
    if recipe.split and recipe.split.clarify_pick and llm.provider(recipe.models).splits("idea_plan"):
        return _easy(given, recipe, list(examples))
    got = _said(given, recipe, list(examples))
    guesses = {g.field: g.value.strip()[:MAX_TEXT] for g in got.guesses if g.value.strip()}
    questions: list[tuple[str, str]] = []
    for q in got.questions:
        text, answer = q.question.strip()[:MAX_TEXT], q.suggested_answer.strip()[:MAX_TEXT]
        if q.asks_fact or is_fact(text) or not (q.changes_scope and q.hard_to_guess) or not text or not answer:
            continue
        if q.field:
            if q.field in given:
                continue  # 이미 말한 것을 되묻지 않음
            guesses[q.field] = answer  # 추천 답 = 짐작. 답하면 이 칸이 바뀐다
        questions.append((text, answer))
    filled = {f: (given[f], "human") if f in given else (guesses.get(f) or UNKNOWN, "guess") for f in FIELDS}
    return Plan(filled, questions[:recipe.max_questions], irreversible.judge(given, got.irreversible, got.irreversible_because))


def _easy(given: dict[str, str], recipe: Recipe, examples: list[dict]) -> Plan:
    """모델은 칸 이름과 번호만 낸다. 사람에게 보이는 글은 모두 써 둔 것이다. 없는 칸과 번호는 버린다."""
    cards = {c.field: c for c in recipe.split.cards if c.field not in given}
    shown = [{"field": c.field, "question": c.question, "choices": [{"no": n, "answer": a} for n, a in enumerate((UNKNOWN, *c.choices))]}
             for c in cards.values()]
    try:
        got = llm.provider(recipe.models).ask("idea_plan", recipe.split.clarify_pick + irreversible.MEANING, {"inputs": given, "cards": shown, "examples": examples}, Easy).data
    except llm.WrongShape:  # 짐작 없이, 써 둔 차례대로 묻는다
        got = Easy(guesses=[], ask=list(cards), irreversible=False)
    guesses = {g.field: cards[g.field].choices[g.no - 1] for g in got.guesses if g.field in cards and 1 <= g.no <= len(cards[g.field].choices)}
    ask = [f for f in dict.fromkeys(got.ask) if f in cards][:min(EASY_MOST, recipe.max_questions)]
    filled = {f: (given[f], "human") if f in given else (guesses.get(f, UNKNOWN), "guess") for f in FIELDS}
    return Plan(filled, [(cards[f].question, guesses.get(f, UNKNOWN)) for f in ask],
                irreversible.judge(given, got.irreversible, got.irreversible_because))


def _said(given: dict[str, str], recipe: Recipe, examples: list[dict]) -> Reply:
    """나눠 물을 때는 짐작을 먼저 받고, 그것을 보여 주며 되물을 것을 받는다. 한쪽의 모양이 틀려도 다른 쪽은 쓴다."""
    model = llm.provider(recipe.models)
    if not (recipe.split and model.splits("idea_plan")):
        return model.ask("idea_plan", recipe.prompts.clarify + irreversible.MEANING, {"inputs": given, "examples": examples}, Reply).data
    blank, guesses, asks = [f for f in FIELDS if f not in given], [], Asks(questions=[], irreversible=False)
    try:
        if blank:
            guesses = model.ask("idea_plan", recipe.split.clarify_guess, {"inputs": given, "blank": blank, "examples": examples}, Guesses).data.guesses
    except llm.WrongShape:
        pass  # 짐작하지 못한 칸은 "아직 모름"이 된다
    try:
        asks = model.ask("idea_plan", recipe.split.clarify_ask + irreversible.MEANING, {"inputs": given, "guesses": {g.field: g.value for g in guesses}}, Asks).data
    except llm.WrongShape:
        pass
    return Reply(guesses=guesses, questions=asks.questions, irreversible=asks.irreversible, irreversible_because=asks.irreversible_because)


def save(db: Db, case_id: int, questions: list[tuple[str, str]]) -> None:
    for seq, (question, answer) in enumerate(questions, 1):
        db.insert("clarify_question", question_id=db.next_id("clarify_question"), case_id=case_id, round_no=1, seq=seq,
                  question=question, suggested_answer=answer, is_fact_like=False, asked_at=now())


def left(db: Db, case_id: int) -> list[dict]:
    """choices: 고를 수 있는 답. 모델이 지은 질문에는 없다(빈 목록)."""
    rows = db.all("SELECT question_id, question, suggested_answer FROM clarify_question "
                  "WHERE case_id = %s AND answered_at IS NULL ORDER BY round_no, seq", case_id)
    cards = _cards(db, case_id) if rows else {}
    return [{**r, "choices": [*cards[r["question"]].choices, UNKNOWN] if r["question"] in cards else []} for r in rows]


def _cards(db: Db, case_id: int) -> dict[str, Card]:
    """질문 글 → 써 둔 질문. 조사 건이 시작할 때의 엔진 판의 것이다. 그 판의 파일이 없으면 보기 없이 보인다."""
    version = db.scalar("SELECT engine_version_id FROM research_case WHERE case_id = %s", case_id)
    try:
        split = engine_recipe.of(db, version).split
    except (engine_home.NoEngineFiles, engine_recipe.BadRecipe) as e:
        log.warning("되묻기의 보기를 읽지 못함: %s", type(e).__name__)
        return {}
    return {c.question: c for c in split.cards} if split else {}


def answers(db: Db, case_id: int) -> list[dict]:
    return db.all("SELECT question, user_answer AS answer FROM clarify_question "
                  "WHERE case_id = %s AND answered_at IS NOT NULL ORDER BY round_no, seq", case_id)


def answer(db: Db, case_id: int, question_id: int, text: str | None) -> str:
    """text 가 None 이면 추천 답을 받아들인 것. 그 질문의 칸이 아직 짐작이면 답으로 바꾼다. 적은 답을 돌려준다.
    써 둔 질문은 칸을 안다. 모델이 지은 질문은 짐작이 그 추천 답이던 칸으로 본다."""
    q = db.one("SELECT * FROM clarify_question WHERE question_id = %s AND case_id = %s", question_id, case_id, lock=True)
    if q is None:
        raise NotFound()
    if q["answered_at"] is not None:
        raise Conflict("이미 답한 질문입니다.")
    said = text if text is not None else q["suggested_answer"]
    db.run("UPDATE clarify_question SET user_answer = %s, accepted = %s, answered_at = %s WHERE question_id = %s",
           said, text is None, now(), question_id)
    card = _cards(db, case_id).get(q["question"])
    field = card.field if card else db.scalar("SELECT field FROM case_input WHERE case_id = %s AND source = 'guess' AND value = %s "
                                              "ORDER BY field LIMIT 1", case_id, q["suggested_answer"])
    if field:
        db.run("UPDATE case_input SET value = %s, source = 'clarify' WHERE case_id = %s AND field = %s AND source = 'guess'",
               said, case_id, field)
    return said
