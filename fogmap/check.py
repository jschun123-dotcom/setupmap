"""기록 검사: 기록을 믿고 셀 수 있는지 본다. 문제가 하나라도 있으면 세지 않는다.

문제 코드
- E_JSON       줄이 JSON 객체가 아님
- E_FIELD      꼭 있어야 하는 칸이 없거나 비어 있음, 글이어야 하는 칸이 글이 아님
- E_FIELD_UNKNOWN 표(FIELD_TYPES, PLAN_TYPES)에 없는 칸 이름(오타 등)
- E_STEP       모르는 단계, 그 단계에 쓸 수 없는 결과, 칸 모양이 틀림
- E_RUN        한 파일에 조사 이름(run)이 둘 이상
- E_NO_REASON  이유 없는 버림·되살림·멈춤·고름·고름 빼기, 이유 없이 바꾼 범위안
- E_NO_SOURCE  출처 없는 사건(빈 글, 글이 아닌 값 포함)
- E_NO_DATE    날짜 없는 사건, 날짜 모양이 틀리거나 달력에 없는 날짜
- E_BY         누가 정했는지(rule:/ai:/human:)가 없거나 모양이 틀림
- E_SEQ_GAP    사건 번호(seq)가 빠짐(1부터 시작하지 않는 것 포함)
- E_SEQ_DUP    사건 번호(seq)가 겹침
- E_SEQ_ORDER  사건 번호가 파일 순서와 다름
- E_ITEM_GAP   항목 번호가 1부터 빠짐없이 이어지지 않음
- E_ITEM_DUP   같은 항목 번호를 두 번 붙임
- E_ITEM_UNKNOWN 붙인 적 없는 항목 번호를 씀
- E_UNREAD     읽기를 맡겼는데 읽음 표시(read, 못 읽음·열기 실패 포함)도 안 읽음(skip, 이유 있음)도 없음(번호 검사)
- E_SCOPE_LATE 범위안(scope)을 모으기보다 먼저 적지 않음
- E_AT_ORDER   시각(at)이 앞 사건보다 이른 때(번호 순서와 시각 순서가 어긋남. 끝에 한꺼번에 지어 적은 흔적)
- E_AT_FUTURE  시각(at)이 기록 파일을 저장한 때보다 미래(check_file·count_file이 파일 저장 시각을 넘길 때만)
  날짜만 있는 시각은 날짜끼리 비교한다(공상과학 변환 기록처럼 날짜뿐인 기록이 걸리지 않게).
  시각끼리는 UTC로 바꿔 비교한다(시간대 없는 시각은 이 PC 시각으로 봄). 서머타임이 끝나 같은 현지 시각이
  두 번 오는 때에도 실제로 거꾸로 간 것을 잡는다. 날짜끼리 비교할 날짜는 이 PC의 현지 날짜
- 사건 사이 관계 규칙(RELATION_RULES 표): E_JUDGE_UNREAD, E_PICK_UNREAD, E_SAMPLE_UNDROPPED,
  E_RESCUE_REF, E_CROSS_NO_ITEM, E_SKIP_READ(앞에서 읽은 항목을 안 읽음으로 적음),
  E_SCOPE_UNCONFIRMED(사람 확인을 건너뛴 사건을 사람이 한 것으로 적음, 범위안 바로 뒤가 아닌 곳에 적음),
  E_SCOPE_CHANGE_UNCONFIRMED(바꾼 범위안(두 번째부터의 scope, by가 human:이 아님) 바로 다음 사건이 사람 확인(by가
  human:인 human 사건)도 확인 건너뜀(human scope-unconfirmed)도 아닌데 모으기(collect)를 함. 늦은 확인은 인정 안 함. 바꾼 범위안마다 한 번만 남김.
  처음 범위안에는 쓰지 않음(이슈 #65)),
  E_DIRECTIVE_BY(사람의 추가 지시(directive)인데 by가 human:이 아님, 이슈 #81)
- E_DIRECTIVE_NOT_TAKEN 추가 지시(directive)를 바로 다음 범위안(scope)이 받지 않음, 지시(이어진 지시들) 바로 다음 사건이
  범위안이 아님, 또는 지시 뒤에 범위안이 없음
  (받았는지는 record.directive_taken: 볼 곳 더하기는 sources에, 빼기는 sources에서 빼고 excluded_on_purpose에,
  검색어는 plan.queries에, 다시 보기는 plan.recheck에. 이슈 #81)
- E_CONVERTED_BY 다른 도구 기록을 옮긴 표시(plan.converted_from)가 잘못됨: 변환 부품(by가 글자 그대로
  rule:fogmap.convert)이 아닌 것이 적음, 첫 범위안이 아닌 곳에 적음, 또는 옮긴 기록에 그 도구(ai:<converted_from>)가
  아닌 이가 적은 사건이 있음
- E_NOT_PICKED_NO_REASON 판정했으나 고르지 않았고 이유가 없는 항목(마지막 판정을 따름, 결정 025, 이슈 #105): 쓸모 있음인데
  고르지도(pick picked) 고르지 않은 이유를 적지도(pick unpicked와 reason) 않음, 또는 쓸모 없음인데 판정 이유도 pick의 이유도 없음.
  규칙 전에 시작한 기록(before_not_picked_rule)은 문제가 아니라 경고(warnings)
- 다른 조사 이력(list가 record.HISTORY_PREFIX로 시작, 이슈 #108): E_HISTORY_EARLY(우리 거르기와 버린 쪽 표본을 끝내기 전에 이력과 맞춰 봄.
  끝냈다 = 처음 모은 후보(collect)마다 범위 단계 1..scope_stage를 모두 통과했거나 그 안의 어느 단계에서 버렸거나 되살렸고,
  버린 쪽 표본: 지금 버림 상태인 항목(이력에서 되살린 것 빼고)이 10개를 넘으면 열어 확인한 표본(open-failed 빼고)이 10개 이상,
  10개 이하면 그 모두를 표본으로 보려 했고 확인한 것이 하나 이상. 먼저 보면 겹침이 범위가 맞았다는 근거가 되지 못함.
  처음 어긴 줄에 한 번만 알림), E_HISTORY_LEFT(우리 후보에 없다고 나온 이력 줄을 되살리지 않음),
  E_HISTORY_NO_FILTER(이력에서 되살린 항목을 그 뒤에 범위 단계마다 거르지 않음, 또는 거르기를 끝내기 전에 맡기기·읽기·판정·고름을 함.
  단계 안에서 버리면 그 뒤 단계는 없어도 됨.
  이력에 있다는 것만으로 범위 안에 넣지 않음)

다른 도구 기록용 완화(이슈 #98): 첫 범위안이 맞는 converted_from을 달고 있으면, 그 도구가 적은 사건(by가
ai:<converted_from>)에 한해 RELAXED_CONVERTED의 규칙은 문제로 세지 않고
relaxed 목록에 따로 담는다(명령은 그 수를 보임). 다른 도구는 열지 않은 주소도 답에 싣기 때문. 나머지 규칙은 그대로.
"""

