"""안 읽은 이유와 열기 실패 계약(이슈 #27).

conftest 기록에서 범위 안 후보는 1, 2, 3, 5이고 읽음은 1, 3, 5. 항목 2는 2단계에서 "글 없음"으로 버림.
- skip 사건(result skipped, item, reason 필수): 범위 안인데 안 읽은 항목의 이유. 세기의 "안 읽음" 줄에 이유별로 나옴
- 뒤 단계 버림 이유가 있으면 그것이 먼저(있던 규칙 그대로)
- 이유가 없는 skip은 검사에서 걸림(E_NO_REASON)
"""

import pytest

from conftest import rows_of
from fogmap.check import check_events
from fogmap.count import count_events, report


def add(events, step, result, **kw):
    base = {k: events[-1][k] for k in ("run", "by", "source", "at")}
    events.append({"seq": len(events) + 1, **base, "step": step, "result": result, **kw})


def scope_two_unread(events):
    """항목 2의 2단계 버림을 통과로 바꿔, 범위 안인데 이유 없이 안 읽은 항목으로 만듦."""
    for ev in events:
        if ev["step"] == "filter" and ev.get("item") == 2 and ev.get("stage") == 2:
            ev["result"] = "pass"
            ev.pop("reason")
    return events


def test_unread_without_reason_is_counted_as_no_reason(events):
    s = count_events(rows_of(scope_two_unread(events)))["three"]["seen"]
    assert s["not_read"] == {"읽지 않음(이유 기록 없음)": 1}


def test_skip_reason_is_counted_by_reason(events):
    scope_two_unread(events)
    add(events, "skip", "skipped", item=2, reason="예산 끝")
    c = count_events(rows_of(events))
    assert c["three"]["seen"]["not_read"] == {"예산 끝": 1}
    assert "   안 읽음: 예산 끝 1" in report(c)


def test_later_skip_reason_wins(events):
    scope_two_unread(events)
    add(events, "skip", "skipped", item=2, reason="우선순위 낮음")
    add(events, "skip", "skipped", item=2, reason="분야 부품 글로만 봄(원문 안 엶)")
    s = count_events(rows_of(events))["three"]["seen"]
    assert s["not_read"] == {"분야 부품 글로만 봄(원문 안 엶)": 1}


def test_later_stage_drop_reason_comes_first(events):
    add(events, "skip", "skipped", item=2, reason="예산 끝")
    s = count_events(rows_of(events))["three"]["seen"]
    assert s["not_read"] == {"글 없음": 1}            # 2단계에서 버린 이유가 먼저


def test_skip_needs_reason(events):
    add(events, "skip", "skipped", item=2)
    assert [p.code for p in check_events(rows_of(events))] == ["E_NO_REASON"]


def test_skip_needs_item_and_known_result(events):
    add(events, "skip", "skipped", reason="예산 끝")
    add(events, "skip", "budget", item=2, reason="예산 끝")
    assert sorted(p.code for p in check_events(rows_of(events))) == ["E_FIELD", "E_STEP"]


def test_skip_does_not_change_seen_number(events):
    scope_two_unread(events)
    before = count_events(rows_of(events))["three"]["seen"]
    add(events, "skip", "skipped", item=2, reason="예산 끝")
    after = count_events(rows_of(events))["three"]["seen"]
    assert (after["read"], after["in_scope"]) == (before["read"], before["in_scope"]) == (3, 4)


# ---- 열었으나 글을 못 읽음(read no-text, open-failed)과 미판정 ----

def fail_read(events, item, result):
    for ev in events:
        if ev["step"] == "read" and ev["item"] == item:
            ev["result"] = result
    for ev in [ev for ev in events if ev["step"] == "judge" and ev["item"] == item]:
        events.remove(ev)
    for n, ev in enumerate(events, 1):
        ev["seq"] = n
    return events


def test_no_text_is_not_read(events):
    c = count_events(rows_of(fail_read(events, 3, "no-text")))
    f, s = c["flow"], c["three"]["seen"]
    assert (f["read"], f["judged"]) == (2, 2)
    assert f["read_failed"] == {"no-text": 1}
    assert (s["read"], s["in_scope"]) == (2, 4)
    assert s["not_read"] == {"글 없음": 1, "열었으나 글 못 읽음(PDF 등)": 1}
    text = report(c)
    assert "열었으나 못 읽음(읽음에 안 셈) 1 (열었으나 글 못 읽음(PDF 등) 1)" in text
    assert "   안 읽음: 열었으나 글 못 읽음(PDF 등) 1" in text


