"""설치 파일을 진짜로 짓고, 화면이 적어 주는 줄 그대로 주소에서 받아 도구를 부른다 (결정 075)."""
import functools
import hashlib
import http.server
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import threading
import zipfile

import pytest

REPO = pathlib.Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("install_files", REPO / "service/scripts/install_files.py")
made = importlib.util.module_from_spec(spec)
spec.loader.exec_module(made)

# 판마다 묶음 안의 (파일의 sha256, 이름)을 이름 차례로 이어 붙인 글의 sha256.
# 0.8.0 의 기준은 engines.txt 의 b9173cfb 를 저장소의 바이트(LF) 그대로 꺼내 그 커밋의 install_files.py 로 지은 묶음이다
# 0.9.0 의 기준은 가지 feat/593-skill-cells 에서 지은 묶음이다(이슈 #581, #593)
# 0.11.0 의 기준은 가지 feat/671-setupmap-name 에서 지은 묶음이다(이슈 #671). 0.10.0 과 다른 것은 .mcp.json 의 명령 이름, SKILL.md 의 사람이 치는 명령, 엔진의 판 번호뿐이다
# 0.11.1 의 기준은 가지 feat/690-zones-words 에서 지은 묶음이다(이슈 #690). 0.11.0 과 다른 것은 kinds.py 의 보이는 이름 둘(CLI 도구, 플러그인·MCP), 셋업 묶음의 requirements.txt, .python-version, Dockerfile, package.json 과 잠금 파일(형식 10, bundle.py, resolve.py, toolbox.py, slides.py, view.py), 판 번호다. 조사 지시는 그대로다
# 0.10.0 의 기준은 가지 feat/612-one-way-in 에서 지은 묶음이다(이슈 #607, #612를 한 판으로). 조사 지시가 바뀌어 비교를 재야 한다(결정 149, 155)
ENGINE = {"0.8.0": "a84377d8560b6eb667f96cbfa70db374dcf390f380b74b707399c1e375086b12",
          "0.9.0": "e258a0cfaf9f06d293ba61d4de3a0b2d0bbb1a76ac671a3bba98b89c82c48dc9",
          "0.10.0": "a3ccb6d74c0dd5abb6a48f8e953b17c5364c9a740ed3d45bdde72aae143417c5",
          "0.11.0": "5102a7d947912c33cdbb05d1878085dd994a5ea94204698fd89e88533977e0dd",
          "0.11.1": "5b2da74fde1d15374bfe7908ee219124a9c62519680eb82d58ae6a16258bb88d"}


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    return out, made.build(REPO, out / "install")


