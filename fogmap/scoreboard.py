"""점수 파일(총괄이 채점한 수)과 실행 기록을 합쳐 채점표 하나(마크다운, HTML)로(결정 026, 이슈 #107).

    python -m fogmap.scoreboard [--scores eval/scores] [--compare eval/compare] [--base 폴더 ...] [--md docs/research/채점표.md] [--html 화면.html]

점수 파일: <scores>/<과제>/<실행>.json. 칸은 FIELDS 그대로(빠지거나 모르는 칸이 있으면 멈춤. note만 없어도 됨). 정답 항목 이름은 넣지 않음(수만). 설명 칸은 NOTES의 문구만.
- 과제와 실행 이름은 파일 자리와 같아야 하고, 실행 이름은 eval/runs/<과제>/ 아래 폴더 이름
- answer_total, hit_strict, hit_loose: {"all", "general", "domain"}. 범용·고유를 아직 나누지 않았으면 둘 다 null. hit_loose는 통째로 null이어도 됨
- 같은 과제의 파일끼리 과제 정보(TASK_FIELDS)가 다르면 멈춤
- 자율 칸(이슈 #116, 없어도 됨): missed_unconfirmed(확인 없이 넘어간 범위 밖에 있어 놓친 정답 수, 총괄이 채점 때 표시. 놓친 수 이하),
  condition("사람 없이"(없을 때 기본) 또는 "사람 도움": 스킬이 확인을 청한 곳에서 사람이 답한 실행),
  baseline_run(사람 도움 실행만 꼭: 견줄 같은 도구·판의 사람 없이 실행 이름)

표: 줄은 도메인 → 프로젝트, 열은 도구(판이 있으면 판마다). 같은 도구·판을 여러 번 돌렸으면 한 칸에 실행마다.
칸: 엄격하게 맞힌 수 / 정답 수와 비율, 범용·고유, 느슨한 수, 과정 여섯 칸 가운데 있는 수, 쓴 양, 확인 요청 수(fogmap.autonomy, 조사 기록이 있는 실행만),
확인 없이 놓친 수, 사람 도움 실행이면 사람 없이와의 차이. 없는 것은 "–". 사람 도움 실행은 같은 도구·판이라도 따로 열.
표 위에 결정 028(셋업 만들기 시작 점수 기준)의 통과 여부 한 줄.
made_by가 "AI 도움 있음"인 과제(Q41)는 도메인 합계 뒤 맨 아래 '<도메인> · AI 도움 있음' 줄로 따로 두고, 합계·결정 028에 섞지 않음.
과정 수(여섯 칸, 검색, 연 곳)는 fogmap.compare·fogmap.kept가 낸 것 그대로. 시간은 실행의 run.json(time_utc). 여기서 따로 세지 않음.
토큰은 새로 읽은 글(입력, 캐시에 쓴 것) + 쓴 글. 캐시에서 다시 읽은 것은 따로. Claude는 run.json의 tokens(모든 모델의 합), Codex는 로그 끝의 "tokens used"
(Codex가 이미 같은 뜻으로 냄: 캐시 뺀 입력 + 출력. 캐시에서 다시 읽은 양은 로그에 없음). 없으면 "–"(PR #109 검토 2/2 지적 1).
합계는 그 열이 채점된 과제만. 과제 수가 다른 열끼리는 견줄 수 없어 과제 수를 함께 적음.
"""

import argparse
import json
import os
import re
import sys
from datetime import date, datetime
from html import escape

from . import autonomy
from .compare import CompareError, load_tool
from .convert import ConvertError
from .kept import process as kept_process

