"""더하는 피처(결정 076): 이름으로 켜고 끄기, '기록 없음' 칸, 새는 답 막기. 프로젝트 이름은 지어낸 것"""
import pytest

from fogmap import judge_features as jf


def line(n, cand, label=1, month="2020-01"):
    return {"purpose": f"논문 「title {n}」 목적", "candidate": cand, "label": label, "kind": "task", "domain": "space", "month": month}


ROWS = [line(1, "a", month="2019-01"), line(1, "b", month="2019-01"), line(2, "a"), line(2, "c", 0), line(3, "a", month="2021-01"),
        line(3, "d", month="2021-01"), line(4, "c", month=None)]


@pytest.fixture
def add(monkeypatch):
    """시험하는 동안만 피처를 더함"""
    monkeypatch.setattr(jf, "FEATURES", dict(jf.FEATURES))
    return lambda name, fn: jf.feature(name)(fn)


def share(ask, history):
    """바른 예: 볼 수 있는 다른 프로젝트 가운데 이 후보를 쓴 비율"""
    seen = history.others(ask)
    return sum((ask.kind, ask.candidate) in p.used for p in seen) / len(seen) if seen else None


def test_turn_on_by_name_and_off(add):
    add("share", share)
    h = jf.History.of(ROWS)
    assert jf.names_of("") == [] and jf.table([], ROWS, h, testing=False) == [[]] * len(ROWS)
    assert jf.names_of("overlap, share") == ["overlap", "share"]
    assert all(len(x) == 4 for x in jf.table(["overlap", "share"], ROWS, h, testing=False))
    for bad in ("없는것", "share,share"):
        with pytest.raises(ValueError, match="피처"):
            jf.names_of(bad)
    with pytest.raises(ValueError, match="이미 있는"):
        add("share", share)


def test_no_record_has_its_own_column(add):
    add("share", share)
    got = jf.table(["share"], ROWS, jf.History.of(ROWS), testing=False)
    assert got[0] == [0.0, 1.0]                 # 2019: 먼저 나온 곳이 없음 → 기록 없음
    assert got[2] == [1.0, 0.0]                 # 2020 의 a: 먼저 나온 한 곳이 씀
    assert got[3] == [0.0, 0.0]                 # 2020 의 c: 기록은 있는데 아무도 안 씀. '기록 없음'과 다름
    assert got[4] == [1.0, 0.0] and got[5] == [0.0, 0.0]
    assert got[6] == [0.0, 1.0]                 # 달을 모르면 먼저 나온 곳을 가릴 수 없음


def test_all_projects_when_the_time_rule_is_off(add):
    add("share", share)
    h = jf.History.of(ROWS, earlier_only=False)
    assert jf.table(["share"], [ROWS[0]], h, testing=False) == [[2 / 3, 0.0]]


@pytest.mark.parametrize("why, fn", [
    ("자신", lambda ask, h: float(any(p.purpose == ask.purpose and (ask.kind, ask.candidate) in p.used for p in h.projects))),
    ("자신", lambda ask, h: float(sum((ask.kind, ask.candidate) in p.used for p in h.projects if p.month and ask.month and p.month <= ask.month))),
    ("먼저 나오지 않은", lambda ask, h: float(sum((ask.kind, ask.candidate) in p.used for p in h.projects if p.group != jf.group_of(ask.purpose)))),
])
def test_feature_that_reads_what_it_must_not_is_stopped(add, why, fn):
    add("새는 것", fn)
    with pytest.raises(jf.LeakError, match=why):
        jf.table(["새는 것"], ROWS, jf.History.of(ROWS), testing=False)


def test_measured_project_must_not_be_in_the_history(add):
    add("share", share)
    ask = [line(9, "a", 0, "2022-01")]
    assert jf.table(["share"], ask, jf.History.of(ROWS), testing=True) == [[1.0, 0.0]]
    with pytest.raises(jf.LeakError, match="1곳이 기록에"):
        jf.table(["share"], ask, jf.History.of(ROWS + [line(9, "z", 1, "2022-01")]), testing=True)
    with pytest.raises(jf.LeakError):  # 켠 피처가 없어도 막음
        jf.table([], [ROWS[0]], jf.History.of(ROWS), testing=True)


def test_every_feature_in_the_list_passes_the_leak_check():
    for earlier in (True, False):
        jf.check_leaks(sorted(jf.FEATURES), ROWS, jf.History.of(ROWS, earlier))


