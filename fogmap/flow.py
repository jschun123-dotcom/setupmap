"""조사 기록 여러 개(또는 DB의 프로젝트 하나)에서 한 장짜리 조사 순서도 화면(시안)과 같은 내용의 JSON을 만든다(이슈 #81).

    python -m fogmap.flow 칸.json 화면.html 기록.jsonl [기록2.jsonl 폴더/ ...] [--json 순서도.json] [--tree 나무.html]
    python -m fogmap.db flow 안개.db --project 1 화면.html [--json 순서도.json] [--tree 나무.html]   DB에서 프로젝트 하나

보이는 것
- 칸마다 한 줄. 조사 하나가 실제로 어떤 차례로 돌았는지: 기록을 번호 순서로 읽어, 같은 단계가 이어진 사건을 한 토막으로
  묶어(segments) 차례대로 늘어놓음. 토막마다 사건 수, 결과별 수, 표시(범위안 바꿈·다시 거름·다시 모음·사람이 끼어듦·
  사람의 추가 지시·잘못 버림 발견), 주소를 연 사건 수(읽기·표본 사건 가운데 출처가 웹 주소이고 열기 실패(open-failed)가 아닌 것), 검색어 수(모으기 사건의 query)
- 조사마다 "단계별 합": fogmap.count 결과 그대로(후보, 거르기 단계별 통과·버림, 표본, 맞춰 보기, 되살림, 맡김, 읽음,
  판정·쓸모, 고름, 사람 개입, 추가 지시, 멈춤 이유)
- 토막을 누르면 그 토막의 항목 목록(이슈 #97, segments[].items: 토막 사건 하나에 한 줄, 같은 차례). 모으기는 어디서·
  검색어·출처, 거르기는 통과와 버림(버린 것마다 이유와 규칙), 표본·되살림은 결과와 이유, 읽기는 읽음과 못 연 것, 판정은
  쓸모 있음/없음과 이유, 고르기는 고름(자리·이유)과 고름 뺌, 범위안은 앞 범위안과 다른 칸의 전후(changes), 추가 지시는 값과
  그 지시가 바꾸는 칸의 앞 → 뒤와 받았는지, 사람 확인은 본 범위안과 바로 다음 범위안에서 바뀐 것(effect, 없으면 '기록 없음').
  이유가 없으면 '이유 기록 없음'으로 드러냄. 거르기·읽기·판정·고르기 토막은 io(들어옴·남음·빠짐)와 빠진 목록으로 가는 고리
- 조사마다 검색어 보기(queries: 검색어마다 낸 후보·남은 것, 검색어 칸이 없으면 recorded False)와 읽었으나 고르지 않은 것
  (not_picked: 판정 이유와 고르지 않은 이유를 따로, 고르지 않은 이유가 기록에 없으면 '이유 기록 없음')
- 이유가 빠진 기록을 어디까지 받나(파일·DB 같음, 검토 1/2 지적 4)
  - 안 받음: 버림·되살림·멈춤·고름·고름 뺌·안 읽음·확인 건너뜀·바꾼 범위안에 이유가 없는 기록. 파일은 기록 검사(E_NO_REASON)가
    막아 화면을 만들지 않고, DB는 넣을 때 같은 검사와 DB 규칙(chk_ev_reason)이 막음. 그래서 화면의 버린 것에는 늘 이유가 있음
  - 받아서 '이유 기록 없음'으로 보임: 판정·버린 쪽 표본·사람 확인·추가 지시에 이유가 없는 기록, 읽었으나 고르지 않은 이유
  - 범위 단계(scope_stage)는 칸이 없으면 1로 보고, null로 적은 것은 기록 검사가 막음
- --tree로 출처 나무 화면의 상대 주소를 주면(스킴·호스트가 있으면 거부) 항목마다 나무주소#run=조사&item=번호 고리(나무 화면이 그 항목을 펼치고 계보를 보임)
- 기록에 검색 횟수와 페이지 열기 횟수 자체는 없음(조사의 usage.log에만 있음). 그래서 "주소를 연 사건 수"로 대신하고 그렇게 적음

지킬 것
- 숫자는 모두 이 모듈이 만든 JSON의 값. 단계별 합은 fogmap.count 결과(파일 count_file, DB db.count_run) 그대로의 경로를 씀.
  토막의 수는 기록 사건을 차례대로 묶은 것이고, 테스트가 단계마다 토막 사건 수의 합 = 그 단계 사건 수인지 본다.
  화면(HTML·스크립트)은 세지 않는다. 칸 안 조사끼리 더하지 않는다.
- 바깥 자원을 불러오지 않는다(인터넷 없이 열림). 기록에서 온 글은 모두 이스케이프한다.
"""

import argparse
import itertools
import json
import os
import sys
from collections import Counter
from urllib.parse import urlencode, urlsplit

from . import view
from .count import RecordError, count_file, dropped_now
from .project import MapError, _cell_order, _run_info, load_cells, record_files
from .record import ALL_SLOTS, COMMON_FIELDS, directive_taken, load, slots_of
from .view import RESULT_NAMES, SameFileError, _e, lab, num, refuse_same_file

STEP_LABELS = {
    "human": "사람 확인·개입", "directive": "사람의 추가 지시", "scope": "범위 정하기", "collect": "모으기",
    "filter": "거르기", "sample": "버린 쪽 표본", "crosscheck": "맞춰 보기", "rescue": "되살리기", "assign": "읽기 맡김",
    "read": "읽기", "skip": "안 읽기로 함", "judge": "판정", "pick": "고르기", "stop": "멈춤",
    "order": "읽을 차례",
    "target": "설치 대상 확인",      # #74(이슈 #72)에서 더한 단계. 고른 뒤·멈춤 뒤에도 덧붙음
}
MARKS = {"scope-change": "범위안 바꿈", "refilter": "다시 거름", "recollect": "다시 모음", "human": "사람이 끼어듦",
         "directive": "사람의 추가 지시", "wrong-drop": "잘못 버림 발견"}
OPEN_STEPS = ("read", "sample")
WHO = {"human": "사람", "ai": "AI", "rule": "규칙"}


def who_of(by):
    """by 앞머리(human:/ai:/rule:)로 사람·AI·규칙을 나눈 말."""
    return WHO.get(str(by or "").split(":")[0], "모름")