NONE = "–"
OURS = "우리 스킬"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")                     # 실행 이름(eval/tools/remeasure.py와 같은 규칙)
OUR_VERSION = re.compile(r"v[1-9]\d*(\(부품 없음\))?")             # 우리 스킬의 판 표기
CODEX_TOKENS = re.compile(r"^tokens used\n([\d,]+)$", re.M)           # Codex 로그 끝에 나오는 두 줄
MADE_BY = ("AI 전 사람 작업", "Claude로 만듦", "AI로 자료 만듦", "미확인", "AI 도움 있음")
AI_HELPED = "AI 도움 있음"     # 참가자가 AI를 썼다고 밝힌 과제(Q41, 이슈 #226): 도메인·전체 합계와 결정 028에 넣지 않고 맨 아래 따로 줄
SPLITS = ("다듬기용", "다듬기용(결정 026부터 스킬 고치기에 안 씀)", "시험용")
# 설명 칸에 쓸 수 있는 문구. 문서와 화면에 그대로 나오므로 자유 글은 받지 않음(정답 항목 이름이 새지 않게, PR #109 검토 1/2 지적 2).
# 새 문구는 정답 항목 이름이 없는지 사람이나 총괄이 보고 여기에 더함
NOTES = {
    "basis": ("한 벌(고른 것) 기준. 지시가 한 벌을 따로 묻지 않은 과제(우주정거장·달멍)는 답 전체",),
    "leaked_runs_note": (
        "문서에 답이 새어 있던 때(저장소 안에서 실행)",
        "스킬을 고친 세션이 달멍 문서를 읽던 때",
        "스킬을 쓴 세션이 정답 이름 일부가 든 채점 문서를 읽음, 스킬 글에 달멍 과제 이름이 있던 판, 부품에 답의 자료가 있음"),
    "note": ("한 벌만 2, 대안까지 4~5", "정답 프로젝트 논문이 금지 목록에 없어 모든 도구가 읽음", "이 PC 저장소 안 세션", "메모리 켜진 일반 대화",
             "메모리·대화 기록 참조 끄고 돌림(12-17)", "메모리·대화 기록 참조 끄고 돌림(12-17); 정답 프로젝트 논문이 금지 목록에 없어 모든 도구가 읽음"),
}
COUNTS = ("answer_total", "hit_strict", "hit_loose")
TASK_FIELDS = ("task", "task_name", "domain", "project_kind", "made_by", "first_public", "split", "answer_total")
FIELDS = TASK_FIELDS + ("leaked_runs_note", "run", "tool", "version", "hit_strict", "hit_loose", "scorer", "scored_at", "basis")
OPTIONAL = {"note", "missed_unconfirmed", "condition", "baseline_run"}     # 없어도 되는 칸: 그 점수에 붙인 말, 자율 칸(이슈 #116)
ALONE, HELPED = "사람 없이", "사람 도움"
MAY_BE_NULL = ("project_kind", "first_public", "leaked_runs_note", "version", "hit_loose", "basis", "note")


class ScoreError(Exception):
    pass


# ---- 읽기 ----

def _counts(where, name, v):
    if not isinstance(v, dict) or set(v) != {"all", "general", "domain"}:
        raise ScoreError(f"{where}: {name}은 all·general·domain 세 칸이어야 함")
    if not all(x is None or type(x) is int and x >= 0 for x in v.values()) or v["all"] is None:
        raise ScoreError(f"{where}: {name}의 수는 0 이상의 정수(general·domain은 나누기 전이면 null)")
    parts = (v["general"], v["domain"])
    if (None in parts and parts != (None, None)) or (None not in parts and sum(parts) != v["all"]):
        raise ScoreError(f"{where}: {name}의 범용과 고유를 더한 수가 전체와 다르거나 한쪽만 있음")