import math
import os
from dataclasses import dataclass
from datetime import date, datetime, timezone

from .kinds import KINDS
from .record import (ALL_SLOTS, BY_RE, COMMON_FIELDS, CONVERT_BY, CONVERTED_RESULTS, DATE_RE, FIELD_TYPES, HISTORY_PREFIX, NEEDS_REASON,
                     CLOSED_RE, NOT_PICKED_RULE_FROM, PLAN_FIELDS, PLAN_TYPES, SLOT_SETS, STEP_RULES, directive_taken, load)


@dataclass
class Problem:
    code: str
    where: str
    message: str

    def __str__(self):
        return f"{self.code} {self.where}: {self.message}"


def is_text(v):
    return isinstance(v, str) and bool(v.strip())


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def valid_date(v):
    """모양과 달력이 모두 맞아야 함(2026-02-30은 틀림)."""
    if not (isinstance(v, str) and DATE_RE.match(v)):
        return False
    try:
        if "T" in v:
            datetime.fromisoformat(v.replace("Z", "+00:00"))
        else:
            date.fromisoformat(v)
    except ValueError:
        return False
    return True


def at_value(v):
    """비교용 (이 PC의 현지 날짜, UTC 시각 또는 None). 모양이 틀리면 None.
    시간대 없는 시각은 이 PC 시각으로 보고, 시각은 UTC로 바꿔 비교한다(현지 시각으로 바꾸고 시간대를 지우면
    서머타임이 끝나는 때 실제로 거꾸로 간 것을 놓침)."""
    if not valid_date(v):
        return None
    if "T" not in v:
        return date.fromisoformat(v), None
    local = datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone()
    return local.date(), local.astimezone(timezone.utc)


def as_utc(dt):
    """시간대 없는 datetime은 이 PC 시각으로 보고 UTC로."""
    return dt.astimezone(timezone.utc)


def local_text(dt):
    """보이는 글: 이 PC 현지 시각(분까지, 시간대 표시 없이)."""
    return dt.astimezone().replace(tzinfo=None).isoformat(timespec="minutes")


def file_written_at(path):
    """기록 파일을 마지막으로 저장한 때(이 PC 시각). 기록의 시각은 이보다 미래일 수 없다."""
    return datetime.fromtimestamp(os.path.getmtime(path))


def _text_list(v, need_one=False, unique=False):
    return (isinstance(v, list) and all(is_text(x) for x in v) and (not need_one or len(v) > 0)
            and (not unique or len(set(v)) == len(v)))


