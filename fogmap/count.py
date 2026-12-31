"""기록에서 숫자를 센다. 손으로 쓴 숫자를 쓰지 않는다(설계 4절 지킬 것 1).

세는 것
- 흐름(걸러진 수): 후보(모은 것만. 보고에는 다음 줄에 되살림과 번호 받은 항목 수를 덧붙임), 단계마다 도달·통과·버림(이유별), 되살림, 맡김, 읽음, 판정, 쓸모
- 세 숫자
  ① 범위 안에서 본 수: 읽음 / 범위 안 후보. 안 읽은 것은 이유별(뒤 단계 버림 이유, 없으면 skip 사건의 이유,
     둘 다 없으면 "읽지 않음(이유 기록 없음)"). 열었으나 글을 못 읽은 것(read no-text·open-failed)은
     읽음으로 세지 않고 안 읽음 이유로 셈. 흐름에는 열기 실패 수와 미판정(읽었으나 판정 없음) 수. 범위 안 후보는 범위 단계(plan.scope_stage, 없으면 1)까지의
     거르기를 단계마다 모두 통과했거나 되살린 항목. 그 단계 중 하나라도 그 항목의 기록이 없으면(기록 전체에
     그 단계 사건이 없을 때도) 미판정으로 따로 셈. 그 뒤 단계에서 버린 것은 "범위 안이지만 안 읽음".
     함께 "알지만 안 본 것": 맞춰 본 목록에서 우리 후보에 없다고 나왔고 되살려 번호를 받지도 않은 줄(목록마다)
     그리고 본 비율의 다른 안(with_known_unseen): 읽음 / (범위 안 후보 + 알지만 안 본 것 모든 목록 합)
  ② 다른 목록과 겹침: 검증 목록마다 찾음 / 목록 줄 수(줄은 entry_id, 없으면 entry로 구분).
     줄에 subsets(조건 이름)가 있으면 조건마다 따로 셈(예 "10판 이상 책").
     다른 조사 이력(record.HISTORY_PREFIX로 시작하는 목록, 이슈 #108)이면 history 칸을 더함: 그 이력에서 새로 되살린 항목 수와
     그 가운데 우리 거르기를 통과한 수, 읽은 수, 쓸모 있음, 고른 수(여러 이력이 찾은 항목은 이력마다 셈)
     범위안 same_origin_lists에 든 목록은 같은 원천 표시(same_origin, 보고 줄 끝 SAME_ORIGIN_MARK)
  ③ 어느 목록에도 없는 곳: 범위안의 이름만 아는 곳(plan.unexplored)
- 넷째 숫자 ④ 아직 못 찾았을 수(missed, 이슈 #234): 두 경로가 함께 찾은 수로 추정(estimate_missed, 서비스 명세 R-17과 같은 식).
  경로 A는 우리가 모은 항목(collect만, 되살린 것은 아님), 경로 B는 다른 조사 이력 목록을 모두 합친 것(같은 항목은 한 번,
  같은 자료인지 보는 규칙은 _route_b).
  함께 찾은 것이 0이거나 이력과 맞춰 본 기록이 없으면 추정 불가. 다른 검증 목록은 B에 넣지 않음
- 출처(분류)별 1단계 통과율: 버린 쪽을 볼 곳을 고르는 표(K11). 모든 출처 기준이고,
  범위안에 seed_sources(일부러 고른 출처)가 있으면 그 출처만 따로 셈
- 자리마다 모은 수와 읽은 수, 하나라도 읽은 자리의 수(cells). count_events의 결과에는 없고 with_cells가 더함: 묶음의 proof.json이 count_events의 결과를 그대로 적어,
  거기에 칸을 더하면 앞 판이 만든 묶음을 다시 지었을 때 글자가 달라짐(PR #599)
- 지금 고른 것: 항목마다 마지막 pick이 picked인 것(unpicked로 빼면 빠짐). 자리(slot)별 수, 자리 안 적은 수, 뺀 수, 항목 번호별 자리

같은 항목에 같은 단계 사건이 여럿이면 마지막 것을 따른다. 검사(check)를 통과한 기록만 센다.
"""