def check_score(s, where):
    if not isinstance(s, dict) or set(s) - OPTIONAL != set(FIELDS):
        have = set(s) if isinstance(s, dict) else set()
        raise ScoreError(f"{where}: 칸이 다름. 빠진 것 {sorted(set(FIELDS) - have)}, 모르는 것 {sorted(have - set(FIELDS) - OPTIONAL)}")
    for k in s:
        if k in COUNTS:
            if s[k] is not None or k not in MAY_BE_NULL:
                _counts(where, k, s[k])
        elif k == "missed_unconfirmed":                  # 수(아래에서 봄)
            continue
        elif not (s[k] is None and k in MAY_BE_NULL) and not (isinstance(s[k], str) and s[k].strip()):
            raise ScoreError(f"{where}: {k}는 비어 있지 않은 글이어야 함")
    for k, words in (("made_by", MADE_BY), ("split", SPLITS)):
        if s[k] not in words:
            raise ScoreError(f"{where}: {k}에 쓸 수 있는 말은 {', '.join(words)}")
    for k, words in NOTES.items():                       # 틀린 글은 오류에도 옮기지 않음(정답 이름일 수 있음)
        if s.get(k) is not None and s[k] not in words:
            raise ScoreError(f"{where}: {k}는 정해 둔 문구만 씀(fogmap/scoreboard.py의 NOTES)")
    if s["tool"] == OURS and not OUR_VERSION.fullmatch(s["version"] or ""):
        raise ScoreError(f"{where}: 우리 스킬은 version에 판(v1, v2, v1(부품 없음) 꼴)이 꼭 있어야 함")
    cond = s.get("condition", ALONE)
    if cond not in (ALONE, HELPED):
        raise ScoreError(f"{where}: condition에 쓸 수 있는 말은 {ALONE}, {HELPED}")
    if (cond == HELPED) != ("baseline_run" in s):
        raise ScoreError(f"{where}: baseline_run(견줄 사람 없이 실행)은 사람 도움 실행에만, 꼭 씀")
    if "baseline_run" in s and not (isinstance(s["baseline_run"], str) and NAME.fullmatch(s["baseline_run"])):
        raise ScoreError(f"{where}: baseline_run은 실행 이름")
    try:
        date.fromisoformat(s["scored_at"])
    except ValueError:
        raise ScoreError(f"{where}: scored_at은 날짜(2026-12-16)") from None
    total = s["answer_total"]
    if not total["all"]:
        raise ScoreError(f"{where}: 정답 수가 0")
    for k in ("hit_strict", "hit_loose"):
        if s[k] and any(s[k][p] is not None and total[p] is not None and s[k][p] > total[p] for p in total):
            raise ScoreError(f"{where}: {k}가 정답 수보다 많음")
    missed = s.get("missed_unconfirmed")
    if missed is not None and not (type(missed) is int and 0 <= missed <= total["all"] - s["hit_strict"]["all"]):
        raise ScoreError(f"{where}: missed_unconfirmed는 0 이상, 놓친 수(정답 수 - 엄격하게 맞힌 수) 이하의 정수")
    for p, name in (("all", "전체"), ("general", "범용"), ("domain", "고유")):
        loose, strict = (s["hit_loose"] or {}).get(p), s["hit_strict"][p]
        if loose is not None and strict is not None and loose < strict:
            raise ScoreError(f"{where}: 느슨하게 맞힌 수가 엄격하게 맞힌 수보다 적음({name})")


def load_scores(folder):
    """[점수] 과제, 실행 이름 차례. 하나라도 틀리면 ScoreError."""
    out, first = [], {}
    for task in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not os.path.isdir(os.path.join(folder, task)):
            continue
        for name in sorted((x for x in os.listdir(os.path.join(folder, task)) if x.endswith(".json")), key=lambda x: x[:-5]):
            where = f"{task}/{name}"
            with open(os.path.join(folder, task, name), encoding="utf-8") as f:
                try:
                    s = json.load(f)
                except json.JSONDecodeError as e:
                    raise ScoreError(f"{where}: JSON이 아님({e})") from None
            check_score(s, where)
            if (s["task"], s["run"]) != (task, name[:-5]):
                raise ScoreError(f"{where}: 파일 자리와 안의 과제·실행 이름({s['task']}/{s['run']})이 다름")
            other, seen = first.setdefault(task, (where, s))
            differ = [k for k in TASK_FIELDS if seen[k] != s[k]]
            if differ:
                raise ScoreError(f"{where}: 같은 과제의 {other}와 과제 정보가 다름({', '.join(differ)})")
            out.append(s)
    runs = {(s["task"], s["run"]): s for s in out}
    for s in out:
        if "baseline_run" in s:
            b = runs.get((s["task"], s["baseline_run"]))
            if not b or b.get("condition", ALONE) != ALONE or (b["tool"], b["version"]) != (s["tool"], s["version"]):
                raise ScoreError(f"{s['task']}/{s['run']}: baseline_run {s['baseline_run']}이 같은 과제의 같은 도구·판 사람 없이 점수가 아님")
    return out


