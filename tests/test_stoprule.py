"""멈춤 기준 판정과 쓴 양 대조 계약(검토 PR #110 지적 4·5).

기대값은 fogmap/stoprule.py 머리말의 규칙에서: 충족은 증거가 있을 때만, 자유 글 조각은 확인 못 함, 갈래 하나가 충족이면 충족.
"""

import pytest

from fogmap import stoprule as s

AT = "2026-12-17T10:00"


def record(rule, picks=("data", "method", "tool", "metric"), first=True, extra=()):
    """검색어 q1~q4로 항목 1~4를 모음(q4에서 4번이 마지막). 1~3은 읽고 쓸모 있음, 4는 판정 없음. picks 자리마다 고름."""
    ev = [{"step": "scope", "plan": {"stop_rule": rule}}]
    for i in range(1, 5):
        ev.append({"step": "collect", "item": i, "query": f"q{i}"})
    for i in range(1, 4):
        ev.append({"step": "judge", "item": i, "useful": True})
    for n, slot in enumerate(picks, 1):
        ev.append({"step": "pick", "result": "picked", "item": n, "slot": slot, "reason": ("첫째: " if first else "함께: ") + "까닭"})
    ev += list(extra)
    ev.append({"step": "stop", "result": "stopped", "reason": "멈춤"})
    for n, e in enumerate(ev, 1):
        e.update(seq=n, at=AT)
    return ev


SEARCHES = ["q1", "q2", "q3", "q4"]


@pytest.mark.parametrize("usage, want", [({"search": 30, "open": 40}, s.MET), ({"search": 31, "open": 45}, s.MET),
                                         ({"search": 30, "open": 0}, s.UNMET), ({"search": 9, "open": 40}, s.UNMET),
                                         ({"search": 29, "open": 39}, s.UNMET), (None, s.UNKNOWN)])
def test_budget_used_up_means_both_limits(usage, want):
    """"다 씀"·"끝남"은 두 한도 모두(검토 2/2 지적 1)."""
    assert s.judge(record("검색 30·열기 40을 다 씀"), usage)["verdict"] == want
    assert s.judge(record("검색 30번·열기 40번 몫이 끝나면"), usage)["verdict"] == want


@pytest.mark.parametrize("usage, want", [({"search": 30, "open": 0}, s.MET), ({"search": 9, "open": 40}, s.MET), ({"search": 29, "open": 39}, s.UNMET)])
def test_budget_one_of_them_only_when_written(usage, want):
    assert s.judge(record("검색 30·열기 40 가운데 하나라도 다 쓰면"), usage)["verdict"] == want


def test_last_searches_need_proof_that_new_ones_are_not_useful():
    """마지막 검색 2번(q3·q4)의 새 후보 3·4: 3은 쓸모 있음, 4는 판정 없음 → 미충족. 둘 다 버리거나 쓸모 없음이면 충족."""
    rule = "마지막 검색 2번에서 새 쓸모 후보가 없을 때"
    use = {"search": 4, "open": 3}
    assert s.judge(record(rule), use, SEARCHES)["verdict"] == s.UNMET
    only_unjudged = "마지막 검색 1번에서 새 쓸모 후보가 없을 때"                # q4의 4번은 판정이 없어 쓸모 없다는 증거가 없음
    assert s.judge(record(only_unjudged), use, SEARCHES)["verdict"] == s.UNMET
    done = record(rule, extra=[{"step": "judge", "item": 3, "useful": False},
                               {"step": "filter", "result": "drop", "item": 4, "stage": 1, "reason": "주제 밖"}])
    assert s.judge(done, use, SEARCHES)["verdict"] == s.MET
    assert s.judge(record("마지막 검색 2번에서 새 후보가 없을 때"), use, SEARCHES)["verdict"] == s.UNMET