TYPE_CHECKS = {
    "pos_int": lambda v: is_int(v) and v >= 1,
    "nonneg_int": lambda v: is_int(v) and v >= 0,
    "text": is_text,
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v),
    "bool": lambda v: isinstance(v, bool),
    "date": valid_date,
    "by": lambda v: isinstance(v, str) and bool(BY_RE.match(v)),
    "text_list": _text_list,
    "text_list1": lambda v: _text_list(v, need_one=True),
    "text_set": lambda v: _text_list(v, unique=True),
    "plan": lambda v: isinstance(v, dict),
    "slot": lambda v: isinstance(v, str) and v in ALL_SLOTS,
    "kinds": lambda v: _text_list(v, unique=True) and set(v) <= set(KINDS),
    "slot_set": lambda v: type(v) is int and v in SLOT_SETS,
    "closed": lambda v: isinstance(v, dict) and all(k in ALL_SLOTS and isinstance(x, str) and CLOSED_RE.match(x) for k, x in v.items()),
}
TYPE_WORDS = {
    "pos_int": "1 이상의 정수", "nonneg_int": "0 이상의 정수", "text": "비어 있지 않은 글",
    "number": "수", "bool": "true/false", "date": "달력에 있는 날짜(ISO 8601)", "by": "rule:/ai:/human:로 시작하는 글",
    "text_list": "글 목록", "text_list1": "글이 하나 이상 있는 목록", "text_set": "겹치지 않는 글 목록",
    "plan": "범위안 객체",
    "slot": "자리 이름(" + ", ".join(ALL_SLOTS) + " 가운데 하나)",
    "kinds": "겹치지 않는 종류 목록(" + ", ".join(KINDS) + " 가운데서)",
    "slot_set": "자리 묶음의 수(" + ", ".join(map(str, SLOT_SETS)) + " 가운데 하나)",
    "closed": "{자리: '필요 없음: 까닭' 또는 '못 찾음: 까닭'}(자리는 " + ", ".join(ALL_SLOTS) + ")",
}
FIELD_CODES = {"seq": "E_SEQ_GAP", "source": "E_NO_SOURCE", "reason": "E_NO_REASON", "at": "E_NO_DATE", "by": "E_BY"}


def field_problems(ev):
    """칸 자료형 표(FIELD_TYPES, PLAN_TYPES)로 본 문제 [(코드, 메시지)]."""
    out = []
    for k in ev:
        if k != "step" and k not in FIELD_TYPES:
            out.append(("E_FIELD_UNKNOWN", f"표에 없는 칸 '{k}'(오타인지 확인, 새 칸이면 record.FIELD_TYPES에 더함)"))
    for k, t in FIELD_TYPES.items():
        if k in ev and not TYPE_CHECKS[t](ev[k]):
            out.append((FIELD_CODES.get(k, "E_FIELD"), f"'{k}'는 {TYPE_WORDS[t]}여야 함: {ev[k]!r}"))
    plan = ev.get("plan")
    if isinstance(plan, dict):
        for k in plan:
            if k not in PLAN_TYPES:
                out.append(("E_FIELD_UNKNOWN", f"범위안에 표에 없는 칸 '{k}'(오타인지 확인, 새 칸이면 record.PLAN_TYPES에 더함)"))
        for k in PLAN_FIELDS:
            if k not in plan:
                out.append(("E_FIELD", f"범위안에 '{k}' 없음"))
        for k, t in PLAN_TYPES.items():
            if k in plan and not TYPE_CHECKS[t](plan[k]):
                out.append(("E_FIELD", f"범위안 '{k}'는 {TYPE_WORDS[t]}여야 함: {plan[k]!r}"))
        same, lists = plan.get("same_origin_lists"), plan.get("verify_lists")
        if TYPE_CHECKS["text_list"](same) and TYPE_CHECKS["text_list"](lists):
            for k in same:
                if k not in lists:
                    out.append(("E_FIELD", f"범위안 same_origin_lists의 '{k}'가 verify_lists에 없음"))
    return out


