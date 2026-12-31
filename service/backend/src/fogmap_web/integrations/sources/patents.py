"""공개 특허의 제목과 요약 (Europe PMC 의 공개 API, 가입과 키 없음). 화면 주소는 europepmc.org/article/PAT/번호 이고, 여는 것은 같은 번호의 API 기록이다.

생명과학 쪽 특허가 중심이라 다른 분야에서는 0건이 흔하다(2026-12-23 확인: 전체 약 423만 건, 'lunar crater' 0건, 'plant watering' 1,109건).
특허의 권리가 살아 있는지는 여기서 알 수 없고 판단하지도 않는다. 화면에는 NOTE 만 보인다.
"""
import json
import re
from urllib.parse import urlencode

from . import Blocked, Fetcher, Found, line, shut

API = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
SITE = "europepmc.org"
PREFIX = f"https://{SITE}/article/PAT/"
PAGE = re.compile(re.escape(PREFIX) + r"([A-Z]{2}[A-Z0-9]{4,20})")
NOTE = "참고: 특허로 보호될 수 있음. 그대로 쓰기 전에 확인이 필요합니다."
# 0건일 때 '못 본 곳'에 적는 말. 근거: docs/research/우리프로젝트에_써보기_2026-12-23.md (2013~2026년으로 거르면 0건)
ONLY_HERE = "특허를 찾았지만 0건. 이곳에는 의료·생명 쪽이 많고 2012년까지의 특허만 있음. 이 범위만 본 것이고, 그런 특허가 없다는 뜻이 아님"
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9+#-]*")


def search(fetcher: Fetcher, query: str, limit: int) -> list[Found]:
    """낱말을 모두 담은 특허."""
    words = [w for w in _WORD.findall(query[:200]) if w.upper() not in ("AND", "OR", "NOT")]
    if not words:
        return []
    asked = " AND ".join(f'"{w}"' for w in words)
    found = [_found(r) for r in _ask(fetcher, f"SRC:PAT AND ({asked})", limit, "lite") if r.get("title")]
    return shut.keep([f for f in found if PAGE.fullmatch(f.url)])


def read(fetcher: Fetcher, url: str) -> str | None:
    """그 특허의 제목과 한 줄. 이 곳의 주소가 아니면 None."""
    m = PAGE.fullmatch(url)
    return m and _found(_one(fetcher, m[1])).line


def content(fetcher: Fetcher, url: str) -> tuple[str, str] | None:
    """그 특허의 요약."""
    m = PAGE.fullmatch(url)
    return m and ("특허 요약", str(_one(fetcher, m[1], recent=True).get("abstractText") or ""))


def _one(fetcher: Fetcher, number: str, recent: bool = False) -> dict:
    if shut.shut(PREFIX + number):  # 묻는 주소에는 번호가 검색어로 들어가 받기에서 알아보지 못한다
        raise Blocked("blocked_rate", shut.REFUSED, SITE)
    got = next((r for r in _ask(fetcher, f"EXT_ID:{number} AND SRC:PAT", 1, "core", recent) if r.get("id") == number), None)
    if got is None:
        raise Blocked("blocked_rate", "그 번호의 기록이 없음", SITE, gone=True)
    return got


def _found(r: dict) -> Found:
    number, name = str(r.get("id") or ""), " ".join(str(r.get("title") or "제목 없음").split())[:300]
    return Found(name, PREFIX + number, line(name, f"특허 {number} {r.get('pubYear') or '연도 모름'}"), SITE)


def _ask(fetcher: Fetcher, query: str, limit: int, kind: str, recent: bool = False) -> list[dict]:
    asked = urlencode({"query": query, "resultType": kind, "pageSize": limit, "format": "json"})
    try:
        got = json.loads(fetcher.get(f"{API}?{asked}", "application/json", recent).text)["resultList"]["result"]
    except (ValueError, KeyError, TypeError):
        got = None
    if not isinstance(got, list):
        raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", SITE)
    return [r for r in got if isinstance(r, dict)]
