"""셋업 묶음의 Dockerfile 과 그것으로 짓는 컴포즈 (형식 9, 이슈 #690, Q165). 이미지를 지어 주지 않고 지을 수 있게 준다. 여기서도 짓거나 띄우지 않고 글로 본다."""
import json
import re

import pytest
from test_requirements import GLOBE, SOLVED, checked, made
from test_toolbox import PG, record

from fogmap import bundle, resolve

EVERY = SOLVED + "pywinpty==3.1.2 ; os_name == 'nt'\n"
RUN = {"service": "setup", "image": "postgres:18", "ports": ["5432:5432"], "env": ["PGPASSWORD"]}
PY = {"name": "요리 도구", "kind": "tool", "form": "app", "use": "씀", "package": {"registry": "pypi", "name": "recipe-tool", "version": "1.2.0", "origin": {"url": "https://pypi.org/project/recipe-tool/", "seen": "2026-12-30"}}}
HEAD = {"format": 9, "bundle": "b", "version": 1, "project": "p", "run": "r", "container_python": "3.12"}


def every(lines, python, seconds):
    return 0, EVERY, ""


def text(folder, name):
    return (folder / name).read_text(encoding="utf-8")


def steps(dockerfile):
    """[(명령, 인자)]. 주석과 빈 줄은 뺀다. 아는 명령만"""
    out = [line.split(" ", 1) for line in dockerfile.splitlines() if line and not line.startswith("#")]
    assert {k for k, _ in out} <= {"FROM", "WORKDIR", "RUN", "COPY", "USER", "CMD"}
    return [tuple(x) for x in out]


def test_the_setup_has_what_builds_the_image(tmp_path, monkeypatch):
    out, defn, rows = made(tmp_path, monkeypatch, every)
    got = steps(text(out, "Dockerfile"))
    assert defn["format"] == 10 and got[0] == ("FROM", "python:3.12-slim")
    names = [k for k, _ in got]
    assert names.index("USER") < names.index("CMD") and got[names.index("USER")][1] not in ("root", "0")      # 뿌리 권한으로 돌지 않는다
    assert got.index(("COPY", "requirements.txt ./")) < got.index(("RUN", "pip install --no-cache-dir -r requirements.txt")) < got.index(("COPY", "--chown=app files/example ./files/example"))
    assert json.loads(got[-1][1]) == ["python", "files/example/example.py"] and (out / "files/example/example.py").exists()
    assert checked(out, defn, rows, tmp_path) == []


def test_one_line_brings_the_setup_up(tmp_path, monkeypatch):
    out, _, _ = made(tmp_path, monkeypatch, every)
    services = bundle.parse_compose(text(out, "docker-compose.yml"))["services"]
    assert services == {"setup": {"build": "."}} and "비어 있음" not in text(out, "docker-compose.yml")


def test_the_chosen_containers_stay_beside_it_and_names_do_not_clash(tmp_path, monkeypatch):
    out, _, _ = made(tmp_path, monkeypatch, every, parts=[PG])
    services = bundle.parse_compose(text(out, "docker-compose.yml"))["services"]
    assert set(services) == {"setup", "db"} and services["db"]["image"] == "postgres:18" and "build" not in services["db"]
    assert "docker compose up -d db\n" in text(out, "AGENTS.md") and "`docker compose up -d db`" in text(out, "GUIDE.md")
    clash = [PY, {"name": "Postgres", "kind": "tool", "run": RUN}]
    services = bundle.parse_compose(bundle.compose_text(HEAD, clash))["services"]
    assert set(services) == {"setup", "setup-2"} and services["setup-2"]["build"] == "." and services["setup"]["image"] == "postgres:18"


