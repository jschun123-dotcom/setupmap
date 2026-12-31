"""사용 난이도의 규칙. 적힌 것만 안다고 하고, 모르는 것은 뒤로 미루지 않는다."""
import pytest

from fogmap_web.modules.m08_shelf import load_rules as rules

NOTHING = {"size_mb": None, "part_count": None, "gpu": None, "access_need": None, "upkeep": None, "license_name": None}


def load(**known):
    return {**NOTHING, **known}


@pytest.mark.parametrize("text, parts, said", [
    ("This model requires a CUDA-capable GPU.", None, "needed"),
    ("A plotting tool.\nGPU is required.", {"numpy"}, "needed"),
    ("그래픽카드가 꼭 필요합니다.", None, "needed"),
    ("No GPU required, runs on a laptop.", {"torch"}, "none"),
    ("GPU is not required.", None, "none"),
    ("그래픽카드가 필요 없습니다.", None, "none"),
    ("Requires a GPU for training.", None, None),  # 늘 필요하다는 말이 아니다
    ("A GPU is recommended.", {"numpy"}, None),
    ("Training needs a GPU if the data is large.", None, None),
    ("Requires a GPU. No GPU needed for the demo.", None, None),  # 말이 엇갈림
    ("Counts craters.", {"numpy", "scipy"}, "none"),
    ("Counts craters.", {"numpy", "torch"}, None),  # 딸려 온 것만으로는 정하지 않는다
    ("Counts craters.", {"nvidia-cublas"}, None),
    ("Counts craters.", None, None),
    ("", {"numpy"}, None),  # 설명서를 읽지 못함
])
def test_graphics_card(text, parts, said):
    assert rules.gpu(text, parts) == said


@pytest.mark.parametrize("text, said", [
    ("You need an API key.", "needed"), ("An API key is required.", "needed"), ("You must sign up first.", "needed"),
    ("No API key required.", "none"), ("Reads star tables.", "none"),
    ("Set your api_key to use the cloud.", None), ("Paid support is available.", None), ("An API key is required if you use the cloud.", None), ("", None),
])
def test_sign_up_key_and_money(text, said):
    assert rules.access(text) == said


def test_a_model_kept_in_many_forms_is_counted_once():
    files = [("model.safetensors", 151_000_000), ("pytorch_model.bin", 151_000_000), ("tf_model.h5", 151_000_000), ("vocab.json", 4_000_000)]
    assert rules.model_mb(files) == 155
    assert rules.model_mb([("a.safetensors", 0)]) is None and rules.model_mb([]) is None


def test_light_puts_back_what_is_big_or_needs_something():
    assert rules.against("light", load(size_mb=3100, part_count=78, gpu="needed")) == "'체험·발표용'과 안 맞음: 설치가 크고 그래픽카드가 꼭 필요함"
    assert rules.against("light", load(size_mb=401)) == "'체험·발표용'과 안 맞음: 내려받을 것이 큼"
    assert rules.against("light", load(access_need="needed")) == "'체험·발표용'과 안 맞음: 가입이나 돈이 필요함"
    assert rules.against("light", load(size_mb=400, part_count=500, upkeep="stopped", license_name="CC-BY-NC-4.0")) is None  # 부품 수는 보이기만


def test_service_looks_at_upkeep_and_terms_only():
    assert rules.against("service", load(size_mb=3100, gpu="needed", access_need="needed")) is None
    assert rules.against("service", load(upkeep="stopped", license_name="cc-by-nc-4.0")) == "'실제 서비스용'과 안 맞음: 관리가 멈춘 것으로 보이고 라이선스에 비상업 조건이 있음"
    assert rules.against("service", load(license_name="GPL-3.0")) is None


def test_expert_and_unknown_are_never_put_back():
    worst = load(size_mb=9000, gpu="needed", access_need="needed", upkeep="stopped", license_name="CC-BY-NC")
    assert rules.against("expert", worst) is None
    assert all(rules.against(level, NOTHING) is None for level in ("light", "service", "expert"))


def test_what_the_person_cannot_use_counts_at_every_level():
    said = "돈이 드는 서비스는 안 됨"
    assert rules.against("expert", load(access_need="needed", gpu="needed"), said) == "'쓸 수 없는 것'과 안 맞음: 가입이나 돈이 필요함"
    assert rules.over("light", load(size_mb=900, access_need="needed"), said) == ["size", "access"]
    assert rules.against("expert", load(), said) is None
