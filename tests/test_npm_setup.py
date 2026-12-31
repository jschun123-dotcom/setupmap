"""npm 라이브러리를 고른 셋업의 package.json, 잠금 파일, Dockerfile, 컴포즈 (형식 10, 이슈 #690, Q165). 짓거나 깔거나 띄우지 않고 글로 본다."""
import copy
import json
import os
import re

import pytest
from test_dockerfile import PY, RUN, steps, text
from test_requirements import SOLVED
from test_toolbox import box, record, walk
from test_toolbox import NODE as PACK

from fogmap import bundle, resolve
from fogmap.toolbox import ToolError

SHA = "sha512-" + "A" * 86 + "=="


def place(of, version, **more):
    return {"version": version, "resolved": f"https://registry.npmjs.org/{of}/-/{of.split('/')[-1]}-{version}.tgz", "integrity": SHA, **more}


def raw(wanted, **more):
    """npm 이 주는 모양. 까는 데 쓰지 않는 칸과 남이 적은 글이 섞여 있다"""
    return {"name": "setup", "version": "1.0.0", "lockfileVersion": 3, "requires": True, "packages": {
        "": {"name": "setup", "version": "1.0.0", "license": "UNLICENSED", "dependencies": wanted},
        **{f"node_modules/{n}": place(n, v, license="MIT", funding={"url": "https://a.example"}, deprecated="남이 적은 글", dependencies={"jsonwebtoken": "^9.0.0"}) for n, v in wanted.items()},
        "node_modules/jsonwebtoken": place("jsonwebtoken", "9.0.3", peer=True), **more}}


def npm(wanted, seconds):
    return 0, json.dumps(raw(wanted)), ""


def made(tmp_path, monkeypatch, answer=npm, node="26"):
    kept = {}
    real = bundle.make_files

    def keep(defn, rows, name="", base=None, **k):
        out = real(defn, rows, name, base=base, **k)
        kept.update(defn=json.loads(json.dumps(defn)), rows=rows)
        return out
    monkeypatch.setattr(bundle, "make_files", keep)
    b = walk(box(tmp_path, uv=lambda *a: (0, SOLVED, "")))
    b.npm, b.node = answer, lambda: node
    b.setup([PACK], no_example="시험이라 없음")
    monkeypatch.setattr(bundle, "make_files", real)
    return tmp_path / "fogmap-setup", kept["defn"], kept["rows"]


def checked(out, defn, rows):
    return bundle.check_folder(str(out), defn, rows, "record.jsonl")[0]


NAME, VERSION = PACK["package"]["name"], PACK["package"]["version"]


def test_the_setup_has_exact_versions_the_lock_and_the_image(tmp_path, monkeypatch):
    out, defn, rows = made(tmp_path, monkeypatch)
    assert json.loads(text(out, "package.json"))["dependencies"] == {NAME: VERSION}      # ^ 나 ~ 가 붙지 않는다
    lock = json.loads(text(out, "package-lock.json"))
    assert lock["packages"][""]["dependencies"] == {NAME: VERSION} and set(lock["packages"]) == {"", f"node_modules/{NAME}", "node_modules/jsonwebtoken"}
    assert "남이 적은 글" not in text(out, "package-lock.json") and "funding" not in text(out, "package-lock.json")
    got = steps(text(out, "Dockerfile"))
    assert got[0] == ("FROM", "node:26-slim") and got.index(("COPY", "package.json package-lock.json ./")) < got.index(("RUN", "npm ci --no-audit --no-fund"))
    names = [k for k, _ in got]
    assert names.index("USER") < names.index("CMD") and got[names.index("USER")][1] == "node" and json.loads(got[-1][1]) == ["npm", "ls"]
    assert bundle.parse_compose(text(out, "docker-compose.yml"))["services"] == {"setup": {"build": "."}} and "아직 지어 보지 않음" in text(out, "docker-compose.yml")
    assert [x for x in text(out, ".dockerignore").splitlines() if x[0] != "#"] == ["*", "!package.json", "!package-lock.json", "!files/example"]
    assert not (out / "requirements.txt").exists() and checked(out, defn, rows) == []