def test_the_example_starts_after_what_comes_up_with_it():
    """PR #711 검토 3: 차례가 없으면 DB 를 쓰는 예제가 연결하지 못하고 끝난다. 켤 때만 뜨는 것은 기다리지 않는다(기다리면 저절로 켜진다)"""
    db, extra = ({"name": n, "kind": "tool", "run": {"service": n, "image": "a:1", **more}} for n, more in (("db", {}), ("extra", {"profile": "more"})))
    services = bundle.parse_compose(bundle.compose_text(HEAD, [PY, db, extra]))["services"]
    assert services["setup"] == {"build": ".", "depends_on": {"db": {"condition": "service_started"}}} and "depends_on" not in services["db"]
    assert bundle.parse_compose(bundle.compose_text(HEAD, [PY, extra]))["services"]["setup"] == {"build": "."}
    guide = "\n".join(bundle._box_guide(HEAD, [PY, db, extra], {"command": ["python", "files/example/example.py"]}))
    assert "고른 컨테이너(db)도 함께 뜸" in guide and "`docker compose run --rm setup`" in guide and "준비될 때까지 기다리지는 않음" in guide
    assert "다시 돌림" not in "\n".join(bundle._box_guide(HEAD, [PY], None))


def test_turning_a_profile_on_does_not_build_the_image(tmp_path, monkeypatch):
    """PR #711 검토 3: 서비스의 이름 없이 --profile 로 켜면 프로필이 없는 setup 까지 짓고 예제를 돌린다"""
    comps = [PY, *({"name": n, "kind": "tool", "run": {"service": n, "image": "a:1", "profile": p}} for n, p in (("ui", "more"), ("log", "more"), ("gpu", "big")))]
    assert bundle.profile_up(HEAD, comps, "more") == "docker compose --profile more up -d ui log" and bundle.profile_up(HEAD, comps, "big") == "docker compose --profile big up -d gpu"
    assert bundle.profile_up({**HEAD, "format": 8}, comps, "more") == "docker compose --profile more up -d"      # 짓는 것이 없던 형식은 그대로
    part = {**PG, "run": {**PG["run"], "profile": "store"}}
    out, _, _ = made(tmp_path, monkeypatch, every, parts=[part])
    for name in ("GUIDE.md", "AGENTS.md"):
        said = re.findall(r"docker compose --profile store up -d[^`\n]*", text(out, name))
        assert said and set(said) == {"docker compose --profile store up -d db"}, name


def test_keys_go_in_only_when_it_runs(tmp_path, monkeypatch):
    out, _, _ = made(tmp_path, monkeypatch, every, keys=[{"name": "COOK_KEY", "url": "https://r.example.org/join"}])
    assert bundle.parse_compose(text(out, "docker-compose.yml"))["services"]["setup"]["environment"] == {"COOK_KEY": "${COOK_KEY}"}
    assert "COOK_KEY" not in text(out, "Dockerfile") and "COOK_KEY=\n" in text(out, ".env.example")
    seen = [x for x in text(out, ".dockerignore").splitlines() if not x.startswith("#")]
    assert seen == ["*", "!requirements.txt", "!files/example"]      # .env 를 비롯해 나머지는 이미지를 지을 때 보이지 않는다


def test_a_key_goes_in_however_its_part_is_installed():
    """PR #711 검토 2: 까는 것이 없는 바깥 API 의 키도, 컨테이너로 띄우는 것의 키도 라이브러리의 이미지 안에서 도는 예제가 쓴다"""
    key = lambda n: [{"name": n, "url": "https://k.example.org"}]      # noqa: E731
    api = {"name": "날씨 API", "kind": "tool", "form": "app", "keys": key("WEATHER_KEY")}
    server = {"name": "검색 서버", "kind": "tool", "run": {"service": "search", "image": "search:1", "env": ["SEARCH_ADMIN"]}, "keys": key("SEARCH_KEY")}
    services = bundle.parse_compose(bundle.compose_text(HEAD, [{**PY, "keys": key("COOK_KEY")}, api, {**api, "name": "둘째"}, server]))["services"]
    assert services["setup"]["environment"] == {k: "${" + k + "}" for k in ("COOK_KEY", "WEATHER_KEY", "SEARCH_KEY")}
    assert services["search"]["environment"] == {"SEARCH_ADMIN": "${SEARCH_ADMIN}"}


