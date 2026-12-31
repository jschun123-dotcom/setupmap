"""판정 모델에게 보내는 목적 글의 꼴(contracts/judge-api.md 'purpose의 꼴')"""
import pytest

from fogmap_web.modules.m05_judging.purpose import lines


@pytest.mark.parametrize("said, want", [
    ({"want": "나누고 싶음", "outcome": "목록", "situation": "사진이 많음", "have": "노트북"}, "사진이 많음\n나누고 싶음\n목록"),
    ({"want": " 첫 줄\n둘째 줄 ", "outcome": "가\r\n\n나", "situation": "다"}, "다\n첫 줄 둘째 줄\n가 나"),  # 칸 안의 줄바꿈이 줄 수를 늘리지 않음
    ({"want": "나누고 싶음", "outcome": None, "situation": " \n "}, "나누고 싶음"),
    ({}, ""),
])
def test_one_line_for_each_field(said, want):
    assert lines(said) == want


def test_never_longer_than_the_model_takes():
    assert len(lines(dict.fromkeys(("situation", "want", "outcome"), "가" * 3000))) == 4000