def test_the_guide_and_the_rest_install_from_the_file(tmp_path, monkeypatch):
    out, _, _ = made(tmp_path, monkeypatch)
    guide = text(out, "GUIDE.md")
    box_part, here = guide.split("### 컨테이너로")[1].split("### 이 PC에 바로")
    assert "docker compose up --build" in box_part and "아직 지어 보거나 띄워 보지 않음" in box_part and "```\nnpm ci\n```" in here and "이미지에 넣지 않은 것" not in guide
    page = record(tmp_path).with_name("map.html").read_text(encoding="utf-8")
    for said in (guide, text(out, "AGENTS.md"), text(out, "slides.html"), page):
        assert "npm ci" in said and not re.search(r"npm install @?\w", said)
    # 내 코드가 깔린 것을 찾게 node_modules 가 있는 자리(/setup)의 아래로 붙인다
    assert '-v "${PWD}:/setup/work" -w /setup/work setup node' in box_part


@pytest.mark.parametrize("answer, word", [(lambda *a: None, "npm 이 없음"), (lambda *a: (1, "", "ENOTFOUND"), "답하지 못함"), (lambda *a: (124, "", "시간 넘음"), "시간 넘음"), (lambda *a: (0, "{", ""), "쓸 수 없음"),
                                          (lambda w, s: (0, json.dumps(raw(w) | {"lockfileVersion": 1}), ""), "쓸 수 없음")])
def test_without_a_lock_only_the_chosen_are_pinned_and_it_says_so(tmp_path, monkeypatch, answer, word):
    out, defn, rows = made(tmp_path, monkeypatch, answer)
    assert not (out / "package-lock.json").exists() and json.loads(text(out, "package.json"))["dependencies"] == {NAME: VERSION}
    assert ("RUN", "npm install --no-audit --no-fund") in steps(text(out, "Dockerfile")) and "package-lock" not in text(out, "Dockerfile") + text(out, ".dockerignore")
    guide = text(out, "GUIDE.md")
    assert word in guide and "잠금 파일(`package-lock.json`)이 없음" in guide and "```\nnpm install\n```" in guide and checked(out, defn, rows) == []


def test_versions_that_clash_stop_the_setup(tmp_path):
    err = 'npm error code ERESOLVE\nnpm error Found: react@19.2.3\nnpm error Could not resolve dependency:\nnpm error peer react@"^18.3.1" from react-dom@18.3.1\n'
    b = walk(box(tmp_path))
    b.npm = lambda *a: (1, "", err)
    with pytest.raises(ToolError, match=r"react-dom@18\.3\.1 는 react \^18\.3\.1 를 바라는데 react@19\.2\.3"):
        b.setup([PACK], no_example="없음")
    assert not (tmp_path / "fogmap-setup").exists()
    assert resolve.npm_together([("a", "1.0.0"), ("a", "2.0.0")], npm).state == "clash"


def test_the_node_of_the_image_is_this_pc_or_the_default(tmp_path, monkeypatch):
    out, defn, _ = made(tmp_path, monkeypatch, node=None)
    assert defn["container_node"] == resolve.NODE and f"FROM node:{resolve.NODE}-slim\n" in text(out, "Dockerfile")


# ---------- 파이썬과 함께 ----------

GLOBE = {"name": "globe.gl", "kind": "tool", "form": "library", "use": "씀", "package": {"registry": "npm", "name": "globe.gl", "version": "2.46.2", "origin": {"url": "https://registry.npmjs.org/globe.gl/2.46.2", "seen": "2026-12-30"}}}
HEAD = {"format": 10, "bundle": "b", "version": 1, "project": "p", "run": "r", "container_python": "3.12", "container_node": "26"}