import math
from collections import Counter, defaultdict

from .check import check_events, file_written_at
from .history import same_name, url_key
from .mask import urls_in
from .record import ALL_SLOTS, HISTORY_PREFIX, OLD_SLOTS, load, slots_of

SAME_ORIGIN_MARK = "[같은 원천: 볼 곳과 구조상 같은 것을 담은 목록이라 겹침이 높게 나올 수 있음]"
READ_FAIL_WORDS = {"no-text": "열었으나 글 못 읽음(PDF 등)", "open-failed": "열기 실패(연결 실패)",
                   "open-unknown": "열려 했으나 성공 여부 기록 없음"}     # 마지막 것은 옮긴 기록에만(이슈 #98)


MISSED_NOTE = "낙관적일 수 있음: 두 경로가 서로 기대면 적게 나옴"
NOT_ESTIMABLE = {"no-second-route": "다른 도구의 조사 이력과 맞춰 본 기록이 없음(한 경로만 있음)",
                 "no-common": "두 경로가 함께 찾은 것이 0"}


class RecordError(Exception):
    pass


def count_events(rows, require_clean=True, written_at=None):
    if require_clean:
        problems = check_events(rows, written_at)
        if problems:
            raise RecordError(f"기록 검사 문제 {len(problems)}개. 먼저 고칠 것: {problems[0]}")
    events = [ev for _, ev, _ in rows if ev is not None]

    plan = {}
    collected, names, item_sources = set(), {}, defaultdict(list)
    decision = {}                    # (항목, stage) -> (결과, 이유)
    rescued = set()
    assigned, read = set(), set()
    unread_why = {}                  # 항목 -> 안 읽은 이유(skip 사건 또는 열기 실패, 마지막 것)
    read_fail = {}                   # 항목 -> 읽으려다 못 읽은 결과(no-text, open-failed, 마지막 것)
    judged = {}
    cross = {}                       # (목록, 줄) -> (결과, 조건 목록)
    from_history = defaultdict(set)  # 다른 조사 이력의 목록 이름 -> 거기서 새로 되살린 항목
    rescued_entries = {}             # 되살려 번호를 받은 (목록, 줄) -> 항목
    route_b = {}                     # 다른 조사 이력의 (목록, 줄) -> (찾은 항목 또는 None, 이름, 주소 열쇠 또는 None)
    links = defaultdict(set)         # 주소 열쇠 -> 그 주소를 쓰는 항목들(모으기 출처, 되살림 덧붙임)
    samples = {}                     # 항목 -> 마지막 판정(open-failed 제외)
    sample_failed = set()            # 표본으로 열려다 못 연 항목
    humans = Counter()               # by가 human:인 사람 개입
    not_human = Counter()            # human 단계지만 사람이 아님(총괄·다른 AI 지시, 사람 확인 건너뜀)
    scope_changes = []               # 두 번째부터의 범위안: 언제, 왜
    stops = []
    picks = {}                       # 항목 -> 고른 이유(마지막 결정이 picked인 항목만, 순서는 그 결정 순)
    pick_slot = {}                   # 항목 -> 마지막으로 고를 때 적은 자리(slot, 없으면 None)
    pick_by = {}                     # 항목 -> 마지막으로 고른 이(by)
    unpicked = set()                 # 마지막 결정이 unpicked인 항목
    directives = []                  # 사람의 추가 지시(이슈 #81): (결과, 값, by)

    for ev in events:
        step, item = ev["step"], ev.get("item")
        if step == "scope":
            if plan:
                scope_changes.append({"at": ev["at"], "reason": ev.get("reason")})
            plan = ev["plan"]
        elif step == "collect":
            collected.add(item)
            names[item] = ev["name"]
            links[url_key(ev["source"])].add(item)
            frm = ev.get("from") or [ev["source"]]
            item_sources[item] = frm if isinstance(frm, list) else [frm]
        elif step == "filter":
            decision[(item, ev["stage"])] = (ev["result"], ev.get("reason"))
        elif step == "rescue":
            rescued.add(item)
            names.setdefault(item, ev.get("name"))
            for u in urls_in(ev.get("note")):
                links[url_key(u)].add(item)
            if (ev.get("list") or "").startswith(HISTORY_PREFIX) and item not in collected:
                from_history[ev["list"]].add(item)
            if ev.get("list") and (ev.get("entry_id") or ev.get("entry")):
                rescued_entries[(ev["list"], ev.get("entry_id") or ev.get("entry"))] = item
        elif step == "assign":
            assigned.add(item)
        elif step == "read":
            if ev["result"] == "read":
                read.add(item)
            else:
                read_fail[item] = ev["result"]
                unread_why[item] = READ_FAIL_WORDS[ev["result"]]
        elif step == "skip":
            unread_why[item] = ev["reason"]
        elif step == "judge":
            judged[item] = (ev["result"], ev["useful"])
        elif step == "crosscheck":
            cross[(ev["list"], ev.get("entry_id") or ev["entry"])] = (ev["result"], ev.get("subsets") or [])
            if ev["list"].startswith(HISTORY_PREFIX):
                route_b[(ev["list"], ev.get("entry_id") or ev["entry"])] = (
                    ev.get("item") if ev["result"] == "found" else None, ev["entry"],
                    url_key(ev.get("url") or next(iter(urls_in(ev["entry"])), None)))
        elif step == "sample":
            if ev["result"] == "open-failed":
                sample_failed.add(item)      # 판정이 아니라 앞 판정을 지우지 않음
            else:
                samples[item] = ev["result"]
        elif step == "human":
            (humans if ev["by"].startswith("human:") else not_human)[ev["result"]] += 1
        elif step == "stop":
            stops.append(ev.get("reason"))
        elif step == "directive":
            directives.append({"kind": ev["result"], "value": ev["value"], "by": ev["by"], "source": ev["source"]})
        elif step == "pick":
            # 같은 항목은 마지막 결정을 따름(설계 SD_03 BR-SEL-03): 빼면(unpicked) 지금 고른 것에서 빠짐
            picks.pop(item, None)
            unpicked.discard(item)
            if ev["result"] == "picked":
                picks[item] = ev.get("reason")
                pick_slot[item] = ev.get("slot")
                pick_by[item] = ev.get("by")
            else:
                unpicked.add(item)

    stages = {}
    for (item, st), (res, why) in decision.items():
        s = stages.setdefault(st, {"reached": 0, "pass": 0, "drop": 0, "drop_reasons": Counter()})
        s["reached"] += 1
        s[res] += 1
        if res == "drop":
            s["drop_reasons"][why] += 1
    for s in stages.values():
        s["drop_reasons"] = dict(s["drop_reasons"].most_common())

    scope_stage = plan.get("scope_stage", 1)
    introduced = collected | rescued
    states = item_states(events)
    # 범위 단계 1..scope_stage 모두에 그 항목의 결정이 있어야 판정함. 하나라도 비면 미판정(버림이 있으면 범위 밖).
    # 단계 번호는 1부터의 정수라, 범위 안 서로 다른 단계 수가 scope_stage와 같으면 빠진 단계가 없음(번호 범위를 만들지 않음)
    recorded_in_scope = sorted({ev["stage"] for ev in events if ev["step"] == "filter" and ev["stage"] <= scope_stage})
    scope_items, undecided = set(), set()
    for i in introduced:
        got = [v for k, v in states.get(i, {}).items() if k <= scope_stage]
        if any(res == "drop" for res, _ in got):
            continue
        if len(got) < scope_stage:
            undecided.add(i)
        else:
            scope_items.add(i)
    seen = read & scope_items
    not_read = Counter()
    for i in scope_items - read:
        drops = [why for k, (res, why) in sorted(states.get(i, {}).items()) if k > scope_stage and res == "drop"]
        not_read[drops[-1] if drops else unread_why.get(i, "읽지 않음(이유 기록 없음)")] += 1

    def tally():
        return {"entries": 0, "found": 0}
    lists = defaultdict(lambda: {"entries": 0, "found": 0, "subsets": defaultdict(tally)})
    known_unseen = Counter()
    for (lst, key), (res, subsets) in cross.items():
        row = lists[lst]
        for t in [row] + [row["subsets"][x] for x in subsets]:
            t["entries"] += 1
            t["found"] += res == "found"
        if res == "missing" and (lst, key) not in rescued_entries:
            known_unseen[lst] += 1
    overlap = {}
    same_origin = set(plan.get("same_origin_lists") or [])
    for k, v in sorted(lists.items()):
        overlap[k] = {"entries": v["entries"], "found": v["found"], "rate": _rate(v["found"], v["entries"]),
                      "subsets": {n: {**x, "rate": _rate(x["found"], x["entries"])} for n, x in v["subsets"].items()}}
        if k in same_origin:          # 표시한 목록에만 칸을 더함(표시 없는 기록의 셈 결과는 전과 같음)
            overlap[k]["same_origin"] = True
        if k.startswith(HISTORY_PREFIX):
            new = from_history[k]
            overlap[k]["history"] = {"rescued": len(new), "passed": len(new & scope_items), "read": len(new & read),
                                     "useful": sum(1 for i in new if judged.get(i, (None, False))[1]), "picked": len(new & set(picks))}

    by_source = defaultdict(lambda: [0, 0])
    for i in collected:
        res = decision.get((i, 1))
        if res is None:
            continue
        for src in item_sources[i]:
            by_source[src][0] += 1
            by_source[src][1] += res[0] == "pass"
    seeds = set(plan.get("seed_sources") or [])
    pass_rate = {s: {"items": n, "pass": p, "rate": _rate(p, n), "seed": s in seeds}
                 for s, (n, p) in sorted(by_source.items(), key=lambda kv: _rate(kv[1][1], kv[1][0]))}

    numbered_b, others_b = _route_b([(rescued_entries.get(k) if i is None else i, entry, url)
                                     for k, (i, entry, url) in route_b.items()], names, links)

    unexplored = list(plan.get("unexplored", []))
    useful = sum(1 for _, u in judged.values() if u)
    failed = Counter(r for i, r in read_fail.items() if i not in read)
    out = {
        "flow": {
            "candidates": len(collected),
            "numbered": len(introduced),     # 번호를 받은 항목 = 후보 + 다른 목록에서 새로 되살림
            "stages": {st: stages[st] for st in sorted(stages)},
            "rescued": len(rescued),
            "rescued_from_drop": len(rescued & collected),
            "rescued_new": len(rescued - collected),
            "assigned": len(assigned),
            "read": len(read),
            "judged": len(judged),
            "useful": useful,
            "judge_values": dict(Counter(v for v, _ in judged.values()).most_common()),
            "read_failed": {k: failed[k] for k in READ_FAIL_WORDS if failed[k]},
            "read_not_judged": len(read - set(judged)),
        },
        "three": {
            "seen": {"read": len(seen), "in_scope": len(scope_items), "rate": _rate(len(seen), len(scope_items)),
                     "not_read": dict(not_read.most_common()), "scope_stage": scope_stage,
                     "undecided": len(undecided),
                     "recorded_stages_in_scope": recorded_in_scope,
                     "in_scope_means": _in_scope_means(scope_stage, recorded_in_scope),
                     "known_unseen": dict(sorted(known_unseen.items())),
                     "with_known_unseen": _with_known_unseen(len(seen), len(scope_items), known_unseen)},
            "overlap": overlap,
            "unexplored": {"count": len(unexplored), "names": unexplored},
        },
        "missed": estimate_missed(len(collected), len(numbered_b) + others_b, len(numbered_b & collected)),
        "pass_rate_by_source": pass_rate,
        "has_seed_sources": bool(seeds),
        "not_reproduced": plan.get("not_reproduced"),
        # 표본 열기 실패(open-failed)는 판정이 아니라 본 수·잘못 버림에 넣지 않음. 판정은 항목마다 마지막 판정을 따르고,
        # 열지 못함은 판정이 한 번도 없는 항목만 셈(판정 뒤 다시 열다 실패해도 앞 판정이 남음)
        "samples": {"checked": len(samples),
                    "wrong_drop": sum(r == "wrong-drop" for r in samples.values()),
                    "not_opened": len(sample_failed - set(samples))},
        "human": dict(humans),
        "not_human": dict(not_human),
        "stops": stops,
        "picks": {"count": len(picks), "items": [{"item": i, "name": names.get(i), "reason": r} for i, r in sorted(picks.items())]},
        "scope_changes": scope_changes,
        # 자리별 수(이슈 #59): 지금 고른 것을 자리마다. 자리를 적지 않은 고름은 no_slot, 뺀 것은 unpicked
        "pick_slots": {"count": len(picks),
                       "by_slot": {k: sum(pick_slot[i] == k for i in picks) for k in slots_of(events)},
                       "no_slot": sum(pick_slot[i] is None for i in picks),
                       "unpicked": len(unpicked),
                       # 항목 번호별 자리(검토 1/2 지적 1): found.md를 자리별로 옮길 때 씀. 자리 안 적었으면 None.
                       # by는 마지막으로 고른 이(화면에서 사람이 고름·AI가 고름을 나눠 보임, 지적 3)
                       "by_item": [{"item": i, "slot": pick_slot[i], "by": pick_by[i]} for i in sorted(picks)]},
    }
    if directives:      # 추가 지시가 있는 기록에만 칸을 더함(지시 없는 기록의 셈 결과는 전과 같음, 이슈 #81)
        out["directives"] = {"count": len(directives), "by_kind": dict(Counter(d["kind"] for d in directives)),
                             "items": directives}
    return out


