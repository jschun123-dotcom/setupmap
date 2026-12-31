"""세기 계약: conftest의 작은 기록에서 규칙대로 손으로 센 값과 같아야 한다."""

import pytest

from conftest import renumber, rows_of
from fogmap.__main__ import sample_dropped
from fogmap.check import check_events
from fogmap.count import RecordError, count_events, report, with_cells
from fogmap.record import dump


def test_flow(events):
    f = count_events(rows_of(events))["flow"]
    assert f["candidates"] == 4                      # 모은 항목 1~4
    assert f["stages"][1] == {"reached": 4, "pass": 2, "drop": 2, "drop_reasons": {"주제 밖": 2}}
    assert f["stages"][2] == {"reached": 4, "pass": 3, "drop": 1, "drop_reasons": {"글 없음": 1}}
    assert (f["rescued"], f["rescued_from_drop"], f["rescued_new"]) == (2, 1, 1)
    assert (f["assigned"], f["read"], f["judged"]) == (3, 3, 3)
    assert f["useful"] == 2                          # 1(A), 5(마지막 판정 B)


def test_three_numbers(events):
    t = count_events(rows_of(events))["three"]
    # ① 범위 안: 1단계 통과(1, 2) + 되살림(3, 5) = 4, 그중 읽음 1, 3, 5
    assert t["seen"]["in_scope"] == 4 and t["seen"]["read"] == 3
    assert t["seen"]["rate"] == 0.75
    assert t["seen"]["not_read"] == {"글 없음": 1}
    assert t["seen"]["in_scope_means"] == "거르기 1단계까지 통과했거나 되살린 항목"
    # 알지만 안 본 것: W에 없다고 나온 e, x 중 되살리지 않은 x
    assert t["seen"]["known_unseen"] == {"W": 1}
    # 다른 안: 읽음 3 / (범위 안 4 + 알지만 안 본 것 1) = 3/5
    assert t["seen"]["with_known_unseen"] == {"read": 3, "known_unseen": 1, "denom": 5, "rate": 0.6}
    # ② W 세 줄 중 a만 있음. 조건별: 영상 e·a 중 a, 책 x 없음
    assert t["overlap"] == {"W": {"entries": 3, "found": 1, "rate": 0.333, "subsets": {
        "영상": {"entries": 2, "found": 1, "rate": 0.5}, "책": {"entries": 1, "found": 0, "rate": 0.0}}}}
    # ③ 이름만 아는 곳
    assert t["unexplored"] == {"count": 2, "names": ["웹툰", "팟캐스트"]}


def test_pass_rate_by_source(events):
    c = count_events(rows_of(events))
    assert c["pass_rate_by_source"] == {"B": {"items": 2, "pass": 0, "rate": 0.0, "seed": False},
                                        "A": {"items": 2, "pass": 2, "rate": 1.0, "seed": True}}
    assert list(c["pass_rate_by_source"]) == ["B", "A"]     # 낮은 것부터


def test_samples_human_stops(events):
    c = count_events(rows_of(events))
    assert c["samples"] == {"checked": 1, "wrong_drop": 0, "not_opened": 0}
    assert c["human"] == {"also-this": 1}
    assert c["stops"] == ["새 것이 안 나옴"]


def test_later_decision_wins(events):
    # 같은 항목의 2단계 결정을 나중에 뒤집으면 마지막 것을 셈
    events.append({**events[-1], "seq": len(events) + 1, "step": "filter", "result": "pass",
                   "item": 2, "stage": 2, "reason": None})
    events[-1].pop("reason")
    f = count_events(rows_of(events))["flow"]
    assert f["stages"][2]["pass"] == 4 and f["stages"][2]["drop"] == 0


def test_scope_stage_two(events):
    # 범위 단계를 2로 두면 2단계에서 버린 항목 2는 범위 밖
    events[0]["plan"]["scope_stage"] = 2
    s = count_events(rows_of(events))["three"]["seen"]
    assert (s["in_scope"], s["read"], s["not_read"]) == (3, 3, {})


def test_refuses_record_with_problems(events):
    del events[5]["by"]
    with pytest.raises(RecordError):
        count_events(rows_of(events))


