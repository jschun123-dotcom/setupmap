"""기록 검사 계약: 맞는 기록은 문제 0개, 틀린 곳 하나마다 그 문제 코드 하나만 나온다."""

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import renumber, rows_of
from fogmap.check import check_events, check_file
from fogmap.record import dump

ROOT = Path(__file__).resolve().parents[1]


def codes(events):
    return {p.code for p in check_events(rows_of(events))}


def find(events, **kw):
    return next(i for i, ev in enumerate(events) if all(ev.get(k) == v for k, v in kw.items()))


def test_valid_record_has_no_problem(events):
    assert check_events(rows_of(events)) == []


def test_drop_without_reason(events):
    del events[find(events, step="filter", item=3, stage=1)]["reason"]
    assert codes(events) == {"E_NO_REASON"}


def test_drop_with_blank_reason(events):
    events[find(events, step="filter", item=2, stage=2)]["reason"] = "  "
    assert codes(events) == {"E_NO_REASON"}


def test_rescue_without_reason(events):
    del events[find(events, step="rescue", item=3)]["reason"]
    assert codes(events) == {"E_NO_REASON"}


def test_pass_needs_no_reason(events):
    assert "reason" not in events[find(events, step="filter", item=1, stage=1)]
    assert codes(events) == set()


def test_missing_event_number(events):
    del events[find(events, step="human")]          # seq를 다시 매기지 않음 → 번호 하나 빠짐
    problems = check_events(rows_of(events))
    assert {p.code for p in problems} == {"E_SEQ_GAP"}
    assert "1개" in problems[0].message


def test_duplicate_event_number(events):
    events[5]["seq"] = events[4]["seq"]
    assert "E_SEQ_DUP" in codes(events)


def test_missing_item_number(events):
    # 항목 1, 2, 4 ... 처럼 3을 건너뜀: 항목 3의 사건을 모두 6으로 바꿈
    for ev in events:
        if ev.get("item") == 3:
            ev["item"] = 6
    assert codes(events) == {"E_ITEM_GAP"}


def test_assigned_but_not_read(events):
    del events[find(events, step="judge", item=3)]   # 읽지 않았으니 판정도 없음
    del events[find(events, step="read", item=3)]
    renumber(events)
    problems = check_events(rows_of(events))
    assert {p.code for p in problems} == {"E_UNREAD"}
    assert "3" in problems[0].message


@pytest.mark.parametrize("value", [None, ""])
def test_event_without_source(events, value):
    i = find(events, step="read", item=1)
    if value is None:
        del events[i]["source"]
    else:
        events[i]["source"] = value
    assert codes(events) == {"E_NO_SOURCE"}


@pytest.mark.parametrize("value", [None, "", "12/15/2026", "2026-12-15 10:00"])
def test_event_without_valid_date(events, value):
    i = find(events, step="judge", item=1)
    if value is None:
        del events[i]["at"]
    else:
        events[i]["at"] = value
    assert codes(events) == {"E_NO_DATE"}


@pytest.mark.parametrize("value", ["2026-12-15", "2026-12-15T10:30", "2026-12-15T10:30:05+09:00"])
def test_valid_date_forms(events, value):
    events[0]["at"] = value
    assert codes(events) == set()


def test_who_decided_is_required(events):
    events[find(events, step="judge", item=3)]["by"] = "sonnet"
    assert codes(events) == {"E_BY"}


def test_unknown_item(events):
    events[find(events, step="read", item=1)]["item"] = 9
    assert "E_ITEM_UNKNOWN" in codes(events)


def test_new_item_by_rescue_needs_name(events):
    del events[find(events, step="rescue", item=5)]["name"]
    assert "E_ITEM_UNKNOWN" in codes(events)


def test_scope_must_come_first(events):
    scope = events.pop(0)
    events.insert(3, scope)
    renumber(events)
    assert codes(events) == {"E_SCOPE_LATE"}


def test_unknown_step_and_bad_result(events):
    events[find(events, step="read", item=1)]["step"] = "skim"
    events[find(events, step="filter", item=1, stage=1)]["result"] = "maybe"
    assert codes(events) >= {"E_STEP"}


def test_bad_json_line(tmp_path, events):
    p = tmp_path / "r.jsonl"
    dump(events, p)
    with open(p, "a", encoding="utf-8") as f:
        f.write("{not json\n")
    assert {x.code for x in check_file(p)} == {"E_JSON"}


