"""사건 사이 관계 규칙 표(check.RELATION_RULES) 계약(이슈 #19). 테스트는 표에서 돌려 만든다.

- 표의 규칙마다 잘못된 기록(그 코드가 나와야 함)과 맞는 기록(문제가 없어야 함)이 아래 CASES에 있어야 한다.
  표에 규칙을 더하고 여기 사례를 빠뜨리거나, 표에서 규칙을 빼면 test_every_rule_has_cases가 걸린다.
- 기록은 conftest의 지어낸 기록을 고쳐 만든다. 항목 1·3·5는 읽음, 2·4는 안 읽음.
  항목 1·2는 버린 적 없음, 3·4는 1단계에서 버림. 맞춰 본 줄: W1(e, 없음), W2(a, 있음, 항목 1), W3(x, 없음).
  되살린 근거로 겹친(found) 줄을 쓰면 그 줄의 후보 번호와 되살린 항목이 같아야 함.
"""

import pytest

from conftest import renumber, rows_of
from fogmap.check import RELATION_RULES, check_events
from fogmap.record import HISTORY_PREFIX


def find(events, **kw):
    return next(i for i, ev in enumerate(events) if all(ev.get(k) == v for k, v in kw.items()))


def append(events, step, result, **kw):
    base = {k: events[-1][k] for k in ("run", "by", "source", "at")}
    events.append({"seq": len(events) + 1, **base, "step": step, "result": result, **kw})


def insert_before(events, i, ev):
    events.insert(i, ev)
    renumber(events)


# ---- 판정·고름 전 읽음 표시 ----
def judge_unread(e):
    append(e, "judge", "A", item=2, useful=True)


def judge_read(e):
    append(e, "judge", "A", item=1, useful=True)


def judge_before_read(e):
    j = e.pop(find(e, step="judge", item=1))
    insert_before(e, find(e, step="read", item=1), j)


def pick_unread(e):
    append(e, "pick", "picked", item=2, reason="좋아 보임")


def pick_dropped_unread(e):
    append(e, "pick", "picked", item=4, reason="좋아 보임")


def pick_read(e):
    append(e, "pick", "picked", item=1, reason="바로 씀")


# ---- 버린 쪽 표본은 버린 적 있는 항목에만 ----
def sample_passed(e):
    append(e, "sample", "wrong-drop", item=1)


def sample_before_drop(e):
    s = e.pop(find(e, step="sample", item=4))
    insert_before(e, find(e, step="filter", item=4, stage=1), s)


def sample_dropped_then_rescued(e):
    append(e, "sample", "right-drop", item=3)


# ---- 되살린 근거는 앞에서 맞춰 본 줄 ----
def rescue_wrong_entry(e):
    e[find(e, step="rescue", item=5)]["entry_id"] = "W9"


def rescue_wrong_list(e):
    e[find(e, step="rescue", item=5)]["list"] = "Z"


def rescue_entry_without_list(e):
    del e[find(e, step="rescue", item=5)]["list"]


def rescue_list_without_entry(e):
    del e[find(e, step="rescue", item=5)]["entry_id"]


def rescue_new_item_without_ref(e):
    """처음 나오는 번호를 근거 칸 셋 없이 되살림(검토 1/2 지적 1)."""
    ev = e[find(e, step="rescue", item=5)]
    for k in ("list", "entry_id", "entry"):
        ev.pop(k, None)


def rescue_appended_new_item_without_ref(e):
    append(e, "rescue", "rescued", item=6, name="새 후보", reason="발견")


def rescue_known_item_without_ref(e):
    """이미 있는 후보(버린 4)를 목록 없이 다시 봐서 되살림은 그대로 허용."""
    append(e, "rescue", "rescued", item=4, reason="다시 보니 주제 안")


def rescue_before_crosscheck(e):
    r = e.pop(find(e, step="rescue", item=5))
    insert_before(e, find(e, step="crosscheck", entry_id="W1"), r)


def rescue_points_to_other_items_found_line(e):
    """W2는 항목 1과 겹친 줄. 그 줄을 근거로 항목 3을 되살림(검토 1/2 지적 2)."""
    ev = e[find(e, step="rescue", item=3)]
    ev.update({"list": "W", "entry_id": "W2"})