def test_report_uses_counted_numbers(events):
    text = report(count_events(rows_of(events)))
    assert "후보 4" in text
    assert "① 범위 안에서 본 수: 3 / 4 (75.0%)" in text
    assert "분모: 거르기 1단계까지 통과했거나 되살린 항목" in text
    assert "알지만 안 본 것(분모 밖, W에만 있고 번호를 받지 않음): 1" in text
    assert "알지만 안 본 것까지 분모에 넣으면: 3 / 5 (60.0%)" in text
    assert "② 다른 목록과 겹침 W(목록 전체): 1 / 3 (33.3%)" in text
    assert "   영상: 1 / 2 (50.0%)" in text
    assert "모든 출처 기준] 1개" in text and "그중 일부러 고른 씨앗 출처: 0개" in text
    assert "③ 어느 목록에도 없는 곳(이름만): 2 (웹툰, 팟캐스트)" in text


def test_sample_dropped_only_from_still_dropped(tmp_path, events):
    p = tmp_path / "r.jsonl"
    dump(events, p)
    got = sample_dropped(p, n=10, seed=1)
    # 버림이 남은 것: 4(1단계), 2(2단계). 3은 되살려서 빠짐
    assert sorted((g["item"], g["stage"]) for g in got) == [(2, 2), (4, 1)]
    assert len(sample_dropped(p, n=1, seed=1)) == 1


# --- 검토 1/2 지적 3: 거르지 않은 후보, 되살린 뒤 다시 버린 항목

def _add(events, **ev):
    base = {"run": "t", "by": "rule:test", "source": "https://example.org/list", "at": "2026-12-15"}
    events.append({**base, "seq": len(events) + 1, **ev})


def test_unfiltered_candidate_is_not_in_scope(events):
    _add(events, step="collect", result="candidate", item=6, name="f", **{"from": ["A"]})
    s = count_events(rows_of(events))["three"]["seen"]
    assert (s["in_scope"], s["undecided"]) == (4, 1)          # 6은 거르기 기록이 없어 미판정
    assert "미판정" in report(count_events(rows_of(events)))


def test_rescued_then_dropped_again(events, tmp_path):
    # 항목 3: 1단계 버림 → 되살림 → 2단계 통과 → (나중에) 2단계 다시 버림
    _add(events, step="filter", result="drop", item=3, stage=2, reason="다시 보니 주제 밖")
    events[0]["plan"]["scope_stage"] = 2
    s = count_events(rows_of(events))["three"]["seen"]
    assert s["in_scope"] == 2                                 # 1, 5만. 2(글 없음)와 3(다시 버림)은 밖
    p = tmp_path / "r.jsonl"
    dump(events, p)
    got = {(g["item"], g["stage"]) for g in sample_dropped(p, n=10, seed=1)}
    assert (3, 2) in got


def test_rescue_clears_only_earlier_drops(events):
    # 되살림 뒤 1단계를 다시 버리면 범위 밖
    _add(events, step="filter", result="drop", item=3, stage=1, reason="규칙 다시 적용")
    s = count_events(rows_of(events))["three"]["seen"]
    assert s["in_scope"] == 3


# --- 지적 8: 보고에 멈춘 이유, 바꾼 범위안, 고른 것

def test_report_shows_stop_scope_change_and_picks(events):
    _add(events, step="scope", result="written", by="human:tester", plan=events[0]["plan"],
         reason="소리 자료도 넣음", at="2026-12-16")
    _add(events, step="pick", result="picked", by="human:tester", item=1, reason="바로 쓸 수 있음",
         at="2026-12-16")                            # 바꾼 범위안 뒤의 사건이라 같은 날(시각 순서 검사, 이슈 #27)
    c = count_events(rows_of(events))
    assert c["scope_changes"] == [{"at": "2026-12-16", "reason": "소리 자료도 넣음"}]
    assert c["picks"] == {"count": 1, "items": [{"item": 1, "name": "a", "reason": "바로 쓸 수 있음"}]}
    text = report(c)
    assert "[멈춤] 새 것이 안 나옴" in text
    assert "[범위안 바꿈] 2026-12-16 소리 자료도 넣음" in text
    assert "   1 a: 바로 쓸 수 있음" in text