def _cli(*args):
    return subprocess.run([sys.executable, "-m", "fogmap", *args], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8")


def test_cli_exit_codes(tmp_path, events):
    good, bad = tmp_path / "good.jsonl", tmp_path / "bad.jsonl"
    dump(events, good)
    del events[find(events, step="filter", item=3, stage=1)]["reason"]
    dump(events, bad)
    r = _cli("check", str(good))
    assert r.returncode == 0 and "문제 0개" in r.stdout
    r = _cli("check", str(bad))
    assert r.returncode == 1 and "E_NO_REASON" in r.stdout
    r = _cli("count", str(bad))
    assert r.returncode == 1


def test_cli_count_json(tmp_path, events):
    p = tmp_path / "good.jsonl"
    dump(events, p)
    r = _cli("count", "--json", str(p))
    assert r.returncode == 0
    assert json.loads(r.stdout)["flow"]["useful"] == 2


# --- 검토 1/2 지적 1: 빈 값·글이 아닌 값·달력에 없는 날짜

@pytest.mark.parametrize("value", [[], {}, 0, False])
def test_reason_must_be_text(events, value):
    events[find(events, step="filter", item=3, stage=1)]["reason"] = value
    assert codes(events) == {"E_NO_REASON"}


@pytest.mark.parametrize("value", [False, [], 0])
def test_source_must_be_text(events, value):
    events[find(events, step="read", item=1)]["source"] = value
    assert codes(events) == {"E_NO_SOURCE"}


@pytest.mark.parametrize("value", ["2026-02-30", "2026-13-01", "2026-12-15T25:00", "2026-12-15T10:61"])
def test_date_must_exist(events, value):
    events[find(events, step="read", item=1)]["at"] = value
    assert codes(events) == {"E_NO_DATE"}


def test_name_must_be_text(events):
    events[find(events, step="collect", item=2)]["name"] = ["b"]
    assert codes(events) == {"E_FIELD"}


# --- 지적 2: 사건 번호는 파일 순서대로 1, 2, 3 …

def test_event_numbers_from_zero(events):
    for ev in events:
        ev["seq"] -= 1
    assert "E_SEQ_GAP" in codes(events)


def test_event_numbers_out_of_order(events):
    events[3]["seq"], events[4]["seq"] = events[4]["seq"], events[3]["seq"]
    assert codes(events) == {"E_SEQ_ORDER"}


def test_huge_event_number_does_not_build_range(events):
    events[-1]["seq"] = 10 ** 15
    problems = check_events(rows_of(events))
    assert {p.code for p in problems} == {"E_SEQ_GAP"}
    assert str(10 ** 15 - len(events)) in problems[0].message


def test_huge_item_number_does_not_build_range(events):
    for ev in events:
        if ev.get("item") == 4:
            ev["item"] = 10 ** 15
    assert codes(events) == {"E_ITEM_GAP"}


# --- 지적 4: 한 파일은 조사 하나, 판정 전에 읽음

def test_one_run_per_file(events):
    events[find(events, step="read", item=1)]["run"] = "other"
    assert codes(events) == {"E_RUN"}


def test_judge_needs_read_first(events):
    i = find(events, step="read", item=1)
    events.insert(len(events), events.pop(i))       # 읽음을 판정 뒤로 옮김
    renumber(events)
    assert codes(events) == {"E_JUDGE_UNREAD"}


def test_judge_without_any_read(events):
    events = [ev for ev in events if not (ev["step"] in ("assign", "read") and ev.get("item") == 1)]
    renumber(events)
    assert codes(events) == {"E_JUDGE_UNREAD"}


# --- 지적 8: 바꾼 범위안과 사람이 고른 것에도 이유

def test_scope_change_needs_reason(events):
    again = {**events[0], "seq": len(events) + 1, "at": "2026-12-16"}
    events.append(again)
    assert codes(events) == {"E_NO_REASON"}
    events[-1]["reason"] = "사람이 소리 자료도 넣으라고 함"
    assert codes(events) == set()


def test_pick_needs_reason(events):
    events.append({**events[-1], "seq": len(events) + 1, "step": "pick", "result": "picked", "item": 1,
                   "by": "human:tester"})
    del events[-1]["reason"]
    assert codes(events) == {"E_NO_REASON"}


# --- 이슈 #59: 고른 것 빼기(unpicked)와 자리(slot)

def _pick(events, result, **kw):
    ev = {**events[-1], "seq": len(events) + 1, "step": "pick", "result": result, "item": 1,
          "by": "ai:tester", "reason": "바로 씀"}
    ev.update(kw)
    events.append(ev)
    return ev


def test_pick_with_slot_and_unpick_pass(events):
    for slot in ("data", "method", "tool", "metric"):
        _pick(events, "picked", slot=slot)
    _pick(events, "unpicked", reason="더 나은 것이 있음")
    assert codes(events) == set()


def test_unpick_needs_reason(events):
    del _pick(events, "unpicked")["reason"]
    assert codes(events) == {"E_NO_REASON"}


def test_unpick_of_unread_item_is_refused(events):
    _pick(events, "unpicked", item=2)                # 2는 읽지 않음(읽지 않은 항목의 고름 거부 그대로)
    assert codes(events) == {"E_PICK_UNREAD"}


def test_pick_slot_outside_the_twelve_slots(events):
    _pick(events, "picked", slot="없는 자리")
    assert codes(events) == {"E_FIELD"}


def test_pick_other_result_still_refused(events):
    _pick(events, "dropped")
    assert codes(events) == {"E_STEP"}


# --- 검토 2/2 남은 문제 1·3·4: 칸은 있는데 값이 엉뚱함

def test_judge_with_null_item(events):
    _ev = {**events[-1], "seq": len(events) + 1, "step": "judge", "result": "A", "item": None, "useful": True}
    _ev.pop("reason", None)
    events.append(_ev)
    assert "E_FIELD" in codes(events)


def test_plan_null_and_scope_stage_zero(events):
    events[0]["plan"] = None
    assert "E_FIELD" in codes(events)


def test_scope_stage_zero(events):
    events[0]["plan"]["scope_stage"] = 0
    assert codes(events) == {"E_FIELD"}


def test_duplicate_subsets(events):
    events[find(events, step="crosscheck", entry_id="W2")]["subsets"] = ["영상", "영상"]
    assert codes(events) == {"E_FIELD"}


def test_list_as_step_or_result_does_not_crash(events):
    events[find(events, step="read", item=1)]["result"] = []
    events[find(events, step="read", item=3)]["step"] = ["read"]
    assert "E_FIELD" in codes(events) and "E_STEP" in codes(events)


# --- 이슈 #19: 없는 파일 경로는 긴 오류 대신 한 줄 안내(끝 코드 2)

@pytest.mark.parametrize("cmd", ["check", "count", "sample"])
@pytest.mark.parametrize("kind", ["missing", "folder"])
def test_cli_bad_path_is_one_line(tmp_path, cmd, kind):
    path = tmp_path / "없음.jsonl" if kind == "missing" else tmp_path
    r = _cli(cmd, str(path))
    assert r.returncode == 2
    assert "Traceback" not in r.stderr
    lines = r.stderr.strip().splitlines()
    assert len(lines) == 1 and "기록 파일을 열 수 없음" in lines[0] and str(path) in lines[0]
    assert r.stdout == ""


def test_convert_bad_folder_is_one_line(tmp_path):
    r = subprocess.run([sys.executable, "-m", "fogmap.convert_sf", str(tmp_path / "없는 폴더"), str(tmp_path / "o.jsonl")],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 2 and "Traceback" not in r.stderr
    assert len(r.stderr.strip().splitlines()) == 1 and "원자료 폴더를 열 수 없음" in r.stderr
    r = subprocess.run([sys.executable, "-m", "fogmap.convert_sf", str(tmp_path), str(tmp_path / "o.jsonl")],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 2 and "Traceback" not in r.stderr        # 폴더는 있는데 원자료 파일이 없음
    assert len(r.stderr.strip().splitlines()) == 1 and "원자료 파일을 열 수 없음" in r.stderr
    assert not (tmp_path / "o.jsonl").exists()


# ---------------------------------------------------------------- 설치 대상 확인 사건(이슈 #72 검토 2/2)

def _with_target(events, **kw):
    ev = {"seq": 0, "run": "t", "step": "target", "result": "confirmed", "by": "human:tester",
          "source": "https://registry.npmjs.org/a/latest", "at": "2026-12-15", "item": 1, "target": "a", **kw}
    return renumber(events + [{k: v for k, v in ev.items() if v is not None}])


def test_target_event_after_stop_passes(events):
    assert check_events(rows_of(_with_target(events)), None) == []


@pytest.mark.parametrize("kw, code", [({"target": None}, "E_FIELD"), ({"target": ""}, "E_FIELD"),
                                      ({"target": ["a"]}, "E_FIELD"), ({"result": "picked"}, "E_STEP"),
                                      ({"item": 99}, "E_ITEM_UNKNOWN"), ({"item": None}, "E_FIELD"),
                                      ({"source": None}, "E_NO_SOURCE")])
def test_bad_target_event_is_rejected(events, kw, code):
    problems = check_events(rows_of(_with_target(events, **kw)), None)
    assert any(p.code == code for p in problems), problems


def test_target_event_does_not_change_counts(events):
    """세기는 설치 대상 확인 사건을 세지 않음: 덧붙여도 숫자가 그대로."""
    from conftest import rows_of as r
    from fogmap.count import count_events
    for item in (1, 4, 5):                       # 4는 읽지 않은 항목(읽음으로 잘못 세면 숫자가 바뀜)
        assert count_events(r(_with_target(copy.deepcopy(events), item=item)), True) == count_events(r(events), True)