# ---- 실행 기록과 합치기 ----

def _run_of(tool, task):
    """견줌 파일의 도구가 가리키는 실행 폴더 이름 하나(저장소의 실행이 아니면 None). 경로가 여러 실행에 걸치거나 다른 과제를
    가리키면 멈춤(한 실행의 수가 다른 실행에 붙지 않게, PR #109 검토 1/2 지적 1)."""
    paths = (tool["path"] if isinstance(tool["path"], list) else [tool["path"]]) + ([tool["usage"]] if tool.get("usage") else [])
    parts = [os.path.normpath(p).replace("\\", "/").split("/") for p in paths]
    places = {tuple(x[2:4]) if x[:2] == ["eval", "runs"] and len(x) > 3 else None for x in parts}
    if len(places) > 1 or places != {None} and {p[0] for p in places} != {task}:
        raise ScoreError(f"{task}: 견줌 파일의 도구 {tool.get('name')!r}의 경로가 이 과제의 실행 하나를 가리키지 않음")
    place = places.pop()
    return place and place[1]


def run_info(task, run, bases):
    """(실행 폴더, run.json). 없으면 (None, {})."""
    for b in bases:
        folder = os.path.join(b, "eval", "runs", task, run)
        if os.path.isfile(os.path.join(folder, "run.json")):
            with open(os.path.join(folder, "run.json"), encoding="utf-8") as f:
                return folder, json.load(f)
    return None, {}


def tokens(folder, info):
    """{"new": 새로 읽고 쓴 토큰, "cached": 캐시에서 다시 읽은 토큰(모르면 None)}. 기록에 없으면 None."""
    if info.get("tokens"):
        used = info["tokens"].values()
        return {"new": sum(u["input"] + u["cache_write"] + u["output"] for u in used), "cached": sum(u["cache_read"] for u in used)}
    log = info.get("log") or ""
    if log.endswith(".log") and os.path.isfile(os.path.join(folder, log)):
        with open(os.path.join(folder, log), encoding="utf-8") as f:
            said = CODEX_TOKENS.findall(f.read())
        if said:
            return {"new": int(said[-1].replace(",", "")), "cached": None}
    return None


def minutes(info):
    """실행 정보에 적힌 처음과 끝 사이(분). 없으면 None."""
    span = info.get("time_utc")
    if not span:
        return None
    a, b = (datetime.fromisoformat(x.replace("Z", "+00:00")) for x in span)
    return round((b - a).total_seconds() / 60)


def process(scores, compare_dir, bases):
    """{(과제, 실행): {"six", "searches", "opened", "minutes", "tokens"}}. six는 fogmap.kept.process의 판정 그대로. 견줌 파일이나 기록이 없으면 six·searches·opened는 None."""
    out, specs = {}, {}
    for s in scores:
        task, run = s["task"], s["run"]
        if task not in specs:
            path = os.path.join(compare_dir, f"{task}.json")
            specs[task] = json.load(open(path, encoding="utf-8"))["tools"] if os.path.isfile(path) else []
        folder, info = run_info(task, run, bases)
        record = folder and os.path.join(folder, "record.jsonl")
        asks = autonomy.tally(autonomy.read_events(record)) if record and os.path.isfile(record) else None
        row = {"six": None, "searches": None, "opened": None, "minutes": minutes(info), "tokens": tokens(folder, info), "asks": asks}
        tools = [t for t in specs[task] if _run_of(t, task) == run]
        if len(tools) > 1:
            raise ScoreError(f"{task}/{run}: 견줌 파일에 같은 실행을 가리키는 도구가 둘")
        if tools:
            node, _ = load_tool(tools[0], bases)
            if not node["missing"]:
                n = node["numbers"]
                row.update(six=kept_process(n), searches=n["searches"], opened=n["opened"])
        out[task, run] = row
    return out


