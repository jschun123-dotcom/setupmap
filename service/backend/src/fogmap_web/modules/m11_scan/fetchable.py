"""꾸러미가 아닌 부품을 쓰는 사람의 컴퓨터에서 명령 한 번으로 받을 수 있는지 (M11, 이슈 #399). 여기서는 묻기만 하고 받지 않는다.

    look(주소들) → {"ok", "code", "why", ...}     검사(scans.run_next) 때 한 번 묻고 부품 목록(sbom)의 "fetch" 에 함께 남긴다
    받는 일은 내려받은 묶음의 fetch.py(m10_setups/fetch_items.py)가 한다

받는 곳은 넷이다. 로그인 없이 받게 해 둔 공개 주소가 있고, 라이선스와 크기를 물어볼 수 있는 곳만 넣었다 [확인, 2026-12-24 실제 응답].
    GitHub        커밋과 그 파일 목록의 해시(tree). 받는 쪽이 목록을 다시 셈해 파일마다 견준다
    Hugging Face  커밋과 파일마다의 해시(큰 파일은 sha256, 나머지는 git 의 blob 번호)
    Zenodo        파일마다의 md5
    arXiv         해시를 주지 않는다. 판 번호만 고정한다. robots.txt 는 /pdf 를 열어 두고 15초 간격을 바란다
받지 않는 까닭(code): login 로그인·신청·결제, license 라이선스를 모름, size 상한을 넘음, page 받을 파일이 정해진 곳이 아님, unchecked 확인하지 못함.
라이선스는 이름이 적혀 있는지만 본다. 써도 되는지는 판단하지 않는다(법 해석이라 사람이 원문을 본다).
"""
import re
from urllib.parse import quote, urlsplit

import httpx

from ...integrations.sources import github, huggingface, openalex, shut
from . import service as scan

LIMIT_MB = 500  # 한 항목의 상한. 시작값 [추론]
MOST_FILES = 200  # 한 항목의 파일 수. 시작값 [추론]
MOST_ASKED = 5  # 한 부품에서 물어보는 주소 수
SHA1 = re.compile(r"[0-9a-f]{40}")
_ARXIV_ID = r"(\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(v\d+)?"
ARXIV = re.compile(rf"https?://(?:www\.)?arxiv\.org/(?:abs|pdf|html)/{_ARXIV_ID}(?:\.pdf)?/?")
ARXIV_DOI = re.compile(rf"https?://(?:dx\.)?doi\.org/10\.48550/arxiv\.{_ARXIV_ID}/?", re.I)
ZENODO = re.compile(r"https?://(?:www\.)?zenodo\.org/records?/(\d+)/?|https?://(?:dx\.)?doi\.org/10\.5281/zenodo\.(\d+)/?", re.I)
LOGIN_HOSTS = {"kaggle.com": "Kaggle"}  # 받으려면 가입이 드는 곳
UNCHECKED = {"ok": False, "code": "unchecked", "why": "받을 수 있는지 아직 확인하지 못함"}


def look(urls: list[str]) -> dict:
    """그 부품을 연 주소들 가운데 받을 수 있는 첫 곳. 없으면 처음 만난 까닭. 묻지 못해도 검사를 막지 않는다."""
    refused = None
    with scan.client_of() as client:
        for url in urls[:MOST_ASKED]:
            try:
                found = _look(client, url)
            except (scan.NotRun, httpx.HTTPError):
                found = UNCHECKED
            if found and found["ok"]:
                return found
            refused = refused or found
    return refused or _no("page", "받을 파일이 정해져 있지 않은 쪽(소개나 설명, 자료 화면)")


def _look(client: httpx.Client, url: str) -> dict | None:
    if shut.shut(url):  # 논문 목록이 막은 논문의 받는 곳을 알려 줄 때도
        return _no("page", "자료를 찾을 수 없음(지워졌거나 비공개)")
    if m := github.PAGE.fullmatch(url):
        return _github(client, m[1])
    if m := huggingface.PAGE.fullmatch(url):
        return _huggingface(client, m[1], m[2])
    if m := ZENODO.fullmatch(url):
        return _zenodo(client, m[1] or m[2])
    if m := ARXIV.fullmatch(url) or ARXIV_DOI.fullmatch(url):
        return _arxiv(client, m[1], m[2])
    if m := openalex.PAGE.fullmatch(url):
        return _openalex(client, m[1])
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    return _no("login", f"{LOGIN_HOSTS[host]} 에 가입해야 받을 수 있음") if host in LOGIN_HOSTS else None


