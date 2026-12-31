"""쓰던 도구 알아보기(결정 076)의 계약: 폴더 안의 도구 목록만 읽고, 맞다고 한 것만 남기고, 아무것도 내보내지 않는다."""
import json
import os
import re
import types
from pathlib import Path

import pytest
from test_toolbox import PACK, Web, walk

from fogmap import mytools
from fogmap.toolbox import Toolbox

ROOT = Path(__file__).resolve().parents[1]


def put(root, files):
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")


def venv(root, at=".venv", version="3.12.4", **packages):
    put(root, {f"{at}/pyvenv.cfg": f"home = /usr/bin\nversion = {version}\n"})
    for name, v in packages.items():
        put(root, {f"{at}/Lib/site-packages/{name}-{v}.dist-info/METADATA": ""})


def look(root, **env):
    return mytools.look(str(root), env, gpu=lambda _: ["시험 카드"])


def box(tmp_path, web=None):
    return Toolbox(env={"CLAUDE_PROJECT_DIR": str(tmp_path), "FOGMAP_AGENT_TOKEN": "t0k", "FOGMAP_SERVER": "https://s.test"}, web=web or Web(), by="ai:시험", gpu=lambda _: [], uv=lambda *a: None,
                   pdf=lambda *a: "시험이라 만들지 않음")


def test_reads_tools_versions_python_and_graphics(tmp_path):
    put(tmp_path, {"pyproject.toml": '[project]\nrequires-python = ">=3.11"\ndependencies = ["fastapi>=0.1", "scikit_image", "lib @ git+https://key@github.com/a/b"]',
                   "web/package.json": '{"dependencies": {"three": "1"}, "devDependencies": {"typescript": "5"}}', "requirements-dev.txt": "-r x.txt\npytest"})
    venv(tmp_path, fastapi="0.115.0", scikit_image="0.25.0", 딸린것="1.0")
    got = look(tmp_path)
    assert got["languages"] == ["Python", "TypeScript"] and got["python"] == "3.12.4" and got["graphics"] == ["시험 카드"]
    assert got["frameworks"] == ["FastAPI", "three.js"]
    assert got["tools"] == {"fastapi": "0.115.0", "scikit_image": "0.25.0", "pytest": None, "three": None}
    text = mytools.told(got)
    assert "fastapi 0.115.0" in text and "key" not in text and "딸린것" not in text


@pytest.mark.parametrize("name, text, tools, python", [
    ("environment.yml", "name: x\ndependencies:\n  - python=3.11\n  - conda-forge::gdal=3\n  - pip:\n      - astropy>=6\nprefix: /home/me", ["gdal", "astropy"], "3.11"),
    ("Pipfile", '[packages]\nnumpy = "*"\n[requires]\npython_version = "3.10"', ["numpy"], "3.10"),
    ("setup.cfg", "[options]\npython_requires = >=3.9\ninstall_requires =\n  rasterio\n  numpy>1\n", ["rasterio", "numpy"], "3.9"),
    ("uv.lock", 'requires-python = ">=3.13"\n[[package]]\nname = "me"\nsource = { editable = "." }\ndependencies = [{ name = "sgp4" }]\n[[package]]\nname = "x"\nsource = { registry = "y" }\ndependencies = [{ name = "no" }]', ["sgp4"], "3.13"),
    ("pyproject.toml", '[tool.poetry.dependencies]\npython = "^3.12"\nskyfield = "*"', ["skyfield"], "3.12")])
def test_each_kind_of_list(tmp_path, name, text, tools, python):
    put(tmp_path, {name: text})
    got = look(tmp_path)
    assert (list(got["tools"]), got["python"], got["languages"]) == (tools, python, ["Python"])


def test_never_opens_other_files_or_other_peoples_folders(tmp_path, monkeypatch):
    mine = tmp_path / "mine"
    put(mine, {"requirements.txt": "numpy", ".env": "KEY=1", "secrets.json": "{}", "node_modules/a/package.json": "{}", ".git/package.json": "{}", "a/b/c/d/package.json": "{}", "broken/package.json": "{"})
    opened, real = [], open
    monkeypatch.setattr("builtins.open", lambda p, *a, **k: (opened.append(Path(p).name), real(p, *a, **k))[1])
    got = look(mine)
    assert got["read"] == ["requirements.txt"] and got["broken"] == ["broken/package.json"]
    assert sorted(opened) == ["package.json", "requirements.txt"]


