"""체험에 맞게 줄여 까는 글. PyPI 와 PyTorch 의 목록, pip 을 흉내 낸다."""
import json
from pathlib import Path

import pytest
from packaging import tags

from fogmap_web.layers import fit

PLATFORM = "manylinux_2_28_x86_64"
MB = 1_000_000


def wheel(name, version, mb, tag=f"cp312-cp312-{PLATFORM}"):
    return {"filename": f"{name.replace('-', '_')}-{version}-{tag}.whl", "size": mb * MB, "packagetype": "bdist_wheel"}


class Index:
    def __init__(self):
        self.packages, self.cpu, self.asked = {}, {}, []

    def add(self, name, *versions, mb=1, needs=(), files=None):
        self.packages[name] = {"info": {"version": versions[-1], "requires_dist": list(needs)},
                               "releases": {v: files or [wheel(name, v, mb)] for v in versions}}

    def fetch(self, url, method="GET"):
        self.asked.append((method, url))
        if url.startswith(fit.CPU_INDEX):
            name = url.removeprefix(fit.CPU_INDEX).strip("/")
            if name not in self.cpu:
                raise OSError("없음")
            return f'<a href="https://cpu/{name}.whl#sha256=0" data-x="1">{name}-{self.cpu[name][0]}+cpu-cp312-cp312-{PLATFORM}.whl</a>'
        if url.startswith("https://cpu/"):
            mb, needs = self.cpu[url.split("/")[-1].split(".whl")[0]][1:]
            return mb * MB if method == "HEAD" else "".join(f"Requires-Dist: {n}\n" for n in needs)
        name = url.removeprefix("https://pypi.org/pypi/").split("/")[0]
        if name not in self.packages:
            raise OSError("없음")
        return json.dumps(self.packages[name])


@pytest.fixture
def index(monkeypatch, tmp_path):
    fake = Index()
    monkeypatch.setattr(fit, "fetch", fake.fetch)
    monkeypatch.setattr(fit.tags, "sys_tags", lambda: [tags.Tag("cp312", "cp312", PLATFORM), tags.Tag("py3", "none", "any")])
    monkeypatch.setattr(fit, "there", lambda name, wanted: name == "numpy")  # 범용 이미지에 든 것
    monkeypatch.setattr(fit, "NOTE", str(tmp_path / "fit.json"))
    monkeypatch.setattr(fit.site, "getusersitepackages", lambda: str(tmp_path / "site"))
    fit.source.cache_clear(), fit.order.cache_clear()
    yield fake
    fit.source.cache_clear(), fit.order.cache_clear()


@pytest.fixture
def put(index):
    """깔기를 흉내 내고 (끝 코드, pip 에 준 것들, 해시로 깐 것, 적은 글)을 돌려준다."""
    def go(*picked, code=0):
        said, exact = [], []

        def pip(args, user):
            assert user and "--dry-run" not in args
            said.append(args)
            return code

        def install(layer, user):
            assert user and layer["layer"] != "project"  # project 로 넘기면 바꾼 것을 되돌린다
            exact.extend(p["name"] for p in layer["locked"])
            return 0

        layer = {"layer": "project", "title": "프로젝트", "locked": [{"name": n, "version": v, "sha256": ["0"]} for n, v in picked]}
        ended = fit.put(layer, pip, install)
        return ended, said, exact, json.loads(Path(fit.NOTE).read_text(encoding="utf-8"))
    return go


def torch(index, mb=200):
    index.add("torch", "2.0", mb=500, needs=["gpu-kit; platform_system != 'none'"])
    index.add("gpu-kit", "1.0", mb=2500)
    index.cpu["torch"] = ("2.0", mb, ["numpy"])


def test_small_parts_are_installed_as_checked(index, put):
    index.add("small-kit", "1.0", mb=5, needs=["numpy>=1", "other-kit", "never; extra == 'gpu'"])
    index.add("other-kit", "3.0")
    assert put(("small-kit", "1.0")) == (0, [["small-kit==1.0"]], ["small-kit"], {"skipped": {}, "instead": {}})
    assert not any("/numpy/" in url or "/never/" in url for _, url in index.asked)  # 이미 든 것과 부르지 않은 것은 묻지도 않는다


def test_a_part_that_is_too_big_is_left_out(index, put):
    index.add("small-kit", "1.0", mb=5)
    index.add("wrap-kit", "1.0", needs=["huge-kit"])
    index.add("huge-kit", "9.0", mb=fit.LIMIT_MB)
    ended, said, exact, note = put(("Wrap_Kit", "1.0"), ("small-kit", "1.0"))
    assert (ended, said, exact) == (0, [["small-kit==1.0"]], ["small-kit"])
    assert note["skipped"] == {"Wrap_Kit": f"받을 것이 {fit.LIMIT_MB + 1}MB, 한 체험의 한도는 {fit.LIMIT_MB}MB"}


def test_screen_packages_are_swapped_and_stay_swapped(index, put, tmp_path):
    index.add("opencv-python-headless", "5.1", mb=60)
    index.add("yolo-kit", "1.0", needs=["opencv-python>=4.6"])
    ended, said, exact, note = put(("opencv-python", "5.1"), ("yolo-kit", "1.0"))
    assert said[0] == ["--no-deps", "opencv-python-headless==5.1"] and exact == ["yolo-kit"] and ended == 0
    assert "opencv-python-headless==5.1" in said[-1] and "--no-deps" not in said[-1]  # 짝이 쓰는 것(numpy)도 온다
    assert note["instead"] == {"opencv-python": "opencv-python-headless"}
    stub = (tmp_path / "site/opencv_python-5.1.dist-info/METADATA").read_text(encoding="utf-8")
    assert "Name: opencv-python\nVersion: 5.1\n" in stub  # pip 이 원래 것을 다시 받지 않는다


