"""일반 웹 검색 (Mwmbl 의 공개 검색 API, 가입과 키 없음). 찾은 쪽은 여느 웹 페이지처럼 그곳의 robots 를 지키며 연다(page.py).

키 없이 IP 마다 한 달 1,000번, 1초에 한 번까지다(developer.mwmbl.org, 2026-12-23 확인). 1초는 polite.AT_LEAST 가 지킨다.
색인은 CC BY-NC-SA 4.0 이라 제목과 주소만 받고 발췌 글은 쓰지 않는다. 상업으로 쓰려면 다시 확인해야 한다.
"""
import json
from urllib.parse import urlencode, urlsplit

from . import Blocked, Fetcher, Found, line, shut

API = "https://api.mwmbl.org/api/v2/search/"
SITE = "api.mwmbl.org"


def search(fetcher: Fetcher, query: str, limit: int) -> list[Found]:
    """한 사이트에서는 하나만. 나라마다 같은 쪽을 둔 곳이 자리를 다 차지하지 않게 한다."""
    try:
        got = json.loads(fetcher.get(f"{API}?{urlencode({'q': query[:200]})}", "application/json").text)["results"]
    except (ValueError, KeyError, TypeError):
        got = None
    if not isinstance(got, list):
        raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", SITE)
    found: dict[str, Found] = {}
    for r in got:
        url, name = (str(r.get(k) or "") for k in ("url", "title")) if isinstance(r, dict) else ("", "")
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").removeprefix("www.")
        except ValueError:
            continue
        if parts.scheme in ("http", "https") and host and name.strip() and len(url) <= 2000 and not (shut.shut(url) or shut.repo(url) and fetcher.leads_to_shut(url)):
            found.setdefault(host, Found(" ".join(name.split())[:300], url, line(name), parts.netloc.rpartition("@")[2][:300]))
    return list(found.values())[:limit]
