"""기록 시각 검사 계약(이슈 #27).

- E_AT_ORDER: 번호 순서(파일 순서)로 볼 때 시각이 앞 사건보다 이르면 문제. 같은 시각은 괜찮음
- E_AT_FUTURE: 기록 파일을 저장한 때보다 미래인 시각이면 문제(check_file·count_file이 파일 저장 시각을 넘김)
- 날짜만 있는 시각은 날짜끼리 비교한다. 날짜뿐인 기록(conftest, 공상과학 변환 기록)은 걸리지 않는다
- 시각끼리는 UTC로 바꿔 비교한다(시간대 없는 시각은 이 PC 시각으로 봄). 서머타임이 끝나 같은 현지 시각이
  두 번 와도 실제 순서로 본다(검토 1/2 지적 3). 날짜끼리 비교할 날짜는 이 PC의 현지 날짜
"""

import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import rows_of, saved_by_second
from fogmap.check import check_events, check_file
from fogmap.count import RecordError, count_file
from fogmap.record import dump

ROOT = Path(__file__).resolve().parents[1]


def codes(events, written_at=None):
    return [p.code for p in check_events(rows_of(events), written_at)]


def timed(events, start="2026-12-15T10:00", step_min=1):
    """사건마다 1분씩 늦어지는 시각을 붙임(맞는 기록)."""
    t0 = datetime.fromisoformat(start)
    for n, ev in enumerate(events):
        ev["at"] = (t0 + timedelta(minutes=n * step_min)).isoformat(timespec="minutes")
    return events


def test_increasing_times_pass(events):
    assert codes(timed(events)) == []


def test_same_minute_is_not_out_of_order(events):
    for ev in events:
        ev["at"] = "2026-12-15T10:00"
    assert codes(events) == []


def test_date_only_record_passes(events):
    # conftest의 기록은 모두 날짜만(2026-12-15). 저장한 날이 같은 날이어도 걸리지 않음
    assert codes(events, datetime(2026, 12, 15, 0, 1)) == []


def test_time_going_back_is_caught(events):
    timed(events)
    events[10]["at"] = "2026-12-15T09:30"           # 앞 사건들보다 이름
    found = codes(events)
    assert found.count("E_AT_ORDER") == 1


def test_late_written_time_then_correct_times_are_caught(events):
    # 끝에 한꺼번에 쓰며 앞쪽 시각을 늦게 지어 적으면, 그 뒤 실제 시각들이 거꾸로 감
    timed(events)
    events[3]["at"] = "2026-12-15T12:00"
    assert "E_AT_ORDER" in codes(events)


def test_date_only_after_time_on_same_day_is_fine(events):
    timed(events)
    events[5]["at"] = "2026-12-15"
    assert codes(events) == []


def test_time_date_only_then_earlier_time_is_caught(events):
    # 10:30 → 날짜만 → 10:10: 날짜만 있는 사건이 사이에 있어도 앞 시각(10:30)과 비교함(검토 1/2 지적 5)
    for ev in events:
        ev["at"] = "2026-12-15T10:00"
    events[4]["at"] = "2026-12-15T10:30"
    events[5]["at"] = "2026-12-15"
    for ev in events[6:]:
        ev["at"] = "2026-12-15T10:30"
    events[6]["at"] = "2026-12-15T10:10"
    problems = check_events(rows_of(events))
    assert [p.code for p in problems] == ["E_AT_ORDER"]
    assert "(seq 7)" in problems[0].where


def test_earlier_day_after_time_is_caught(events):
    timed(events)
    events[5]["at"] = "2026-12-14"
    assert "E_AT_ORDER" in codes(events)


def test_timezone_is_compared_as_local_time(events):
    timed(events)
    local = datetime.fromisoformat(events[5]["at"]).astimezone()
    events[5]["at"] = local.isoformat(timespec="minutes")       # 같은 때를 시간대 붙여 적음
    assert codes(events) == []
    events[6]["at"] = (local - timedelta(hours=2)).isoformat(timespec="minutes")
    assert "E_AT_ORDER" in codes(events)


