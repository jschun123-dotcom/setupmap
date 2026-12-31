"""셋업 묶음의 requirements.txt 와 .python-version (형식 8, 이슈 #690): 딸려 오는 것까지의 판, 풀지 못했을 때의 첫 줄, 검사, 옛 형식."""
import json
import re

import pytest
from test_toolbox import CODE, EXAMPLE, PACK, box, record, walk

from fogmap import bundle, resolve
from fogmap.check import load
from fogmap.toolbox import ToolError

SOLVED = "Recipe_Tool==1.2.0\nnumpy==2.4.1\nattrs==26.1.0\n"


def solved(lines, python, seconds):
    return 0, SOLVED, ""


def made(tmp_path, monkeypatch, uv=solved, python=("3.12", "python"), **more):
    """(셋업 폴더, 그 셋업의 정의, 만들 때 준 것들). 정의는 폴더에 남지 않아 만드는 자리에서 받아 둔다."""
    kept = {}
    real = bundle.make_files

    def keep(defn, rows, name="", base=None, **k):
        files, warnings = real(defn, rows, name, base=base, **k)
        kept.update(defn=json.loads(json.dumps(defn)), rows=rows, files=files)
        return files, warnings
    monkeypatch.setattr(bundle, "make_files", keep)
    b = walk(box(tmp_path, uv=uv))
    b.python = lambda *a: python
    b.setup([{**PACK, **more}], example=EXAMPLE)
    monkeypatch.setattr(bundle, "make_files", real)
    return tmp_path / "fogmap-setup", kept["defn"], kept["rows"]


def checked(folder, defn, rows, tmp_path):
    base = tmp_path / "base"
    (base / "example").mkdir(parents=True, exist_ok=True)
    (base / "example/example.py").write_text(CODE.rstrip() + "\n", encoding="utf-8", newline="\n")
    return bundle.check_folder(str(folder), defn, rows, "record.jsonl", base=str(base))[0]


def pins(text):
    return [x for x in text.splitlines() if x and not x.startswith("#")]


def test_everything_that_comes_along_is_pinned_and_told_apart(tmp_path, monkeypatch):
    out, defn, rows = made(tmp_path, monkeypatch)
    text = (out / "requirements.txt").read_text(encoding="utf-8")
    assert pins(text) == ["recipe-tool==1.2.0", "attrs==26.1.0", "numpy==2.4.1"]      # 고른 것은 한 번만. 이름의 꼴이 달라도 같은 것
    assert text.index("# 고른 것\n") < text.index("recipe-tool") < text.index("# 딸려 온 것") < text.index("attrs")
    assert text.startswith("# 딸려 오는 것까지 판을 고정함(파이썬 3.12에서 uv로 풀어 본 결과")
    assert (out / ".python-version").read_text(encoding="utf-8") == "3.12\n"
    assert checked(out, defn, rows, tmp_path) == []


@pytest.mark.parametrize("uv", [lambda *a: None, lambda *a: (2, "", "connect error")])
def test_when_it_could_not_be_solved_the_first_line_says_so(tmp_path, monkeypatch, uv):
    out, defn, rows = made(tmp_path, monkeypatch, uv)
    text = (out / "requirements.txt").read_text(encoding="utf-8")
    assert pins(text) == ["recipe-tool==1.2.0"] and text.splitlines()[0].startswith("# 고른 것만 판을 고정함. 딸려 오는 것은 풀어 보지 못해")
    assert "딸려 온 것" not in text and checked(out, defn, rows, tmp_path) == []


def test_an_old_pip_on_a_korean_windows_can_read_it(tmp_path, monkeypatch):
    """pip 23.2.1과 24.0은 첫 두 줄에 부호가 적혀 있지 않으면 그 PC의 부호(cp949)로 읽다가 UnicodeDecodeError로 멈춘다(이 PC에서 확인)."""
    for n, uv in enumerate((solved, lambda *a: None)):
        out, _, _ = made(tmp_path / str(n), monkeypatch, uv)
        assert any(re.search(rb"^#.*coding[:=]\s*utf-8", line) for line in (out / "requirements.txt").read_bytes().split(b"\n")[:2])


def test_an_unknown_or_unfit_python_is_not_written_down(tmp_path, monkeypatch):
    out, _, _ = made(tmp_path, monkeypatch, python=(None, None))      # 도구가 도는 판으로 본 것이라 사용자의 판이 아니다
    assert not (out / ".python-version").exists() and "파이썬 " not in (out / "requirements.txt").read_text(encoding="utf-8").splitlines()[0]