def _no(code: str, why: str) -> dict:
    return {"ok": False, "code": code, "why": why}


def _yes(kind: str, folder: str, source: str, terms: str, size: int | None, **how) -> dict:
    """size 는 바이트. 모르면 None 이고 받는 쪽이 상한에서 멈춘다."""
    if size is not None and size > LIMIT_MB * 1_000_000:
        return _no("size", f"크기가 {size / 1_000_000:,.0f}MB 라 한 항목의 상한 {LIMIT_MB}MB 를 넘음")
    if len(how.get("files", ())) > MOST_FILES:
        return _no("size", f"파일이 {len(how['files']):,}개라 한 항목의 상한 {MOST_FILES}개를 넘음")
    return {"ok": True, "code": "ok", "why": "", "kind": kind, "folder": re.sub(r"[^A-Za-z0-9._-]+", "-", folder)[:100].rstrip(".-"),
            "source": source, "license": terms[:100], "size": size, **how}


def _unknown_terms(said: object) -> dict | None:
    """라이선스 이름이 없거나 이름을 알 수 없는 조건이면 받지 않는 까닭."""
    if not said:
        return _no("license", "라이선스가 적혀 있지 않아 받아도 되는지 모름")
    return _no("license", "이름을 알 수 없는 조건이라 원문을 먼저 봐야 함") if str(said).lower() in ("noassertion", "other", "unknown") else None


def _github(client: httpx.Client, repo: str) -> dict:
    got = scan._json(client, "GET", f"https://api.github.com/repos/{repo}")
    if got is None or got.get("private"):
        return _no("page", "저장소를 찾을 수 없음(지워졌거나 비공개)")
    terms = (got.get("license") or {}).get("spdx_id")
    if refused := _unknown_terms(terms):
        return refused
    now = github.PAGE.fullmatch(f"https://github.com/{got.get('full_name')}")
    head = scan._json(client, "GET", f"https://api.github.com/repos/{repo}/branches/{quote(str(got.get('default_branch')), safe='/')}")
    last = (head or {}).get("commit") or {}
    commit, tree = last.get("sha"), ((last.get("commit") or {}).get("tree") or {}).get("sha")
    if not now or not all(SHA1.fullmatch(str(x)) for x in (commit, tree)):
        return UNCHECKED
    size = got.get("size")  # KB, 압축된 저장소 전체. 풀린 크기는 다르고(62MB 라고 적힌 것이 119MB, 2026-12-24) 받는 쪽이 목록에서 다시 본다
    return _yes("repo", f"github-{now[1]}", f"https://github.com/{now[1]}", terms, size * 1000 if isinstance(size, int) else None,
                commit=commit, tree=tree, repo=now[1])


def _huggingface(client: httpx.Client, kind: str | None, name: str) -> dict:
    got = scan._json(client, "GET", f"{huggingface.HOST}/api/{kind or 'models'}/{quote(name)}?blobs=true")
    if got is None or got.get("private") or got.get("disabled"):
        return _no("page", "자료를 찾을 수 없음(지워졌거나 비공개)")
    if got.get("gated") is not False:
        return _no("login", "받으려면 로그인하고 조건에 동의하거나 신청해야 함")
    said = (got.get("cardData") or {}).get("license")
    names = said if isinstance(said, list) else [said]
    if refused := next((no for x in names or [None] if (no := _unknown_terms(x))), None):  # 하나라도 모르는 조건이면 받지 않는다
        return refused
    terms = ", ".join(str(x) for x in names)
    commit, page = str(got.get("sha")), f"{huggingface.HOST}/{'datasets/' if kind else ''}{name}"
    files = [{"path": s["rfilename"], "url": f"{page}/resolve/{commit}/{quote(s['rfilename'])}", "size": s.get("size"),
              "hash": f"sha256:{s['lfs']['sha256']}" if s.get("lfs") else f"git:{s.get('blobId')}"} for s in got.get("siblings") or []]
    if not SHA1.fullmatch(commit) or not files or any(f["hash"] == "git:None" for f in files):
        return UNCHECKED
    return _yes("data" if kind else "model", f"huggingface-{kind or 'models'}-{name}", page, terms, _total(files), commit=commit, files=files)