# 토막을 펼친 목록(이슈 #97): 들어온 것 → 남은 것 → 빠진 것을 나누는 단계와 남은 결과(그 밖 결과가 빠진 것)
IO_KEPT = {"filter": lambda ev: ev.get("result") == "pass", "read": lambda ev: ev.get("result") == "read",
           "judge": lambda ev: ev.get("useful") is True, "pick": lambda ev: ev.get("result") == "picked"}
IO_WORDS = {"filter": ("통과", "버림"), "read": ("읽음", "못 연 것·글 못 읽음·성공 모름"), "judge": ("쓸모 있음", "쓸모 없음"),
            "pick": ("고름", "고름 뺌")}
NO_REASON = "이유 기록 없음"
NO_QUERY = '<span class="nr">검색어 기록 없음</span>'
PLAN_NAMES = {"purpose": "목적", "sources": "볼 곳", "verify_lists": "검증 목록", "stop_rule": "멈춤 기준",
              "unexplored": "이름만 아는 곳", "scope_stage": "범위 단계", "seed_sources": "일부러 고른 볼 곳",
              "excluded_on_purpose": "일부러 뺀 볼 곳", "not_reproduced": "다시 못 하는 것", "useful_rule": "쓸모 판정 기준",
              "same_origin_lists": "같은 원천 목록", "queries": "더한 검색어", "recheck": "다시 볼 항목", "project_types": "프로젝트의 종류"}
PLAN_DEFAULTS = {"scope_stage": 1}
DIRECTIVE_KEYS = {"add-source": ("sources", "excluded_on_purpose"), "drop-source": ("sources", "excluded_on_purpose"),
                  "add-query": ("queries",), "recheck": ("recheck",)}       # 추가 지시가 바꾸는 범위안 칸(record.directive_taken과 같음)
FOLD_STEPS = {"read", "judge"}      # 항목마다 읽기·판정을 번갈아 적은 토막은 접어서 보임(FOLD_MIN개 이상 이어질 때)
FOLD_MIN = 4


def _plan_changes(before, after):
    """범위안 두 개의 다른 칸: [{"key", "name", "before", "after"}]. 처음 범위안이면 before가 모두 None."""
    # 범위 단계가 없으면 1(fogmap.count와 같은 기본값. DB는 빈칸을 1로 넣어 두므로 파일·DB가 같게 보이도록 맞춤)
    before = {**PLAN_DEFAULTS, **before} if before else {}
    after = {**PLAN_DEFAULTS, **after} if isinstance(after, dict) else {}
    out = []
    keys = set(after) | set(before)      # 칸 차례는 PLAN_NAMES 차례, 그 밖은 이름순(파일·DB에서 칸 차례가 달라도 같게)
    for k in [k for k in PLAN_NAMES if k in keys] + sorted(k for k in keys if k not in PLAN_NAMES):
        b, a = before.get(k), after.get(k)
        if b != a:
            out.append({"key": k, "name": PLAN_NAMES.get(k, k), "before": b, "after": a})
    return out


def _around(events):
    """사람 확인(human)·추가 지시(directive) 사건 번호마다 (바로 앞 사건이 범위안인가, 앞 범위안, 바로 다음 범위안).
    앞 범위안은 그때까지의 마지막 scope 사건, 바로 다음 범위안은 이어진 human·directive 사건들 바로 뒤가 scope일 때 그 사건.
    없으면 None(화면에 '기록 없음'): 멀리 떨어진 범위안을 이 사건의 결과로 잇지 않음."""
    out, before, last, wait = {}, None, None, []
    for ev in events:
        step = ev.get("step")
        if step in ("human", "directive"):
            out[ev.get("seq")] = (last == "scope", before, None)
            wait.append(ev.get("seq"))
        else:
            if step == "scope":
                for k in wait:
                    out[k] = out[k][:2] + (ev,)
                before = ev
            wait = []
        last = step
    return out


def _plan(ev):
    return ev["plan"] if ev is not None and isinstance(ev.get("plan"), dict) else None


def _effect(ev, around, plans):
    """사람 확인·추가 지시의 전후(검토 1/2 지적 3): before_seq·after_seq(앞·바로 다음 범위안의 사건 번호, 없으면 None)와
    changes. 지시는 그 지시가 바꾸는 칸의 전후와 taken(바로 다음 범위안이 받았나, 범위안이 없으면 None).
    사람 확인은 앞 → 바로 다음 범위안에서 달라진 칸(둘 다 있을 때)과, 범위안 바로 뒤면 본 범위안이 바꾼 칸(checked)."""
    right_after, b, a = around[ev.get("seq")]
    bp, ap = _plan(b), _plan(a)
    out = {"before_seq": b.get("seq") if b else None, "after_seq": a.get("seq") if a else None}
    if ev.get("step") == "directive":
        kind, value = ev.get("result"), ev.get("value")
        out["taken"] = directive_taken(kind, value, ap) if ap is not None else None
        out["changes"] = [{"key": k, "name": PLAN_NAMES[k], "before": (bp or {}).get(k), "after": (ap or {}).get(k)}
                          for k in DIRECTIVE_KEYS.get(kind, ())
                          # 뺀 볼 곳 칸은 이 지시와 상관있을 때만(빼기 지시이거나, 빼 두었던 볼 곳을 다시 더함)
                          if k != "excluded_on_purpose" or kind == "drop-source"
                          or value in ((bp or {}).get(k) or []) + ((ap or {}).get(k) or [])]
        return out
    out["changes"] = _plan_changes(bp, ap) if bp is not None and ap is not None else []
    first = right_after and plans.get(b.get("seq")) is None
    out["checked"] = {"first": first, "changes": [] if first else _plan_changes(plans[b.get("seq")], bp)} if right_after else None
    return out