def board(scores, found):
    """화면과 문서가 함께 쓰는 표. {"columns": [이름], "domains": [{"name", "tasks": [...], "total": [...]}], "total": [...]}"""
    def order(k):                                        # 우리 것을 판 차례로 앞에, 나머지는 이름 차례. 사람 도움은 같은 판 바로 뒤
        number = re.search(r"\d+", k[1] or "")
        return k[0] != OURS, k[0], int(number.group()) if number else 0, k[1] or "", k[2] or ""
    keys = sorted({key(s) for s in scores}, key=order)

    def total(rows):
        """열마다 (맞힌 수, 정답 수, 과제 수). 같은 과제를 여러 번 돌린 열은 어느 것을 더할지 정할 수 없어 None."""
        out = []
        for k in keys:
            mine = [s for s in rows if key(s) == k]
            once = len({s["task"] for s in mine}) == len(mine)
            out.append({"hit": sum(s["hit_strict"]["all"] for s in mine), "of": sum(s["answer_total"]["all"] for s in mine),
                        "tasks": len(mine)} if mine and once else None)
        return out
    def task_rows(group, d):
        tasks = []
        for t in sorted({s["task"] for s in group if s["domain"] == d}):
            rows = [s for s in group if s["task"] == t]
            notes = {}
            for s in rows:
                if s["leaked_runs_note"]:
                    notes.setdefault(s["leaked_runs_note"], []).append(column(key(s)))
            tasks.append({**{k: rows[0][k] for k in TASK_FIELDS}, "leaks": [f"{', '.join(dict.fromkeys(v))}: {n}" for n, v in notes.items()],
                          "cells": [[{"score": s, "process": found[s["task"], s["run"]], "baseline": next((b for b in rows if b["run"] == s.get("baseline_run")), None)}
                                     for s in rows if key(s) == k] for k in keys]})
        return tasks
    plain = [s for s in scores if s["made_by"] != AI_HELPED]
    helped = [s for s in scores if s["made_by"] == AI_HELPED]
    domains = [{"name": d, "tasks": task_rows(plain, d), "total": total([s for s in plain if s["domain"] == d])}
               for d in sorted({s["domain"] for s in plain})]
    ai = [{"name": f"{d} · {AI_HELPED}", "tasks": task_rows(helped, d)} for d in sorted({s["domain"] for s in helped})]
    return {"columns": [column(k) for k in keys], "domains": domains, "total": total(plain), "ai_helped": ai}


def key(s):
    """열 하나: (도구, 판, 사람 도움이면 그 말)"""
    return s["tool"], s["version"], HELPED if s.get("condition") == HELPED else None


# ---- 결정 028 ----

GATE_RATE = 0.40        # 결정 028: 다듬기용 우주 과제 평균 엄격 정답률 40% 이상
GATE_DEADLINE = "12월 21일"