def with_cells(counts, events):
    """센 결과에 켜지는 칸의 판(cells)을 더한 새 것. 지도와 슬라이드만 쓴다. 자리가 한 번도 적히지 않은 기록이면 그대로."""
    cells = _cells(events)
    return {**counts, "cells": cells} if cells else counts


def _cells(events):
    """자리마다 모은 수와 읽은 수(켜지는 칸의 판). 항목의 자리는 모을 때 적은 것보다 고를 때 적은 것을 따른다(plugin-map/hooks/map.ts 의 places 와 같은 규칙).
    lit 은 하나라도 읽은 자리의 수, no_slot 은 읽었지만 어느 자리인지 적히지 않은 항목의 수. 자리가 한 번도 적히지 않은 기록이면 None."""
    at, read = {}, {ev["item"] for ev in events if ev["step"] == "read" and ev["result"] == "read"}
    for ev in events:
        if ev.get("slot") and (ev["step"] in ("collect", "rescue") or ev["step"] == "pick" and ev["result"] == "picked"):
            at[ev["item"]] = ev["slot"]
    if not at and not any(ev.get("closed") for ev in events):
        return None
    by = {k: {"found": sum(v == k for v in at.values()), "read": sum(at.get(i) == k for i in read)} for k in slots_of(events)}
    return {"count": len(by), "lit": sum(x["read"] > 0 for x in by.values()), "by_slot": by, "no_slot": sum(at.get(i) not in by for i in read)}