def rescue_points_to_own_found_line(e):
    """버린 항목 3과 겹친 줄 W4를 근거로 3을 되살림."""
    append(e, "crosscheck", "found", list="W", entry="c", entry_id="W4", item=3, subsets=["영상"])
    append(e, "rescue", "rescued", item=3, list="W", entry_id="W4", reason="W에도 있음")


def rescue_by_entry_name(e):
    """줄 구분 번호가 없는 목록은 entry로 가리킴(세기와 같은 규칙)."""
    del e[find(e, step="crosscheck", entry_id="W3")]["entry_id"]
    append(e, "rescue", "rescued", item=6, name="x", list="W", entry="x", reason="W에만 있음")


# ---- 겹쳤다고 적은 줄에는 후보 번호 ----
def found_without_item(e):
    del e[find(e, step="crosscheck", entry_id="W2")]["item"]


def missing_without_item(e):
    pass                         # 기본 기록: 없다(missing)고 적은 W1·W3에는 item이 없음


# ---- 안 읽음(skip)은 읽지 않은 항목에만(이슈 #27) ----
def skip_after_read(e):
    append(e, "skip", "skipped", item=1, reason="예산 끝")


def skip_unread(e):
    append(e, "skip", "skipped", item=2, reason="예산 끝")


# ---- 사람 확인 건너뜀(이슈 #27) ----
def unconfirmed_by_human(e):
    append(e, "human", "scope-unconfirmed", by="human:총괄", reason="사람이 자리에 없음")


def unconfirmed_before_scope(e):
    insert_before(e, 0, {**e[0], "step": "human", "result": "scope-unconfirmed", "by": "ai:model-x",
                         "reason": "사람이 자리에 없음", "plan": None})
    del e[0]["plan"]


def unconfirmed_after_collect_and_read(e):
    """범위안 뒤 모으기·읽기를 다 한 뒤에 늦게 적음(검토 1/2 지적 2)."""
    append(e, "human", "scope-unconfirmed", by="ai:model-x", reason="사람이 자리에 없음")


def unconfirmed_one_event_late(e):
    """범위안 다음 모으기 하나 뒤에 적음."""
    insert_before(e, 2, {**e[2], "step": "human", "result": "scope-unconfirmed", "by": "ai:model-x",
                         "reason": "사람이 자리에 없음(지시문)"})
    for k in ("item", "name", "from"):
        e[2].pop(k)


def unconfirmed_after_changed_scope(e):
    """범위안을 바꾼(두 번째 scope) 바로 뒤에 적음도 허용."""
    plan = {**e[0]["plan"], "unexplored": ["웹툰"]}
    append(e, "scope", "written", plan=plan, reason="이름만 아는 곳 줄임")
    append(e, "human", "scope-unconfirmed", by="ai:model-x", reason="사람이 자리에 없음")


def unconfirmed_by_ai_after_scope(e):
    insert_before(e, 1, {**e[1], "step": "human", "result": "scope-unconfirmed", "by": "ai:model-x",
                         "reason": "사람이 자리에 없음(지시문)"})
    for k in ("item", "name", "from"):
        e[1].pop(k)


# ---- 바꾼 범위안 뒤 확인·건너뜀(이슈 #65). 기본 기록의 처음 범위안은 human:이 적음 ----
def change_scope(e, by="ai:model-x"):
    plan = {**e[0]["plan"], "unexplored": ["웹툰"]}
    append(e, "scope", "written", by=by, plan=plan, reason="검증 목록 겹침이 낮아 볼 곳 더함")


def collect_new(e):
    append(e, "collect", "candidate", item=6, name="f", **{"from": ["분류 A"]})


def changed_scope_then_collect(e):
    """사람 말(기본 기록 끝의 also-this)은 바꾸기 전뿐. 바꾼 뒤 확인이 없음."""
    change_scope(e)
    collect_new(e)


def changed_scope_then_two_collects(e):
    """바꾼 범위안 하나에 문제는 한 번만."""
    change_scope(e)
    collect_new(e)
    append(e, "collect", "candidate", item=7, name="g", **{"from": ["분류 B"]})


def changed_scope_ai_order_then_collect(e):
    """총괄·다른 AI의 지시문(by가 ai:)은 사람 확인이 아님."""
    change_scope(e)
    append(e, "human", "asked", by="ai:총괄(지시문)", quote="그대로 진행")
    collect_new(e)


def second_change_not_confirmed(e):
    """첫 번째 바꿈은 사람이 확인, 두 번째 바꿈은 확인 없이 모음."""
    change_scope(e)
    append(e, "human", "scope-ok", by="human:tester", quote="좋아요")
    change_scope(e)
    collect_new(e)


