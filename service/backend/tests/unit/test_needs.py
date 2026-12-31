"""먼저 있어야 하는 것과 준비 차례 (결정 036, 점검 28번). 기대값은 손으로 센 것."""
import pytest

from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.modules.m08_shelf import needs

ITEMS = [{"candidate_id": n, "name": f"것{n}", "slot": "", "flow_stage": "data", "reason": ""} for n in (1, 2, 3)]


def make(monkeypatch, **said):
    """said: _1=[(먼저 있어야 하는 번호나 None, 이름), …]"""
    monkeypatch.setitem(REPLIES, "item_needs", lambda _: {"items": [
        {"candidate_id": int(n[1:]), "needs": [{"needs_id": i, "what": w, "why": "왜"} for i, w in ns]} for n, ns in said.items()]})
    return [(r["candidate_id"], r["seq"], r["needs_candidate_id"], r["what"]) for r in needs.make({}, ITEMS)]


def test_names_come_from_the_shelf(monkeypatch):
    assert make(monkeypatch, _1=[(2, "모델이 바꿔 적은 이름"), (None, " 계정 ")]) == [(1, 1, 2, "것2"), (1, 2, None, "계정")]


@pytest.mark.parametrize("said, kept", [
    ({"_1": [(1, "자기")]}, []), ({"_1": [(99, "없는 것")]}, []), ({"_9": [(1, "")]}, []), ({"_1": [(None, " ")]}, []),
    ({"_1": [(2, ""), (2, "")]}, [(1, 1, 2, "것2")]),
    ({"_1": [(2, "")], "_2": [(1, "")]}, [(1, 1, 2, "것2")]),  # 서로 먼저라고 하면 앞의 줄만
    ({"_1": [(2, "")], "_2": [(3, "")], "_3": [(1, ""), (None, "계정")]}, [(1, 1, 2, "것2"), (2, 1, 3, "것3"), (3, 1, None, "계정")])])
def test_what_is_dropped(monkeypatch, said, kept):
    assert make(monkeypatch, **said) == kept


def test_nothing_chosen_asks_nothing(monkeypatch):
    monkeypatch.setitem(REPLIES, "item_needs", lambda _: 1 / 0)
    assert needs.make({}, []) == []


def test_order():
    def need(**said):
        return {int(n[1:]): [{"needs_candidate_id": x} for x in xs] for n, xs in said.items()}
    assert needs.order([1, 2, 3], {}) == [1, 2, 3]
    assert needs.order([1, 2, 3], need(_1=[3], _3=[2])) == [2, 3, 1]
    assert needs.order([1, 2], need(_1=[7], _2=[None])) == [1, 2]  # 목록에 없는 것은 기다리지 않는다
