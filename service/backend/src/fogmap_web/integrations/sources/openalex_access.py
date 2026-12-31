"""OpenAlex 의 열쇠와 하루 몫. 요청은 polite.Fetcher 가 보내고, 여기는 무엇을 붙이고 얼마나 쉴지만 정한다.

[확인] help.openalex.org/api/authentication.md (2026-12-23 읽음)
- 열쇠는 머리말 Authorization: Bearer. 무료 열쇠는 하루 1달러, 열쇠가 없으면 0.1달러를 같은 IP 가 나눠 쓴다. 번호로 하나 읽기는 무료.
- 429 의 reason 이 daily_budget 이면 하루 몫을 다 쓴 것. 다시 차는 때는 자정이 아니라 Retry-After·X-RateLimit-Reset 의 초 뒤다(1970년부터 센 초가 아님).
- 새 계정은 첫 1달러를 5분에 0.1달러까지만 쓴다. 이때와 1초 한도에 걸린 때는 Retry-After 만큼 쉬면 된다.
[실제 답으로 확인] 그 5분 제한의 reason 은 first_dollar, 틀린 열쇠의 답은 401. 문서에는 없다.
그래서 daily_budget 만 바로 멈추고 다른 까닭은 이름을 가리지 않고 쉰다.
"""
import json
import re
from collections.abc import Callable, Mapping
from urllib.parse import urlsplit

HOST = "api.openalex.org"
SEARCH = f"{HOST} search"  # 하루 몫을 쓰는 셈. 번호로 읽기는 무료라 따로 센다
WAIT_MOST, WAIT_WINDOW = 300, 3600  # 초. 한 시간 안에 쉬는 시간은 합쳐 5분까지. 조사가 한없이 늘어지지 않게
DAY = 24 * 3600
SPENT = "논문 목록의 하루 몫을 다 써서 못 봄"
BUSY = "논문 목록이 잠시 쉬라고 해서 못 봄"


def pool(path: str) -> str:
    return f"{HOST} one" if re.fullmatch(r"/works/W\d+", path) else SEARCH


def covers(url: str) -> bool:
    """열쇠를 붙일 주소인가. 암호화한 이 곳에만 붙인다."""
    parts = urlsplit(url)
    return (parts.scheme, parts.netloc) == ("https", HOST)


class Rest:
    """쉬는 시간의 합을 센다."""

    def __init__(self, clock: Callable[[], float]):
        self._clock = clock
        self._waits: dict[tuple[str, float], tuple[float, float]] = {}  # (셈, 풀리는 때) → (정한 때, 초). 같은 쉼은 한 번만 센다
        self._short: set[str] = set()

    def after(self, pool: str, head: Mapping[str, str], text: str) -> tuple[float, str] | None:
        """429 를 받았을 때 (쉴 초, 까닭). 얼마나 쉴지 모르면 None."""
        reason = _reason(text)
        self._short.discard(pool)
        seconds = _seconds(head.get("retry-after"))
        if reason == "daily_budget":
            seconds = _seconds(head.get("x-ratelimit-reset")) if seconds is None else seconds
            return None if seconds is None else (seconds, SPENT)
        if seconds is None and reason == "requests_per_second":
            seconds = 1
        if seconds is None:
            return None
        self._short.add(pool)
        return seconds, BUSY

    def may_wait(self, pool: str, until: float) -> bool:
        """이번 쉼을 기다렸다 이어 가도 되나. 된다고 하면 그 시간을 합에 넣는다."""
        now = self._clock()
        self._waits = {k: v for k, v in self._waits.items() if v[0] > now - WAIT_WINDOW}
        if pool not in self._short:
            return False
        if (pool, until) in self._waits:
            return True
        if sum(s for _, s in self._waits.values()) + until - now > WAIT_MOST:
            return False
        self._waits[pool, until] = (now, until - now)
        return True


def _reason(text: str) -> str:
    """reason 이 어느 층에 있는지 문서에 없어 두 곳을 본다."""
    try:
        got = json.loads(text)
    except ValueError:
        return ""
    for part in (got, got.get("error") if isinstance(got, dict) else None):
        if isinstance(part, dict) and isinstance(part.get("reason"), str):
            return part["reason"]
    return ""


def _seconds(value: str | None) -> float | None:
    """하루를 넘는 수는 다른 뜻으로 쓴 것이라 믿지 않는다."""
    found = re.fullmatch(r"\d{1,6}(\.\d+)?", value or "")
    return max(float(value), 1) if found and float(value) <= DAY else None