def test_torch_comes_without_the_graphics_card_parts(index, put):
    torch(index)
    index.add("yolo-kit", "1.0", needs=["torch>=1.8"])
    ended, said, exact, note = put(("yolo-kit", "1.0"))
    assert said[0] == ["--no-deps", "--index-url", fit.CPU_INDEX, "torch==2.0+cpu"] and exact == ["yolo-kit"] and ended == 0
    assert list(note["instead"]) == ["torch"] and note["skipped"] == {}
    assert not any("gpu-kit" in url for _, url in index.asked)


def test_torch_without_a_cpu_build_is_too_big(index, put):
    torch(index)
    index.cpu.clear()
    ended, said, _, note = put(("torch", "2.0"))
    assert (ended, said, note["instead"]) == (0, [], {}) and note["skipped"]["torch"].startswith("받을 것이 3.0GB")


def test_only_files_for_this_machine_are_counted(index):
    index.add("kit", "1.0", "2.0", files=[wheel("kit", "2.0", 900, "cp312-cp312-win_amd64"), wheel("kit", "2.0", 7)])
    index.packages["kit"]["releases"]["3.0"] = [wheel("kit", "3.0", 1, "cp313-cp313-win_amd64")]
    assert fit.walk(["kit"]) == {"kit": ("2.0", 7.0)}


def test_downloaded_setup_swaps_but_leaves_nothing_out(index, tmp_path, monkeypatch, capsys):
    """내려받는 셋업: 이미지에 바로 깔고, 크기 때문에 빼지 않고, 무엇을 바꿨는지 켤 때 보인다."""
    from fogmap_web.layers import install as base
    torch(index)
    index.add("opencv-python-headless", "5.1", mb=60)
    index.add("huge-kit", "9.0", mb=fit.LIMIT_MB * 2)
    monkeypatch.setattr(fit.sysconfig, "get_path", lambda name: str(tmp_path / "image"))
    monkeypatch.setattr(base, "CHANGED", tmp_path / "changed.json")
    monkeypatch.setattr(base, "RECORD", tmp_path / "layers")
    said, exact = [], []
    layer = {"layer": "project", "title": "프로젝트", "explain": "고른 것", "locked": [
        {"name": n, "version": v, "sha256": ["0"]} for n, v in (("opencv-python", "5.1"), ("torch", "2.0"), ("huge-kit", "9.0"))]}
    ended = fit.put(layer, lambda args, user: said.append((args, user)) or 0, lambda x, user: exact.extend(p["name"] for p in x["locked"]) or 0,
                    user=False, limit=None, note=base.CHANGED)
    assert ended == 0 and exact == ["huge-kit"] and not any(user for _, user in said)
    assert [a[-1] for a, _ in said[:2]] == ["torch==2.0+cpu", "opencv-python-headless==5.1"]
    assert (tmp_path / "image/opencv_python-5.1.dist-info/METADATA").is_file() and not (tmp_path / "site").exists()
    base.show()
    shown = capsys.readouterr().out
    assert "바꿔 깐 것: opencv-python -> opencv-python-headless" in shown and "바꿔 깐 것: torch -> CPU 판" in shown


def test_graphics_card_people_keep_the_real_torch(index, put, monkeypatch):
    torch(index, mb=1)
    index.packages["torch"]["releases"]["2.0"] = [wheel("torch", "2.0", 1)]
    index.packages["gpu-kit"]["releases"]["1.0"] = [wheel("gpu-kit", "1.0", 1)]
    monkeypatch.setenv("TORCH", "gpu")
    ended, said, exact, note = put(("torch", "2.0"))
    assert (ended, exact, note["instead"]) == (0, ["torch"], {}) and not any(fit.CPU_INDEX in url for _, url in index.asked)


def test_failed_install_is_told(index, put):
    index.add("small-kit", "1.0")
    assert put(("small-kit", "1.0"), code=1)[0] == 1


def test_a_badly_written_need_does_not_stop_the_count(index):
    """gdown 은 줄 끝 글자가 붙은 채 올라가 있어, 그것을 쓰는 ultralytics 와 vllm 의 셈이 통째로 멈췄다(2026-12-23)."""
    index.add("yolo-kit", "1.0", needs=["old-kit"])
    index.add("old-kit", "1.0", mb=2, needs=["plain-kit (>=1.0)\r", "extra-kit ; extra == 'x'\r", "이상한 글 !!"])
    index.add("plain-kit", "1.0", mb=3)
    assert fit.walk(["yolo-kit"]) == {"yolo-kit": ("1.0", 1.0), "old-kit": ("1.0", 2.0), "plain-kit": ("1.0", 3.0)}


def test_what_is_already_here_can_be_counted_too(index):
    index.add("numpy", "2.0", mb=16)
    assert fit.walk(["numpy"]) == {} and fit.walk(["numpy"], have=lambda *_: False) == {"numpy": ("2.0", 16.0)}
