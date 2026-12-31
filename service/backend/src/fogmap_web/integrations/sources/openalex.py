"""OpenAlex 논문 목록 (공개 API). 화면 주소는 openalex.org/W… 이고, 여는 것은 같은 번호의 API 기록이다."""
import json
import re
from urllib.parse import urlencode

from . import Blocked, Fetcher, Found, line, shut

API = "https://api.openalex.org/works"
SITE = "openalex.org"
PAGE = re.compile(r"https://openalex\.org/(W\d+)")
WANT = "id,display_name,publication_year,type"
WANT_ONE = f"{WANT},abstract_inverted_index"  # 하나를 열 때. 판정할 때 같은 주소를 다시 묻지 않게 초록까지 함께 받는다


def search(fetcher: Fetcher, query: str, limit: int) -> list[Found]:
    return shut.keep([found(w) for w in works(fetcher, query, limit)])


def works(fetcher: Fetcher, query: str, limit: int) -> list[list]:
    """[주소, 제목, 해, 종류] 줄들. 저장해 두고 다시 쓰는 모양이다."""
    got = _json(fetcher, f"{API}?{urlencode({'search': query, 'per-page': limit, 'select': WANT})}").get("results")
    if not isinstance(got, list):  # 0건으로 읽어 저장하지 않게
        raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", SITE)
    return [[w["id"], w["display_name"], w.get("publication_year"), w.get("type")] for w in got
            if w.get("display_name") and PAGE.fullmatch(w.get("id") or "")]


def found(work: list) -> Found:
    return _found(dict(zip(("id", "display_name", "publication_year", "type"), work)))


def read(fetcher: Fetcher, url: str) -> str | None:
    """그 논문의 제목과 한 줄. 이 곳의 주소가 아니면 None."""
    m = PAGE.fullmatch(url)
    return m and _found(_json(fetcher, _address(m[1]))).line


def content(fetcher: Fetcher, url: str) -> tuple[str, str] | None:
    """그 논문의 초록. 목록이 낱말마다의 자리로 주므로 차례대로 다시 잇는다."""
    m = PAGE.fullmatch(url)
    if not m:
        return None
    places = _json(fetcher, _address(m[1]), recent=True).get("abstract_inverted_index") or {}
    return "초록", " ".join(word for _, word in sorted((n, word) for word, at in places.items() for n in at))


def _address(number: str) -> str:
    return f"{API}/{number}?{urlencode({'select': WANT_ONE})}"


def _found(work: dict) -> Found:
    name = " ".join((work.get("display_name") or "제목 없음").split())[:300]
    return Found(name, work.get("id") or "", line(name, f"{work.get('publication_year') or '연도 모름'} {work.get('type') or ''}"), SITE)


def _json(fetcher: Fetcher, url: str, recent: bool = False) -> dict:
    try:
        got = json.loads(fetcher.get(url, "application/json", recent).text)
    except ValueError:
        got = None
    if not isinstance(got, dict):
        raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", SITE)
    return got
