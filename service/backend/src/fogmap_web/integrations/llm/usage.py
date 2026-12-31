"""언어 모델을 부를 때마다 쓴 양과 값.

    with llm.meter() as used:      안에서 부른 것이 모두 used 에 쌓인다. 답이 틀려 버린 것도 돈이 나가므로 센다
        ...
"""
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

# 100만 토큰마다 달러: 입력, 캐시 읽기, 캐시 쓰기(5분), 출력. Claude API 문서의 값(2026-12-10 확인)
PRICES = {"claude-sonnet-5-6": (2.00, 0.10, 2.50, 10.00), "claude-opus-5-6": (4.00, 0.20, 5.00, 20.00)}


@dataclass(frozen=True)
class Used:
    task: str
    model: str
    input: int = 0
    cache_read: int = 0
    cache_write: int = 0
    output: int = 0
    free: bool = False  # 우리 서버의 모델과 가짜 응답

    @property
    def tokens(self) -> int:
        return self.input + self.cache_read + self.cache_write + self.output

    @property
    def cost(self) -> float | None:
        """달러. 값을 모르는 모델이면 None."""
        if self.free:
            return 0.0
        price = PRICES.get(self.model)
        return price and sum(n * p for n, p in zip((self.input, self.cache_read, self.cache_write, self.output), price)) / 1e6


_meter: ContextVar[list[Used] | None] = ContextVar("llm_meter", default=None)


@contextmanager
def meter() -> Iterator[list[Used]]:
    used: list[Used] = []
    token = _meter.set(used)
    try:
        yield used
    finally:
        _meter.reset(token)


def note(used: Used) -> None:
    if (now := _meter.get()) is not None:
        now.append(used)
