"""고른 것마다 먼저 있어야 하는 것과 준비 차례 (M08, 결정 036, 점검 28번).

언어 모델이 추론한 것이라 화면에 그렇게 적는다. 같은 조사에서 고른 것끼리는 서로 물고 도는 줄을 버려 차례가 늘 정해지게 한다.
"""
from pydantic import BaseModel

from ...db import Db
from ...integrations import llm
from . import read

PER_ITEM = 4

INSTRUCTION = f"""inputs 는 만들고 싶은 것, items 는 그것을 위해 고른 것들이다. 하나하나를 쓰기 시작하려면 먼저 있어야 하는 것을 적는다.
- items 의 다른 것이 먼저 있어야 하면 needs_id 에 그 candidate_id 를 적고 what 에 그 이름을 적는다. 예: 학습 방법은 자료가 먼저, 검증은 돌아가는 모델이 먼저.
- items 밖의 준비물이면 needs_id 는 null, what 에 짧은 이름. 예: 계정과 키, 그래픽 카드, 센서로 잰 기록. 컴퓨터나 인터넷처럼 당연한 것은 적지 않는다.
- why: 왜 먼저인지 한 문장. 하나에 {PER_ITEM}개까지. 먼저 있어야 할 것이 없으면 needs 를 비운다. 억지로 채우지 않는다."""


class Need(BaseModel):
    needs_id: int | None
    what: str
    why: str


class Item(BaseModel):
    candidate_id: int
    needs: list[Need]


class Reply(BaseModel):
    items: list[Item]


def material(db: Db, case_id: int) -> list[dict]:
    """지금 고른 것들. 흐름 차례."""
    return [{k: i.get(k) or "" for k in ("candidate_id", "name", "slot", "flow_stage", "reason")}
            for i in read.items(db, case_id) if i["selected"]]


def make(inputs: dict, items: list[dict]) -> list[dict]:
    """저장할 줄들. DB 트랜잭션 밖에서 부른다."""
    if not items:
        return []
    names, before = {i["candidate_id"]: i["name"] for i in items}, {}
    rows: list[dict] = []
    for item in llm.provider().ask("item_needs", INSTRUCTION, {"inputs": inputs, "items": items}, Reply).data.items:
        n, kept = item.candidate_id, set()
        if n not in names or n in before:
            continue
        before[n] = set()
        for need in item.needs:
            other = need.needs_id
            what = names.get(other) if other is not None else need.what.strip()[:300]
            if not what or what.lower() in kept or len(kept) >= PER_ITEM or other == n or other is not None and _reaches(before, other, n):
                continue
            kept.add(what.lower())
            if other is not None:
                before[n].add(other)
            rows.append({"candidate_id": n, "seq": len(kept), "needs_candidate_id": other, "what": what,
                         "reason": need.why.strip()[:1000] or "이유를 받지 못함"})
    return rows


def _reaches(before: dict[int, set[int]], start: int, goal: int) -> bool:
    """start 를 준비하려면 (이어서) goal 이 먼저인가."""
    left, seen = [start], set()
    while left:
        n = left.pop()
        if n == goal:
            return True
        if n not in seen:
            seen.add(n)
            left += before.get(n, ())
    return False


def save(db: Db, case_id: int, rows: list[dict]) -> None:
    """이 조사 건의 것을 새로 쓴다. 추가 조사로 고른 것이 바뀌면 차례도 바뀐다."""
    db.run("DELETE FROM item_need WHERE candidate_id IN (SELECT candidate_id FROM candidate WHERE case_id = %s)", case_id)
    for r in rows:
        db.insert("item_need", **r)


def of_case(db: Db, case_id: int) -> dict[int, list[dict]]:
    """후보 → 먼저 있어야 하는 것들."""
    found: dict[int, list[dict]] = {}
    for r in db.all("SELECT n.candidate_id, n.needs_candidate_id, n.what AS name, n.reason AS why FROM item_need n "
                    "JOIN candidate c ON c.candidate_id = n.candidate_id WHERE c.case_id = %s ORDER BY n.candidate_id, n.seq", case_id):
        found.setdefault(r.pop("candidate_id"), []).append(r)
    return found


def order(numbers: list[int], needs: dict[int, list[dict]]) -> list[int]:
    """먼저 있어야 하는 것부터. 서로 상관없으면 받은 차례(흐름 차례) 그대로. numbers 에 없는 것은 기다리지 않는다."""
    left, done = list(numbers), []
    while left:
        ready = next((n for n in left if not any(x["needs_candidate_id"] in left for x in needs.get(n, []))), left[0])
        left.remove(ready)
        done.append(ready)
    return done
