"""엔진은 정해진 파일만 연다 (FR-121, 결정 056)."""
import json

import pytest

from fogmap_web.integrations import engine_home, engine_runner

LABEL = "sd@repo"


def test_engine_cannot_open_the_token_or_anything_else(tmp_path):
    token = tmp_path / "serviceaccount" / "token"
    token.parent.mkdir()
    token.write_text("비밀 토큰", encoding="utf-8")
    for path in (str(token), "/var/run/secrets/kubernetes.io/serviceaccount/token", str(tmp_path / ".." / tmp_path.name / "serviceaccount" / "token")):
        with pytest.raises(engine_runner.EngineFailed) as e:
            engine_runner.ask(LABEL, "open", path=path)
        assert "PermissionError" in str(e.value) and "비밀 토큰" not in str(e.value)
    inside = engine_home.folder(LABEL) / "fogmap" / "record.py"
    assert "STEPS" in engine_runner.ask(LABEL, "open", path=str(inside))


def test_link_out_of_the_allowed_folder_is_followed_and_refused(tmp_path):
    home = tmp_path / "engine"
    (home / "fogmap").mkdir(parents=True)
    (tmp_path / "token").write_text("비밀", encoding="utf-8")
    try:
        (home / "fogmap" / "link").symlink_to(tmp_path / "token")
    except OSError:
        pytest.skip("이 컴퓨터에서는 링크를 만들 수 없음")
    with pytest.raises(engine_runner.EngineFailed, match="PermissionError"):
        _ask(home, {"op": "open", "path": str(home / "fogmap" / "link")})


@pytest.mark.parametrize("body", [
    "import socket; socket.create_connection(('127.0.0.1', 9))", "import subprocess, sys; subprocess.run([sys.executable, '-V'])",
    "import os; os.system('echo x')", "import ctypes; ctypes.CDLL(None)"])
def test_engine_cannot_reach_out(tmp_path, body):
    home = tmp_path / "engine"
    (home / "fogmap").mkdir(parents=True)
    (home / "fogmap" / "__init__.py").write_text("")
    (home / "fogmap" / "check.py").write_text(f"def check_events(rows):\n    {body}\n    return []\n")
    with pytest.raises(engine_runner.EngineFailed, match="PermissionError|AttributeError: kernel32"):  # 윈도의 ctypes 는 막힘을 이렇게 옮겨 적음
        _ask(home, {"op": "check", "events": []})


def test_engine_gets_no_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("FOGMAP_LLM_API_KEY", "비밀값")
    home = tmp_path / "engine"
    (home / "fogmap").mkdir(parents=True)
    (home / "fogmap" / "__init__.py").write_text("")
    (home / "fogmap" / "check.py").write_text(
        "import os\nclass P: pass\ndef check_events(rows):\n    p = P(); p.code = ','.join(sorted(os.environ)); p.where = p.message = ''\n    return [p]\n")
    assert "FOGMAP" not in json.dumps(_ask(home, {"op": "check", "events": []}))


def _ask(home, asked):
    with pytest.MonkeyPatch.context() as m:
        m.setattr(engine_home, "folder", lambda _: home)
        return engine_runner.ask(LABEL, **asked)


def test_broken_engine_and_missing_version(tmp_path, monkeypatch):
    with pytest.raises(engine_runner.EngineFailed):
        engine_runner.ask(LABEL, "없는 일")
    monkeypatch.setattr(engine_home, "HOME", tmp_path)
    for label in ("sd@abc", "sd@..", "sd@"):
        with pytest.raises(engine_home.NoEngineFiles):
            engine_home.folder(label)