def test_stays_inside_the_folder(tmp_path):
    mine, other = tmp_path / "mine", tmp_path / "other"
    put(mine, {"requirements.txt": "numpy"})
    put(other, {"requirements.txt": "hidden"})
    venv(other, "env", numpy="9.9")
    try:
        os.symlink(other, mine / "link", target_is_directory=True)
        os.symlink(other / "env", mine / ".venv", target_is_directory=True)
    except OSError:
        pass  # 윈도에서 권한이 없으면 링크 없이 나머지만 본다
    got = look(mine, VIRTUAL_ENV=str(other / "env"))
    assert got["tools"] == {"numpy": None} and got["envs"] == [] and got["outside_env"] is True
    assert "밖에 있어 열지 않음" in mytools.told(got)
    assert mytools.inside(str(mine), str(tmp_path / "mine2")) is False


def test_does_not_run_a_program_from_the_folder(tmp_path):
    ran = []

    def run(cmd, **_):
        ran.append(cmd[0])
        return types.SimpleNamespace(returncode=0, stdout="RTX 시험\n")

    planted, real = str(tmp_path / "nvidia-smi.exe"), os.path.abspath(os.sep + "driver/nvidia-smi")
    for where, want in ((planted, []), ("nvidia-smi", []), (real, ["RTX 시험"])):
        ran.clear()
        got = mytools.graphics(str(tmp_path), which=lambda c, w=where: w if c == "nvidia-smi" else None, run=run)
        if got != ["Apple 칩에 든 그래픽"]:
            assert got == want and ran == ([real] if want else [])


def programs(at, *names):
    """실행 권한이 있는 빈 파일(윈도에서는 .exe)."""
    for name in names:
        put(at, {name + (".exe" if os.name == "nt" else ""): ""})
        os.chmod(at / (name + (".exe" if os.name == "nt" else "")), 0o755)


def test_reads_the_python_that_the_guide_will_call(tmp_path, monkeypatch):
    """도구의 가상환경은 건너뛰고, 작업 폴더 안의 것은 돌리지 않고 판 글만 읽는다."""
    end = ".exe" if os.name == "nt" else ""
    mine, tool, pc = tmp_path / "mine", tmp_path / "tool", tmp_path / "pc"
    put(mine, {"env/pyvenv.cfg": "version = 3.11.2\n"})
    for at in (mine / "env/Scripts", mine / "planted", tool / "Scripts", pc):
        programs(at, "python")
    programs(tmp_path / "only3", "python3")
    monkeypatch.setattr(mytools.sys, "prefix", str(tool))
    monkeypatch.setattr(mytools.sys, "base_prefix", str(tmp_path / "base"))
    ran = []

    def here(*places, out="Python 3.14.10\n", code=0, **more):
        ran.clear()
        return mytools.python_here(str(mine), {"PATH": os.pathsep.join(map(str, places)), "UV": "uv", **more},
                                   lambda cmd, **_: ran.append(cmd) or types.SimpleNamespace(returncode=code, stdout=out))

    nothing = (None, None)
    assert here(tool / "Scripts", pc) == ("3.14", "python") and ran == [[str(pc / f"python{end}"), "--version"]]
    assert here(mine / "env/Scripts", pc) == ("3.11", "python") and ran == []
    assert here(mine / "planted", pc) == nothing and ran == []
    assert here(".", tool / "Scripts") == nothing and here() == nothing and ran == []
    assert here(pc, out="", code=9009) == nothing
    assert here(tmp_path / "only3") == ("3.14", "python3") and here(tmp_path / "only3", pc) == ("3.14", "python")


@pytest.mark.parametrize("env, want", [
    ({"UV": "uv"}, "3.14"),                                  # uvx: 도구 환경이라 건너뜀
    ({"UV": "uv", "VIRTUAL_ENV": "other"}, "3.14"),          # 가상환경을 켜고 uvx: VIRTUAL_ENV 는 사용자의 것
    ({"VIRTUAL_ENV": "own"}, "3.12"),                        # 켠 가상환경 안에서 이 도구를 바로 돌림
    ({"UV": "uv", "VIRTUAL_ENV": "own"}, "3.12"),            # 켠 가상환경에서 uv run
    ({}, "3.12")])                                           # 켜는 명령 없이 PATH 에만 넣음
def test_an_environment_the_user_turned_on_is_not_skipped(tmp_path, monkeypatch, env, want):
    """이 도구가 도는 가상환경은 3.12, 시스템은 3.14."""
    own, pc = tmp_path / "own/bin", tmp_path / "pc"
    programs(own, "python")
    programs(pc, "python")
    monkeypatch.setattr(mytools.sys, "prefix", str(tmp_path / "own"))
    monkeypatch.setattr(mytools.sys, "base_prefix", str(tmp_path / "base"))
    env = {k: str(tmp_path / v) if k == "VIRTUAL_ENV" else v for k, v in env.items()} | {"PATH": f"{own}{os.pathsep}{pc}"}
    said = {str(own): "Python 3.12.4", str(pc): "Python 3.14.10"}
    got = mytools.python_here(str(tmp_path / "mine"), env, lambda cmd, **_: types.SimpleNamespace(returncode=0, stdout=said[os.path.dirname(cmd[0])]))
    assert got == (want, "python")


