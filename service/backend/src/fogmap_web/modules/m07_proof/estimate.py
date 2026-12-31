"""숫자 증명 네 숫자를 세는 계산(FR-039, research R-17). DB 없이 돈다.

받는 줄은 DB 표의 칸 이름을 그대로 쓰는 dict 다. 한 조사 건의 줄만 넘긴다.
- candidate: candidate_id · slot_id · item_key · created_at
- research_event: candidate_id · event_kind · occurred_at
- other_tool_result: item_key
- scope_item: revision_no · site_name · link_url

묶음 판을 만들 때 한 번 세어 저장하고, 그 뒤에는 저장한 값만 읽는다(다시 세지 않음).
넷째 숫자의 식과 정수 처리는 엔진(fogmap/count.py estimate_missed)과 같다.
"""
import math
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

Row = Mapping[str, Any]

FORMULA = "chapman"
# 넷째 숫자 옆에 언제나 붙는 두 문구
OPTIMISTIC_NOTE = "낙관적일 수 있음"
LIMIT_NOTE = "두 경로가 서로 기대면 적게 나올 수 있음"


@dataclass(frozen=True)
class Estimate:
    """아직 못 찾았을 수와 95% 범위. 추정 불가면 셋 다 None."""

    status: Literal["estimated", "not_estimable"]
    value: int | None = None
    low: int | None = None
    high: int | None = None


@dataclass(frozen=True)
class Proof:
    """묶음 판 하나의 숫자. 언제나 seen = overlap + outside."""

    seen: int
    overlap: int
    outside: int
    route_a: int
    route_b: int
    common_found: int
    estimate: Estimate


def estimate_missing(route_a: int, route_b: int, common: int) -> Estimate:
    """두 경로가 찾은 수와 함께 찾은 수로 못 찾았을 수를 추정(Chapman).

    전체 N = (a+1)(b+1)/(m+1) - 1 이고, 못 찾았을 수 N - (a+b-m) 을 정리하면 (a-m)(b-m)/(m+1) 이다.
    """
    if not 0 <= common <= min(route_a, route_b):
        raise ValueError(f"함께 찾은 수는 0 이상이고 각 경로의 수 이하여야 함: a={route_a} b={route_b} m={common}")
    if common == 0:
        return Estimate("not_estimable")
    left = (route_a - common) * (route_b - common)
    mid = left / (common + 1)
    variance = (route_a + 1) * (route_b + 1) * left / ((common + 1) ** 2 * (common + 2))
    half = 1.96 * math.sqrt(variance)
    return Estimate(
        "estimated",
        value=math.floor(mid + 0.5),  # 0.5는 올림. round()는 짝수 쪽으로 가서 쓰지 않음
        low=max(0, math.floor(mid - half)),
        high=math.ceil(mid + half),
    )


def count_proof(
    candidates: Iterable[Row],
    events: Iterable[Row],
    other_tool_results: Iterable[Row],
    included_slots: Collection[int],
    bundle_created_at: datetime,
) -> Proof:
    """묶음 생성 시각까지의 기록으로 네 숫자를 센다. item_key 가 같으면 하나다.

    본 것은 범위안에 포함된 자리로 거르지만, 경로 A(모은 것)는 자리로 거르지 않는다.
    """
    cands = {c["candidate_id"]: c for c in candidates if c["created_at"] <= bundle_created_at}
    done: dict[str, set[int]] = {"open": set(), "collect": set()}
    for ev in events:
        if ev["event_kind"] in done and ev["candidate_id"] in cands and ev["occurred_at"] <= bundle_created_at:
            done[ev["event_kind"]].add(ev["candidate_id"])

    seen = {cands[i]["item_key"] for i in done["open"] if cands[i]["slot_id"] in included_slots}
    ours = {cands[i]["item_key"] for i in done["collect"]}  # 되살린 것은 collect 사건이 없어 빠짐
    listed = {r["item_key"] for r in other_tool_results}
    common = len(ours & listed)
    return Proof(
        seen=len(seen),
        overlap=len(seen & listed),
        outside=len(seen - listed),
        route_a=len(ours),
        route_b=len(listed),
        common_found=common,
        estimate=estimate_missing(len(ours), len(listed), common),
    )


def name_only_places(scope_items: Iterable[Row]) -> list[Row]:
    """마지막 수정본에서 이름만 있고 링크가 빈 곳(사람 확인 전). 네 숫자에는 더하지 않는다."""
    items = list(scope_items)
    last = max((i["revision_no"] for i in items), default=None)
    return [i for i in items if i["revision_no"] == last and i["site_name"] and not i["link_url"]]