class Seen:
    """관계 규칙이 보는, 지금 사건보다 앞에 나온 것들."""

    def __init__(self):
        self.read = set()        # 읽음 표시(result read)가 있는 항목
        self.tried = set()       # 마지막 맡기기 뒤 읽으려 한 항목(read 사건, 글 못 읽음·열기 실패 포함)
        self.skipped = set()     # 마지막 맡기기 뒤 이유를 적고 안 읽기로 한(skip) 항목
        self.dropped = set()     # 한 번이라도 버린(filter drop) 항목
        self.scope_stage = 1     # 마지막 범위안의 scope_stage(범위 정하기로 보는 거르기 단계 수)
        self.initial = set()     # 처음 모은(collect) 항목
        self.revived = set()     # 이력 아닌 곳에서 되살렸고 그 뒤 버리지 않은 항목
        self.from_hist = set()   # 다른 조사 이력에서 되살린 항목
        self.stages = {}         # 항목 -> {단계: 그 단계의 마지막 거르기 결과}
        self.sampled = set()     # 버린 쪽 표본으로 보려 한(열지 못함 포함) 항목
        self.confirmed = set()   # 버린 쪽 표본으로 열어 확인한(open-failed 아닌) 항목
        self.early_told = False  # E_HISTORY_EARLY를 이미 알렸나
        self.cross = {}          # 맞춰 본 줄 (목록, entry_id 또는 entry) -> (결과, 후보 번호 또는 None)
        self.items = set()       # 모으기·되살리기로 번호를 받은 항목
        self.scopes = 0          # 범위안(scope) 사건 수
        self.change_open = None  # 사람 확인·확인 건너뜀이 아직 없는 바꾼 범위안의 사건 번호(없으면 None)
        self.last_step = None    # 바로 앞 사건의 단계

    def update(self, step, ev, item):
        if step == "scope":
            self.scopes += 1
            stage = (ev.get("plan") or {}).get("scope_stage") if isinstance(ev.get("plan"), dict) else None
            if is_int(stage) and stage >= 1:
                self.scope_stage = stage
            by = ev.get("by")
            human_wrote = isinstance(by, str) and by.startswith("human:")
            self.change_open = ev.get("seq", "?") if self.scopes > 1 and not human_wrote else None
        elif step == "human" and self.change_open is not None and self.last_step == "scope":
            # 바꾼 범위안 바로 다음 사건일 때만 그 범위안의 확인·건너뜀으로 봄(늦은 확인은 다른 것에 대한 답일 수 있음)
            by = ev.get("by")
            if ev.get("result") == "scope-unconfirmed" or (isinstance(by, str) and by.startswith("human:")):
                self.change_open = None
        elif step == "collect":
            self.change_open = None      # 이미 문제로 남김(바꾼 범위안마다 한 번만)
        if step in ("collect", "rescue") and item:
            self.items.add(item)
            if step == "collect":
                self.initial.add(item)
            elif from_history(ev):
                self.from_hist.add(item)
            else:
                self.revived.add(item)
        if step == "sample" and item:
            self.sampled.add(item)
            if ev.get("result") != "open-failed":
                self.confirmed.add(item)
        elif step == "assign" and item:
            # 다시 맡기면 그 앞의 읽기 시도·건너뜀은 이번 맡김을 처리한 것이 아님
            self.tried.discard(item)
            self.skipped.discard(item)
        elif step == "read" and item:
            self.tried.add(item)
            if ev.get("result") == "read":
                self.read.add(item)
        elif step == "skip" and item and is_text(ev.get("reason")):
            self.skipped.add(item)
        elif step == "filter" and item:
            if is_int(ev.get("stage")):
                self.stages.setdefault(item, {})[ev["stage"]] = ev.get("result")
            if ev.get("result") == "drop":
                self.dropped.add(item)
                self.revived.discard(item)
        elif step == "crosscheck" and cross_key(ev):
            self.cross[cross_key(ev)] = (ev.get("result"), item)
        self.last_step = step

    def dropped_in_scope(self, item):
        return item not in self.revived and any(r == "drop" and s <= self.scope_stage for s, r in self.stages.get(item, {}).items())

    def settled(self, item):
        """범위 단계까지 거르기가 끝났나: 되살렸거나, 단계 안에서 버렸거나, 1..scope_stage를 모두 통과함."""
        got = self.stages.get(item, {})
        return (item in self.revived or self.dropped_in_scope(item)
                or all(got.get(s) == "pass" for s in range(1, self.scope_stage + 1)))


def cross_key(ev):
    """목록의 한 줄을 가리키는 (목록, 줄). 세기(count)와 같게 entry_id, 없으면 entry. 모양이 틀리면 None."""
    key = ev.get("entry_id") if "entry_id" in ev else ev.get("entry")
    if is_text(ev.get("list")) and is_text(key):
        return ev["list"], key
    return None


def _unread(ev, item, seen):
    if item and item not in seen.read:
        return f"항목 {item}은 앞에 읽음 표시가 없음"


def _skip_read(ev, item, seen):
    if item and item in seen.read:
        return f"항목 {item}은 앞에 읽음 표시가 있는데 안 읽음(skip)으로 적음"


def _scope_unconfirmed(ev, item, seen):
    if ev.get("result") != "scope-unconfirmed":
        return None
    if isinstance(ev.get("by"), str) and ev["by"].startswith("human:"):
        return "사람이 없어 범위 확인을 건너뛴 사건인데 by가 human:(사람이 한 일이 아님. ai: 또는 rule:로)"
    if not seen.scopes:
        return "범위 확인을 건너뛰었다는 사건이 범위안(scope)보다 먼저 옴"
    if seen.last_step != "scope":
        return f"범위 확인을 건너뛰었다는 사건이 범위안(scope) 바로 뒤가 아님(바로 앞 사건은 {seen.last_step}). 범위안을 적은 그 자리에서 남길 것"


