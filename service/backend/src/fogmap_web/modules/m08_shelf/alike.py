"""조사의 첫 단계가 찾은 비슷한 공개 프로젝트를 사람에게 보일 꼴로 (M08, 결정 095).

이미 적힌 기록만 읽는다. 바깥에도 언어 모델에도 묻지 않는다.
- 비슷하다는 말은 검색 낱말이 이름과 소개 글에 몇이나 있나일 뿐이다. 그래서 그 수를 함께 낸다.
- 읽지 못한 곳은 이름 없이 수만 낸다(used_by 와 같음). 평가에서 막은 저장소가 이름을 바꿨으면 받을 때에야 막혀 여기에 든다.
- 막는 목록은 보지 않는다. 막고 시작한 조사에는 적을 때 이미 빠져 있고, 끝난 조사의 글은 목록이 바뀌어도 그대로여야 한다.
"""
from ... import layers
from ...db import Db
from ...integrations.sources import depfiles
from ..m04_collect.record import item_key
from . import common_tools, inside_use, project_use, used_by


def of_case(db: Db, case_id: int, picked: set[int]) -> dict:
    """state: found · none · refused(답을 받지 못함) · skipped(찾지 않은 조사) · erased(보관 기한이 지남).
    projects: 읽은 곳마다 {name, url, picked, hit, asked, used, license, pushed, seen_at, archived, shared, lacking, extra}."""
    if db.scalar("SELECT COUNT(*) FROM case_anonymized WHERE case_id = %s", case_id):
        return {"state": "erased"}
    kinds = [r["event_kind"] for r in db.all("SELECT event_kind FROM research_event WHERE case_id = %s AND field_label = %s", case_id, used_by.LABEL)]
    searches, refused = kinds.count("search"), sum(k.startswith("blocked") for k in kinds)
    if not searches and not refused:
        return {"state": "skipped"}
    similar, words = used_by._similar(db, case_id)
    if not similar:
        return {"state": "none" if searches > refused else "refused", "searches": searches, "refused": refused}
    lists, hidden = project_use._lists(db, case_id), _hidden(db, case_id)
    chosen, packages = _chosen(db, case_id, picked), project_use._opened(db, case_id)[1]
    ours, titles = {used_by._same(packages[c]) for c in chosen if c in packages}, {key["item_key"] for key in chosen.values()}
    out = []
    for n, p in similar.items():
        if (tools := lists.get(n)) is None:
            continue
        packs, names = {used_by._same(k) for k in project_use.packages(tools)}, used_by._names(tools)
        has = {c for c, key in chosen.items() if c != n and (key["item_key"] in names or c in packages and used_by._same(packages[c]) in packs)}
        own = {used_by._same(k.removeprefix(depfiles.SELF)) for k in tools if k.startswith(depfiles.SELF)}  # 그 꾸러미를 만드는 저장소이면 견주지 않는다
        # 꾸러미 목록을 읽은 곳에서만, 꾸러미만 '보이지 않는다'고 말한다. 방법과 자료의 이름은 안 나왔다고 없는 것이 아니다
        lacks = {c for c in chosen if packs and c != n and c in packages and c not in has and used_by._same(packages[c]) not in own}
        facts = {kind: (value, day) for k, day in tools.items() if k.startswith(project_use.FACT) for kind, _, value in [k.removeprefix(project_use.FACT).partition(":")]}
        out.append({"name": p["url"].partition("github.com/")[2].strip("/"), "url": p["url"], "picked": n in picked,
                    "hit": used_by._close(p["text"], words), "asked": len(words), "turn": p["turn"], "used": _used(tools, hidden),
                    "extra": _used({k: f for k, f in tools.items() if used_by._same(k) not in ours and not used_by._names({k: f}) & titles}, hidden),
                    "license": facts["license"][0] if "license" in facts else None, "pushed": facts["pushed"][0] if "pushed" in facts else None,
                    "seen_at": facts["pushed"][1] if "pushed" in facts else None, "archived": "archived" in facts,
                    "shared": [chosen[c]["cand_name"] for c in chosen if c in has], "lacking": [chosen[c]["cand_name"] for c in chosen if c in lacks]})
    return {"state": "found", "unread": len(similar) - len(out), "projects": sorted(out, key=lambda p: (-p["hit"], p["turn"]))}


def _chosen(db: Db, case_id: int, picked: set[int]) -> dict[int, dict]:
    return {r["candidate_id"]: r for r in db.all("SELECT candidate_id, cand_name, item_key FROM candidate WHERE case_id = %s ORDER BY slot_id, candidate_id", case_id)
            if r["candidate_id"] in picked}


def _hidden(db: Db, case_id: int) -> set[str]:
    """이름을 적지 않기로 한 꾸러미의 줄(common_tools.unnamed). 막은 저장소가 자기 것이라고 적은 꾸러미다."""
    return {r["reason"] for r in db.all("SELECT reason FROM research_event WHERE case_id = %s AND event_kind LIKE %s AND site = 'pypi.org' AND reason IS NOT NULL",
                                        case_id, "blocked%")}


def _used(tools: dict[str, str], hidden: set[str]) -> list[str]:
    """그 프로젝트의 파일에서 꺼낸 이름. 무엇을 하는지 말해 주는 방법과 구성이 먼저, 어디에나 있는 꾸러미가 끝."""
    ranked: dict[str, int] = {}
    for key in tools:
        kind, _, rest = key.partition(":")
        if kind == "name" or kind == "arch" and key.startswith(inside_use.ARCH):
            ranked.setdefault(rest.partition(":")[2], 0)
        elif kind in ("pypi", "npm") and common_tools.unnamed(rest) not in hidden:
            plain = rest in inside_use.NPM_PLAIN or rest.startswith("@types/") if kind == "npm" else layers.pinned(rest) is not None
            ranked.setdefault(rest, 2 if plain else 1)
    seen: dict[str, str] = {}
    for name in sorted(ranked, key=lambda x: (ranked[x], x.lower())):
        seen.setdefault(item_key(name), name)
    return list(seen.values())
