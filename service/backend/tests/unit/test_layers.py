"""셋업의 세 층 (결정 066)."""
import json
import re
import shutil
from pathlib import Path

import pytest

from fogmap_web import layers
from fogmap_web.layers import start

SERVICE = Path(__file__).resolve().parents[3]


def pick(name, version="1.0", registry="pypi"):
    return {"registry": registry, "name": name, "version": version, "sha256": ["a" * 64]}


def names(plan):
    return [(x["layer"], [p["name"] for p in x["locked"]] if x["layer"] == "project" else None) for x in plan]


@pytest.fixture
def farm(tmp_path, monkeypatch):
    """우주 파일을 빼고 가짜 분야 파일 하나를 넣은 층 폴더. 코드는 그대로다."""
    shutil.copytree(layers.HOME, tmp_path / "layers")
    (tmp_path / "layers/domains/space.json").unlink()
    fake = {"layer": "farm", "title": "농업(가짜)", "explain": "시험용 분야",
            "packages": [{"name": "crop-index", "does": "작물 지수 계산", "why": "시험"}, {"name": "soil", "does": "흙", "why": "시험"}],
            "locked": [{"name": n, "version": v, "sha256": [n[0] * 64]} for n, v in (("crop-index", "2.0"), ("soil", "3.0"))]}
    (tmp_path / "layers/domains/farm.json").write_text(json.dumps(fake), encoding="utf-8")
    monkeypatch.setattr(layers, "HOME", tmp_path / "layers")


def test_every_file_is_pinned():
    screen = json.loads((layers.HOME / "screen.json").read_text(encoding="utf-8"))
    for layer in (layers.general(), *layers.domains(), screen):
        have = {p["name"] for p in layer["locked"]}
        assert {p["name"] for p in layer["packages"]} <= have, layer["layer"]
        assert all(p["does"] and p["why"] for p in layer["packages"])
        assert all(p["version"] and p["sha256"] and all(re.fullmatch("[0-9a-f]{64}", h) for h in p["sha256"]) for p in layer["locked"])
    general = {p["name"] for p in layers.general()["locked"]}
    for domain in layers.domains():  # 분야가 범용의 판을 바꾸지 않는다
        assert not general & {p["name"] for p in domain["locked"]}


def test_the_image_version_moves_with_the_file():
    assert layers.general()["version"] == (SERVICE / "deploy/base/VERSION").read_text(encoding="utf-8").strip()
    made = (SERVICE / "deploy/base/Dockerfile").read_text(encoding="utf-8")
    assert f"FROM {layers.BLANK}\n" in made and "USER 1000" in made


def test_each_part_goes_to_its_layer():
    general, astropy = layers.pinned("NumPy"), layers.pinned("astropy")
    assert layers.place(pick("NumPy", general))["layer"] == "general"
    assert layers.place(pick("astropy", astropy))["layer"] == "space"
    other = layers.place(pick("numpy", "1.0"))
    assert other["layer"] == "project" and general in other["why"]  # 층과 판이 다르면 고른 판을 따로 더한다
    assert layers.place(pick("numpy", registry="npm"))["layer"] == "project" and layers.place(None)["layer"] == "none"
    assert names(layers.plan([pick("numpy", general)])) == [("general", None)]
    assert names(layers.plan([pick("astropy", astropy), pick("my-tool")])) == [("general", None), ("space", None), ("project", ["my-tool"])]
    assert names(layers.plan([pick("my-tool")])) == [("general", None), ("project", ["my-tool"])]  # 우주 부품이 없으면 우주 층도 없음
    assert layers.plan([pick("x", registry="npm")]) == []


def test_another_domain_is_one_file(farm):
    """우주 파일을 다른 분야 파일로 바꾸는 것만으로 그 분야의 셋업이 된다."""
    plan = layers.plan([pick("crop-index", layers.pinned("crop-index")), pick("astropy", "8.0")])
    assert names(plan) == [("general", None), ("farm", None), ("project", ["astropy"])]
    made = layers.dockerfile(plan)
    assert made.index("COPY general.json") < made.index("COPY farm.json") < made.index("project.json") and "space" not in made