def test_blank_only_while_teaching(add):
    add("share", share)
    h = jf.History.of(ROWS)
    assert jf.table(["share"], ROWS, h, testing=False, blank=1.0) == [[0.0, 1.0]] * len(ROWS)
    some = jf.table(["share"], ROWS * 50, h, testing=False, blank=0.3, seed=1)
    plain = jf.table(["share"], ROWS * 50, h, testing=False)
    changed = sum(a != b for a, b in zip(some, plain)) / sum(b[1] == 0 for b in plain)
    assert 0.2 < changed < 0.4
    with pytest.raises(ValueError, match="비우지 않음"):
        jf.table(["share"], [line(9, "a")], h, testing=True, blank=0.3)


def test_ask_has_neither_project_name_nor_answer():
    assert set(jf.Ask._fields) == {"purpose", "candidate", "kind", "domain", "month", "chosen"}


def test_asked_candidate_must_not_be_among_the_chosen():
    with pytest.raises(jf.LeakError, match="이미 고른 것에"):
        jf.table(["together"], [dict(line(9, "a"), chosen=("a", "b"))], jf.History.of(ROWS), testing=False)


def test_near_counts_the_closest_projects(monkeypatch):
    vec = pytest.importorskip("numpy").array
    ask = line(9, "a", 0, "2022-01")
    near = {1: 0.9, 2: 0.5, 3: 0.1}  # 1 과 2 와 3 이 a 를 쓰고, 5 는 쓰지 않음
    rows = [*ROWS[:3], *ROWS[4:], line(5, "z")]
    monkeypatch.setattr(jf, "VECTORS", {ask["purpose"]: vec([1.0, 0.0]), line(5, "z")["purpose"]: vec([0.8, 0.0]),
                                        **{line(n, "a")["purpose"]: vec([v, 0.0]) for n, v in near.items()}})
    h = jf.History.of(rows)
    one = jf.Ask(ask["purpose"], "a", "task", "space", "2022-01")
    assert jf.near(1, False)(one, h) == 1.0 and jf.near(2, False)(one, h) == 0.5          # 가까운 차례: 1, 5, 2, 3
    assert jf.near(2, True)(one, h) == pytest.approx(1 / 1.5)                              # 무게 1, 1/2
    assert jf.near(1, False)(one._replace(candidate="d"), h) == 0.0                         # 쓴 곳은 있으나 가깝지 않음
    assert jf.near(1, False)(one._replace(candidate="처음 보는 것"), h) is None


def test_same_purpose_in_two_domains_counts_each_domain():
    """목적, 종류, 달이 같고 도메인만 다른 물음을 이어서 물어도 앞의 기록을 다시 쓰지 않음"""
    rows = [line(1, "a", month="2019-01"), {**line(2, "b", month="2019-01"), "domain": "bio"}]
    ask = jf.Ask("새 목적", "a", "task", "space", "2022-01")
    for order in (("space", "bio"), ("bio", "space")):
        h = jf.History.of(rows)
        got = {d: jf.near(5, False)(ask._replace(domain=d), h) for d in order}
        assert got == {"space": 1.0, "bio": None}


def test_together_uses_chosen_and_is_empty_without_them():
    h = jf.History.of(ROWS)
    one = jf.Ask(line(9, "x")["purpose"], "a", "task", "space", "2022-01")
    assert jf.together(one, h) is None                                                     # 고른 것이 없음
    assert jf.together(one._replace(chosen=("b",)), h) == 1.0                              # b 를 쓴 1 이 a 도 씀
    assert jf.together(one._replace(candidate="b", chosen=("a",)), h) == pytest.approx(1 / 3)
    assert jf.together(one._replace(chosen=("없던 것",)), h) is None


def test_fields_match_or_stay_unknown():
    ask = jf.Ask("위성 사진을 보고 구름의 종류를 분류하고 싶어요.", "image classification", "task", "space", None)
    h = jf.History.of([])
    assert jf.FEATURES["fit_task"](ask, h) == 1.0 and jf.FEATURES["fit_data"](ask, h) == 1.0
    assert jf.FEATURES["fit_task"](ask._replace(candidate="data visualization"), h) == 0.0
    assert jf.FEATURES["fit_lang"](ask, h) is None
