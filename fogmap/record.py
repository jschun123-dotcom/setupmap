"""조사 기록 형식: JSON Lines, 한 줄에 사건 하나. 한 파일은 조사 한 번(run 하나).

모든 사건에 들어가는 칸
- seq: 파일 순서대로 1, 2, 3 … (빠짐·겹침·뒤바뀜 없이)
- run: 조사 한 번의 이름. 파일 안에서 모두 같아야 함
- step: 단계(STEPS)
- result: 결과
- by: 누가 정했나. "rule:규칙이름", "ai:모델(판)", "human:누구" 중 하나
- source: 출처(주소, 목록 이름, 파일). 비어 있지 않은 글
- at: 실제 있는 날짜 또는 날짜와 시각(ISO 8601, 예 2026-12-15, 2026-12-15T10:30)

단계마다 더 들어가는 칸은 STEP_RULES. NEEDS_REASON의 사건과 두 번째부터의 범위안(바꾼 범위안)에는
reason(비어 있지 않은 글)이 꼭 있어야 한다.
"""

import json
import re

STEPS = {
    "scope": "범위안(목적, 볼 곳, 검증 목록, 멈춤 기준, 이름만 아는 곳). 바꾸면 새 scope와 reason",
    "collect": "모으기. 항목에 번호를 붙임. 검색에서 나온 후보면 query에 그 검색어(어느 볼 곳(from)의 어느 검색어에서 나왔나, "
               "이슈 #77). 없어도 됨(옛 기록)",
    "filter": "거르기. stage(1부터)마다 통과/버림",
    "sample": "버린 쪽 표본 다시 보기(right-drop/wrong-drop). 표본 페이지를 열지 못했으면 open-failed(판정 아님, "
              "note에 무엇이 안 됐나). 본 수·잘못 버림에 들지 않고 '열지 못함'으로 따로 셈",
    "crosscheck": "다른 목록과 맞춰 보기. 목록의 한 줄(entry, 구분 번호 entry_id)이 우리 후보에 있나. "
                  "subsets에 그 줄이 속한 조건(예 '10판 이상')",
    "rescue": "되살리기. 버린 항목이나 다른 목록에서 새로 찾은 항목(list, entry_id로 어느 줄인지)",
    "assign": "읽기 맡김(worker, order: 맡긴 순서)",
    "read": "읽음 표시(order: 실제로 읽은 순서). 열었으나 글을 못 읽었으면 result no-text(PDF 글을 못 뽑음 등), "
            "연결이 안 됐으면 open-failed. 이 둘은 읽음으로 세지 않음",
    "skip": "안 읽기로 함(reason에 안 읽은 이유: 예산 끝, 우선순위, 분야 부품 글로만 봄 등). 세기의 '안 읽음' 이유별 줄로 감",
    "judge": "판정(쓸모 있음/없음, reason에 판정 이유). 같은 조사에서 먼저 읽음 표시가 있어야 함",
    "human": "사람 개입(범위 고침, '이것도 있잖아', 다시 지시). by가 human:인 것만 사람 개입으로 셈. "
             "사람이 자리에 없어 범위 확인을 건너뛰면 result scope-unconfirmed, by는 ai:/rule:, reason에 이유. "
             "에이전트 입구(MCP 툴)로 맡겨진 조사면 by는 AGENT_ENTRY_BY(rule:agent-entry). "
             "사람이 아닌 지시(총괄·다른 AI의 지시문)는 by를 ai:누구로",
    "pick": "쓸 것을 고름(result picked, reason에 고른 이유, slot에 무엇의 자리에 쓰나). 고르지 않기로 했거나 "
            "고른 것을 빼면 result unpicked와 reason(고치지 않고 더함). 쓸모 있음으로 판정하고 고르지 않은 것마다 꼭 있어야 함"
            "(NOT_PICKED_RULE_FROM부터, 이슈 #105). 지금 고른 것은 항목마다 마지막 pick이 picked인 것",
    "stop": "멈춤. result는 stopped, reason에 멈춘 이유. 고른 것이 없는 자리는 closed에 {자리: '필요 없음: 까닭' 또는 '못 찾음: 까닭'}",
    "directive": "사람의 추가 지시(이슈 #81). 지시 파일 한 줄마다 사건 하나: result add-source(볼 곳 더하기), "
                 "add-query(검색어 더하기), recheck(이 항목 다시 보기), drop-source(이 볼 곳 빼기). value에 무엇을, "
                 "by는 human:(사람이 더함), source에 지시 파일. 바로 다음 범위안(scope)이 받아야 함(fogmap.directive)",
    "order": "읽을 차례를 무엇이 정했나(이슈 #607, 도구만 적음). result는 judge-model(서버의 판정 모델) 또는 by-words(판정 모델 없이, "
             "reason에 까닭). 언제든 되고 멈춤 뒤도 됨. 세기는 이 사건을 세지 않음",
    "target": "설치 대상 확인(이슈 #72). 고른 항목을 묶음에 담을 때 설치·실행할 것의 온전한 이름(target: npm은 범위 "
              "포함 이름, 이미지는 저장소 전체 경로)을 공식 주소(source)에서 확인함. result confirmed. 환경 묶음이 설치·실행 "
              "대상의 근거로 받는 것은 이 사건뿐(이름·이유·덧붙임 글은 아님). 앞 사건은 고치지 "
              "않고 덧붙임(멈춤 뒤도 됨). 세기는 이 사건을 세지 않음(숫자가 바뀌지 않음)",
}