def test_python_and_npm_make_two_images_told_apart_by_name():
    for lang, command in (("python", ["python", "files/example/example.py"]), ("node", ["node", "files/example/example.mjs"])):
        files = bundle.python_files(HEAD, [PY, GLOBE], {"command": command}) | bundle.npm_files(HEAD, [PY, GLOBE], {"command": command})
        assert {"requirements.txt", "package.json", "Dockerfile", "Dockerfile.node", ".dockerignore"} == set(files)
        python, node = steps(files["Dockerfile"]), steps(files["Dockerfile.node"])
        assert python[0][1] == "python:3.12-slim" and node[0][1] == "node:26-slim"
        ran = {"python": python, "node": node}
        assert json.loads(ran.pop(lang)[-1][1]) == command      # 예제는 그 말의 이미지에서만 돈다
        assert not any("files/example" in v for _, v in ran.popitem()[1])
        assert {"!requirements.txt", "!package.json"} < set(files[".dockerignore"].splitlines())
    services = bundle.parse_compose(bundle.compose_text(HEAD, [PY, GLOBE]))["services"]
    assert services == {"setup-python": {"build": "."}, "setup-node": {"build": {"context": ".", "dockerfile": "Dockerfile.node"}}}
    guide = "\n".join(bundle._box_guide(HEAD, [PY, GLOBE], None))
    assert "setup-python python 내파일.py" in guide and "setup-node node 내파일.mjs" in guide and "이미지에 넣지 않은 것" not in guide


def test_names_do_not_clash_and_keys_reach_both():
    taken = {"name": "Postgres", "kind": "tool", "run": {**RUN, "service": "setup-node"}}
    services = bundle.parse_compose(bundle.compose_text(HEAD, [{**PY, "keys": [{"name": "MY_KEY", "url": "https://k.example"}]}, GLOBE, taken]))["services"]
    assert set(services) == {"setup-python", "setup-node", "setup-node-2"} and services["setup-node"]["image"] == "postgres:18"
    assert services["setup-python"]["depends_on"] == {"setup-node": {"condition": "service_started"}}
    assert services["setup-python"]["environment"] == services["setup-node-2"]["environment"] == {"MY_KEY": "${MY_KEY}"}


# ---------- 잠금 파일의 검사 ----------

WANTED = {"globe.gl": "2.46.2"}
GOOD = resolve.clean_lock(raw(WANTED))


def test_a_real_shape_is_taken():
    lock = copy.deepcopy(GOOD)
    lock["packages"]["node_modules/globe.gl/node_modules/@a/b"] = place("@a/b", "1.0.0-beta.1", optional=True, os=["win32"], cpu=["x64"])
    lock["packages"]["node_modules/string-width-cjs"] = place("string-width", "4.2.3", name="string-width")      # 다른 이름으로 까는 것
    lock["packages"]["node_modules/x/node_modules/y"] = {"version": "1.0.0", "inBundle": True}
    assert resolve.npm_lock_problems(lock, WANTED) == []


@pytest.mark.parametrize("change", [
    lambda p: p["node_modules/globe.gl"].update(version="2.0.0"), lambda p: p[""].update(dependencies={"globe.gl": "^2.46.2"}), lambda p: p[""]["dependencies"].update(evil="1.0.0"),
    lambda p: p["node_modules/jsonwebtoken"].update(resolved="https://evil.example/jsonwebtoken-9.0.3.tgz"), lambda p: p["node_modules/jsonwebtoken"].update(resolved="git+ssh://git@github.com/a/b.git#1"),
    lambda p: p["node_modules/jsonwebtoken"].update(resolved="https://registry.npmjs.org/../x.tgz"), lambda p: p["node_modules/jsonwebtoken"].pop("integrity"), lambda p: p["node_modules/jsonwebtoken"].update(link=True),
    lambda p: p["node_modules/globe.gl"].update(name="other"), lambda p: p.pop("node_modules/globe.gl"), lambda p: p.update({"../x": place("x", "1.0.0")}), lambda p: p.update({"node_modules/x": place("x", "1.0.0; rm")}),
    lambda p: p["node_modules/jsonwebtoken"].update(deprecated="글"), lambda p: p.update({"node_modules/x": "글"}),
    # PR #712 검토 1: 공식 등록소에 있는 다른 꾸러미나 다른 판의 주소와 지문으로 바꾼 것
    lambda p: p["node_modules/globe.gl"].update({k: place("left-pad", "1.3.0")[k] for k in ("resolved", "integrity")}), lambda p: p["node_modules/globe.gl"].update(resolved=place("globe.gl", "2.45.0")["resolved"]),
    lambda p: p["node_modules/jsonwebtoken"].update(resolved=place("left-pad", "9.0.3")["resolved"]), lambda p: p["node_modules/jsonwebtoken"].update(resolved=place("@evil/jsonwebtoken", "9.0.3")["resolved"]),
    lambda p: p.update({"node_modules/a": place("b", "1.0.0")}), lambda p: p.update({"node_modules/globe.gl": {"version": "2.46.2", "inBundle": True}})])
