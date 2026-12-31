"""근거 배지 "이번에 본 공개 프로젝트 N곳 가운데 M곳이 씀" (M08, 결정 041의 5, 결정 074의 6).

모아 둔 학습 자료(결정 032)는 쓰지 않는다. 그 조사가 찾은 공개 저장소의 도구 목록 파일만 읽어 센다.
- 읽는 곳은 화면을 연 저장소 먼저, 그다음 이름과 한 줄이 목적과 많이 겹치는 저장소다. 연 것만으로는 목록이 있는 곳이 드물다.
- 세는 것은 꾸러미 쪽까지 확인한 후보뿐이다. 이름만 같은 다른 꾸러미를 섞지 않으려고 PyPI 와 npm 도 따로 본다.
- N 은 도구 목록을 읽어 낸 저장소 수다. 그 후보 자신의 저장소는 뺀다. 3 보다 적으면 배지를 내지 않는다.
"""
import datetime
import json
from collections.abc import Callable

from ...db import Db, now
from ...integrations.sources import depfiles, github, inside, shut
from ..m11_scan import service as scan
from . import licenses

FEWEST = 3
AGAIN_DAYS = 7  # 앞선 조사가 이 안에 읽은 저장소의 도구 목록은 다시 받지 않는다. 시작값 [추론]
FACT = "fact:"  # 찾을 때 함께 받은 사실의 이름표. "fact:license:MIT" → 그것을 받은 날
MOST = 15  # 한 조사에서 도구 목록을 읽을 저장소 수. 저장소 하나에 요청이 세 번이라 조사가 길어지지 않게 둔 시작값 [추론]


def _opened(db: Db, case_id: int) -> tuple[dict[int, str], dict[int, str]]:
    """(후보 → 저장소 주소, 후보 → 꾸러미 열쇠). 그 조사에서 실제로 연 것만."""
    repos: dict[int, str] = {}
    packages: dict[int, str] = {}
    for r in db.all("SELECT c.candidate_id, e.page_url FROM source_path p JOIN research_event e ON e.event_id = p.open_event_id "
                    "JOIN candidate c ON c.candidate_id = p.candidate_id WHERE c.case_id = %s AND c.item_key NOT LIKE %s ORDER BY e.event_id",
                    case_id, licenses.KEY + "%"):
        n, url = r["candidate_id"], r["page_url"] or ""
        if github.PAGE.fullmatch(url):
            repos.setdefault(n, url)
        elif found := scan.package_of(url):
            packages.setdefault(n, depfiles.key(*found))
    return repos, packages


def next_repo(db: Db, case_id: int, close: Callable[[str], int], for_library: bool) -> tuple[int, str] | None:
    """도구 목록을 아직 읽지 않은 저장소 하나. for_library: 함께 쓰는 꾸러미를 후보로 올릴 조사인가. 쓸 데가 없으면 읽지 않는다."""
    repos, packages = _opened(db, case_id)
    near = []
    for r in db.all("SELECT e.candidate_id, e.page_url, e.title_line, c.cand_name FROM research_event e JOIN candidate c ON c.candidate_id = e.candidate_id "
                    "WHERE e.case_id = %s AND e.event_kind = 'collect' ORDER BY e.event_id", case_id):
        if r["candidate_id"] not in repos and github.PAGE.fullmatch(r["page_url"] or "") and (n := close(f"{r['cand_name']} {r['title_line'] or ''}")):
            near.append((-n, r["candidate_id"], r["page_url"]))
    repos |= {n: url for _, n, url in sorted(near)}
    if not (for_library and len(repos) > 1 or any(len(repos.keys() - {n}) >= FEWEST for n in packages)):
        return None
    done = _lists(db, case_id)
    return next(((n, url) for n, url in list(repos.items())[:MOST] if n not in done), None) if len(done) < MOST else None


def save(db: Db, candidate_id: int, tools: dict[str, str] | None, read_at: datetime.datetime | None = None) -> None:
    """tools 가 None 이면 읽어 낼 도구 목록이 없던 저장소. read_at: 앞선 조사가 읽은 것을 옮길 때 그 시각.
    평가에서 막은 꾸러미와 링크는 적지 않는다. 끝난 조사는 거르지 않고 읽으므로(_by_url) 적을 때 빼야 셋업의 글에 나오지 않는다."""
    if tools is not None:
        tools = {k: file for k, file in tools.items() if not shut.shut(_address(k))}
    db.insert("project_tools", candidate_id=candidate_id, tools=None if tools is None else json.dumps(tools, sort_keys=True), read_at=read_at or now())