# 단계별: 결과로 쓸 수 있는 값(None이면 비어 있지 않은 글), 꼭 있어야 하는 칸
STEP_RULES = {
    "scope": (None, ["plan"]),
    "collect": ({"candidate"}, ["item", "name"]),
    "filter": ({"pass", "drop"}, ["item", "stage"]),
    "sample": ({"right-drop", "wrong-drop", "open-failed"}, ["item"]),
    "crosscheck": ({"found", "missing"}, ["list", "entry"]),
    "rescue": ({"rescued"}, ["item"]),
    "assign": ({"assigned"}, ["item", "worker"]),
    "read": ({"read", "no-text", "open-failed"}, ["item"]),
    "skip": ({"skipped"}, ["item"]),
    "judge": (None, ["item", "useful"]),
    "human": (None, []),
    "pick": ({"picked", "unpicked"}, ["item"]),
    "stop": ({"stopped"}, []),
    "directive": ({"add-source", "add-query", "recheck", "drop-source"}, ["value"]),
    "order": ({"judge-model", "by-words"}, []),
    "target": ({"confirmed"}, ["item", "target"]),
}

# 칸 자료형 표. 이 표에 있는 칸은 사건에 있으면 늘 이 자료형이어야 한다(검사가 이 표로 본다).
# 자료형 이름
#   pos_int     1 이상의 정수(불리언·글·null 안 됨)      nonneg_int  0 이상의 정수
#   text        비어 있지 않은 글                         bool        true/false
#   number      수(불리언 아님)
#   date        달력에 있는 날짜(시각)                     by          rule:/ai:/human: 로 시작하는 글
#   text_list   글 목록(빈 목록 가능, 글마다 비어 있지 않음)
#   text_list1  글이 하나 이상 있는 글 목록
#   text_set    겹치지 않는 글 목록(빈 목록 가능)
#   plan        범위안 객체(PLAN_TYPES 표로 다시 봄)
#   slot        고른 것의 자리(ALL_SLOTS 가운데 하나)
#   slot_set    자리 묶음의 수(SLOT_SETS 의 열쇠)
#   kinds       프로젝트의 종류 목록(kinds.KINDS 의 열쇠, 겹치지 않게, 빈 목록 가능)
#   closed      고른 것 없이 끝맺은 자리들 {자리: "필요 없음: 까닭" 또는 "못 찾음: 까닭"}
FIELD_TYPES = {
    "seq": "pos_int", "run": "text", "result": "text", "by": "by", "source": "text", "at": "date",
    "item": "pos_int", "stage": "pos_int", "order": "nonneg_int", "useful": "bool",
    "reason": "text", "name": "text", "worker": "text", "list": "text", "entry": "text", "entry_id": "text",
    "quote": "text", "note": "text", "scale": "text",
    "query": "text",      # 후보가 나온 검색어(collect, 이슈 #77). 없어도 됨
    "from": "text_list1", "subsets": "text_set", "editions": "nonneg_int", "plan": "plan",
    "slot": "slot",
    "value": "text",      # 추가 지시가 더하거나 빼는 것(directive, 이슈 #81)
    "rank_score": "number",      # 도구가 매긴 순위 점수(collect, 옮긴 기록, 이슈 #98). 버린 이유가 아님. 없어도 됨
    "target": "text",            # 설치 대상 확인(step target)의 온전한 이름
    "closed": "closed",          # 멈출 때 고른 것이 없는 자리와 까닭(stop). 없어도 됨(옛 기록)
    "slot_set": "slot_set",      # 이 기록이 쓰는 자리의 묶음(첫 scope, 도구가 적음, 이슈 #439). 없으면 묶음을 적기 전의 기록
    "from_memory": "bool",       # 찾기 전에 모델이 이미 알던 이름인가(collect, 의도 원칙 6). 없으면 적지 않은 것(옛 기록)
}
# 고른 것의 자리(pick의 slot 칸 값, 없어도 됨: 자리를 적기 전 기록). 지금의 열여덟(결정 096, 132). 자리를 바꾸는 곳은 여기 하나다.
# 이름, 번호, 차례는 웹의 묶음 3(service/db/migrations/0045_infra_slots.sql)과 같고, 같은지는 tests/test_steps.py 가 본다.
SLOTS = {"practice": "일하는 방식", "method": "알고리즘·모델·연구 방법", "principle": "다른 분야의 같은 원리·비AI 해결책", "data": "데이터",
         "tool": "라이브러리", "model": "사전학습 모델", "skill": "스킬·MCP", "infra": "인프라",
         "platform": "도는 바탕", "outside": "바깥 서비스", "settings": "설정과 비밀값의 이름", "kept_at": "남겨 둘 곳", "metric": "평가지표·기준선",
         "service": "비슷한 서비스·선례", "license": "라이선스·비용·보안", "concept": "꼭 알아야 할 개념", "architecture": "아키텍처",
         "standard": "표준과 파일 형식"}