# --- 검토 2/2 남은 문제 2·3: 되살림은 버려졌던 단계까지만, 범위 단계는 기록된 단계로

def test_rescue_does_not_pass_later_unrecorded_stage(events):
    # 항목 6: 1단계 버림 → 되살림 → 2단계 기록 없음. 범위 단계 2면 미판정
    _add(events, step="collect", result="candidate", item=6, name="f", **{"from": ["A"]})
    _add(events, step="filter", result="drop", item=6, stage=1, reason="주제 밖")
    _add(events, step="rescue", result="rescued", item=6, reason="잘못 버림")
    events[0]["plan"]["scope_stage"] = 2
    s = count_events(rows_of(events))["three"]["seen"]
    assert s["undecided"] == 1
    assert s["in_scope"] == 3                       # 1, 3, 5. 2는 2단계 버림, 6은 미판정
    events[0]["plan"]["scope_stage"] = 1
    s = count_events(rows_of(events))["three"]["seen"]
    assert (s["in_scope"], s["undecided"]) == (5, 0)  # 1단계만 보면 6은 되살려 범위 안


def test_new_item_from_list_needs_later_stage_record(events):
    # 2단계가 이미 돌았던 뒤에 다른 목록에서 새로 들어온 7은 1·2단계를 대신 통과, 3단계는 기록이 있어야
    _add(events, step="rescue", result="rescued", item=6, name="g", list="W", entry_id="W3", reason="W에만 있음")
    _add(events, step="filter", result="pass", item=1, stage=3)
    events[0]["plan"]["scope_stage"] = 3
    s = count_events(rows_of(events))["three"]["seen"]
    # 3단계 기록: 1만 통과. 3·5·6은 3단계 기록 없음 → 미판정, 2는 2단계 버림
    assert (s["in_scope"], s["undecided"]) == (1, 3)


def test_huge_scope_stage_leaves_all_undecided(events):
    # 3단계부터 기록이 없으니 아무도 범위 단계까지 통과하지 못함. 버림이 있는 2(2단계), 4(1단계)는 범위 밖
    events[0]["plan"]["scope_stage"] = 10 ** 12
    s = count_events(rows_of(events))["three"]["seen"]
    assert (s["in_scope"], s["undecided"], s["read"]) == (0, 3, 0)   # 1, 3, 5 미판정
    assert s["recorded_stages_in_scope"] == [1, 2]
    assert f"거르기 사건이 하나도 없는 단계 {10 ** 12 - 2:,}개" in s["in_scope_means"]


# --- 검토 3/3 높음 1: 범위 단계까지 빠진 단계는 자동 통과가 아님

def _only_stage1(events):
    return renumber([ev for ev in events if not (ev["step"] == "filter" and ev["stage"] != 1)])


def test_scope_two_with_only_stage1_pass_is_undecided(events):
    # 2단계 거르기 사건이 기록 전체에 없음. 1단계 통과(1, 2)도, 1단계 버림 뒤 되살린 3도 미판정
    events = _only_stage1(events)
    events[0]["plan"]["scope_stage"] = 2
    c = count_events(rows_of(events))
    s = c["three"]["seen"]
    assert (s["in_scope"], s["undecided"], s["read"]) == (0, 4, 0)   # 1, 2, 3, 5(새로 들어온 것도 1단계만 대신)
    assert s["in_scope_means"] == ("거르기 2단계까지 통과했거나 되살린 항목"
                                   " (기록에 있는 거르기 단계: 1. 거르기 사건이 하나도 없는 단계 1개, 그래서 모두 미판정)")
    text = report(c)
    assert "① 범위 안에서 본 수: 0 / 0 (-)" in text
    assert "거르기 2단계까지 기록이 빠진 항목(미판정, 범위 안에 넣지 않음): 4" in text


def test_scope_two_rescue_only_covers_dropped_stage(events):
    # 1단계만 있는 기록: 1단계 버림 → 되살림 항목 하나만 두고 보면 2단계는 대신 통과하지 않음
    events = _only_stage1(events)
    events[0]["plan"]["scope_stage"] = 2
    s = count_events(rows_of(events))["three"]["seen"]
    assert (s["in_scope"], s["undecided"]) == (0, 4)
    # 3에만 2단계 통과를 적으면 3만 범위 안
    _add(events, step="filter", result="pass", item=3, stage=2)
    s = count_events(rows_of(events))["three"]["seen"]
    assert (s["in_scope"], s["undecided"], s["read"]) == (1, 3, 1)


