"""확신이 낮은 후보만 사람에게 묻기 (M05, FR-019·022·099).

"낮다"의 숫자 기준은 정해진 값이 없다. 그래서 판정이 스스로 '모름'이라 한 것만 묻는다.
"""
import re
from typing import Literal

from ...db import Db
from ..m06_ledger import interventions
from . import record

Answer = Literal["use", "irrelevant", "unknown"]


def waiting(db: Db, case_id: int) -> list[dict]:
    """언어 모델의 마지막 판정이 모름이고 사람이 아직 답하지 않은 후보."""
    return db.all(
        "SELECT c.candidate_id, c.cand_name AS name, (SELECT i.value FROM case_input i WHERE i.case_id = c.case_id "
        "AND i.field = 'want') AS purpose FROM candidate c WHERE c.case_id = %s AND 'unknown' = (SELECT j.label FROM judgement j "
        "WHERE j.candidate_id = c.candidate_id AND j.judge_kind = 'llm' ORDER BY j.judgement_id DESC LIMIT 1) "
        "AND NOT EXISTS (SELECT 1 FROM judgement h WHERE h.candidate_id = c.candidate_id AND h.judge_kind = 'human') "
        "ORDER BY c.candidate_id", case_id)


def answer(db: Db, case_id: int, candidate_id: int, said: Answer) -> None:
    """답을 사람 판정과 개입 기록으로 남긴다. 같은 답을 거듭 보내면 한 번만 남는다."""
    last = db.scalar("SELECT label FROM judgement WHERE candidate_id = %s AND judge_kind = 'human' "
                     "ORDER BY judgement_id DESC LIMIT 1", candidate_id)
    if last != said:
        record.add(db, candidate_id, "human", said)
        interventions.record(db, case_id, "low_conf_question", candidate_id=candidate_id, answer=said)


def address_key(url: str) -> str:
    """제외 목록과 견줄 열쇠. GitHub 은 소유자/저장소, 그 밖은 물음표 앞까지의 주소."""
    m = re.match(r"https?://(?:www\.)?github\.com/([^/?#]+/[^/?#]+)", url, re.I)
    if m:
        return m[1].removesuffix(".git").lower()
    return re.sub(r"^https?://(?:www\.)?|[?#].*$", "", url, flags=re.I).rstrip("/").lower()


def _listed(pages: set[str], keys: set[str]) -> bool:
    """같은 주소이거나 그 아래 주소면 걸린다(judge/prepare_exclude.py Block 과 같은 규칙)."""
    return any(p == k or p.startswith(k + "/") for p in pages for k in keys)


def training_answers(db: Db, excluded: set[str]) -> list[dict]:
    """판정 학습 자료의 후보: 사람이 답한 것 가운데 평가·시험 자료(excluded, 주소 목록)에 든 것을 뺀 것.

    연 주소를 모르는 후보는 겹치는지 볼 수 없어 넣지 않는다. 구상은 넘기지 않고 조사 건 번호만 준다.
    """
    keys = {address_key(x) if "://" in x else x.lower().rstrip("/") for x in excluded}
    rows = db.all("SELECT j.judgement_id, c.case_id, c.candidate_id, c.cand_name AS name, j.label, e.page_url FROM judgement j "
                  "JOIN candidate c ON c.candidate_id = j.candidate_id JOIN source_path p ON p.candidate_id = c.candidate_id "
                  "JOIN research_event e ON e.event_id = p.open_event_id WHERE j.judge_kind = 'human' "
                  "AND j.label <> 'unknown' ORDER BY j.judgement_id, e.event_id")
    pages: dict[int, set[str]] = {}
    for r in rows:
        pages.setdefault(r["candidate_id"], set()).add(address_key(r["page_url"]))
    last = {r["candidate_id"]: r for r in rows if not _listed(pages[r["candidate_id"]], keys)}
    return [{k: r[k] for k in ("case_id", "candidate_id", "name", "label", "page_url")} for r in last.values()]
