"""한 일을 조각으로 나눠 묻기. 작은 모델은 한 번에 많이 물으면 빠뜨리거나 모양이 틀린다(2026-12-22 잰 것, 결정 069).

    got = llm.ask_each(provider, "judge_candidates", 지시문, [자료, 자료, ...], 답 모양)      차례대로 Answer 또는 None

조각 하나가 모양에 맞지 않으면 그 조각만 None 이다. 모두 못 받았거나 모델에 닿지 않으면 LlmError.
"""
import contextvars
import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

from pydantic import BaseModel

from ... import settings
from .base import Answer, LlmError, LlmProvider, WrongShape

T = TypeVar("T", bound=BaseModel)
MAX_PARALLEL = 4
log = logging.getLogger(__name__)


def ask_each(provider: LlmProvider, task: str, instruction: str, pieces: list[dict], out: type[T], *, until: float | None = None,
             then: Callable[[int, Answer[T]], None] | None = None, tolerate: int = 0) -> list[Answer[T] | None]:
    """until: 이 시각(time.monotonic)이 지나면 첫 조각 말고는 새로 묻지 않는다. 이미 물은 것은 기다린다.
    then: 답이 오는 대로 부를 것(차례, 답). 그 조각을 물은 스레드에서 돈다.
    tolerate: 닿지 않은 조각을 이만큼까지는 빈칸으로 둔다. 다시 할 수 있는 일(작업 루프)이면 0 으로 두어 통째로 다시 하게 한다."""
    down: list[LlmError] = []

    def one(n: int) -> Answer[T] | None:
        if len(down) > tolerate or (n and until is not None and time.monotonic() >= until):
            return None
        try:
            got = provider.ask(task, instruction, pieces[n], out)
        except WrongShape:
            return None
        except LlmError as e:
            down.append(e)
            return None
        if then:
            then(n, got)
        return got

    if not pieces:
        return []
    with ThreadPoolExecutor(min(max(1, settings.load().llm_parallel), MAX_PARALLEL, len(pieces))) as pool:
        # 쓴 양을 세는 자리(meter)는 스레드마다 따로라 지금 것을 넘겨준다
        made = [f.result() for f in [pool.submit(contextvars.copy_context().run, one, n) for n in range(len(pieces))]]
    if len(down) > tolerate or not any(made):
        raise down[0] if down else WrongShape()
    if missed := made.count(None):
        log.warning("나눠 물은 %s 가운데 %d/%d 조각을 받지 못함", task, missed, len(made))
    return made
