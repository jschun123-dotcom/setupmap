"""조사 순서와 규칙 한 곳(결정 069, 이슈 #295). 어떤 AI나 프로그램이 불러도 같은 순서로 가게 한다.

    state = where(events)               지금 단계와 남은 일. 상태를 따로 적지 않고 기록에서 계산해, 끊겨도 이어진다
    made = submit(events, new, ...)     새 사건을 검사해 붙인 기록을 돌려줌. 앞 단계가 남았거나 틀리면 Refused(아무것도 붙지 않음)
    missing(events)                     조사를 끝냈다고 할 수 있나. core=True 면 웹의 조사와 겹치는 규칙만

    python -m fogmap.steps next 기록.jsonl              다음에 할 일
    python -m fogmap.steps add  기록.jsonl 사건.json    사건 넣기(사건 하나 또는 목록, - 면 표준 입력). --run 은 새 기록일 때

끝 코드: 0 됨, 1 거절, 2 파일을 열 수 없음

부르는 쪽은 사건 번호(seq)·조사 이름(run)·시각(at)을 적지 않는다. 엔진이 붙인다. 모으기의 항목 번호(item)도 적지 않으면
다음 번호를 붙인다. 되돌아가는 것(읽다가 새 이름이 나와 다시 모으기)은 언제든 되고, 앞으로 건너뛰는 것만 막는다.
막지 못하는 것: 열지 않고 열었다고 적는 것. 연 주소를 남겨 사람이 눌러 볼 수 있게 할 뿐이다.
"""

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime

from .alike import unread_pages
from .check import TYPE_CHECKS, check_events, field_problems
from .count import item_states
from .kinds import KINDS, answer, guess, source, told
from .names_only import cleaned, marks
from .record import ALL_SLOTS, MEANS, SLOT_NO, SLOTS, STEP_RULES, asked_slots, load

SAMPLE = 10          # 버린 쪽에서 다시 볼 수. 스킬 6단계와 기록 검사(E_HISTORY_EARLY)와 같은 값
MIN_SOURCES = 2      # 볼 곳 하나에만 기대지 않는다(스킬 2단계)
JUDGEMENT = "전체 판단"   # 첫 범위안의 note 에 있어야 하는 말
NO_QUOTE = "원문 확인 안 함"   # AI 가 고른 것에 원문 문장(quote)이 없으면 엔진이 그 사건의 note 에 적는 말


def _slot_words(names):
    """할 일의 글에 들어가는 자리 이야기. 자리를 나누기 전에 시작한 기록에는 그때의 것으로 바꿔 보인다(guide)."""
    first = next(iter(names))
    return (", ".join(f"{key}({name})" for key, name in names.items()), "·".join(names), f"자리 {len(names)}개", f"{names[first]}({first})",
            " " + " ".join(f"{names[key]}({key}): {mean}." for key, mean in MEANS.items()) if set(MEANS) <= set(names) else "")


SLOT_LIST, SLOT_KEYS, SLOT_COUNT, FIRST_SLOT, SLOT_MEANS = _slot_words(SLOTS)
ALIKE_NOTE = ("쓴 것: … (본 곳: https://…); 라이선스: … (본 곳: https://…); 마지막으로 고친 때: … (본 곳: https://…); "
              "다른 점: …")   # 비슷한 프로젝트를 읽고 적는 꼴. 이름표와 본 곳은 alike.seen 이 읽는다
SEEN_AT = "본 곳:"    # 검색어에 이름이 있어도 모델 기억이 아닐 때 note 에 적는 말의 시작
OLD_SEEN = ("read", "no-text", "open-failed", "open-unknown")

