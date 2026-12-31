"""모델이 낸 주소가 실제로 있는지 범위안에 넣기 전에 확인하기 (M03, FR-015, 결정 069).

조사와 같은 예절(robots, 곳마다의 간격)로 첫 조각만 받아 본다. 있으면 그대로, 없으면 이름만 남기고, 알 수 없으면 짐작으로 표시한다.
"""
import time
from collections.abc import Collection
from dataclasses import dataclass, field

from ...integrations.sources import Fetcher, shut

NOT_FOUND = "주소를 찾지 못함"
NOT_SURE = "주소를 확인하지 못함"
EXTRA_SECONDS = 15  # 묻기를 마친 뒤 주소 확인에 더 쓰는 시간


@dataclass
class Checked:
    """확인한 결과를 세는 자리(scripts/scope_probe.py)."""

    alive: list[str] = field(default_factory=list)
    gone: list[str] = field(default_factory=list)
    unsure: list[str] = field(default_factory=list)


def same(url: str) -> str:
    return url.split("://", 1)[-1].removeprefix("www.").rstrip("/").lower()


def check(row: dict, trusted: Collection[str], fetcher: Fetcher, until: float, seen: Checked) -> None:
    """범위안의 줄 하나를 고친다. trusted: 이미 열어 확인해 둔 주소(same 을 거친 것)."""
    url = row["link_url"]
    if shut.shut(url):  # 평가에서 막은 곳(이슈 #467). 이름도 답이라 남기지 않는다
        row.update(link_url=None, site_name=None, is_guess=True, reason=NOT_FOUND)
        return
    if not url or not row["included"] or same(url) in trusted:
        return
    there = fetcher.exists(url) if time.monotonic() < until else None
    if there:
        seen.alive.append(url)
        row["is_guess"] = False
        return
    (seen.unsure if there is None else seen.gone).append(url)
    row["is_guess"] = True
    if there is False:
        row["link_url"] = None
    row["reason"] = f"{row['reason'][:900]} ({NOT_SURE if there is None else NOT_FOUND})"