def _route_b(lines, names, links):
    """경로 B에서 서로 다른 자료: (항목 번호 집합, 번호 없는 자료 수). lines: [(항목 번호 또는 None, 이름, 주소 열쇠 또는 None)].
    1. 번호가 있는 줄(겹침, 되살림)은 번호로 한 번. 번호가 다르면 이름이나 주소가 같아도 다른 자료
    2. 번호 없는 줄은 그 주소를 쓰는 항목이 하나뿐이고 그것이 경로 B에 있거나, 이름이 경로 B의 번호 있는 것과 같으면 그 항목.
       이름이 같아도 양쪽에 주소가 있고 서로 다르면 다른 자료
    3. 남은 번호 없는 줄끼리는 주소가 같으면 하나, 주소가 다르면 이름이 같아도 다른 자료. 한쪽이라도 주소가 없으면 이름으로 맞춤
    names: 항목 번호 -> 이름, links: 주소 열쇠 -> 그 주소를 쓰는 항목들."""
    numbered = {i for i, _, _ in lines if i is not None}
    at = defaultdict(set)            # 주소 열쇠 -> 항목들(이력 줄에 적힌 주소까지)
    for u, items in links.items():
        at[u] |= items
    for i, _, u in lines:
        if i is not None:
            at[u].add(i)
    urls_of = defaultdict(set)       # 항목 -> 그 항목의 주소 열쇠들
    for u, items in at.items():
        for i in items if u else ():
            urls_of[i].add(u)
    called = defaultdict(set)        # 이름 -> 경로 B의 번호 있는 항목들
    for i, entry, _ in lines:
        if i is not None:
            for n in filter(None, (entry, names.get(i))):
                called[same_name(n)].add(i)

    def joined(name, u):
        if u and len(at[u]) == 1 and at[u] <= numbered:
            return True
        return any(not u or not urls_of[i] or u in urls_of[i] for i in called.get(name, ()))
    left = [(same_name(entry), u) for i, entry, u in lines if i is None and not joined(same_name(entry), u)]
    urls, named = {u for _, u in left if u}, {n for n, u in left if u}
    return numbered, len(urls) + len({n for n, u in left if not u} - named)


