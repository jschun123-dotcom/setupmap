"""#216 국산 모델 점수 스크립트 계약(mlx 없이 되는 부분): 예·아니오 점수, 첫 토큰, 후보마다 점수 하나"""
from fogmap import kor_judge as kj


def entry(n):
    return {"repo": "r/1", "purpose": "은하 측광 코드",
            "candidates": [{"id": f"c{i}", "text": f"후보{i}", "kind": "package", "label4": "unknown"} for i in range(1, n + 1)]}


def test_kor_yes_no_score_and_first_ids():
    lp = {1: -0.1, 2: -3.0, 3: -5.0}.get
    assert kj.yes_no_score(lp, [1], [2, 3]) > 0
    assert kj.yes_no_score(lp, [3], [1]) < 0
    enc = {"예": [1, 9], "네": [1], "아니오": [2], "아니": [2, 4]}.get
    assert kj.first_ids(enc, ("예", "네")) == [1] and kj.first_ids(enc, ("아니오", "아니")) == [2]


def test_kor_score_entry_one_score_per_candidate():
    e = entry(3)
    scores, tokens = kj.score_entry(e, lambda ids: float(len(ids)), lambda t: list(range(len(t))))
    assert set(scores) == {"c1", "c2", "c3"} and tokens == sum(len(kj.kor_prompt(e["purpose"], c["text"]))
                                                               for c in e["candidates"])
