"""피처 늘리기와 상관(결정 076): 값의 뜻, 모름, 새는 답, 순위 상관, 정리 규칙. 이름은 지어낸 것"""
import math

import pytest

from fogmap import judge_corr as jx
from fogmap import judge_features as jf

np = pytest.importorskip("numpy")


def line(n, cand, month, label=1, kind="task"):
    return {"purpose": f"논문 「title {n}」 목적", "candidate": cand, "label": label, "kind": kind, "domain": "space", "month": month}


ROWS = [line(1, "a", "2018-01"), line(2, "a", "2020-01"), line(3, "b", "2019-01"), line(4, "a", "2023-01"), line(9, "a", "2022-01"), line(9, "b", "2022-01")]
CLOSE = {1: 0.9, 2: 0.4, 3: 0.7, 4: 1.0, 9: 1.0}


@pytest.fixture
def seen(monkeypatch):
    monkeypatch.setattr(jf, "VECTORS", {line(n, "", "")["purpose"]: np.array([v, 0.0]) for n, v in CLOSE.items()} | {"a thing": np.array([0.5, 0.0])})
    monkeypatch.setattr(jf, "PUBLIC", {("task", "a"): "a thing pypi", ("task", "b"): "npm"})
    return jf.History.of(ROWS)


def ask(cand):
    return jf.Ask(line(9, "", "")["purpose"], cand, "task", "space", "2022-01")


def test_values_count_only_earlier_studies(seen):
    f = jf.FEATURES
    assert f["popular"](ask("a"), seen) == pytest.approx(math.log(3))  # 1 과 2. 나중의 4 와 자신은 안 셈
    assert f["recent"](ask("a"), seen) == pytest.approx(-math.log(25))  # 2020-01 부터 24달
    assert f["best"](ask("a"), seen) == pytest.approx(0.9)
    assert all(f[n](ask("처음 보는 것"), seen) is None for n in jx.RECORD)


def test_description_is_unknown_when_only_the_list_name_is_there(seen):
    assert jf.FEATURES["desc"](ask("a"), seen) == pytest.approx(0.5)
    assert jf.about("task", "b") == "" and jf.FEATURES["desc"](ask("b"), seen) is None


def test_new_features_pass_the_leak_check(seen):
    jf.check_leaks([n for n in jx.NAMES if n != "name"], ROWS, seen)


@pytest.mark.parametrize("name", ["popular", "recent", "best", "near20r"])
def test_leak_check_stops_later_studies(seen, monkeypatch, name):
    """대표 버그: 나중에 나온 연구까지 보면 멈춤"""
    monkeypatch.setattr(jf.History, "others", lambda self, ask: [p for p in self.projects if p.purpose != ask.purpose])
    with pytest.raises(jf.LeakError, match="먼저 나오지 않은"):
        jf.check_leaks([name], ROWS, seen)


def test_only_early_papers_stay():
    w = {"projects": {i: {"month": m} for i, m in (("a", "2023-12"), ("b", "2024-01"), ("c", None))}, "keywords": {"b": "k", "a": "k"}}
    assert jx.early(w) == {"projects": {"a": {"month": "2023-12"}, "c": {"month": None}}, "keywords": {"a": "k"}}


def test_spearman_skips_unknown_and_can_look_inside_questions():
    a, b = np.array([1, 2, 3, np.nan, 9.0]), np.array([10, 20, 30, -5, np.nan])
    assert jx.spearman(np, a, b) == pytest.approx(1)
    x, y = np.array([1, 2, 101, 102.0]), np.array([2, 1, 102, 101.0])  # 모으면 함께 커지고, 문제 안에서는 거꾸로
    assert jx.spearman(np, x, y) > 0.5 and jx.spearman(np, x, y, np.array([0, 0, 1, 1])) == pytest.approx(-1)
    assert jx.ranks(np, np.array([5, 1, 5.0])).tolist() == [2.5, 1, 2.5]


def test_auc_is_counted_inside_each_question():
    x, y = np.array([3, 1, 5, 5, np.nan, 7.0]), np.array([1, 0, 1, 0, 1, 1])
    assert jx.auc_rows(np, x, y, np.array([0, 0, 1, 1, 2, 2]), np.array(list("ppqqrr"))) == [("p", 1.0), ("q", 0.5)]


def test_told_by_rest_finds_a_copy():
    r = np.random.default_rng(0)
    v = r.normal(size=(200, 3))
    v[:, 2] = v[:, 0] + v[:, 1]
    assert jx.told_by_rest(np, v, ["desc", "popular", "best"], 2) == pytest.approx(1)
    v[:, 2] = r.normal(size=200)
    assert jx.told_by_rest(np, v, ["desc", "popular", "best"], 2) < 0.1


