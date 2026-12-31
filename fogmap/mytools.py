"""작업하던 폴더에서 "무엇을 쓰나"만 읽는다(결정 076). 이 PC 안에서만 돌고 어디에도 보내지 않는다.

    look(폴더)  → 언어, Python 판, 프레임워크, 도구와 깔린 판, 그래픽카드, 읽은 파일
    told(알아낸 것) → 사람에게 보일 글

- 도구 목록 파일(pyproject.toml 등)과 폴더 안 가상환경의 꾸러미 이름만 본다. 다른 파일과 .env 는 열지 않는다.
- 폴더 밖은 읽지 않는다. 바로 가기(링크)로 밖을 가리키는 것과, 밖에 둔 가상환경도 열지 않는다.
- 그래픽카드는 파일이 아니라 드라이버의 명령(nvidia-smi 등)에 묻는다. 작업 폴더 안에 있는 같은 이름의 프로그램은 돌리지 않는다.
파일 이름과 읽는 법은 웹의 service/backend/.../sources/depfiles.py 와 같게 둔다(tests/test_mytools.py 가 이름을 견준다).
"""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tomllib

OTHER = {"go.mod": "Go", "Cargo.toml": "Rust", "Gemfile": "Ruby", "composer.json": "PHP", "pom.xml": "Java", "build.gradle": "Java",
         "build.gradle.kts": "Kotlin", "pubspec.yaml": "Dart", "Package.swift": "Swift"}
NAMES = ("pyproject.toml", "requirements.txt", "environment.yml", "environment.yaml", "Pipfile", "setup.cfg", "package.json", "uv.lock", *OTHER)
REQUIREMENTS = re.compile(r"(?:[\w.-]*[-_.])?requirements[\w.-]*\.txt")
FRAMEWORKS = {"fastapi": "FastAPI", "django": "Django", "flask": "Flask", "streamlit": "Streamlit", "gradio": "Gradio", "torch": "PyTorch",
              "tensorflow": "TensorFlow", "next": "Next.js", "nuxt": "Nuxt", "react": "React", "vue": "Vue", "svelte": "Svelte",
              "@angular/core": "Angular", "express": "Express", "@nestjs/core": "NestJS", "react-native": "React Native", "electron": "Electron", "three": "three.js"}
NOT_MINE = {"node_modules", "venv", "env", "site-packages", "__pycache__", "dist", "build", "target", "vendor", "Pods", "fogmap-runs", "fogmap-setup"}
DEPTH, MAX_FILES, MAX_BYTES = 3, 20, 800_000
SHOWN = 30
_NAME = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def key(name):
    """꾸러미 이름을 견주는 꼴(대소문자, - _ . 를 가리지 않음)."""
    return re.sub(r"[-_.]+", "-", name).lower()


def inside(root, path):
    root, path = os.path.normcase(os.path.realpath(root)), os.path.normcase(os.path.realpath(path))
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _walk(root):
    """(도구 목록 파일들, 가상환경 폴더들). 얕은 곳부터."""
    files, envs, todo = [], [], [("", 0)]
    while todo:
        at, level = todo.pop(0)
        try:
            entries = sorted(os.scandir(os.path.join(root, at)), key=lambda e: e.name)
        except OSError:
            continue
        for e in entries:
            path = f"{at}{e.name}"
            if e.is_symlink() or not inside(root, e.path):
                continue
            if e.is_dir(follow_symlinks=False):
                if os.path.isfile(os.path.join(e.path, "pyvenv.cfg")):
                    envs.append(path)
                elif level < DEPTH and e.name not in NOT_MINE and not e.name.startswith("."):
                    todo.append((path + "/", level + 1))
            elif e.name in NAMES or REQUIREMENTS.fullmatch(e.name) or e.name == ".python-version":
                files.append(path)
    have = set(files)
    return [f for f in files if not (f.endswith("uv.lock") and f[:-7] + "pyproject.toml" in have)][:MAX_FILES], envs


def _lines(lines):
    """요구 줄에서 이름만. 다른 파일이나 주소를 가리키는 줄은 뺀다."""
    return [m[1] for x in lines if isinstance(x, str) and not re.match(r"\s*(#|-|$)", x) and "://" not in x.split("#")[0] and (m := _NAME.match(x))]


def _python(said):
    m = re.search(r"3\.\d+", str(said or ""))
    return m[0] if m else None