def test_scope_five_with_only_stage1(events):
    events = _only_stage1(events)
    events[0]["plan"]["scope_stage"] = 5
    c = count_events(rows_of(events))
    s = c["three"]["seen"]
    assert (s["in_scope"], s["undecided"]) == (0, 4)
    assert "거르기 사건이 하나도 없는 단계 4개" in s["in_scope_means"]
    assert "분모: 거르기 5단계까지 통과했거나 되살린 항목 (기록에 있는 거르기 단계: 1." in report(c)


def test_scope_stage_gap_counts_as_missing(events):
    # 1·2단계는 있고 3단계가 빠진 채 4단계만 있음: 범위 단계 4면 1도 미판정
    _add(events, step="filter", result="pass", item=1, stage=4)
    events[0]["plan"]["scope_stage"] = 4
    s = count_events(rows_of(events))["three"]["seen"]
    assert (s["in_scope"], s["undecided"]) == (0, 3)
    assert s["recorded_stages_in_scope"] == [1, 2, 4]


# --- 검토 2/2 남은 문제 5: 스킬대로 모으기부터 다시 돌 때(이미 있는 후보는 거르기만, 새 후보만 새 번호)

def test_rerun_keeps_numbers_and_counts_once(events):
    _add(events, step="filter", result="pass", item=4, stage=1, by="rule:topic-v2")   # 이미 있는 4: 거르기만 다시
    _add(events, step="collect", result="candidate", item=6, name="f", **{"from": ["B"]})  # 처음 찾은 후보만 새 번호
    _add(events, step="filter", result="pass", item=6, stage=1, by="rule:topic-v2")
    c = count_events(rows_of(events))
    assert c["flow"]["candidates"] == 5                  # 4는 한 번만 셈
    assert c["flow"]["stages"][1] == {"reached": 5, "pass": 4, "drop": 1, "drop_reasons": {"주제 밖": 1}}


def test_rerun_with_collect_again_is_caught(events):
    _add(events, step="collect", result="candidate", item=4, name="d", **{"from": ["B"]})
    from fogmap.check import check_events
    assert {p.code for p in check_events(rows_of(events))} == {"E_ITEM_DUP"}


# --- 이슈 #19: 다른 목록에서 들어온 후보를 다시 버렸다가 다시 되살림

def test_new_item_rescued_again_after_drop(events, tmp_path):
    # 항목 5(W에서 새로 들어옴, 2단계 통과) → 2단계 다시 버림 → 다시 되살림. 버림이 남으면 안 됨
    _add(events, step="filter", result="drop", item=5, stage=2, reason="다시 보니 글 없음")
    _add(events, step="rescue", result="rescued", item=5, list="W", entry_id="W1", reason="글을 찾음")
    events[0]["plan"]["scope_stage"] = 2
    s = count_events(rows_of(events))["three"]["seen"]
    assert (s["in_scope"], s["undecided"]) == (3, 0)          # 1, 3, 5. 2는 2단계 버림
    p = tmp_path / "r.jsonl"
    dump(events, p)
    got = {(g["item"], g["stage"]) for g in sample_dropped(p, n=10, seed=1)}
    assert got == {(2, 2), (4, 1)}


def test_new_item_dropped_at_stage1_then_rescued_again(events):
    # 대신 통과한 1단계를 나중에 버렸다가 다시 되살려도 범위 안(범위 단계 1)
    _add(events, step="filter", result="drop", item=5, stage=1, reason="규칙 다시 적용")
    s = count_events(rows_of(events))["three"]["seen"]
    assert s["in_scope"] == 3                                  # 5가 빠짐
    _add(events, step="rescue", result="rescued", item=5, list="W", entry_id="W1", reason="W에 있어 되살림")
    s = count_events(rows_of(events))["three"]["seen"]
    assert s["in_scope"] == 4


