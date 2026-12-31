"""우리말 풀이: 무엇을 풀고, 어떤 답을 버리나 (m08_shelf/gloss_rules). 기대값은 규칙에서 손으로 정한 것."""
import pytest

from fogmap_web.modules.m08_shelf import gloss_rules as rules

PAPER, REPO = "https://openalex.org/W1", "https://github.com/astropy/astropy"
ASTROPY = "astropy/astropy - Astronomy and astrophysics core library"
TITLE = "DeepMoon: Lunar Crater Identification via 3 Deep Learning Models"


@pytest.mark.parametrize("name, line, url, how", [
    ("Watering Plants On Time", "Watering Plants On Time - 2024 article", PAPER, "translate"),
    ("Attention", "Attention - 2017 article", "https://arxiv.org/abs/1", "translate"),
    ("How to water your plants at home", "", "https://pots.example.org/a", "translate"),  # 긴 이름
    ("Astropy", ASTROPY, REPO, "describe"),
    ("Astropy", "astropy/astropy", REPO, None),  # 설명이 없으면 지어내야 한다
    ("shapely", "shapely - 비슷한 공개 프로젝트 8곳 가운데 2곳이 씀", REPO, None),  # 쓰인 횟수는 설명이 아니다
    ("crater-set", "crater-set - 비슷한 공개 프로젝트 8곳 가운데 1곳이 씀: a/b", "https://huggingface.co/datasets/a/b", None),
    ("Pot care guide", "Pot care guide", "https://pots.example.org/a", None),
    ("달 충돌구 찾기 Crater", ASTROPY, PAPER, None),
    ("2024", "2024 - 2024 article", PAPER, None),
    ("Watering Plants On Time", "", "", None),  # 사람이 적어 넣은 이름은 바깥 근거가 없다
])
def test_way(name, line, url, how):
    assert rules.way(name, line, url) == how


@pytest.mark.parametrize("how, name, line, said, why", [
    ("translate", TITLE, "", "DeepMoon: 딥러닝 모델 3개로 달 충돌구 찾기", None),
    ("translate", TITLE, "", "DeepMoon: 딥러닝 모델 5개로 달 충돌구 찾기", "원문에 없는 숫자"),
    ("translate", TITLE, "", "DeepMoon: NASA 모델로 달 충돌구 찾기", "원문에 없는 이름"),
    ("translate", TITLE, "", "딥러닝으로 달 충돌구 찾기", "고유명사가 사라짐"),
    ("translate", TITLE, "", "딥문(DeepMoon): 달 충돌구 찾기", "이름을 소리 나는 대로 적음"),
    ("translate", TITLE, "", "DeepMoon Lunar Crater", "우리말이 아님"),
    ("translate", TITLE, "", "DeepMoon 달 충돌구 識別", "다른 나라 글자가 섞임"),
    ("translate", TITLE, "", "DeepMoon " + "달 " * 60, "너무 김"),
    ("translate", "Star catalogue of 1,500 sources", "", "별 1500개의 목록", None),
    ("translate", "Robust CNNs for craters", "", "충돌구를 찾는 튼튼한 CNN", None),
    ("describe", "Astropy", ASTROPY, "천문 자료를 다루는 기본 도구", None),
    ("describe", "Astropy", ASTROPY, "움직이는 별을 보는 도구", None),
    ("describe", "Astropy", ASTROPY, "아스트로파이는 천문 도구", "이름을 소리 나는 대로 적음"),
    ("describe", "Astropy", ASTROPY, "NumPy 로 만든 천문 도구", "원문에 없는 이름"),
    ("describe", "Astropy", ASTROPY, "별 100만 개를 담은 자료", "원문에 없는 숫자"),
    ("describe", "Astropy", ASTROPY, "천문 " * 21, "너무 김"),
])
def test_fault(how, name, line, said, why):
    assert rules.fault(how, name, line, said.strip()) == why


@pytest.mark.parametrize("name, said, same", [
    ("DeepMoon", "딥문", True), ("SunPy", "선파이", True), ("NumPy", "넘파이로", True), ("Pandas", "판다스", True),
    ("Astropy", "천문", False), ("Docker", "상자", False), ("lunar-crater-dataset", "데이터셋", False),
])
def test_sounds(name, said, same):
    assert rules._sounds_like(name, said) is same