def changed_scope_filter_then_collect(e):
    """다른 사건이 끼어도 확인이 아님."""
    change_scope(e)
    append(e, "filter", "pass", item=1, stage=1)
    collect_new(e)


def changed_scope_late_human_ok(e):
    """사람 확인을 다른 사건 뒤에 늦게 적음(검토 1/2 지적 1). 바로 다음 사건일 때만 인정."""
    change_scope(e)
    append(e, "filter", "pass", item=1, stage=1)
    append(e, "human", "scope-ok", by="human:tester", quote="좋아요")
    collect_new(e)


def changed_scope_read_then_collect(e):
    """바꾼 뒤 읽기를 거쳐 모음(검토 1/2 지적 2)."""
    change_scope(e)
    append(e, "read", "read", item=1)
    collect_new(e)


def changed_scope_rescue_then_collect(e):
    """바꾼 뒤 되살리기를 거쳐 모음(검토 1/2 지적 2). 되살리기는 대상이 아니고 모으기에서 걸림."""
    change_scope(e)
    append(e, "rescue", "rescued", item=3, reason="다시 봄")
    collect_new(e)


def first_scope_by_ai_then_collect(e):
    """처음 범위안은 AI가 적고 확인 없이 모아도 이 규칙 대상이 아님(있던 동작, 검토 1/2 지적 2)."""
    e[0]["by"] = "ai:model-x"


def changed_scope_skipped_then_collect(e):
    change_scope(e)
    append(e, "human", "scope-unconfirmed", by="ai:model-x", reason="사람이 자리에 없음(지시문)")
    collect_new(e)


def changed_scope_human_ok_then_collect(e):
    change_scope(e)
    append(e, "human", "scope-ok", by="human:tester", quote="좋아요")
    collect_new(e)


def changed_scope_by_human_then_collect(e):
    change_scope(e, by="human:tester")
    collect_new(e)


def changed_scope_without_collect(e):
    change_scope(e)


# ---- 추가 지시는 사람이 더한 것(이슈 #81) ----
def _directive_first(e, by):
    """범위안 바로 앞에 볼 곳 더하기 지시('분류 A'는 범위안 sources에 이미 있어 받음)."""
    insert_before(e, 0, {"seq": 0, "run": e[0]["run"], "step": "directive", "result": "add-source", "value": "분류 A",
                         "by": by, "source": "지시.json", "at": e[0]["at"]})


def directive_by_ai(e):
    _directive_first(e, "ai:총괄(지시문)")


def directive_by_human(e):
    _directive_first(e, "human:tester")


# ---- 다른 조사 이력은 우리 거르기 뒤에(이슈 #108) ----
def _history_line(e, i):
    insert_before(e, i, {"seq": 0, "run": e[0]["run"], "step": "crosscheck", "result": "found", "list": HISTORY_PREFIX + "도구", "entry": "a",
                         "entry_id": "x#1", "item": 1, "by": "rule:test", "source": "도구", "at": e[0]["at"]})


def history_before_filter(e):
    _history_line(e, find(e, step="filter"))


def history_after_one_of_two_samples(e):
    """버린 3·4 가운데 4만 표본으로 봄. 버린 것이 10개 이하면 모두 봐야 함(검토 PR #110 지적 1)."""
    _history_line(e, find(e, step="sample") + 1)


def history_after_filter(e):
    at = find(e, step="sample") + 1
    insert_before(e, at, {**e[at - 1], "item": 3})
    _history_line(e, at + 1)


def other_list_before_filter(e):
    """다른 검증 목록에는 이 규칙을 쓰지 않음(있던 동작)."""
    insert_before(e, find(e, step="filter"), e.pop(find(e, step="crosscheck", entry_id="W2")))