def test_a_python_without_a_wheel_is_not_frozen(tmp_path, monkeypatch):
    def uv(lines, python, seconds):
        return (0, SOLVED, "") if python == "3.13" else (1, "", "Wheels are required for `recipe-tool` because building source distributions is disabled")
    out, _, _ = made(tmp_path, monkeypatch, uv, python=("3.14", "python"))
    assert (out / ".python-version").read_text(encoding="utf-8") == "3.13\n"      # 안 되는 3.14 가 아니라 권한 판. uv venv 도 이것을 읽는다
    assert "py -3.13 -m venv .venv\n" in (out / "GUIDE.md").read_text(encoding="utf-8") and "파이썬 3.13 기준으로는 모두 풀림" in (out / "GUIDE.md").read_text(encoding="utf-8")


def test_the_guide_and_the_agent_file_install_from_the_file(tmp_path, monkeypatch):
    out, _, _ = made(tmp_path, monkeypatch)
    guide, agents = ((out / n).read_text(encoding="utf-8") for n in ("GUIDE.md", "AGENTS.md"))
    assert "uv venv\nuv pip install -r requirements.txt\n" in guide
    assert "```\npy -3.12 -m venv .venv\n.venv\\Scripts\\python --version\n.venv\\Scripts\\python -m pip install -r requirements.txt\n```" in guide
    assert not re.search(r"pip install (?!-r requirements\.txt)", guide + agents) and "pip install -r requirements.txt" in agents


GLOBE, THREE = ({"name": n, "kind": "tool", "form": "app", "source": {"url": f"https://www.npmjs.com/package/{n}", "grade": "official"}, "use": "화면에 씀",
                 "package": {"registry": "npm", "name": n, "version": v, "origin": {"url": f"https://www.npmjs.com/package/{n}", "seen": "2026-12-30"}}}
                for n, v in (("globe.gl", "2.45.0"), ("three", "0.182.0")))
HEAD = {"format": 8, "bundle": "b", "version": 1, "project": "p", "run": "r", "record_file": "record.jsonl"}


def install_part(guide):
    return guide.split("## 까는 법")[1].split("컨테이너 없이 쓰는 것:")[0]


@pytest.mark.parametrize("mixed", [False, True])
def test_npm_packages_can_be_installed_from_the_guide(tmp_path, monkeypatch, mixed):
    """PR #710 검토 1: npm만 고른 셋업도, 파이썬과 함께 고른 셋업도 안내대로 깔 수 있다. 여럿은 한 줄로"""
    _, defn, rows = made(tmp_path, monkeypatch)
    from fogmap.count import count_events
    python = [{**{k: v for k, v in c.items() if k != "pick"}} for c in defn["components"]]
    comps = [{"component_no": n, **c} for n, c in enumerate([*(python if mixed else []), GLOBE, THREE], 1)]
    guide = install_part(bundle.guide_text(HEAD, comps, [{"run": "r", "record_file": "record.jsonl", "count": count_events(rows, True, None)}], []))
    assert "```\nnpm install globe.gl@2.45.0 three@0.182.0\n```" in guide and "Node.js" in guide
    assert ("pip install -r requirements.txt" in guide) is mixed and ("requirements.txt" in bundle.python_files(HEAD, comps)) is mixed


def test_a_python_only_setup_does_not_talk_about_npm(tmp_path, monkeypatch):
    out, _, _ = made(tmp_path, monkeypatch)
    assert "npm" not in install_part((out / "GUIDE.md").read_text(encoding="utf-8"))


@pytest.mark.parametrize("here, solved_for", [("3.14", "3.12"), ("3.12", "3.12")])
def test_the_virtual_environment_uses_the_python_that_was_solved(tmp_path, monkeypatch, here, solved_for):
    """PR #710 검토 2: 판을 고정한 목록은 그 판에서 푼 것이다. 이 PC 의 python 이 다른 판이면 pip 이 멈출 수 있어, 그 판으로 만들고 깔기 전에 판을 본다"""
    (tmp_path / "fogmap-runs").mkdir()
    (tmp_path / "fogmap-runs/my-tools.json").write_text(json.dumps({"found": {"python": solved_for, "tools": {}}}), encoding="utf-8")
    monkeypatch.setattr("fogmap.toolbox.Toolbox._fit", lambda *a: [])
    monkeypatch.setattr("fogmap.toolbox.Toolbox._mine_line", lambda *a: "")
    out, defn, _ = made(tmp_path, monkeypatch, python=(here, "python"))
    guide, agents = ((out / n).read_text(encoding="utf-8") for n in ("GUIDE.md", "AGENTS.md"))
    assert defn["python_version"] == solved_for and (out / ".python-version").read_text(encoding="utf-8") == solved_for + "\n"
    for said in (guide, agents):
        lines = [x for x in said.splitlines() if x.startswith(("py ", ".venv\\Scripts\\python "))][:3]
        assert lines == [f"py -{solved_for} -m venv .venv", ".venv\\Scripts\\python --version", ".venv\\Scripts\\python -m pip install -r requirements.txt"]
        assert "\npython -m venv .venv\n" not in said
    assert f"`python{solved_for} -m venv .venv`" in guide and "다르면 셋째 줄로 가지 않음" in guide and ("위에서 본 판과 다름" in guide) is (here != solved_for)