def entries(evs, names, plans, around, slots=ALL_SLOTS):
    """토막 사건 하나마다 펼친 목록 한 줄(이슈 #97). 화면은 이 목록을 다시 세지 않고 그대로 보임.
    공통 칸(seq, result, by, source)과 이유(reason, 없으면 None → 화면에 '이유 기록 없음'), 항목 번호와 이름
    (사건에 이름이 없으면 모으기·되살리기에서 붙인 이름), 그 밖 칸은 extra에 그대로. 범위안은 앞 범위안과 다른 칸(changes).
    사람 확인·추가 지시는 전후(effect, _effect)."""
    out = []
    for ev in evs:
        i = ev.get("item")
        e = {"seq": ev.get("seq"), "item": i, "name": ev.get("name") or names.get(i), "result": ev.get("result"),
             "by": ev.get("by"), "who": who_of(ev.get("by")), "source": ev.get("source"), "reason": ev.get("reason"),
             "extra": {k: v for k, v in ev.items() if k not in COMMON_FIELDS and k not in ("item", "name", "reason", "plan")}}
        if ev.get("step") == "scope":
            e["changes"] = _plan_changes(plans.get(ev.get("seq")), ev.get("plan"))
            e["first"] = plans.get(ev.get("seq")) is None
        if ev.get("step") in ("human", "directive"):
            e["effect"] = _effect(ev, around, plans)
        if ev.get("step") == "pick" and ev.get("slot"):
            e["slot_name"] = slots.get(ev["slot"], ev["slot"])
        out.append(e)
    return out


def segments(events):
    """기록 사건 → 토막 목록. 같은 단계가 이어진 사건을 한 토막으로."""
    out, decided, scopes, filtered = [], set(), 0, False
    names, plans, prev, around = {}, {}, None, _around(events)
    for ev in events:
        if ev.get("item") is not None and ev.get("name") and ev.get("item") not in names:
            names[ev["item"]] = ev["name"]
        if ev.get("step") == "scope":
            plans[ev.get("seq")] = prev          # 이 범위안 바로 앞의 범위안(없으면 None = 처음)
            prev = ev.get("plan") if isinstance(ev.get("plan"), dict) else {}
    for step, grp in itertools.groupby(events, key=lambda ev: ev.get("step")):
        evs = list(grp)
        marks = []
        # 토막 안도 사건 차례대로 봄(같은 토막 안에서 범위안을 잇달아 바꾸거나 같은 항목을 다시 거른 것, 검토 1/2 지적 3)
        if step == "scope":
            if scopes or len(evs) > 1:
                marks.append("scope-change")
            scopes += len(evs)
        if step == "filter":
            again = False
            for ev in evs:
                k = (ev.get("item"), ev.get("stage"))
                again = again or k in decided
                decided.add(k)
            if again:
                marks.append("refilter")
            filtered = True
        if step == "collect" and filtered:
            marks.append("recollect")
        if any(str(ev.get("by", "")).startswith("human:") for ev in evs):
            marks.append("human")
        if step == "directive":
            marks.append("directive")
        if step == "sample" and any(ev.get("result") == "wrong-drop" for ev in evs):
            marks.append("wrong-drop")
        seg = {"step": step, "label": STEP_LABELS.get(step, step), "first_seq": evs[0].get("seq"),
               "last_seq": evs[-1].get("seq"), "events": len(evs), "results": dict(Counter(ev.get("result") for ev in evs)),
               "marks": marks, "mark_names": [MARKS[m] for m in marks],
               "opened": sum(1 for ev in evs if step in OPEN_STEPS and ev.get("result") not in ("open-failed", "open-unknown")
                             and str(ev.get("source", "")).startswith(("http://", "https://"))),
               "queries": len({ev["query"] for ev in evs if step == "collect" and ev.get("query")})}
        # 누가 무엇을 더했나(검토 1/2 지적 5): 지시는 값과 적은 이, 범위안은 적은 이(사람이 바꾼 것과 AI가 바꾼 것을 가름)
        if step == "directive":
            seg["values"] = [{"kind": ev.get("result"), "value": ev.get("value"), "by": ev.get("by"), "who": who_of(ev.get("by")),
                              "reason": ev.get("reason")} for ev in evs]
        if step == "scope":
            seg["writers"] = [{"seq": ev.get("seq"), "by": ev.get("by"), "who": who_of(ev.get("by"))} for ev in evs]
        seg["items"] = entries(evs, names, plans, around, slots_of(events))
        if step in IO_KEPT:      # 들어온 수 → 남은 수 → 빠진 수(사건 수로, 남은 결과 밖은 모두 빠진 것)
            kept = sum(1 for ev in evs if IO_KEPT[step](ev))
            seg["io"] = {"in": len(evs), "kept": kept, "out": len(evs) - kept}
        out.append(seg)
    return out


def folds(segs):
    """읽기·판정이 번갈아 FOLD_MIN개 이상 이어진 토막 묶음: [{"start", "end"(포함), "segments", "events": {단계: 사건 수}}]."""
    out, i = [], 0
    while i < len(segs):
        j = i
        while j < len(segs) and segs[j]["step"] in FOLD_STEPS:
            j += 1
        if j - i >= FOLD_MIN:
            ev = {}
            for s in segs[i:j]:
                ev[s["step"]] = ev.get(s["step"], 0) + s["events"]
            out.append({"start": i, "end": j - 1, "segments": j - i, "events": ev})
        i = max(j, i + 1)
    return out


def run_node(run, events, c):
    segs = segments(events)
    totals = {}
    for s in segs:
        totals[s["step"]] = totals.get(s["step"], 0) + s["events"]
    # count 결과는 JSON으로 한 번 옮긴 꼴로 둠(거르기 단계 번호 열쇠가 글). 화면 경로와 내보낸 JSON이 같은 열쇠를 쓰게
    scopes = [ev for ev in events if ev.get("step") == "scope"]
    changes = [{"seq": ev.get("seq"), "at": ev.get("at"), "by": ev.get("by"), "who": who_of(ev.get("by")),
                "reason": ev.get("reason")} for ev in scopes[1:]]          # 두 번째부터가 바꾼 범위안(count의 scope_changes와 같은 차례)
    return {"run": run, "segments": segs, "folds": folds(segs), "step_events": totals, "scope_changes": changes,
            "queries": queries(events), "not_picked": not_picked(events, c),
            "count": json.loads(json.dumps(c, ensure_ascii=False))}


def queries(events):
    """검색어 보기(이슈 #97): 모으기 사건의 query마다 낸 후보 수(그 검색어로 번호 받은 항목)와 남은 수(그 가운데 지금
    버림 상태가 아닌 것, fogmap.count.dropped_now). 검색어가 없는 후보는 query None 한 줄로. 모으기 사건에 query가
    하나도 없으면 recorded False(옛 기록·다른 도구 기록: 화면에 '검색어 기록 없음')."""
    dropped = {i for i, _, _ in dropped_now(events)}
    rows, seen = {}, set()
    for ev in events:
        if ev.get("step") != "collect" or ev.get("item") in seen:
            continue
        seen.add(ev.get("item"))
        q = ev.get("query") or None
        r = rows.setdefault(q, {"query": q, "sources": [], "candidates": 0, "left": 0})
        r["candidates"] += 1
        r["left"] += ev.get("item") not in dropped
        for x in ev.get("from") or []:
            if x not in r["sources"]:
                r["sources"].append(x)
    out = [r for q, r in rows.items() if q is not None] + ([rows[None]] if None in rows else [])
    return {"recorded": any(r["query"] is not None for r in out), "rows": out}