INFRA_KEYS = ("platform", "outside", "settings", "kept_at")      # 인프라의 아래 항목. 열넷에는 없던 자리(2026-12-26, 결정 132). 하나라도 적힌 기록은 열여덟
NEW_KEYS = ("practice", "architecture", "standard")      # 열둘에는 없던 자리. 하나라도 적힌 기록은 열넷
# 이름만으로는 무엇을 찾을지 알기 어려운 자리의 뜻. 조사하는 AI 에게 줄 때만 쓴다. 웹의 m03_scope/slots.py MEANS 와 같다
MEANS = {
    "platform": "만든 것이 도는 운영체제와 그 판, 칩(CPU, GPU)의 종류. 소스 저장소와 공개 문서에 적힌 것",
    "outside": "만든 것이 돌면서 인터넷으로 닿는 남의 서비스와 API. 소스 저장소와 공개 문서에 적힌 것",
    "settings": "켜기 전에 정할 환경 변수와 설정 열쇠의 이름. 이름과 쓰임만 적고 값은 예시 값이라도 적지 않음",
    "kept_at": "만든 것이 설정, 로그, 임시 파일을 두는 폴더",
}
# 자리가 열넷이던 때(2026-12-24 ~ 12-26, 도구 0.5 ~ 0.7)
FOURTEEN_SLOTS = {k: name for k, name in SLOTS.items() if k not in INFRA_KEYS}
# 자리가 열둘이던 때(2026-12-24 앞). process 가 practice 와 standard 로 나뉘었다. 그때의 기록은 이대로 세고 보인다
TWELVE_SLOTS = {"process": "진행 방법론·표준", **{k: name for k, name in FOURTEEN_SLOTS.items() if k not in NEW_KEYS}}
ALL_SLOTS = {"process": TWELVE_SLOTS["process"], **SLOTS}      # 어느 때의 기록이든 쓸 수 있는 열쇠
SLOT_SETS = {len(TWELVE_SLOTS): TWELVE_SLOTS, len(FOURTEEN_SLOTS): FOURTEEN_SLOTS, len(SLOTS): SLOTS}      # 기록에 적는 묶음(slot_set). 자리를 바꿀 때 앞의 것은 지우지 않는다
# 웹의 자리 번호. 늘리기만 하고 다시 쓰지 않는다
SLOT_NO = {**{key: no for no, key in enumerate(TWELVE_SLOTS, 1)}, "architecture": 13, "practice": 14, "standard": 15,
           "platform": 16, "outside": 17, "settings": 18, "kept_at": 19}
