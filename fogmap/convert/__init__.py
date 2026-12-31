"""다른 조사 도구의 실행 기록을 조사 기록(fogmap.record, JSON Lines)으로 옮긴다(이슈 #98).

    python -m fogmap.convert <종류> <실행 폴더> <나갈 기록.jsonl> [--tool 이름] [--run 조사이름] [--at 날짜]

종류와 읽는 파일(실행 폴더 안)
- codex               found.md.log(웹 검색 줄), found.md(답), run.json
- claude              steps.jsonl(줄인 실행 기록) 또는 run.jsonl(원본), found.md, run.json
- scholar             research_state.json, run.jsonl 또는 steps.jsonl(있으면), found.md
- deep-research       02_query_log.csv, 03_source_catalog.csv, 04_evidence_ledger.csv, run.jsonl 또는 steps.jsonl(있으면), found.md
- recursive-research  fuentes-*.md, hilos.md, run.jsonl 또는 steps.jsonl(있으면), found.md
- scout               searches.jsonl(찾기 도구의 출력을 한 모양으로 맞춘 것), found.md(있으면), run.json

옮기는 규칙
- 검색 하나 → collect 하나(이름 "검색: <검색어>", query). 검색 줄은 후보가 아니라 검색을 한 사실을 적은 것(is_search)
- 연 주소 → collect + read. 성공이 기록에 있으면 read, 실패가 있으면 open-failed·no-text, 어느 쪽도 없으면 open-unknown
  (연 시도로만 세고 읽음으로 세지 않음). 원본 글의 실패·열지 않음이 실행 기록보다 먼저이고, 어긋나면 덧붙임에 "어긋남"(verdict.py)
- 버린 출처와 이유가 있으면 → filter drop. 이유가 기록에 없는 도구는 filter 사건이 없음
- 답의 표(이름·종류·출처·이유)에 실린 것 → pick(slot, reason). 이유 칸 머리가 "후보로만 둔 이유"처럼 고르지 않은 까닭을
  적는 칸이고 그 칸에 글이 있으면 pick 대신 filter drop(ANSWER_STAGE단계). 까닭이 비었거나 고른 것인지 분명하지 않으면
  고름도 버림도 만들지 않고 모으기만 적음(not_reproduced에 수)
- 순위·점수는 버린 이유가 아님: 모으기 사건의 rank_score에만
- 기록에 없는 단계는 지어내지 않는다: 멈춤·판정·범위 확인 사건을 만들지 않고, 꼭 있어야 하는 칸은 "기록 없음"으로 적는다
- by는 도구 이름과 판(ai:…). 범위안만 rule:fogmap.convert(도구가 범위안을 남기지 않아 변환 부품이 빈 자리를 적음)

끝에 하는 검사(걸리면 ConvertError, 파일을 쓰지 않음): 공개하면 안 되는 글(fogmap.mask), 기록 검사(fogmap.check),
검색 수·서로 다른 연 주소 수가 원본에서 따로 센 수와 같은지.
"""

import itertools
import json
import os
import re
from urllib.parse import urlsplit

from ..check import check_events
from ..mask import leftovers, mask, strings, urls_in
from ..record import CONVERT_BY, Builder
from .answer import read_answer
from .verdict import Said

NOT_RECORDED = "기록 없음"
NO_QUERY = f"({NOT_RECORDED})"      # 검색은 했으나 검색어가 원본에 비어 있음(검색 수에만 듦)
NO_REASON = "이유 기록 없음(답의 이유 칸이 비어 있음)"
SEARCH_PREFIX = "검색: "
CHASE_NOTE = "인용 따라가기(검색어가 아님)"      # 검색으로 세지만 query가 검색어가 아니라 설정인 것의 덧붙임
FROM_OPENED = "직접 연 주소(찾은 길 기록 없음)"
FROM_ANSWER = "답에만 나온 것(찾은 길 기록 없음)"
ANSWER_STAGE = 2         # 답에서 후보로만 둔 것을 적는 거르기 단계(1단계는 도구가 조사 중에 거른 것)


class ConvertError(Exception):
    pass


def is_search(ev):
    """옮긴 기록에서 검색 한 번을 적은 collect인가(후보가 아님)."""
    return ev.get("step") == "collect" and bool(ev.get("query")) and ev.get("name") == SEARCH_PREFIX + ev["query"]


def queries_in(events):
    """기록에 글로 남은 서로 다른 검색어(인용 따라가기의 설정 글, 검색어가 비어 있어 "기록 없음"으로 옮긴 것은 뺌)."""
    chase = {ev["query"] for ev in events if is_search(ev) and CHASE_NOTE in ev.get("note", "")}
    return {ev["query"] for ev in events if ev.get("step") == "collect" and ev.get("query")} - chase - {NOT_RECORDED, NO_QUERY}


def searches_in(events):
    return sum(1 for ev in events if is_search(ev))


