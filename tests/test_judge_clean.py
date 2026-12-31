"""학습 자료 고치기(결정 076): 같은 이름 합치기, 넓은 이름 빼기, 빈칸 줄이기. 논문은 지어낸 것"""
import re

import pytest

from fogmap import judge_clean as jk
from fogmap import judge_features as jf


def paper(**used):
    return {"text": "글", "month": "2020-01", "fold": 0, "used": {k: {n.lower(): n for n in v} for k, v in used.items()}}


@pytest.mark.parametrize("kind, a, b", [
    ("task", "Object Detection", "object-detection"), ("task", "Reinforcement Learning (RL)", "reinforcement-learning"),
    ("task", "Gaussian Processes", "gaussian process"), ("package", "Scikit_Learn", "scikit-learn")])
def test_same_thing_gets_one_name(kind, a, b):
    assert jk.one_name(kind, a) == jk.one_name(kind, b)


def test_different_things_stay_apart():
    names = ["time series", "time series analysis", "classification", "general classification", "image segmentation", "instance segmentation"]
    assert len({jk.one_name("task", n) for n in names}) == len(names)


def test_cleaning_merges_drops_and_leaves_the_old_world_alone():
    world = {"projects": {"a": paper(task=["Object Detection", "object-detection", "Astronomy"]), "b": paper(task=["Object Detection"], package=["six", "numpy"]),
                          "c": paper(task=["BIG-bench Machine Learning"])}, "keywords": {}}
    got, about, n = jk.cleaned(world, {"task|object-detection": "Finds objects", "package|numpy": "Arrays pypi"})
    used = {i: x["used"] for i, x in got["projects"].items()}
    assert used == {"a": {"task": {"object detection": "Object Detection"}}, "b": {"task": {"object detection": "Object Detection"}, "package": {"numpy": "numpy"}}, "c": {}}
    assert about["task|object detection"] == "Finds objects"  # 합쳐진 이름의 설명도 옮김
    assert n["한 논문에서 겹쳐 하나가 된 정답"] == 1 and n["뺀 정답"] == 3
    assert "astronomy" in world["projects"]["a"]["used"]["task"]


def test_every_dropped_name_is_written_in_its_merged_form():
    for name in jk.WHY:
        assert name in {jk.one_name("task", name), jk.one_name("package", name)}, name
    assert not {"classification", "segmentation", "time series", "numpy", "pandas"} & set(jk.WHY)


def test_wider_rules_keep_every_old_answer():
    for f, values in jf.FIELDS.items():
        if f in jk.WIDER:
            for v, sides in values.items():
                for old, new in zip(sides, jk.WIDER[f][v]):
                    assert old in new.pattern and re.compile(new.pattern)


def test_hyphen_no_longer_hides_a_task_and_nothing_reads_the_record():
    ask = jf.Ask("위성 사진에서 배를 찾아내고 싶어요.", "object-detection", "task", "space", "2020-01")
    h = jf.History([])
    assert jf.FEATURES["fit_data"](ask, h) is None and jf.FEATURES["wide_data"](ask, h) == 1.0
    assert jf.FEATURES["wide_task"](ask._replace(candidate="six", kind="package"), h) is None


def test_reach_shrinks_with_more_questions():
    assert jk.reach(400, 0.184) == pytest.approx(jk.reach(100, 0.184) / 2)