def _scope_change_unconfirmed(ev, item, seen):
    if seen.change_open is not None:
        return (f"범위안을 바꾼 뒤(seq {seen.change_open}) 바로 다음에 사람 확인(by가 human:인 human 사건)도 확인 건너뜀"
                "(human scope-unconfirmed)도 없이 모으기 시작함. 바꾼 범위안 바로 뒤에 둘 중 하나를 남길 것")


def _undropped(ev, item, seen):
    if item and item not in seen.dropped:
        return f"항목 {item}은 앞에서 버린 적이 없는데 버린 쪽 표본에 들어감"


def _rescue_ref(ev, item, seen):
    if not any(k in ev for k in ("list", "entry_id", "entry")):
        if item and item not in seen.items:
            return f"항목 {item}은 처음 나온 번호(다른 목록에서 새로 들어옴)인데 근거(list와 entry_id 또는 entry)가 없음"
        return None              # 이미 있는 후보를 목록 없이 되살림(버린 것을 다시 봄)
    key = cross_key(ev)
    if key is None:
        return "되살린 근거에 목록(list)과 줄(entry_id 또는 entry)이 함께 있어야 함"
    if key not in seen.cross:
        return f"되살린 근거 {key[0]} {key[1]}은 앞에서 맞춰 본(crosscheck) 줄이 아님"
    result, found_item = seen.cross[key]
    if result == "found" and item and found_item != item:
        return f"되살린 근거 {key[0]} {key[1]}은 항목 {found_item}과 겹친 줄인데 되살린 항목은 {item}"


def _found_without_item(ev, item, seen):
    if ev.get("result") == "found" and "item" not in ev:
        return "겹쳤다(found)고 적었는데 어느 후보인지(item)가 없음"


def from_history(ev):
    """다른 조사 이력의 줄을 가리키는 사건인가."""
    return isinstance(ev.get("list"), str) and ev["list"].startswith(HISTORY_PREFIX)


def _history_early(ev, item, seen):
    if not from_history(ev) or seen.early_told:
        return None
    open_ = sorted(i for i in seen.initial - seen.from_hist if not seen.settled(i))
    dropped = [i for i in seen.stages if i not in seen.from_hist and seen.dropped_in_scope(i)]   # 이력에서 온 것은 표본 대상이 아님
    lack = []
    if open_:
        lack.append(f"범위 단계 {seen.scope_stage}까지 거르지 않은 처음 후보 {len(open_)}개({_short(open_[:10], len(open_))})")
    if len(dropped) > 10 and len(seen.confirmed) < 10:
        # 열지 못한 표본은 세지 않음: 다른 것을 더 뽑아 확인 10개를 채워야 함(스킬 6단계)
        lack.append(f"버린 쪽 표본 확인 {len(seen.confirmed)}개(열지 못함 {len(seen.sampled - seen.confirmed)}개는 안 셈, 지금 버린 {len(dropped)}개라 10개는 확인해야 함)")
    elif 0 < len(dropped) <= 10:
        # 10개 이하면 버린 것 모두를 보려 해야 함. 열지 못한 것은 대신 뽑을 것이 없어 그대로 두되 확인이 하나는 있어야 함
        untried = sorted(set(dropped) - seen.sampled)
        if untried or not seen.confirmed:
            lack.append(f"버린 쪽 표본: 지금 버린 {len(dropped)}개 가운데 보려 하지 않은 것 {len(untried)}개, 확인 {len(seen.confirmed)}개(버린 것이 10개 이하면 모두 보고 하나 이상 확인)")
    if lack:
        seen.early_told = True
        return "거르기와 버린 쪽 표본을 끝내기 전에 다른 조사 이력과 맞춰 봄: " + ", ".join(lack) + ". 이 줄부터 뒤의 이력 줄은 알리지 않음"


def _directive_by(ev, item, seen):
    by = ev.get("by")
    if not (isinstance(by, str) and by.startswith("human:")):
        return f"추가 지시는 사람이 더한 것인데 by가 {by!r}(human:누구 로)"


# 사건 사이 관계 규칙 표. (코드, 단계, 규칙 함수(사건, 항목 번호 또는 None, Seen) -> 문제 글 또는 None)
# 규칙 함수는 그 단계 사건마다, 그 사건보다 앞에 나온 것(Seen)만 보고 부른다.
# 테스트(tests/test_relations.py)는 이 표의 코드마다 잘못된 기록과 맞는 기록이 있는지 본다.
RELATION_RULES = [
    ("E_JUDGE_UNREAD", "judge", _unread),
    ("E_PICK_UNREAD", "pick", _unread),
    ("E_SAMPLE_UNDROPPED", "sample", _undropped),
    ("E_RESCUE_REF", "rescue", _rescue_ref),
    ("E_CROSS_NO_ITEM", "crosscheck", _found_without_item),
    ("E_SKIP_READ", "skip", _skip_read),
    ("E_SCOPE_UNCONFIRMED", "human", _scope_unconfirmed),
    ("E_SCOPE_CHANGE_UNCONFIRMED", "collect", _scope_change_unconfirmed),
    ("E_DIRECTIVE_BY", "directive", _directive_by),
    ("E_HISTORY_EARLY", "crosscheck", _history_early),
]


