"""자료를 찾고 여는 곳 (FR-025·026). 넓게는 제목과 한 줄만 가져오고, 판정할 때 읽는 내용(content)도 남기지 않는다."""
from dataclasses import dataclass, field

from .polite import Blocked, Fetcher, Stopped

__all__ = ["Blocked", "Fetcher", "Found", "Stopped", "line"]


@dataclass(frozen=True)
class Found:
    name: str
    url: str
    line: str
    site: str
    facts: tuple[str, ...] = field(default=(), compare=False)  # 찾은 답에 함께 온 사실. "license:MIT", "pushed:2026-12-01" 처럼


def line(*parts: str | None) -> str:
    """제목과 한 줄. 표의 title_line 길이에 맞춘다."""
    return " - ".join(" ".join(p.split()) for p in parts if p and p.strip())[:500]