def _read(name, text):
    """(언어, 적힌 Python 판, 꾸러미 이름들)"""
    if name in OTHER:
        return OTHER[name], None, []
    if name == ".python-version":
        return None, _python(text), []
    if name == "package.json":
        got = json.loads(text)
        kept, dev = got.get("dependencies") or {}, got.get("devDependencies") or {}
        return "TypeScript" if "typescript" in {**kept, **dev} else "JavaScript", None, list(kept)
    if name.startswith("environment."):              # 꾸러미 하나로 만들려고 YAML 읽개를 쓰지 않는다. 목록 줄만 본다
        block = re.search(r"^dependencies\s*:(.*?)(?=^\S|\Z)", text, re.M | re.S)
        items = [m[1].strip("\"' ") for m in re.finditer(r"^\s*-\s*([^#\n]+)", block[1] if block else "", re.M)]
        items = [i.rpartition("::")[2] for i in items if not i.endswith(":")]
        return "Python", next((_python(i) for i in items if re.match(r"python\s*[=<>]", i)), None), [n for n in _lines(items) if n not in ("python", "pip")]
    if name == "setup.cfg":
        block = re.search(r"^install_requires\s*=(.*(?:\n[ \t]+.*)*)", text, re.M)
        asked = re.search(r"^python_requires\s*=(.*)", text, re.M)
        return "Python", _python(asked and asked[1]), _lines(block[1].splitlines() if block else [])
    if name.endswith(".txt"):
        return "Python", None, _lines(text.splitlines())
    got = tomllib.loads(text)
    if name == "Pipfile":
        return "Python", _python((got.get("requires") or {}).get("python_version")), list(got.get("packages") or {})
    if name == "uv.lock":
        mine = [p for p in got.get("package") or [] if {"virtual", "editable", "directory"} & set(p.get("source") or {})]
        return "Python", _python(got.get("requires-python")), [d["name"] for p in mine for d in p.get("dependencies") or [] if "name" in d]
    project, poetry = got.get("project") or {}, ((got.get("tool") or {}).get("poetry") or {}).get("dependencies") or {}
    return ("Python", _python(project.get("requires-python") or poetry.get("python")),
            _lines(project.get("dependencies") or []) + [p for p in poetry if p != "python"])


def _installed(root, env):
    """(그 가상환경의 Python 판, 꾸러미 → 판). 폴더 이름만 읽고 아무것도 돌리지 않는다."""
    home, version, found = os.path.join(root, env), None, {}
    try:
        with open(os.path.join(home, "pyvenv.cfg"), encoding="utf-8", errors="replace") as f:
            version = next((m[1] for line in f if (m := re.match(r"version(?:_info)?\s*=\s*(\d+\.\d+(?:\.\d+)?)", line))), None)
    except OSError:
        pass
    places = [os.path.join(home, "Lib", "site-packages")]
    if os.path.isdir(lib := os.path.join(home, "lib")):
        places += [os.path.join(lib, n, "site-packages") for n in sorted(os.listdir(lib)) if n.startswith("python")]
    for place in places:
        if os.path.isdir(place) and inside(root, place):
            for n in os.listdir(place):
                if m := re.fullmatch(r"(.+?)-([^-]+)\.dist-info", n):
                    found[key(m[1])] = m[2]
    return version, found


def graphics(root, which=shutil.which, run=subprocess.run):
    """그래픽카드 이름들. 찾지 못하면 빈 목록."""
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        return ["Apple 칩에 든 그래픽"]
    for command, args in (("nvidia-smi", ["--query-gpu=name", "--format=csv,noheader"]), ("rocm-smi", ["--showproductname", "--csv"])):
        path = which(command)
        # 윈도는 지금 폴더에서 먼저 찾는다. 받아 온 저장소에 든 프로그램을 돌리면 안 된다
        if not path or not os.path.isabs(path) or inside(root, path) or inside(os.getcwd(), path):
            continue
        try:
            got = run([path, *args], capture_output=True, text=True, timeout=10, cwd=os.path.dirname(path))
        except (OSError, subprocess.SubprocessError):
            continue
        if got.returncode == 0 and got.stdout.strip():
            return [x.strip() for x in got.stdout.splitlines() if x.strip()][:8] if command == "nvidia-smi" else ["AMD 그래픽카드"]
    return []


def _tool_env(env):
    """이 도구가 도는 가상환경이 uvx 가 잠깐 만든 것이면 그 자리, 사용자가 켠 것이면 None.

    uvx 는 UV 를 남기고 VIRTUAL_ENV 는 자기 것으로 바꾸지 않는다(uv 0.13.7 에서 잼). uv run 은 둘 다 남긴다."""
    if sys.prefix == sys.base_prefix or not env.get("UV"):
        return None
    on = env.get("VIRTUAL_ENV")
    return None if on and inside(on, sys.prefix) else sys.prefix