def test_only_the_project_layer_is_swapped():
    """화면 없는 판과 CPU 판으로 바꾸는 것은 고른 부품의 층뿐이고, 그래픽카드가 있으면 한 낱말로 되돌린다."""
    made = layers.dockerfile(layers.plan([pick("my-tool")]))
    assert "install.py /opt/fogmap/general.json" in made and "fit.py /opt/fogmap/project.json" in made
    assert made.index("ARG TORCH=cpu") < made.index("RUN python /opt/fogmap/fit.py")
    plain = layers.dockerfile(layers.plan([pick("numpy", layers.pinned("numpy"))]))
    assert "fit.py" not in plain and "TORCH" not in plain


def test_the_screen_stays_out_of_the_base_image():
    """편집 화면은 내려받는 셋업에만. 체험이 쓰는 범용 이미지는 그대로다."""
    assert not {"jupyterlab", "ipykernel"} & {p["name"] for layer in (layers.general(), *layers.domains()) for p in layer["locked"]}
    assert "screen" not in (SERVICE / "deploy/base/Dockerfile").read_text(encoding="utf-8")
    made = layers.dockerfile(layers.plan([pick("my-tool")]))
    assert made.index("general.json") < made.index("screen.txt") < made.index("project.json")


def test_the_kernel_keeps_the_versions_below_it():
    """고른 부품이 깔리는 파이썬에 더하는 것은 모두 해시가 있고, 앞 층의 판을 바꾸지 않는다."""
    files = layers.screen_files()
    pins = {name: dict(re.findall(r"^([\w.-]+)==(\S+) --hash=sha256:[0-9a-f]{64}", files[name], re.M)) for name in ("screen.txt", "kernel.txt")}
    assert all(len(pins[n]) == len(files[n].splitlines()) for n in pins)
    assert "ipykernel" in pins["kernel.txt"] and "jupyterlab" not in pins["kernel.txt"] and "jupyterlab" in pins["screen.txt"]
    below = {p["name"]: p["version"] for layer in (layers.general(), *layers.domains()) for p in layer["locked"]}
    assert all(below.get(n, v) == v for n, v in pins["kernel.txt"].items())


@pytest.mark.parametrize("owner, open_to_1000, want", [
    ((1000, 1000), True, (1000, 1000)), ((1001, 100), False, (1001, 100)),  # 리눅스: 폴더 주인 그대로
    ((0, 0), True, (1000, 1000)),  # 맥과 윈도의 도커 데스크톱
    ((0, 0), False, (0, 0))])  # 관리자가 푼 폴더, 관리자 없이 도는 도커
def test_the_screen_runs_as_the_owner_of_the_folder(owner, open_to_1000, want):
    assert start.who(*owner, can_write=lambda number: number == 1000 and open_to_1000) == want


def test_the_screen_keeps_its_guards():
    """상자 안에서는 0.0.0.0 으로 열어야 해서, 다른 이름으로 들어온 부름을 막는 검사를 손으로 켠다. 토큰을 끄는 말은 없다."""
    assert "--ServerApp.allow_remote_access=False" in start.LAB and not [x for x in start.LAB if "token" in x.lower() or "password" in x.lower()]


def test_only_the_download_gets_the_base_for_node_parts():
    """노드 부품만 고른 셋업: 내려받는 것은 화면을 띄우려고 범용 층이 들고, 체험에는 파이썬 층이 없다."""
    from fogmap_web.modules.m10_setups import bundle
    parts = [{"package": pick("web", registry="npm")}]
    assert bundle.plan(parts) == [] and [x["layer"] for x in bundle.built(parts)] == ["general"] and bundle.built([{"package": None}]) == []
