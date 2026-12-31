"""공개 저장소에서 이름만 꺼내기 (결정 032의 선, 요청 W127)."""
import json
import sys
from pathlib import Path

import pytest

from fogmap_web.integrations.sources import inside
from fogmap_web.modules.m08_shelf import inside_use

SERVICE = Path(__file__).resolve().parents[3]
A, B, C = (f"https://github.com/{o}/x" for o in "abc")


def read(files):
    return inside._read(lambda path: files[path], list(files))


@pytest.mark.parametrize("url, at", [
    ("https://arxiv.org/pdf/1803.02192v2", (2, "https://arxiv.org/abs/1803.02192")), ("https://doi.org/10.48550/arXiv.2505.03385", (2, "https://arxiv.org/abs/2505.03385")),
    ("https://doi.org/10.1029/2018JE00559", (2, "https://doi.org/10.1029/2018JE00559")), ("https://doi.org/10.5281/zenodo.4418161", (4, "https://zenodo.org/records/4418161")),
    ("https://huggingface.co/datasets/a/b/tree/main", None), ("https://huggingface.co/datasets/a/b", (4, "https://huggingface.co/datasets/a/b")),
    ("https://huggingface.co/a/b", (6, "https://huggingface.co/a/b")), ("https://www.kaggle.com/c/flare/data", (4, "https://kaggle.com/c/flare")),
    ("https://www.kaggle.com/datasets/a/b/code", (4, "https://kaggle.com/datasets/a/b")), ("https://ssd.jpl.nasa.gov/api/horizons.api", (4, "https://ssd.jpl.nasa.gov/api/")),
    ("https://x.example.net/data/moon.zip", None), ("https://github.com/a/data", None), ("https://img.shields.io/data", None), ("https://blog.example.net/me", None)])
def test_where_a_link_goes(url, at):
    assert inside._place(url, "") == at


def test_lists_come_before_imports():
    code = '"import cv2\\n",\n"from sklearn.svm import SVC\\n",\n "import os, helper, rasterio as rio\\n"'
    files = {"README.md": "", "src/helper.py": "", "a.ipynb": code}
    assert {k for k in read(files) if k.startswith("pypi:")} == {"pypi:opencv-python", "pypi:scikit-learn", "pypi:rasterio"}  # 표준과 자기 파일은 뺀다
    assert {k for k in read({**files, "requirements.txt": "numpy"}) if k.startswith("pypi:")} == {"pypi:numpy"}


def test_conda_names_are_not_pypi_names():
    assert inside.packages("environment.yml", "dependencies:\n- gdal\n- pip:\n  - sunpy==5\n") == {"pypi:sunpy"}
    assert inside.packages("requirements.txt", "numpy\n") == {"pypi:numpy"} and inside.packages("package.json", "{깨짐") == set()


def test_what_is_taken_is_names_only():
    secret = "아주 긴 설명 글 " * 20
    got = read({"README.md": f"{secret}\nWe use a U-Net and [LROC archive](https://lroc.im-ldi.com/archive/).", "Dockerfile": "FROM python:3.12\n",
                "compose.yml": "image: postgres:16\nimage: python:3\n", "models/yolov8n.py": secret, ".github/workflows/ci.yml": secret})
    assert got == {"name:2:U-Net": "README.md", "name:2:YOLO": "models/yolov8n.py", "name:8:Docker": "Dockerfile", "name:8:Docker Compose": "compose.yml",
                   "name:8:postgres": "compose.yml", "name:8:GitHub Actions": ".github/workflows/ci.yml",
                   "link:4:https://lroc.im-ldi.com/archive/": "README.md#LROC archive"}


def test_names_need_two_projects_and_links_need_one():
    seen = {A: {"name:2:U-Net": "README.md", "name:2:YOLO": "a.py", "link:4:https://a.gov/x/": "README.md#자료"}, B: {"name:2:U-Net": "u.py"}, C: {}}
    got = {e["name"]: e for e in inside_use.ranked(seen, {A: 2, B: 2, C: 2})}
    assert set(got) == {"U-Net", "자료"}
    assert got["U-Net"]["kind"] == "shared" and got["U-Net"]["reason"] == "비슷한 공개 프로젝트 3곳 가운데 2곳이 씀"
    assert got["자료"]["kind"] == "collect" and "3곳 가운데 1곳이 씀: a/x" in got["자료"]["line"]
    assert "U-Net" not in {e["name"] for e in inside_use.ranked(seen, {A: 1, B: 1, C: 4})}  # 목적과 먼 곳들만 쓰면 규칙으로 고르지 않는다


def test_a_link_not_confirmed_is_kept_apart_and_never_dropped():
    """데이터의 자리를 차지하지 않고, 수가 많아도 다 올린다(결정 108). 다른 곳에서 자료로 확인됐으면 그쪽만."""
    sure = {f"link:4:https://a{n}.gov/data/": f"README.md#자료{n}" for n in range(inside_use.MOST[4])}
    loose = {f"aside:4:https://b{n}.net/data/": f"README.md#글{n}" for n in range(9)}
    got = inside_use.ranked({A: {**sure, **loose, "aside:4:https://c.gov/data/": "README.md#확인된 것"}, B: {"aside:4:https://a0.gov/data/": "README.md#자료0", **loose}}, {A: 1, B: 1})
    apart = [e for e in got if e.get("aside")]
    assert {e["name"] for e in got if not e.get("aside")} == {f"자료{n}" for n in range(inside_use.MOST[4])}
    assert {e["name"] for e in apart} == {f"글{n}" for n in range(9)} | {"확인된 것"}
    assert all(e["kind"] == "collect" and e["slot_id"] == 4 and "씀" not in e["line"] for e in apart)
    assert "2곳 가운데 2곳의 설명서에 적힘: a/x" in next(e["line"] for e in apart if e["name"] == "글0")


