"""'잘 알려진 것 / 확인 필요'를 나누는 규칙 (결정 063). 기대값은 docs/research/확인_필요_나누는_기준.md 의 표에서 옮겼다."""
import pytest

from fogmap_web.modules.m03_scope.known_rules import WHY, rule_of


def rule(name="교차 검증", note="자료를 나눠 번갈아 재는 방법", slot_id=9, domain=False, kind="method", **more):
    return rule_of(name, note, slot_id=slot_id, domain=domain, kind=kind, **more)


@pytest.mark.parametrize("slot_id", [1, 2, 3, 9, 12])
def test_common_concepts_are_known(slot_id):
    assert rule(slot_id=slot_id) is None and rule(slot_id=slot_id, kind="concept") is None


@pytest.mark.parametrize("slot_id, want", [(4, "setup_tool"), (5, "setup_tool"), (6, "setup_tool"), (7, "setup_tool"),
                                           (8, "setup_tool"), (10, "support"), (11, "terms")])
def test_these_places_are_always_checked(slot_id, want):
    assert rule(slot_id=slot_id) == want


@pytest.mark.parametrize("kind, want", [("tool", "setup_tool"), ("data", "setup_tool"), ("model", "setup_tool"),
                                        ("service", "support"), ("paper", "late"), ("rule", "terms")])
def test_kind_is_checked_wherever_it_appears(kind, want):
    assert rule(kind=kind) == want


@pytest.mark.parametrize("note, want", [
    ("최신 버전에서 됨", "version"), ("파이썬 3.12 에서 됨", "version"), ("무료로 쓸 수 있음", "price"), ("한 달 요금이 쌈", "price"),
    ("MIT 라이선스", "terms"), ("저작권을 살펴야 함", "terms"), ("지원 종료된 방법", "support"), ("의료 진단에 씀", "late"),
    ("정확도가 95 퍼센트", "late")])
def test_words_that_need_checking(note, want):
    assert rule(note=note) == want


def test_words_that_look_alike_are_left_alone():
    assert rule(note="방법을 고르는 문법과 비법") is None  # '법'이 들어도 법이 아니다
    assert rule(name="F1 점수") is None and rule(name="어떤 연구 2021") == "late"


def test_niche_irreversible_and_unsure():
    assert rule(domain=True) == "niche" and rule(irreversible=True) == "late" and rule(unsure=True) == "unsure"


def test_model_can_only_raise():
    """모델이 확실하다고 해도 규칙에 걸린 것은 내려가지 않는다."""
    assert rule(slot_id=5, kind="concept", unsure=False) == "setup_tool"
    for word, want in (("version", "version"), ("price", "price"), ("terms", "terms"), ("support", "support"), ("figure", "late")):
        assert rule(depends_on=[word]) == want
    assert all(WHY.values())
