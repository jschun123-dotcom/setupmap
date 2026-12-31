"""평가 때만 넣는 막는 주소 목록 (이슈 #467). 비어 있으면 아무 일도 하지 않는다.

    FOGMAP_BLOCK_URLS="github.com/누구/저장소, pypi.org/project/이름, 누리집.org"     쉼표나 빈칸으로 이음

- 적은 주소와 그 아래를 모두 막는다. 사이트 이름만 적으면 그 아래 이름(docs.누리집.org)까지다. 저장소는 첫 화면의 주소로 적는다.
- 같은 것을 여는 다른 주소(API, raw, 묶음 파일, 논문의 PDF)도 화면 주소로 바꾸어 견준다.
- 목록은 정답이다. 로그, 오류 글, 사건 기록에 적지 않는다. 막은 까닭도 여느 거절과 같은 글로 남긴다.
"""
import re
from functools import lru_cache
from urllib.parse import parse_qsl, unquote

import httpx

from ...settings import load

REFUSED = "사이트가 열어 주지 않음(403)"
LAYERS = 10  # 퍼센트를 겹쳐 적은 것을 푸는 횟수의 위. 이보다 겹친 주소는 어디를 여는지 모르는 것으로 보고 열지 않는다
UNNAMED = "알 수 없음"  # 막은 곳의 사이트 이름 대신 적는 말
_SAME = tuple((re.compile(like), to) for like, to in (
    (r"^api\.github\.com/repos/|^raw\.githubusercontent\.com/|^codeload\.github\.com/", "github.com/"),
    (r"^(github\.com/[^/]+/[^/]+?)\.git(?=/|$)", r"\1"),
    (r"^huggingface\.co/api/models/", "huggingface.co/"), (r"^huggingface\.co/api/", "huggingface.co/"), (r"^huggingface\.co/papers/", "arxiv.org/abs/"),
    (r"^pypi\.org/pypi/", "pypi.org/project/"), (r"^registry\.npmjs\.org/", "npmjs.com/package/"),
    (r"^api\.openalex\.org/works/", "openalex.org/"), (r"^dx\.doi\.org/", "doi.org/"),
    (r"^doi\.org/10\.48550/arxiv\.|^(?:export\.)?arxiv\.org/(?:abs|pdf|html)/", "arxiv.org/abs/"),
    (r"^(arxiv\.org/abs/.+?)(?:v\d+)?(?:\.pdf)?$", r"\1"),
    (r"^doi\.org/10\.5281/zenodo\.|^zenodo\.org/(?:api/)?records?/", "zenodo.org/records/")))


class TooDeep(ValueError):
    """LAYERS 번을 풀어도 더 풀리는 글."""


def shut(url: str | None) -> bool:
    """막은 곳의 주소인가. 다른 주소 속에 든 것(웹 보관소)도 본다. 검색어는 보지 않는다."""
    if not url or not (listed := entries()):
        return False
    try:
        ways, asked = _ways(url)
    except TooDeep:
        return True
    except (ValueError, httpx.InvalidURL):
        return False  # 보낼 수도 없는 주소
    return any(want <= asked and (f"/{e}/" in f"/{way}/" or "/" not in e and f".{e}/" in f"{way}/") for e, want in listed for way in ways)


def keep(found: list) -> list:
    """찾은 것(Found) 가운데 막지 않은 것."""
    return [f for f in found if not shut(f.url)]


def repo(url: str) -> str | None:
    """목록이 있을 때, 그 주소가 여는 GitHub 저장소(누구/이름). 목록이 비었거나 저장소가 아니면 None."""
    if not entries():
        return None
    try:
        parts = _ways(url)[0][-1].split("/")
    except (ValueError, httpx.InvalidURL):
        return None
    return "/".join(parts[1:3]) if parts[0] == "github.com" and len(parts) > 2 else None


def entries() -> tuple[tuple[str, frozenset], ...]:
    """(사이트와 경로, 물음표 뒤의 칸들)"""
    return _read(load().block_urls)


@lru_cache(maxsize=4)
def _read(text: str) -> tuple[tuple[str, frozenset], ...]:
    out = []
    for n, one in enumerate((x for x in re.split(r"[\s,]+", text) if x), 1):
        try:
            ways, asked = _ways(one)
        except (ValueError, httpx.InvalidURL):
            ways, asked = [""], frozenset()
        if "." not in ways[-1].partition("/")[0]:  # 조용히 넘기면 막은 줄 알고 평가를 돌린다. 적힌 글은 알리지 않는다
            raise RuntimeError(f"막는 주소 목록의 {n}번째를 읽을 수 없음")
        out.append((ways[-1], asked))
    return tuple(out)


def _ways(url: str) -> tuple[list[str], frozenset]:
    """(사이트와 경로를 읽는 법들, 물음표 뒤의 칸들). 대소문자, www, 겹친 빗금과 끝의 빗금, 사이트 끝의 점은 보지 않는다.
    보낼 때와 같은 httpx 가 점 구간을 푼 것에서 시작한다. 퍼센트로 적은 점과 빗금은 받는 쪽이 풀기도 하고 두기도 하므로 둘 다 본다. 끝의 것이 푼 것이다."""
    sent = httpx.URL(url if "://" in url else f"https://{url}")
    host, path = sent.raw_host.decode().rstrip("."), sent.raw_path.decode().partition("?")[0]
    return [_screen("/".join([host, *way])) for way in steps(unwrap(path))], frozenset(parse_qsl(sent.query.decode().lower(), keep_blank_values=True))


def unwrap(text: str, errors: str = "replace") -> str:
    """퍼센트로 적은 것을 더 풀리지 않을 때까지 푼 글. 너무 겹쳐 적었으면 TooDeep."""
    for _ in range(LAYERS + 1):
        before, text = text, unquote(text, errors=errors)
        if text == before:
            return text
    raise TooDeep("퍼센트를 너무 겹쳐 적음")


def steps(path: str) -> tuple[list[str], list[str]]:
    """푼 경로의 구간들을 (적힌 대로, '..'까지 푼 것)으로. 겹친 빗금과 '.'은 빼고, 거꾸로 된 빗금은 빗금으로 본다. robots 견줌(polite.py)도 쓴다."""
    written = [x for x in path.replace("\\", "/").split("/") if x not in ("", ".")]
    solved: list[str] = []
    for x in written:
        solved = solved[:-1] if x == ".." else [*solved, x]
    return written, solved


def _screen(text: str) -> str:
    """같은 것을 여는 다른 주소를 화면 주소로."""
    text = re.sub(r"(^|/)www\.", r"\1", text.lower())
    for like, to in _SAME:
        text = like.sub(to, text)
    if text.startswith("pypi.org/project/"):
        text = "pypi.org/project/" + re.sub(r"[-_.]+", "-", text.removeprefix("pypi.org/project/"))
    return text
