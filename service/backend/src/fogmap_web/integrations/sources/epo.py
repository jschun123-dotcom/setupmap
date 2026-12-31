"""모든 분야의 특허 (유럽 특허청 OPS, 열쇠가 있을 때만. 결정 077). 화면 주소는 Espacenet 이고, 여는 것은 같은 번호의 OPS 기록이다.

[확인] OPS 안내서 1.3.21 (주소는 ops_access.py): 검색은 published-data/search/biblio?q=CQL&Range=1-5 (3.1.1), 제목과 요약의 영어 낱말은 ta,
낱말을 모두 담은 것은 all (4.2), 한 건은 published-data/publication/docdb/EP.1000000.A1/biblio 이고 요약이 함께 온다(3.1.1).
JSON 은 XML 을 BadgerFish 로 옮긴 모양(2.2.1), 맞는 것이 없으면 404 SERVER.EntityNotFound (2.2.3).
[확인] 화면 주소의 꼴: forums.epo.org/what-has-changed-in-new-espacenet-8640 의 특허청 답글(검색 결과로 읽음).
약관 3.2 는 자료를 그대로 공개하는 것을 막는다(2026-12-23). 그래서 번호·제목·날짜·주소만 남기고, 요약은 판정할 때 읽고 버린다.
권리가 살아 있는지는 판단하지 않는다. 화면에는 patents.NOTE 만 보인다.
"""
import json
import re
from collections.abc import Iterator
from urllib.parse import quote, urlencode

from . import Blocked, Fetcher, Found, line, ops_access, shut

SITE = "worldwide.espacenet.com"
SCREEN = f"https://{SITE}/patent/search"
PREFIX = f"{SCREEN}?q=pn%3D"
PAGE = re.compile(re.escape(PREFIX) + r"([A-Z]{2})([A-Z]{0,3}\d{1,15})([A-Z]\d?)")
CREDIT = "출처 European Patent Office, OPS"
ONLY_HERE = "특허를 찾았지만 0건. 유럽 특허청의 자료에서 영어 제목과 요약에 이 낱말이 모두 든 것만 봄. 그런 특허가 없다는 뜻이 아님"
ready = ops_access.ready
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9+#-]*")


def search(fetcher: Fetcher, query: str, limit: int) -> list[Found]:
    """영어 제목과 요약에 낱말이 모두 든 특허. 여러 나라에 낸 같은 발명(family)은 하나만."""
    words = [w.replace("#", "") for w in _WORD.findall(query[:200])]  # #은 아무 글자 하나라는 뜻이라 뺀다
    if not words:
        return []
    asked = urlencode({"q": f'ta all "{" ".join(words)}"', "Range": f"1-{min(limit * 3, 100)}"}, quote_via=quote)
    try:
        got = _ask(fetcher, f"search/biblio?{asked}")
    except Blocked as b:
        if b.gone:
            return []
        raise
    found: dict[str, Found] = {}
    for doc in got:
        f = _found(doc)
        if f and PAGE.fullmatch(f.url) and not shut.shut(f.url):
            found.setdefault(str(doc.get("@family-id") or f.url), f)
    return list(found.values())[:limit]


def read(fetcher: Fetcher, url: str) -> str | None:
    """그 특허의 제목과 한 줄. 이 곳의 주소가 아니거나 열쇠가 없으면 None."""
    doc = _one(fetcher, url)
    found = doc and _found(doc)
    if doc and not found:
        raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", SITE)
    return found.line if found else None


def content(fetcher: Fetcher, url: str) -> tuple[str, str] | None:
    """그 특허의 요약. 부르는 쪽이 판정에만 쓰고 버린다."""
    doc = _one(fetcher, url, recent=True)
    return doc and ("특허 요약", " ".join(_text(p) for p in _many(_english(doc.get("abstract")).get("p"))))


def _one(fetcher: Fetcher, url: str, recent: bool = False) -> dict | None:
    m = PAGE.fullmatch(url)
    if not m or not ready():
        return None
    if shut.shut(url):  # 묻는 주소의 모양이 화면 주소와 달라 받기에서 알아보지 못한다
        raise Blocked("blocked_rate", shut.REFUSED, SITE)
    got = next(_ask(fetcher, f"publication/docdb/{'.'.join(m.groups())}/biblio", recent), None)
    if got is None:
        raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", SITE)
    return got


def _ask(fetcher: Fetcher, path: str, recent: bool = False) -> Iterator[dict]:
    """답에 든 특허 기록(exchange-document)들."""
    try:
        got = json.loads(fetcher.get(f"{ops_access.SERVICES}/published-data/{path}", "application/json", recent).text)
        world = got["ops:world-patent-data"]
        if "ops:biblio-search" in world:
            world = world["ops:biblio-search"]["ops:search-result"]
        groups = _many(world["exchange-documents"])
    except (ValueError, KeyError, TypeError):
        raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", SITE) from None
    return (doc for g in groups for doc in _many(g.get("exchange-document")))


def _found(doc: dict) -> Found | None:
    """제목이나 번호가 없는 것(보여 줄 수 없다고 한 자리)은 None."""
    about = doc.get("bibliographic-data")
    about = about if isinstance(about, dict) else {}
    title = " ".join(_text(_english(about.get("invention-title"))).split())[:300]
    number = "".join(str(doc.get(k) or "") for k in ("@country", "@doc-number", "@kind"))
    if not title or not number:
        return None
    reference = about.get("publication-reference")
    ids = _many(reference.get("document-id")) if isinstance(reference, dict) else []
    day = next((d for i in ids if re.fullmatch(r"\d{8}", d := _text(i.get("date")))), "")
    day = f"{day[:4]}-{day[4:6]}-{day[6:]}" if day else "날짜 모름"
    return Found(title, PREFIX + number, line(title, f"특허 {number} {day}, {CREDIT}"), SITE)


def _many(value: object) -> list[dict]:
    """BadgerFish 는 하나면 그대로, 여럿이면 목록으로 준다."""
    return [v for v in (value if isinstance(value, list) else [value]) if isinstance(v, dict)]


def _english(value: object) -> dict:
    """여러 말로 적힌 것 가운데 영어. 없으면 처음 것."""
    all_of = _many(value)
    return next((v for v in all_of if v.get("@lang") == "en"), all_of[0] if all_of else {})


def _text(value: object) -> str:
    return str(value.get("$") or "") if isinstance(value, dict) else ""