def test_a_lock_that_would_install_something_else_is_refused(change):
    lock = copy.deepcopy(GOOD)
    change(lock["packages"])
    assert resolve.npm_lock_problems(lock, WANTED)


@pytest.mark.parametrize("bad", [[], 3, "글", None, True, {"a": 1}, {"a": ["1"]}, [1], [{"a": "1"}]])
@pytest.mark.parametrize("field", ["dependencies", "optionalDependencies", "peerDependencies", "peerDependenciesMeta", "engines", "os", "bin", "bundleDependencies", "version", "resolved", "integrity", "name", "optional"])
def test_wrong_types_are_told_as_problems_and_do_not_crash(field, bad):
    """PR #712 검토 1: 칸의 자료형이 틀리면 오류로 멈추지 않고 문제로 말한다"""
    fine = {"dependencies": (), "engines": ([],), "os": ([],), "bin": ("글",), "bundleDependencies": ([], True), "optional": (True,), "name": ()}.get(field, ())
    for at in ("", "node_modules/jsonwebtoken"):
        lock = copy.deepcopy(GOOD)
        lock["packages"][at][field] = bad
        if at and any(type(bad) is type(x) and bad == x for x in fine):
            assert resolve.npm_lock_problems(lock, WANTED) == []
        else:
            assert resolve.npm_lock_problems(lock, WANTED), (at, field, bad)


@pytest.mark.parametrize("lock", [None, [], 3, "글", {}, {"packages": []}, {"packages": {"": []}}, {"packages": {}}, {"packages": {"": {"dependencies": [1]}}}, {**GOOD, "lockfileVersion": "3"}, {**GOOD, "lockfileVersion": True}, {**GOOD, "extra": 1}])
def test_a_broken_lock_is_a_problem_not_a_crash(lock):
    assert resolve.npm_lock_problems(lock, WANTED)
    assert resolve.npm_together(list(WANTED.items()), lambda *a: (0, json.dumps(lock), "")).state == ("unseen" if not isinstance(lock, dict) or "extra" not in lock else "ok")


@pytest.mark.parametrize("prints, word", [({("globe.gl", "2.46.2"): SHA}, "지문은 등록소의 값과 같음"), ({("globe.gl", "2.46.2"): "sha1-x " + SHA}, "지문은 등록소의 값과 같음"),
                                          ({}, "맞대지 못함(globe.gl)"), (None, "맞대지 못함(globe.gl)"), ({("globe.gl", "2.46.2"): None}, "맞대지 못함(globe.gl)")])
def test_the_prints_of_the_chosen_are_held_against_the_registry(prints, word):
    got = resolve.npm_together(list(WANTED.items()), npm, prints)
    assert got.state == "ok" and word in got.told


def test_a_print_that_differs_from_the_registry_stops_the_setup(tmp_path):
    other = "sha512-" + "B" * 86 + "=="
    b = walk(box(tmp_path))
    b.npm, real = npm, b.web
    b.web = lambda method, url, *a, **k: (200, {**(real(method, url, *a, **k)[1] or {}), "dist": {"integrity": other}}) if "registry.npmjs.org" in url else real(method, url, *a, **k)
    with pytest.raises(ToolError, match="지문이 등록소의 값과 다름"):
        b.setup([PACK], no_example="없음")
    assert not (tmp_path / "fogmap-setup").exists()


