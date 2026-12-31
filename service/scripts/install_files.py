"""쓰던 AI에 붙이는 설치 파일 짓기 (결정 075의 2). 로그인 없이 누구나 받는 파일이라 들어가는 것을 이름으로 정해 둔다.

사용: python service/scripts/install_files.py <저장소 폴더> <낼 폴더>        uv 가 있어야 한다. deploy/web/front.Dockerfile 이 부른다
내는 것
    install.json                         화면이 읽는 것: 판, 주소, sha256, 크기, 명령 이름
    setupmap.json                        Claude Code 가 읽는 목록. 이 주소 하나로 아래 묶음이 깔리고 새 판도 여기서 안다(이슈 #612)
    marketplace.json                     옛 이름(fogmap)의 목록. 같은 묶음을 가리킨다. 이름을 바꾸기 전에 넣은 곳이 하던 대로 새 판을 받는다(이슈 #671).
                                         이 파일의 name 을 바꾸거나 없애면 `claude plugin update fogmap@fogmap` 이 실패하고 묶음이 꺼진다
    <sha256 앞 12자>/<꾸러미>.whl          도구(MCP 서버). uvx 가 이 주소에서 바로 받아 돌린다
    <sha256 앞 12자>/<이름>-skill-<판>.zip  Claude Code 플러그인. 스킬, 위의 .whl, 대화 옆에 뜨는 지도판이 함께 들어 있다
주소에 sha256 이 들어 있어 내용이 바뀌면 주소도 바뀐다. 그래서 받은 쪽이 오래 간직해도 옛것과 새것이 섞이지 않고,
한 번 받은 뒤에는 우리 서버가 꺼져 있어도 도구가 뜬다(uvx 는 간직해도 된다는 표시가 없으면 뜰 때마다 서버에 묻는다).
"""
import hashlib
import io
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import tomllib
import zipfile

# 들어가도 되는 것 전부. 새 파일을 넣으려면 비밀값, 조사 기록, 수업 자료, 정답, 학습 자료가 없는지 보고 여기에 적는다
WHEEL = {f"fogmap/{name}.py" for name in (
    "__init__", "__main__", "agent_files", "alike", "bundle", "bundle_example", "check", "convert/__init__", "convert/answer", "convert/verdict", "count", "fixing", "history", "kinds", "link",
    "mask", "mytools", "names_only", "places", "places_fields", "record", "resolve", "rpc", "slides", "slides_6", "steps", "terms", "toolbox", "tools_server", "view")}
PLUGIN = {".claude-plugin/plugin.json", ".mcp.json", "README.md", "skills/research/SKILL.md"}
# 옆 지도판(plugin-map/). 이름을 적은 것만 가져온다. 시험과 안내 글은 넣지 않는다
SIDE_MAP = {"hooks/hooks.json", "hooks/register.tsx", "hooks/draw.ts", "hooks/map.ts", "types/index.d.ts"}
MAX_BYTES = 1_000_000
TOOLS = "fogmap.tools_server"  # 도구를 띄우는 모듈. pip 로 깐 곳은 `python -m` 으로 부른다(화면이 install.json 에서 읽음)
FORMER = "fogmap"      # 이름을 바꾸기 전의 묶음과 목록의 이름

# 이름이 맞아도 글 안에 있으면 안 되는 것
LEAKS = {
    "사람 폴더": re.compile(r"(?:[A-Za-z]:[\\/]Users[\\/]|/Users/|/home/)[A-Za-z0-9_.-]+[\\/]"),
    "이메일": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}"),
    "열쇠 꼴": re.compile(r"sk-(?=[a-z_-]*[A-Z0-9])[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----\s+[A-Za-z0-9+/=]{40}"),
    "조사 기록": re.compile(r'(?m)^\{.*"step": ?".*"run": ?"|^\{.*"run": ?".*"step": ?"'),
}


class Refused(Exception):
    pass


def look(names, allowed, read):
    """목록과 똑같은지, 글 안에 새면 안 되는 것이 없는지."""
    names = set(names)
    if names != allowed:
        raise Refused(f"목록에 없는 파일 {sorted(names - allowed)} · 빠진 파일 {sorted(allowed - names)}")
    for name in sorted(names):
        text = read(name).decode("utf-8")
        for what, shape in LEAKS.items():
            if shape.search(text):
                raise Refused(f"{name} 에 {what}")  # 찾은 글은 적지 않는다