def test_the_guide_shows_two_ways_side_by_side(tmp_path, monkeypatch):
    out, _, _ = made(tmp_path, monkeypatch, every)
    guide = text(out, "GUIDE.md")
    box, here = guide.split("### 컨테이너로")[1].split("### 이 PC에 바로")
    assert "```\ndocker compose up --build\n```" in box and "pip install -r requirements.txt" in here.split("## 처음 해 볼 것")[0]
    assert guide.count("## 까는 법") == 1 and "도커는 필요 없음" not in guide
    page = record(tmp_path).with_name("map.html").read_text(encoding="utf-8")
    assert "docker compose up --build" in page and "docker compose up --build" in text(out, "slides.html")


def test_what_cannot_go_in_is_named_with_the_reason():
    skill = {"name": "요리 스킬", "kind": "general_skill", "form": "skill"}
    guide = "\n".join(bundle._box_guide(HEAD, [PY, GLOBE, skill], None))
    left = next(x for x in guide.splitlines() if x.startswith("이미지에 넣지 않은 것"))
    assert "globe.gl" in left and "요리 스킬" in left and "요리 도구" not in left and "등록" in left
    assert "이미지에 넣지 않은 것" not in "\n".join(bundle._box_guide(HEAD, [PY], None))
    assert "등록하는 일은 따로" in "\n".join(bundle._box_guide(HEAD, [{**PY, "form": "mcp_server"}], None))


@pytest.mark.parametrize("name, locked, gpu", [("torch", [], True), ("cupy-cuda13x", [], True), ("onnxruntime-gpu", [], True), ("easy-seg", [{"name": "nvidia-cublas-cu12", "version": "1"}], True),
                                               ("numpy", [], False), ("torchlight", [], False)])
def test_a_graphics_card_is_said_and_no_base_image_is_made_up(name, locked, gpu):
    part = {**PY, "package": {**PY["package"], "name": name}}
    head = {**HEAD, "locked": locked}
    made_file, guide = bundle.dockerfile(head, [part]), "\n".join(bundle._box_guide(head, [part], None))
    assert ("바탕 이미지" in made_file.split("FROM")[0]) is gpu and ("FROM 줄" in guide) is gpu
    assert re.findall(r"(?m)^FROM (.+)$", made_file) == ["python:3.12-slim"]


def test_without_an_example_it_checks_the_versions():
    got = steps(bundle.dockerfile(HEAD, [PY], None))
    assert json.loads(got[-1][1]) == ["python", "-m", "pip", "check"] and not any("files/example" in v for _, v in got)


def test_only_npm_or_containers_make_no_dockerfile():
    for comps in ([GLOBE], [{"name": "Postgres", "kind": "tool", "run": RUN}]):
        assert bundle.python_files(HEAD, comps) == {} and "build:" not in bundle.compose_text(HEAD, comps)


# ---------- 모든 운영체제에서 맞게 푼 목록 ----------

def test_what_only_windows_needs_carries_its_condition(tmp_path, monkeypatch):
    """윈도에서 푼 목록에 pywinpty 가 조건 없이 들면 리눅스 이미지를 짓다가 멈춘다(jupyter-server 로 확인)"""
    out, defn, _ = made(tmp_path, monkeypatch, every)
    assert defn["everywhere"] is True and "pywinpty==3.1.2 ; os_name == 'nt'\n" in text(out, "requirements.txt")
    assert "모두 맞게 풂" in text(out, "requirements.txt") and "없는 꾸러미로 멈출 수 있음" not in text(out, "GUIDE.md")


def test_when_only_this_pc_could_be_solved_it_says_so(tmp_path, monkeypatch):
    def only_here(lines, python, seconds):
        only_here.asked = getattr(only_here, "asked", 0) + 1
        return (0, SOLVED, "") if only_here.asked == 1 else (1, "", "connect error")
    out, defn, _ = made(tmp_path, monkeypatch, only_here)
    assert "everywhere" not in defn and "numpy==2.4.1" in text(out, "requirements.txt") and "멈출 수 있음" in text(out, "GUIDE.md").split("### 이 PC에 바로")[0]


@pytest.mark.parametrize("answer, want", [((0, "a==1 ; os_name == 'nt'\nb==2\n", ""), [("a", "1", "os_name == 'nt'"), ("b", "2", "")]), ((0, "-e ./x\n", ""), None), ((1, "", "x"), None), (None, None)])
def test_the_answer_of_uv_is_read_whole_or_not_at_all(answer, want):
    assert resolve.everywhere([("a", "1")], "3.12", lambda *a: answer) == want