# (단계 이름, 보이는 이름, 할 일, 넣을 꼴의 예). 순서가 곧 조사 순서다
PHASES = (
    ("scope", "범위안 적기",
     "찾기 전에 무엇을 만들지부터 정해 어디를 볼지 적는다. note 는 '전체 판단: '으로 시작해 만드는 것과 흐름, 목적에 적힌 요구, 모델이 필요한 자리, "
     f"자리마다 필요한 것을 적는다. 찾을 것은 {SLOT_COUNT}: {SLOT_LIST}.{SLOT_MEANS} sources 는 둘 이상(이미 있는 목록이나 검색), verify_lists 는 나중에 견줄 다른 출처의 목록 하나 이상이고 "
     "거르기가 끝날 때까지 열지 않는다. 이름만 알고 못 볼 곳은 unexplored 에 적는다.",
     [{"step": "scope", "result": "written", "source": "대화", "note": "전체 판단: …",
       "plan": {"purpose": "…", "sources": ["공개 목록 이름", "검색 이름"], "verify_lists": ["견줄 목록 이름"], "stop_rule": "…",
                "unexplored": [], "useful_rule": "쓸모 있다고 볼 기준"}}]),
    ("confirm", "범위안 확인받기",
     "범위안을 사람에게 짧게 보이고 답을 받는다. 짐작한 종류도 그 끝에 한 줄로 함께 보이고 따로 묻지 않는다. 받아들였으면 scope-ok 와 by 'human:사용자', quote 에 한 말을 적는다. 고쳐 달라고 하면 그 말을 "
     "scope-fix 로 적고 고친 범위안(reason 에 이유)을 다시 낸다. 물을 사람이 없을 때만 scope-unconfirmed 와 까닭(reason).",
     [{"step": "human", "result": "scope-ok", "by": "human:사용자", "source": "대화", "quote": "좋아요"}]),
    ("collect", "넓게 모으기",
     "볼 곳마다 찾아 후보를 모두 올린다. 넓게 보되 제목과 한 줄까지만. from 에 범위안의 볼 곳 이름, 검색이면 query 에 검색어, source 에 본 주소. "
     f"slot 에 어느 자리의 후보인지 적고 {SLOT_COUNT}를 고루 찾는다: {SLOT_LIST}.{SLOT_MEANS} 맨 위는 일을 이끄는 {FIRST_SLOT}이고, 하나만 올리지 말고 "
     "여럿을 견준다. 간단한 기준 방법과 실제로 해 본 사례도 올린다. query 는 실제로 넣은 검색어를 한 글자도 바꾸지 않고 적는다. "
     "from_memory 는 찾기 전에 네가 이미 알던 이름이면 true, 찾은 결과에서 처음 본 이름이면 false. 이름을 검색어에 넣어 찾았으면 true 다. "
     "아는 이름도 올려도 된다. 표시만 바르게 한다. 특허를 찾아 0건이면 범위안에서 뺄 때 unexplored 에 어느 해, 어느 분야까지 있는 곳이었는지 적는다"
     "(Europe PMC 의 특허는 의료·생명 쪽이 많고 2012년까지). 0건은 그 범위에 없다는 뜻이다. 한 번에 여럿을 넣어도 된다.",
     [{"step": "collect", "name": "…", "from": ["범위안의 볼 곳 이름"], "query": "실제로 넣은 검색어 그대로", "slot": next(iter(SLOTS)), "from_memory": False,
       "source": "https://…"}]),
    ("filter", "거르기",
     "후보마다 주제에 맞는지 가른다. 버리면 reason 에 이유를 항목마다 다르게 적는다.",
     [{"step": "filter", "result": "pass", "item": 1}, {"step": "filter", "result": "drop", "item": 2, "reason": "…"}]),
    ("sample", "버린 것 다시 보기",
     f"버린 것 가운데 {SAMPLE}개(그보다 적으면 모두)의 주소를 직접 열어 맞게 버렸는지 본다. 맞으면 right-drop, 잘못이면 wrong-drop 을 적고 다시 거른다. "
     "못 열었으면 open-failed 와 note.",
     [{"step": "sample", "result": "right-drop", "item": 2, "source": "https://연 주소"}]),
    ("crosscheck", "다른 목록과 맞춰 보기",
     "이제 견줄 목록을 연다. 목록의 줄마다 우리 후보에 있으면 found 와 item, 없으면 missing. 없던 것 가운데 쓸 만한 것은 rescue 로 되살려 거른다. "
     "되살릴 때도 slot 에 어느 자리의 후보인지 적는다.",
     [{"step": "crosscheck", "result": "found", "list": "견줄 목록 이름", "entry": "…", "entry_id": "목록#1", "item": 1, "source": "https://…"},
      {"step": "rescue", "result": "rescued", "name": "…", "list": "견줄 목록 이름", "entry_id": "목록#2", "slot": "service", "reason": "…", "source": "https://…"}]),
    ("read", "읽기",
     "남은 후보의 공식 페이지를 열어 읽는다. source 는 실제로 연 주소. 글을 못 읽었으면 no-text, 안 열리면 open-failed. "
     "옮겼다고 적힌 저장소나 페이지는 옮긴 곳을 열어 읽고 가른다. 몇 개 읽을 때마다 바로 넣는다(지도가 그때그때 바뀐다). "
     "읽지 않기로 한 것은 skip 과 이유. PyPI 는 https://pypi.org/pypi/이름/json 을 연다(project 쪽은 자동으로 열면 막힐 때가 있다). "
     f"자리가 service({SLOTS['service']})인 것을 읽으면 note 에 이름표로 적는다: {ALIKE_NOTE}. 앞의 셋은 연 페이지에 적힌 것만 옮기고(때가 '2주 전'처럼 적혀 있으면 본 날도 함께), 적혀 있지 않으면 그 이름표를 "
     "뺀다. 이름표마다 본 곳에 그 값이 적힌 바로 그 페이지의 주소를 적는다. 저장소의 첫 화면이 아니라 다른 파일이나 페이지에서 봤으면 그 주소다. 한 이름표에는 그 한 페이지를 열면 모두 보이는 값만 적는다. "
     "라이선스는 그 프로젝트의 것이다. 속에 든 모델이나 자료의 것이면 적지 않는다. 아는 것이나 짐작으로 채우지 않고, 이것만 보려고 페이지를 더 열지 않는다. 다른 점은 사람의 의도와 견줘 그 페이지에 없거나 다른 것 한 줄이다. "
     "읽기 시작하기 전에 읽을 순서 도구(fogmap_order)를 한 번 불러 그 차례로 읽는다. 후보가 적어도 부른다.",
     [{"step": "read", "result": "read", "item": 1, "source": "https://연 주소"},
      {"step": "read", "result": "read", "item": 5, "source": "https://연 주소", "note": ALIKE_NOTE}, {"step": "skip", "item": 3, "reason": "…"}]),
    ("judge", "판정하기",
     "읽은 것마다 범위안의 useful_rule 로 쓸모를 가른다. reason 은 읽어서 알게 된 점으로.",
     [{"step": "judge", "result": "쓸모 있음", "useful": True, "item": 1, "reason": "…"}]),
    ("pick", "고르기",
     f"쓸모 있음마다 실제로 쓸 것이면 picked 와 자리 slot({SLOT_KEYS}), 이유는 '첫째: '나 '함께: '로 시작한다. "
     "쓰지 않을 것이면 unpicked 와 무엇 대신인지(고른 것의 번호로 'N번 대신'), 무엇이 갈랐는지. "
     "고른 것에는 quote 에 까닭의 바탕이 된 문장 한 줄을 연 페이지에 있는 그대로 옮긴다. 보조 모델이 줄여 알려 준 글은 원문이 아니니 "
     f"그 문장을 그대로 다시 받아 적고, 못 봤으면 지어내지 말고 비운다('{NO_QUOTE}'으로 남고 막지 않는다).",
     [{"step": "pick", "result": "picked", "item": 1, "slot": "data", "reason": "첫째: …", "quote": "페이지에 있는 문장 그대로"},
      {"step": "pick", "result": "unpicked", "item": 4, "reason": "1번 대신 쓰지 않음. …"}]),
    ("stop", "멈추기",
     f"{SLOT_COUNT}를 하나씩 끝맺는다. 고른 것이 있는 자리는 찾은 것이다. 없는 자리는 먼저 그 자리만 더 찾아보고, 그래도 비우면 closed 에 까닭을 적는다: "
     "이 일에 쓸 데가 없으면 '필요 없음: 까닭', 찾아봤는데 고를 것이 없었으면 '못 찾음: 무엇으로 찾았고 왜 안 되나'. 찾아보지 않은 것을 필요 없음이라고 "
     "적지 않는다. reason 은 멈춤 기준에 닿은 까닭.",
     [{"step": "stop", "reason": "…", "closed": {"model": "필요 없음: …", "metric": "못 찾음: …"}}]),
)
NAMES = {key: name for key, name, _, _ in PHASES}
ORDER = [key for key, *_ in PHASES]
DONE = "done"
# 사건이 속한 단계. human 은 언제나 되고, target(설치 대상 확인)은 고른 뒤 언제나 된다
PHASE_OF = {"scope": "scope", "directive": "scope", "collect": "collect", "filter": "filter", "sample": "sample",
            "crosscheck": "crosscheck", "rescue": "crosscheck", "assign": "read", "read": "read", "skip": "read",
            "judge": "judge", "pick": "pick", "stop": "stop"}
