"""확인이 필요한 항목을 그 이름으로 직접 찾기 (결정 063). research_loop 이 볼 곳을 다 찾은 뒤, 읽기 전에 부른다. 언어 모델은 부르지 않는다.

자리만 찾은 것은 그 이름을 찾은 것이 아니다. 이름이 같은 것이 나오면 후보가 되어 보통 길로 열리고, 비슷한 것은 검색 사건에 적어 보여 주기만 한다.
아끼는 법: 이름마다 자리에 맞는 곳만(많아야 두 곳), 같은 것이 나오면 멈춤, 이미 후보이거나 확인해 둔 공식 사이트면 묻지 않음, 처음 조사에서는 열 개까지.
논문 목록은 저장해 둔 결과를 먼저 보고, 자리들이 쓰고 남은 몫(thrift.CASE_MOST)만큼만 새로 묻는다 (결정 077).
"""
import re

from ..db import Db
from ..integrations.sources import Blocked, Fetcher, github, huggingface, openalex
from ..modules.m03_scope import known_names, slots
from ..modules.m04_collect.record import item_key
from . import thrift

FIRST_MOST = 10  # 처음 조사에서 이름으로 찾을 항목의 수. 근거 자료 없는 시작값 [추론]. 사람이 확인을 맡긴 것은 모두 찾는다
FOUND = 5
PAPERS, DATA, MODELS = slots.PAPERS, 4, 6


def _wanted(db: Db, scope: dict) -> tuple[list[dict], list[dict]]:
    """(사람이 맡긴 것, 첫 범위안에서 확인이 필요하다고 나눈 것)"""
    n, here = scope["case_id"], scope["scope_id"]
    asked = db.all("SELECT * FROM known_item WHERE case_id = %s AND check_scope_id = %s ORDER BY known_no", n, here)
    first = [] if scope["base_scope_id"] else db.all(
        "SELECT k.* FROM known_item k JOIN case_research_mode m ON m.case_id = k.case_id WHERE k.case_id = %s AND k.scope_id = %s "
        "AND m.mode = 'needed' AND k.rule_code IS NOT NULL ORDER BY k.known_no", n, here)
    return asked, first


def keys(db: Db, scope: dict) -> set[str]:
    """이 범위안에서 확인하려는 이름들. 같은 이름의 후보는 읽을 몫이나 목적과 겹치는 정도와 상관없이 열어 본다."""
    return {item_key(k["name"]) for rows in _wanted(db, scope) for k in rows}


def next_item(db: Db, scope: dict) -> dict | None:
    """아직 이름으로 찾지 않은 항목 하나."""
    n, here = scope["case_id"], scope["scope_id"]
    asked, first = _wanted(db, scope)
    if not asked and not first:
        return None
    done = {key for at, key in known_names.looked(db, n) if at == here}
    if not asked and len(done) >= FIRST_MOST:
        return None
    skip = done | {r["item_key"] for r in db.all("SELECT item_key FROM candidate WHERE case_id = %s", n)}
    if not asked:
        skip |= {p["key"] for p in known_names.official(db, n)}
    return next((k for k in asked or first if item_key(k["name"]) not in skip and (asked or known_names.has_latin(k["name"]))), None)


def look_for(fetcher: Fetcher, item: dict, label: str, blocked: set[str], papers: thrift.Papers) -> list[dict]:
    """blocked: 이 범위안에서 이미 막혔다고 적은 곳. 이름마다 되풀이해 적지 않는다."""
    slot, key, events = item["slot_id"], item_key(item["name"]), []
    asked = " ".join(re.findall(r"[A-Za-z0-9][\w.+#-]*", item["name"])) if known_names.has_latin(item["name"]) else item["name"]

    def is_it(f) -> bool:
        return item_key(f.name, f.url) == key

    for source in ((openalex,) if slot in PAPERS else (huggingface.DATASETS, github) if slot == DATA
                   else (huggingface.MODELS, github) if slot == MODELS else (github,)):
        event = {"kind": "search", "label": label, "query": asked, "site": source.SITE, "reason": known_names.MARK + key}
        events.append(event)
        try:
            if source is openalex:
                got = papers.by_name(fetcher, asked, label, is_it)
                found = got.found
                if got.note:
                    event |= {"query": got.query, "reason": event["reason"] + known_names.KEPT + got.note}
            else:
                found = source.search(fetcher, asked, FOUND)
        except Blocked as b:
            event["reason"] += known_names.FAILED + b.reason
            if b.site not in blocked:
                events.append({"kind": "blocked", "label": label, "blocked_kind": b.kind, "site": b.site, "reason": b.reason})
            continue
        if same := next(filter(is_it, found), None):
            events.append({"kind": "collect", "slot_id": slot, "name": same.name, "url": same.url, "line": same.line, "site": same.site,
                           "generality": "general"})
            break
        if like := next((f for f in found[:FOUND] if known_names.near(key, item_key(f.name, f.url))), None):
            event |= {"near": like.name, "near_url": like.url}
    return events