GOOD = ["os_name == 'nt'", "sys_platform == 'win32' and python_version < '3.13'", "python_full_version >= '3.12' or (platform_machine == 'arm64' and os_name != 'nt')", "'linux' in sys_platform",
        "platform_machine in 'x86_64 AMD64'", "platform_machine not in 'x86_64, AMD64'", "implementation_name != 'PyPy'", "platform_python_implementation == \"PyPy\"", "python_version ~= '3.11'",
        "python_version == '3.12.*'", "'3.12' <= python_version", "python_full_version < '3.13.2' and python_full_version >= '3.13.0'", "python_version != '3.12.*'", "((os_name == 'nt'))", "python_version > '3.9'"]
BAD = ["not a marker", "os_name", "os_name ==", "== 'nt'", "os_name = 'nt'", "os_name == nt", "'a' == 'b'", "os_name == sys_platform", "(os_name == 'nt'", "os_name == 'nt')", "os_name == 'nt' and", "os_name == 'nt' os_name == 'nt'",
       "os_name not 'nt'", "color == 'red'", "os_name == 'nt' # x", "os_name == 'nt'; x", "python_version < 'abc'", "os_name == 'n\"t'", "()", "os_name == 'n\nt'", "os_name\n== 'nt'", "os_name == 'nt'\n", "os_name == 'n\u2028t'"]


@pytest.mark.parametrize("said", GOOD)
def test_a_condition_means_what_pip_takes_it_to_mean(said):
    """pip 이 쓰는 packaging 의 판정과 모든 환경에서 같다"""
    markers = pytest.importorskip("packaging.markers")
    ours, used = resolve.marker(said)
    theirs, seen = markers.Marker(said), set()
    for env in resolve.places_for(*used):
        if env["platform_machine"] in ("x86_64", "arm64", "AMD64", "other"):
            assert ours(env) is theirs.evaluate(env), env
            seen.add(ours(env))
    assert seen == {True, False} or said == "implementation_name != 'PyPy'" and seen == {True}      # 이름은 pypy 라 언제나 참. uv 가 실제로 이렇게 준다


@pytest.mark.parametrize("said", BAD)
def test_what_pip_cannot_read_is_refused(said):
    markers = pytest.importorskip("packaging.markers")
    with pytest.raises(resolve.MarkerError):
        resolve.marker(said)
    if said not in ("python_version < 'abc'", "'a' == 'b'", "os_name == sys_platform", "os_name == 'n\"t'") and not resolve.CONTROL_RE.search(said):      # packaging 은 이것들을 받지만 uv 가 줄 일이 없고, 줄바꿈은 파일에서 줄을 끊는다
        with pytest.raises(markers.InvalidMarker):
            markers.Marker(said)


@pytest.mark.parametrize("one, two, clash", [
    ("os_name == 'nt'", "os_name != 'nt'", False), ("python_full_version < '3.13'", "python_full_version >= '3.13'", False), ("sys_platform == 'win32'", "os_name == 'posix'", False),
    ("sys_platform == 'emscripten'", "sys_platform != 'emscripten'", False), ("python_version < '3.12' and os_name == 'nt'", "python_version >= '3.12' or os_name != 'nt'", False),
    ("os_name == 'posix'", "os_name == 'posix'", True), ("os_name == 'nt'", "python_version >= '3.12'", True), ("python_full_version <= '3.13'", "python_full_version >= '3.13'", True),
    ("sys_platform == 'linux'", "platform_machine == 'loongarch64'", True), ("python_full_version > '3.13.2'", "python_full_version < '3.13.4'", True), ("os_name == 'nt'", "", True)])
def test_two_versions_may_not_be_asked_for_in_one_place(one, two, clash):
    found = resolve.lock_problems([("Some_Tool", "1", one), ("some-tool", "2", two)])
    assert bool(found) is clash and all("겹침" in p for p in found)
    assert resolve.lock_problems([("a", "1", one), ("a", "1", two)]) == []      # 같은 판이면 겹쳐도 된다