# 이미 읽은 것을 판정하는 일은 다른 것을 다 읽기를 기다리지 않는다(기록 검사 E_JUDGE_UNREAD 가 안 읽은 것을 막음)
NEEDS = {"judge": "read"}
# 아직 할 일이 남았다는 뜻의 문제. 넣을 때는 거절하지 않고 끝낼 때 남은 일로 센다
OPEN_CODES = {"E_UNREAD", "E_NOT_PICKED_NO_REASON", "E_HISTORY_LEFT", "E_HISTORY_NO_FILTER", "E_DIRECTIVE_NOT_TAKEN"}
FILLED = {"collect": "candidate", "rescue": "rescued", "assign": "assigned", "skip": "skipped", "stop": "stopped",
          "target": "confirmed", "scope": "written"}
CTRL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+")
URL_RE = re.compile(r"^https?://\S+$")


class Refused(Exception):
    """넣지 않음. problems 는 사람과 AI 가 읽고 고칠 수 있는 줄들."""

    def __init__(self, problems):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass
class State:
    phase: str
    todo: list = field(default_factory=list)      # 이 단계에서 남은 일
    left: dict = field(default_factory=dict)      # 단계 -> 남은 일(빈 단계는 없음)

    @property
    def done(self):
        return self.phase == DONE


# ---------- 기록에서 계산 ----------

def _some(items, n=12):
    items = sorted(items)
    return ", ".join(map(str, items[:n])) + (f" 외 {len(items) - n}개" if len(items) > n else "")