# 자리가 넷이던 때(2026-12-23 앞)의 이름과 차례. 그때의 기록은 이대로 세고 보여, 이미 만든 묶음과 증명이 바뀌지 않음
OLD_SLOTS = {"data": "데이터", "method": "방법·모델", "tool": "도구", "metric": "평가지표"}
CLOSED_RE = re.compile(r"^(필요 없음|못 찾음): *\S")
PLAN_TYPES = {
    "purpose": "text", "sources": "text_list1", "verify_lists": "text_list", "stop_rule": "text",
    "unexplored": "text_list", "scope_stage": "pos_int", "seed_sources": "text_list",
    "excluded_on_purpose": "text_list", "not_reproduced": "text",
    "useful_rule": "text",       # 쓸모 판정 기준(10단계 판정이 따르는 기준, 찾기 전에 적음). 없어도 됨
    "same_origin_lists": "text_list",  # 검증 목록 중 볼 곳과 구조상 같은 원천을 담은 것(verify_lists 안 이름). 없어도 됨
    "queries": "text_list",      # 사람이 더하라고 한 검색어(추가 지시 add-query를 받은 것, 이슈 #81). 없어도 됨
    "recheck": "text_list",      # 사람이 다시 보라고 한 항목("조사이름#번호" 등, 추가 지시 recheck를 받은 것). 없어도 됨
    "project_types": "kinds",    # 무엇을 만드나(결정 116). 첫 범위안에는 도구가 낱말 규칙의 짐작을 적고, 사람이 고치면 그 값. 없으면 짐작 못 함
    "converted_from": "text",    # 다른 조사 도구의 기록을 옮긴 것이라는 표시(도구 이름과 판, 이슈 #98). fogmap.convert만 적음
}
# 옮긴 기록에서만 더 쓸 수 있는 결과. open-unknown: 주소를 열려 한 것만 남고 성공했는지는 도구가 남기지 않음(읽음으로 세지 않음).
# 우리 조사 기록은 성공 여부를 알므로 쓸 수 없고, DB(읽기 결과 셋)에도 자리가 없음
CONVERTED_RESULTS = {"read": {"open-unknown"}}
CONVERT_BY = "rule:fogmap.convert"      # converted_from이 있는 범위안의 by는 글자 그대로 이것이어야 함(검사 E_CONVERTED_BY)
# 에이전트 입구(MCP 툴 등 다른 프로그램이 조사를 맡김)라 사람이 없어 범위 확인을 건너뛴 사건(human scope-unconfirmed)의 by.
# 사람이 없어서가 아니라 입구가 그래서 건너뛴 것이라 이 표시가 있는 조사는 자율 집계에서 통째로 빼고 따로 셈
# (fogmap.autonomy.tally, PR #210 검토 2/2 지적 1)
AGENT_ENTRY_BY = "rule:agent-entry"
AGENT_ENTRY_REASON = "확인 없이 진행(에이전트 입구): 다른 프로그램이 MCP 툴로 조사를 맡겨 범위안을 보여 줄 사람이 없음"
PLAN_FIELDS = ["purpose", "sources", "verify_lists", "stop_rule", "unexplored"]   # 범위안에 꼭 있어야 하는 칸
COMMON_FIELDS = ["seq", "run", "step", "result", "by", "source", "at"]
NEEDS_REASON = {("filter", "drop"), ("rescue", "rescued"), ("stop", "stopped"), ("pick", "picked"), ("pick", "unpicked"),
                ("skip", "skipped"), ("human", "scope-unconfirmed"), ("order", "by-words")}


def ordered_by(events):
    """(판정 모델이 읽을 차례를 정했나, 사람이 읽을 한 줄). 그것을 적기 전의 기록이면 None."""
    found = [e for e in events if e.get("step") == "order"]
    if any(e.get("result") == "judge-model" for e in found):
        return True, "판정 모델이 읽을 차례를 정함"
    return (False, f"판정 모델 없이 돎: {found[-1].get('reason')}") if found else None
# 이때부터 시작한 기록은 판정하고 고르지 않은 항목(쓸모 있음·없음 모두)마다 이유가 있어야 함(결정 025, 이슈 #105). 앞서 시작한 기록은 경고만
NOT_PICKED_RULE_FROM = "2026-12-16T16:00+09:00"
# 다른 조사 이력(같은 목적으로 다른 도구가 남긴 기록, 이슈 #108)의 목록 이름 앞머리. crosscheck·rescue의 list와 범위안 verify_lists에 씀(fogmap.history)
HISTORY_PREFIX = "다른 조사 이력: "
BY_RE = re.compile(r"^(rule|ai|human):\S")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?(Z|[+-]\d{2}:\d{2})?)?$")


def _said_slots(events):
    """기록에 적힌 자리의 열쇠들(모으기와 고르기의 slot, 멈춤의 closed)."""
    return {e["slot"] for e in events if isinstance(e.get("slot"), str)} | {k for e in events for k in e.get("closed") or {}}