def test_a_condition_we_cannot_judge_is_not_taken(tmp_path, monkeypatch):
    """PyPy 7.3 은 파이썬 3.11 이라 아래 둘은 거기서 함께 참이다. 파이썬 판과 같다고 보면 갈라졌다고 잘못 안다. 판단하지 못하는 조건은 받지 않는다"""
    split = [("x", "1", "implementation_version < '8'"), ("x", "2", "python_full_version >= '3.10'")]
    assert any("읽을 수 없음" in p for p in resolve.lock_problems(split))
    answers = iter([(0, SOLVED, ""), (0, SOLVED + "".join(f"{n}=={v} ; {m}\n" for n, v, m in split), "")])
    out, defn, _ = made(tmp_path, monkeypatch, lambda *a: next(answers))
    assert "everywhere" not in defn and "멈출 수 있음" in text(out, "GUIDE.md")


@pytest.mark.parametrize("one, two", [
    ("platform_system == 'FreeBSD'", "sys_platform == 'freebsd14'"), ("platform_system == 'FreeBSD'", "sys_platform != 'linux'"), ("'bsd' in sys_platform", "platform_system == 'FreeBSD'"),
    ("os_name == 'java'", "platform_python_implementation == 'Jython'"), ("implementation_name == 'ironpython'", "platform_python_implementation == 'IronPython'")])
def test_two_versions_on_a_system_we_do_not_know_are_not_taken(one, two):
    """PR #711 검토 3: FreeBSD 에서는 첫 둘이 함께 참이다. 표본에 없는 곳은 갈라졌다고 보지 않고 받지 않는다"""
    assert any("판단하지 못함" in p for p in resolve.lock_problems([("x", "1", one), ("x", "2", two)]))
    assert resolve.lock_problems([("x", "1", one), ("y", "2", two)]) == []      # 판이 하나뿐이면 겹칠 것이 없다


def test_every_other_system_is_in_the_sample():
    """이름을 부르지 않고 '나머지'라고만 한 조건끼리의 겹침"""
    rest = "sys_platform != 'linux' and sys_platform != 'darwin' and sys_platform != 'win32'"
    assert any("겹침" in p for p in resolve.lock_problems([("x", "1", rest), ("x", "2", rest + " and sys_platform != 'emscripten'")]))


def test_versions_split_by_condition_are_taken(tmp_path, monkeypatch):
    split = SOLVED + "scipy==1.17.0 ; python_full_version < '3.13'\nscipy==1.18.0 ; python_full_version >= '3.13'\n"
    out, defn, rows = made(tmp_path, monkeypatch, lambda *a: (0, split, ""))
    assert defn["everywhere"] is True and "scipy==1.18.0 ; python_full_version >= '3.13'\n" in text(out, "requirements.txt") and checked(out, defn, rows, tmp_path) == []


@pytest.mark.parametrize("line", ["x==1 ; not a marker", "x==1 ; os_name == 'nt'\nx==2 ; python_version >= '3.10'"])
def test_an_answer_we_cannot_vouch_for_falls_back_to_this_pc(tmp_path, monkeypatch, line):
    """셋업을 막지 않고, 이 PC 에서 푼 목록으로 물러나 그렇게 적는다"""
    answers = iter([(0, SOLVED, ""), (0, SOLVED + line + "\n", "")])
    out, defn, _ = made(tmp_path, monkeypatch, lambda *a: next(answers))
    assert "everywhere" not in defn and "x==" not in text(out, "requirements.txt") and "멈출 수 있음" in text(out, "GUIDE.md")


def test_nothing_reads_as_if_the_image_had_been_built(tmp_path, monkeypatch):
    out, _, _ = made(tmp_path, monkeypatch, every)
    box = text(out, "GUIDE.md").split("### 컨테이너로")[1].split("### 이 PC에 바로")[0]
    page = record(tmp_path).with_name("map.html").read_text(encoding="utf-8")
    for said in (box, text(out, "Dockerfile"), text(out, "docker-compose.yml"), text(out, "slides.html"), page):
        assert "지어 보" in said and "않음" in said.split("지어 보")[1][:16]
    assert "확인함" not in box


