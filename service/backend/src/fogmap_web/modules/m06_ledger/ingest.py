"""조사 기록과 표 사이를 옮긴다 (M06, FR-027~030).

take(db, case, scope, events)   조사 한 단계의 사건을 표마다 주인 모듈의 함수로 적는다. 이름이 빈 후보는 빼고 그 수를 못 본 곳에 적는다
export(db, case_id)             표를 엔진의 기록 모양으로 되돌린다. 엔진의 기록 검사(fogmap.check)에 넘기려는 것

take 가 받는 사건(kind 로 가른다)
    search   label query site reason tokens [near near_url: 이름으로 찾다 나온 비슷한 것]
                                                   blocked  label blocked_kind site reason [candidate_id]
    collect  slot_id name url line site generality [key] [aside: 열지 않고 미확인으로 둠]
                                                   visit    label url line site          (후보가 아닌 볼 곳을 엶)
    open     candidate_id url line site            skip     candidate_id reason          (읽지 않기로 함)
    judge    candidate_id label confidence reason picked read tokens    leave  candidate_id reason   (열었지만 판정하지 않음)
    rescue   slot_id name url line site reason               again  candidate_id reason   (버린 것을 다시 열기로 함)
    shared   slot_id name url line site generality pages reason [key page_line basis repo: 꾸러미가 적은 자기 저장소]   (판정 없이 규칙으로 고른 것: 여럿이 함께 쓰는 꾸러미, 라이선스 모음)
    compare  alias names[{name,url}] reason tokens
"""
from ...db import Db
from ...integrations.sources import shut
from ..m03_scope import slots
from ..m04_collect import record as candidates
from ..m05_judging import record as judgements
from ..m07_proof import record as proof
from . import record

COLLECTOR = "rule:fogmap-web"
JUDGE = "ai:llm"
ASIDE = "읽지 않음 - 비슷한 프로젝트의 설명서에 적힌 링크이나 그 프로젝트의 자료인지 확인하지 못함"
NAMELESS = "이름이 비어 있어 후보로 올리지 않음"
FOUND = "검색에서도 나와 다시 열기로 함"


def take(db: Db, case: dict, scope_id: int, events: list[dict]) -> None:
    n = case["case_id"]
    for e in _named(events):
        kind = e["kind"]
        if kind in ("collect", "rescue") and shut.shut(e["url"]):  # 찾는 곳마다 이미 뺐다. 빠뜨린 길이 있어도 후보가 되지 않게
            continue
        if kind == "search":
            record.event(db, n, scope_id, "search", field_label=e["label"], query_text=e["query"], site=e["site"],
                         reason=e.get("reason"), tokens_used=e.get("tokens"), title_line=e.get("near"), page_url=e.get("near_url"))
        elif kind == "blocked":
            record.event(db, n, scope_id, e["blocked_kind"], field_label=e.get("label"), site=e["site"],
                         reason=e["reason"], candidate_id=e.get("candidate_id"))
        elif kind == "visit":
            record.event(db, n, scope_id, "open", field_label=e["label"], page_url=e["url"], site=e["site"],
                         title_line=e["line"])
        elif kind == "collect":
            key = e.get("key") or candidates.item_key(e["name"], e["url"])
            number, fresh = candidates.add(db, n, scope_id, e["slot_id"], e["name"], key, generality=e["generality"], url=e["url"])
            if fresh:
                record.event(db, n, scope_id, "collect", candidate_id=number, site=e["site"], page_url=e["url"],
                             title_line=e["line"])
                if e.get("aside"):  # 연 기록도 판정도 없으므로 서가에 미확인으로 남는다
                    record.event(db, n, scope_id, "discard", candidate_id=number, reason=ASIDE)
            elif not e.get("aside") and _set_aside(db, scope_id, number):
                record.event(db, n, scope_id, "reopen", candidate_id=number, reason=FOUND)
        elif kind == "shared":
            key = e.get("key") or candidates.item_key(e["name"], e["url"])
            number, fresh = candidates.add(db, n, scope_id, e["slot_id"], e["name"], key, generality=e["generality"], url=e["url"])
            if fresh:
                record.event(db, n, scope_id, "collect", candidate_id=number, site=e["site"], page_url=e["url"], title_line=e["line"])
                record.opened(db, n, scope_id, number, e["url"], site=e["site"], title_line=e["line"])
                for page in e["pages"]:
                    record.opened(db, n, scope_id, number, page, site=page.split("/")[2], title_line=e.get("page_line", "도구 목록 파일"))
                record.event(db, n, scope_id, "select", candidate_id=number, reason=e["reason"], title_line=e.get("basis", "공개 프로젝트의 도구 목록"),
                             page_url=e.get("repo"))  # 연 화면이 아니라 그 꾸러미의 공식 저장소. 쓴 곳을 셀 때 뺀다(m08_shelf/used_by)
        elif kind == "rescue":
            key = candidates.item_key(e["name"], e["url"])
            number, fresh = candidates.add(db, n, scope_id, e["slot_id"], e["name"], key, origin="other_tool", url=e["url"])
            if fresh:  # 우리가 모은 것이 아니라서 collect 사건을 남기지 않는다(숫자 증명의 경로 A 에서 빠짐)
                record.event(db, n, scope_id, "reopen", candidate_id=number, site=e["site"], page_url=e["url"],
                             title_line=e["line"], reason=e["reason"])
        elif kind == "again":
            record.event(db, n, scope_id, "reopen", candidate_id=e["candidate_id"], reason=e["reason"])
        elif kind == "open":
            record.opened(db, n, scope_id, e["candidate_id"], e["url"], site=e["site"], title_line=e["line"])
        elif kind == "skip":
            record.event(db, n, scope_id, "discard", candidate_id=e["candidate_id"], reason=e["reason"])
        elif kind == "leave":
            record.event(db, n, scope_id, "not_select", candidate_id=e["candidate_id"], reason=e["reason"])
        elif kind == "judge":
            judgements.add(db, e["candidate_id"], "llm", e["label"], e["confidence"], case["engine_version_id"])
            record.event(db, n, scope_id, "select" if e["picked"] else "not_select", candidate_id=e["candidate_id"],
                         reason=e["reason"], title_line=e["read"], tokens_used=e.get("tokens"))
        elif kind == "compare":
            keys = sorted({candidates.item_key(x["name"], x.get("url")) for x in e["names"]})
            proof.other_list(db, n, e["alias"], keys)
            record.event(db, n, scope_id, "compare", reason=e["reason"], tokens_used=e.get("tokens"))
        else:
            raise ValueError(f"모르는 사건: {kind}")