def not_picked(events, c):
    """읽었으나 지금 고르지 않은 항목. 판정(judge: 마지막 판정의 쓸모·결과·이유, 없으면 None)과 고르지 않은 이유
    (not_picked: 마지막 고름 뺌의 이유, 그 사건이 없으면 None)를 따로 둠(검토 1/2 지적 2). 판정 이유를 고르지 않은 이유로
    옮겨 적지 않음: 쓸모 있다고 판정하고 안 고른 항목은 기록에 이유가 없는 것. 뺀 뒤 다시 판정해도 뺀 이유는 남음.
    고른 것은 count의 picks.items."""
    picked = {x["item"] for x in c["picks"]["items"]}
    names, read, judged, unpicked = {}, [], {}, {}
    for ev in events:
        i = ev.get("item")
        if i is not None and ev.get("name") and i not in names:
            names[i] = ev["name"]
        if ev.get("step") == "read" and ev.get("result") == "read" and i not in read:
            read.append(i)
        elif ev.get("step") == "judge":
            judged[i] = {"useful": ev.get("useful"), "result": ev.get("result"), "reason": ev.get("reason")}
        elif ev.get("step") == "pick" and ev.get("result") == "unpicked":
            unpicked[i] = {"kind": "unpicked", "reason": ev.get("reason")}
    return [{"item": i, "name": names.get(i), "judge": judged.get(i), "not_picked": unpicked.get(i)}
            for i in read if i not in picked]


def check_tree(tree):
    """--tree 값이 이 화면에서 본 상대 주소인지 본다(검토 1/2 지적 1). 아니면 MapError. 이스케이프만으로는 javascript: 같은
    주소나 바깥 주소를 막지 못함. 거부: 빈 글·앞뒤 빈칸·제어 문자(브라우저가 지우고 읽음), 역슬래시(브라우저가 /로 읽음),
    /로 시작, 스킴·호스트, 첫 마디의 쌍점, #(항목 자리를 붙일 곳)."""
    if tree is None:
        return None
    bad = (not tree or tree != tree.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in tree) or "\\" in tree or "#" in tree
           or tree.startswith("/") or ":" in tree.split("/")[0].split("?")[0])
    if not bad:
        u = urlsplit(tree)
        bad = bool(u.scheme or u.netloc)
    if bad:
        raise MapError(f"출처 나무 주소(--tree)는 이 화면에서 본 상대 주소여야 함(예 tree.html, ../나무/tree.html): {tree!r}")
    return tree


def flow(title, note, cells, runs, made_from, tree=None):
    """tree: 이 화면에서 본 출처 나무 화면(fogmap.tree)의 상대 주소. 있으면 항목을 누르면 나무의 그 항목과 계보로 감."""
    check_tree(tree)
    out = {"title": title, "note": note, "made_from": made_from, "tree": tree, "steps": STEP_LABELS, "marks": MARKS, "cells": []}
    by_cell = {}
    for r in runs:
        by_cell.setdefault(r["cell"], []).append(run_node(r["run"], r["events"], r["count"]))
    for c in cells:
        out["cells"].append({"id": c["id"], "name": c.get("name", ""), "runs": by_cell.pop(c["id"], [])})
    if by_cell:
        out["cells"].append({"id": None, "name": "칸 대응 없음", "runs": [n for v in by_cell.values() for n in v]})
    return out


def collect_files(cells_path, paths, tree=None):
    m = load_cells(cells_path)
    owner = {r: c["id"] for c in m["cells"] for r in c.get("runs") or []}
    runs = []
    for f in record_files(paths):
        events = [ev for _, ev, _ in load(f) if ev is not None]
        try:
            c = count_file(f)
        except RecordError as e:
            raise RecordError(f"{f}: {e}") from e
        run, _ = _run_info(events)
        runs.append({"run": run, "cell": owner.get(run), "events": events, "count": c})
    return flow(m.get("title") or "조사 순서도", m.get("note"), m["cells"], runs, "기록 파일", tree)


def collect_db(db_path, project_id, tree=None):
    import sqlite3
    from . import db
    if not os.path.isfile(db_path):
        raise MapError(f"DB 파일이 없음: {db_path}")
    con = db.connect(db_path)
    try:
        p = con.execute("SELECT purpose FROM project WHERE project_id = ?", (project_id,)).fetchone()
        if p is None:
            raise MapError(f"DB에 프로젝트 {project_id}가 없음")
        cells = sorted(({"id": code, "name": name} for code, name in con.execute("SELECT cell_code, name FROM common_cell")),
                       key=lambda c: _cell_order(c["id"]))
        rows = con.execute("SELECT run_id, cell_code FROM research_run WHERE project_id = ? ORDER BY started_at, run_id",
                           (project_id,)).fetchall()
        runs = [{"run": run, "cell": cell, "events": db.events_of(con, run), "count": db.count_run(con, run)}
                for run, cell in sorted(rows, key=lambda r: _cell_order(r[1]))]
    except sqlite3.DatabaseError as e:
        raise MapError(f"DB를 읽지 못함: {db_path} ({e})") from e
    finally:
        con.close()
    return flow(p[0], f"DB {os.path.basename(db_path)}의 프로젝트 {project_id}", cells, runs, "DB", tree)


# ---- HTML ----

def _src(x):
    """출처 글. 웹 주소면 새 창으로 여는 고리(불러오는 자원 아님)."""
    if isinstance(x, str) and x.startswith(("http://", "https://")):
        return f'<a class="ur" href="{_e(x)}" rel="noopener noreferrer" target="_blank">{lab(x)}</a>'
    return lab(x if x is not None else "출처 기록 없음")


def _why(x):
    return lab(x) if x else f'<span class="nr">{NO_REASON}</span>'