def test_open_failed_assigned_is_not_unread_problem(events):
    fail_read(events, 5, "open-failed")
    assert check_events(rows_of(events)) == []     # 맡긴 5는 열기를 시도해 남겼으니 E_UNREAD 아님
    f = count_events(rows_of(events))["flow"]
    assert f["read_failed"] == {"open-failed": 1}


def test_failed_then_read_counts_as_read(events):
    fail_read(events, 3, "open-failed")
    add(events, "read", "read", item=3)
    f = count_events(rows_of(events))["flow"]
    assert f["read"] == 3 and f["read_failed"] == {}


def test_judge_after_failed_read_is_caught(events):
    fail_read(events, 3, "no-text")
    add(events, "judge", "근거 없음", item=3, useful=False)
    assert [p.code for p in check_events(rows_of(events))] == ["E_JUDGE_UNREAD"]


def test_unknown_read_result_is_caught(events):
    add(events, "read", "pdf", item=3)
    assert [p.code for p in check_events(rows_of(events))] == ["E_STEP"]


def test_read_but_not_judged_line(events):
    events[:] = [ev for ev in events if not (ev["step"] == "judge" and ev["item"] == 1)]
    for n, ev in enumerate(events, 1):
        ev["seq"] = n
    c = count_events(rows_of(events))
    assert c["flow"]["read_not_judged"] == 1
    assert "미판정(읽었으나 판정 없음) 1" in report(c)


def test_clean_record_has_no_new_lines(events):
    c = count_events(rows_of(events))
    assert c["flow"]["read_failed"] == {} and c["flow"]["read_not_judged"] == 0
    text = report(c)
    assert "열었으나 못 읽음" not in text and "미판정(읽었으나" not in text


# ---- 맡긴 뒤 안 읽기로 함(검토 1/2 지적 1) ----

def unassign_read(events, item):
    """맡긴 항목의 읽음과 판정을 지움(맡긴 뒤 예산이 끝나 못 읽은 모양)."""
    events[:] = [ev for ev in events if not (ev["step"] in ("read", "judge") and ev.get("item") == item)]
    for n, ev in enumerate(events, 1):
        ev["seq"] = n
    return events


def test_assigned_then_skipped_with_reason_passes(events):
    unassign_read(events, 5)
    add(events, "skip", "skipped", item=5, reason="예산 끝(페이지 열기 40/40)")
    assert check_events(rows_of(events)) == []
    s = count_events(rows_of(events))["three"]["seen"]
    assert (s["read"], s["in_scope"]) == (2, 4)
    assert s["not_read"] == {"글 없음": 1, "예산 끝(페이지 열기 40/40)": 1}


def test_assigned_then_skipped_without_reason_is_still_unread(events):
    unassign_read(events, 5)
    add(events, "skip", "skipped", item=5)
    assert sorted(p.code for p in check_events(rows_of(events))) == ["E_NO_REASON", "E_UNREAD"]


def test_assigned_and_neither_read_nor_skipped_is_unread(events):
    unassign_read(events, 5)
    problems = check_events(rows_of(events))
    assert [p.code for p in problems] == ["E_UNREAD"] and "5" in problems[0].message


# ---- 섞인 기록(검토 1/2 지적 5) ----

def test_skip_then_read_is_allowed_and_counts_as_read(events):
    # 안 읽기로 했다가 나중에 읽음: 허용(스킬 8단계). 마지막이 읽음이라 읽음으로 셈
    unassign_read(events, 5)
    add(events, "skip", "skipped", item=5, reason="우선순위 낮음")
    add(events, "read", "read", item=5)
    assert check_events(rows_of(events)) == []
    s = count_events(rows_of(events))["three"]["seen"]
    assert (s["read"], s["in_scope"]) == (3, 4)
    assert s["not_read"] == {"글 없음": 1}


def test_read_but_not_judged_is_seen(events):
    events[:] = [ev for ev in events if not (ev["step"] == "judge" and ev["item"] == 1)]
    for n, ev in enumerate(events, 1):
        ev["seq"] = n
    c = count_events(rows_of(events))
    s = c["three"]["seen"]
    assert (s["read"], s["in_scope"], s["rate"]) == (3, 4, 0.75)       # 본 수에 들어감
    assert c["flow"]["read_not_judged"] == 1