def _named(events: list[dict]) -> list[dict]:
    """이름이 빈 후보를 빼고, 찾은 곳마다 뺀 수를 그 검색의 끝에 적은 사건들. 이름이 비면 엔진의 기록 검사를 넘지 못해 조사가 끝나지 않는다(#511)."""
    out: list[dict] = []
    label, left = None, {}

    def tell() -> None:
        out.extend({"kind": "blocked", "label": label, "blocked_kind": "blocked_rate", "site": site, "reason": f"{NAMELESS} {count}개"}
                   for site, count in left.items())
        left.clear()

    for e in events:
        if e["kind"] in ("search", "visit"):
            tell()
            label = e["label"]
        if e["kind"] in ("collect", "shared", "rescue") and not e["name"].strip():
            if not shut.shut(e["url"]):  # 평가에서 막은 곳은 센 것도 알리지 않는다
                left[e["site"]] = left.get(e["site"], 0) + 1
        else:
            out.append(e)
    tell()
    return out


def _set_aside(db: Db, scope_id: int, candidate_id: int) -> bool:
    """이 범위안에서 미확인으로 둔 채 그대로인 후보인가. 다른 길로도 찾았으면 보통 후보처럼 열어 본다."""
    last = db.one("SELECT e.event_kind, e.reason FROM research_event e JOIN candidate c ON c.candidate_id = e.candidate_id "
                  "WHERE e.candidate_id = %s AND c.first_scope_id = %s ORDER BY e.event_id DESC LIMIT 1", candidate_id, scope_id)
    return last is not None and (last["event_kind"], last["reason"]) == ("discard", ASIDE)


