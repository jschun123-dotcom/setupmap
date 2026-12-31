"""셋업에 든 파이썬 꾸러미의 판들이 함께 풀리는지 (M10). 푸는 일은 엔진의 fogmap/resolve.py 가 하고 여기서는 부르기만 한다.

깔지 않고 풀어 보기만 하며, uv 가 없거나 답이 없으면 막지 않고 못 봤다고 안내 글에 적는다.
답을 기억해 두므로, 표를 잠그기 전에 한 번 불러 두면 잠근 동안에는 기다리지 않는다.
"""
import time

from ...api.errors import Conflict
from ...integrations import engine_home

PYTHON = "3.12"  # layers.BLANK 의 파이썬
UNSEEN = "꾸러미 판들이 함께 풀리는지 못 봄: 이 조사 엔진 판에 그 검사가 없음"


KEEP, KEEP_UNSEEN, MOST = 3600, 60, 256  # 초, 초, 개. 못 본 것은 곧 다시 물어보게 잠깐만 기억한다
_seen: dict[tuple, tuple[float, object]] = {}


def _ask(packages: tuple[tuple[str, str], ...]):
    tool = engine_home.newest("resolve")
    return tool and tool.together(packages, PYTHON)


def look(wanted: dict[str, list[tuple[str, str]]]):
    """wanted: bundle.wanted 의 꾸러미. 파이썬 꾸러미가 없으면 None."""
    packages = tuple(wanted.get("pypi", ()))
    if not packages:
        return None
    until, got = _seen.get(packages, (0, None))
    if until <= time.monotonic():
        got = _ask(packages)
        if len(_seen) >= MOST:
            _seen.clear()
        _seen[packages] = (time.monotonic() + (KEEP if got and got.state != "unseen" else KEEP_UNSEEN), got)
    return got


def told(wanted: dict[str, list[tuple[str, str]]]) -> str:
    """안내 글에 적을 한 줄."""
    if not wanted.get("pypi"):
        return ""
    got = look(wanted)
    return got.told if got else UNSEEN


def stop(wanted: dict[str, list[tuple[str, str]]]) -> None:
    """안 풀리는 것이 분명할 때만 막는다."""
    got = look(wanted)
    if got and got.state == "clash":
        raise Conflict(f"이대로는 깔리지 않아 파일을 만들지 않았습니다. {got.told}. 부딪치는 부품 하나를 빼거나 다른 것으로 바꿔 주세요.")
