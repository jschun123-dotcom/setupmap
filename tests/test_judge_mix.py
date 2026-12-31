"""분야를 섞을지 재기(결정 076): 나누기, 줄 수 맞추기, 무게 고르기, 갈래 나누기. 저장소 이름은 지어낸 것"""
import random

import pytest

from fogmap import judge_compare as jc
from fogmap import judge_features as jf
from fogmap import judge_mix as jm

TOOLS = [f"도구{i:02d}" for i in range(40)]


def rows():
    out = []
    for dom in ("space", "bio"):
        for n in range(60):
            for t in random.Random(f"{dom}{n}").sample(TOOLS, 3):
                out.append(dict(repo=f"fake/{dom}{n}", domain=dom, purpose=f"논문 「{dom} title {n // 2}」 목적", kind="task", sure=1, label=1,
                                candidate=f"{dom}{t}"))
    return out


def test_month_from_arxiv_number():
    assert jm.month_of({"arxiv_id": "2401.01234"}) == "2024-01"
    assert jm.month_of({"arxiv_id": None, "paper_url": "https://x.org/paper/1912.00001v2"}) == "2019-12"
    assert jm.month_of({"paper_url": "https://x.org/paper/2413.00001"}) is None  # 13월은 없음
    assert jm.month_of({"paper_url": "https://x.org/a-title"}) is None


def test_papers_of_one_repository_never_split():
    """가운데 논문이 두 저장소를 함께 써서 이어진 셋. 앞 자료의 묶음을 따름"""
    p = {"a": {"fold": 1, "new": True}, "b": {"fold": 2}, "c": {"fold": 3, "new": True}, "d": {"fold": 4}, "e": {"fold": 0}}
    assert jm.one_fold(p, {"a": {"Own/One"}, "b": {"own/one", "own/two"}, "c": {"own/two"}, "d": {"own/three"}}) == 2
    assert jm.groups_of("dcba", {"c": {"x", "y"}, "b": {"Y"}, "a": {"z"}, "d": {"Z"}}) == {"a": "a", "d": "a", "b": "b", "c": "b"}
    assert {i: x["fold"] for i, x in p.items()} == {"a": 2, "b": 2, "c": 2, "d": 4, "e": 0}


def test_hold_out_takes_newest_and_leaves_unknown():
    base = rows()
    when = {"fake/space0": "2024-01", "fake/space1": "2023-12", "fake/bio0": "2025-02"}
    held, can = jm.hold_out(base, when)
    assert held == {"fake/space0", "fake/bio0"} and can == {"package": 0, "method": 0, "task": 1}


def test_fold_asks_space_only_and_keeps_projects_apart():
    base, asked = rows(), []
    for f in range(jm.FOLDS):
        dev, lines, few = jm.make_fold(base, {}, {f}, f)
        groups = {e["group"] for e in dev}
        assert few == 0 and all(e["group"].startswith("space") and len(set(e["names"])) == 20 for e in dev)
        assert not groups & {jf.group_of(r["purpose"]) for r in lines}       # 같은 논문은 학습에 없음
        assert {r["space"] for r in lines} == {True, False}
        used = {r["candidate"] for r in base if r["domain"] == "space" and jf.group_of(r["purpose"]) not in groups}
        assert all(n in used for e in dev for n, y in zip(e["names"], e["y"]) if not y)  # 틀린 답은 학습 쪽 우주 것에서
        asked += [e["group"] for e in dev]
    assert len(asked) == len(set(asked)) == 30  # 논문마다 한 번씩만


def test_same_size_is_exact_and_whole_projects_but_the_last():
    _, lines, _ = jm.make_fold(rows(), {}, {0}, 0)
    n = sum(r["space"] for r in lines)
    got = jm.same_size(lines, n, 1)
    assert len(got) == n and {r["space"] for r in got} == {True, False}
    size = {g: sum(r["repo"] == g for r in lines) for g in {r["repo"] for r in got}}
    assert sum(sum(r["repo"] == g for r in got) != k for g, k in size.items()) <= 1
    assert got == jm.same_size(lines, n, 1) != jm.same_size(lines, n, 2)


def test_weight_is_not_picked_by_the_fold_it_will_be_judged_on():
    # 묶음 0 의 문제에서는 2 가, 다른 묶음의 문제에서는 4 가 좋음. 0 이 들지 않은 짝(1-2)은 8 이 좋아도 보지 않음
    def res(own, other, apart):
        return {"0-1": {"0": [[own, 0]], "1": [[other, 0]]}, "0-2": {"0": [[own, 0]], "2": [[other, 0]]}, "1-2": {"1": [[apart, 0]], "2": [[apart, 0]]}}
    every = {"2.0": res(0.0, 0.5, 0.5), "4.0": res(0.9, 0.4, 0.5), "8.0": res(0.9, 0.5, 0.0)}
    assert jm.pick_weight(every, 0) == "4.0"
    same = {w: res(0.1, 0.1, 0.1) for w in ("8.0", "2.0", "4.0")}
    assert jm.pick_weight(same, 0) == "2.0"