def _written_set(events):
    """첫 범위안에 적힌 묶음. 묶음을 적기 전의 기록이면 None."""
    return next((SLOT_SETS.get(e.get("slot_set")) for e in events if e.get("step") == "scope"), None)


def _newer(said):
    """묶음을 적지 않은 기록에서, 적힌 열쇠로 알 수 있는 열둘 뒤의 묶음. 없으면 None."""
    return SLOTS if said & set(INFRA_KEYS) else FOURTEEN_SLOTS if said & set(NEW_KEYS) else None


def slots_of(events):
    """이 기록이 쓰는 자리 {열쇠: 이름}. 적힌 묶음이 먼저다. 적기 전의 기록은 인프라의 아래 항목이 있으면 지금의 열여덟,
    NEW_KEYS 가 있으면 열넷, 없고 넷 밖의 것이 있거나 자리를 끝맺었으면 열둘, 그 밖은 옛 네 자리."""
    if written := _written_set(events):
        return written
    said = _said_slots(events)
    if newer := _newer(said):
        return newer
    return TWELVE_SLOTS if any(e.get("closed") for e in events) or said & set(TWELVE_SLOTS) - set(OLD_SLOTS) else OLD_SLOTS


def asked_slots(events):
    """이 기록을 이어서 할 때 끝맺어야 할 자리. 묶음을 적지 않고 시작한 기록은 무엇을 모았든 그때의 열둘이다(새 열쇠를 적었으면 그 열쇠가 있던 때의 것). 아직 범위안이 없으면 지금의 열여덟."""
    if written := _written_set(events):
        return written
    started = any(e.get("step") == "scope" for e in events)
    return (_newer(_said_slots(events)) or TWELVE_SLOTS) if started else SLOTS


def closed_slots(events):
    """고른 것 없이 끝맺은 자리 {열쇠: 까닭}, 자리 차례. 뒤의 말이 앞의 말을 덮고, 지금 고른 것이 있는 자리는 뺀다."""
    said, last = {}, {}
    for e in events:
        if e.get("step") == "stop":
            said.update(e.get("closed") or {})
        elif e.get("step") == "pick":
            last[e.get("item")] = e.get("slot") if e.get("result") == "picked" else None
    return {k: said[k] for k in ALL_SLOTS if k in said and k not in last.values()}


def recalled(events):
    """찾기 전에 모델이 이미 알던 이름이라고 적힌 항목 번호들(의도 원칙 6)."""
    return {e["item"] for e in events if e.get("step") == "collect" and e.get("from_memory") is True}


def directive_taken(kind, value, plan):
    """범위안(plan)이 추가 지시 하나(directive의 result, value)를 받았나(이슈 #81). 기록 검사와 fogmap.directive가 같이 씀.
    add-source: plan.sources에 있음 / drop-source: sources에 없고 excluded_on_purpose에 있음 /
    add-query: plan.queries에 있음 / recheck: plan.recheck에 있음. 볼 곳 더하기는 excluded_on_purpose에 없어야 함"""
    if not isinstance(plan, dict):
        return False

    def lst(k):
        v = plan.get(k)
        return v if isinstance(v, list) else []
    if kind == "add-source":       # 앞에서 뺀 볼 곳을 다시 더하면 빼기 목록에서도 지워야 받은 것(검토 1/2 지적 2)
        return value in lst("sources") and value not in lst("excluded_on_purpose")
    if kind == "drop-source":
        return value not in lst("sources") and value in lst("excluded_on_purpose")
    if kind == "add-query":
        return value in lst("queries")
    if kind == "recheck":
        return value in lst("recheck")
    return False


def load(path):
    """기록 파일을 읽어 (줄 번호, 사건 또는 None, 읽기 오류) 목록으로 돌려준다."""
    rows = []
    with open(path, encoding="utf-8") as f:
        for no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError as e:
                rows.append((no, None, str(e)))
                continue
            if not isinstance(ev, dict):
                rows.append((no, None, "사건이 객체가 아님"))
                continue
            rows.append((no, ev, None))
    return rows


def dump(events, path):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for ev in events:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")


class Builder:
    """seq를 1부터 차례로 붙이며 사건을 쌓는 도우미."""

    def __init__(self, run):
        self.run = run
        self.events = []

    def add(self, step, result, by, source, at, **fields):
        ev = {"seq": len(self.events) + 1, "run": self.run, "step": step,
              "result": result, "by": by, "source": source, "at": at}
        ev.update(fields)
        self.events.append(ev)
        return ev