def dst_end(events, first, second, k=10):
    """미국 동부 서머타임이 끝나는 2026-11-01. 01:00~02:00이 -04:00으로 한 번, -05:00으로 한 번 더 옴.
    k번째와 k+1번째 사이만 보도록 앞은 그보다 이른 때(04:30Z), 뒤는 늦은 때(07:00Z)로 둠."""
    for n, ev in enumerate(events):
        ev["at"] = "2026-11-01T00:30-04:00" if n < k else "2026-11-01T02:00-05:00"
    events[k]["at"], events[k + 1]["at"] = first, second
    return events


def test_dst_end_real_order_passes(events):
    # 01:45-04:00(05:45Z) 다음 01:15-05:00(06:15Z): 현지 시각은 거꾸로지만 실제로는 30분 뒤
    assert codes(dst_end(events, "2026-11-01T01:45-04:00", "2026-11-01T01:15-05:00")) == []


def test_dst_end_real_backward_is_caught(events):
    # 01:15-05:00(06:15Z) 다음 01:45-04:00(05:45Z): 현지 시각은 앞으로 가지만 실제로는 30분 거꾸로
    found = codes(dst_end(events, "2026-11-01T01:15-05:00", "2026-11-01T01:45-04:00"))
    assert found == ["E_AT_ORDER"]


def test_future_is_compared_in_utc(events):
    dst_end(events, "2026-11-01T01:45-04:00", "2026-11-01T01:15-05:00")
    saved = datetime(2026, 11, 1, 6, 0, tzinfo=timezone.utc)      # 05:45Z까지는 저장 전, 06:15Z부터 미래
    assert codes(events, saved).count("E_AT_FUTURE") == len(events) - 11


def test_future_time_is_caught(events):
    timed(events)
    saved = datetime(2026, 12, 15, 10, 20)           # 사건 21번째(10:20)까지는 저장 전, 그 뒤는 미래
    found = codes(events, saved)
    assert found.count("E_AT_FUTURE") == len(events) - 21
    assert codes(events, datetime(2026, 12, 16)) == []


def test_future_date_only_is_caught(events):
    events[-1]["at"] = "2026-12-16"
    assert "E_AT_FUTURE" in codes(events, datetime(2026, 12, 15, 23, 59))
    assert "E_AT_FUTURE" not in codes(events, datetime(2026, 12, 16, 0, 0))


@pytest.mark.parametrize("at, found", [("20:08:58", []), ("20:08:59", ["E_AT_FUTURE"]), ("20:09:00", ["E_AT_FUTURE"])])
def test_record_written_just_after_the_second_turns(tmp_path, events, at, found):
    # 20:08:58에 적었는데 파일의 저장 시각이 2ms 늦게 가 57.998로 남은 때(이슈 #598). 정말 미래인 시각은 그대로 걸림
    path = tmp_path / "r.jsonl"
    events[-1]["at"] = f"2026-12-28T{at}"
    dump(events, path)
    ns = int(datetime(2026, 12, 28, 20, 8, 58).timestamp()) * 10**9 - 2 * 10**6
    os.utime(path, ns=(ns, ns))
    assert [p.code for p in check_file(saved_by_second(path))] == found


def test_check_file_uses_file_save_time(tmp_path, events):
    path = tmp_path / "r.jsonl"
    dump(timed(events), path)                        # 2026-12-15 시각: 지금 저장한 파일보다 과거
    assert check_file(path) == []
    events[-1]["at"] = "2999-01-01T00:00"
    dump(events, path)
    assert [p.code for p in check_file(path)] == ["E_AT_FUTURE"]
    try:
        count_file(path)
        raise AssertionError("미래 시각이 있는 기록을 셈")
    except RecordError as e:
        assert "E_AT_FUTURE" in str(e)
    r = subprocess.run([sys.executable, "-m", "fogmap", "check", str(path)], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1 and "E_AT_FUTURE" in r.stdout
