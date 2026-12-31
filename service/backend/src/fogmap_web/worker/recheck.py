"""놓친 것 되살리기와 버린 것 일부 다시 열기 (FR-029). 조사 루프가 판정을 마친 뒤 부른다.

- 비교 목록에 있는데 우리에게 없는 것을 직접 찾아본다. 같은 것이 실제로 있으면 후보로 되살리고, 여는 것과 판정은 보통 길을 탄다.
- 읽을 몫이 모자라 읽지 않은 것 가운데 몇 개를 다시 연다. 버린 쪽에 쓸 것이 섞였는지 보기 위함이다.
"""
from ..db import Db
from ..integrations.sources import Blocked, Fetcher, github, huggingface, openalex
from ..modules.m04_collect.record import item_key
from . import thrift

RESCUE_MAX = 5  # 한 조사에서 찾아볼 놓친 것의 수
SAMPLE = 2  # 한 조사에서 다시 열 버린 것의 수. 둘 다 근거 자료 없는 시작값 [추론]
MARK = "비교 목록에서 놓친 것 확인: "
AGAIN = "버린 것 일부 다시 열기"
RESCUED = "비교 목록에 있어 되살림"
CODE_SLOTS, PAPER_SLOTS = (5, 7, 4, 6, 8, 10, 11, 13, 15), (2, 14, 1, 3, 9, 12)


def next_missed(db: Db, case_id: int) -> str | None:
    """아직 찾아보지 않은 놓친 것 하나."""
    done = {r["reason"].partition(f" - {thrift.KEPT}")[0] for r in db.all("SELECT reason FROM research_event WHERE case_id = %s AND event_kind = 'search' "
                                        "AND reason LIKE %s", case_id, MARK + "%")}
    if len(done) >= RESCUE_MAX:
        return None
    missed = db.all("SELECT DISTINCT o.item_key FROM other_tool_result o WHERE o.case_id = %s AND NOT EXISTS "
                    "(SELECT 1 FROM candidate c WHERE c.case_id = o.case_id AND c.item_key = o.item_key) ORDER BY o.item_key", case_id)
    return next((m["item_key"] for m in missed if MARK + m["item_key"] not in done), None)


def look_for(fetcher: Fetcher, key: str, slots: set[int], papers: thrift.Papers) -> list[dict]:
    """이름이 같은 것이 저장소, 모델·자료 모음, 논문 목록에 실제로 있는지. 언어 모델은 부르지 않는다."""
    events: list[dict] = []

    def is_it(f) -> bool:
        return item_key(f.name, f.url) == key

    for source, wanted, label in ((github, CODE_SLOTS, "저장소"), (huggingface.MODELS, (6, *CODE_SLOTS), "모델"),
                                  (huggingface.DATASETS, (4, *CODE_SLOTS), "자료"), (openalex, PAPER_SLOTS, "논문")):
        if source is openalex and (kept := papers.named(key, is_it)):
            events.append({"kind": "search", "label": label, "query": kept[0], "site": source.SITE, "reason": f"{MARK}{key} - {kept[2]}"})
        elif source is openalex and papers.left == 0:
            if not papers.told:
                events.append({"kind": "blocked", "label": label, "blocked_kind": "blocked_rate", "site": source.SITE, "reason": thrift.NO_NAMES})
            continue
        else:
            kept = None
            events.append({"kind": "search", "label": label, "query": key, "site": source.SITE, "reason": MARK + key})
        try:
            same = kept[1] if kept else next(filter(is_it, papers.ask(fetcher, key, label, thrift.WIDE) if source is openalex else source.search(fetcher, key, 5)), None)
        except Blocked as b:
            events.append({"kind": "blocked", "label": label, "blocked_kind": b.kind, "site": b.site, "reason": b.reason})
            continue
        if same:
            slot = next((s for s in wanted if s in slots), None) or min(slots)
            events.append({"kind": "rescue", "slot_id": slot, "name": same.name, "url": same.url, "line": same.line,
                           "site": same.site, "reason": RESCUED})
            break
    return events


def sample(db: Db, scope_id: int) -> list[dict]:
    """다시 열 것들. 범위안마다 한 번만 고른다. 번호를 흩어 뽑아 먼저 온 것에 쏠리지 않게 한다."""
    if db.scalar("SELECT COUNT(*) FROM research_event WHERE scope_id = %s AND event_kind = 'reopen' AND reason = %s", scope_id, AGAIN):
        return []
    rows = db.all("SELECT DISTINCT e.candidate_id FROM research_event e WHERE e.scope_id = %s AND e.event_kind = 'discard' "
                  "AND e.reason LIKE %s ORDER BY e.candidate_id", scope_id, "읽지 않음 - 이 자리에서%")
    step = max(1, len(rows) // SAMPLE)
    return [{"kind": "again", "candidate_id": r["candidate_id"], "reason": AGAIN} for r in rows[::step][:SAMPLE]]