def test_second_rescue_does_not_pass_stage_added_after_entry(events):
    # 6이 W에서 새로 들어옴(그때까지 1·2단계 → 대신 통과) → 다른 후보의 3단계 → 6의 1단계 버림 → 6 다시 되살림.
    # 3단계는 6이 들어온 뒤 생겼고 6의 기록이 없으니 다시 되살려도 미판정(검토 1/2 지적 3)
    _add(events, step="rescue", result="rescued", item=6, name="g", list="W", entry_id="W3", reason="W에만 있음")
    _add(events, step="filter", result="pass", item=1, stage=3)
    _add(events, step="filter", result="drop", item=6, stage=1, reason="규칙 다시 적용")
    _add(events, step="rescue", result="rescued", item=6, list="W", entry_id="W3", reason="W에 있어 되살림")
    events[0]["plan"]["scope_stage"] = 3
    s = count_events(rows_of(events))["three"]["seen"]
    assert (s["in_scope"], s["undecided"]) == (1, 3)       # 1만 범위 안. 3·5·6은 3단계 기록 없음
    events[0]["plan"]["scope_stage"] = 2
    s = count_events(rows_of(events))["three"]["seen"]
    assert (s["in_scope"], s["undecided"]) == (4, 0)       # 1·3·5·6. 6의 1단계 버림은 다시 되살림


# ---- 버린 쪽 표본을 열지 못함(검토 1/2 지적 4) ----

def add_sample(events, item, result, **kw):
    events.append({**{k: events[-1][k] for k in ("run", "source", "at")}, "seq": len(events) + 1,
                   "step": "sample", "result": result, "by": "ai:model-x", "item": item, **kw})


def test_sample_not_opened_is_counted_apart(events):
    before = count_events(rows_of(events))
    add_sample(events, 3, "open-failed", note="열지 못함(403)")      # 3은 1단계에서 버렸던 항목
    assert check_events(rows_of(events)) == []
    c = count_events(rows_of(events))
    assert c["samples"] == {"checked": 1, "wrong_drop": 0, "not_opened": 1}
    # 읽기 흐름과 본 비율은 그대로(표본 열기 실패는 읽기 실패가 아님)
    assert c["three"]["seen"] == before["three"]["seen"]
    assert c["flow"]["read_failed"] == {} and c["flow"]["read"] == before["flow"]["read"]
    assert "[버린 쪽 표본] 본 수 1, 잘못 버림 0, 열지 못함 1" in report(c)


def test_sample_opened_later_counts_as_checked(events):
    add_sample(events, 3, "open-failed", note="열지 못함(시간 초과)")
    add_sample(events, 3, "wrong-drop", reason="다시 여니 주제 안")
    c = count_events(rows_of(events))
    assert c["samples"] == {"checked": 2, "wrong_drop": 1, "not_opened": 0}


def test_sample_judged_then_open_failed_keeps_judgement(events):
    # 역순: 잘못 버림 판정 뒤 같은 항목을 다시 열다 실패해도 판정은 남음(검토 2/2 지적 2)
    add_sample(events, 3, "wrong-drop", reason="주제 안")
    add_sample(events, 3, "open-failed", note="다시 열다 실패(시간 초과)")
    assert check_events(rows_of(events)) == []
    c = count_events(rows_of(events))
    assert c["samples"] == {"checked": 2, "wrong_drop": 1, "not_opened": 0}


def test_sample_line_unchanged_without_not_opened(events):
    lines = report(count_events(rows_of(events))).splitlines()
    assert "[버린 쪽 표본] 본 수 1, 잘못 버림 0" in lines


def test_sample_not_opened_needs_dropped_item(events):
    add_sample(events, 1, "open-failed", note="열지 못함")
    assert [p.code for p in check_events(rows_of(events))] == ["E_SAMPLE_UNDROPPED"]


def test_candidates_line_shows_rescued(events):
    """이슈 #49, 검토 1/2 지적 1: 있던 "후보 N" 줄은 글자 그대로, 되살림과 번호 받은 항목 수는 다음 줄에.
    conftest: 모은 1~4, 되살림 3(버린 것에서)·5(W에서 새로) → 번호 받은 항목 5."""
    c = count_events(rows_of(events))
    assert c["flow"]["candidates"] == 4 and c["flow"]["numbered"] == 5
    lines = report(c).splitlines()
    assert lines[1] == "후보 4"
    assert lines[2] == "   +되살림 2: 버린 것에서 1, 다른 목록에서 새로 1 → 번호 받은 항목 5"


