"""개념 카드 읽기와 확인 문제 (M09, FR-055·056)."""
from ...api.errors import Invalid, NotFound
from ...db import Db, now
from .generate import SPLIT, Level

ANSWER_PARAGRAPH = 1  # 확인 문제의 답은 첫 문단에 있다(generate.py 의 약속). 해설과 다시 볼 문단이 된다


def cards(db: Db, case_id: int, user_id: int) -> list[dict]:
    rows = db.all("SELECT concept_id, title FROM concept_card WHERE case_id = %s ORDER BY concept_id", case_id)
    return [{**r, **_mine(db, r, user_id)} for r in rows]


def _mine(db: Db, card: dict, user_id: int) -> dict:
    """내 단계와 확인 문제를 맞혔는지. 이 카드에서 고르지 않았으면 내 다른 조사의 같은 이름 카드에서 고른 것을 따른다."""
    n = card["concept_id"]
    level = db.scalar("SELECT level FROM concept_familiarity WHERE concept_id = %s AND user_id = %s", n, user_id) or db.scalar(
        "SELECT f.level FROM concept_familiarity f JOIN concept_card c ON c.concept_id = f.concept_id "
        "WHERE f.user_id = %s AND LOWER(c.title) = %s ORDER BY f.chosen_at DESC, f.concept_id DESC LIMIT 1", user_id, card["title"].lower())
    passed = db.scalar("SELECT COUNT(*) FROM quiz_attempt a JOIN quiz q ON q.quiz_id = a.quiz_id "
                       "WHERE q.concept_id = %s AND a.user_id = %s AND a.chosen = q.answer_key", n, user_id)
    return {"level": level, "passed": passed > 0}


def choose_level(db: Db, concept_id: int, user_id: int, level: Level) -> None:
    if not db.run("UPDATE concept_familiarity SET level = %s, chosen_at = %s WHERE concept_id = %s AND user_id = %s",
                  level, now(), concept_id, user_id):
        db.insert("concept_familiarity", concept_id=concept_id, user_id=user_id, level=level, chosen_at=now())


def card(db: Db, concept_id: int, user_id: int) -> dict:
    head = db.one("SELECT concept_id, title FROM concept_card WHERE concept_id = %s", concept_id)
    if head is None:
        raise NotFound()
    quiz = _quiz(db, concept_id)
    return {**head, **_mine(db, head, user_id),
            "used_in": db.all("SELECT c.candidate_id, c.cand_name AS name FROM concept_usage u JOIN candidate c "
                              "ON c.candidate_id = u.candidate_id WHERE u.concept_id = %s ORDER BY c.candidate_id", concept_id),
            "paragraphs": [_paragraph(r) for r in db.all(
                "SELECT p.seq, p.body, p.confidence_label, v.level, e.event_id, e.site, e.page_url, e.title_line, e.occurred_at, "
                "s.slot_name FROM concept_paragraph p LEFT JOIN concept_paragraph_level v "
                "ON v.concept_id = p.concept_id AND v.seq = p.seq LEFT JOIN research_event e ON e.event_id = p.evidence_event_id "
                "LEFT JOIN candidate c ON c.candidate_id = e.candidate_id LEFT JOIN taxonomy_slot s ON s.slot_id = c.slot_id "
                "WHERE p.concept_id = %s ORDER BY p.seq", concept_id)],
            "quiz": quiz and {"quiz_id": quiz["quiz_id"], "question": quiz["question"], "choices": quiz["choices"].split(SPLIT)}}


def _paragraph(r: dict) -> dict:
    evidence = r["event_id"] and {k: v for k, v in {
        "field": r["slot_name"], "site": r["site"], "page_url": r["page_url"], "title_line": r["title_line"],
        "opened_at": r["occurred_at"]}.items() if v is not None}
    return {"seq": r["seq"], "level": r["level"], "body": r["body"], "evidence": evidence or None,
            "confidence_label": "unverified" if not evidence and r["confidence_label"] == "verified" else r["confidence_label"]}


def _quiz(db: Db, concept_id: int) -> dict | None:
    return db.one("SELECT * FROM quiz WHERE concept_id = %s", concept_id)


def attempt(db: Db, concept_id: int, user_id: int, chosen: str) -> dict:
    """풀이를 남기고 정오를 돌려준다. 몇 번이든 다시 풀 수 있다."""
    quiz = _quiz(db, concept_id)
    if quiz is None:
        raise NotFound()
    if chosen not in quiz["choices"].split(SPLIT):
        raise Invalid({"body.chosen": "not_a_choice"})
    db.insert("quiz_attempt", attempt_id=db.next_id("quiz_attempt"), quiz_id=quiz["quiz_id"], user_id=user_id,
              chosen=chosen, attempted_at=now())
    correct = chosen == quiz["answer_key"]
    text = db.scalar("SELECT body FROM concept_paragraph WHERE concept_id = %s AND seq = %s", concept_id, ANSWER_PARAGRAPH)
    return {"correct": correct, "explanation": text or "", "highlight": [] if correct or not text else [ANSWER_PARAGRAPH]}
