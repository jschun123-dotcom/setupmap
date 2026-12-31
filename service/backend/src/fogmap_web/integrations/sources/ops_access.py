"""유럽 특허청 OPS 에 들어가는 열쇠와 한도. 요청은 polite.Fetcher 가 보내고, 여기는 무엇을 붙이고 얼마나 쉴지만 정한다.

[확인] OPS 안내서 1.3.21 (link.epo.org/web/web-services/ops/en-ops-v3.2-documentation-version-1.3.21.pdf, 2026-12-23 읽음)
- 2.3.2: 접속 토큰은 POST /3.2/auth/accesstoken 에 Basic(key:secret)과 grant_type=client_credentials. 20분쯤 쓰고(expires_in 1199),
  invalid_access_token 이라는 답을 받으면 새로 받는다.
- 2.3.3: X-Throttling-Control 의 숫자는 60초 동안 물을 수 있는 수이고 black 이면 멈춘 것. 한도를 넘으면 403 과 X-Rejection-Reason.
  한 시간 한도는 뒤로 한 시간을, 한 주 한도는 월요일 0시(UTC)부터 센다.
[확인] 무료는 한 주 4GB: epo.org/en/service-support/ordering/fair-use
[추론] X-RegisteredQuotaPerWeek-Used 의 단위는 바이트, Retry-After 의 단위는 밀리초(예가 60000). 안내서에 단위가 적혀 있지 않다.
"""
import base64
import re
from collections.abc import Callable, Mapping
from urllib.parse import urlsplit

from ...settings import load

HOST = "ops.epo.org"
TOKEN_URL = f"https://{HOST}/3.2/auth/accesstoken"
SERVICES = f"https://{HOST}/3.2/rest-services"
GRANT = {"grant_type": "client_credentials"}
WEEK_BYTES = 4_000_000_000 * 0.95  # 무료 몫을 다 쓰기 조금 전에 멈춘다
WINDOW = 60  # 초. 한도를 세는 길이
START_GAP = 2.0  # 아직 답을 받은 적이 없을 때. 안내서의 예에서 한가할 때의 검색 한도가 60초에 30번이다
HOUR, WEEK = 3600, 7 * 24 * 3600
MONDAY = 4 * 24 * 3600  # 1970-01-01 은 목요일이라 첫 월요일은 나흘 뒤
REFUSED = "유럽 특허청이 열쇠를 받지 않아 이곳의 특허는 못 봄"
_LIGHT = re.compile(r"(\w+)=(green|yellow|red|black):(\d+)")


def ready() -> bool:
    return all(_keys())


def covers(url: str) -> bool:
    """접속 토큰을 붙일 주소인가. 암호화한 이 곳의 자료 주소에만 붙인다."""
    parts = urlsplit(url)
    return (parts.scheme, parts.netloc) == ("https", HOST) and parts.path.startswith("/3.2/rest-services/")


def expired(status: int, text: str) -> bool:
    return status == 401 or status == 400 and "invalid_access_token" in text


class Access:
    """토큰은 메모리에만 둔다."""

    def __init__(self, clock: Callable[[], float], wall: Callable[[], float]):
        self._clock, self._wall = clock, wall
        self._token, self._until, self._owner = "", 0.0, ("", "")
        self._refused = ("", "")
        self._gaps: dict[str, float] = {}

    def token(self) -> str:
        """지금 쓸 수 있는 토큰. 없으면 빈 글."""
        return self._token if self._owner == _keys() and self._until > self._clock() else ""

    def drop(self) -> None:
        self._token = ""

    def basic(self) -> str | None:
        """토큰을 받을 때 보내는 머리말. 열쇠가 없거나 이미 거절된 열쇠면 None."""
        keys = _keys()
        if not all(keys) or keys == self._refused:
            return None
        return "Basic " + base64.b64encode(":".join(keys).encode()).decode()

    def refuse(self) -> None:
        self._refused, self._token = _keys(), ""

    def keep(self, answer: object) -> bool:
        """토큰 답을 읽어 둔다. 모양이 다르면 거짓."""
        got = answer if isinstance(answer, dict) else {}
        token, seconds = got.get("access_token"), str(got.get("expires_in"))
        if not isinstance(token, str) or not re.fullmatch(r"[\x21-\x7e]+", token) or not re.fullmatch(r"\d{1,6}", seconds):
            return False
        self._token, self._owner = token, _keys()
        self._until = self._clock() + max(int(seconds) - 60, 0)
        return True

    def gap(self, url: str) -> float:
        """앞 요청과 둘 간격(초)."""
        return self._gaps.get(_service(url), START_GAP)

    def rest(self, url: str, status: int, head: Mapping[str, str]) -> tuple[float, str] | None:
        """답의 머리말을 읽어 간격을 고치고, 쉬어야 하면 (초, 까닭)."""
        said = head.get("x-throttling-control", "")
        light = {name: (color, int(count)) for name, color, count in _LIGHT.findall(said)}.get(_service(url))
        if light and light[1]:
            self._gaps[_service(url)] = WINDOW / light[1] * (2 if light[0] == "red" else 1)
        used, why = head.get("x-registeredquotaperweek-used", ""), head.get("x-rejection-reason", "").lower()
        if "perweek" in why or re.fullmatch(r"\d+(\.\d+)?(e\d+)?", used, re.I) and float(used) >= WEEK_BYTES:
            return WEEK - (self._wall() - MONDAY) % WEEK, "유럽 특허청의 한 주 몫을 다 써서 못 봄"
        if "perhour" in why:
            return HOUR, "유럽 특허청의 한 시간 몫을 다 써서 못 봄"
        if light and light[0] == "black":
            later = re.search(r"retry-after:\s*(\d{1,9})", said, re.I) or re.fullmatch(r"(\d{1,9})", head.get("retry-after", ""))
            return max(WINDOW, int(later[1]) / 1000 if later else 0), "유럽 특허청의 1분 몫을 다 써서 못 봄"
        if status in (403, 429):
            return 10 * WINDOW, "유럽 특허청이 지금 열어 주지 않아 못 봄"
        return None


def _keys() -> tuple[str, str]:
    s = load()
    return s.epo_key.strip(), s.epo_secret.strip()


def _service(url: str) -> str:
    """안내서 표 16: 검색과 읽기의 횟수를 따로 센다."""
    return "search" if "/published-data/search" in url else "retrieval"