@pytest.mark.parametrize("name", ["package.json", "package-lock.json", "Dockerfile", "docker-compose.yml"])
def test_a_changed_or_missing_file_is_caught(tmp_path, monkeypatch, name):
    out, defn, rows = made(tmp_path, monkeypatch)
    (out / name).write_text(text(out, name) + "\n", encoding="utf-8", newline="\n")
    assert any(name in p for p in checked(out, defn, rows))
    (out / name).unlink()
    assert any(name in p for p in checked(out, defn, rows))


def test_a_package_named_like_a_secret_is_not_a_secret_but_a_token_is():
    """jsonwebtoken 은 많이 쓰는 이름이다. {이름: 판}을 비밀 이름에 값을 넣은 것으로 보면 셋업이 통째로 막힌다"""
    said = bundle._json(resolve.package_json({"jsonwebtoken": "9.0.3"}))
    assert bundle._secret_hits(said) and bundle._hits_in("package.json", said) == [] and bundle._hits_in("GUIDE.md", said)
    assert bundle._hits_in("package-lock.json", said.replace("9.0.3", "https://me:pw@registry.example.org/x"))


@pytest.mark.parametrize("bad, said", [({"container_node": None}, "container_node"), ({"container_node": "26-slim\nRUN x"}, "container_node"), ({"npm_lock": {}}, "npm_lock"), ({"npm_lock": "x"}, "npm_lock")])
def test_a_definition_is_checked(tmp_path, monkeypatch, bad, said):
    _, defn, rows = made(tmp_path, monkeypatch)
    broken = {k: v for k, v in {**defn, **bad}.items() if v is not None}
    assert any(said in p for p in bundle.check_definition(broken, rows)[0])


def test_format_9_is_made_and_read_as_before(tmp_path, monkeypatch):
    _, defn, rows = made(tmp_path, monkeypatch)
    old = {k: v for k, v in defn.items() if k not in ("npm_lock", "container_node")} | {"format": 9}
    files, _ = bundle.make_files(old, rows, "record.jsonl")
    assert not {"package.json", "package-lock.json", "Dockerfile", ".dockerignore"} & set(files) and f"npm install {NAME}@{VERSION}" in files["GUIDE.md"] and "services: {}" in files["docker-compose.yml"]
    folder = tmp_path / "old"
    for name, body in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(body, encoding="utf-8", newline="\n")
    assert checked(folder, old, rows) == []


# ---------- npm 을 부르는 법 ----------

def test_npm_is_asked_without_installing_or_reading_the_users_settings(monkeypatch, tmp_path):
    asked = {}

    def run(ask, **k):
        asked.update(ask=ask, **k)
        with open(os.path.join(k["cwd"], "package.json"), encoding="utf-8") as f:
            asked["wanted"] = json.load(f)["dependencies"]
        with open(os.path.join(k["cwd"], "package-lock.json"), "w", encoding="utf-8") as f:
            json.dump(raw(asked["wanted"]), f)
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
    monkeypatch.setattr(resolve, "_outside", lambda n: str(tmp_path / n))
    monkeypatch.setattr(resolve.subprocess, "run", run)
    for name in ("NPM_CONFIG_REGISTRY", "npm_config__auth", "NODE_OPTIONS"):
        monkeypatch.setenv(name, "x")
    code, said, _ = resolve.run_npm(WANTED, 5)
    assert code == 0 and json.loads(said)["packages"][""]["dependencies"] == asked["wanted"] == WANTED
    assert {"--package-lock-only", "--ignore-scripts", "--registry=https://registry.npmjs.org/"} <= set(asked["ask"]) and any(x.startswith("--userconfig=") for x in asked["ask"])
    assert not {k.upper() for k in asked["env"]} & {"NPM_CONFIG_REGISTRY", "NPM_CONFIG__AUTH", "NODE_OPTIONS"} and not os.path.exists(asked["cwd"])


def test_no_npm_is_not_a_failure(monkeypatch):
    monkeypatch.setattr(resolve, "_outside", lambda n: None)
    assert resolve.run_npm(WANTED, 5) is None and resolve.node_here() is None