def gate_028(scores):
    """결정 028 셋업 시작 기준. 우리 스킬 판 가운데 대상 과제를 모두 채점한 마지막 판(사람 없이)으로 판정.
    대상 과제: 도메인 우주, 나눔 다듬기용, 만든 방법이 Claude로 만듦이 아님(달멍 뺌). 평균은 과제마다 엄격 정답률의 평균.
    과제마다 우리 판의 엄격하게 맞힌 수가 다른 도구(우리 스킬 아님, 사람 없이) 가운데 최고 이상이어야 함.
    {"verdict": "통과"|"못 넘음"|"판정 못 함", "line": 한 줄, ...}"""
    def alone(s):
        return s.get("condition", ALONE) == ALONE
    target = [s for s in scores if s["domain"] == "우주" and s["split"] == "다듬기용" and s["made_by"] not in ("Claude로 만듦", AI_HELPED) and alone(s)]
    tasks = sorted({s["task"] for s in target})
    head = "결정 028 셋업 시작 기준(다듬기용 우주 과제 평균 엄격 정답률 40% 이상, 과제마다 다른 도구 최고 이상)"
    full = []
    for v in sorted({s["version"] for s in target if s["tool"] == OURS}, key=lambda v: int(re.search(r"\d+", v).group())):
        mine = {s["task"] for s in target if s["tool"] == OURS and s["version"] == v}
        if tasks and mine == set(tasks):
            full.append(v)
    if not full:
        return {"verdict": "판정 못 함", "line": f"{head}: 판정 못 함. 대상 과제를 모두 채점한 우리 판이 없음"}
    v = full[-1]
    rates, short = [], []
    for t in tasks:
        mine = [s for s in target if s["task"] == t and s["tool"] == OURS and s["version"] == v]
        if len(mine) > 1:
            return {"verdict": "판정 못 함", "line": f"{head}: 판정 못 함. {v}가 {t}를 여러 번 돌려 어느 것을 쓸지 정하지 않음"}
        others = [s for s in target if s["task"] == t and s["tool"] != OURS]
        if not others:
            return {"verdict": "판정 못 함", "line": f"{head}: 판정 못 함. {t}에 다른 도구 점수가 없음"}
        m, best = mine[0], max(others, key=lambda s: s["hit_strict"]["all"])
        rates.append(m["hit_strict"]["all"] / m["answer_total"]["all"])
        if m["hit_strict"]["all"] < best["hit_strict"]["all"]:
            short.append(f"{m['task_name']} {m['hit_strict']['all']} < {best['hit_strict']['all']}({best['run']})")
    mean = sum(rates) / len(rates)
    ok = mean >= GATE_RATE and not short
    verdict = "통과" if ok else "못 넘음"
    line = (f"{head}: {verdict}. 우리 스킬 {v}, 과제 {len(tasks)}개 평균 {mean:.0%}, 다른 도구 최고 이상 {len(tasks) - len(short)}/{len(tasks)}"
            + (f"(못 미친 곳 {', '.join(short)})" if short else "") + ("" if ok else f". {GATE_DEADLINE}까지 못 넘으면 그날 가장 좋은 판의 결과로 시작"))
    return {"verdict": verdict, "version": v, "mean": mean, "short": short, "line": line}


# ---- 보이기 ----

def column(k):
    return " ".join(x for x in k if x)


def _of(hit, of):
    return NONE if hit is None or not of else f"{hit}/{of}"


def token_line(t):
    if t is None:
        return f"토큰 {NONE}"
    return f"토큰 {t['new']:,} (캐시 다시 읽음 {NONE if t['cached'] is None else format(t['cached'], ',')})"


def ask_line(a):
    if a is None:
        return f"확인 요청 {NONE}"
    if a.get("agent_entry_run"):   # 에이전트 입구 조사는 자율 집계 밖(fogmap.autonomy.tally)
        return f"확인 요청 자율 집계 밖 (에이전트 입구 조사, 확인 건너뜀 {a['skipped']})"
    parts = [f"확인 없이 {a['unconfirmed']}", f"사람 답 {a['answered']}"] + [f"{word} {a[k]}" for k, word in (("human_other", "사람 되물음 등"), ("pending", "답 기다림"), ("none", "기록 없음")) if a[k]]
    return f"확인 요청 {a['asked']} ({' · '.join(parts)})"


def help_lines(entry):
    s, b = entry["score"], entry["baseline"]
    lines = [f"확인 없이 놓침 {NONE if s.get('missed_unconfirmed') is None else s['missed_unconfirmed']}"]
    if b:
        d = s["hit_strict"]["all"] - b["hit_strict"]["all"]
        lines.append(f"사람 없이와 차이 {d:+d} ({b['run']} {b['hit_strict']['all']}/{b['answer_total']['all']})")
    return lines


def cell_lines(entry, named):
    s, p = entry["score"], entry["process"]
    hit, of, loose = s["hit_strict"], s["answer_total"], s["hit_loose"]
    used = [f"{word} {NONE if p[k] is None else p[k]}{unit}" for k, word, unit in (("searches", "검색", ""), ("opened", "연 곳", ""), ("minutes", "시간", "분"))]
    used[2] = used[2].replace(NONE + "분", NONE)
    return ([f"실행 {s['run']}"] if named else []) + [
        f"{_of(hit['all'], of['all'])} ({hit['all'] / of['all']:.0%})", f"범용 {_of(hit['general'], of['general'])} · 고유 {_of(hit['domain'], of['domain'])}",
        f"느슨 {_of(loose['all'] if loose else None, of['all'])}", f"과정 {_of(p['six']['have'], p['six']['of']) if p['six'] else NONE}", " · ".join(used), token_line(p["tokens"]),
        ask_line(p.get("asks"))] + help_lines(entry)