RELAXED_CONVERTED = {"E_PICK_UNREAD"}     # 옮긴 기록(plan.converted_from)에서 문제로 세지 않는 규칙


def gaps(sorted_nums, n=10):
    """1부터 마지막 번호까지 빠진 번호의 수와 앞 n개. 번호 범위 전체를 메모리에 만들지 않는다."""
    missing, shown, prev = 0, [], 0
    for x in sorted_nums:
        if x > prev + 1:
            missing += x - prev - 1
            k = prev + 1
            while k < x and len(shown) < n:
                shown.append(k)
                k += 1
        prev = x
    return missing, shown


def before_not_picked_rule(first, first_timed):
    """고르지 않은 이유 규칙(NOT_PICKED_RULE_FROM) 전에 시작한 기록인가. first: 첫 사건의 at, first_timed: 시각까지 있는 첫 at(없으면 None).
    시간대 없는 시각은 어느 PC에서 보든 규칙과 같은 시간대(한국)로 봄. 첫 사건이 규칙이 생긴 날의 날짜뿐이면 시각이 있는 첫 사건으로
    보고, 그런 것도 없으면 전으로 봄."""
    if first is None:
        return False
    rule = datetime.fromisoformat(NOT_PICKED_RULE_FROM)
    if "T" not in first and date.fromisoformat(first) != rule.date():
        return date.fromisoformat(first) < rule.date()
    at = first if "T" in first else first_timed
    if at is None:
        return True
    at = datetime.fromisoformat(at.replace("Z", "+00:00"))
    return (at if at.tzinfo else at.replace(tzinfo=rule.tzinfo)) < rule


