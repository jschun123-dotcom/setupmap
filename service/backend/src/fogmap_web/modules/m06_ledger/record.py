"""조사 사건과 출처 경로를 적는 유일한 자리 (M06, FR-027·028). 더하기만 한다."""
from typing import Literal

from ...db import Db, now
from ...redact import bare_url, names_only

EventKind = Literal["search", "open", "collect", "discard", "select", "not_select", "reopen", "blocked_robots",
                    "blocked_rate", "compare"]
REUSED = " - 앞에서 같은 검색어로 찾은 결과를 함께 씀"  # 검색 사건의 이유 끝에 붙는다. 다시 묻지 않았다는 표시
LIMITS = {"field_label": 200, "query_text": 1000, "site": 300, "page_url": 2000, "title_line": 500, "reason": 1000}


def event(db: Db, case_id: int, scope_id: int, kind: EventKind, *, candidate_id: int | None = None,
          tokens_used: int | None = None, **texts: str | None) -> int:
    """texts: field_label · query_text · site · page_url · title_line · reason"""
    if set(texts) - set(LIMITS):
        raise ValueError("모르는 칸")
    if len(texts.get("page_url") or "") > LIMITS["page_url"]:
        raise ValueError("주소가 너무 김")  # 잘라 적으면 다른 주소가 된다
    for k in texts:  # 남의 글과 모델의 글에서 온 것. 설정과 비밀값은 이름만 남긴다(결정 132)
        texts[k] = bare_url(texts[k]) if k == "page_url" else names_only(texts[k])
    event_id = db.next_id("research_event")
    db.insert("research_event", event_id=event_id, case_id=case_id, scope_id=scope_id, candidate_id=candidate_id,
              event_kind=kind, tokens_used=tokens_used, occurred_at=now(),
              **{k: v[:LIMITS[k]] if v else None for k, v in texts.items()})
    return event_id


def opened(db: Db, case_id: int, scope_id: int, candidate_id: int, page_url: str, **more) -> int:
    """그 후보 자신의 화면을 열었다. 출처 경로를 함께 잇는다."""
    if db.scalar("SELECT case_id FROM candidate WHERE candidate_id = %s", candidate_id) != case_id:
        raise ValueError("다른 조사 건의 후보")
    event_id = event(db, case_id, scope_id, "open", candidate_id=candidate_id, page_url=page_url, **more)
    db.insert("source_path", candidate_id=candidate_id, open_event_id=event_id)
    return event_id