def test_mixed_not_read_reasons_add_up(events):
    # 범위 안 1, 2, 3, 5. 2는 2단계 버림(글 없음), 3은 열기 실패, 5는 맡긴 뒤 예산 끝(skip), 1은 읽었으나 미판정
    fail_read(events, 3, "open-failed")
    unassign_read(events, 5)
    events[:] = [ev for ev in events if not (ev["step"] == "judge" and ev["item"] == 1)]
    for n, ev in enumerate(events, 1):
        ev["seq"] = n
    add(events, "skip", "skipped", item=5, reason="예산 끝")
    assert check_events(rows_of(events)) == []
    c = count_events(rows_of(events))
    s = c["three"]["seen"]
    assert (s["read"], s["in_scope"]) == (1, 4)
    assert s["not_read"] == {"글 없음": 1, "열기 실패(연결 실패)": 1, "예산 끝": 1}
    assert sum(s["not_read"].values()) == s["in_scope"] - s["read"]     # 안 읽은 이유별 합 = 범위 안 후보 - 읽음
    assert c["flow"]["read_not_judged"] == 1 and c["flow"]["read_failed"] == {"open-failed": 1}
    text = report(c)
    for line in ("   안 읽음: 글 없음 1", "   안 읽음: 열기 실패(연결 실패) 1", "   안 읽음: 예산 끝 1",
                 "미판정(읽었으나 판정 없음) 1"):
        assert line in text


@pytest.mark.parametrize("mutate", ["clean", "no_reason", "skip", "no_text", "drop_and_skip"])
def test_not_read_sum_equals_in_scope_minus_read(events, mutate):
    if mutate == "no_reason":
        scope_two_unread(events)
    elif mutate == "skip":
        scope_two_unread(events)
        add(events, "skip", "skipped", item=2, reason="예산 끝")
    elif mutate == "no_text":
        fail_read(events, 3, "no-text")
    elif mutate == "drop_and_skip":
        add(events, "skip", "skipped", item=2, reason="예산 끝")      # 2단계 버림 이유가 먼저, 두 번 세지 않음
    s = count_events(rows_of(events))["three"]["seen"]
    assert sum(s["not_read"].values()) == s["in_scope"] - s["read"]


# ---- 맡기기 전의 건너뜀·읽기 시도는 그 뒤 맡김을 가리지 않음(검토 2/2 지적 1) ----

def remove_assign(events, item):
    """항목의 맡기기 사건을 지움(맡기기를 나중에 다시 적는 모양을 만들려고)."""
    events[:] = [ev for ev in events if not (ev["step"] == "assign" and ev.get("item") == item)]
    for n, ev in enumerate(events, 1):
        ev["seq"] = n
    return events


def test_skip_before_assign_does_not_hide_unread(events):
    # 역순: skip(이유) → assign, 그 뒤 아무 기록 없음
    remove_assign(unassign_read(events, 5), 5)
    add(events, "skip", "skipped", item=5, reason="우선순위 낮음")
    add(events, "assign", "assigned", item=5, worker="r1")
    problems = check_events(rows_of(events))
    assert [p.code for p in problems] == ["E_UNREAD"] and "5" in problems[0].message


def test_reassign_after_skip_needs_new_read_or_skip(events):
    # 다시 맡김: assign → skip(이유) → assign, 그 뒤 기록 없음
    unassign_read(events, 5)
    add(events, "skip", "skipped", item=5, reason="예산 끝")
    add(events, "assign", "assigned", item=5, worker="r1")
    assert [p.code for p in check_events(rows_of(events))] == ["E_UNREAD"]
    add(events, "skip", "skipped", item=5, reason="다시 맡겼으나 예산 끝")
    assert check_events(rows_of(events)) == []


def test_reassign_after_failed_read_needs_new_attempt(events):
    # 다시 맡김: assign → read(open-failed) → assign, 그 뒤 기록 없음
    unassign_read(events, 5)
    add(events, "read", "open-failed", item=5)
    add(events, "assign", "assigned", item=5, worker="r1")
    assert [p.code for p in check_events(rows_of(events))] == ["E_UNREAD"]
    add(events, "read", "read", item=5)
    assert check_events(rows_of(events)) == []
