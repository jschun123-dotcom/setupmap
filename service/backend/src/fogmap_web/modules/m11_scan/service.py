"""띄워 보기 검사 (M11, FR-062·065): 부품 목록(SBOM), 공개 취약점, 관리 상태.

    result = examine(주소)          인터넷만 쓴다. DB 도 언어 모델도 부르지 않는다
    record(db, setup_id, candidate_id, result, sbom_ref)

- 취약점은 OSV 에, 부품 목록은 PyPI·npm·GitHub 공개 API 에 묻는다. 관리 상태는 조사 엔진의 health 를 쓴다.
- 취약점 조회와 관리 점검 가운데 하나라도 돌지 못하면 NotRun 이고 결과를 남기지 않는다. 그 부품은 "검사 전"으로 남아 G5 가 막는다.
- 몇 점 아래가 불통과인지는 정해진 값이 없어 점수만 남긴다. 불통과는 취약점이 나온 때뿐이다.
"""
import logging
import math
import re
import time
from dataclasses import dataclass, field
from urllib.parse import quote, unquote, urlsplit

import httpx

from ... import layers
from ...db import Db, now
from ...integrations import engine_home
from ...integrations.sources import shut
from ...integrations.sources.polite import GITHUB_RESERVE, SENDABLE
from ...settings import load

OSV = "https://api.osv.dev/v1/querybatch"
AGENT = {"User-Agent": "setup-check/1.0 (unauthenticated)", "Accept": "application/json"}
TIMEOUT = 30
MAX_PACKAGES = 1000  # OSV 한 번에 묻는 수
NAME = {"pypi": re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?"),
        "npm": re.compile(r"(?:@[a-z0-9~-][a-z0-9._~-]*/)?[a-z0-9~-][a-z0-9._~-]*")}
VERSION = re.compile(r"[0-9][0-9A-Za-z.!+_-]*")

log = logging.getLogger(__name__)
transport: httpx.BaseTransport | None = None  # 시험이 가짜 서버로 바꾸는 자리


class NotRun(Exception):
    """검사가 돌지 못함. 문구는 로그에만 쓴다."""


@dataclass
class Result:
    passed: bool
    vulnerable: bool
    note: str | None  # 불통과 이유, 또는 통과했지만 알아 둘 것
    maintained: float | None
    sbom: dict = field(default_factory=dict)


def client_of() -> httpx.Client:
    """꾸러미 정보를 묻는 손님. 옮겨 가는 걸음마다 막은 곳인지 다시 본다."""
    return httpx.Client(timeout=TIMEOUT, headers=AGENT, transport=transport, follow_redirects=True, event_hooks={"request": [_refuse_shut]})


def _refuse_shut(request: httpx.Request) -> None:
    if shut.shut(str(request.url)):
        raise httpx.RequestError(shut.REFUSED)


def package_of(url: str | None) -> tuple[str, str] | None:
    """주소가 PyPI·npm 꾸러미 화면이면 (저장소, 이름)."""
    try:
        parts = urlsplit(url or "")
        host, path = (parts.hostname or "").lower(), [unquote(p) for p in parts.path.split("/") if p]
    except ValueError:
        return None
    if host in ("pypi.org", "www.pypi.org") and len(path) >= 2 and path[0] in ("project", "pypi"):
        found = ("pypi", path[1])
    elif host in ("www.npmjs.com", "npmjs.com") and len(path) >= 2 and path[0] == "package":
        found = ("npm", "/".join(path[1:3]) if path[1].startswith("@") else path[1])
    else:
        return None
    return found if NAME[found[0]].fullmatch(found[1]) else None


def pypi_page(repo_url: str | None) -> str | None:
    """그 저장소와 이름이 같은 PyPI 꾸러미의 화면 주소. 꾸러미가 스스로 적은 저장소가 같을 때만이다.
    이름만 같은 남의 꾸러미를 깔게 하면 안 된다. 확인하지 못하면 NotRun."""
    repo_of = engine_home.module("health").repo_of
    repo = repo_of(repo_url)
    name = repo[0].rpartition("/")[2] if repo and not repo[1] else ""
    if not NAME["pypi"].fullmatch(name):
        return None
    with client_of() as client:
        info = (_json(client, "GET", f"https://pypi.org/pypi/{quote(name)}/json") or {}).get("info") or {}
    links = [u for u in (*(info.get("project_urls") or {}).values(), info.get("home_page")) if isinstance(u, str)]
    same = any((theirs := repo_of(u.rstrip("/").removesuffix(".git"))) and theirs[0].lower() == repo[0].lower() for u in links)
    return f"https://pypi.org/project/{name}/" if same else None


