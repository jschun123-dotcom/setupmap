"""판정 모델 고르기(#279)의 셈 규칙: 놓침, 설정 고르기, 구간, 판단, 저장소 뽑기"""
from fogmap import judge_select as js


def row(repo, second, first):
    """둘째 숫자, 첫째 숫자 순서"""
    return {"repo": repo, f"m{js.SECOND}": second, f"m{js.FIRST}": first}


def test_misses_by_score_and_ties_keep_input_order():
    # 좋은 것 0·3, 상위 2칸: 점수 순서 3, 1 → 하나 놓침
    assert js.misses([0.1, 0.5, 0.2, 0.9], {0, 3}, 2) == 0.5
    # 모두 같은 점수면 넣은 순서 → 0, 1
    assert js.misses([1.0, 1.0, 1.0, 1.0], {0, 3}, 2) == 0.5
    assert js.misses([1.0, 1.0], set(), 2) is None


def test_held_out_seed_does_not_choose_its_own_config():
    # 설정 0은 씨앗 1에서만, 설정 1은 나머지에서 좋음
    res = [{"1": [row("a", 0, 0.0)], "2": [row("b", 0, 0.9)], "3": [row("c", 0, 0.9)]},
           {"1": [row("a", 0, 0.8)], "2": [row("b", 0, 0.1)], "3": [row("c", 0, 0.1)]}]
    assert js.pick_config(res, "1") == 1
    got = {r["seed"]: r[f"m{js.FIRST}"] for r in js.nested(res)}
    assert got["1"] == 0.8  # 자기 씨앗의 0.0을 보고 고르면 0.0이 됨


def test_pick_config_ties_use_second_then_simpler():
    a, b, c = ({"1": [row("a", m5, 0.2)]} for m5 in (0.5, 0.3, 0.3))
    assert js.pick_config([a, b, c], None) == 1


def test_cluster_ci_constant_and_order():
    assert js.cluster_ci([("a", 0.5), ("a", 0.5), ("b", 0.5)]) == (0.5, 0.5)
    lo, hi = js.cluster_ci([(str(i), float(i % 2)) for i in range(50)])
    assert 0 <= lo < 0.5 < hi <= 1


def test_same_repo_in_many_seeds_is_one_cluster():
    # 저장소 하나뿐이면 몇 번 나와도 뽑을 덩어리가 하나 → 평균에서 벗어나지 않음
    assert js.cluster_ci([("a", 0.0), ("a", 1.0)]) == (0.5, 0.5)


def test_verdict():
    better, worse, same = (-0.2, -0.1), (0.1, 0.2), (-0.1, 0.1)
    assert js.verdict(same, same) == "뚜렷하지 않음"
    assert js.verdict(same, better) == "뚜렷이 나음"
    assert js.verdict(worse, same) == "뚜렷이 나쁨"
    assert js.verdict(better, worse) == "갈림"
    assert js.verdict((-0.1, 0.0), same) == "뚜렷하지 않음"  # 0에 닿으면 뚜렷하지 않음


def test_keep_repos_nested_and_sized():
    repos = [f"r{i}" for i in range(101)]
    quarter, half = js.keep_repos(repos, 0.25, 3), js.keep_repos(repos, 0.5, 3)
    assert (len(quarter), len(half)) == (26, 51)
    assert quarter < half
    assert js.keep_repos(repos, 1.0, 3) == set(repos)


def test_every_classifier_gets_eight_configs():
    six = ("logreg", "linsvm", "forest", "boost", "mlp", "nb")
    assert {len(js.GRIDS[c]) for c in six} == {8}


def test_same_kind_right_ignores_other_kinds():
    c = [{"kind": "task", "label4": "used"}, {"kind": "task", "label4": "unknown"}, {"kind": "paper", "label4": "unknown"}]
    assert js.same_kind_right([0.5, 0.1, 0.9], c) == 1.0  # 논문이 위에 있어도 같은 종류끼리는 맞힘
    assert js.same_kind_right([0.5, 0.5, 0.9], c) == 0.5
    assert js.same_kind_right([0.5, 0.9], [c[0], c[2]]) is None


def test_extras_by_hand():
    # 후보 5, 정답 0·4, 위 2칸 = 0·1 → 하나 맞음
    got = js.extras([0.9, 0.8, 0.1, 0.2, 0.3], {0, 4}, 2)
    assert got == {"precision": 0.5, "f1": 0.5, "accuracy": 1 - 2 / 5}