def card_lines(t):
    return [t["task_name"], f"종류 {t['project_kind'] or NONE} · 정답 {t['answer_total']['all']}", f"만든 방법 {t['made_by']}",
            f"처음 공개 {t['first_public'] or NONE} · {t['split']}", "새었나 " + (" / ".join(t["leaks"]) or NONE)]


def rows_of(b):
    """[(줄 종류, [칸마다 글 줄 목록])] 문서와 화면이 같은 것을 씀."""
    def total(name, cells):
        return "total", [[name]] + [[NONE] if c is None else [f"{c['hit']}/{c['of']} ({c['hit'] / c['of']:.0%})", f"과제 {c['tasks']}개"] for c in cells]
    out = []
    for d in b["domains"]:
        for t in d["tasks"]:
            out.append(("task", [[d["name"]] + card_lines(t)] + [
                sum((cell_lines(e, len(c) > 1) for e in c), []) or [NONE] for c in t["cells"]]))
        out.append(total(f"{d['name']} 합계", d["total"]))
    if len(b["domains"]) > 1:
        out.append(total("전체 합계", b["total"]))
    for d in b["ai_helped"]:                             # 합계 줄 없음(Q41)
        for t in d["tasks"]:
            out.append(("task ai", [[d["name"]] + card_lines(t)] + [
                sum((cell_lines(e, len(c) > 1) for e in c), []) or [NONE] for c in t["cells"]]))
    return out


READ = ("칸: 맞힌 수 / 정답 수(엄격) · 범용과 도메인 고유 · 느슨하게 맞힌 수 · 과정 여섯 칸(검색어, 모은 후보, 버린 이유, 연 곳, 고른 이유, 고르지 않은 이유) 가운데 "
        "있는 수 · 쓴 양. \"–\"는 없음(돌리지 않음, 기록 없음, 아직 나누지 않음)",
        "토큰: 새로 읽은 글과 쓴 글의 합(하위 에이전트 포함). 캐시에서 다시 읽은 것은 괄호에 따로. 글을 토큰으로 나누는 법이 회사마다 달라 Claude와 Codex 사이는 어림으로만 견줌",
        "합계는 그 열이 채점된 과제만 더함. 과제 수가 다른 열끼리 견주지 않음. 같은 과제를 여러 번 돌린 열은 합계를 내지 않음",
        "\"새었나\"가 적힌 실행의 점수는 부풀었을 수 있음",
        "확인 요청: 스킬이 사람 확인을 청한 곳(사람이 쓰지 않은 범위안마다 하나, 조사 기록이 있는 실행만). 확인 없이(사람이 없어 그냥 진행)·사람 답(범위 확인·고침만)·사람 되물음 등·답 기다림·기록 없음으로 나눔. "
        "확인 없이 놓침: 확인 없이 넘어간 범위 밖에 있어 놓친 정답 수(총괄이 채점 때 표시). 둘 다 자율 승격에서 줄어야 할 수(eval/자율승격_규칙.md)",
        "사람 도움: 스킬이 확인을 청한 곳에서 사람이 답하고 이어 간 실행. 같은 판의 사람 없이 실행과의 차이(엄격하게 맞힌 수)를 칸에 적음",
        "AI 도움 있음: 참가자가 AI를 썼다고 밝힌 과제(Q41). AI 도구에 유리할 수 있어 맨 아래 따로 두고, 도메인 합계·전체 합계·결정 028 판정에 넣지 않음")


def basis_lines(scores):
    by = {}
    for s in scores:
        by.setdefault((s["basis"] or NONE, s["scorer"], s["scored_at"]), []).append(f"{s['task']}/{s['run']}")
    notes = {}
    for s in scores:
        if s.get("note"):
            notes.setdefault(s["note"], []).append(f"{s['task']}/{s['run']}")
    return ([f"{basis} ({who}, {when}): {', '.join(runs)}" for (basis, who, when), runs in sorted(by.items())]
            + [f"덧붙임: {note}: {', '.join(runs)}" for note, runs in notes.items()])


