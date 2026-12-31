"""학습 자료 늘리기(#279): 이름 거르기, 분야 고르기, 뺄 논문, 같은 논문 한 번. 저장소·논문은 지어낸 것"""
import random
from collections import Counter

import pytest

from fogmap import judge_grow as jg
from fogmap import judge_hard as jh
from fogmap import judge_pack as jp


@pytest.mark.parametrize("name,ok", [
    ("Image Segmentation", True), ("U-Net", True), ("DNA analysis", True), ("Test", False), ("All", False), ("4k", False),
    ("How do I get a refund?", False), ("Airline customer service", False), ("+1 (888) 829-0881", False), ("x" * 61, False), ("3D", False)])
def test_keep_name(name, ok):
    assert jg.keep_name(name) is ok


def test_topic_only_in_decided_fields():
    assert jg.topic("A catalogue of galaxies")[:2] == ("galax", "space")
    assert jg.topic("Protein folding with networks")[1] == "bio"
    assert jg.topic("Interactive visualization in WebGL") is None and jg.topic("Trade in Europe") is None


def paper(n, title, tasks=("Image Segmentation",), repos=(), methods=()):
    return {"paper_url": f"https://papers.example/{n}", "title": title, "arxiv_id": None, "tasks": list(tasks),
            "methods": [{"name": m, "main_collection": None} for m in methods], "repos": list(repos)}


def test_paper_rows():
    papers = [paper(1, "Galaxy shapes", ["Image Segmentation", "Test"], ["fake/a"], ["U-Net"]),
              paper(2, "Galaxy  Shapes"),                       # 같은 제목은 한 번만
              paper(3, "Protein maps", repos=["fake/blocked"]),
              paper(4, "Protein paths", ["All"]),               # 남는 이름이 없음
              paper(5, "Protein parts")]
    deps = [{"repo": "fake/a", "status": "ok", "deps": ["astropy"], "files": ["requirements.txt"]}]
    rows, n = jg.paper_rows(papers, deps, {}, lambda p, repos: "fake/blocked" in repos)
    assert Counter(r["repo"] for r in rows) == {"fake/a": 3, "paper/5": 1}
    assert {(r["kind"], r["linked"]) for r in rows if r["repo"] == "fake/a"} == {("package", True), ("task", True), ("method", True)}
    assert all(r["label"] == 1 and r["domain"] == ("space" if r["repo"] == "fake/a" else "bio") for r in rows)
    assert n["뺀 논문"] == 1 and n["거른 이름"] == 2
    assert jp.paper_title(rows[0]["purpose"]) == "galaxy shapes"  # 같은 논문을 비교 묶음에서 뺄 수 있어야 함


def test_quick_draw_has_the_same_odds():
    count, rng = {"많이": 90, "조금": 10, "뺌": 1000}, random.Random(0)
    names, cum = sorted(count), []
    for k in names:
        cum.append((cum[-1] if cum else 0) + count[k])
    first = [jh.draw_quick(rng, names, cum, lambda n: n == "뺌", 1)[0] for _ in range(500)]
    assert first.count("많이") / 500 == pytest.approx(0.9, abs=0.05) and "뺌" not in first
    assert sorted(jh.draw_quick(rng, names, cum, lambda n: False, 3)) == names