def pypi_about(name: str) -> tuple[str, str | None] | None:
    """PyPI 에 그 이름의 꾸러미가 있으면 (한 줄 소개, 꾸러미가 스스로 적은 GitHub 저장소 주소). 없는 것은 빈 글과 None. 꾸러미가 없으면 None. 확인하지 못하면 NotRun."""
    with client_of() as client:
        got = _json(client, "GET", f"https://pypi.org/pypi/{quote(name)}/json")
    if got is None:
        return None
    info = got.get("info") or {}
    link = _repo_link([*(info.get("project_urls") or {}).values(), info.get("home_page")])
    return " ".join(str(info.get("summary") or "").split())[:300], link and f"https://github.com/{engine_home.module('health').repo_of(link)[0]}"


def _repo_link(links: list) -> str | None:
    """꾸러미의 정보에 적힌 링크 가운데 저장소의 첫 화면."""
    links = [re.sub(r"^git\+|^git://", lambda m: "" if m.group() == "git+" else "https://", u).rstrip("/") for u in links if isinstance(u, str)]
    repo_of = engine_home.module("health").repo_of
    return next((u for u in links if repo_of(u) and not repo_of(u)[1]), None)


def pypi_license(name: str) -> str | None:
    """꾸러미가 PyPI 에 스스로 적은 라이선스 이름. 적지 않았거나 글 전체를 붙여 두어 이름을 알 수 없으면 None. 확인하지 못하면 NotRun."""
    with client_of() as client:
        info = (_json(client, "GET", f"https://pypi.org/pypi/{quote(name)}/json") or {}).get("info") or {}
    listed = [str(c).rpartition("::")[2].strip() for c in info.get("classifiers") or [] if str(c).startswith("License ::")]
    said = [str(info.get(k) or "").strip() for k in ("license_expression", "license")]
    named = [s for s in said if s and s.upper() != "UNKNOWN" and "\n" not in s and len(s) <= 60]
    return next(iter(named), None) or ", ".join(x for x in listed if x != "OSI Approved")[:60] or None


def best_address(urls: list[str]) -> str | None:
    """연 주소 가운데 검사할 수 있는 것을 고른다: 꾸러미, 저장소, 그 밖의 차례."""
    health = engine_home.module("health")
    return next((u for u in urls if package_of(u)), None) or next((u for u in urls if health.repo_of(u)), None) \
        or (urls[0] if urls else None)


def examine(address: str | None) -> Result:
    health = engine_home.module("health")
    with client_of() as client:
        package = package_of(address)
        repo = health.repo_of(address)
        if package:
            main, repo_url = _package(client, *package)
            parts = [main]
            repo = health.repo_of(repo_url)
        elif repo:
            main, parts = None, _repo_packages(client, repo[0])
        else:
            main, parts = None, []
        found = _vulnerabilities(client, [p["purl"] for p in parts if p["version"]])
        cells = _maintenance(health, client, f"https://github.com/{repo[0]}" if repo else address)
    unknown = sum(not p["version"] for p in parts)
    notes = []
    if not parts:
        notes.append("설치하는 부품이 아니라 취약점을 볼 것이 없음" if not repo else "부품 목록이 비어 있음")
    if unknown:
        notes.append(f"판을 알 수 없는 부품 {unknown}개는 취약점을 묻지 못함")
    if cells["maintained"]["value"] is None:
        notes.append(f"관리 점검 모름: {cells['maintained']['reason']}")
    if cells["archived"]["value"]:
        notes.append("보관된 저장소라 더 고쳐지지 않음")
    if found:
        notes.insert(0, _named(found))
    sbom = {"address": address, "main": main, "packages": parts, "vulnerabilities": found, "maintenance": cells}
    return Result(not found, bool(found), "; ".join(notes)[:1000] or None, cells["maintained"]["value"], sbom)


def _named(found: dict[str, list[str]]) -> str:
    shown = ", ".join(f"{purl} {'·'.join(ids[:3])}" for purl, ids in list(found.items())[:3])
    return f"알려진 취약점이 있는 부품 {len(found)}개: {shown}"