class _Facts:
    def __init__(self, events):
        self.events, self.names = events, asked_slots(events)
        self.plan, self.scope_at, self.confirmed = {}, None, False
        self.collected, self.rescued, self.lists, self.sources = set(), set(), set(), set()
        self.sampled, self.checked, self.wrong = set(), set(), set()
        self.seen, self.read, self.judged, self.decided, self.slots = set(), set(), {}, {}, set()
        self.stop, self.closed = None, set()
        for n, e in enumerate(events):
            step, item, result = e.get("step"), e.get("item"), e.get("result")
            if step == "scope":
                self.plan, self.scope_at = e.get("plan") or {}, n
                self.confirmed = str(e.get("by", "")).startswith("human:")
            elif step == "human":
                by_person = str(e.get("by", "")).startswith("human:")
                if self.scope_at == n - 1 and (result == "scope-unconfirmed" or by_person):
                    # 고쳐 달라거나 더 보라는 말은 확인이 아니다. 고친 범위안이 다시 와야 한다
                    self.confirmed = result in ("scope-ok", "scope-unconfirmed")
            elif step == "collect":
                self.collected.add(item)
                self.sources |= set(e.get("from") or [])
            elif step == "rescue":
                self.rescued.add(item)
            elif step == "sample":
                self.sampled.add(item)
                if result != "open-failed":
                    self.checked.add(item)
                (self.wrong.add if result == "wrong-drop" else self.wrong.discard)(item)
            elif step == "filter" and item in self.wrong and result == "pass":
                self.wrong.discard(item)
            elif step == "crosscheck":
                self.lists.add(e.get("list"))
            elif step == "read" and result in OLD_SEEN:
                self.seen.add(item)
                (self.read.add if result == "read" else self.read.discard)(item)
            elif step == "skip":
                self.seen.add(item)
            elif step == "judge":
                self.judged[item] = e.get("useful") is True
            elif step == "pick":
                self.decided[item] = result == "picked" and e.get("slot")
            if step == "stop":
                self.stop = e
                self.closed |= set(e.get("closed") or {})
            elif step not in ("human", "target", "order"):
                self.stop = None                 # 멈춘 뒤 더 찾았으면 다시 멈춰야 끝
        self.stages = range(1, (self.plan.get("scope_stage") or 1) + 1)
        states = item_states(events)
        self.items = self.collected | self.rescued
        self.dropped = {i for i in self.items if any(states[i].get(s, ("",))[0] == "drop" for s in self.stages)}
        self.inside = {i for i in self.items if all(states[i].get(s, ("",))[0] in ("pass", "rescued") for s in self.stages)}
        # 되살린 항목은 되살릴 때 앞 단계를 대신 통과한 것으로 치지만, 이 순서에서는 우리 거르기를 한 번은 거쳐야 한다
        filtered = {e.get("item") for e in events if e.get("step") == "filter"}
        self.unfiltered = (self.items - self.inside - self.dropped) | (self.rescued - self.collected - filtered)

    def left(self, own=None):
        """단계 -> 남은 일. own 을 주면 그 항목들만 본다."""
        mine = self.items if own is None else self.items & own
        out = {}

        def add(phase, text):
            out.setdefault(phase, []).append(text)

        if self.scope_at is None:
            add("scope", "범위안이 없음")
        elif not self.confirmed:
            add("confirm", "마지막 범위안 바로 뒤에 사람 확인이나 확인을 건너뛴 까닭이 없음")
        empty = [s for s in self.plan.get("sources") or [] if s not in self.sources]
        if empty:
            add("collect", "후보가 하나도 없는 볼 곳: " + ", ".join(empty) + " (정말 없으면 범위안에서 빼고 이유를 적기)")
        if bad := mine & self.unfiltered:
            add("filter", f"거르지 않은 항목 {len(bad)}개: {_some(bad)}")
        if bad := mine & self.wrong & self.dropped:
            add("filter", f"잘못 버렸다고 한 항목을 다시 거르지 않음: {_some(bad)}")
        dropped = mine & self.dropped
        if len(dropped) <= SAMPLE:
            if bad := dropped - self.sampled:
                add("sample", f"버린 것 가운데 다시 보지 않은 항목: {_some(bad)}")
        elif len(self.checked) < SAMPLE and dropped - self.sampled:
            add("sample", f"버린 것 {len(dropped)}개 가운데 {SAMPLE}개를 열어 봐야 함(지금 {len(self.checked)}개)")
        if bad := [v for v in self.plan.get("verify_lists") or [] if v not in self.lists]:
            add("crosscheck", "맞춰 보지 않은 목록: " + ", ".join(bad) + " (열 수 없으면 범위안을 바꾸고 이유를 적기)")
        if bad := self.inside - self.seen - self.unfiltered:
            add("read", f"읽음도 안 읽은 이유도 없는 항목 {len(bad)}개: {_some(bad)}")
        if self.items and not self.read:
            add("read", "읽은 것이 하나도 없음")
        if bad := self.read - set(self.judged):
            add("judge", f"읽었는데 판정하지 않은 항목 {len(bad)}개: {_some(bad)}")
        if bad := {i for i, useful in self.judged.items() if useful} - set(self.decided):
            add("pick", f"쓸모 있음인데 고르지도 이유를 적지도 않은 항목 {len(bad)}개: {_some(bad)}")
        if self.stop is None:
            add("stop", "멈춘 까닭이 없음")
        if empty := self.empty_slots():
            add("stop", f"끝맺지 않은 자리 {len(empty)}개: " + ", ".join(f"{k}({ALL_SLOTS[k]})" for k in empty)
                + " (더 찾아 고르거나, 멈추는 사건의 closed 에 '필요 없음: 까닭' 또는 '못 찾음: 까닭')")
        return out

    def empty_slots(self):
        """고른 것도 까닭도 없는 자리들."""
        done = set(filter(None, self.decided.values())) | self.closed
        return [key for key in self.names if key not in done]


def where(events):
    facts = _Facts(events)
    left = facts.left()
    for key in ORDER:
        if key in left:
            return State(key, left[key], left)
    return State(DONE)


def missing(events, core=False):
    """끝냈다고 하기 전에 남은 일. 비면 끝. core 는 웹의 조사(확인한 볼 곳을 차례로 여는 프로그램)도 지키는 규칙만이고,
    마지막 범위안 뒤에 들어온 항목만 본다(앞 범위안의 조사는 그때 끝난 것이라, 규칙이 생기기 전의 기록도 이어 갈 수 있게)."""
    facts = _Facts(events)
    left = facts.left()
    if core:
        # 판정하지 못한 것도 고르지 않은 이유가 있으면 된다(웹은 토큰 상한에 닿으면 이유를 적고 멈춘다)
        out = [] if facts.stop else ["멈춘 까닭이 없음"]      # 자리는 웹이 제 표(scope_slot)로 따로 본다
        before = {e.get("item") for e in events[:facts.scope_at or 0]}
        if bad := facts.inside - facts.seen - before:
            out.append(f"읽음도 안 읽은 이유도 없는 항목 {len(bad)}개: {_some(bad)}")
        if bad := facts.read - set(facts.decided) - before:
            out.append(f"읽었는데 고르지도 이유를 적지도 않은 항목 {len(bad)}개: {_some(bad)}")
        return out
    return [t for key in ORDER for t in left.get(key, [])]


# ---------- 넣기 ----------

