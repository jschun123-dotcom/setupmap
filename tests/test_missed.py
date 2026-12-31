"""넷째 숫자(아직 못 찾았을 수, 이슈 #234) 계약. 기대값은 서비스 명세 R-17의 식으로 손으로 계산.

전체 N = (n1+1)(n2+1)/(m+1) - 1, 못 찾았을 수 = N - (n1+n2-m), 분산 = (n1+1)(n2+1)(n1-m)(n2-m) / ((m+1)^2 (m+2)),
95% 범위 = ±1.96√분산(아래끝은 0에서 자름). 가운데 반올림, 아래끝 내림, 위끝 올림.
"""

from pathlib import Path

import pytest

from conftest import renumber, rows_of
from fogmap.count import count_events, count_file, estimate_missed, report
from fogmap.record import HISTORY_PREFIX
from fogmap.view import render

RUNS = Path(__file__).resolve().parent.parent / "eval" / "runs"
H1, H2 = HISTORY_PREFIX + "도구 1", HISTORY_PREFIX + "도구 2"


def with_history(events, lines):
    """conftest 기록(모은 항목 1~4) 끝에 이력과 맞춰 본 줄을 더함. lines: (목록, 줄 이름, 겹친 항목 또는 None, 되살린 항목 또는 None[, 주소])"""
    out = list(events)
    for n, (lst, entry, item, rescued, *url) in enumerate(lines, 1):
        base = {"run": "t", "by": "rule:test", "source": "h", "at": events[-1]["at"], "list": lst, "entry_id": f"h#{n}"}
        out.append({**base, "step": "crosscheck", "entry": entry, "result": "found" if item else "missing", **({"item": item} if item else {}),
                    **({"url": url[0]} if url else {})})
        if rescued:
            out.append({**base, "step": "rescue", "result": "rescued", "item": rescued, "name": entry, "reason": "이력에만 있음"})
    return renumber(out)


def counted(events, lines):
    return count_events(rows_of(with_history(events, lines)), require_clean=False)


def page(events):
    return render(events, count_events(rows_of(events), require_clean=False))


@pytest.mark.parametrize("a,b,m,want", [
    # 75·75/25 = 225. 분산 100·100·5625/(625·26) = 3461.5, 1.96·58.84 = 115.3 → 109.7 ~ 340.3
    (99, 99, 24, (225, 109, 341)),
    # 3·4/2 = 6. 분산 5·6·12/(4·3) = 30, 1.96·5.477 = 10.7 → 아래끝은 0에서 자름, 위끝 16.7
    (4, 5, 1, (6, 0, 17)),
    # 2·1/3 = 0.67 → 1. 분산 5·4·2/(9·4) = 1.11, 1.96·1.054 = 2.07 → 위끝 2.73
    (4, 3, 2, (1, 0, 3)),
    # 다른 쪽이 찾은 것을 우리가 다 찾음: 식의 값이 0
    (10, 3, 3, (0, 0, 0)),
])
def test_formula_matches_hand_calculation(a, b, m, want):
    got = estimate_missed(a, b, m)
    assert (got["status"], got["route_a"], got["route_b"], got["common"]) == ("estimated", a, b, m)
    assert (got["missing"], got["low"], got["high"]) == want


@pytest.mark.parametrize("a,b,why", [(4, 5, "함께 찾은 것이 0"), (4, 0, "한 경로만 있음"), (0, 0, "한 경로만 있음")])
def test_no_common_is_not_estimable(a, b, why):
    got = estimate_missed(a, b, 0)
    assert got["status"] == "not_estimable" and why in got["why"]
    assert (got["missing"], got["low"], got["high"]) == (None, None, None)


def test_routes_count_each_thing_once(events):
    m = counted(events, [
        (H1, "a", 1, None), (H2, "A 다른 이름", 1, None),       # 두 도구가 같은 우리 항목을 찾음: 한 번
        (H1, "새것", None, 6), (H2, "새 것", None, 6),           # 되살려 같은 번호를 받음: 한 번
        (H1, "번호 없음", None, None), (H2, "번호  없음", None, None),   # 번호가 없으면 이름으로: 한 번
        (H2, "e", 5, None),                                    # 5는 우리가 모은 것이 아니라 W에서 되살린 것: 함께 찾은 것 아님
    ])["missed"]
    # A = 모은 항목 1~4, B = {1, 6, 번호 없음, 5}, 함께 = {1} → 3·3/2 = 4.5 → 5
    assert (m["route_a"], m["route_b"], m["common"], m["missing"]) == (4, 4, 1, 5)


U1, U2 = "https://a.example.org/data", "https://b.example.org/data"


