"""Hugging Face 의 자료 모음과 모델 모음 (공개 API, 가입 없음). 화면 주소는 huggingface.co/(datasets/)소유자/이름 이다.

받으려면 가입이나 신청이 필요한 것(gated)은 검색에서 뺀다. 키 없이 IP 마다 5분에 500번까지다(docs/hub/rate-limits, 2026-12-22 확인).
"""
import json
import re
from dataclasses import dataclass
from urllib.parse import quote, urlencode

from . import Blocked, Fetcher, Found, line, shut

HOST = "https://huggingface.co"
SITE = "huggingface.co"
_OTHER = "docs|blog|papers|spaces|api|collections|learn|organizations|tasks|datasets|posts|buckets"  # 모델이 아닌 곳
PAGE = re.compile(rf"https://huggingface\.co/(?:(datasets)/|(?!(?:{_OTHER})/))([\w.-]+/[\w.-]+?)/?", re.A)
WANT = {"datasets": ("gated", "description"), "models": ("gated", "pipeline_tag", "cardData")}


@dataclass(frozen=True)
class Shelf:
    kind: str  # datasets 또는 models
    SITE: str = SITE

    def search(self, fetcher: Fetcher, query: str, limit: int) -> list[Found]:
        """이름으로 찾는다. 많이 받은 것부터."""
        asked = [("search", query[:200]), ("limit", limit), ("sort", "downloads"), ("direction", -1), *_expand(self.kind)]
        got = _json(fetcher, f"{HOST}/api/{self.kind}?{urlencode(asked)}")
        if not isinstance(got, list):
            raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", SITE)
        found = [_found(self.kind, x) for x in got if isinstance(x, dict) and x.get("gated") is False]
        return shut.keep([f for f in found if PAGE.fullmatch(f.url)])


def paper_repos(fetcher: Fetcher, query: str, limit: int) -> list[Found]:
    """그 말로 찾은 논문들에 이어진 GitHub 저장소. 한 줄에는 논문의 제목을 적는다."""
    from . import github

    got = _json(fetcher, f"{HOST}/api/papers/search?{urlencode({'q': query[:200], 'limit': limit})}")
    if not isinstance(got, list):
        raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", SITE)
    papers = [p.get("paper") or p for p in got if isinstance(p, dict)]
    # 막은 논문에 이어진 저장소는 저장소의 주소를 적지 않았어도 뺀다
    papers = [p for p in papers if isinstance(p, dict) and not shut.shut(f"https://arxiv.org/abs/{p.get('id') or ''}")]
    linked = [(m[1], str(p.get("title") or "")) for p in papers if (m := github.PAGE.fullmatch(str(p.get("githubRepo") or "")))]
    return shut.keep([Found(repo.rpartition("/")[2][:300], f"https://github.com/{repo}", line(repo, title), github.SITE) for repo, title in linked
                      if not fetcher.leads_to_shut(f"https://github.com/{repo}")])


DATASETS, MODELS = Shelf("datasets"), Shelf("models")


def read(fetcher: Fetcher, url: str) -> str | None:
    """이름과 한 줄. 자료나 모델의 첫 화면이 아니면 None."""
    m = PAGE.fullmatch(url)
    if not m:
        return None
    kind = m[1] or "models"
    got = _json(fetcher, f"{HOST}/api/{kind}/{quote(m[2])}?{urlencode(_expand(kind))}")
    if not isinstance(got, dict):
        raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", SITE)
    return _found(kind, got).line


def content(fetcher: Fetcher, url: str) -> tuple[str, str] | None:
    """그 자료나 모델의 README(카드)."""
    return ("README", fetcher.get(f"{url.rstrip('/')}/raw/main/README.md", "text/plain").text) if PAGE.fullmatch(url) else None


def license(fetcher: Fetcher, url: str) -> tuple[str, str] | None:
    """(카드에 적힌 라이선스 이름, 화면 주소). 적혀 있지 않으면 None."""
    m = PAGE.fullmatch(url)
    if not m:
        return None
    got = _json(fetcher, f"{HOST}/api/{m[1] or 'models'}/{quote(m[2])}?{urlencode([('expand[]', 'cardData')])}")
    said = ((got.get("cardData") if isinstance(got, dict) else None) or {}).get("license")
    names = [str(x) for x in (said if isinstance(said, list) else [said]) if x]
    return (", ".join(names)[:60], url) if names else None


def facts(fetcher: Fetcher, url: str) -> dict:
    """신청이 필요한가(gated)와 크기. 모델은 파일마다의 크기(siblings), 자료는 올린 것 전부의 크기(usedStorage)."""
    kind, name = PAGE.fullmatch(url).groups()
    asked = [("expand[]", "gated"), ("expand[]", "usedStorage")] if kind else [("blobs", "true")]
    got = _json(fetcher, f"{HOST}/api/{kind or 'models'}/{quote(name)}?{urlencode(asked)}")
    return got if isinstance(got, dict) else {}


def _expand(kind: str) -> list[tuple[str, str]]:
    return [("expand[]", w) for w in WANT[kind]]


def _found(kind: str, x: dict) -> Found:
    full, card = str(x.get("id") or ""), x.get("cardData") or {}
    about = (x.get("description") or "").partition("… See the full description")[0] if kind == "datasets" else \
        ", ".join(str(v) for v in (x.get("pipeline_tag"), card.get("license")) if v)
    needs = "받으려면 신청 필요" if x.get("gated") else None
    return Found(full.rpartition("/")[2][:300], f"{HOST}/{'datasets/' if kind == 'datasets' else ''}{full}",
                 line(full, " ".join(about.split())[:250], needs), SITE)


def _json(fetcher: Fetcher, url: str):
    try:
        return json.loads(fetcher.get(url, "application/json").text)
    except ValueError:
        raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", SITE) from None