def test_score_splits_answers():
    e = {"names": ["a", "b", "c", "d"], "y": [1, 1, 1, 0], "purpose": "A 를 만듦"}
    got = jm.score(e, [0.9, 0.8, 0.1, 0.5], {"a", "c", "d"})  # 위 셋: a b d
    assert got["3|all"] == pytest.approx(1 / 3) and got["3|seen"] == 0.5 and got["3|unseen"] == 0
    assert got["3|named"] == 0 and got["3|unnamed"] == 0.5 and got["5|all"] == 0
    assert jm.score(dict(e, purpose="z"), [0.9, 0.8, 0.1, 0.5], set())["3|named"] is None


def test_weight_one_is_the_service_learner():
    np = pytest.importorskip("numpy")
    pytest.importorskip("yaml")
    train, model = jm.service()
    rng = np.random.default_rng(0)
    x = rng.normal(size=(300, 9))
    y = (x[:, 0] + rng.normal(size=300) > 0.5).astype(int)
    cfg = {**jm.CFG, "epochs": 3, "seed": 1}
    a, mu, sd, _ = train.fit(x, y, cfg)
    b, mu2, sd2 = jm.fit_weighted(np, model.forward, x, y, np.ones(300), cfg)
    assert all((a[k] == b[k]).all() for k in a) and (mu == mu2).all() and (sd == sd2).all()
    # 모두 같은 무게면 크기와 상관없이 같고, 한쪽만 무거우면 달라짐
    assert np.allclose(jm.fit_weighted(np, model.forward, x, y, np.full(300, 4.0), cfg)[0]["w1"], a["w1"])
    assert not np.allclose(jm.fit_weighted(np, model.forward, x, y, np.where(np.arange(300) < 150, 4.0, 1.0), cfg)[0]["w1"], a["w1"])


def test_known_names_come_from_space_only():
    assert jm.known_names([{"space": True, "candidate": "A"}, {"space": False, "candidate": "B"}]) == {jc.cand_name("a")}


def test_extra_columns_use_training_projects_only():
    base = rows()
    dev, lines, _ = jm.make_fold(base, {}, {0}, 0)
    month = {jf.group_of(r["purpose"]): "2020-01" for r in base}
    x, xt = jm.extra_of(["overlap"], lines, dev, month, 1)
    assert len(x) == len(lines) and len(xt) == 20 * len(dev) and {len(v) for v in x + xt} == {2}
    asked = {"purpose": dev[0]["purpose"], "candidate": dev[0]["names"][0], "label": 1, "kind": "task", "domain": "space"}
    with pytest.raises(jf.LeakError, match="재는 프로젝트 1곳"):
        jm.extra_of(["overlap"], [*lines, asked], dev, month, 1)


def test_learn_takes_extra_columns():
    """답을 그대로 적은 칸을 주면 점수가 정답을 따라감(칸이 정말 붙는지)"""
    np = pytest.importorskip("numpy")
    dev, lines, _ = jm.make_fold(rows(), {}, {0}, 0)
    texts = sorted({t for r in lines for t in (r["purpose"], r["candidate"])} | {t for e in dev for t in (e["purpose"], *e["names"])})
    vecs, at = np.random.default_rng(0).normal(size=(len(texts), 6)).astype(np.float32), {t: i for i, t in enumerate(texts)}
    y = [[float(r["label"])] for r in lines], [[float(v)] for e in dev for v in e["y"]]
    for e, s in zip(dev, jm.learn(np, vecs, at, lines, dev, 1, extra=y)):
        assert jm.score(e, s, set())["3|all"] == 0


def test_stretch_only_touches_the_added_columns():
    np = pytest.importorskip("numpy")
    pytest.importorskip("yaml")
    _, model = jm.service()
    x = np.random.default_rng(0).normal(size=(200, 6))
    y, cfg = (x[:, 0] > 0).astype(int), {**jm.CFG, "epochs": 1, "seed": 1}
    _, _, sd = jm.fit_weighted(np, model.forward, x, y, np.ones(200), cfg)
    _, _, wide = jm.fit_weighted(np, model.forward, x, y, np.ones(200), cfg, stretch=(2, 5.0))
    assert np.allclose(wide[:-2], sd[:-2]) and np.allclose(wide[-2:] * 5, sd[-2:])