def test_candidates_line_unchanged_without_rescue(events):
    """되살림이 없으면 "후보 N" 줄은 전과 글자까지 같음. 범위안과 모으기 1~4, 멈춤만 남긴 기록."""
    stop = dict(events[-1])
    events[:] = renumber(events[:5] + [stop])
    c = count_events(rows_of(events))
    assert c["flow"]["rescued"] == 0 and c["flow"]["numbered"] == 4
    lines = report(c).splitlines()
    assert lines[1] == "후보 4" and not lines[2].startswith("   +되살림")


def test_same_origin_list_is_marked(events):
    """이슈 #49: 범위안 same_origin_lists에 든 검증 목록은 겹침 줄 끝에 같은 원천 표시. 숫자는 그대로."""
    events[0]["plan"]["same_origin_lists"] = ["W"]
    c = count_events(rows_of(events))
    w = c["three"]["overlap"]["W"]
    assert (w["found"], w["entries"], w["same_origin"]) == (1, 3, True)
    assert ("② 다른 목록과 겹침 W(목록 전체): 1 / 3 (33.3%) "
            "[같은 원천: 볼 곳과 구조상 같은 것을 담은 목록이라 겹침이 높게 나올 수 있음]") in report(c).splitlines()


def test_no_same_origin_mark_without_field(events):
    c = count_events(rows_of(events))
    assert "same_origin" not in c["three"]["overlap"]["W"]
    assert "② 다른 목록과 겹침 W(목록 전체): 1 / 3 (33.3%)" in report(c).splitlines()


def test_same_origin_name_must_be_a_verify_list(events):
    events[0]["plan"]["same_origin_lists"] = ["없는 목록"]
    problems = check_events(rows_of(events))
    assert [p.code for p in problems] == ["E_FIELD"] and "verify_lists에 없음" in problems[0].message


@pytest.mark.parametrize("value", ["W", ["W", 1], [1], [""], None, {"W": 1}],
                         ids=["글 하나", "숫자 섞인 목록", "숫자 목록", "빈 글", "null", "객체"])
def test_same_origin_lists_wrong_type_is_caught(events, value):
    """검토 1/2 지적 3: same_origin_lists는 글 목록(text_list). 아니면 E_FIELD 하나(목록 소속 검사는 덧붙지 않음)."""
    events[0]["plan"]["same_origin_lists"] = value
    problems = check_events(rows_of(events))
    assert [p.code for p in problems] == ["E_FIELD"] and "same_origin_lists" in problems[0].message


def test_same_origin_lists_empty_is_fine(events):
    events[0]["plan"]["same_origin_lists"] = []
    assert check_events(rows_of(events)) == []
    c = count_events(rows_of(events))
    assert "same_origin" not in c["three"]["overlap"]["W"]


# --- 이슈 #59: 지금 고른 것은 항목마다 마지막 고름 결정(picked/unpicked)을 따름, 자리별 수

def test_current_picks_follow_last_decision(events):
    # 지어낸 기록: 1 고름(방법) → 3 고름(데이터) → 1 뺌 → 5 고름(자리 안 적음) → 3 뺌 → 3 다시 고름(도구)
    _add(events, step="pick", result="picked", item=1, slot="method", reason="바로 씀")
    _add(events, step="pick", result="picked", item=3, slot="data", reason="자료가 큼")
    _add(events, step="pick", result="unpicked", item=1, reason="더 나은 것이 있음")
    _add(events, step="pick", result="picked", item=5, reason="사람이 고름", by="human:tester")
    _add(events, step="pick", result="unpicked", item=3, reason="약관 문제")
    _add(events, step="pick", result="picked", item=3, slot="tool", reason="약관 풀림")
    assert check_events(rows_of(events)) == []
    c = count_events(rows_of(events))
    # 지금 고른 것: 3(도구, 마지막 이유), 5(자리 없음). 1은 마지막 결정이 뺌이라 빠짐
    assert c["picks"] == {"count": 2, "items": [{"item": 3, "name": "c", "reason": "약관 풀림"},
                                                {"item": 5, "name": "e", "reason": "사람이 고름"}]}
    assert c["pick_slots"] == {"count": 2, "by_slot": {"data": 0, "method": 0, "tool": 1, "metric": 0},
                               "no_slot": 1, "unpicked": 1,
                               "by_item": [{"item": 3, "slot": "tool", "by": "rule:test"},
                                           {"item": 5, "slot": None, "by": "human:tester"}]}
    text = report(c)
    assert "[고른 것] 2개" in text
    assert "[고른 것 자리별] 고른 것 2개: 데이터 0, 방법·모델 0, 도구 1, 평가지표 0, 자리 안 적음 1 (뺀 것 1)" in text


