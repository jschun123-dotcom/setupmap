"""새 피처 재기(결정 076): 같은 묶음에서 뽑은 틀린 답, 기록에서 자기 묶음 빼기, 이미 고른 것, 갈래. 이름은 지어낸 것"""
import random

import pytest

from fogmap import judge_features as jf
from fogmap import judge_mix as jm
from fogmap import judge_new as jn

ALL = set(range(jm.FOLDS))


@pytest.fixture(scope="module")
def world():
    p = {}
    for i in range(150):
        rng = random.Random(i)
        names = {f"도구{int(400 * rng.random() ** 1.5)}" for _ in range(6)}
        p[f"p{i:03d}"] = {"text": f"글 {i}", "month": f"20{15 + i % 9}-01", "fold": i % jm.FOLDS, "used": {"task": {n: n for n in names}}}
    return jn.World(p, {})


def none_share(w, way):
    n = {0: [], 1: []}
    for f in range(jm.FOLDS):
        qs, _ = jn.questions(w, f, ALL - {f}, way == "new", f)
        rows = jn.flat(qs)
        for y, c in zip((y for q in qs for y in q["y"]), jn.columns(w, ["near5"], rows, ALL - {f})):
            n[y].append(c[1])
    return {y: sum(v) / len(v) for y, v in n.items()}


def test_having_no_record_does_not_give_the_answer_away(world):
    new, old = none_share(world, "new"), none_share(world, "old")
    assert new[1] > 0.1 and abs(new[1] - new[0]) < 0.06
    assert old[1] - old[0] > 0.06  # 학습 쪽에서만 뽑으면 '기록 없음' 이 정답 쪽으로 기욺


def test_questions_and_lines(world):
    qs, _ = jn.questions(world, 0, ALL - {0}, True, 0)
    for q in qs:
        used = world.p[q["id"]]["used"]["task"]
        assert world.p[q["id"]]["fold"] == 0 and len(set(q["names"])) == 20
        assert all((n in used) == bool(y) for n, y in zip(q["names"], q["y"]))
    lines = jn.lines_of(world, ALL - {0}, True, 0)
    assert all(world.p[r["id"]]["fold"] != 0 and (r["name"] in world.p[r["id"]]["used"]["task"]) == bool(r["y"]) for r in lines)


def test_record_leaves_out_the_line_own_fold(world, monkeypatch):
    seen = []
    monkeypatch.setattr(jf, "table", lambda names, rows, h, testing: (seen.append((rows, h, testing)), [[0.0, 1.0]] * len(rows))[1])
    lines = jn.lines_of(world, ALL - {0}, True, 0)
    jn.columns(world, ["near5"], lines, ALL - {0})
    fold = {x["text"]: x["fold"] for x in world.p.values()}
    assert len(seen) == 4
    for rows, h, testing in seen:
        mine, theirs = {fold[r["purpose"]] for r in rows}, {fold[p.purpose] for p in h.projects}
        assert testing and len(mine) == 1 and theirs == ALL - {0} - mine


def test_chosen_never_holds_the_asked_name(world):
    lines = jn.with_chosen(world, jn.lines_of(world, ALL - {0}, True, 0), 1)
    given = [r for r in lines if r["chosen"]]
    assert 0.4 < len(given) / len(lines) < 0.6
    assert all(r["name"] not in r["chosen"] and set(r["chosen"]) <= set(world.p[r["id"]]["used"]["task"]) for r in given)
    two = jn.two_chosen(jn.questions(world, 0, ALL - {0}, True, 0)[0], 0)
    assert two and all(len(q["chosen"]) == 2 and all(q["y"][q["names"].index(c)] for c in q["chosen"]) for q in two)
    assert all(r["name"] not in r["chosen"] for r in jn.flat(two))


def test_score_splits_by_how_often_and_drops_chosen():
    used = {"흔함": 3, "드묾": 1}
    p = {f"t{i}": {"text": str(i), "month": None, "fold": 1, "used": {"task": {n: n for n, c in used.items() if i < c}}} for i in range(3)}
    p["q"] = {"text": "q", "month": None, "fold": 0, "used": {"task": {"흔함": "흔함", "드묾": "드묾", "새것": "새것", "고름": "고름"}}}
    q = {"id": "q", "kind": "task", "names": ["흔함", "드묾", "새것", "고름", "a", "b", "c"], "y": [1, 1, 1, 1, 0, 0, 0], "chosen": ("고름",)}
    got = jn.score(jn.World(p, {}), [q], [[9, 1, 8, 10, 7, 2, 3]], {1}, 1)[0]  # 고른 것을 빼면 위 셋: 흔함 새것 a
    assert got["3|often"] == 0 and got["3|seldom"] == 1 and got["3|unseen"] == 0 and got["3|seen"] == 0.5
    assert got["3|all"] == pytest.approx(1 / 3)


def test_blank_hides_about_the_asked_share():
    got = jn.blanked([[0.5, 0.0]] * 1000, 0.2, 1)
    assert 0.15 < sum(c == [0.0, 1.0] for c in got) / 1000 < 0.25 and jn.blanked([[0.5, 0.0]], 0.0, 1) == [[0.5, 0.0]]