def _item(e, ctx):
    """항목 번호와 이름. 출처 나무 주소가 있으면 나무의 그 항목(#run=조사&item=번호)으로 가는 고리."""
    if e["item"] is None:
        return lab(e["name"]) if e["name"] else ""
    text = f'{lab("#" + str(e["item"]))} {lab(e["name"] or "(이름 없음)")}'
    if not ctx["tree"]:
        return f'<span class="in">{text}</span>'
    href = ctx["tree"] + "#" + urlencode({"run": ctx["run"], "item": e["item"]})
    return f'<a class="in" href="{_e(href)}" title="출처 나무에서 이 항목과 계보 보기">{text}</a>'


def _val(v):
    if v is None:
        return '<span class="nr">기록 없음</span>'
    if isinstance(v, list):
        return ", ".join(lab(x) for x in v) or '<span class="nr">빈 목록</span>'
    return lab(v)


def _changes(changes, first=False):
    """바뀐 칸마다 앞 값 → 뒤 값. 기록에 없는 값은 '기록 없음'. 처음 범위안은 앞 값이 없어 뒤 값만."""
    return "".join(f'<li>{lab(c["name"])}: {"" if first else _val(c["before"]) + " → "}{_val(c["after"])}</li>' for c in changes)


def _plan_at(seq):
    return f'기록 순서 {lab(seq)}' if seq is not None else '<span class="nr">기록 없음</span>'


def _human_effect(f):
    """사람 확인의 전후: 본(바로 앞) 범위안과 그 범위안이 바꾼 것, 바로 다음 범위안에서 바뀐 것."""
    out = [f'{"바로 앞에서 적은 범위안" if f["checked"] else "그때의 범위안"} {_plan_at(f["before_seq"])}'
           + (" (처음 범위안)" if f["checked"] and f["checked"]["first"] else "")]
    if f["checked"] and not f["checked"]["first"]:
        out.append(f'그 범위안이 바꾼 것<ul class="chg">{_changes(f["checked"]["changes"]) or "<li>앞 범위안과 같음</li>"}</ul>')
    if f["after_seq"] is None:
        out.append('뒤에 바뀐 값 <span class="nr">기록 없음</span>')
    elif f["before_seq"] is None:
        out.append(f'바로 다음에 적은 처음 범위안 {_plan_at(f["after_seq"])}')
    else:
        out.append(f'바로 다음 범위안({_plan_at(f["after_seq"])})에서 바뀐 것<ul class="chg">'
                   f'{_changes(f["changes"]) or "<li>앞 범위안과 같음</li>"}</ul>')
    return out


def _entry(step, e, ctx):
    """펼친 목록 한 줄. 단계마다 그 단계에서 볼 칸을 보임(모으기: 어디서·검색어·출처, 버림: 이유·규칙 …)."""
    x, res = e["extra"], lab(RESULT_NAMES.get(e["result"], e["result"]))
    parts = [_item(e, ctx)]
    if step == "collect":
        parts += [f'어디서 {_val(x.get("from"))}',
                  f'검색어 {lab(x["query"]) if x.get("query") else NO_QUERY}',
                  f'출처 {_src(e["source"])}']
    elif step == "filter":
        parts += [f'거르기 {lab(x.get("stage"))}단계 {res}']
        if e["result"] != "pass":
            parts.append(f'이유 {_why(e["reason"])}')
    elif step == "sample":
        parts += [res, f'이유 {_why(e["reason"] or x.get("note"))}']
    elif step == "crosscheck":
        parts = [f'목록 {lab(x.get("list"))} 줄 {lab(x.get("entry"))}' + (f' ({lab(x["entry_id"])})' if x.get("entry_id") else ""), res,
                 _item(e, ctx) if e["item"] is not None else ""]
    elif step == "rescue":
        frm = f'{lab(x["list"])}의 줄 {lab(x.get("entry_id") or x.get("entry") or "")}' if x.get("list") else "버린 것에서"
        parts += [f'되살림 · {frm}', f'이유 {_why(e["reason"])}']
    elif step == "assign":
        parts += [f'맡은 이 {lab(x.get("worker"))}']
    elif step == "read":
        parts += [res, f'출처 {_src(e["source"])}'] + ([f'{"덧붙임" if e["result"] == "read" else "무엇이 안 됐나"} {lab(x["note"])}'] if x.get("note") else [])
    elif step == "skip":
        parts += [f'안 읽은 이유 {_why(e["reason"])}']
    elif step == "judge":
        parts += ["쓸모 있음" if x.get("useful") is True else "쓸모 없음", f'판정 {res}', f'이유 {_why(e["reason"])}']
    elif step == "pick":
        parts += [res] + ([f'자리 {lab(e["slot_name"])}'] if e.get("slot_name") else []) + [f'이유 {_why(e["reason"])}']
    elif step == "target":
        parts += [f'설치 대상 {lab(x.get("target"))}', f'출처 {_src(e["source"])}']
    elif step == "scope":
        parts = ["처음 범위안" if e["first"] else f'범위안 바꿈 · 이유 {_why(e["reason"])}']
        ch = _changes(e["changes"], e["first"])
        parts.append(f'<ul class="chg">{ch}</ul>' if ch else '<span class="nr">앞 범위안과 같음</span>')
    elif step == "directive":
        f = e["effect"]
        took = ('<span class="nr">적용한 범위안 기록 없음</span>' if f["taken"] is None
                else f'바로 다음 범위안({_plan_at(f["after_seq"])})에 {"적용됨" if f["taken"] else "적용 안 됨"}')
        parts = [f'{res}: <b>{lab(x.get("value"))}</b>', f'이유 {_why(e["reason"])}', f'지시 파일 {_src(e["source"])}',
                 f'앞 범위안 {_plan_at(f["before_seq"])}', took, f'<ul class="chg">{_changes(f["changes"])}</ul>']
    elif step == "human":
        parts = [res] + ([f'한 말 {lab(x["quote"])}'] if x.get("quote") else []) + [f'이유 {_why(e["reason"])}']
        parts += _human_effect(e["effect"])
    elif step == "stop":
        parts = [res, f'이유 {_why(e["reason"])}']
    else:
        parts += [res] + ([f'이유 {_why(e["reason"])}'] if e["reason"] else [])
    who = f'<span class="w w-{_e(e["who"])}">{_e(e["who"])} {lab(e["by"])}</span>'
    return f'<li class="e">{" · ".join(p for p in parts if p)} {who}</li>'