def test_last_searches_follow_usage_log_and_need_it():
    """마지막 검색은 사용량 기록의 실제 차례(결과 없는 검색 포함). 기록이 없거나 모자라면 확인 못 함(검토 2/2 지적 2)."""
    rule = "마지막 검색 1번에서 새 쓸모 후보가 없을 때"
    use = {"search": 5, "open": 3}
    assert s.judge(record(rule), use, SEARCHES + ["결과 없던 검색"])["verdict"] == s.MET
    assert s.judge(record("마지막 검색 2번에서 새 쓸모 후보가 없을 때"), use, SEARCHES + ["결과 없던 검색"])["verdict"] == s.UNMET
    assert s.judge(record(rule), use)["verdict"] == s.UNKNOWN                       # 검색 기록 없음
    assert s.judge(record(rule), use, [])["verdict"] == s.UNKNOWN
    assert s.judge(record("마지막 검색 5번에서 새 쓸모 후보가 없을 때"), use, SEARCHES)["verdict"] == s.UNKNOWN
    assert s.judge(record(rule), use, ["q4", "q1", "q2", "q3", "q4"])["verdict"] == s.UNKNOWN   # 반복 검색이라 어느 번째에서 나왔는지 모름


def test_item_state_follows_the_last_event():
    """버렸다가 되살려 쓸모 있음이 된 항목은 남은 쓸모 후보(검토 2/2 지적 3). 쓸모 판정도 마지막 것."""
    rule = "마지막 검색 2번에서 새 쓸모 후보가 없을 때"
    use = {"search": 4, "open": 3}
    revived = record(rule, extra=[{"step": "judge", "item": 3, "useful": False},
                                  {"step": "filter", "result": "drop", "item": 4, "stage": 1, "reason": "주제 밖"},
                                  {"step": "rescue", "result": "rescued", "item": 4, "reason": "표본에서 잘못 버림"},
                                  {"step": "judge", "item": 4, "useful": True}])
    assert s.judge(revived, use, SEARCHES)["verdict"] == s.UNMET
    changed = record(rule, extra=[{"step": "judge", "item": 3, "useful": False}, {"step": "judge", "item": 4, "useful": False},
                                  {"step": "judge", "item": 3, "useful": True}])
    assert s.judge(changed, use, SEARCHES)["verdict"] == s.UNMET


def test_supplement_search_must_happen_after_first_pick():
    rule = "네 자리 모두 첫째가 정해지고 자리별 마지막 보충 검색에서 새 후보가 나오지 않음"
    assert s.judge(record(rule), {"search": 4, "open": 3}, SEARCHES)["verdict"] == s.UNMET
    later = record(rule, extra=[{"step": "collect", "item": 5, "query": "q5"}])
    assert s.judge(later, {"search": 5, "open": 3})["verdict"] == s.UNKNOWN          # 자리별인지는 모름


def test_slots_and_first():
    rule = "네 자리마다 첫째가 정해지면 멈춤"
    assert s.judge(record(rule), None)["verdict"] == s.MET
    assert s.judge(record(rule, picks=("data", "method", "tool")), None)["verdict"] == s.UNMET
    assert s.judge(record(rule, first=False), None)["verdict"] == s.UNMET
    assert s.judge(record("네 자리마다 고른 것이 있으면", first=False), None)["verdict"] == s.MET


def test_free_text_is_unknown_and_one_met_branch_is_enough():
    rule = "네 자리와 요구 셋마다 고른 것이 있거나, 검색 30·열기 40을 다 씀"
    assert s.judge(record(rule), {"search": 3, "open": 3})["verdict"] == s.UNKNOWN
    assert s.judge(record(rule), {"search": 30, "open": 3})["verdict"] == s.UNKNOWN       # 몫은 둘 다여야
    assert s.judge(record(rule), {"search": 30, "open": 40})["verdict"] == s.MET
    assert s.judge(record(rule, picks=("data",)), {"search": 3, "open": 3})["verdict"] == s.UNMET