def _zenodo(client: httpx.Client, number: str) -> dict:
    got = scan._json(client, "GET", f"https://zenodo.org/api/records/{number}")
    if got is None:
        return _no("page", "자료를 찾을 수 없음(지워졌거나 비공개)")
    about = got.get("metadata") or {}
    if about.get("access_right") != "open":
        return _no("login", "모두에게 열린 자료가 아니라 신청하거나 기다려야 함")
    if refused := _unknown_terms((about.get("license") or {}).get("id")):
        return refused
    base = f"https://zenodo.org/api/records/{int(got['id'])}/files"
    files = [{"path": f["key"], "url": f"{base}/{quote(f['key'], safe='')}/content", "size": f.get("size"), "hash": f.get("checksum")}
             for f in got.get("files") or []]
    if not files or any(not re.fullmatch(r"md5:[0-9a-f]{32}", str(f["hash"])) for f in files):
        return UNCHECKED
    paper = (about.get("resource_type") or {}).get("type") == "publication"
    return _yes("paper" if paper else "data", f"zenodo-{int(got['id'])}", f"https://zenodo.org/records/{int(got['id'])}", about["license"]["id"], _total(files), files=files)


def _arxiv(client: httpx.Client, number: str, version: str | None) -> dict:
    """공식 목록(OAI-PMH)에 판과 라이선스가 있다. 이 목록의 크기는 원고의 것이라 쓰지 않는다."""
    got = scan._get(client, f"https://oaipmh.arxiv.org/oai?verb=GetRecord&identifier=oai:arXiv.org:{number}&metadataPrefix=arXivRaw")
    if got.status_code != 200:
        return UNCHECKED
    versions = re.findall(r'<version version="(v\d+)">', got.text)
    if not versions:
        return _no("page", "arXiv 에서 그 논문을 찾을 수 없음")
    if version and version not in versions:
        return _no("unchecked", f"적힌 판({version})을 arXiv 의 목록에서 확인하지 못함")  # 다른 판으로 바꿔 받지 않는다
    terms = _arxiv_terms(re.search(r"<license>([^<]*)</license>", got.text))
    if refused := _unknown_terms(terms):
        return refused
    at = f"{number}{version or versions[-1]}"
    return _yes("paper", f"arxiv-{at}", f"https://arxiv.org/abs/{at}", terms, None,
                files=[{"path": f"{at.replace('/', '-')}.pdf", "url": f"https://arxiv.org/pdf/{at}", "size": None, "hash": None}])


def _arxiv_terms(said: re.Match | None) -> str | None:
    url = said[1].strip() if said else ""
    if "arxiv.org/licenses/" in url:
        return "arXiv 기본 조건(누구나 읽음, 다시 나눠 주기는 안 됨)"
    if m := re.search(r"creativecommons\.org/licenses/([a-z-]+)/([\d.]+)", url):
        return f"CC-{m[1].upper()}-{m[2]}"
    return "CC0-1.0" if "creativecommons.org/publicdomain/zero" in url else None


def _openalex(client: httpx.Client, number: str) -> dict:
    """논문 목록의 기록에서 누구나 받는 곳(arXiv, Zenodo)을 찾는다. 출판사의 파일은 조건을 확인하지 못해 받지 않는다."""
    got = scan._json(client, "GET", f"{openalex.API}/{number}?select=id,open_access,locations")
    if got is None:
        return _no("page", "논문 목록에서 그 논문을 찾을 수 없음")
    refused = None
    for url in dict.fromkeys(u for place in got.get("locations") or [] for u in (place.get("landing_page_url"), place.get("pdf_url"))):
        if not url or not (ARXIV.fullmatch(url) or ARXIV_DOI.fullmatch(url) or ZENODO.fullmatch(url)):
            continue
        try:
            found = _look(client, url)
        except (scan.NotRun, httpx.HTTPError):  # 한 곳을 묻지 못해도 다음 곳을 본다
            found = UNCHECKED
        if found["ok"]:
            return found
        refused = refused or found
    if refused:
        return refused
    if not (got.get("open_access") or {}).get("is_oa"):
        return _no("login", "무료로 여는 곳을 찾지 못함(구독이나 결제가 필요할 수 있음)")
    return _no("license", "무료로 볼 수 있지만 자동으로 받아도 되는 조건을 확인하지 못함")


def _total(files: list[dict]) -> int | None:
    sizes = [f["size"] for f in files]
    return sum(sizes) if all(isinstance(s, int) for s in sizes) else None