def submit(events, new, run, by, at=None, kept=None, tool=False):
    """새 사건들을 붙인 기록과 넣은 사건들. 하나라도 걸리면 Refused 이고 아무것도 붙지 않는다.
    tool 은 도구가 스스로 적을 때만. 읽을 차례를 무엇이 정했는지(order)를 AI 가 적으면 쓰지 않은 판정 모델을 썼다고 남을 수 있다.
    kept 는 같은 말로 시작한 앞 조사에서 고친 종류(fixed_kind 의 답과 그 조사 이름). 첫 범위안에는 짐작을 적고, 바로 뒤에 그때의 사람 답(source 에 어느 조사인지)과 고친 범위안을 잇는다."""
    at = at or datetime.now().astimezone().isoformat(timespec="seconds")
    if isinstance(new, dict):
        new = [new]
    if not isinstance(new, list) or not new or not all(isinstance(e, dict) for e in new):
        raise Refused(["사건은 객체 하나이거나 객체가 하나 이상 든 목록이어야 함"])
    made, problems = list(events), []
    first = next((i for i, e in enumerate(new) if e.get("step") == "scope"), None)
    if kept and first is not None and isinstance(new[first].get("plan"), dict) and not any(e.get("step") == "scope" for e in events):
        types, said, before = kept
        new = [*new[:first + 1], {"step": "human", "result": "scope-fix", "by": said["by"], "source": f"앞 조사 {before}의 {said['seq']}번 사건", "quote": said["quote"]},
               {**new[first], "plan": {**new[first]["plan"], "project_types": types}, "reason": f"앞 조사 {before}에서 사람이 고친 종류를 이음"}, *new[first + 1:]]
    for n, given in enumerate(new, 1):
        event = _filled(made, given, run, by, at)
        why = (["읽을 차례를 무엇이 정했는지는 도구가 적는다. fogmap_order 를 부를 것"] if event.get("step") == "order" and not tool else
               _shape_problems(event) or _order_problems(made, event))
        if why:
            # 앞에서 막힌 뒤의 것은 모두 같은 까닭으로 걸리므로 첫 자리만 알린다
            problems += [f"{n}번째 사건({event.get('step')}): {w}" for w in why]
            break
        made.append(event)
    if not problems:
        old = {str(p) for p in _checked(events)}
        problems = [f"{p.code} {p.message}" for p in _checked(made) if p.code not in OPEN_CODES and str(p) not in old]
    if problems:
        raise Refused(problems)
    return made, made[len(events):]


def _checked(events):
    return check_events([(n, e, None) for n, e in enumerate(events, 1)])


def _one_line(v):
    """줄바꿈과 제어 글자를 빈칸으로. 셋업 묶음은 이런 글자가 든 기록을 받지 않는다."""
    if isinstance(v, str):
        return CTRL_RE.sub(" ", v)
    if isinstance(v, list):
        return [_one_line(x) for x in v]
    return {k: _one_line(x) for k, x in v.items()} if isinstance(v, dict) else v


def _filled(events, given, run, by, at):
    e = cleaned(_one_line(given))      # 적기 전에 비밀값을 지운다. 적은 뒤에는 지도, 정리 글, 올린 링크로 나간다
    step = e.get("step")
    e.update(seq=len(events) + 1, run=run, at=at)
    e.setdefault("by", by)
    if step in FILLED:
        e.setdefault("result", FILLED[step])
    e.pop("slot_set", None)      # 도구만 적는다. 첫 범위안에 한 번 적고 끝까지 그 묶음을 쓴다
    if step == "scope" and not any(x.get("step") == "scope" for x in events):
        e["slot_set"] = len(SLOTS)
    if step == "scope" and isinstance(e.get("plan"), dict):
        _fill_kind(events, e)
    items = [x["item"] for x in events if isinstance(x.get("item"), int)]
    if step == "collect" or (step == "rescue" and "item" not in e):
        e.setdefault("item", max(items, default=0) + 1)
    if step == "filter":
        e.setdefault("stage", 1)
    if step in ("filter", "skip", "judge", "pick", "assign") and "source" not in e:
        # 그 항목을 마지막으로 본 곳
        e["source"] = next((x["source"] for x in reversed(events)
                            if x.get("item") == e.get("item") and x.get("step") in ("read", "collect", "rescue")), "조사 기록")
    if step == "stop":
        e.setdefault("source", "조사 기록")
    if step == "pick" and e.get("result") == "picked" and str(e["by"]).startswith("ai:"):
        if not str(e.get("quote") or "").strip():
            e.pop("quote", None)
            if NO_QUOTE not in str(e.get("note") or ""):
                e["note"] = " ".join(filter(None, [NO_QUOTE, e.get("note")]))
    return e


def _fill_kind(events, e):
    """범위안의 종류. 첫 범위안에는 AI 가 무엇을 적었든 낱말 규칙의 짐작을 적고(결정 110), 고친 범위안에 빠졌으면 앞의 것을 잇는다."""
    plan, before = e["plan"], next((x["plan"] for x in reversed(events) if x.get("step") == "scope"), None)
    if before is not None:
        if "project_types" in before:
            plan.setdefault("project_types", before["project_types"])
    elif not str(e["by"]).startswith("human:"):
        if "project_types" in plan and not TYPE_CHECKS["kinds"](plan["project_types"]):
            return      # 잘못된 값은 덮지 않고 두어 검사가 거절하게 한다. 저장한 뒤에 답이 틀어지지 않게
        plan.pop("project_types", None)
        asked = " ".join(x["quote"] for x in events if x.get("result") == "asked" and x.get("quote"))
        if found := guess(asked or str(plan.get("purpose") or "")):
            plan["project_types"] = [found]