def test_uv_is_asked_for_every_system_only_then(monkeypatch):
    asked = []
    monkeypatch.setattr(resolve.shutil, "which", lambda n: "C:\\uv.exe" if resolve.os.name == "nt" else "/usr/bin/uv")
    monkeypatch.setattr(resolve, "inside", lambda *a: False)
    monkeypatch.setattr(resolve.subprocess, "run", lambda ask, **k: asked.append(ask) or type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})())
    resolve.run_uv(["a==1"], "3.12", 5), resolve.run_uv_everywhere(["a==1"], "3.12", 5)
    assert ["--universal" in x for x in asked] == [False, True] and all("--no-build" in x for x in asked)


# ---------- 이미지의 파이썬 판과 검사 ----------

def test_the_image_uses_the_python_that_was_solved(tmp_path, monkeypatch):
    def uv(lines, python, seconds):
        return (0, SOLVED, "") if python == "3.13" else (1, "", "Wheels are required for `recipe-tool` because building source distributions is disabled")
    out, _, _ = made(tmp_path / "a", monkeypatch, uv, python=("3.14", "python"))
    assert "FROM python:3.13-slim" in text(out, "Dockerfile")      # 이 PC 의 판에 맞는 것이 없어 권한 판
    out, defn, _ = made(tmp_path / "b", monkeypatch, every, python=(None, None))
    assert re.search(r"(?m)^FROM python:3\.\d+-slim$", text(out, "Dockerfile")) and "python_version" not in defn


@pytest.mark.parametrize("bad, said", [
    ({"container_python": None}, "container_python"), ({"container_python": "3.12-slim\nRUN x"}, "container_python"), ({"everywhere": False}, "everywhere"),
    ({"locked": [{"name": "recipe-tool", "version": "1.2.0", "marker": "os_name == 'nt'"}]}, "그 판으로 들어 있지"),
    ({"locked": [{"name": "recipe-tool", "version": "1.2.0"}, {"name": "x", "version": "1", "marker": "a # b\n--index-url http://a"}]}, "조건을 읽을 수 없음"),
    ({"locked": [{"name": "recipe-tool", "version": "1.2.0"}, {"name": "x", "version": "1", "marker": "not a marker"}]}, "조건을 읽을 수 없음"),
    ({"locked": [{"name": "recipe-tool", "version": "1.2.0"}, *({"name": "x", "version": v, "marker": "os_name == 'posix'"} for v in "12")]}, "한 곳에서 함께")])
def test_a_definition_cannot_slip_other_lines_in(tmp_path, monkeypatch, bad, said):
    out, defn, rows = made(tmp_path, monkeypatch, every)
    checked(out, defn, rows, tmp_path)
    broken = {k: v for k, v in {**defn, **bad}.items() if v is not None}
    assert any(said in p for p in bundle.check_definition(broken, rows, base=str(tmp_path / "base"))[0])


@pytest.mark.parametrize("name", ["Dockerfile", ".dockerignore", "docker-compose.yml"])
def test_a_changed_or_missing_file_is_caught(tmp_path, monkeypatch, name):
    out, defn, rows = made(tmp_path, monkeypatch, every)
    whole = text(out, name)
    (out / name).write_text(whole + "# 고침\n", encoding="utf-8", newline="\n")
    assert any(name in p for p in checked(out, defn, rows, tmp_path))
    (out / name).unlink()
    assert any(name in p for p in checked(out, defn, rows, tmp_path))


def test_format_8_is_made_and_read_as_before(tmp_path, monkeypatch):
    out, defn, rows = made(tmp_path, monkeypatch, every)
    checked(out, defn, rows, tmp_path)
    old = {k: v for k, v in defn.items() if k not in ("everywhere", "container_python")} | {"format": 8, "locked": [x for x in defn["locked"] if "marker" not in x]}
    files, _ = bundle.make_files(old, rows, "record.jsonl", base=str(tmp_path / "base"))
    assert not {"Dockerfile", ".dockerignore"} & set(files) and "requirements.txt" in files and "services: {}" in files["docker-compose.yml"] and "--build" not in files["GUIDE.md"]
    folder = tmp_path / "old"
    for name, body in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(body, encoding="utf-8", newline="\n")
    assert checked(folder, old, rows, tmp_path) == []