def estimate_missed(a, b, common):
    """넷째 숫자: 두 경로가 찾은 수 a·b와 함께 찾은 수 common으로 아직 못 찾았을 수를 추정(Chapman, 서비스 명세 R-17).
    전체 N = (a+1)(b+1)/(common+1) - 1, 못 찾았을 수 = N - (a+b-common) = (a-common)(b-common)/(common+1).
    95% 범위는 ±1.96√분산, 아래끝은 0에서 자름. 정수로 보임: 가운데 반올림, 아래끝 내림, 위끝 올림."""
    out = {"route_a": a, "route_b": b, "common": common, "status": "not_estimable", "why": None,
           "missing": None, "low": None, "high": None}
    if not common:
        return {**out, "why": NOT_ESTIMABLE["no-common" if b else "no-second-route"]}
    left = (a - common) * (b - common)
    mid = left / (common + 1)
    half = 1.96 * math.sqrt((a + 1) * (b + 1) * left / ((common + 1) ** 2 * (common + 2)))
    return {**out, "status": "estimated", "missing": math.floor(mid + 0.5),
            "low": max(0, math.floor(mid - half)), "high": math.ceil(mid + half)}


def item_states(events):
    """항목마다 단계별 지금 결정 {stage: (결과, 이유)}. 사건 순서대로 적용한다.
    - 되살림은 그 항목이 실제로 버려졌던 단계만 "rescued"(통과)로 바꾼다. 그 뒤 단계는 기록이 있어야 통과
    - 모은 적 없이 다른 목록에서 새로 들어온 항목은, 되살린 때까지 기록된 거르기 단계를 대신 통과한 것으로 본다
      (그때 다른 후보가 거친 단계를 맞춰 보기로 대신함). 그 뒤 단계는 기록이 있어야 통과.
      그런 항목을 다시 버렸다가 다시 되살리면 버린 단계만 되살림(모은 항목과 같게). 들어온 뒤 생긴 단계를
      다시 되살림으로 대신 통과시키지 않음
    - 그 뒤의 거르기는 다시 덮어쓴다"""
    states = defaultdict(dict)
    collected, entered, stages_so_far = set(), set(), set()
    for ev in events:
        step, item = ev.get("step"), ev.get("item")
        if step == "collect":
            collected.add(item)
        elif step == "filter":
            states[item][ev["stage"]] = (ev["result"], ev.get("reason"))
            stages_so_far.add(ev["stage"])
        elif step == "rescue":
            st = states[item]
            if item not in collected and item not in entered:
                entered.add(item)                    # 다른 목록에서 처음 들어옴: 그때까지의 단계를 대신 통과
                for k in stages_so_far:
                    st.setdefault(k, ("rescued", ev.get("reason")))
            for k, (res, _) in list(st.items()):     # 실제로 버린 단계는 되살림
                if res == "drop":
                    st[k] = ("rescued", ev.get("reason"))
    return states