def test_overlapping_pair_keeps_what_is_used_now_or_the_stronger():
    assert jx.settle([("best", "near20r")], {"best": 0.8, "near20r": 0.6}) == {"best": "near20r"}
    assert jx.settle([("popular", "recent")], {"popular": 0.51, "recent": 0.3}) == {"popular": "recent"}


def test_design_shares_one_unknown_mark_and_blanks_only_while_teaching():
    names, v = list(jx.NAMES), np.ones((400, len(jx.NAMES)))
    v[0, [names.index(n) for n in jx.RECORD]] = np.nan
    x = jx.design(np, v, names, ["near20r", "popular", jx.KIND])
    assert x.shape == (400, 6) and x[0].tolist() == [1, 0, 0, 1, 1, 1] and x[1].tolist() == [0, 1, 1, 1, 1, 1]
    b = jx.design(np, v, names, ["near20r", "popular", jx.KIND], 0.2, 1)
    assert 0.1 < b[:, 0].mean() < 0.3 and (b[b[:, 0] == 1][:, 1:3] == 0).all() and (b[:, 3:] == 1).all()


def test_rule_needs_first_clear_and_second_not_worse():
    def rows(d3, d5):
        return [{"seed": 1, "group": f"p{i}", "kind": "task", "3|all": 0.5 + d3, "5|all": 0.5 + d5} for i in range(30)]
    base = rows(0, 0)
    got = {"+desc": rows(-0.1, 0), "+popular": rows(0, -0.1), "+recent": rows(-0.2, 0.1)}
    assert jx.decide(got, base, ["desc", "popular", "recent"]) == [(pytest.approx(0.1), "desc")]


def test_equation_finds_which_way_a_feature_pulls():
    r = np.random.default_rng(1)
    x = r.normal(size=(3000, 2))
    y = (r.random(3000) < 1 / (1 + np.exp(-(1.5 * x[:, 0] - 0.5 * x[:, 1])))).astype(float)
    b, _ = jx.logistic(np, x, y)
    assert b == pytest.approx([1.5, -0.5], abs=0.2)


def test_other_domain_is_seen_only_when_earlier_and_never_mixed_with_space(seen):
    def bio(month, cand="b"):
        return jf.Project("다른 분야 0", "다른 분야 0", "other", month, {("task", cand)})
    ask_c = ask("c")
    assert jf.FEATURES["elsewhere"](ask_c, seen) is None                                     # 볼 수 있는 다른 분야 연구가 없음
    for month, want in (("2021-12", 1.0), ("2022-01", None), ("2023-05", None), (None, None)):  # 같은 달, 나중, 모름은 안 봄
        h = jf.History([*seen.projects, bio(month, "c")])
        assert jf.FEATURES["elsewhere"](ask_c, h) == want
        assert jf.FEATURES["popular"](ask_c, h) is None and jf.FEATURES["near20r"](ask_c, h) is None  # 우주 기록 피처에는 안 섞임
    assert jf.FEATURES["elsewhere"](ask_c, jf.History([*seen.projects, bio("2021-12")])) == 0.0
    jf.check_leaks(["elsewhere"], ROWS, jf.History([*seen.projects, bio("2017-01")]))


def test_leak_check_stops_later_studies_of_other_domains(seen, monkeypatch):
    monkeypatch.setitem(jf.FEATURES, "elsewhere", lambda ask, h: float(any(p.domain != ask.domain and (ask.kind, ask.candidate) in p.used for p in h.projects)))
    with pytest.raises(jf.LeakError, match="먼저 나오지 않은"):
        jf.check_leaks(["elsewhere"], ROWS, seen)


def test_other_records_leave_out_same_papers_held_repos_and_unknown_months():
    def row(n, repo, domain="bio", label=1):
        return {"purpose": f"논문 「title {n}」 목적", "repo": repo, "domain": domain, "label": label, "kind": "task", "candidate": f"C{n}"}
    rows = [row(1, "A/one"), row(2, "b/two"), row(3, "held/x"), row(4, "paper/four"), row(5, "s/s", "space"), row(1, "A/one", label=0)]
    when = {"a/one": "2020-01", "b/two": "2020-02", "held/x": "2020-03"}
    got, n, off = jx.other_domains(rows, when, {jx.jq.ident("title 2")}, {"held/x"})
    assert got == [("2020-01", [["task", "c1"]])] and (n, off) == (4, 2)