def opened_in(events):
    """열려 한 서로 다른 주소(실패 포함)."""
    return {ev["source"] for ev in events if ev.get("step") == "read"}


def key_of(url):
    """같은 쪽인지 보는 열쇠: 조각(#…)과 끝 / 를 떼고 앞부분은 소문자로."""
    p = urlsplit(url)
    return f"{p.netloc.lower()}{p.path.rstrip('/')}" + (f"?{p.query}" if p.query else "")


def short_at(at):
    """2026-12-16T01:44:56.873Z → 2026-12-16T01:44:56Z (기록 형식은 초까지)."""
    return re.sub(r"\.\d+", "", at)


class Out:
    """옮긴 기록을 쌓는 곳. 항목은 주소(key_of)마다 하나, 답의 줄은 겹치면 새 항목."""

    def __init__(self, run, tool, at, purpose, answer=None):
        self.b, self.by, self.at = Builder(run), f"ai:{tool}", at
        self.items, self.read, self.used, self.missing = {}, set(), {}, []
        self.tried = set()          # 열려 한 항목
        self.said = Said(key_of)    # 주소마다 원본이 적은 열기 판정
        self.extra, self.listed = {}, {}      # 주소 열쇠 → 출처 목록의 정보(note, quote, rank_score), 그 목록 이름
        self.answer = answer or []
        self.names = {}
        for row in self.answer:
            for u in row["urls"][:1]:
                self.names.setdefault(key_of(u), row["name"])
        self.n = 0
        self.plan = {"purpose": purpose or NOT_RECORDED, "sources": [f"{NOT_RECORDED}(미리 정한 볼 곳을 남기지 않음)"],
                     "verify_lists": [], "stop_rule": NOT_RECORDED, "unexplored": [], "converted_from": tool}
        self.b.add("scope", "옮긴 기록", CONVERT_BY, "실행 기록", at, plan=self.plan)

    def add(self, step, result, source, at=None, by=None, **kw):
        self.at = at or self.at
        return self.b.add(step, result, by or self.by, source, self.at, **{k: v for k, v in kw.items() if v is not None})

    def _new(self, name, source, frm, at=None, query=None, note=None, **kw):
        self.n += 1
        self.add("collect", "candidate", source, at, item=self.n, name=name, query=query, note=note, **{"from": frm if isinstance(frm, list) else [frm]}, **kw)
        return self.n

    def search(self, query, at=None, where="웹 검색", note=None):
        query = query.strip() or NO_QUERY
        self._new(SEARCH_PREFIX + query, f"{where} 결과 쪽", where, at, query, note)

    def candidate(self, url, name=None, frm=FROM_OPENED, at=None, query=None, note=None, **kw):
        """주소의 항목 번호. 처음 보는 주소면 모으기 사건을 만든다."""
        k = key_of(url)
        if k not in self.items:
            # 출처 목록의 정보는 어느 길로 먼저 모았든(직접 열기, 검색, 답) 붙임
            extra = {x: v for x, v in self.extra.get(k, {}).items() if v is not None}
            note = " · ".join(x for x in (note, extra.pop("note", None)) if x) or None
            kw = {**extra, **kw}
            if k in self.listed and frm in (FROM_OPENED, FROM_ANSWER):
                frm = [frm, self.listed[k]]
            self.items[k] = self._new(self.names.get(k) or name or url, url, frm, at, query, note, **kw)
        return self.items[k]

    def named(self, name, source, frm, note=None):
        """주소 없이 이름만 남은 것의 항목 번호."""
        return self._new(name, source, frm, note=note)

    def open(self, url, at=None, result="read", note=None, name=None):
        i = self.candidate(url, name, at=at)
        self.add("read", result, url, at, item=i, note=note)
        self.tried.add(i)
        if result == "read":
            self.read.add(i)
        return i

    def list_source(self, url, label, name=None, **extra):
        """출처 목록에 적힌 주소: 이름과 정보(note, quote, rank_score)를 기억해 두었다가 항목을 만들 때 붙임."""
        k = key_of(url)
        self.listed[k] = label
        if name:
            self.names.setdefault(k, name)
        old = self.extra.setdefault(k, {})
        for x, v in extra.items():
            if v is not None:
                old[x] = f"{old[x]} · {v}" if x == "note" and old.get(x) else old.get(x, v)

    def not_opened(self, i, url, source):
        """원본이 열지 않았다고 적은 주소(연 적도 없음) → 안 읽기로 함. 이유는 원본 글 그대로."""
        said = self.said.get(url)
        if said and said[0] == "not-opened" and i not in self.tried:
            self.add("skip", "skipped", source, item=i, reason=said[1])

    def open_all(self, pages):
        """잇달아 연 주소들 [(주소, 시각, 결과, 덧붙임)]. 시각이 같은(또는 없는) 것끼리는 모으기를 먼저, 읽기를 뒤에 묶어 적음."""
        for at, group in itertools.groupby(pages, key=lambda p: p[1]):
            group = list(group)
            for url, _, _, _ in group:
                self.candidate(url, at=at)
            for url, _, result, note in group:
                self.open(url, at, result, note)

    def put_answer(self, at=None, source="found.md"):
        """답에 실린 것. 처음 나온 주소의 모으기를 먼저 모두 적고, 고름·후보로만 둠을 답에 나온 차례로 적음."""
        for row, (i, note) in [(row, self._answer_item(row, at, source)) for row in self.answer]:
            if row["decision"] == "unclear":
                continue
            kind = None if row["plain_kind"] else f"종류: {row['kind'] or NOT_RECORDED}"
            note = " / ".join(x for x in (kind, note) if x) or None
            reason = row["reason"] or NO_REASON
            if row["decision"] == "excluded":
                self.add("filter", "drop", source, at, item=i, stage=ANSWER_STAGE, reason=reason, note=note)
            else:
                self.add("pick", "picked", source, at, item=i, reason=reason, slot=row["slot"], note=note)

        unclear = sum(1 for row in self.answer if row["decision"] == "unclear")
        if unclear:
            self.missing.append(f"답에 실렸으나 고름·버림이 분명하지 않은 것 {unclear}개")

    def _answer_item(self, row, at, source):
        keys = [(key_of(u), u) for u in row["urls"]]
        free = [k for k, _ in keys if k in self.items and self.items[k] not in self.used]
        free.sort(key=lambda k: self.items[k] not in self.read)        # 연 주소를 먼저
        if free:
            i, note = self.items[free[0]], None
        elif keys and keys[0][0] not in self.items:
            i, note = self.candidate(keys[0][1], row["name"], FROM_ANSWER, at), None
        elif keys:
            i = self._new(row["name"], keys[0][1], FROM_ANSWER, at)
            note = f"항목 {self.items[keys[0][0]]}과 같은 주소"
        else:
            i, note = self._new(row["name"], f"{source}(주소 없음)", FROM_ANSWER, at), None
        self.used[i] = True
        return i, note

    def finish(self, counted):
        """counted: 원본에서 따로 센 {"searches", "opened"}. 검사를 모두 통과한 사건 목록을 돌려준다."""
        if self.missing:
            self.plan["not_reproduced"] = " / ".join(self.missing)
        events = [_masked(ev) for ev in self.b.events]
        for ev in events:
            for k, v in ev.items():
                left = leftovers(strings(v))
                if left:                   # 걸린 글 자체는 메시지에 넣지 않음
                    raise ConvertError(f"공개하면 안 되는 글이 남음: 사건 {ev['seq']}의 '{k}' 칸, {left[0]}")
        problems = check_events([(n, ev, None) for n, ev in enumerate(events, 1)])
        if problems:
            raise ConvertError(f"기록 검사 문제 {len(problems)}개: {problems[0]}")
        got = {"searches": searches_in(events), "opened": len(opened_in(events))}
        if got != counted:
            raise ConvertError(f"셈이 다름: 원본 {counted}, 옮긴 기록 {got}")
        return events