def test_files_are_what_install_json_says(site, tmp_path):
    out, info = site
    assert json.loads((out / "install/install.json").read_text(encoding="utf-8")) == info
    for what in ("wheel", "skill"):
        data = (out / "install" / info[what]["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == info[what]["sha256"] and len(data) == info[what]["bytes"]
        assert info[what]["path"].startswith(info[what]["sha256"][:12] + "/") and info["version"] in info[what]["path"]
    assert made.build(REPO, tmp_path) == info  # 다시 지어도 같은 주소


def test_the_catalog_points_at_this_bundle(site):
    """목록은 둘, 묶음은 하나. 옛 이름의 목록이 없거나 그 안의 이름이 바뀌면, 이름을 바꾸기 전에 넣은 곳의 묶음이 꺼진다(이슈 #671)."""
    out, info = site
    assert (info["name"], info["former"], info["catalog"]) == ("setupmap", "fogmap", "setupmap.json")
    for file, name in (("setupmap.json", "setupmap"), ("marketplace.json", "fogmap")):
        listed = json.loads((out / "install" / file).read_text(encoding="utf-8"))
        [plugin] = listed["plugins"]
        assert (listed["name"], plugin["name"], plugin["version"]) == (name, name, info["version"])
        assert plugin["source"] == {"source": "archive", "url": f"https://setupmap.example.com/install/{info['skill']['path']}", "sha256": info["skill"]["sha256"]}


def test_the_commands_people_wrote_down_still_work(site):
    out, info = site
    with zipfile.ZipFile(out / "install" / info["wheel"]["path"]) as z:
        [points] = [z.read(n).decode() for n in z.namelist() if n.endswith("entry_points.txt")]
    have = dict(line.split(" = ") for line in points.splitlines() if " = " in line)
    for tail in ("", "-steps", "-mcp"):
        assert have[f"setupmap{tail}"] == have[f"fogmap{tail}"]
    assert info["command"] == "setupmap-mcp" and info["module"] == "fogmap.tools_server"


def test_only_listed_files_inside(site):
    out, info = site
    with zipfile.ZipFile(out / "install" / info["wheel"]["path"]) as z:
        assert {n for n in z.namelist() if not n.endswith("/") and ".dist-info/" not in n} == made.WHEEL
    wheel = info["wheel"]["path"].split("/")[1]
    with zipfile.ZipFile(out / "install" / info["skill"]["path"]) as z:
        assert set(z.namelist()) == made.PLUGIN | made.SIDE_MAP | {wheel}
        assert hashlib.sha256(z.read(wheel)).hexdigest() == info["wheel"]["sha256"]
        server = json.loads(z.read(".mcp.json"))["mcpServers"]["tools"]
        assert server["args"] == ["--from", "${CLAUDE_PLUGIN_ROOT}/" + wheel, info["command"]]


def test_what_the_ai_gets_is_byte_for_byte_the_version_we_measured(site):
    """지은 묶음 안의 조사 지시, 도구를 띄우는 설정, 엔진(도구의 글 포함)을 나가는 바이트 그대로 본다. 줄 끝만 달라도 떨어진다.
    일부러 바꾸려면 판 번호를 올리고 ENGINE 에 줄을 더한다."""
    out, info = site
    with zipfile.ZipFile(out / "install" / info["skill"]["path"]) as z:
        sent = {n: z.read(n) for n in (".mcp.json", "skills/research/SKILL.md")}
        with zipfile.ZipFile(io.BytesIO(z.read(info["wheel"]["path"].split("/")[1]))) as w:
            sent |= {n: w.read(n) for n in w.namelist() if n.startswith("fogmap/") and not n.endswith("/")}
    assert not [n for n, data in sent.items() if b"\r" in data], "줄 끝이 CRLF. .gitattributes 가 생기기 전에 받은 파일이면 지우고 git checkout 으로 다시 받는다"
    rows = "".join(f"{hashlib.sha256(sent[n]).hexdigest()}  {n}\n" for n in sorted(sent))
    assert hashlib.sha256(rows.encode()).hexdigest() == ENGINE[info["version"]]


class Quiet(http.server.SimpleHTTPRequestHandler):
    """nginx.conf 의 /install/ 과 같은 머리글."""

    def end_headers(self):
        self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        super().end_headers()

    def log_message(self, *_):
        pass


def test_the_pip_way_runs_from_any_terminal(site, tmp_path):
    """화면의 pip 줄(frontend/src/components/InYourAi.tsx): 가상환경에 깔고, 등록에는 그 파이썬의 온전한 자리를 적는다. AI 는 가상환경 밖의 다른 폴더에서 띄운다"""
    out, info = site
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV", "CLAUDE_PROJECT_DIR")}
    subprocess.run(["uv", "venv", "--quiet", "--seed", str(tmp_path / "v")], check=True, env=env)
    python = tmp_path / "v" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", str(out / "install" / info["wheel"]["path"])], check=True, env=env)
    where = subprocess.run([python, "-c", "import sys;print(sys.executable)"], check=True, capture_output=True, text=True, env=env).stdout.strip()
    (work := tmp_path / "다른 폴더").mkdir()
    lines = "\n".join(json.dumps({"jsonrpc": "2.0", "id": n, "method": m, "params": p}) for n, (m, p) in enumerate([("initialize", {"protocolVersion": "2025-06-18"}), ("tools/list", {})]))
    done = subprocess.run([where, "-m", info["module"]], input=lines.encode(), capture_output=True, timeout=60, cwd=work, env=env)
    hello, tools = (json.loads(x)["result"] for x in done.stdout.splitlines())
    assert done.returncode == 0 and hello["serverInfo"]["version"] == info["version"] and len(tools["tools"]) == 10


def test_runs_from_the_address_even_after_the_server_is_gone(site, tmp_path):
    out, info = site
    work = tmp_path / "빈 폴더"
    work.mkdir()
    (work / "requirements.txt").write_text("numpy==2.3.0\n", encoding="utf-8")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(out)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV", "CLAUDE_PROJECT_DIR")} | {"UV_CACHE_DIR": str(tmp_path / "cache")}
    url = f"http://127.0.0.1:{server.server_port}/install/{info['wheel']['path']}"

    def talk():
        asked = [("initialize", {"protocolVersion": "2025-06-18"}), ("tools/list", {}),
                 ("tools/call", {"name": "fogmap_places", "arguments": {"words": "달 지진"}}), ("tools/call", {"name": "fogmap_tools", "arguments": {}})]
        lines = "\n".join(json.dumps({"jsonrpc": "2.0", "id": n, "method": m, "params": p}) for n, (m, p) in enumerate(asked))
        done = subprocess.run(["uvx", "--from", url, info["command"]], input=lines.encode(), capture_output=True, timeout=120, cwd=work, env=env)
        assert done.returncode == 0, done.stderr.decode(errors="replace")
        return [json.loads(x)["result"] for x in done.stdout.splitlines()]

    try:
        hello, tools, places, mine = talk()
    finally:
        server.shutdown()
        server.server_close()
    assert hello["serverInfo"]["version"] == info["version"] and len(tools["tools"]) == 10  # 열째는 fogmap_fix(이슈 #429)
    assert not places["isError"] and "https://" in places["content"][0]["text"]
    assert not mine["isError"] and "numpy" in mine["content"][0]["text"]  # AI 를 연 폴더를 본다
    assert talk()[1] == tools  # 결정 069의 3: 우리 서버가 안 닿아도 됨
