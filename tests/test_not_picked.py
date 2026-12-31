"""고르지 않은 이유 계약(결정 025, 이슈 #105): 판정한 항목은 고르거나, 고르지 않은 이유가 기록에 있어야 한다(쓸모 없음은 판정 이유).

conftest의 기록에서 쓸모 있음은 항목 1·5(5는 쓸모 없음 뒤 다시 쓸모 있음), 항목 3은 쓸모 없음. 고름 사건은 없음.
항목 3의 판정에는 이유가 없으므로, 따로 적지 않은 테스트에서는 at()이 이유를 붙여 둔다.
"""

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from conftest import rows_of
from fogmap.check import check_events
from fogmap.count import RecordError, count_events
from fogmap.record import dump

ROOT = Path(__file__).resolve().parents[1]
CODE = "E_NOT_PICKED_NO_REASON"
NEW, OLD = "2026-12-16T16:00+09:00", "2026-12-16T15:59+09:00"


def at(events, when):
    for ev in events:
        ev["at"] = when
        if ev["step"] == "judge" and ev["item"] == 3:
            ev["reason"] = "너무 큼"
    return events


def add(events, step, result, item, **kw):
    base = {k: events[-1][k] for k in ("run", "by", "source", "at")}
    events.append({"seq": len(events) + 1, **base, "step": step, "result": result, "item": item, **kw})


def found(events):
    """(문제, 경고)를 [(코드, 사건 번호)]로."""
    warnings = []
    problems = check_events(rows_of(events), warnings=warnings)
    return tuple([(p.code, int(p.where.split("seq ")[1].rstrip(")"))) for p in ps] for ps in (problems, warnings))


def judged_at(events, item):
    return [ev["seq"] for ev in events if ev["step"] == "judge" and ev["item"] == item][-1]


def test_useful_without_decision_is_problem(events):
    """쓸모 있음 둘(1·5)만, 마지막 판정 줄을 가리킴. 쓸모 없음(3)과 안 읽은 것은 걸리지 않음."""
    at(events, NEW)
    assert found(events) == ([(CODE, judged_at(events, 1)), (CODE, judged_at(events, 5))], [])


def test_picked_or_reasoned_passes(events):
    at(events, NEW)
    add(events, "pick", "picked", 1, reason="바로 씀")
    assert found(events)[0] == [(CODE, judged_at(events, 5))]
    add(events, "pick", "unpicked", 5, reason="항목 1이 같은 일을 더 쉽게 함")
    assert found(events) == ([], [])
    assert count_events(rows_of(events))["picks"]["count"] == 1


def test_decision_without_reason_does_not_count(events):
    at(events, NEW)
    add(events, "pick", "picked", 1, reason="바로 씀")
    add(events, "pick", "unpicked", 5)
    assert {c for c, _ in found(events)[0]} == {CODE, "E_NO_REASON"}


def test_last_judgement_wins(events):
    """쓸모 있음 뒤 이유를 적고 쓸모 없음으로 바꾸면 걸리지 않음. 거꾸로 바꾸면 걸림."""
    at(events, NEW)
    add(events, "judge", "0", 1, useful=False, reason="다시 보니 맞지 않음")
    add(events, "judge", "A", 3, useful=True)
    assert found(events)[0] == [(CODE, judged_at(events, 3)), (CODE, judged_at(events, 5))]


def test_useless_without_reason_is_problem(events):
    """이유 없는 쓸모 없음(3)도 문제. 쓸모 있음(1) 뒤에 이유 없이 쓸모 없음으로 바꿔 빠져나갈 수 없음(검토 1/2 지적 1)."""
    at(events, NEW)
    add(events, "pick", "unpicked", 5, reason="항목 1이 나음")
    del events[judged_at(events, 3) - 1]["reason"]
    add(events, "judge", "0", 1, useful=False)
    assert found(events)[0] == [(CODE, judged_at(events, 1)), (CODE, judged_at(events, 3))]
    add(events, "judge", "0", 1, useful=False, reason="다시 보니 맞지 않음")      # 판정 이유로
    add(events, "pick", "unpicked", 3, reason="너무 큼")                          # 또는 고르지 않은 이유로
    assert found(events) == ([], [])


@pytest.mark.parametrize("later, old", [(None, True), ("2026-12-16", True), ("2026-12-16T15:59", True), ("2026-12-16T16:00", False),
                                        ("2026-12-16T17:00+09:00", False), ("2026-12-17T09:00", False)])