def read_before(db: Db, url: str, mark: str = "") -> tuple[dict[str, str], datetime.datetime] | None:
    """mark: 속까지 본 것만 다시 쓸 때 그 표시(inside.marks 의 첫째). 어느 조사에서든 AGAIN_DAYS 안에 읽은 그 저장소의 도구 목록과 읽은 시각. 읽어 내지 못한 것은 치지 않는다."""
    if shut.entries():  # 기록에는 옛 주소가 어느 저장소로 옮겨 갔는지 없다. 평가에서는 새로 읽어 받을 때 견준다(polite._refuse)
        return None
    row = db.one("SELECT t.tools, t.read_at FROM project_tools t WHERE t.tools IS NOT NULL AND t.tools LIKE %s AND t.read_at > %s AND EXISTS (SELECT 1 FROM research_event e "
                 "WHERE e.candidate_id = t.candidate_id AND e.page_url = %s AND e.event_kind IN ('collect','reopen','open')) ORDER BY t.read_at DESC LIMIT 1",
                 f'%"{mark}"%' if mark else "%", now() - datetime.timedelta(days=AGAIN_DAYS), url)
    return row and (json.loads(row["tools"]), row["read_at"])


def _lists(db: Db, case_id: int) -> dict[int, dict[str, str] | None]:
    return {r["candidate_id"]: None if r["tools"] is None else json.loads(r["tools"]) for r in db.all(
        "SELECT t.candidate_id, t.tools FROM project_tools t JOIN candidate c ON c.candidate_id = t.candidate_id WHERE c.case_id = %s", case_id)}


def _address(key: str) -> str | None:
    """꺼낸 것의 열쇠가 가리키는 주소. 이름뿐이면 None."""
    kind, _, rest = key.partition(":")
    return {"pypi": f"https://pypi.org/project/{rest}", "npm": f"https://npmjs.com/package/{rest}", "link": rest.partition(":")[2], inside.ASIDE[:-1]: rest.partition(":")[2]}.get(kind)


def packages(tools: dict[str, str] | None) -> dict[str, str]:
    """꺼낸 것 가운데 꾸러미만. 꾸러미가 하나도 없는 곳은 도구 목록을 읽어 낸 곳으로 세지 않는다."""
    return {k: file for k, file in (tools or {}).items() if k.startswith(("pypi:", "npm:"))}


def lists(db: Db, case_id: int) -> dict[str, dict[str, str]]:
    """저장소 주소 → 거기 적힌 꾸러미와 파일. 읽어 낸 곳만."""
    return {url: kept for url, tools in _by_url(db, case_id).items() if (kept := packages(tools))}


def looked(db: Db, case_id: int) -> dict[str, dict[str, str]]:
    """저장소 주소 → 속에서 꺼낸 모든 이름. 속까지 본 곳만."""
    return {url: tools for url, tools in _by_url(db, case_id).items() if any(m in tools for m in inside.marks())}


def _by_url(db: Db, case_id: int) -> dict[str, dict[str, str]]:
    """도는 조사가 다음 후보를 고를 때만 쓴다(lists, looked). 평가에서 막은 저장소, 꾸러미, 링크는 여기서 뺀다.
    끝난 조사를 읽는 쪽(of_case, used_by)은 거르지 않는다. 막은 뒤에 시작한 조사에는 막은 곳이 후보로 들어오지 않고, 앞서 끝난 조사는 그때의 수 그대로다."""
    tools = {n: t for n, t in _lists(db, case_id).items() if t is not None}
    urls = {r["candidate_id"]: r["page_url"] for r in reversed(db.all(
        "SELECT candidate_id, page_url FROM research_event WHERE case_id = %s AND candidate_id IS NOT NULL AND event_kind IN ('collect','reopen','open') "
        "AND page_url LIKE %s ORDER BY event_id", case_id, "https://github.com/%")) if github.PAGE.fullmatch(r["page_url"])}
    found = {urls[n]: t for n, t in tools.items() if n in urls}
    return {url: {k: file for k, file in t.items() if not shut.shut(_address(k))} for url, t in found.items() if not shut.shut(url)}


def lines(db: Db, case_id: int) -> dict[str, str]:
    """저장소 주소 → 그 이름과 한 줄. 찾았을 때의 것이 먼저."""
    found: dict[str, str] = {}
    for r in db.all("SELECT e.page_url, e.title_line, c.cand_name FROM research_event e JOIN candidate c ON c.candidate_id = e.candidate_id "
                    "WHERE e.case_id = %s AND e.event_kind IN ('collect','reopen','open') ORDER BY e.event_id", case_id):
        if github.PAGE.fullmatch(r["page_url"] or ""):
            found.setdefault(r["page_url"], f"{r['cand_name']} {r['title_line'] or ''}")
    return found


def of_case(db: Db, case_id: int) -> dict[int, dict]:
    """후보 → {seen, used}. 배지를 낼 수 있는 후보만."""
    lists = {n: kept for n, tools in _lists(db, case_id).items() if (kept := packages(tools))}
    if len(lists) < FEWEST:
        return {}
    out = {}
    for n, package in _opened(db, case_id)[1].items():
        others = [tools for repo, tools in lists.items() if repo != n]
        if len(others) >= FEWEST:
            out[n] = {"seen": len(others), "used": sum(package in tools for tools in others)}
    return out