def fixed_kind(events):
    """(사람이 고친 종류, 그 답 사건). 짐작이거나 AI 가 스스로 바꾼 것이면 None."""
    said = answer(events)
    return (next(e["plan"] for e in reversed(events) if e.get("step") == "scope").get("project_types"), said) if said else None


def kind_changed(given, made):
    """AI 가 적은 종류를 도구가 바꾸거나 지웠으면 그것을 알리는 글, 아니면 빈 글. 말없이 바꾸면 AI 가 제 값이 남은 줄 안다(#484)."""
    given = [given] if isinstance(given, dict) else given
    wrote = next((e["plan"]["project_types"] for e in reversed(given) if e.get("step") == "scope" and "project_types" in e["plan"]), None)
    now = next((e["plan"].get("project_types") for e in reversed(made) if e.get("step") == "scope"), None)
    if wrote is None or now == wrote:
        return ""
    return (f"알림: 적은 종류 {told(wrote)}을(를) 쓰지 않고 {told(now)}(으)로 적음({source(made)}). 첫 범위안에는 AI 가 적은 종류를 쓰지 않는다. "
            "답한 쪽이 이미 고쳐 준 값이면(기록을 새로 시작한 때 등) 지금 project_types 를 고친 범위안(reason 에 까닭)과 그 바로 뒤의 확인 사건을 한 번에 다시 넣는다. "
            "사람의 답이면 확인은 scope-ok 로 하고 quote 에 종류를 고쳐 준 말을 그대로 적는다. 네 생각이면 다시 넣지 않고 기록의 종류대로 말한다.")


def values_erased(given, added):
    """기록에 적으며 비밀값을 지웠으면 그것을 알리는 글, 아니면 빈 글. 지운 글은 되풀이하지 않는다."""
    if marks([cleaned(_one_line(e)) for e in ([given] if isinstance(given, dict) else given)]) <= marks(given):
        return ""
    where = sorted({f"{e['seq']}번 {e['step']}" for e in added if marks(e)})
    return f"알림: 비밀값으로 보이는 글을 지우고 이름만 적음({', '.join(where[:5])}). 설정과 비밀값은 이름만 적는다. 다시 넣지 않아도 된다."


def notes_to_fix(events, added):
    """비슷한 프로젝트의 값에 적은 본 곳에서 고칠 것을 알리는 글, 없으면 빈 글."""
    return "\n".join(f"알림: {x}" for x in unread_pages(events, added))


def _shape_problems(e):
    """칸 이름과 꼴. 순서를 계산하기 전에 본다."""
    step = e.get("step")
    if not isinstance(step, str) or step not in STEP_RULES:
        return [f"모르는 단계. 쓸 수 있는 것: {', '.join(STEP_RULES)}"]
    return [f"'{k}' 칸이 없음" for k in ("result", "source", *STEP_RULES[step][1]) if k not in e] + [m for _, m in field_problems(e)]


def _order_problems(events, e):
    step, out = e.get("step"), []
    facts = _Facts(events)
    phase = PHASE_OF.get(step)
    if phase:
        until = ORDER.index(NEEDS.get(phase, phase))
        # 맞춰 보다가 되살린 것은 이어서 거르면 되므로, 목록을 다 보기 전에는 우리가 모은 것만 끝나 있으면 된다
        left = facts.left(facts.collected if phase == "crosscheck" else None)
        if first := next((k for k in ORDER[:until] if k in left), None):
            out.append(f"아직 할 수 없음. 먼저 '{NAMES[first]}': {' / '.join(left[first])}")
    if step == "scope" and not out:
        out += _scope_problems(facts, e)
    if step == "human" and e.get("result") in ("scope-ok", "scope-fix") and not str(e.get("by", "")).startswith("human:"):
        # 넣어 주면 확인으로 세지 않으면서 범위안 바로 뒤 자리만 차지해, 확인을 건너뛴 까닭도 적지 못하게 된다
        out.append(f"{e['result']} 는 사람이 한 답이라 by 에 'human:사용자', quote 에 한 말이 있어야 함. "
                   "물을 사람이 없으면 result 를 scope-unconfirmed 로 하고 reason 에 까닭을 적기")
    if step in ("read", "sample") and e.get("result") != "open-failed" and not URL_RE.match(str(e.get("source", ""))):
        out.append("source 에 실제로 연 주소(https://…)를 적어야 함")
    if step == "pick" and e.get("result") == "picked" and not e.get("slot"):
        out.append(f"고른 것에는 자리 slot 이 있어야 함: {_slot_words(facts.names)[0]}")
    if other := [k for k in (e.get("slot"), *(e.get("closed") or {})) if k and k not in facts.names]:
        # 받으면 한 기록에 두 때의 자리가 섞여 어느 것으로 셀지 알 수 없다
        out.append(f"이 기록에서 쓰지 않는 자리: {', '.join(other)}. 쓸 수 있는 것: {_slot_words(facts.names)[0]}")
    if step == "collect" and str(e.get("by", "")).startswith("ai:"):
        out += _memory_problems(e)
    if step == "stop" and not out:
        out += _closed_problems(facts, e.get("closed") or {})
    return out


# 여러 이름의 첫머리에 흔해, 검색어에 있어도 그 이름을 넣어 찾았다는 뜻이 아닌 낱말
COMMON = frozenset("agent awesome benchmark data dataset deep docker framework github google hugging huggingface language learning library machine model "
                   "multi open paper papers prompt python research review search self statistical survey system tool tools".split())


