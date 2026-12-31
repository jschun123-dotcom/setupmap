"""사람의 추가 지시 형식 계약(이슈 #81).

- 지시 파일: by는 human:, at은 날짜, directives는 kind(넷 중 하나)·value(글)·reason(있으면 글) 목록. 틀리면 거부
- 지시 사건(directive)은 by가 human:이고(E_DIRECTIVE_BY), 바로 다음 범위안이 받아야 함(E_DIRECTIVE_NOT_TAKEN)
- 지시를 넣은 예시 조사 기록(examples/directive)은 검사를 통과하고, 지시 없는 옛 기록도 그대로 통과
- 세기: 지시가 있는 기록에만 directives 칸(종류별 수). 지시 없는 기록의 셈 결과는 전과 같음
"""

import copy
import json
from pathlib import Path

import pytest

from conftest import _events, renumber, rows_of
from fogmap.check import check_events, check_file
from fogmap.count import count_events, count_file
from fogmap.directive import DirectiveError, apply_to_plan, load_file, main, to_events
from fogmap.record import load

ROOT = Path(__file__).resolve().parents[1]
EXD = ROOT / "examples" / "directive"
FILE = EXD / "지시.json"
RECORD = EXD / "C1-again.jsonl"


def codes(events):
    return [p.code for p in check_events(rows_of(events))]


def with_directive(kind="add-source", value="분류 A", by="human:tester", plan_change=None):
    """conftest 기록 맨 앞에 지시 하나. plan_change로 범위안을 고침."""
    e = copy.deepcopy(_events())
    e.insert(0, {"seq": 0, "run": "t", "step": "directive", "result": kind, "value": value, "by": by,
                 "source": "지시.json", "at": e[0]["at"]})
    if plan_change:
        plan_change(e[1]["plan"])
    return renumber(e)


# ---- 예시와 옛 기록 ----

def test_example_with_directives_passes_and_counts():
    assert check_file(str(RECORD)) == []
    c = count_file(str(RECORD))
    assert c["directives"]["by_kind"] == {"add-source": 1, "add-query": 1, "recheck": 1, "drop-source": 1}
    assert c["directives"]["count"] == 4


def test_example_is_made_from_the_file():
    """예시 기록 앞 네 사건 = 지시 파일을 to_events로 옮긴 것, 범위안 = apply_to_plan(원래 범위안)."""
    d = load_file(FILE)
    evs = [ev for _, ev, _ in load(RECORD)]
    assert evs[:4] == to_events(d, "example-C1-again", 1, "examples/directive/지시.json")
    orig = [ev for _, ev, _ in load(ROOT / "examples" / "project" / "C1.jsonl")][0]["plan"]
    assert evs[4]["step"] == "scope" and evs[4]["plan"] == apply_to_plan(orig, d)


def test_old_record_without_directives_unchanged():
    for f in (ROOT / "examples" / "project").glob("*.jsonl"):
        assert check_file(str(f)) == []
        assert "directives" not in count_file(str(f))
    assert "directives" not in count_events(rows_of(_events()))


def test_directives_do_not_change_other_counts():
    plain = count_file(str(ROOT / "examples" / "project" / "C1.jsonl"))
    got = count_file(str(RECORD))
    got.pop("directives")
    assert got == plain


# ---- 받았나 ----

@pytest.mark.parametrize("kind, value, change", [
    ("add-source", "분류 C", lambda p: p["sources"].append("분류 C")),
    ("drop-source", "분류 B", lambda p: (p["sources"].remove("분류 B"), p.setdefault("excluded_on_purpose", []).append("분류 B"))),
    ("add-query", "새 검색어", lambda p: p.__setitem__("queries", ["새 검색어"])),
    ("recheck", "t#2", lambda p: p.__setitem__("recheck", ["t#2"])),
])
def test_taken_directive_passes(kind, value, change):
    assert codes(with_directive(kind, value, plan_change=change)) == []


@pytest.mark.parametrize("kind, value, change", [
    ("add-source", "분류 C", None),                                                       # sources에 안 넣음
    ("drop-source", "분류 B", None),                                                      # 그대로 남김
    ("drop-source", "분류 B", lambda p: p["sources"].remove("분류 B")),                   # 뺐지만 일부러 뺀 것에 안 적음
    ("add-query", "새 검색어", lambda p: p.__setitem__("sources", p["sources"] + ["새 검색어"])),  # 다른 칸에 넣음
    ("recheck", "t#2", None),
])
def test_not_taken_directive_is_caught(kind, value, change):
    assert codes(with_directive(kind, value, plan_change=change)) == ["E_DIRECTIVE_NOT_TAKEN"]


