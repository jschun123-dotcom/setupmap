"""누구나 받는 설치 파일(결정 075)에 정한 것만 들어가는지. 짓는 일은 uv 가 필요해 service/tests/deploy/test_install_build.py 가 본다."""
import ast
import fnmatch
import importlib.util
import io
import json
import re
import tomllib
import zipfile
from pathlib import Path

import pytest

from fogmap import tools_server

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("install_files", ROOT / "service/scripts/install_files.py")
made = importlib.util.module_from_spec(spec)
spec.loader.exec_module(made)
SIDE = ROOT / "plugin-map"
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_new_engine_file_does_not_slip_in():
    """fogmap/ 에 파일을 더하면 여기서 멈춘다. 받는 파일에 넣을지(install_files.WHEEL) 뺄지(pyproject 의 wheel-exclude) 고른다."""
    out = PROJECT["tool"]["uv"]["build-backend"]["wheel-exclude"]
    files = {p.relative_to(ROOT).as_posix() for p in (ROOT / "fogmap").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    assert {f for f in files if not any(fnmatch.fnmatch(f, x) for x in out)} == made.WHEEL


def test_nothing_the_tools_need_is_left_out():
    """함수 안에서 늦게 부르는 것까지. 빠지면 그 도구를 처음 쓰는 순간에야 죽는다."""
    for name in made.WHEEL:
        package = name.split("/")[:-1]
        for node in ast.walk(ast.parse((ROOT / name).read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.ImportFrom) and node.level):
                continue
            base = package[:len(package) - node.level + 1] + (node.module.split(".") if node.module else [])
            for one in [base] if node.module else [base + [a.name] for a in node.names]:
                assert {"/".join(one) + ".py", "/".join(one) + "/__init__.py"} & made.WHEEL, f"{name} 이 부르는 {'.'.join(one)}"


def test_nothing_in_the_files_looks_like_a_leak():
    """설명의 예시 글도 걸린다(사람의 이메일이나 열쇠 꼴). 걸리면 설치 파일이 지어지지 않는다."""
    made.look(made.WHEEL, made.WHEEL, lambda name: (ROOT / name).read_bytes())


def test_version_is_written_once():
    assert PROJECT["project"]["version"] == tools_server.VERSION


def test_refuses_what_must_not_leave():
    good = {"a.py": b"x = 1\n"}
    made.look(good, {"a.py"}, good.__getitem__)
    for names in ({"a.py", "eval/labels.jsonl"}, set()):
        with pytest.raises(made.Refused):
            made.look(names, {"a.py"}, lambda _: b"")
    key = "sk-" + "Ab1" * 10
    for text in (r"C:\Users\someone\x", "/home/someone/x", "a.b@example.com", key, "ghp_" + "a1" * 18,
                 json.dumps({"seq": 1, "run": "r", "step": "read"}), json.dumps({"step": "read", "run": "r"})):
        with pytest.raises(made.Refused) as e:
            made.look(["a.py"], {"a.py"}, lambda _: text.encode())
        assert text not in str(e.value)  # 찾은 값을 기록에 찍지 않는다


def test_side_map_goes_in_as_it_is():
    """지도판은 스킬, 도구와 한 묶음이다. 고치지 않고 그대로 담아야 plugin-map 의 시험이 담긴 것에도 맞다."""
    data = made.pack_plugin(ROOT / "plugin", SIDE, "x.whl", b"wheel", "9.9.9")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert set(z.namelist()) == made.PLUGIN | made.SIDE_MAP | {"x.whl"}
        assert all(z.read(n) == (SIDE / n).read_bytes() for n in made.SIDE_MAP)
        assert z.read("skills/research/SKILL.md") == (ROOT / "plugin/skills/research/SKILL.md").read_bytes()
        about = json.loads(z.read(".claude-plugin/plugin.json"))
        module, = json.loads(z.read("hooks/hooks.json"))["modules"]
        assert (about["name"], about["version"]) == ("setupmap", "9.9.9")
        assert {about["types"].removeprefix("./"), f"hooks/{module.removeprefix('./')}"} <= set(z.namelist())


def test_side_map_keeps_its_values_under_the_plugin_name():
    """다른 이름으로 적으면 Claude Code 가 값을 적지 못하게 막아 판이 비어 보인다."""
    name = json.loads((ROOT / "plugin/.claude-plugin/plugin.json").read_text(encoding="utf-8"))["name"]
    assert json.loads((SIDE / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["name"] == name
    code = (SIDE / "hooks/register.tsx").read_text(encoding="utf-8")
    used = re.findall(r"= atom\(\{ plugin: '([^']+)'", code)
    declared = re.findall(r"^    '([^']+)': \{", (SIDE / "types/index.d.ts").read_text(encoding="utf-8"), re.M)
    assert len(used) == code.count("= atom(") and set(used) == set(declared) == {name}


def test_nothing_the_side_map_needs_is_left_out():
    """판에 파일을 더하고 SIDE_MAP 에 적지 않으면 여기서 멈춘다."""
    files = {p.relative_to(SIDE).as_posix() for folder in ("hooks", "types") for p in (SIDE / folder).rglob("*") if p.is_file()}
    assert {f for f in files if ".test." not in f} == made.SIDE_MAP


def test_side_map_with_a_leak_is_refused(tmp_path):
    for name in made.SIDE_MAP | {".claude-plugin/plugin.json"}:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes((SIDE / name).read_bytes())
    (tmp_path / "hooks/map.ts").write_text("// a.b@example.com", encoding="utf-8")
    with pytest.raises(made.Refused):
        made.pack_plugin(ROOT / "plugin", tmp_path, "x.whl", b"", "1")