def _panel(s, path, ctx):
    """토막을 펼친 목록. 남은 것·빠진 것으로 나누는 단계는 두 묶음(빠진 것 묶음에 고리 자리 id)."""
    aid = "o-" + "-".join(map(str, path))
    if "io" in s:
        keep, drop = IO_WORDS[s["step"]]
        pred = IO_KEPT[s["step"]]
        # 나눈 묶음 줄 = io 값(같은 규칙으로 나눈 사건). 테스트가 목록 줄 수와 io를 맞춰 봄
        kept = [e for e in s["items"] if pred({"result": e["result"], "useful": e["extra"].get("useful")})]
        out = [e for e in s["items"] if e not in kept]
        body = (f'<h4>{_e(keep)} {num(path + ["io", "kept"], s["io"]["kept"])}</h4>'
                f'<ol class="ls">{"".join(_entry(s["step"], e, ctx) for e in kept)}</ol>'
                f'<h4 id="{_e(aid)}">{_e(drop)} {num(path + ["io", "out"], s["io"]["out"])}</h4>'
                f'<ol class="ls out">{"".join(_entry(s["step"], e, ctx) for e in out)}</ol>')
    else:
        body = f'<ol class="ls">{"".join(_entry(s["step"], e, ctx) for e in s["items"])}</ol>'
    return f'<div class="pn"><div class="ph">{_e(s["label"])} 목록 {num(path + ["events"], s["events"])}줄</div>{body}</div>'


def _seg(s, path, ctx):
    res = " · ".join(f'{lab(RESULT_NAMES.get(k, k))} {num(path + ["results", k], v)}' for k, v in s["results"].items())
    marks = "".join(f'<span class="mk m-{_e(m)}">{_e(MARKS[m])}</span>' for m in s["marks"])
    extra = ""
    if "io" in s:
        io = path + ["io"]
        extra += (f'<div class="io">들어옴 {num(io + ["in"], s["io"]["in"])} → 남음 {num(io + ["kept"], s["io"]["kept"])}'
                  f' → 빠짐 {num(io + ["out"], s["io"]["out"])}</div>')
    if s["opened"]:
        extra += f'<div class="ex">주소를 연 사건 {num(path + ["opened"], s["opened"])}</div>'
    if s["queries"]:
        extra += f'<div class="ex">검색어 {num(path + ["queries"], s["queries"])}</div>'
    for v in s.get("values", []):
        extra += (f'<div class="dv">{_e(RESULT_NAMES.get(v["kind"], v["kind"]))}: <b>{lab(v["value"])}</b>'
                  f' <span class="w w-{_e(v["who"])}">{_e(v["who"])} {lab(v["by"])}</span></div>')
    for w in s.get("writers", []):
        extra += f'<div class="dv">적은 이 <span class="w w-{_e(w["who"])}">{_e(w["who"])} {lab(w["by"])}</span></div>'
    go = ""
    if "io" in s and s["io"]["out"]:
        go = f'<a class="go" href="#{_e("o-" + "-".join(map(str, path)))}">빠진 것 보기</a>'
    return (f'<details class="sg s-{_e(s["step"])}" title="기록 순서 {_e(s["first_seq"])}~{_e(s["last_seq"])}">'
            f'<summary><div class="nm">{_e(s["label"])}</div><div class="ev">{num(path + ["events"], s["events"])}</div>'
            f'{marks}<div class="rs">{res}</div>{extra}<div class="ex">눌러서 목록</div></summary>{go}{_panel(s, path, ctx)}</details>')


def _queries(r, path):
    """검색어 보기: 검색어마다 낸 후보 수·남은 수(JSON 값)."""
    q = r["queries"]
    rows = []
    for k, x in enumerate(q["rows"]):
        p = path + ["queries", "rows", k]
        name = lab(x["query"]) if x["query"] is not None else '<span class="nr">검색어 없이 모은 후보</span>'
        rows.append(f'<tr><td>{name}</td><td>{_val(x["sources"])}</td><td>{num(p + ["candidates"], x["candidates"])}</td>'
                    f'<td>{num(p + ["left"], x["left"])}</td></tr>')
    head = "" if q["recorded"] else '<p class="nr">검색어 기록 없음: 이 기록의 모으기 사건에 검색어(query) 칸이 없음</p>'
    table = (f'<table><tr><th>검색어</th><th>볼 곳</th><th>낸 후보</th><th>남은 것(지금 버림 아님)</th></tr>{"".join(rows)}</table>'
             if rows else "")
    return f'<details class="qv"><summary>검색어 보기</summary>{head}{table}</details>'


def _not_picked(r, ctx):
    if not r["not_picked"]:
        return ""
    lis = []
    for e in r["not_picked"]:
        j, n = e["judge"], e["not_picked"]
        judge = (f'판정 {"쓸모 있음" if j["useful"] is True else "쓸모 없음"} ({lab(j["result"])}), 판정 이유 {_why(j["reason"])}'
                 if j else '<span class="nr">판정 기록 없음</span>')
        why = f'고르지 않은 이유 {"고름 뺌, " if n else ""}{_why(n["reason"] if n else None)}'
        lis.append(f'<li>{_item(e, ctx)} · {judge} · {why}</li>')
    return f'<details class="qv"><summary>읽었으나 고르지 않은 것과 이유</summary><ol class="ls">{"".join(lis)}</ol></details>'