def check_events(rows, written_at=None, relaxed=None, warnings=None):
    """rows: record.load 결과 또는 (줄 번호, 사건, None) 목록. 문제 목록을 돌려준다.
    written_at: 기록 파일을 저장한 때(datetime, 시간대 없으면 이 PC 시각). 주면 그보다 미래인 시각을 잡는다.
    relaxed: 목록을 주면 다른 도구 기록이라 봐준 것(RELAXED_CONVERTED)을 거기에 담는다.
    warnings: 목록을 주면 규칙이 생기기 전 기록이라 문제로 세지 않은 것을 거기에 담는다."""
    problems = []
    converted = None         # 옮긴 기록이면 그 도구의 by("ai:<converted_from>")
    by = None                # 지금 보는 사건의 by
    introduced = {}          # 항목 번호 -> 처음 붙인 곳
    assigned = {}
    seen = Seen()
    scope_count = 0
    run_name = None
    seq_seen = {}
    expected = 1             # 파일 순서대로 와야 할 다음 사건 번호
    order_reported = False
    first, first_timed = None, None      # 첫 사건의 at, 시각까지 있는 첫 at
    owing = {}               # 이유가 있어야 하는 판정(쓸모 있음, 이유 없는 쓸모 없음)이 마지막인 항목 -> (그 판정이 있는 곳, 쓸모)
    decided = set()          # 이유 있는 고름 결정(고름 또는 고르지 않음)이 있는 항목
    history_open = {}        # 우리 후보에 없다고 나왔고 되살리지 않은 이력 줄 -> 그 사건이 있는 곳
    history_unfiltered = {}  # 이력에서 되살리고 아직 거르지 않은 항목 -> 되살린 곳
    history_jumped = set()   # 거르기를 끝내기 전에 맡기기·읽기·판정·고름을 해 이미 알린 항목
    pending = []             # 아직 범위안이 받지 않은 추가 지시 (어디, 결과, 값)
    last_day, last_time = None, None    # 앞 사건들의 가장 늦은 현지 날짜와 UTC 시각(시각 순서 검사)
    written_utc = as_utc(written_at) if written_at is not None else None
    written_day = written_at.astimezone().date() if written_at is not None else None

    def add(code, where, msg):
        if converted and by == converted and code in RELAXED_CONVERTED:
            if relaxed is not None:
                relaxed.append(Problem(code, where, msg))
            return
        problems.append(Problem(code, where, msg))

    for no, ev, err in rows:
        where = f"{no}줄"
        if ev is None:
            add("E_JSON", where, err)
            continue
        seq, by = ev.get("seq"), ev.get("by")
        if is_int(seq):
            where = f"{no}줄(seq {seq})"

        for k in COMMON_FIELDS:
            if k not in ev:
                code = {"source": "E_NO_SOURCE", "at": "E_NO_DATE", "by": "E_BY"}.get(k, "E_FIELD")
                add(code, where, f"'{k}' 칸 없음")
        for code, msg in field_problems(ev):
            add(code, where, msg)
        if is_text(ev.get("run")):
            if run_name is None:
                run_name = ev["run"]
            elif ev["run"] != run_name:
                add("E_RUN", where, f"조사 이름이 다름: {ev['run']!r}(처음 {run_name!r})")

        if is_int(seq) and seq >= 1:
            if seq in seq_seen:
                add("E_SEQ_DUP", where, f"seq {seq}가 {seq_seen[seq]}와 겹침")
            else:
                seq_seen[seq] = where
                if seq < expected and not order_reported:
                    add("E_SEQ_ORDER", where, f"seq {seq}가 앞선 번호보다 뒤에 옴")
                    order_reported = True
                expected = max(expected, seq + 1)

        at = at_value(ev.get("at"))
        if at is not None:
            first = first or ev["at"]
            first_timed = first_timed or (ev["at"] if "T" in ev["at"] else None)
            day, t = at
            if (last_day is not None and day < last_day) or (t is not None and last_time is not None and t < last_time):
                before = local_text(last_time) if t is not None and last_time else last_day.isoformat()
                add("E_AT_ORDER", where, f"시각 {ev['at']}이 앞 사건의 시각 {before}보다 이른 때(기록을 그때그때 썼는지 확인)")
            if written_at is not None and ((t is not None and t > written_utc) or day > written_day):
                add("E_AT_FUTURE", where, f"시각 {ev['at']}이 기록 파일을 저장한 때 "
                                          f"{local_text(written_at)}보다 미래(지어 적은 시각인지 확인)")
            last_day = day if last_day is None else max(last_day, day)
            if t is not None:
                last_time = t if last_time is None else max(last_time, t)

        step, result = ev.get("step"), ev.get("result")
        if converted and by != converted:
            add("E_CONVERTED_BY", where, f"옮긴 기록인데 그 도구({converted})가 아닌 이가 적은 사건: {by!r}")
        if not isinstance(result, str):
            result = None            # 자료형 문제는 위 표 검사에서 남김. 아래 비교에서 죽지 않게
        if not isinstance(step, str) or step not in STEP_RULES:
            add("E_STEP", where, f"모르는 단계: {step!r}")
            continue
        allowed, need = STEP_RULES[step]
        if converted:
            allowed = allowed and allowed | CONVERTED_RESULTS.get(step, set())
        if allowed is not None and result not in allowed:
            add("E_STEP", where, f"{step} 단계에 쓸 수 없는 결과: {result!r}")
        for k in need:
            if k not in ev:
                add("E_FIELD", where, f"{step} 단계에 '{k}' 칸 없음")
        if (step, result) in NEEDS_REASON and "reason" not in ev:
            add("E_NO_REASON", where, f"{step} {result}에 이유(reason)가 없음")

        if pending and step not in ("directive", "scope"):
            # 지시(들) 바로 다음은 범위안이어야 함(검토 1/2 지적 1): 지시를 받기 전에 다른 일을 하면 지시 전 범위로 조사한 것
            for w, kind, value in pending:
                add("E_DIRECTIVE_NOT_TAKEN", where, f"{w}의 추가 지시({kind} {value!r}) 바로 다음이 범위안이 아니라 {step} 사건")
            pending = []
        if step == "directive" and result in STEP_RULES["directive"][0] and is_text(ev.get("value")):
            pending.append((where, result, ev["value"]))
        if step == "scope":
            for w, kind, value in pending:
                if not directive_taken(kind, value, ev.get("plan")):
                    add("E_DIRECTIVE_NOT_TAKEN", where, f"{w}의 추가 지시({kind} {value!r})를 이 범위안이 받지 않음")
            pending = []
            scope_count += 1
            if isinstance(ev.get("plan"), dict) and "converted_from" in ev["plan"]:
                if by != CONVERT_BY:
                    add("E_CONVERTED_BY", where, f"옮긴 기록 표시(converted_from)는 변환 부품만 적음(by가 {CONVERT_BY}): {by!r}")
                elif scope_count > 1 or not is_text(ev["plan"]["converted_from"]):
                    add("E_CONVERTED_BY", where, "옮긴 기록 표시(converted_from)는 첫 범위안에 도구 이름으로 적음")
                else:
                    converted = "ai:" + ev["plan"]["converted_from"]
            if scope_count > 1 and "reason" not in ev:
                add("E_NO_REASON", where, "범위안을 바꿨는데 이유(reason)가 없음")

        item = ev.get("item")
        item = item if is_int(item) and item >= 1 else None
        for code, rule_step, rule in RELATION_RULES:
            if rule_step == step:
                msg = rule(ev, item, seen)
                if msg:
                    add(code, where, msg)
        seen.update(step, ev, item)
        if from_history(ev) and cross_key(ev):
            if step == "crosscheck" and result == "missing":
                history_open[cross_key(ev)] = where
            elif step in ("crosscheck", "rescue"):
                history_open.pop(cross_key(ev), None)
        if item is None:
            continue                 # 없거나 자료형이 틀림(틀린 것은 위 표 검사에서 이미 문제로 남김)
        if step == "judge":
            owing.pop(item, None)
            if ev.get("useful") is True or not is_text(ev.get("reason")):
                owing[item] = where, ev.get("useful")
        elif step == "pick" and is_text(ev.get("reason")):
            decided.add(item)
        elif step == "rescue" and from_history(ev):
            history_unfiltered[item] = (where, set())
        elif step == "filter" and item in history_unfiltered and is_int(ev.get("stage")):
            # 범위 단계마다 걸러야 끝(단계 안에서 버리면 거기서 끝)
            done = history_unfiltered[item][1]
            if ev["stage"] <= seen.scope_stage:
                done.add(ev["stage"])
            if (result == "drop" and ev["stage"] <= seen.scope_stage) or done >= set(range(1, seen.scope_stage + 1)):
                history_unfiltered.pop(item)
        if step in ("assign", "read", "judge", "pick") and item in history_unfiltered and item not in history_jumped:
            # 거르기가 먼저: 나중에 filter를 붙여도 순서를 되돌릴 수 없음(검토 PR #110 3/3 지적 4)
            history_jumped.add(item)
            left = [s for s in range(1, seen.scope_stage + 1) if s not in history_unfiltered[item][1]]
            add("E_HISTORY_NO_FILTER", where, f"다른 조사 이력에서 되살린 항목 {item}을 범위 단계 {', '.join(map(str, left))}에서 거르기 전에 {step}함")
        if step == "collect":
            if scope_count == 0:
                add("E_SCOPE_LATE", where, "범위안을 적기 전에 모으기 시작함")
            if item in introduced:
                add("E_ITEM_DUP", where, f"항목 {item}은 {introduced[item]}에서 이미 붙임")
            else:
                introduced[item] = where
        elif step == "rescue" and item not in introduced:
            # 다른 목록에서 새로 찾은 항목: 이름이 있으면 새 번호로 받아들임
            if not is_text(ev.get("name")):
                add("E_ITEM_UNKNOWN", where, f"항목 {item}은 붙인 적 없고 이름도 없음")
            else:
                introduced[item] = where
        elif item not in introduced:
            add("E_ITEM_UNKNOWN", where, f"항목 {item}은 붙인 적 없는 번호")
        if step == "assign":
            assigned.setdefault(item, where)

    by = None
    for w, kind, value in pending:
        add("E_DIRECTIVE_NOT_TAKEN", w, f"추가 지시({kind} {value!r}) 뒤에 그것을 받은 범위안(scope)이 없음")
    if seq_seen:
        missing, shown = gaps(sorted(seq_seen))
        if missing:
            add("E_SEQ_GAP", "전체", f"빠진 사건 번호 {missing}개: {_short(shown, missing)}")
    if introduced:
        missing, shown = gaps(sorted(introduced))
        if missing:
            add("E_ITEM_GAP", "전체", f"빠진 항목 번호 {missing}개: {_short(shown, missing)}")
    # 마지막 맡기기 뒤에 열기 실패를 남겼거나 이유를 적고 안 읽기로 했으면(예산 끝 등) 빠뜨린 것이 아님
    unread = sorted(set(assigned) - seen.tried - seen.skipped)
    if unread:
        add("E_UNREAD", "전체", f"맡겼는데 읽음 표시가 없는 항목 {len(unread)}개: {_short(unread[:10], len(unread))}")
    for (_, key), w in history_open.items():
        add("E_HISTORY_LEFT", w, f"다른 조사 이력의 {key}이 우리 후보에 없는데 되살리지 않음(되살려 번호를 주고 거르기에서 판단할 것)")
    for item, (w, done) in history_unfiltered.items():
        if item in history_jumped:
            continue                 # 앞에서 이미 알림
        left = [s for s in range(1, seen.scope_stage + 1) if s not in done]
        add("E_HISTORY_NO_FILTER", w, f"다른 조사 이력에서 되살린 항목 {item}을 그 뒤에 범위 단계 {', '.join(map(str, left))}에서 거르지 않음"
                                      "(단계마다 filter pass, 또는 이유 있는 drop)")
    old = before_not_picked_rule(first, first_timed)
    for item, (w, useful) in sorted(owing.items()):
        if item not in decided:
            p = Problem("E_NOT_PICKED_NO_REASON", w,
                        f"항목 {item}은 쓸모 있음인데 고르지 않았고 이유가 없음(고르거나, pick unpicked의 reason에 고르지 않은 이유를 적을 것)"
                        if useful is True else f"항목 {item}은 쓸모 없음인데 판정 이유(reason)가 없음")
            if not old:
                problems.append(p)
            elif warnings is not None:
                warnings.append(p)
    return problems


def check_file(path, relaxed=None, warnings=None):
    return check_events(load(path), file_written_at(path), relaxed, warnings)


def _short(shown, total):
    s = ", ".join(map(str, shown))
    return s + (" …" if total > len(shown) else "")