def test_when_the_python_is_unknown_the_solved_one_is_said(tmp_path, monkeypatch):
    out, defn, _ = made(tmp_path, monkeypatch, python=(None, None))
    guide = (out / "GUIDE.md").read_text(encoding="utf-8")
    assert "\npython -m venv .venv\n" in guide and f"풀어 본 판은 파이썬 {defn['container_python']}." in guide


def test_an_empty_compose_file_says_why(tmp_path, monkeypatch):
    """형식 8의 모양. 형식 9부터는 라이브러리의 이미지를 짓는 서비스가 있어 비지 않는다(test_dockerfile.py)"""
    _, defn, _ = made(tmp_path, monkeypatch)
    text = bundle.compose_text(HEAD, defn["components"])
    assert "# 띄울 컨테이너가 없어 비어 있음. 라이브러리는 requirements.txt\nservices: {}\n" in text and bundle.parse_compose(text) == {"services": {}}


def test_a_compose_file_with_a_container_does_not_say_it_is_empty(tmp_path, monkeypatch):
    part = {"name": "Postgres", "why": "기록을 남김", "run": {"service": "db", "image": "postgres:18", "origin_url": "https://hub.docker.com/_/postgres"}}
    out, _, _ = made(tmp_path, monkeypatch, parts=[part])
    assert "비어 있음" not in (out / "docker-compose.yml").read_text(encoding="utf-8") and (out / "requirements.txt").exists()


@pytest.mark.parametrize("change", [lambda t: t.replace("numpy==2.4.1", "numpy==1.0.0"), lambda t: t + "evil==1.0\n", None])
def test_a_changed_or_missing_file_is_caught(tmp_path, monkeypatch, change):
    out, defn, rows = made(tmp_path, monkeypatch)
    file = out / "requirements.txt"
    if change:
        file.write_text(change(file.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    else:
        file.unlink()
    assert any("requirements.txt" in p for p in checked(out, defn, rows, tmp_path))


@pytest.mark.parametrize("bad, said", [
    ({"locked": [{"name": "numpy", "version": "2.4.1"}]}, "고른 꾸러미 recipe-tool 1.2.0"),
    ({"locked": [{"name": "recipe-tool", "version": "1.1.0"}]}, "고른 꾸러미 recipe-tool 1.2.0"),
    ({"locked": [{"name": "recipe-tool", "version": "1.2.0"}, {"name": "x", "version": "1 --index-url http://a"}]}, "정확한 판"),
    ({"locked": [{"name": "recipe-tool", "version": "1.2.0"}, {"name": "a-b", "version": "1"}, {"name": "a_b", "version": "2"}]}, "겹침"),
    ({"locked": []}, "하나 이상"), ({"python_version": "3.12; rm"}, "python_version"), ({"python_version": 3.12}, "python_version")])
def test_a_definition_cannot_carry_other_versions_or_options(tmp_path, monkeypatch, bad, said):
    _, defn, rows = made(tmp_path, monkeypatch)
    checked(tmp_path / "fogmap-setup", defn, rows, tmp_path)
    problems = bundle.check_definition({**defn, **bad}, rows, base=str(tmp_path / "base"))[0]
    assert any(said in p for p in problems)


def test_the_older_format_is_made_and_read_as_before(tmp_path, monkeypatch):
    _, defn, rows = made(tmp_path, monkeypatch)
    checked(tmp_path / "fogmap-setup", defn, rows, tmp_path)
    old = {k: v for k, v in defn.items() if k not in ("locked", "python_version", "everywhere", "container_python")} | {"format": 7}
    files, _ = bundle.make_files(old, rows, "record.jsonl", base=str(tmp_path / "base"))
    assert not {"requirements.txt", ".python-version"} & set(files) and "비어 있음" not in files["docker-compose.yml"]
    assert "python -m pip install recipe-tool==1.2.0" in files["GUIDE.md"] and "`pip install recipe-tool==1.2.0`" in files["GUIDE.md"]
    folder = tmp_path / "old"
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8", newline="\n")
    assert checked(folder, old, rows, tmp_path) == []
    assert any("8 정의에서만" in p for p in bundle.check_definition(old | {"locked": defn["locked"]}, rows, base=str(tmp_path / "base"))[0])


def test_a_clash_still_stops_the_setup(tmp_path):
    b = walk(box(tmp_path, uv=lambda *a: (1, "", resolve.NO_ANSWER)))
    with pytest.raises(ToolError):
        b.setup([PACK], example=EXAMPLE)
    assert not (tmp_path / "fogmap-setup").exists() and load(record(tmp_path))