def _masked(x):
    if isinstance(x, str):
        return mask(x)
    if isinstance(x, list):
        return [_masked(v) for v in x]
    if isinstance(x, dict):
        return {k: _masked(v) for k, v in x.items()}
    return x


# ---- 실행 폴더 읽기 ----

def read_text(folder, name, required=True):
    p = os.path.join(folder, name)
    if not os.path.isfile(p):
        if required:
            raise ConvertError(f"{folder}에 {name}이 없음")
        return None
    with open(p, encoding="utf-8-sig") as f:
        return f.read()


def run_info(folder):
    t = read_text(folder, "run.json", required=False)
    return json.loads(t) if t else {}


def purpose_of(folder):
    """목적 문장: 과제 폴더의 purpose.md 인용 줄, 없으면 지시 글의 '목적: "…"'."""
    t = read_text(os.path.dirname(os.path.abspath(folder)), "purpose.md", required=False)
    m = re.search(r"^> *(.+)$", t, re.M) if t else None
    for name in ("prompt.txt", "prompt.md"):
        if m:
            break
        m = re.search(r"목적: *[\"“]([^\"”]+)[\"”]", read_text(folder, name, required=False) or "")
    return m.group(1).strip() if m else None


def tool_name(info, fallback):
    """run.json의 도구 이름과 모델·추론 수준. 괄호 안 설명은 뺌."""
    name = info["tool"].split(" (")[0] if info.get("tool") else fallback
    model = " ".join(x for x in (info.get("model"), info.get("effort")) if x)
    return f"{name}({model})" if model else name


def answer_of(folder):
    t = read_text(folder, "found.md", required=False)
    return read_answer(t) if t else []