def test_no_picks_still_shows_slot_line(events):
    c = count_events(rows_of(events))
    assert c["picks"] == {"count": 0, "items": []}
    assert c["pick_slots"] == {"count": 0, "by_slot": {"data": 0, "method": 0, "tool": 0, "metric": 0},
                               "no_slot": 0, "unpicked": 0, "by_item": []}
    text = report(c)
    assert "[고른 것]" not in text.replace("[고른 것 자리별]", "")     # 있던 줄은 고른 것이 있을 때만(그대로)
    assert "[고른 것 자리별] 고른 것 0개: 데이터 0, 방법·모델 0, 도구 0, 평가지표 0" in text


def test_slot_of_each_item_can_be_restored(events):
    # 검토 1/2 지적 1: 1번을 데이터로, 3번을 도구로 고르면 항목 번호별 자리를 JSON에서 되찾을 수 있음
    _add(events, step="pick", result="picked", item=1, slot="data", reason="바로 씀")
    _add(events, step="pick", result="picked", item=3, slot="tool", reason="손에 익음")
    c = count_events(rows_of(events))
    assert c["picks"]["items"] == [{"item": 1, "name": "a", "reason": "바로 씀"},      # 있던 구조 그대로
                                   {"item": 3, "name": "c", "reason": "손에 익음"}]
    assert c["pick_slots"]["by_item"] == [{"item": 1, "slot": "data", "by": "rule:test"},
                                         {"item": 3, "slot": "tool", "by": "rule:test"}]


def test_repick_same_item_other_slot_keeps_last(events):
    # 검토 1/2 지적 4: 같은 항목을 데이터로 고른 뒤 도구로 다시 고르면 마지막 자리·이유만 남고 고른 것은 1개
    _add(events, step="pick", result="picked", item=1, slot="data", reason="자료로 씀")
    _add(events, step="pick", result="picked", item=1, slot="tool", reason="도구로 씀")
    assert check_events(rows_of(events)) == []
    c = count_events(rows_of(events))
    assert c["picks"] == {"count": 1, "items": [{"item": 1, "name": "a", "reason": "도구로 씀"}]}
    assert c["pick_slots"]["by_slot"] == {"data": 0, "method": 0, "tool": 1, "metric": 0}
    assert c["pick_slots"]["by_item"] == [{"item": 1, "slot": "tool", "by": "rule:test"}]
    assert (c["pick_slots"]["count"], c["pick_slots"]["no_slot"], c["pick_slots"]["unpicked"]) == (1, 0, 0)


def test_cells_count_what_was_found_and_read_in_each_slot(events):
    """1 은 데이터로 모아 읽음, 2 는 데이터로 모아 읽지 않음, 3 은 데이터로 모았다가 도구로 고름(고른 자리를 따름), 5 는 자리 없이 읽음."""
    assert with_cells(c := count_events(rows_of(events)), events) == c      # 자리를 적지 않은 기록에는 판이 없다
    for e in events:
        if e["step"] == "collect" and e["item"] in (1, 2, 3):
            e["slot"] = "data"
    _add(events, step="pick", result="picked", item=3, slot="tool", reason="바로 씀")
    counts = count_events(rows_of(events))
    assert "cells" not in counts      # 묶음의 proof.json 에 그대로 적히는 것이라 칸을 더하지 않는다
    assert with_cells(counts, events)["cells"] == {"count": 4, "lit": 2, "no_slot": 1,
                 "by_slot": {"data": {"found": 2, "read": 1}, "method": {"found": 0, "read": 0}, "tool": {"found": 1, "read": 1}, "metric": {"found": 0, "read": 0}}}