def dropped_now(events, stage=None):
    """지금 버림 상태인 (항목, 단계, 이유). 되살린 뒤 다시 버린 것도 들어감."""
    return sorted((i, k, why) for i, st in item_states(events).items() for k, (res, why) in st.items()
                  if res == "drop" and (stage is None or k == stage))


def count_file(path, require_clean=True):
    return count_events(load(path), require_clean, file_written_at(path))


def _in_scope_means(scope_stage, recorded):
    """분모 글. 범위 단계까지 거르기 사건이 하나도 없는 단계가 있으면 그 개수를 함께 적음(그 단계 때문에 모두 미판정)."""
    text = f"거르기 {scope_stage}단계까지 통과했거나 되살린 항목"
    missing = scope_stage - len(recorded)
    if missing:
        shown = ", ".join(map(str, recorded)) or "없음"
        text += f" (기록에 있는 거르기 단계: {shown}. 거르기 사건이 하나도 없는 단계 {missing:,}개, 그래서 모두 미판정)"
    return text


def _with_known_unseen(read, in_scope, known_unseen):
    """본 비율의 다른 안: 알지만 안 본 것(모든 목록 합)까지 분모에 넣음. 읽음은 범위 안에서 읽은 수 그대로."""
    known = sum(known_unseen.values())
    return {"read": read, "known_unseen": known, "denom": in_scope + known, "rate": _rate(read, in_scope + known)}


