"""어려운 비교 묶음(결정 065): 같은 종류끼리, 틀린 답을 뽑는 곳, 겹침 막기. 저장소 이름은 지어낸 것"""
import random

import pytest

from fogmap import judge_compare as jc
from fogmap import judge_hard as jh

TOOLS = [f"도구{i:02d}" for i in range(40)]


def rows():
    out = []
    for dom in ("space", "bio"):
        for n in range(30):
            rng = random.Random(f"{dom}{n}")
            for t in rng.sample(TOOLS, 3) + ["어디나"]:
                out.append(dict(repo=f"fake/{dom}{n}", domain=dom, purpose=f"{dom} 목적 {n}", kind="task", sure=1, label=1,
                                candidate=f"{dom}{t}" if t != "어디나" else t))
            out.append(dict(repo=f"fake/{dom}{n}", domain=dom, purpose=f"{dom} 목적 {n}", kind="paper", sure=0, label=1, candidate=f"논문 {n}"))
    return [{"src": "x", "label4": "unknown", "group": r["repo"], **r} for r in out]


QUOTA = {("task", "space"): 4, ("task", "bio"): 4}


def test_bundle_rules():
    base = rows()
    dev, train, info = jh.make_bundle(base, {}, QUOTA, seed=0)
    assert info["questions"] == 8 and not info["short"]
    own = {}
    for r in base:
        if r["label"] == 1:
            own.setdefault(r["repo"], set()).add(jc.cand_name(r["candidate"]))
    for e in dev:
        names = [jc.cand_name(c["text"]) for c in e["candidates"]]
        assert len(set(names)) == 20 and {c["kind"] for c in e["candidates"]} == {"task"}
        assert "어디나" not in names                                 # 모두가 쓰는 이름은 뺌
        assert all(n.startswith(e["domain"]) for n in names)         # 같은 분야에서만
        for c, n in zip(e["candidates"], names):
            assert (c["label4"] == "used") == (n in own[e["repo"]])  # 쓴 것은 틀린 답으로 나오지 않음
    held = {e["repo"] for e in dev}
    assert not held & {r["repo"] for r in train}
    assert jh.make_bundle(base, {}, QUOTA, seed=0)[0] == dev and jh.make_bundle(base, {}, QUOTA, seed=1)[0] != dev


def test_overlapping_names():
    assert jh.overlaps("object detection", "3d object detection") and jh.overlaps("astropy", "astropy")
    assert not jh.overlaps("object detection", "object tracking")


def test_draw_follows_use_count_and_skips():
    count, rng = {"많이": 90, "조금": 10, "뺌": 1000}, random.Random(0)
    first = [jh.draw(rng, count, lambda n: n == "뺌", 1)[0] for _ in range(500)]
    assert set(first) == {"많이", "조금"} and first.count("많이") / 500 == pytest.approx(0.9, abs=0.05)
    assert sorted(jh.draw(rng, count, lambda n: False, 9)) == sorted(count)  # 모자라면 있는 만큼


def test_matched_rows_same_kind_only():
    base = rows()
    out = jh.matched_rows(base, {}, ratio=3)
    own = {(r["repo"], jc.cand_name(r["candidate"])) for r in base if r["label"] == 1}
    assert {r["kind"] for r in out} == {"task"}
    assert all(r["label"] == ((r["group"][len("public:"):], jc.cand_name(r["candidate"])) in own) for r in out)
    assert sum(r["label"] == 0 for r in out) == 3 * sum(r["label"] for r in out)


def test_name_used_as_another_kind_is_not_a_wrong_answer():
    """과제로 쓴 이름이 방법 쪽 틀린 답으로 뽑히면 두 정답 칸이 어긋남(자료 판 c760fc7d 의 106번째 줄)"""
    def r(repo, name, kind):
        return dict(repo=repo, domain="bio", purpose="목적 " + repo, kind=kind, sure=1, label=1, candidate=name)
    base = [r("f/a", "겹친이름", "task"), r("f/a", "a방법", "method")]
    base += [r(f"f/{i}", n, "method") for i in range(8) for n in (f"방법{i}", "겹친이름" if i == 0 else f"다른{i}")]
    for quick in (True, False):
        out = jh.matched_rows(base, {}, ratio=9, quick=quick)
        assert not [x for x in out if x["group"] == "public:f/a" and x["candidate"] == "겹친이름" and x["label"] == 0]
        assert len([x for x in out if x["group"] == "public:f/a" and x["kind"] == "method" and x["label"] == 0]) == 9


def test_bare_name_is_the_same_as_in_the_service():
    """주소 떼기는 service/judge/app/model.py 가 원본. 두 곳의 식이 갈라지지 않게 원본의 함수 글을 그대로 돌려 견줌"""
    import re
    from pathlib import Path
    src = (Path(__file__).parents[1] / "service/judge/app/model.py").read_text(encoding="utf-8")
    space = {"re": re}
    exec(re.search(r"^URL_RE = .+$", src, re.M)[0] + "\n" + re.search(r"^def bare_name.*?(?=\n\n\n)", src, re.M | re.S)[0], space)
    for t in ("Attrs https://pypi.org/project/attrs", "https://x.org/a", " a   b ", "3D 지도 http://a.b/c 도구"):
        assert space["bare_name"](t) == jc.bare_name(t)
    assert jc.bare_name("Attrs https://pypi.org/project/attrs") == "Attrs"
