"""사람 개입 세기 계약(이슈 #27).

- 사람 개입 수(count의 human)는 by가 human:인 human 단계 사건만 센다
- by가 ai:/rule:인 human 단계 사건(총괄·다른 AI의 지시문, 사람이 없어 범위 확인 건너뜀)은 not_human으로 따로 센다
- 사람이 없어 범위 확인을 건너뛴 사건은 human 단계 result scope-unconfirmed, 이유(reason)가 꼭 있어야 함.
  범위안(scope) 바로 뒤에 적는다
"""

from conftest import renumber, rows_of
from fogmap.check import check_events
from fogmap.count import count_events, report


def add(events, step, result, **kw):
    base = {k: events[-1][k] for k in ("run", "source", "at")}
    events.append({"seq": len(events) + 1, **base, "step": step, "result": result, **kw})


def unconfirmed_after_scope(events, **kw):
    """범위안(첫 사건) 바로 뒤에 사람 확인 건너뜀을 넣음."""
    events.insert(1, {**{k: events[0][k] for k in ("run", "source", "at")},
                      "step": "human", "result": "scope-unconfirmed", "by": "ai:model-x", **kw})
    return renumber(events)


def test_instruction_from_lead_is_not_human(events):
    add(events, "human", "asked", by="ai:총괄(지시문)", quote="목적 한 줄")
    unconfirmed_after_scope(events, reason="사람이 자리에 없음(지시문)")
    c = count_events(rows_of(events))
    assert c["human"] == {"also-this": 1}
    assert c["not_human"] == {"asked": 1, "scope-unconfirmed": 1}
    text = report(c)
    assert "[사람 개입] also-this 1" in text
    assert "[사람 아닌 지시·사람 확인 건너뜀, 사람 개입에 안 셈] scope-unconfirmed 1, asked 1" in text


def test_no_not_human_line_when_none(events):
    c = count_events(rows_of(events))
    assert c["not_human"] == {}
    assert "사람 아닌 지시" not in report(c)


def test_scope_unconfirmed_needs_reason(events):
    unconfirmed_after_scope(events, note="사람 없음")
    assert [p.code for p in check_events(rows_of(events))] == ["E_NO_REASON"]