def _runs(path):
    """셸이 고를 파일인가. 윈도에는 실행 권한이 없고, 스토어의 python 은 exists 로 보이지 않아 lexists 로 본다."""
    return not os.path.isdir(path) and (os.path.lexists(path) if os.name == "nt" else os.access(path, os.X_OK))


def python_here(root, env=None, run=subprocess.run):
    """이 PC 에서 도는 파이썬의 (판, 명령). ("3.14", "python")이나 python 이 없으면 ("3.14", "python3"). 셋업 안내가 그 명령으로 가상환경을 만든다. 모르면 (None, None).

    uvx 로 돌면 PATH 맨 앞이 이 도구의 가상환경이라 건너뛴다. 사용자가 켠 가상환경은 건너뛰지 않는다. 작업 폴더 안의 것은 돌리지 않고 가상환경의 판 글만 읽는다."""
    env = os.environ if env is None else env
    path = env.get("PATH") or ""
    own = _tool_env(env)
    for name in ("python", "python3"):
        files = [name + end for end in ((".exe", ".bat", ".cmd") if os.name == "nt" else ("",))]
        found = next((os.path.join(at, file) for at in path.split(os.pathsep) if os.path.isabs(at) and not (own and inside(own, at))
                      for file in files if _runs(os.path.join(at, file))), None)
        if not found:
            continue
        if any(inside(at, os.path.dirname(found)) for at in (root, os.getcwd())):
            version = _installed(root, os.path.dirname(os.path.dirname(found)))[0]
        else:
            try:
                got = run([found, "--version"], capture_output=True, text=True, timeout=10, cwd=os.path.dirname(found))
                version = got.stdout if got.returncode == 0 else None
            except (OSError, subprocess.SubprocessError):
                version = None
        if version := _python(version):
            return version, name
    return None, None


def look(root, env=None, gpu=graphics):
    env = os.environ if env is None else env
    files, envs = _walk(root)
    languages, versions, names, read, broken = [], [], [], [], []
    for path in files:
        full, name = os.path.join(root, *path.split("/")), path.rpartition("/")[2]
        try:
            if os.path.getsize(full) > MAX_BYTES:
                raise ValueError
            with open(full, encoding="utf-8-sig") as f:
                language, version, found = _read(name, f.read())
        except (OSError, ValueError, TypeError, AttributeError, RecursionError):
            broken.append(path)
            continue
        read.append(path)
        languages += [language] if language and language not in languages else []
        versions += [version] if version else []
        names += [n for n in found if key(n) not in {key(x) for x in names}]
    installed, python = {}, None
    for one in envs:
        version, found = _installed(root, one)
        python = python or version
        installed = {**found, **installed}
    if (python or versions) and "Python" not in languages:
        languages.insert(0, "Python")
    active = env.get("VIRTUAL_ENV") or env.get("CONDA_PREFIX")
    return {"languages": languages, "python": python or (versions[0] if versions else None),
            "frameworks": [shown for n, shown in FRAMEWORKS.items() if n in {x.lower() for x in names}],
            "tools": {n: installed.get(key(n)) for n in names}, "graphics": gpu(root),
            "read": read, "broken": broken, "envs": envs, "outside_env": bool(active and not inside(root, active))}


def told(found):
    """사람에게 보일 글. 아는 것만 적고, 못 찾은 것은 못 찾았다고 적는다."""
    tools = [f"{n} {v}" if v else n for n, v in found["tools"].items()]
    rest = len(tools) - SHOWN
    out = [f"- 언어: {', '.join(found['languages']) or '찾지 못함'}",
           f"- Python: {found['python'] or '찾지 못함'}" + (f" (가상환경 {', '.join(found['envs'])})" if found["envs"] else ""),
           f"- 프레임워크: {', '.join(found['frameworks']) or '찾지 못함'}",
           f"- 쓰는 도구: {', '.join(tools[:SHOWN]) or '찾지 못함'}" + (f" 그 밖에 {rest}개" if rest > 0 else ""),
           f"- 그래픽카드: {', '.join(found['graphics']) or '찾지 못함(드라이버가 없으면 있어도 보이지 않음)'}",
           f"- 읽은 파일: {', '.join(found['read']) or '없음'}"]
    if found["broken"]:
        out.append(f"- 모양이 틀리거나 너무 커서 읽지 못한 파일: {', '.join(found['broken'])}")
    if found["outside_env"]:
        out.append("- 켜져 있는 가상환경은 이 폴더 밖에 있어 열지 않음")
    return "\n".join(out)