@pytest.mark.parametrize("lines,b", [
    # 같은 제목, 다른 자료
    ([(H1, "자료", None, 6), (H2, "자료", None, 7)], 2),                    # 번호가 서로 다르면 이름이 같아도 따로
    ([(H1, "자료", None, None, U1), (H2, "자료", None, None, U2)], 2),      # 번호가 없으면 주소가 다르면 따로
    ([(H1, f"자료 {U1}", None, None), (H2, f"자료 {U2}", None, None)], 2),  # 주소가 이름 칸에 적힌 것도
    # 이름이 달라도 주소가 같으면 하나(끝 /와 # 조각은 무시)
    ([(H1, "자료", None, None, U1), (H2, "다른 이름", None, None, U1 + "/#x")], 1),
    # 번호 유무가 섞인 같은 자료
    ([(H1, "자료", None, 6), (H2, " 자료", None, None)], 1),                # 한쪽에만 번호: 이름으로 이음
    ([(H1, "자료", None, None), (H2, "자료", None, 6)], 1),                 # 줄 차례가 달라도 같음
    ([(H1, "자료", None, 6, U1), (H2, "다른 이름", None, None, U1)], 1),     # 한쪽에만 번호: 주소로 이음
    ([(H1, "자료", None, None, U1), (H2, "자료", None, None)], 1),          # 한쪽에만 주소: 이름으로 이음
    # 한쪽에만 번호가 있고 제목이 같아도 양쪽 주소가 다르면 따로(줄 차례가 달라도)
    ([(H1, "자료", None, 6, U1), (H2, "자료", None, None, U2)], 2),
    ([(H1, "자료", None, None, U2), (H2, "자료", None, 6, U1)], 2),
    # 한쪽이라도 주소가 없으면 이름으로 이음
    ([(H1, "자료", None, 6), (H2, "자료", None, None, U2)], 1),
    ([(H1, "자료", None, 6, U1), (H2, "자료", None, None)], 1),
    # 한 주소를 항목 둘이 함께 쓰면(한 글의 자료와 지표) 주소만으로는 어느 것인지 몰라 따로
    ([(H1, "자료", None, 6, U1), (H1, "지표", None, 7, U1), (H2, "방법", None, None, U1)], 3),
])
def test_same_thing_by_number_address_then_name(events, lines, b):
    m = counted(events, [(H1, "a", 1, None), *lines])["missed"]         # 함께 찾은 것은 늘 항목 1 하나
    assert (m["route_a"], m["route_b"], m["common"]) == (4, b + 1, 1)


def test_same_name_as_our_item_joins_only_when_numbered(events):
    """우리 항목 1(a)을 찾은 줄이 있으면 번호 없는 a도 그것. 이름이 같아도 번호가 다른 되살림(6)은 따로."""
    m = counted(events, [(H1, "에이", 1, None), (H2, "A", None, None), (H2, "a", None, 6)])["missed"]
    assert (m["route_b"], m["common"]) == (2, 1)


def test_address_of_numbered_item_comes_from_collect_and_rescue_too(events):
    """번호 있는 항목의 주소는 모으기 출처와 되살림 덧붙임에도 있음: 그것과 다르면 제목이 같아도 따로."""
    lines = [(H1, "a", 1, None), (H1, "자료", None, 6), (H2, "a", None, None, U2), (H2, "자료", None, None, U2 + "2")]
    made = with_history(events, lines)
    next(e for e in made if e["step"] == "rescue" and e["item"] == 6)["note"] = f"주소 {U1}"
    m = count_events(rows_of(made), require_clean=False)["missed"]
    assert (m["route_b"], m["common"]) == (4, 1)


def test_other_verify_lists_are_not_the_second_route(events):
    # conftest의 W는 다른 도구의 이력이 아님 → 한 경로만 있는 기록
    c = count_events(rows_of(events))
    assert c["missed"]["status"] == "not_estimable" and c["missed"]["route_b"] == 0
    assert "추정 불가 — 다른 도구의 조사 이력과 맞춰 본 기록이 없음(한 경로만 있음)" in report(c)


LINES = [(H1, "a", 1, None)] + [(H1, f"새것 {i}", None, i) for i in (6, 7, 8, 9)]      # n1 4, n2 5, m 1


def test_report_and_page_show_range_and_limit(events):
    text = report(counted(events, LINES))
    assert "④ 아직 못 찾았을 수(추정): 약 6 (95% 범위 0~17)" in text
    assert "우리가 모은 것 4, 다른 도구가 찾은 것 5, 함께 찾은 것 1" in text
    h = page(with_history(events, LINES))
    for x in (text, h):
        assert "낙관적일 수 있음: 두 경로가 서로 기대면 적게 나옴" in x
    for key, n in (("missing", 6), ("low", 0), ("high", 17), ("route_a", 4), ("route_b", 5), ("common", 1)):
        assert f'data-num="[&quot;missed&quot;, &quot;{key}&quot;]" data-kind="int">{n}</b>' in h


def test_page_says_not_estimable_without_numbers(events):
    h = page(with_history(events, [(H1, "새것", None, 6)]))
    assert "추정 불가" in h and "두 경로가 함께 찾은 것이 0" in h
    assert "&quot;missing&quot;" not in h and "95%" not in h


@pytest.mark.parametrize("task,want", [
    ("iss", (75, 71, 19, 146)),           # 56·52/20 = 145.6
    ("galaxy", (56, 45, 15, 77)),         # 41·30/16 = 76.9
    ("moonquake", (51, 29, 5, 184)),      # 46·24/6 = 184
])
def test_real_runs(task, want):
    m = count_file(RUNS / task / "fogmap-v4" / "record.jsonl")["missed"]
    assert (m["route_a"], m["route_b"], m["common"], m["missing"]) == want
    assert m["low"] <= m["missing"] <= m["high"]
