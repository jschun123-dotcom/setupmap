"""개념 카드 만들기 (M09, FR-055·056). 서가에 나온 개념을 이어지는 글과 확인 문제 하나로 푼다.

언어 모델이 "근거 있음"이라 해도 그대로 믿지 않는다. 옮겨 적은 글이 우리가 연 화면의 제목·한 줄에 실제로 있을 때만
그 열기 사건을 근거로 붙이고, 아니면 미확인으로 남긴다.
"""
from typing import Literal

from pydantic import BaseModel

from ...db import Db
from ...integrations import llm

MAX_CARDS = 6
MIN_QUOTE = 8  # 이보다 짧으면 우연히 맞을 수 있어 근거로 치지 않는다
Level = Literal["first", "heard", "used"]  # 처음 봄 · 들어 봄 · 써 봄
SPLIT = "|"  # quiz.choices 한 칸에 선택지를 담는 구분

INSTRUCTION = f"""너는 처음 배우는 사람에게 개념을 풀어 주는 선생이다. candidates 는 만들고 싶은 것(inputs)을 위해 찾은 것들이다.
이것들을 이해하는 데 꼭 필요한 개념을 {MAX_CARDS}개까지 고른다. have 에 있는 개념은 다시 만들지 않는다.
- title: 개념 이름. used_in: 이 개념이 쓰인 후보의 candidate_id.
- paragraphs: 공부 책처럼 이어지는 짧은 글 세 문단. 문단마다 level 을 하나씩, 이 차례로 적는다.
  first: 처음 보는 사람에게 개념이 무엇인지. 확인 문제의 답이 이 문단 안에 있어야 한다.
  heard: 이름은 아는 사람에게 이 일(inputs)에서 어디에 어떻게 쓰이는지. used: 써 본 사람에게 이 일에서 고르거나 쓸 때 따질 것과 틀리기 쉬운 것.
  앞 문단을 건너뛴 사람도 읽을 수 있게 "앞에서 말한" 같은 말은 쓰지 않는다.
  candidates 의 line 에 근거가 있으면 source_id 에 그 candidate_id, quote 에 line 에서 그대로 옮긴 글을 적는다. 없으면 둘 다 null.
- question: 첫 문단을 읽으면 풀 수 있는 문제 하나. choices: 서로 다른 짧은 선택지 셋. answer: 그 가운데 맞는 것 그대로."""


# 나눠 물을 때(작은 모델): 개념 이름부터 받고, 카드는 하나씩 만들게 한다
LIST_INSTRUCTION = f"""candidates 는 만들고 싶은 것(inputs)을 위해 찾은 것들이다. 이것들을 이해하는 데 꼭 필요한 개념을 {MAX_CARDS}개까지 고른다.
have 에 있는 개념은 다시 고르지 않는다. title 은 개념 이름, used_in 은 이 개념이 쓰인 후보의 candidate_id 다."""
CARD_INSTRUCTION = """너는 처음 배우는 사람에게 개념을 풀어 주는 선생이다. title 의 개념 하나를 만들고 싶은 것(inputs)에 맞춰 설명한다.
- first: 처음 보는 사람에게 이 개념이 무엇인지 서너 문장. heard: 이름은 아는 사람에게 이 일에서 어디에 어떻게 쓰이는지.
  used: 써 본 사람에게 고르거나 쓸 때 따질 것과 틀리기 쉬운 것. 셋은 따로 읽힌다. "앞에서 말한" 같은 말은 쓰지 않는다.
- 문단마다 candidates 의 line 에 근거가 있으면 source_id 에 그 candidate_id, quote 에 line 에서 그대로 옮긴 글. 없으면 둘 다 null.
- question: first 를 읽으면 풀 수 있는 문제 하나. answer: 맞는 답(짧게). wrong: 틀린 답 둘(짧게, answer 와 다르게)."""
LINE_IN_LIST, SHOWN_PER_CARD = 120, 6


class Paragraph(BaseModel):
    level: Level
    body: str
    source_id: int | None
    quote: str | None


class Card(BaseModel):
    title: str
    used_in: list[int]
    paragraphs: list[Paragraph]
    question: str
    choices: list[str]
    answer: str


class Reply(BaseModel):
    concepts: list[Card]


class Topic(BaseModel):
    title: str
    used_in: list[int]


class Topics(BaseModel):
    concepts: list[Topic]


class Part(BaseModel):
    body: str
    source_id: int | None
    quote: str | None


class OneCard(BaseModel):
    first: Part
    heard: Part
    used: Part
    question: str
    answer: str
    wrong: list[str]


