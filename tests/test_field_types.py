"""칸 자료형 표(record.FIELD_TYPES, PLAN_TYPES) 계약. 테스트는 표에서 돌려 만든다.

- 표의 칸마다, 그 칸의 자료형에 맞지 않는 값을 넣으면 검사가 문제를 낸다.
- 예시 기록·변환 기록·스킬 예시에 나오는 칸은 모두 표에 있어야 한다(칸을 표에 빠뜨리면 여기서 걸림).
"""

import copy
import json
import re
from pathlib import Path

import pytest

from conftest import _events, rows_of
from fogmap.check import TYPE_CHECKS, check_events
from fogmap.record import FIELD_TYPES, PLAN_TYPES
from test_convert_sf import sf  # noqa: F401  공상과학 작은 원자료 픽스처

ROOT = Path(__file__).resolve().parents[1]

# 자료형마다 틀린 값(검토 2/2: null, 0, 음수, 불리언, 글, 겹친 목록 등)
BAD = {
    "pos_int": [None, 0, -1, True, False, "1", 1.5],
    "nonneg_int": [None, -1, True, "0", 0.5],
    "text": [None, "", "  ", 0, [], False],
    "number": [None, "0.3", True, float("nan"), [0.3]],
    "bool": [None, 0, 1, "true"],
    "date": [None, "", "2026-02-30", "2026/12/15", 20261215],
    "by": [None, "", "sonnet", 1],
    "text_list": [None, "a", [""], [1], {}],
    "text_list1": [None, [], "a", [""], [1]],
    "text_set": [None, "a", [""], ["영상", "영상"], [1]],
    "plan": [None, [], "p", 1],
    "slot": [None, "", "Data", "데이터", "모델", 1, ["data"]],
    "slot_set": [None, "14", 4, 13, 14.0, True, [14]],
    "kinds": [None, "web", ["웹"], ["web", "web"], [1], {}],
    "closed": [None, "", [], {"data": ""}, {"data": "까닭만"}, {"모델": "필요 없음: x"}, {"data": 1}],
}


def test_every_type_has_bad_values():
    used = set(FIELD_TYPES.values()) | set(PLAN_TYPES.values())
    assert used <= set(BAD) and used <= set(TYPE_CHECKS)


def _base_with(field):
    """그 칸이 든 맞는 사건이 있는 기록을 고르고, 없으면 읽음 사건에 칸을 더함."""
    events = copy.deepcopy(_events())
    for i, ev in enumerate(events):
        if field in ev:
            return events, i
    i = next(i for i, ev in enumerate(events) if ev["step"] == "read")
    return events, i


FIELD_CASES = [(f, t, v) for f, t in FIELD_TYPES.items() for v in BAD[t]]


@pytest.mark.parametrize("field, kind, value", FIELD_CASES, ids=[f"{f}={v!r}" for f, _, v in FIELD_CASES])
def test_bad_field_value_is_caught(field, kind, value):
    events, i = _base_with(field)
    events[i][field] = value
    assert check_events(rows_of(events)), f"{field}({kind})에 {value!r}를 넣었는데 검사가 통과함"


PLAN_CASES = [(f, t, v) for f, t in PLAN_TYPES.items() for v in BAD[t]]


@pytest.mark.parametrize("field, kind, value", PLAN_CASES, ids=[f"plan.{f}={v!r}" for f, _, v in PLAN_CASES])
def test_bad_plan_value_is_caught(field, kind, value):
    events = copy.deepcopy(_events())
    events[0]["plan"][field] = value
    assert check_events(rows_of(events)), f"plan.{field}({kind})에 {value!r}를 넣었는데 검사가 통과함"


def _skill_examples():
    text = (ROOT / "eval" / "old_skill" / "SKILL.md").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if re.match(r'^\{"seq"', line)]


def test_every_field_in_examples_is_in_the_table(sf):
    from fogmap.convert_sf import convert
    events = _events() + _skill_examples() + convert(sf)
    fields = {k for ev in events for k in ev} - {"step"}
    plan_fields = {k for ev in events if isinstance(ev.get("plan"), dict) for k in ev["plan"]}
    assert fields - set(FIELD_TYPES) == set(), "표(FIELD_TYPES)에 없는 칸"
    assert plan_fields - set(PLAN_TYPES) == set(), "표(PLAN_TYPES)에 없는 범위안 칸"


# 표에 없는 칸 이름(오타)은 거부(이슈 #19). 표의 칸마다 이름을 틀리게 바꿔 본다.
TYPO_CASES = [f for f in FIELD_TYPES]


def _codes(events):
    return {p.code for p in check_events(rows_of(events))}


@pytest.mark.parametrize("field", TYPO_CASES)
def test_misspelled_field_is_caught(field):
    events, i = _base_with(field)
    ev = events[i]
    ev.setdefault(field, "x")
    ev[field + "_"] = ev.pop(field)
    assert "E_FIELD_UNKNOWN" in _codes(events), f"'{field}_'(표에 없는 칸)가 통과함"


def test_from_typo_form_is_caught(events):
    """from을 form으로 잘못 쓰면 출처별 통과율에서 조용히 빠지던 경우."""
    i = next(i for i, ev in enumerate(events) if "from" in ev)
    events[i]["form"] = events[i].pop("from")
    assert "E_FIELD_UNKNOWN" in _codes(events)


@pytest.mark.parametrize("field", list(PLAN_TYPES))
def test_misspelled_plan_field_is_caught(field):
    events = copy.deepcopy(_events())
    plan = events[0]["plan"]
    plan[field + "_"] = plan.pop(field, "x")
    assert "E_FIELD_UNKNOWN" in _codes(events), f"범위안 '{field}_'가 통과함"