@pytest.mark.skipif(os.name == "nt", reason="윈도에는 실행 권한이 없음. macOS 와 Linux 에서만 봄")
def test_a_python_that_cannot_run_does_not_hide_the_next_one(tmp_path):
    """PATH 앞쪽에 실행 권한이 없는 python 이나 끊긴 링크가 있으면 셸처럼 지나쳐 뒤의 것을 찾는다."""
    front, broken, pc = tmp_path / "front", tmp_path / "broken", tmp_path / "pc"
    programs(front, "python", "python3")
    for name in ("python", "python3"):
        os.chmod(front / name, 0o644)
    broken.mkdir()
    os.symlink(tmp_path / "none", broken / "python")
    programs(pc, "python")
    ran = []

    def here(*places):
        ran.clear()
        return mytools.python_here(str(tmp_path / "mine"), {"PATH": os.pathsep.join(map(str, places))},
                                   lambda cmd, **_: ran.append(cmd[0]) or types.SimpleNamespace(returncode=0, stdout="Python 3.14.10"))

    assert here(front, broken, pc) == ("3.14", "python") and ran == [str(pc / "python")]
    assert here(front, broken) == (None, None) and ran == []


def test_shows_first_and_keeps_only_after_a_yes(tmp_path):
    put(tmp_path, {"requirements.txt": "numpy"})
    web = Web()
    b, kept = box(tmp_path, web), tmp_path / "fogmap-runs/my-tools.json"
    said = b.tools()
    code = re.search(r"approved 에 (\w{8})", said)[1]
    assert "numpy" in said and "안 적어도 조사된다" in said
    b.tools(approved=code)
    b.tools(approved="00000000", answer="맞아요")
    assert not kept.exists()
    b.tools(approved=code, answer="맞아요", fix="GPU 서버도 있어요")
    got = json.loads(kept.read_text(encoding="utf-8"))
    assert (got["answer"], got["fix"], got["found"]["tools"]) == ("맞아요", "GPU 서버도 있어요", {"numpy": None})
    assert (tmp_path / "fogmap-runs/.gitignore").read_text(encoding="utf-8") == "*\n" and web.seen == []
    put(tmp_path, {"requirements.txt": "numpy\nscipy"})  # 그 사이 바뀌었으면 다시 보인다
    assert "scipy" in b.tools(approved=code, answer="맞아요") and "scipy" not in kept.read_text(encoding="utf-8")


def test_kept_tools_guide_the_work_but_never_leave(tmp_path):
    put(tmp_path, {"requirements.txt": "recipe-tool"})
    venv(tmp_path, recipe_tool="1.0.0")
    web = Web(server=(201, {"path": "/m/1", "map_id": 1}))
    b = box(tmp_path, web)
    code = re.search(r"approved 에 (\w{8})", b.tools())[1]
    b.tools(approved=code, answer="네", fix="비밀 장비가 있어요")
    walk(b)
    assert "비밀 장비가 있어요" in b.next() and "사람이 맞다고 함" in b.next()
    said = b.setup([PACK], no_example="시험")
    assert "recipe-tool: 쓰던 가상환경에는 1.0.0, 셋업에는 1.2.0" in said
    share = re.search(r"approved 에 (\w{8})", b.share())[1]
    b.share(approved=share, answer="올려 주세요")
    assert len(web.to_server) == 1 and "비밀 장비" not in json.dumps(web.seen, ensure_ascii=False) and "가상환경" not in json.dumps(web.seen, ensure_ascii=False)
    made = "".join(p.read_text(encoding="utf-8", errors="replace") for p in (tmp_path / "fogmap-setup").rglob("*") if p.is_file())
    assert "비밀 장비" not in made


def test_works_without_it(tmp_path):
    b = box(tmp_path)
    assert "fogmap_tools" in b.start("가", "r") and "사람이 맞다고 함" not in b.next()
    (tmp_path / "fogmap-runs/my-tools.json").write_text("{깨짐", encoding="utf-8")
    assert "조사 이름: r" in b.next()


def test_same_names_as_the_web():
    """웹의 읽개(service)와 아는 파일과 프레임워크가 같다."""
    web = (ROOT / "service/backend/src/fogmap_web/integrations/sources/depfiles.py").read_text(encoding="utf-8")
    block = web[web.index("PYTHON = "):web.index("MAX_TEXT")]
    names = set(re.findall(r'"([\w-]+\.[\w.]+|Pipfile|Gemfile)"', block))
    assert names - set(mytools.NAMES) == set() and len(names) > 14
    frameworks = dict(re.findall(r'"([\w@/-]+)": "([^"]+)"', web[web.index("FRAMEWORKS = "):web.index("_NAME = ")]))
    assert frameworks == mytools.FRAMEWORKS
