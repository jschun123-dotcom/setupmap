"""고른 근거의 수 "비슷한 프로젝트 N곳 가운데 M곳이 씀" (M08, 결정 097). 세는 법과 한계는 docs/research/고른근거_세는법_2026-12-24.md.

이미 적힌 기록만 읽는다. 고르는 결과를 바꾸지 않고, 바깥에 묻지 않는다.
- N 은 조사의 첫 단계가 비슷한 프로젝트로 찾은 저장소 가운데 실제로 읽은 곳이다. 읽지 못한 곳은 쓰지 않는다고 세지 않고 따로 낸다.
- 그 후보 자신의 저장소는 모든 수와 이름에서 뺀다. 따로 후보로 있으면 꾸러미가 적은 저장소 주소와, 저장소가 적은 자기 꾸러미 이름으로 알아본다.
- 꾸러미만 0곳이라고 말한다. 방법과 자료의 이름은 정해 둔 낱말과 링크에서만 꺼내므로, 나오지 않았다고 쓰지 않은 것이 아니다.
"""
import re

from ...db import Db
from ...integrations.sources import depfiles, github, huggingface
from ..m04_collect.record import item_key
from . import common_tools, project_use

LABEL = "비슷한 공개 프로젝트"  # 그 검색의 분야 칸. worker/similar.py 의 LABEL 과 같은 글자(시험이 진짜 조사를 돌려 본다)
FEW = 5  # 이보다 적게 읽었으면 참고만. 근거 자료 없는 시작값 [추론]
NEAREST = 2


def of_case(db: Db, case_id: int) -> dict[int, dict]:
    """후보 → {seen, used, unread, papers, few, nearest, line}. 셀 수 있는 후보만."""
    similar, words = _similar(db, case_id)
    if not similar:
        return {}
    lists = {n: tools for n, tools in project_use._lists(db, case_id).items() if n in similar and tools is not None}
    packed = {n: {_same(k) for k in kept} for n, tools in lists.items() if (kept := project_use.packages(tools))}
    inside = {n: _names(tools) for n, tools in lists.items() if any(k.startswith("inside:") for k in tools)}
    package = {n: _same(k) for n, k in project_use._opened(db, case_id)[1].items()}
    named = {n: {_same(k.removeprefix(depfiles.SELF)) for k in tools if k.startswith(depfiles.SELF)} for n, tools in lists.items()}
    out = {}
    for c in db.all("SELECT c.candidate_id, c.item_key, (SELECT MIN(e.page_url) FROM research_event e WHERE e.candidate_id = c.candidate_id "
                    "AND e.event_kind = 'select') AS repo, (SELECT MIN(e.page_url) FROM research_event e WHERE e.candidate_id = c.candidate_id "
                    "AND e.event_kind = 'collect') AS page FROM candidate c WHERE c.case_id = %s", case_id):
        n = c["candidate_id"]
        if n in similar:
            continue
        if n in package:
            keys = {package[n]}
        elif "/blob/HEAD/" in (c["page"] or ""):
            keys = {k for has in (*packed.values(), *named.values()) for k in has if k.startswith("npm:") and item_key(k[4:]) == c["item_key"]}
        else:
            keys = set()
        others = {r for r in similar if not (named.get(r, set()) & keys or package.get(r) in keys or c["repo"] and _repo(similar[r]["url"]) == _repo(c["repo"]))}
        read = {r: has for r, has in packed.items() if r in others}
        users = [r for r, has in read.items() if keys & has]
        if not users and n not in package:
            read = {r: has for r, has in inside.items() if r in others}
            users = [r for r, has in read.items() if c["item_key"] in has]
        if not others or not users and n not in package:
            continue
        near = sorted(users, key=lambda r: (-_close(similar[r]["text"], words), similar[r]["turn"]))[:NEAREST]
        got = {"seen": len(read), "used": len(users), "unread": len(others) - len(read), "papers": sum(similar[r]["paper"] for r in read),
               "few": len(read) < FEW, "nearest": [{"name": similar[r]["name"], "url": similar[r]["url"]} for r in near]}
        out[n] = {**got, "line": line(got)}
    return out


def line(got: dict) -> str:
    """화면, 문서, 에이전트의 답이 함께 쓰는 한 줄."""
    if not got["seen"]:
        return f"비슷한 프로젝트 {got['unread']}곳을 찾았으나 모두 읽지 못해 세지 못함"
    notes = [f"논문에 이어진 저장소 {got['papers']}곳 포함"] if got["papers"] else []
    notes += [f"읽지 못한 {got['unread']}곳은 뺌"] if got["unread"] else []
    notes += ["본 곳이 적어 참고만"] if got["few"] else []
    used = f"{got['used']}곳이 씀" if got["used"] else "쓴 곳 없음"
    return f"비슷한 프로젝트 {got['seen']}곳 가운데 {used}" + (f" ({', '.join(notes)})" if notes else "")


def _similar(db: Db, case_id: int) -> tuple[dict[int, dict], set[str]]:
    """(비슷한 프로젝트로 찾은 후보 → 이름, 주소, 찾은 차례, 논문에 이어진 것인가 / 그때의 검색어 낱말). 모은 사건은 자기를 찾은 검색 바로 뒤에 적혀 있다."""
    found: dict[int, dict] = {}
    words: set[str] = set()
    search = None
    for e in db.all("SELECT e.candidate_id, e.event_kind, e.field_label, e.query_text, e.site, e.page_url, e.title_line, c.cand_name FROM research_event e "
                    "LEFT JOIN candidate c ON c.candidate_id = e.candidate_id WHERE e.case_id = %s AND e.event_kind IN ('search','open','collect') ORDER BY e.event_id", case_id):
        if e["candidate_id"] is None:
            search = e if e["event_kind"] == "search" and e["field_label"] == LABEL else None
            words |= _words(e["query_text"] or "") if search else set()
        elif search and e["event_kind"] == "collect" and github.PAGE.fullmatch(e["page_url"] or ""):
            one = found.setdefault(e["candidate_id"], {"name": e["cand_name"], "url": e["page_url"], "text": f"{e['cand_name']} {e['title_line'] or ''}",
                                                       "turn": len(found), "paper": False})
            one["paper"] |= search["site"] == huggingface.SITE  # 여러 검색에서 다시 모여도 처음 찾은 차례를 지키고, 논문에 이어졌는지는 쌓는다
    return found, words


def _repo(url: str) -> str | None:
    """저장소 주소를 견주는 열쇠. GitHub 은 대소문자를 가리지 않는다."""
    m = github.PAGE.fullmatch(url)
    return m and m[1].lower()


def _names(tools: dict[str, str]) -> set[str]:
    """속에서 꺼낸 이름과 링크를 후보의 열쇠로(inside_use.ranked 와 같은 짝)."""
    out = set()
    for key, file in tools.items():
        kind, _, rest = key.partition(":")
        if kind in ("name", "link"):
            what = rest.partition(":")[2]
            out.add(item_key(file.partition("#")[2] or what, what) if kind == "link" else item_key(what))
    return out


def _same(key: str) -> str:
    """이름이 바뀐 꾸러미는 지금 이름으로(common_tools 가 후보로 올릴 때와 같게)."""
    registry, _, name = key.partition(":")
    return depfiles.key(registry, common_tools.RENAMED.get(name, name)) if registry == "pypi" else key


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", text.lower()))


def _close(text: str, words: set[str]) -> int:
    return len(_words(text) & words)