def test_date_only_start_on_rule_day_uses_first_time(events, later, old):
    """첫 사건이 2026-12-16 날짜뿐이면 시각이 있는 첫 사건으로 가름. 시각이 하나도 없으면 옛 기록(검토 1/2 지적 2)."""
    at(events, "2026-12-16")
    for ev in events[3:] if later else []:
        ev["at"] = later
    assert [len(x) for x in found(events)] == ([0, 2] if old else [2, 0])


def test_first_time_decides_not_the_last(events):
    """날짜뿐인 첫 사건 뒤 15:59에 시작해 16:30까지 이어진 기록은 옛 기록."""
    at(events, "2026-12-16")
    for n, ev in enumerate(events[3:]):
        ev["at"] = "2026-12-16T15:59" if n == 0 else "2026-12-16T16:30"
    assert [len(x) for x in found(events)] == [0, 2]


@pytest.mark.parametrize("zone", ["UTC0", "KST-9", "PST8"])
def test_time_without_zone_does_not_depend_on_computer(zone):
    """시간대 없는 시각은 어느 PC에서 봐도 한국 시각."""
    code = "from fogmap.check import before_not_picked_rule as b; print([b(x, x) for x in ('2026-12-16T15:59', '2026-12-16T16:00')])"
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**os.environ, "TZ": zone}, capture_output=True, text=True)
    assert r.stdout.strip() == "[True, False]", r.stderr


@pytest.mark.parametrize("when", [OLD, "2026-12-16T06:59Z", "2026-12-15", "2026-12-16"])
def test_record_started_before_rule_is_warning_only(events, when):
    """규칙 전에 시작한 기록(날짜만 있으면 규칙이 생긴 날까지)은 경고, 세기도 됨."""
    at(events, when)
    problems, warnings = found(events)
    assert problems == [] and [c for c, _ in warnings] == [CODE, CODE]
    assert count_events(rows_of(events))["flow"]["useful"] == 2


@pytest.mark.parametrize("when", [NEW, "2026-12-16T07:00Z", "2026-12-17"])
def test_record_started_at_rule_is_problem(events, when):
    at(events, when)
    problems, warnings = found(events)
    assert [c for c, _ in problems] == [CODE, CODE] and warnings == []
    with pytest.raises(RecordError, match=CODE):
        count_events(rows_of(events))


def test_old_record_continued_later_stays_old(events):
    """규칙 전에 시작한 기록에 뒤에 덧붙여도(설치 대상 확인 등) 경고 그대로: 시작한 때로 봄."""
    at(events, OLD)
    add(events, "human", "redo", 1, quote="더 봐 주세요")
    events[-1].update(at="2026-12-20T10:00+09:00", by="human:tester")
    assert [len(x) for x in found(events)] == [0, 2]


def test_cli_shows_warning_and_problem(tmp_path, events):
    path = tmp_path / "r.jsonl"

    def run(when):
        dump(at(events, when), path)
        later = datetime(2026, 12, 18).timestamp()           # 저장한 때를 기록의 날짜 뒤로(E_AT_FUTURE와 섞이지 않게)
        os.utime(path, (later, later))
        return subprocess.run([sys.executable, "-m", "fogmap", "check", str(path)], cwd=ROOT,
                              capture_output=True, text=True, encoding="utf-8")
    r = run("2026-12-15")
    assert r.returncode == 0 and f"{CODE} 2개" in r.stdout and "경고" in r.stdout and "문제 0개" in r.stdout
    r = run("2026-12-17")
    assert r.returncode == 1 and r.stdout.count(CODE) == 2 and "경고" not in r.stdout


@pytest.mark.parametrize("task", ["iss", "dalmeong", "galaxy"])
def test_kept_third_version_runs_follow_rule(task):
    """셋째 판으로 다시 잰 기록: 규칙 뒤에 시작했고(경고가 아니라 문제로 보는 기록) 검사 문제 0개."""
    from fogmap.record import load
    warnings = []
    rows = load(ROOT / "eval" / "runs" / task / "fogmap-v3" / "record.jsonl")
    assert check_events(rows, warnings=warnings) == [] and warnings == []
    without = [(n, ev, err) for n, ev, err in rows if ev.get("result") != "unpicked"]
    assert CODE in {p.code for p in check_events(without)}