CASES = {
    "E_HISTORY_EARLY": ([history_before_filter, history_after_one_of_two_samples], [history_after_filter, other_list_before_filter]),
    "E_JUDGE_UNREAD": ([judge_unread, judge_before_read], [judge_read]),
    "E_PICK_UNREAD": ([pick_unread, pick_dropped_unread], [pick_read]),
    "E_SAMPLE_UNDROPPED": ([sample_passed, sample_before_drop], [sample_dropped_then_rescued]),
    "E_RESCUE_REF": ([rescue_wrong_entry, rescue_wrong_list, rescue_entry_without_list,
                      rescue_list_without_entry, rescue_before_crosscheck,
                      rescue_new_item_without_ref, rescue_appended_new_item_without_ref,
                      rescue_points_to_other_items_found_line],
                     [rescue_points_to_own_found_line, rescue_by_entry_name, rescue_known_item_without_ref]),
    "E_CROSS_NO_ITEM": ([found_without_item], [missing_without_item]),
    "E_SKIP_READ": ([skip_after_read], [skip_unread]),
    "E_SCOPE_UNCONFIRMED": ([unconfirmed_by_human, unconfirmed_before_scope, unconfirmed_after_collect_and_read,
                             unconfirmed_one_event_late],
                            [unconfirmed_by_ai_after_scope, unconfirmed_after_changed_scope]),
    "E_SCOPE_CHANGE_UNCONFIRMED": ([changed_scope_then_collect, changed_scope_then_two_collects,
                                    changed_scope_ai_order_then_collect, second_change_not_confirmed,
                                    changed_scope_filter_then_collect, changed_scope_late_human_ok,
                                    changed_scope_read_then_collect, changed_scope_rescue_then_collect],
                                   [changed_scope_skipped_then_collect, changed_scope_human_ok_then_collect,
                                    changed_scope_by_human_then_collect, changed_scope_without_collect,
                                    first_scope_by_ai_then_collect]),
    "E_DIRECTIVE_BY": ([directive_by_ai], [directive_by_human]),
}


def test_every_rule_has_cases():
    codes = [code for code, _, _ in RELATION_RULES]
    assert len(codes) == len(set(codes)), "표에 같은 코드가 둘"
    assert set(CASES) == set(codes), "표의 규칙과 테스트 사례가 다름"
    assert all(bad and good for bad, good in CASES.values())


BAD = [(code, f) for code, (bad, _) in CASES.items() for f in bad]
GOOD = [(code, f) for code, (_, good) in CASES.items() for f in good]


@pytest.mark.parametrize("code, mutate", BAD, ids=[f.__name__ for _, f in BAD])
def test_bad_relation_is_caught(events, code, mutate):
    mutate(events)
    problems = check_events(rows_of(events))
    assert [p.code for p in problems] == [code], problems


@pytest.mark.parametrize("code, mutate", GOOD, ids=[f.__name__ for _, f in GOOD])
def test_good_relation_passes(events, code, mutate):
    mutate(events)
    assert check_events(rows_of(events)) == []


def test_relation_rules_fire_only_on_their_step(events):
    """규칙의 단계가 표대로인지: 각 규칙은 그 단계 사건에서만 문제를 낸다."""
    for code, step, _ in RELATION_RULES:
        for mutate in CASES[code][0]:
            evs = [dict(ev) for ev in events]
            mutate(evs)
            for p in check_events(rows_of(evs)):
                seq = int(p.where.split("seq ")[1].rstrip(")"))
                assert evs[seq - 1]["step"] == step, (code, p)


@pytest.mark.parametrize("path", ["plugin/skills/research/SKILL.md", "eval/old_skill/SKILL.md"])      # 실제로 도는 글, 앞선 견줌이 쓴 옛 글
def test_skill_has_no_word_of_evaluation_tasks(path):
    """스킬 글에 평가 과제(우주정거장·달멍·은하·RNA·세관)의 이름이나 그 목적 문장의 낱말이 없음(결정 026, PR #106 검토 1/2 지적 3)."""
    from test_field_types import ROOT
    text = (ROOT / path).read_text(encoding="utf-8").lower()
    words = ["달멍", "우주", "은하", "위성", "궤도", "망원경", "3d", "지구", "쉬는", "사진", "재학습", "다시 학습", "mlops", "설치 없이", "rna", "유전자", "염기",
             "세관", "품목", "nasa", "esa", "apod", "hubble", "webb", "space", "기존서비스_비교"]
    assert [w for w in words if w in text] == []


def test_skill_examples_follow_found_rule():
    """스킬 7단계 예시: 겹친(found) 줄 예시가 있고 후보 번호(item)가 있음(검토 1/2 지적 4)."""
    from test_field_types import _skill_examples
    found = [ev for ev in _skill_examples() if ev["step"] == "crosscheck" and ev["result"] == "found"]
    assert found, "스킬에 겹친 줄 예시가 없음"
    assert all("item" in ev for ev in found)