def _rate(a, b):
    return round(a / b, 3) if b else None


def report(c, low=0.5):
    """사람이 읽는 짧은 보고. 숫자는 모두 c(기록에서 센 값)에서만 가져온다.
    넷째 숫자(missed)가 없는 셈 결과는 이전 판(이슈 #234 전)의 것이라 ④ 줄 없이 그 판의 글자 그대로 냄."""
    f, t = c["flow"], c["three"]
    out = ["[흐름]", f"후보 {f['candidates']:,}"]
    if f["rescued"]:      # 있던 "후보 N" 줄은 글자 그대로 두고 다음 줄에 덧붙임(후보에는 되살린 새 항목이 안 들어감)
        out.append(f"   +되살림 {f['rescued']:,}: 버린 것에서 {f['rescued_from_drop']:,}, 다른 목록에서 새로 "
                   f"{f['rescued_new']:,} → 번호 받은 항목 {f['numbered']:,}")
    for st, s in f["stages"].items():
        why = ", ".join(f"{k} {v:,}" for k, v in s["drop_reasons"].items())
        out.append(f"거르기 {st}단계: 도달 {s['reached']:,}, 통과 {s['pass']:,}, 버림 {s['drop']:,}" + (f" ({why})" if why else ""))
    out.append(f"되살림 {f['rescued']:,} (버린 것에서 {f['rescued_from_drop']:,}, 다른 목록에서 새로 {f['rescued_new']:,})")
    out.append(f"맡김 {f['assigned']:,}, 읽음 {f['read']:,}, 판정 {f['judged']:,}, 쓸모 {f['useful']:,}")
    if f["read_failed"]:
        why = ", ".join(f"{READ_FAIL_WORDS[k]} {v:,}" for k, v in f["read_failed"].items())
        out.append(f"열었으나 못 읽음(읽음에 안 셈) {sum(f['read_failed'].values()):,} ({why})")
    if f["read_not_judged"]:
        out.append(f"미판정(읽었으나 판정 없음) {f['read_not_judged']:,}")
    s = t["seen"]
    out += ["", "[세 숫자]",
            f"① 범위 안에서 본 수: {s['read']:,} / {s['in_scope']:,} ({_pct(s['rate'])})",
            f"   분모: {s['in_scope_means']}"]
    if c.get("not_reproduced"):
        out.append(f"   재현 못 한 숫자(범위안에 적힘): {c['not_reproduced']}")
    for k, v in s["not_read"].items():
        out.append(f"   안 읽음: {k} {v:,}")
    if s["undecided"]:
        out.append(f"   거르기 {s['scope_stage']}단계까지 기록이 빠진 항목(미판정, 범위 안에 넣지 않음): {s['undecided']:,}")
    for k, v in s["known_unseen"].items():
        out.append(f"   알지만 안 본 것(분모 밖, {k}에만 있고 번호를 받지 않음): {v:,}")
    w = s["with_known_unseen"]
    out.append(f"   알지만 안 본 것까지 분모에 넣으면: {w['read']:,} / {w['denom']:,} ({_pct(w['rate'])})")
    if t["overlap"]:
        for k, v in t["overlap"].items():
            out.append(f"② 다른 목록과 겹침 {k}(목록 전체): {v['found']:,} / {v['entries']:,} ({_pct(v['rate'])})"
                       + (f" {SAME_ORIGIN_MARK}" if v.get("same_origin") else ""))
            if "history" in v:
                h = v["history"]
                out.append(f"   이 이력에서 새로 되살림 {h['rescued']:,} → 거르기 통과 {h['passed']:,} → 읽음 {h['read']:,} → "
                           f"쓸모 {h['useful']:,} → 고름 {h['picked']:,}")
            for n, x in v["subsets"].items():
                out.append(f"   {n}: {x['found']:,} / {x['entries']:,} ({_pct(x['rate'])})")
    else:
        out.append("② 다른 목록과 겹침: 대조 기록 없음")
    u = t["unexplored"]
    out.append(f"③ 어느 목록에도 없는 곳(이름만): {u['count']}" + (f" ({', '.join(u['names'])})" if u["names"] else ""))
    m = c.get("missed")
    if m:
        if m["status"] == "estimated":
            out += [f"④ 아직 못 찾았을 수(추정): 약 {m['missing']:,} (95% 범위 {m['low']:,}~{m['high']:,})", f"   {MISSED_NOTE}"]
        else:
            out.append(f"④ 아직 못 찾았을 수(추정): 추정 불가 — {m['why']}")
        out.append(f"   우리가 모은 것 {m['route_a']:,}, 다른 도구가 찾은 것 {m['route_b']:,}, 함께 찾은 것 {m['common']:,}")
    lows = [(k, v) for k, v in c["pass_rate_by_source"].items() if v["rate"] is not None and v["rate"] < low]
    out += ["", f"[1단계 통과율 {int(low * 100)}% 미만 출처, 모든 출처 기준] {len(lows)}개 — 버린 쪽 표본을 먼저 볼 곳"]
    if c["has_seed_sources"]:
        seed_lows = [k for k, v in lows if v["seed"]]
        out.append(f"   그중 일부러 고른 씨앗 출처: {len(seed_lows)}개(* 표시)")
    out += [f"   {v['rate']:.2f} ({v['pass']}/{v['items']}) {k}{' *' if v['seed'] else ''}" for k, v in lows[:20]]
    if len(lows) > 20:
        out.append(f"   … 그 밖 {len(lows) - 20}개")
    smp = c["samples"]
    out.append(f"[버린 쪽 표본] 본 수 {smp['checked']}, 잘못 버림 {smp['wrong_drop']}"
               + (f", 열지 못함 {smp['not_opened']}" if smp.get("not_opened") else ""))
    if c["human"]:
        out.append("[사람 개입] " + ", ".join(f"{k} {v}" for k, v in c["human"].items()))
    if c["not_human"]:
        out.append("[사람 아닌 지시·사람 확인 건너뜀, 사람 개입에 안 셈] "
                   + ", ".join(f"{k} {v}" for k, v in c["not_human"].items()))
    for ch in c["scope_changes"]:
        out.append(f"[범위안 바꿈] {ch['at']} {ch['reason']}")
    if c["picks"]["count"]:
        out.append(f"[고른 것] {c['picks']['count']}개")
        out += [f"   {p['item']} {p['name']}: {p['reason']}" for p in c["picks"]["items"][:20]]
    ps = c["pick_slots"]
    out.append(f"[고른 것 자리별] 고른 것 {ps['count']}개: "
               + ", ".join(f"{(OLD_SLOTS if len(ps['by_slot']) == len(OLD_SLOTS) else ALL_SLOTS)[k]} {v}" for k, v in ps["by_slot"].items())
               + (f", 자리 안 적음 {ps['no_slot']}" if ps["no_slot"] else "")
               + (f" (뺀 것 {ps['unpicked']})" if ps["unpicked"] else ""))
    out.append("[멈춤] " + (" / ".join(c["stops"]) if c["stops"] else "멈춤 기록 없음"))
    return "\n".join(out)


def _pct(r):
    return "-" if r is None else f"{r * 100:.1f}%"