@pytest.mark.parametrize("text, codes", [
    ("검색 17/30, 열기 38/40", ["E_USAGE_CLAIM"]),
    ("웹 검색 **17번**, 페이지 열기 **37번**", []),
    ("페이지 열기: 38번 시도(몫 40)", ["E_USAGE_CLAIM"]),
    ("멈춤 기준: 검색 30번·열기 40번을 다 쓰거나", []),                 # 한도 글
    ("열기 37번 가운데 내용을 본 열기는 33번", []),                       # 낱말 바로 뒤의 수만
    ("검색 18번, 열기 37번", ["E_USAGE_CLAIM"])])
def test_reported_usage_matches_usage_log(text, codes):
    ev = record("검색 30·열기 40을 다 씀")
    usage = {"search": 17, "open": 37}
    assert [c for c, _ in s.usage_problems(ev, usage, found=text)] == codes
    ev[-1]["reason"] = text
    assert [c for c, _ in s.usage_problems(ev, usage)] == codes


def test_usage_log_matches_tool_calls():
    ev = record("검색 30·열기 40을 다 씀")
    usage = {"search": 17, "open": 37}
    assert s.usage_problems(ev, usage, tool_calls={"WebSearch": 17, "WebFetch": 37}) == []
    got = s.usage_problems(ev, usage, tool_calls={"WebSearch": 17, "WebFetch": 38})
    assert [c for c, _ in got] == ["E_USAGE_TOOLS"] and "열기 37" in got[0][1]


def test_usage_kinds_counts_second_column():
    text = "t\tsearch\tok\tq\nt\topen\tok\tu\nt\topen\t403\tu2\nt\tsearch\t0건\tq2\n\n"
    assert s.usage_kinds(text) == {"search": 2, "open": 2}
    assert s.usage_searches(text) == ["q", "q2"]


def test_supplement_with_zero_results_is_not_unmet():
    """고른 뒤 모은 항목이 없어도, 후보를 내지 않은 검색이 있으면 결과 0건인 보충 검색이었을 수 있음(검토 3/3 지적 1)."""
    rule = "네 자리 모두 첫째가 정해지고 자리별 마지막 보충 검색에서 새 후보가 나오지 않음"
    use = {"search": 5, "open": 3}
    assert s.judge(record(rule), use, SEARCHES + ["보충: 결과 없음"])["verdict"] == s.UNKNOWN
    assert s.judge(record(rule), use, SEARCHES)["verdict"] == s.UNMET               # 검색이 모두 고르기 전의 것
    assert s.judge(record(rule), use)["verdict"] == s.UNKNOWN                       # 사용량 기록 없음


def test_withdrawn_pick_does_not_fill_a_slot():
    """뒤에 unpicked로 뺀 고름은 자리를 채우지 않음(검토 3/3 지적 2). 다시 고르면 채움."""
    rule = "네 자리마다 첫째가 정해지면 멈춤"
    out = [{"step": "pick", "result": "unpicked", "item": 4, "reason": "다른 것으로 바꿈"}]
    assert s.judge(record(rule, extra=out), None)["verdict"] == s.UNMET
    again = out + [{"step": "pick", "result": "picked", "item": 4, "slot": "metric", "reason": "첫째: 다시 고름"}]
    assert s.judge(record(rule, extra=again), None)["verdict"] == s.MET


def test_unread_condition_keeps_branch_unknown():
    """해석하지 못한 조건이 남으면 아는 조각이 모두 충족이어도 확인 못 함(검토 3/3 지적 3)."""
    assert s.judge(record("네 자리마다 첫째가 정해지면 멈춤"), None)["verdict"] == s.MET
    assert s.judge(record("네 자리마다 첫째가 정해지고 독립 검증 목록과 겹침이 절반 넘으면 멈춤"), None)["verdict"] == s.UNKNOWN
    got = s.judge(record("네 자리 고름과 독립 검증을 모두 마치면"), None)
    assert got["verdict"] == s.UNKNOWN and any(c[0] == "해석 못 한 조건" for p in got["parts"] for c in p["clauses"])