def export(db: Db, case_id: int) -> list[dict]:
    """엔진 기록(fogmap/record.py). 항목 번호는 1부터 다시 매긴다. 엔진에 없는 사건(검색·막힘·볼 곳 열기)은 뺀다."""
    rows = db.all("SELECT * FROM research_event WHERE case_id = %s ORDER BY occurred_at, event_id", case_id)
    cands = {c["candidate_id"]: c for c in db.all("SELECT * FROM candidate WHERE case_id = %s", case_id)}
    labels: dict[int, list[dict]] = {}
    for j in db.all("SELECT j.* FROM judgement j JOIN candidate c ON c.candidate_id = j.candidate_id "
                    "WHERE c.case_id = %s AND j.judge_kind = 'llm' ORDER BY j.judged_at, j.judgement_id", case_id):
        labels.setdefault(j["candidate_id"], []).append(j)
    lists: dict[str, list[str]] = {}
    for o in db.all("SELECT * FROM other_tool_result WHERE case_id = %s ORDER BY otr_id", case_id):
        lists.setdefault(f"{o['tool_alias']} {o['run_no']}", []).append(o["item_key"])
    out: list[dict] = []
    numbers: dict[int, int] = {}

    def add(at, step, result, by, source, **more):
        out.append({"seq": len(out) + 1, "run": f"case-{case_id}", "step": step, "result": result, "by": by,
                    "source": source, "at": at.isoformat(), **{k: v for k, v in more.items() if v is not None}})

    def scope(plan):
        items = db.all("SELECT * FROM scope_item i WHERE i.scope_id = %s AND i.included = TRUE AND i.revision_no = "
                       "(SELECT MAX(r.revision_no) FROM scope_revision r WHERE r.scope_id = i.scope_id) ORDER BY i.item_no",
                       plan["scope_id"])
        first, late = plan["version_no"] == 1, slots.late(db, case_id)
        added = late and f"{late['label']}: {', '.join(late['slots'])}"
        add(plan["fixed_at"], "scope", f"범위안 v{plan['version_no']}", COLLECTOR, "범위안",
            reason=added if first else "볼 곳 추가",
            plan={"purpose": f"조사 건 {case_id}", "stop_rule": plan["stop_criterion"], "scope_stage": 1,
                  "sources": sorted({i["site_name"] or i["link_url"] for i in items if i["site_name"] or i["link_url"]}) or ["없음"],
                  "verify_lists": sorted(lists),
                  "unexplored": sorted({i["site_name"] for i in items if i["site_name"] and not i["link_url"]})})
        who = "human:의뢰한 사람" if plan["approved_by_kind"] == "user" else "rule:agent-entry"
        add(plan["fixed_at"], "human", "scope-confirmed" if who.startswith("human") else "scope-unconfirmed", who, "범위안",
            reason=None if who.startswith("human") else plan["skip_reason"] or "에이전트 입구로 확인")

    plans = {p["scope_id"]: p for p in db.all("SELECT * FROM scope_plan WHERE case_id = %s AND fixed_at IS NOT NULL "
                                              "ORDER BY version_no", case_id)}
    now_in = None
    for e in rows:
        if e["scope_id"] != now_in and e["scope_id"] in plans:
            now_in = e["scope_id"]
            scope(plans.pop(now_in))
        n, at, kind = e["candidate_id"], e["occurred_at"], e["event_kind"]
        place = e["page_url"] or e["site"] or "조사 기록"
        if kind == "compare":
            known = {cands[c]["item_key"]: i for c, i in numbers.items()}
            for name, keys in lists.items():
                for key in keys:
                    add(at, "crosscheck", "found" if key in known else "missing", COLLECTOR, name, list=name, entry=key,
                        item=known.get(key))
            lists = {}
        elif n is None or (n not in numbers and kind not in ("collect", "reopen")):
            continue
        elif kind == "collect":
            numbers[n] = len(numbers) + 1
            add(at, "collect", "candidate", COLLECTOR, place, item=numbers[n], name=cands[n]["cand_name"])
            add(at, "filter", "pass", COLLECTOR, "범위안에 든 자리에서 찾음", item=numbers[n], stage=1)
        elif kind == "reopen" and n in numbers:
            add(at, "rescue", "rescued", COLLECTOR, place, item=numbers[n], reason=e["reason"] or "다시 엶")
        elif kind == "reopen":
            numbers[n] = len(numbers) + 1
            name = cands[n]["item_key"]
            add(at, "crosscheck", "missing", COLLECTOR, "비교 목록", list="비교 목록", entry=name)
            add(at, "rescue", "rescued", COLLECTOR, place, item=numbers[n], name=cands[n]["cand_name"], list="비교 목록",
                entry=name, reason=e["reason"] or "비교 목록에서 되살림")
        elif kind == "open":
            add(at, "read", "read", COLLECTOR, place, item=numbers[n])
        elif kind == "discard":
            add(at, "skip", "skipped", COLLECTOR, place, item=numbers[n], reason=e["reason"])
        elif kind in ("blocked_robots", "blocked_rate"):
            add(at, "read", "open-failed", COLLECTOR, place, item=numbers[n], reason=e["reason"])
        elif kind in ("select", "not_select"):
            judged = bool(labels.get(n))
            if judged:
                j = labels[n].pop(0)
                add(at, "judge", {"use": "쓸모 있음", "irrelevant": "쓸모 없음"}.get(j["label"], "모름"), JUDGE, place,
                    item=numbers[n], useful=j["label"] == "use", reason=e["reason"])
            add(at, "pick", "picked" if kind == "select" else "unpicked", JUDGE if judged or kind == "not_select" else COLLECTOR, place, item=numbers[n], reason=e["reason"])
    if out:
        add(max(e["occurred_at"] for e in rows), "stop", "stopped", COLLECTOR, "조사 기록",
            reason="볼 곳을 모두 보았거나 자리마다 읽을 몫을 다 씀")
    return out