def recheck(sbom: dict) -> Result | None:
    """앞서 통과한 부품을 그때의 판 그대로 취약점만 다시 묻는다. 새로 나온 것이 없으면 None."""
    purls = [p["purl"] for p in sbom.get("packages") or [] if isinstance(p, dict) and p.get("version")]
    if not purls:
        return None
    with client_of() as client:
        found = _vulnerabilities(client, purls)
    if not found:
        return None
    health = ((sbom.get("maintenance") or {}).get("maintained") or {}).get("value")
    return Result(False, True, _named(found)[:1000], health, {**sbom, "vulnerabilities": found})


_aside: tuple[str, float] = ("", 0.0)  # (지금 쓰지 않는 GitHub 열쇠, 다시 쓸 때)


def _key_for(url: str) -> dict[str, str]:
    """GitHub API 에만 보내는 열쇠(있을 때만). 다른 곳으로 옮겨지면 httpx 가 뗀다."""
    key = load().github_token.strip() if url.startswith("https://api.github.com/") else ""
    return {} if not SENDABLE.fullmatch(key) or key == _aside[0] and time.time() < _aside[1] else {"Authorization": f"Bearer {key}"}


def _get(client: httpx.Client, url: str) -> httpx.Response:
    """GitHub 이 열쇠를 받지 않으면(기한이 지남) 한 번 알리고 열쇠 없이. 사람과 함께 쓰는 횟수가 적게 남아도 새로 셀 때까지 열쇠를 쉰다."""
    global _aside
    if shut.shut(url):  # 평가에서 막은 곳은 없는 것과 같다
        return httpx.Response(404, request=httpx.Request("GET", url))
    response = client.get(url, headers=(key := _key_for(url)))
    if not key:
        return response
    left, reset = (response.headers.get(f"x-ratelimit-{k}", "") for k in ("remaining", "reset"))
    if response.status_code == 401:
        _aside = (load().github_token.strip(), math.inf)
        log.warning("GitHub 열쇠를 받지 않음(기한이 지났거나 틀림). 열쇠 없이 이어 감")
        return client.get(url)
    if left.isdecimal() and int(left) < GITHUB_RESERVE and reset.isdecimal():
        _aside = (load().github_token.strip(), float(reset))
    return response


def _json(client: httpx.Client, method: str, url: str, **kw) -> dict | None:
    """없으면(404) None. 그 밖의 실패는 검사가 돌지 못한 것."""
    try:
        response = _get(client, url) if method == "GET" else client.request(method, url, **kw)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise NotRun(f"{urlsplit(url).hostname} 응답 {response.status_code}")
        body = response.json()
    except (httpx.HTTPError, ValueError) as e:
        raise NotRun(f"{urlsplit(url).hostname} {type(e).__name__}") from None
    if not isinstance(body, dict):
        raise NotRun(f"{urlsplit(url).hostname} 응답 모양이 다름")
    return body


def _package(client: httpx.Client, registry: str, name: str) -> tuple[dict, str | None]:
    """(부품, 저장소 주소). 판은 범용·분야 층에 고정된 판, 거기 없으면 지금의 최신 판. 그래야 검사한 판이 그대로 깔린다."""
    files = []
    if registry == "pypi":
        pinned = layers.pinned(name)
        got = _json(client, "GET", f"https://pypi.org/pypi/{quote(name)}{f'/{pinned}' if pinned else ''}/json") or {}
        info, files = got.get("info") or {}, got.get("urls") or []
        links = [*(info.get("project_urls") or {}).values(), info.get("home_page")]
    else:
        info = _json(client, "GET", f"https://registry.npmjs.org/{quote(name, safe='@')}/latest") or {}
        link = info.get("repository")
        links = [link.get("url") if isinstance(link, dict) else link]
    version = info.get("version")
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise NotRun(f"{registry} 에서 {name} 의 판을 알 수 없음")
    repo = _repo_link(links)
    path = quote(re.sub(r"[-_.]+", "-", name).lower() if registry == "pypi" else name, safe="/")
    return ({"registry": registry, "name": name, "version": version,
             "purl": f"pkg:{registry}/{path}@{quote(version, safe='')}",
             **({"sha256": sorted(f["digests"]["sha256"] for f in files)} if files else {})}, repo)