def test_re_adding_dropped_source_must_leave_excluded():
    """앞에서 일부러 뺀 볼 곳을 다시 더하면 빼기 목록에서도 지워야 받은 것(검토 1/2 지적 2)."""
    def both(p):
        p["sources"].append("분류 C")
        p["excluded_on_purpose"] = ["분류 C"]
    assert codes(with_directive("add-source", "분류 C", plan_change=both)) == ["E_DIRECTIVE_NOT_TAKEN"]
    plan = {"purpose": "p", "sources": ["분류 A"], "excluded_on_purpose": ["분류 C"]}
    d = {"by": "human:tester", "at": "2026-12-16", "directives": [{"kind": "add-source", "value": "분류 C"}]}
    new = apply_to_plan(plan, d)
    assert new["sources"] == ["분류 A", "분류 C"] and new["excluded_on_purpose"] == []
    assert codes(with_directive("add-source", "분류 C", plan_change=lambda p: p.update(apply_to_plan(p, d)))) == []


def test_directive_without_following_scope_is_caught():
    e = copy.deepcopy(_events())
    e.append({"seq": 0, "run": "t", "step": "directive", "result": "add-source", "value": "분류 C",
              "by": "human:tester", "source": "지시.json", "at": e[-1]["at"]})
    assert codes(renumber(e)) == ["E_DIRECTIVE_NOT_TAKEN"]


def test_event_between_directive_and_scope_is_caught():
    """지시와 그것을 받는 범위안 사이에 다른 사건(모으기)이 끼면, 뒤 범위안이 받아도 문제(검토 1/2 지적 1)."""
    e = copy.deepcopy(_events())
    first_collect = next(x for x in e if x["step"] == "collect")
    e.insert(0, {"seq": 0, "run": "t", "step": "directive", "result": "add-source", "value": "분류 A",
                 "by": "human:tester", "source": "지시.json", "at": e[0]["at"]})
    e.insert(1, dict(first_collect, item=99))           # 지시 바로 뒤에 모으기
    del e[2]["plan"]["sources"][1:]                     # 범위안은 '분류 A'를 받음
    got = codes(renumber(e))
    assert "E_DIRECTIVE_NOT_TAKEN" in got


def test_directives_in_a_row_then_scope_pass():
    e = with_directive("add-source", "분류 A")
    e.insert(1, dict(e[0], value="분류 B"))             # 지시 둘이 이어진 뒤 범위안(둘 다 sources에 있음)
    assert codes(renumber(e)) == []


def test_directive_by_ai_is_caught():
    assert codes(with_directive(by="ai:총괄(지시문)")) == ["E_DIRECTIVE_BY"]


def test_unknown_kind_and_missing_value_are_caught():
    assert "E_STEP" in codes(with_directive(kind="add-thing"))
    e = with_directive()
    del e[0]["value"]
    assert "E_FIELD" in codes(e)


# ---- 지시 파일 ----

def _file(tmp_path, d):
    f = tmp_path / "d.json"
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return f


GOOD = {"by": "human:tester", "at": "2026-12-16", "directives": [{"kind": "add-source", "value": "x"}]}


@pytest.mark.parametrize("change", [
    lambda d: d.__setitem__("by", "ai:총괄"),
    lambda d: d.__setitem__("by", "human:"),
    lambda d: d.__setitem__("by", "human: "),                                   # 이름이 공백(검토 1/2 지적 6)
    lambda d: d["directives"][0].__setitem__("kind", ["add-source"]),           # 종류가 글이 아님
    lambda d: d.__setitem__("at", "2026-02-30"),
    lambda d: d.__setitem__("directives", []),
    lambda d: d["directives"][0].__setitem__("kind", "add"),
    lambda d: d["directives"][0].__setitem__("value", " "),
    lambda d: d["directives"][0].__setitem__("reason", ""),
    lambda d: d["directives"][0].__setitem__("item", 3),
    lambda d: d["directives"].append({"kind": "drop-source", "value": "x"}),     # 같은 볼 곳을 더하고 빼기
])
def test_bad_file_is_refused(tmp_path, change):
    d = copy.deepcopy(GOOD)
    change(d)
    with pytest.raises(DirectiveError):
        load_file(_file(tmp_path, d))


def test_good_file_loads(tmp_path):
    assert load_file(_file(tmp_path, GOOD))["directives"][0]["value"] == "x"


def test_commands(tmp_path, capsys):
    capsys.readouterr()
    assert main(["events", str(FILE), "--run", "r", "--seq", "3"]) == 0
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [x["seq"] for x in lines] == [3, 4, 5, 6] and {x["step"] for x in lines} == {"directive"}
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"purpose": "p", "sources": ["분류 B"]}, ensure_ascii=False), encoding="utf-8")
    assert main(["plan", str(FILE), str(plan)]) == 0
    p = json.loads(capsys.readouterr().out)
    assert p["sources"] == ["분류 C"] and p["excluded_on_purpose"] == ["분류 B"]
    assert main(["events", str(tmp_path / "없음.json"), "--run", "r", "--seq", "1"]) == 1