def named_in_query(name, query):
    """검색어에 이미 들어 있는 이름. 없으면 None. 이름은 괄호나 줄표 앞까지로 본다."""
    head = re.split(r"[(\[—–:,]| - ", str(name))[0].strip()
    asked = str(query or "").lower()
    if len(head) >= 3 and re.sub(r"[\W_]+", "", head.lower()) in re.sub(r"[\W_]+", "", asked):
        return head
    first = re.match(r"[A-Za-z][A-Za-z0-9]{3,}", head)
    return first[0] if first and first[0].lower() not in COMMON and first[0].lower() in re.findall(r"[a-z0-9]+", asked) else None


def _memory_problems(e):
    """이름이 어디서 나왔나(의도 원칙 6). 기억에서 나온 후보도 받되, 찾은 것처럼 남지 않게 한다."""
    if "from_memory" not in e:
        return [f"from_memory 가 없음({e.get('name')}). 찾기 전에 이미 알던 이름이면 true, 찾은 결과에서 처음 본 이름이면 false"]
    word = None if e["from_memory"] or SEEN_AT in str(e.get("note", "")) else named_in_query(e.get("name"), e.get("query"))
    if word:
        return [f"검색어에 이미 '{word}' 이(가) 있는데 from_memory 가 false. 찾기 전에 알던 이름이면 true 로 고치기. "
                f"앞선 결과에서 본 이름이거나 흔한 낱말이 겹친 것이면 note 에 '{SEEN_AT} 어디'를 적기"]
    return []


def _closed_problems(facts, closed):
    out = []
    if both := [k for k in closed if k in facts.decided.values()]:
        out.append("고른 것이 있는 자리는 closed 에 적지 않음: " + ", ".join(both))
    if empty := [k for k in facts.empty_slots() if k not in closed]:
        out.append("고른 것도 까닭도 없는 자리: " + ", ".join(f"{k}({ALL_SLOTS[k]})" for k in empty)
                   + ". 더 찾아 고르거나 closed 에 '필요 없음: 까닭' 또는 '못 찾음: 까닭'으로 적기")
    why = {}
    for k, text in closed.items():
        why.setdefault(re.sub(r"\W+", "", text.partition(":")[2]), []).append(k)
    if same := [ks for ks in why.values() if len(ks) > 1]:
        out.append("여러 자리에 같은 까닭을 적음: " + " / ".join(", ".join(ks) for ks in same) + ". 자리마다 그 자리의 까닭으로")
    return out


def _scope_problems(facts, e):
    plan, out = e.get("plan"), []
    if not isinstance(plan, dict):
        return ["plan 이 없음"]
    lists = {k: plan.get(k) if isinstance(plan.get(k), list) else [] for k in ("sources", "verify_lists")}
    if len(set(map(str, lists["sources"]))) < MIN_SOURCES:
        out.append(f"볼 곳(sources)은 {MIN_SOURCES}개 이상. 하나에만 기대면 빈 곳을 알 수 없음")
    if not lists["verify_lists"]:
        out.append("견줄 목록(verify_lists)이 하나 이상 있어야 함. 볼 곳과 다른 출처로")
    if both := set(map(str, lists["sources"])) & set(map(str, lists["verify_lists"])):
        out.append("볼 곳과 견줄 목록에 같은 것이 있음: " + ", ".join(sorted(both)))
    if facts.scope_at is None and not str(e.get("note", "")).startswith(JUDGEMENT):
        out.append(f"첫 범위안의 note 는 '{JUDGEMENT}: '으로 시작해야 함(무엇을 만드나, 요구, 모델 자리, 필요한 자리)")
    return out


# ---------- 말로 알려 주기 ----------

def own_url(item, events):
    """그 항목만의 주소. 읽은 곳을 먼저 본다. 다른 항목과 같은 주소뿐이면 None(셋업 묶음이 무엇인지 가릴 수 없어 받지 않는다)."""
    seen = [(e["item"], e["source"], e["step"]) for e in events if e.get("step") in ("read", "collect", "rescue") and "item" in e]
    shared = {u for i, u, _ in seen if i != item}
    own = sorted((s != "read", u) for i, u, s in seen if i == item and u not in shared and URL_RE.match(u))
    return own[0][1] if own else None


def heads_up(events):
    """고르기와 멈추기에서 미리 알릴 것. 막지 않는다. 다 끝난 뒤 셋업에서 거절되면 읽기와 멈추기를 다시 해야 한다(#295)."""
    if where(events).phase not in ("pick", "stop"):
        return []
    picked = {i: slot for i, slot in _Facts(events).decided.items() if slot}
    out = []
    if same := [i for i in picked if own_url(i, events) is None]:
        out.append(f"다른 항목과 같은 주소만 있는 고른 것: {_some(same)}. 셋업에 넣을 것이면 멈추기 전에 그 항목만의 공식 페이지를 열어 read 를 더하기")
    names = asked_slots(events)
    first = next(iter(names))
    ways = {e["item"] for e in events if e.get("step") == "collect" and e.get("slot") == first} | {i for i, slot in picked.items() if slot == first}
    if first in picked.values() and len(ways) < 2:
        out.append(f"{_slot_words(names)[3]}에서 하나만 봄. 다른 것을 더 찾아 견준 뒤 고르기")
    last = {e["item"]: e for e in events if e.get("step") == "pick"}
    if bare := [i for i in picked if NO_QUOTE in str(last[i].get("note", ""))]:
        out.append(f"{NO_QUOTE}으로 남은 고른 것: {_some(bare)}. 원문 문장을 봤으면 quote 를 넣어 pick 을 다시 넣기")
    return out