def check_wheel(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        files = [n for n in z.namelist() if not n.endswith("/")]
        info = {n for n in files if re.fullmatch(r"[^/]+\.dist-info/(WHEEL|METADATA|RECORD|entry_points\.txt)", n)}
        look(set(files) - info, WHEEL, z.read)
        for name in info:
            look([name], {name}, z.read)


def pack_plugin(folder, side_map, wheel_name, wheel, version):
    """플러그인 묶음. 도구를 바깥 주소가 아니라 함께 든 .whl 로 띄운다. 같은 내용이면 늘 같은 바이트."""
    files = {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    look(files, PLUGIN, files.__getitem__)
    side = {name: (side_map / name).read_bytes() for name in SIDE_MAP}
    look(side, SIDE_MAP, side.__getitem__)
    files |= side
    # types 는 지도판이 간직하는 값의 꼴. 없으면 Claude Code 가 그 값을 확인하지 못한다
    types = json.loads((side_map / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["types"]
    about = {**json.loads(files[".claude-plugin/plugin.json"]), "version": version, "types": types}
    tools = json.loads(files[".mcp.json"])
    args = tools["mcpServers"]["tools"]["args"]
    args[args.index("--from") + 1] = "${CLAUDE_PLUGIN_ROOT}/" + wheel_name
    files[".claude-plugin/plugin.json"], files[".mcp.json"] = (json.dumps(x, ensure_ascii=False, indent=2).encode() for x in (about, tools))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted({**files, wheel_name: wheel}.items()):
            entry = zipfile.ZipInfo(name)  # 시각은 1980-01-01 로 고정
            entry.compress_type, entry.create_system, entry.external_attr = zipfile.ZIP_DEFLATED, 3, 0o644 << 16
            z.writestr(entry, data)
    return out.getvalue()


def build(repo, out):
    project = tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    about = json.loads((repo / "plugin/.claude-plugin/plugin.json").read_text(encoding="utf-8"))
    name, version = about["name"], project["version"]      # 묶음의 이름. 파이썬 꾸러미의 이름(project["name"])은 그대로 fogmap
    command = next(k for k, v in project["scripts"].items() if v == f"{TOOLS}:main")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["uv", "build", "--quiet", "--wheel", "-o", tmp, str(repo)], check=True)
        made, = pathlib.Path(tmp).glob("*.whl")
        wheel_name, wheel = made.name, made.read_bytes()
    check_wheel(wheel)

    def put(file, data):
        if len(data) > MAX_BYTES:
            raise Refused(f"{file} 이 {len(data)} 바이트. 자료가 섞였는지 볼 것")
        digest = hashlib.sha256(data).hexdigest()
        (out / digest[:12]).mkdir(parents=True, exist_ok=True)
        (out / digest[:12] / file).write_bytes(data)
        return {"path": f"{digest[:12]}/{file}", "sha256": digest, "bytes": len(data)}

    info = {"name": name, "former": FORMER, "catalog": f"{name}.json", "version": version, "command": command, "module": TOOLS, "wheel": put(wheel_name, wheel),
            "skill": put(f"{name}-skill-{version}.zip", pack_plugin(repo / "plugin", repo / "plugin-map", wheel_name, wheel, version))}
    # 목록에는 온전한 주소가 있어야 한다. 도구가 묻는 서버와 같은 곳(fogmap/toolbox.py SERVER)
    server = re.search(r'^SERVER = "(https://[^"/]+)"$', (repo / "fogmap/toolbox.py").read_text(encoding="utf-8"), re.M)[1]
    source = {"source": "archive", "url": f"{server}/install/{info['skill']['path']}", "sha256": info["skill"]["sha256"]}
    for file, listed in ((info["catalog"], name), ("marketplace.json", FORMER)):
        catalog = {"name": listed, "description": about["description"], "owner": {"name": "SetupMap"},
                   "plugins": [{"name": listed, "description": about["description"], "version": version, "source": source}]}
        (out / file).write_text(json.dumps(catalog, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "install.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(build(pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2])), ensure_ascii=False, indent=1))
    except Refused as e:
        sys.exit(f"설치 파일을 짓지 않음: {e}")