def _summary(r, path):
    c, p = r["count"], path + ["count"]
    f = c["flow"]
    rows = [("모으기", f'후보 {num(p + ["flow", "candidates"], f["candidates"])} · 번호 받은 항목 {num(p + ["flow", "numbered"], f["numbered"])}')]
    for st, s in f["stages"].items():
        q = p + ["flow", "stages", st]
        rows.append((f"거르기 {lab(st)}단계", f'도달 {num(q + ["reached"], s["reached"])} · 통과 {num(q + ["pass"], s["pass"])}'
                                          f' · 버림 {num(q + ["drop"], s["drop"])}'))
    sm = c["samples"]
    rows.append(("버린 쪽 표본", f'다시 본 수 {num(p + ["samples", "checked"], sm["checked"])} · 잘못 버림 '
                              f'{num(p + ["samples", "wrong_drop"], sm["wrong_drop"])} · 열지 못함 {num(p + ["samples", "not_opened"], sm["not_opened"])}'))
    for name, o in c["three"]["overlap"].items():
        q = p + ["three", "overlap", name]
        rows.append(("맞춰 보기", f'{lab(name)} 우리 후보에 있음 {num(q + ["found"], o["found"])} / 목록 줄 {num(q + ["entries"], o["entries"])}'))
    rows.append(("되살리기", f'{num(p + ["flow", "rescued"], f["rescued"])} (버린 것에서 {num(p + ["flow", "rescued_from_drop"], f["rescued_from_drop"])},'
                          f' 다른 목록에서 새로 {num(p + ["flow", "rescued_new"], f["rescued_new"])})'))
    rows.append(("읽기", f'맡김 {num(p + ["flow", "assigned"], f["assigned"])} · 읽음 {num(p + ["flow", "read"], f["read"])}'
                       + "".join(f' · {lab(k)} {num(p + ["flow", "read_failed", k], v)}' for k, v in f["read_failed"].items())))
    nr = c["three"]["seen"]["not_read"]
    if nr:
        rows.append(("범위 안이지만 안 읽음", " · ".join(f'{lab(k)} {num(p + ["three", "seen", "not_read", k], v)}' for k, v in nr.items())))
    rows.append(("판정", f'판정 {num(p + ["flow", "judged"], f["judged"])} · 쓸모 있음 {num(p + ["flow", "useful"], f["useful"])}'))
    rows.append(("고르기", f'지금 고른 것 {num(p + ["picks", "count"], c["picks"]["count"])} · 뺀 것 '
                         f'{num(p + ["pick_slots", "unpicked"], c["pick_slots"]["unpicked"])}'))
    who = [f'{lab(k)} {num(p + ["human", k], v)}' for k, v in c["human"].items()]
    who += [f'{lab(k)}(사람 아님) {num(p + ["not_human", k], v)}' for k, v in c["not_human"].items()]
    rows.append(("사람", " · ".join(who) or "기록 없음"))
    if "directives" in c:
        rows.append(("사람의 추가 지시", " · ".join(f'{lab(RESULT_NAMES.get(k, k))} {num(p + ["directives", "by_kind", k], v)}'
                                              for k, v in c["directives"]["by_kind"].items())))
        for d in c["directives"]["items"]:
            rows.append(("", f'{lab(RESULT_NAMES.get(d["kind"], d["kind"]))}: <b>{lab(d["value"])}</b> · 더한 이 '
                             f'<span class="w w-{_e(who_of(d["by"]))}">{_e(who_of(d["by"]))} {lab(d["by"])}</span> · 지시 파일 {lab(d["source"])}'))
    for ch in r["scope_changes"]:
        rows.append(("범위안 바꿈", f'{lab(ch["at"])} · 바꾼 이 <span class="w w-{_e(ch["who"])}">{_e(ch["who"])} {lab(ch["by"])}</span>'
                                 f' · {lab(ch["reason"] or "(이유 없음)")}'))
    rows.append(("멈춤", " / ".join(lab(x) for x in c["stops"]) or "멈춤 기록 없음"))
    body = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)
    return f'<details class="sum"><summary>단계별 합(fogmap.count 그대로)</summary><table>{body}</table></details>'


def _chain(r, p, ctx):
    parts, starts = [], {f["start"]: (n, f) for n, f in enumerate(r["folds"])}
    i = 0
    while i < len(r["segments"]):
        if i in starts:
            n, f = starts[i]
            q = p + ["folds", n]
            inner = '<span class="ar">→</span>'.join(_seg(r["segments"][k], p + ["segments", k], ctx) for k in range(f["start"], f["end"] + 1))
            evs = " · ".join(f'{_e(STEP_LABELS[k])} {num(q + ["events", k], v)}' for k, v in f["events"].items())
            parts.append(f'<details class="fold"><summary><div class="nm">읽기·판정 번갈아</div>'
                         f'<div class="ev">{num(q + ["segments"], f["segments"])}<span class="u">토막</span></div>'
                         f'<div class="rs">{evs}</div><div class="ex">눌러서 펼침</div></summary><div class="chain">{inner}</div></details>')
            i = f["end"] + 1
        else:
            parts.append(_seg(r["segments"][i], p + ["segments", i], ctx))
            i += 1
    return '<span class="ar">→</span>'.join(parts)