def markdown(b, scores):
    def cell(lines):
        return "<br>".join(escape(x, quote=False).replace("|", "\\|").replace("\n", " ") for x in lines)
    lines = ["# 조사 도구 채점표", "", "`python -m fogmap.scoreboard`가 만드는 글. 손으로 고치지 않음. 점수는 `eval/scores/`(총괄이 채점), 과정은 실행 기록에서.", ""]
    lines += [f"- {x}" for x in READ] + ["", f"**{gate_028(scores)['line']}**", "", "| 도메인 · 프로젝트 | " + " | ".join(cell([c]) for c in b["columns"]) + " |", "|---" * (len(b["columns"]) + 1) + "|"]
    lines += ["| " + " | ".join(cell(c) for c in cells) + " |" for _, cells in rows_of(b)]
    return "\n".join(lines + ["", "## 채점 기준", ""] + [f"- {cell([x])}" for x in basis_lines(scores)]) + "\n"


STYLE = """body{font:14px/1.5 system-ui,sans-serif;margin:24px;color:#222;background:#fff}.wrap{overflow-x:auto}
table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:6px 8px;vertical-align:top;text-align:left;white-space:nowrap}
th:first-child,td:first-child{position:sticky;left:0;background:#f6f6f4;white-space:normal;min-width:190px}
td p{margin:0}td p:first-child{font-weight:600}tr.total td{background:#eef1ee}tr.ai td{background:#fbf6ec}
p.gate{font-weight:600}"""


def page(b, scores):
    def cell(lines):
        return "<td>" + "".join(f"<p>{escape(x)}</p>" for x in lines) + "</td>"
    head = "".join(f"<th>{escape(c)}</th>" for c in ["도메인 · 프로젝트"] + b["columns"])
    body = "\n".join(f'<tr class="{kind}">' + "".join(map(cell, cells)) + "</tr>" for kind, cells in rows_of(b))
    return (f'<!DOCTYPE html>\n<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>조사 도구 채점표</title><style>{STYLE}</style></head><body><h1>조사 도구 채점표</h1>\n"
            + "".join(f"<p>{escape(x)}</p>" for x in READ) + f'\n<p class="gate">{escape(gate_028(scores)["line"])}</p>\n<div class="wrap"><table><tr>{head}</tr>\n{body}\n</table></div>\n<h2>채점 기준</h2><ul>'
            + "".join(f"<li>{escape(x)}</li>" for x in basis_lines(scores)) + "</ul></body></html>\n")


def build(scores_dir, compare_dir, bases):
    """(표, 점수들, 과정)"""
    scores = load_scores(scores_dir)
    if not scores:
        raise ScoreError(f"점수 파일이 없음: {scores_dir}/<과제>/<실행>.json")
    found = process(scores, compare_dir, bases)
    return board(scores, found), scores, found


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.scoreboard", description="점수 파일과 실행 기록으로 채점표 만들기")
    ap.add_argument("--scores", default="eval/scores")
    ap.add_argument("--compare", default="eval/compare", help="견줌 파일(<과제>.json)이 있는 폴더")
    ap.add_argument("--base", action="append", help="실행 기록을 찾을 폴더(여러 번, 먼저 준 곳부터. 없으면 지금 폴더)")
    ap.add_argument("--md", default="docs/research/채점표.md", help="만들 문서")
    ap.add_argument("--html", help="만들 화면(커밋하지 않는 곳, 예 incoming/ 아래)")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    bases = a.base or ["."]
    try:
        b, scores, found = build(a.scores, a.compare, bases)
    except (ScoreError, CompareError, ConvertError, OSError) as e:
        print(f"만들지 않음: {e}", file=sys.stderr)
        return 1
    for path, text in ((a.md, markdown(b, scores)), (a.html, page(b, scores))):
        if path:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print(f"→ {path}")
    for (task, run), p in found.items():
        if not any(os.path.isdir(os.path.join(x, "eval", "runs", task, run)) for x in bases):
            print(f"알림: 점수는 있으나 실행 폴더가 없음: eval/runs/{task}/{run} (이름이 다른지 확인)")
        elif p["six"] is None:
            print(f"알림: 견줌 파일에 없어 과정 수를 못 냄: {task}/{run}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