def _repo_packages(client: httpx.Client, repo: str) -> list[dict]:
    """GitHub 이 만들어 주는 저장소의 부품 목록(SPDX). 저장소 자신과 CI 동작은 뺀다."""
    got = _json(client, "GET", f"https://api.github.com/repos/{repo}/dependency-graph/sbom")
    parts = {}
    for p in ((got or {}).get("sbom") or {}).get("packages") or []:
        purl = next((r.get("referenceLocator") for r in p.get("externalRefs") or []
                     if r.get("referenceType") == "purl"), None)
        if not isinstance(purl, str) or purl.startswith(("pkg:github/", "pkg:githubactions/")):
            continue
        version = purl.rpartition("@")[2] if "@" in purl.rpartition("/")[2] else None
        parts[purl] = {"registry": purl[4:].partition("/")[0], "name": p.get("name"), "version": version, "purl": purl}
    return list(parts.values())


def _vulnerabilities(client: httpx.Client, purls: list[str]) -> dict[str, list[str]]:
    found = {}
    for start in range(0, len(purls), MAX_PACKAGES):
        some = purls[start:start + MAX_PACKAGES]
        got = _json(client, "POST", OSV, json={"queries": [{"package": {"purl": p}} for p in some]})
        results = (got or {}).get("results")
        if not isinstance(results, list) or len(results) != len(some):
            raise NotRun("취약점 목록이 물은 수와 다름")
        for purl, r in zip(some, results):
            if ids := [v["id"] for v in (r or {}).get("vulns") or []]:
                found[purl] = ids
    return found


def _maintenance(health, client: httpx.Client, address: str | None) -> dict:
    """마지막 변경·보관됨·관리 점검·종합 점수. 저장소가 아니면 모름이고, 물었는데 답을 못 받으면 돌지 못한 것."""
    def get(url):
        try:
            r = _get(client, url)
        except httpx.HTTPError as e:
            raise OSError(type(e).__name__) from None
        return r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.content

    [row] = health.collect([{"item": 0, "name": None, "address": address, "picked": True}], get=get,
                           sleep=lambda _: None)
    for cell in row["cells"].values():
        failed = re.search(r"한도|연결 안 됨|응답 \d+|형식이 다름", cell["reason"] or "") if cell["value"] is None else None
        if failed and address and health.repo_of(address):
            raise NotRun(cell["reason"])
    return row["cells"]


# --- 기록 ---------------------------------------------------------------

def record(db: Db, setup_id: int, candidate_id: int, result: Result, sbom_ref: str) -> None:
    db.insert("scan_result", scan_id=db.next_id("scan_result"), setup_id=setup_id, candidate_id=candidate_id,
              sbom_ref=sbom_ref, maint_score=result.maintained, vuln_found=result.vulnerable, passed=result.passed,
              fail_reason=result.note, scanned_at=now())


def carry(db: Db, from_setup: int, to_setup: int, candidate_id: int) -> None:
    """바뀌지 않은 부품의 마지막 검사를 새 판으로 옮긴다. 검사한 시각도 그대로."""
    row = latest(db, from_setup).get(candidate_id)
    if row:
        db.insert("scan_result", **{**row, "scan_id": db.next_id("scan_result"), "setup_id": to_setup})


def latest(db: Db, setup_id: int) -> dict[int, dict]:
    """부품마다 마지막 검사 한 건. 같은 시각이면 번호가 큰 것."""
    rows = db.all("SELECT * FROM scan_result WHERE setup_id = %s ORDER BY scanned_at, scan_id", setup_id)
    return {r["candidate_id"]: r for r in rows}


def closed(db: Db, setup_id: int) -> list[int]:
    """G5 로 막는 부품(검사 전이거나 불통과)."""
    return [r["candidate_id"] for r in db.all(
        "SELECT candidate_id FROM v_gate_g5_live WHERE setup_id = %s ORDER BY candidate_id", setup_id)]


def waiting(db: Db) -> list[dict]:
    """검사를 한 번도 하지 않은 초안의 부품."""
    return db.all("SELECT g.setup_id, g.candidate_id FROM v_gate_g5_live g JOIN setup_version s ON s.setup_id = g.setup_id "
                  "WHERE g.scan_state = 'not_scanned' AND s.status = 'draft' ORDER BY g.setup_id, g.candidate_id")