def render(t):
    rows = []
    for ci, c in enumerate(t["cells"]):
        head = f'<div class="ch"><span class="cid">{lab(c["id"] or "")}</span> {lab(c["name"])}</div>'
        if not c["runs"]:
            rows.append(f'<div class="cellrow none">{head}<div class="nr">조사 안 함</div></div>')
            continue
        body = []
        for k, r in enumerate(c["runs"]):
            p = ["cells", ci, "runs", k]
            ctx = {"run": r["run"], "tree": t.get("tree")}
            chain = _chain(r, p, ctx)
            body.append(f'<div class="run"><div class="rn">조사 이름 {lab(r["run"])}</div><div class="chain">{chain}</div>'
                        f'{_queries(r, p)}{_not_picked(r, ctx)}{_summary(r, p)}</div>')
        rows.append(f'<div class="cellrow">{head}{"".join(body)}</div>')
    legend = "".join(f'<span class="sg s-{_e(k)} lgd">{_e(v)}</span>' for k, v in t["steps"].items())
    marks = "".join(f'<span class="mk m-{_e(k)}">{_e(v)}</span>' for k, v in t["marks"].items())
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>안개지도 조사 순서도(시안)</title><style>{CSS}</style></head>
<body><main>
<h1>{lab(t["title"])}</h1>
{f'<p class="note">{lab(t["note"])}</p>' if t.get("note") else ""}
<p class="note">칸마다 한 줄. 조사가 실제로 어떤 차례로 돌았는지 기록 순서대로 같은 단계가 이어진 사건을 한 칸으로 묶어 늘어놓음. 칸 안 큰 숫자는 그 토막의 사건 수. 아래 "단계별 합"은 fogmap.count 결과 그대로. 칸 안 조사끼리 더하지 않음.</p>
<p class="note">단계 칸을 누르면 그 토막의 항목 목록이 펼쳐짐(모은 것·어디서·검색어·출처, 버린 것과 이유, 읽은 것·판정, 고른 것·자리). 거르기·읽기·판정·고르기 칸은 들어옴 → 남음 → 빠짐, "빠진 것 보기"로 빠진 목록에 바로 감. {"항목을 누르면 출처 나무의 그 항목과 계보로 감." if t.get("tree") else "출처 나무 주소(--tree)를 주면 항목에서 나무의 그 항목과 계보로 감."}</p>
<p class="note">검색 횟수와 페이지 열기 횟수는 기록에 없어(조사의 사용량 기록에만 있음) "주소를 연 사건"(읽기·표본 사건 가운데 출처가 웹 주소이고 열기 실패가 아닌 것)으로 대신함.</p>
<section class="legend"><div>단계: {legend}</div><div>표시: {marks}</div></section>
<section>{"".join(rows)}</section>
</main></body></html>
"""


CSS = view.CSS + """
main{max-width:1400px}
.legend .lgd{display:inline-block;margin:2px 4px;padding:1px 8px;font-size:.8rem}
.cellrow{background:#fff;border-radius:8px;padding:8px 12px;margin:10px 0;box-shadow:0 1px 2px #0001}
.cellrow.none{color:#888} .ch{font-weight:700;margin-bottom:4px} .cid{color:#555;margin-right:4px} .nr{font-size:.9rem}
.run{margin:6px 0 10px} .rn{font-size:.82rem;color:#444;margin-bottom:4px}
.chain{display:flex;flex-wrap:wrap;align-items:stretch;gap:4px}
.ar{align-self:center;color:#999}
.sg{border-radius:6px;padding:4px 8px;min-width:76px;border-top:4px solid #999;background:#f4f4f6;font-size:.8rem}
.sg .nm{font-weight:700} .sg .ev b{font-size:1.15rem} .sg .rs{color:#555;font-size:.74rem} .sg .ex{color:#2456a6;font-size:.74rem}
.s-human,.s-directive{border-color:#9b6fc2;background:#f3eef9} .s-scope{border-color:#555;background:#eceae6}
.s-collect{border-color:#7a8ca8} .s-filter{border-color:#c9774a} .s-sample{border-color:#b8860b} .s-crosscheck{border-color:#6a8f3f}
.s-rescue{border-color:#3f8f5f} .s-assign,.s-read,.s-skip{border-color:#2456a6} .s-judge{border-color:#4a6fa5}
.s-pick{border-color:#1f6b3d;background:#e7f3ea} .s-stop{border-color:#333}
.mk{display:inline-block;margin:2px 2px 0 0;padding:0 5px;border-radius:3px;font-size:.7rem;background:#fff;border:1px solid #bbb}
.m-scope-change,.m-refilter,.m-recollect{border-color:#c9774a;color:#8a4a1c} .m-human,.m-directive{border-color:#9b6fc2;color:#5b3d82}
.m-wrong-drop{border-color:#a33;color:#a33}
details.fold{border-radius:6px;padding:4px 8px;border-top:4px solid #2456a6;background:#eef2f9;font-size:.8rem}
details.fold>summary{cursor:pointer;list-style:none} details.fold[open]{flex-basis:100%}
details.fold .ev b{font-size:1.15rem} details.fold .u{font-size:.74rem;margin-left:2px}
.dv{font-size:.74rem;margin-top:2px} .w{padding:0 4px;border-radius:3px;font-size:.72rem}
.w-사람{background:#efe6f8;color:#5b3d82} .w-AI{background:#e6eef8;color:#2456a6} .w-규칙{background:#eee;color:#555}
details.sg{flex:0 0 auto} details.sg>summary{cursor:pointer;list-style:none} details.sg>summary::-webkit-details-marker{display:none}
details.sg[open]{flex-basis:100%;background:#fff} .sg .io{font-size:.74rem;color:#333;margin-top:2px}
.pn{margin-top:6px;max-height:60vh;overflow:auto;border-top:1px solid #ddd;padding-top:4px;font-size:.82rem}
.pn .ph{font-weight:700} .pn h4{margin:6px 0 2px;font-size:.82rem} .ls{margin:2px 0;padding-left:22px} .ls li{margin:1px 0;word-break:break-word}
.ls.out li{color:#7a4a2c} .nr{color:#a33;font-style:italic} a.go{display:inline-block;margin-top:4px;font-size:.78rem;color:#a33}
a.in{color:#2456a6} a.ur{color:#2456a6;word-break:break-all} ul.chg{margin:2px 0;padding-left:18px}
details.qv{margin-top:6px} details.qv summary{cursor:pointer;font-size:.85rem;color:#2456a6} details.qv td{font-size:.82rem}
details.sum{margin-top:6px} details.sum summary{cursor:pointer;font-size:.85rem;color:#2456a6}
details.sum th{width:180px;font-weight:400;color:#555}
"""


def write(t, out, json_out=None):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(t))
    if json_out:
        os.makedirs(os.path.dirname(os.path.abspath(json_out)), exist_ok=True)
        with open(json_out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(t, f, ensure_ascii=False, indent=1)


def build(cells_path, paths, out, json_out=None, tree=None):
    inputs = [cells_path] + record_files(paths)
    refuse_same_file(out, inputs)
    if json_out:
        refuse_same_file(json_out, inputs + [out])
    t = collect_files(cells_path, paths, tree)
    write(t, out, json_out)
    return t


def build_db(db_path, project_id, out, json_out=None, tree=None):
    refuse_same_file(out, [db_path])
    if json_out:
        refuse_same_file(json_out, [db_path, out])
    t = collect_db(db_path, project_id, tree)
    write(t, out, json_out)
    return t


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.flow", description="조사 기록 여러 개 → 조사 순서도 화면 한 장(+ JSON)")
    ap.add_argument("cells", help="칸 대응 파일(JSON, fogmap.project와 같은 꼴)")
    ap.add_argument("out", help="만들 HTML(커밋하지 않는 곳, 예 incoming/ 아래)")
    ap.add_argument("paths", nargs="+", help="조사 기록(.jsonl) 또는 그것이 든 폴더")
    ap.add_argument("--json", dest="json_out", help="같은 내용을 JSON 하나로도 내보냄")
    ap.add_argument("--tree", help="출처 나무 화면(python -m fogmap.tree로 만든 HTML)의 이 화면에서 본 상대 주소. "
                                   "주면 항목을 누르면 나무의 그 항목과 계보로 감")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        build(a.cells, a.paths, a.out, a.json_out, a.tree)
    except (RecordError, MapError, SameFileError) as e:
        print(e)
        return 1
    print(f"화면 → {a.out}" + (f" / JSON → {a.json_out}" if a.json_out else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
