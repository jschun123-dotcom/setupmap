"""GitHub 저장소 (공개 API). 화면 주소는 github.com/… 이다.

API 는 열쇠 없이 IP 마다 검색 1분 10번, 읽기 1시간 60번이고 둘을 따로 센다(docs.github.com/rest, 2026-12-23 확인). 그래서 찾기에만 API 를
쓰고, 저장소 하나를 여는 것은 그 저장소의 파일을 raw.githubusercontent.com 에서 받는 것으로 한다. 이곳은 API 횟수에 넣는다는 말이
공식 문서에 없지만 따로 제한이 있다(github.blog/changelog/2025-05-08). 숫자는 알려 주지 않아 거절하면 그때 멈춘다.
"""
import json
import re
from urllib.parse import urlencode

from . import Blocked, Fetcher, Found, line, shut

API = "https://api.github.com"
SITE = "github.com"
RAW = "https://raw.githubusercontent.com"
READMES = ("README.md", "README.rst", "readme.md")
LICENSES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING")
PAGE = re.compile(r"https://github\.com/([A-Za-z0-9-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?")
_TITLE = re.compile(r"^#\s+(.+?)\s*#*$|^(?!\s*[#<!\[=.-])(\S.*)\n(?:={3,}|-{3,})\s*$", re.M)


def search(fetcher: Fetcher, query: str, limit: int) -> list[Found]:
    got = _json(fetcher, f"{API}/search/repositories?{urlencode({'q': query[:200], 'per_page': limit})}")
    return shut.keep([_found(r) for r in got.get("items") or [] if r.get("full_name")])


def read(fetcher: Fetcher, url: str, known: str | None = None) -> str | None:
    """그 저장소의 이름과 한 줄. 저장소 첫 화면이 아니면 None. known: 검색이 이미 알려 준 이름과 한 줄."""
    m = PAGE.fullmatch(url)
    if not m:
        return None
    try:
        text = _readme(fetcher, m[1])
    except Blocked as b:
        if not b.gone:
            raise
        return _found(_json(fetcher, f"{API}/repos/{m[1]}")).line  # README 가 없는 저장소만 API 로
    if known and known.split(" - ")[0].lower() == m[1].lower():
        return known
    title = _TITLE.search(text)
    return line(m[1], re.sub(r"<[^>]*>|!?\[([^\]]*)\]\([^)]*\)", r"\1", title[1] or title[2])[:200] if title else None)


def content(fetcher: Fetcher, url: str) -> tuple[str, str] | None:
    """그 저장소의 README."""
    m = PAGE.fullmatch(url)
    return m and ("README", _readme(fetcher, m[1]))


def license(fetcher: Fetcher, url: str) -> tuple[str, str] | None:
    """(라이선스 이름, 읽은 파일의 화면 주소). 첫 폴더에 라이선스 파일이 없으면 None."""
    m = PAGE.fullmatch(url)
    for name in LICENSES if m else ():
        try:
            text = fetcher.get(f"{RAW}/{m[1]}/HEAD/{name}", "text/plain").text
        except Blocked as b:
            if not b.gone:
                raise
            continue
        return license_name(text), f"https://github.com/{m[1]}/blob/HEAD/{name}"
    return None


def upkeep(fetcher: Fetcher, url: str) -> tuple[bool, str | None]:
    """(보관된 저장소인가, 마지막으로 바뀐 때). API 한 번."""
    got = _json(fetcher, f"{API}/repos/{PAGE.fullmatch(url)[1]}")
    return got.get("archived") is True, got.get("pushed_at")


OWN_TERMS = "이름을 알 수 없는 조건"


def license_name(text: str) -> str:
    """라이선스 글의 이름. 흔한 것만 알아보고, 모르면 OWN_TERMS."""
    text = " ".join(text.split()).lower()
    head = text[:600]
    # GPL 의 본문에는 LGPL 과 AGPL 의 이름도 나오므로 가장 먼저 나온 이름을 쓴다
    first = min(((head.find(said), short) for said, short in (
        ("gnu affero general public license", "AGPL"), ("gnu lesser general public license", "LGPL"),
        ("gnu general public license", "GPL")) if said in head), default=None)
    if first:
        version = re.search(r"version (\d(?:\.\d)?)", head)
        return first[1] + (f"-{version[1] if '.' in version[1] else version[1] + '.0'}" if version else "")
    if "apache license" in head:
        return "Apache-2.0" if "version 2.0" in head else OWN_TERMS
    if "mozilla public license" in head:
        return "MPL-2.0" if "2.0" in head else OWN_TERMS
    if "permission is hereby granted, free of charge" in text:
        return "MIT"
    if "redistribution and use in source and binary forms" in text:
        return "BSD-3-Clause" if "neither the name" in text else "BSD-2-Clause"
    if "permission to use, copy, modify, and/or distribute this software" in text:
        return "ISC"
    if "this is free and unencumbered software" in text:
        return "Unlicense"
    if "cc0 1.0" in head:
        return "CC0-1.0"
    if "creative commons" in head or "attribution" in head and "international" in head:
        kinds = [short for said, short in (("noncommercial", "NC"), ("noderivatives", "ND"), ("sharealike", "SA")) if said in head]
        return "-".join(["CC-BY", *kinds])
    return OWN_TERMS


def _readme(fetcher: Fetcher, repo: str) -> str:
    for n, name in enumerate(READMES, 1):
        try:
            return fetcher.get_once(f"{RAW}/{repo}/HEAD/{name}", "text/plain").text
        except Blocked as b:
            if n == len(READMES) or not b.gone:
                raise


def _found(repo: dict) -> Found:
    full = repo.get("full_name") or ""
    return Found(full.rpartition("/")[2][:300], f"https://github.com/{full}", line(full, repo.get("description")), SITE, _facts(repo))


def _facts(repo: dict) -> tuple[str, ...]:
    """답에 함께 온 라이선스, 마지막으로 고친 날, 보관 여부. 답에 없는 것은 적지 않는다. 라이선스가 없다고 온 것은 빈 이름으로 적는다."""
    out = []
    if "license" in repo:
        said = repo["license"] or {}
        name = said.get("spdx_id")
        out.append(f"license:{OWN_TERMS if said and name in (None, '', 'NOASSERTION') else name or ''}")
    if re.match(r"\d{4}-\d{2}-\d{2}T", str(repo.get("pushed_at"))):
        out.append(f"pushed:{repo['pushed_at'][:10]}")
    return (*out, "archived:") if repo.get("archived") is True else tuple(out)


def _json(fetcher: Fetcher, url: str) -> dict:
    try:
        got = json.loads(fetcher.get(url, "application/vnd.github+json").text)
    except ValueError:
        got = None
    if not isinstance(got, dict):
        raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", SITE)
    return got