def test_a_bare_address_does_not_push_out_a_named_one():
    bare = {f"link:4:https://a{n}.gov/data/": f"README.md#a{n}.gov/data" for n in range(9)} | {inside.DEEP: ""}
    got = [e["name"] for e in inside_use.ranked({A: bare, B: {**bare, "link:4:https://z.gov/archive/": "README.md#달 자료"}}, {A: 1, B: 1})]
    assert got[0] == "달 자료" and len(got) == inside_use.MOST[4]


def test_the_order_of_the_written_reading_is_left_alone():
    """적힌 것만 읽었으면(inside:1) 차례는 예전 그대로: 많이 쓰인 것이 먼저."""
    a = {inside.MARK: "", "link:4:https://a.gov/data/": "README.md#a.gov/data/"}
    got = [e["name"] for e in inside_use.ranked({A: a, B: {**a, "link:4:https://z.gov/archive/": "README.md#달 자료"}}, {A: 1, B: 1})]
    assert got == ["a.gov/data/", "달 자료"]


def test_everyday_web_parts_are_not_raised():
    npm = {f"npm:{n}": "package.json" for n in ("three", "react", "vite", "@types/three")}
    assert [e["name"] for e in inside_use.ranked({A: npm, B: npm}, {A: 1, B: 1})] == ["three"]


def test_three_finished_topics():
    """전에 끝낸 주제 셋을 적어 둔 답으로. 검색어로는 안 나온 것이 나오고, 범용 층은 라이브러리의 앞을 차지하지 않는다."""
    sys.path.insert(0, str(SERVICE / "scripts"))
    import similar_table
    topics = json.loads((SERVICE / "backend/tests/fixtures/sources/similar_three.json").read_text(encoding="utf-8"))
    got = {want: similar_table.compare(want, t) for want, t in topics.items()}
    names = {want: [n for _, n, _ in after] for want, (_, after) in got.items()}
    moon, sun, voyager = names.values()
    assert {"YOLO", "opencv-python", "THEMIS"} <= set(moon) and {"sunpy", "scikit-learn", "Random Forest"} <= set(sun) and "NASA JPL Horizons System" in voyager
    assert sun.index("sunpy") < sun.index("numpy")
    assert all(set(before) <= set(names[want]) for want, (before, _) in got.items())  # 전에 나오던 것은 그대로 나온다


def test_slots_that_were_often_wrong_are_not_raised_from_the_source():
    """데이터, 모델, 개념은 소스에서 꺼낸 것의 맞는 비율이 70%에 못 미쳤다. 설명서에 적힌 것은 그대로 올린다(이슈 #432)."""
    deep = {inside.DEEP: "", "name:4:MNIST": "src/a.py", "link:4:https://a.gov/data/": "src/a.py#a.gov/data", "link:6:https://huggingface.co/a/b": "src/a.py#a/b", "name:12:과적합": "src/a.py",
            "name:9:F1 score": "src/a.py", "link:4:https://b.gov/data/": "README.md#달 자료"}
    assert {e["name"] for e in inside_use.ranked({A: deep, B: deep}, {A: 1, B: 1})} == {"F1 score", "달 자료"}


def test_a_name_from_one_project_is_not_raised_for_now():
    """한 곳 허용은 50개를 채워 다시 잴 때까지 끔. 소스 안까지 읽었고 가장 맞는 곳이어도 두 곳 넘게 써야 한다."""
    seen = {A: {inside.DEEP: "", "name:2:RANSAC": "src/a.py", "name:9:F1 score": "src/a.py"}, B: {inside.DEEP: "", "name:2:LSTM": "src/b.py"}, C: {inside.DEEP: "", "name:2:LSTM": "src/c.py"}}
    assert [e["name"] for e in inside_use.ranked(seen, {A: 4, B: 3, C: 3})] == ["LSTM"]


def test_when_allowed_one_project_is_enough_only_where_the_source_was_read(monkeypatch):
    monkeypatch.setattr(inside_use, "ONE_IS_ENOUGH", frozenset((inside.METHODS,)))
    one = {"name:2:RANSAC": "src/a.py", "name:9:F1 score": "src/a.py"}
    names = lambda seen, near: [e["name"] for e in inside_use.ranked(seen, near)]  # noqa: E731
    assert names({A: {inside.DEEP: "", **one}, B: {inside.DEEP: ""}}, {A: 4, B: 1}) == ["RANSAC"]
    assert names({A: {inside.DEEP: "", **one}, B: {inside.DEEP: ""}}, {A: 1, B: 4}) == []  # 목적과 먼 한 곳
    assert names({A: {inside.MARK: "", **one}, B: {inside.MARK: ""}}, {A: 4, B: 1}) == []


def test_a_name_from_one_project_does_not_push_out_a_paper(monkeypatch):
    monkeypatch.setattr(inside_use, "ONE_IS_ENOUGH", frozenset((inside.METHODS,)))
    papers = {f"link:2:https://arxiv.org/abs/2401.0000{n}": f"README.md#arxiv.org/abs/2401.0000{n}" for n in range(4)}
    methods = {f"name:2:방법{n}": "src/a.py" for n in range(9)}
    got = [e["name"] for e in inside_use.ranked({A: {inside.DEEP: "", **papers, **methods}, B: {inside.DEEP: ""}}, {A: 4, B: 1})]
    assert len(got) == inside_use.MOST[2] and sum(n.startswith("arxiv") for n in got) == 4