def material(db: Db, case_id: int) -> dict:
    """열어 본 후보와 이미 있는 카드. 후보마다 마지막으로 연 화면의 한 줄."""
    rows = db.all("SELECT c.candidate_id, c.cand_name AS name, e.event_id, e.title_line AS line FROM candidate c "
                  "JOIN source_path p ON p.candidate_id = c.candidate_id JOIN research_event e ON e.event_id = p.open_event_id "
                  "WHERE c.case_id = %s AND e.candidate_id = c.candidate_id ORDER BY e.event_id", case_id)
    return {"candidates": list({r["candidate_id"]: r for r in rows}.values()),
            "have": [r["title"] for r in db.all("SELECT title FROM concept_card WHERE case_id = %s", case_id)]}


def make(inputs: dict, found: dict) -> list[dict]:
    """저장할 카드들. DB 트랜잭션 밖에서 부른다. 문제를 풀 수 없는 카드는 버린다."""
    if not found["candidates"]:
        return []
    known = {c["candidate_id"]: c for c in found["candidates"]}
    asked = {"inputs": inputs, "have": found["have"],
             "candidates": [{k: c[k] for k in ("candidate_id", "name", "line")} for c in found["candidates"]]}
    cards, titles = [], {t.strip().lower() for t in found["have"]}
    for c in _said(asked):
        choices, title = [x.strip() for x in c.choices], c.title.strip()[:300]
        paragraphs = [_paragraph(p, known) for p in c.paragraphs if p.body.strip()]
        if not paragraphs or paragraphs[0]["level"] != "first":
            continue  # 확인 문제의 답은 처음 보는 사람이 읽는 첫 문단에 있어야 한다
        fits = 2 <= len(choices) == len(set(choices)) and c.answer.strip() in choices and c.question.strip() \
            and all(x and SPLIT not in x and len(x) <= 100 for x in choices)
        if title and title.lower() not in titles and fits:
            titles.add(title.lower())
            cards.append({"title": title, "used_in": sorted(set(c.used_in) & set(known)), "paragraphs": paragraphs,
                          "question": c.question.strip()[:1000], "choices": choices, "answer": c.answer.strip()})
    return cards


def _said(asked: dict) -> list[Card]:
    model = llm.provider()
    if not model.splits("concept_cards"):
        return model.ask("concept_cards", INSTRUCTION, asked, Reply).data.concepts[:MAX_CARDS]
    short = [{**c, "line": (c["line"] or "")[:LINE_IN_LIST]} for c in asked["candidates"]]
    topics = [t for t in model.ask("concept_cards", LIST_INSTRUCTION, {**asked, "candidates": short}, Topics).data.concepts if t.title.strip()]
    topics = topics[:MAX_CARDS]
    pieces = [{"inputs": asked["inputs"], "title": t.title, "candidates": (
        [c for c in asked["candidates"] if c["candidate_id"] in t.used_in] or asked["candidates"])[:SHOWN_PER_CARD]} for t in topics]
    got = llm.ask_each(model, "concept_cards", CARD_INSTRUCTION, pieces, OneCard, tolerate=1)
    # 맞는 답이 언제나 같은 자리에 오지 않게 선택지는 글자 차례로 둔다
    return [Card(title=t.title, used_in=t.used_in, question=c.question, answer=c.answer, choices=sorted([c.answer, *c.wrong[:2]]),
                 paragraphs=[Paragraph(level=n, **getattr(c, n).model_dump()) for n in ("first", "heard", "used")])
            for t, c in ((t, one.data) for t, one in zip(topics, got) if one)]


def _paragraph(p: Paragraph, known: dict[int, dict]) -> dict:
    source, quote = known.get(p.source_id), _plain(p.quote or "")
    real = source is not None and len(quote) >= MIN_QUOTE and quote in _plain(source["line"] or "")
    return {"level": p.level, "body": p.body.strip()[:4000], "confidence_label": "verified" if real else "unverified",
            "evidence_event_id": source["event_id"] if real else None}


def _plain(text: str) -> str:
    return " ".join(text.lower().split())


def save(db: Db, case_id: int, cards: list[dict]) -> None:
    for c in cards:
        concept_id = db.next_id("concept_card")
        db.insert("concept_card", concept_id=concept_id, case_id=case_id, title=c["title"])
        for n in c["used_in"]:
            db.insert("concept_usage", concept_id=concept_id, candidate_id=n)
        for seq, p in enumerate(c["paragraphs"], 1):
            db.insert("concept_paragraph", concept_id=concept_id, seq=seq, **{k: v for k, v in p.items() if k != "level"})
            db.insert("concept_paragraph_level", concept_id=concept_id, seq=seq, level=p["level"])
        db.insert("quiz", quiz_id=db.next_id("quiz"), concept_id=concept_id, question=c["question"],
                  choices=SPLIT.join(c["choices"]), answer_key=c["answer"])