def bare_slots(events):
    """모으는 동안 미리 알릴 것: 아직 후보도 고른 것도 까닭도 없는 자리. 끝에 가서야 알면 처음부터 다시 돌아야 한다."""
    have = {e.get("slot") for e in events if e.get("step") == "collect"}
    return [k for k in _Facts(events).empty_slots() if k not in have]


def kind_line(events):
    """범위안과 함께 보일 종류 한 줄과, 고쳤을 때 다시 묻지 않고 적는 법."""
    plan = next((e["plan"] for e in reversed(events) if e.get("step") == "scope"), {})
    return (f"범위안과 함께 보일 종류: {told(plan.get('project_types'))}, {source(events)}. 고를 수 있는 것: {told(KINDS)}. 사람이 종류만 고치면 다시 묻지 않는다: "
            "project_types 를 고친 범위안(열에 없다고 하면 빈 목록, reason 에 사람이 한 말)과 scope-ok(quote 에 같은 말)를 한 번에 이어 넣는다.")


def guide(events):
    """지금 할 일을 글로. 어떤 AI 든 이것만 읽고 다음 한 걸음을 할 수 있어야 한다."""
    state = where(events)
    if state.done:
        return "조사 끝. 남은 일 없음. 이제 지도와 셋업을 만들 수 있음. 사람에게는 이미 있는 비슷한 프로젝트와 무엇이 다른지부터 말한다."
    key, name, what, example = PHASES[ORDER.index(state.phase)]
    if (names := asked_slots(events)) is not SLOTS:
        for now, then in zip(_slot_words(SLOTS), _slot_words(names)):
            what = what.replace(now, then)
        example = [{**x, "slot": next(iter(names))} if x.get("slot") == next(iter(SLOTS)) else x for x in example]
    later = [NAMES[k] for k in ORDER[ORDER.index(key) + 1:]]
    lines = [f"지금 할 일: {name} ({ORDER.index(key) + 1}/{len(ORDER)})", "", what, "", "남은 것:"]
    lines += [f"- {t}" for t in state.todo]
    if state.phase == "confirm":
        lines += ["", kind_line(events)]
    if early := heads_up(events):
        lines += ["", "미리 알림(막지는 않음):", *(f"- {t}" for t in early)]
    if state.phase in ("collect", "filter", "sample", "crosscheck", "read") and (bare := bare_slots(events)):
        lines += ["", f"아직 후보가 없는 자리 {len(bare)}개: " + ", ".join(f"{SLOT_NO[k]} {k}({ALL_SLOTS[k]})" for k in bare)
                  + ". 지금 찾아 collect 로 더하면 됨. 끝낼 때는 자리마다 고른 것이나 까닭이 있어야 함"]
    lines += ["", "넣을 꼴:", "```json", *(json.dumps(x, ensure_ascii=False) for x in example), "```",
              "seq·run·at 은 적지 않는다. 모으기의 번호도 적지 않으면 붙여 준다."]
    if later:
        lines.append("그다음: " + " → ".join(later))
    return "\n".join(lines)


# ---------- 파일 ----------

def read_events(path):
    """기록 파일의 사건들. 없는 파일은 빈 기록. 깨진 줄이 있으면 Refused."""
    if not os.path.exists(path):
        return []
    rows = load(path)
    if bad := [f"{no}줄: {err}" for no, ev, err in rows if ev is None]:
        raise Refused(["기록 파일이 깨짐: " + "; ".join(bad[:5])])
    return [ev for _, ev, _ in rows]


def append(path, new, run=None, by="ai:모름", kept=None, tool=False):
    """파일에 붙이고 (전체 기록, 넣은 사건들). 거절이면 파일을 건드리지 않는다."""
    events = read_events(path)
    run = events[0]["run"] if events else run
    if not run:
        raise Refused(["새 기록에는 조사 이름이 있어야 함"])
    made, added = submit(events, new, run, by, kept=kept, tool=tool)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in added))
    return made, added


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.steps", description="조사 순서: 다음 할 일과 사건 넣기")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("next", help="다음에 할 일").add_argument("record")
    p = sub.add_parser("add", help="사건 넣기")
    p.add_argument("record")
    p.add_argument("events", help="사건 JSON 파일. - 면 표준 입력")
    p.add_argument("--run", help="새 기록의 조사 이름")
    p.add_argument("--by", default="ai:모름", help="누가 정했나(ai:모델(판))")
    a = ap.parse_args(argv)
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        if a.cmd == "next":
            print(guide(read_events(a.record)))
            return 0
        if a.events == "-":
            new = json.load(sys.stdin)
        else:
            with open(a.events, encoding="utf-8") as f:
                new = json.load(f)
        made, added = append(a.record, new, a.run, a.by)
        print("\n".join(filter(None, [f"넣음 {len(added)}개. " + where_line(made), kind_changed(new, made), values_erased(new, added), notes_to_fix(made, added)])))
        return 0
    except Refused as e:
        print("넣지 않음:\n" + "\n".join(f"- {p}" for p in e.problems), file=sys.stderr)
        return 1
    except (OSError, ValueError) as e:
        print(f"파일을 읽을 수 없음: {type(e).__name__}", file=sys.stderr)
        return 2


def where_line(events):
    state = where(events)
    if state.done:
        return "조사 끝"
    return "\n".join([f"다음: {NAMES[state.phase]} - {' / '.join(state.todo)}", *([kind_line(events)] if state.phase == "confirm" else []), *(f"미리 알림: {t}" for t in heads_up(events))])


if __name__ == "__main__":
    sys.exit(main())
