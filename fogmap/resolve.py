"""고른 파이썬 꾸러미의 판들이 한자리에 함께 깔릴 수 있는지, 깔지 않고 풀어 보기만 한다(이슈 #295).

    got = together([("fastapi", "0.168.4"), ("dbos", "3.9.0")], python="3.12")
    got.state   "ok" 함께 풀림 / "clash" 안 풀림(묶지 않음) / "unseen" 못 봄(uv 가 없음, 인터넷이 안 됨)
    got.pins    풀렸을 때 딸려 오는 것까지의 (이름, 판) 모두. got.better 여기서는 맞는 설치 파일이 없지만 모두 풀리는 다른 파이썬 판
    got.told    사람과 AI 에게 보일 한 줄. got.clash 부딪치는 (이름, 판)들, got.lower 낮추면 되는 (이름, 판)들

- uv(https://docs.astral.sh/uv/)의 pip compile 만 부른다. 깔지 않고, 꾸러미의 코드를 돌려 짓지도 않는다(--no-build). 새 파이썬도 받지 않는다.
- 나가는 것은 꾸러미 이름뿐이고 PyPI 에만 묻는다.
- 짓지 않고는 볼 수 없는 꾸러미가 있거나 uv 가 다른 까닭으로 실패하면 '안 풀림'이 아니라 '못 봄'이다.
- 어느 파이썬 판과 운영체제로 봤는지, 못 봤으면 무엇으로 보려 했는지 늘 적는다. "이 PC 의 파이썬"은 부른 쪽이 그 PC 에서 알아낸 판을 줄 때(mine)만 쓴다(이슈 #443).
- 그 파이썬에 맞는 설치 파일(wheel)이 없는 꾸러미는 이름을 말하고, 모두 풀리는 다른 파이썬 판을 찾아 권한다. 막지는 않는다(지을 도구가 있으면 깔릴 수 있음).
- 풀린다는 것은 판끼리 맞는다는 뜻이다. 실제로 깔리고 도는지는 보지 않는다.
쓰던 AI 안의 셋업(toolbox)과 웹의 셋업(m10_setups)이 함께 쓴다.
"""

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field

from .mytools import inside

SECONDS = 90          # 모두 합해. 넘으면 그때까지 안 것만 말한다
NO_ANSWER = "No solution found"
NOT_BUILT = re.compile(r"building source distributions is disabled|--no-build", re.I)
NO_WHEEL = re.compile(r"Wheels are required for `([^`]+)`")
PYTHONS = ("3.14", "3.13", "3.12", "3.11", "3.10")   # 다른 판을 권할 때 새것부터 풀어 보는 차례
NAME_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")
VERSION_RE = re.compile(r"[0-9][0-9A-Za-z.!+_-]*")
LOCK_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;]+)(?: *; *(.+))?")
PIN_RE = re.compile(r"(?m)^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)")


def _plain(name):
    return re.sub(r"[-_.]+", "-", name).lower()


@dataclass
class Together:
    state: str
    told: str
    clash: list = field(default_factory=list)
    lower: list = field(default_factory=list)
    pins: list = field(default_factory=list)
    better: str | None = None
    lock: dict | None = None


def run_uv(lines, python, seconds, universal=False):
    """(끝 코드, 표준 출력, 오류 글). uv 가 없으면 None. 시험이 바꿔 끼우는 자리. universal: 이 PC 만이 아니라 모든 운영체제에서 맞게(다른 것에는 조건을 붙임)"""
    uv = shutil.which("uv")
    # 윈도는 지금 폴더에서 먼저 찾는다. 받아 온 저장소에 든 프로그램을 돌리면 안 된다(mytools.graphics 와 같음)
    if not uv or not os.path.isabs(uv) or inside(os.getcwd(), uv):
        return None
    ask = [uv, "pip", "compile", "-", "--no-config", "--no-build", "--no-python-downloads", "--no-header", "--no-annotate", "--color", "never",
           "--default-index", "https://pypi.org/simple", *(["--universal"] if universal else []), *(["--python-version", python] if python else [])]
    # 사용자의 설정으로 다른 저장소에 묻지 않게 uv 의 환경 변수는 넘기지 않는다(캐시 자리만 남김)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("UV_") or k.upper() == "UV_CACHE_DIR"}
    with tempfile.TemporaryDirectory() as empty:         # 작업 폴더의 pyproject.toml 을 읽지 않게
        try:
            got = subprocess.run(ask, input="\n".join(lines) + "\n", capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 timeout=max(1, seconds), cwd=empty, env=env)
        except subprocess.TimeoutExpired:
            return 124, "", "시간 넘음"
        except OSError as e:
            return 127, "", type(e).__name__
    return got.returncode, got.stdout, got.stderr


def run_uv_everywhere(lines, python, seconds):
    return run_uv(lines, python, seconds, universal=True)


def everywhere(packages, python, uv=run_uv_everywhere):
    """딸려 오는 것까지의 [(이름, 판, 조건)]을 모든 운영체제에서 맞게. 윈도에서만 필요한 것(pywinpty 등)에는 조건이 붙어, 같은 파일을 컨테이너(리눅스)에서도 쓴다.
    풀지 못하면 None. together 가 '함께 풀림'이라고 한 뒤에만 부른다."""
    got = uv([f"{n}=={v}" for n, v in packages], python, SECONDS)
    if got is None or got[0] != 0:
        return None
    rows = [LOCK_RE.fullmatch(x.strip()) for x in got[1].splitlines() if x.strip() and not x.startswith("#")]
    if not rows or not all(rows):
        return None
    found = [(m[1], m[2], (m[3] or "").strip()) for m in rows]
    return None if lock_problems(found) else found      # 뜻을 다 알지 못하면 쓰지 않는다. 부른 쪽이 이 PC 의 목록으로 물러난다


# ---------- 조건(환경 마커) ----------
# requirements.txt 의 한 줄에 붙는 "; os_name == 'nt'" 같은 것. 문법은 PEP 508. pip 이 읽지 못하는 조건이나, 한 곳에서 두 판을 함께 요구하는 조건이 파일로 나가지 않게 본다

VERSION_KEYS = ("python_version", "python_full_version")      # implementation_version 은 넣지 않는다. PyPy 에서는 파이썬 판과 따로 움직여(7.3 과 3.11) 겹치는지 판단하지 못한다
TEXT_KEYS = ("os_name", "sys_platform", "platform_system", "platform_machine", "implementation_name", "platform_python_implementation")
TOKEN_RE = re.compile(r"""\s*(?:(\()|(\))|(===|==|~=|!=|<=|>=|<|>)|('[^'"\\]*'|"[^'"\\]*")|([A-Za-z_]+))""")
CONTROL_RE = re.compile("[\x00-\x1f\x7f\x85\u2028\u2029]")
NUMBER_RE = re.compile(r"\d+(?:\.\d+)*")
# 겹치는지 견줄 때 보는 곳. 이름 셋이 함께 정해지므로(FreeBSD 의 sys_platform 은 freebsd14 처럼 판까지 붙는다) 여기에 없는 값은 짐작해 짝짓지 않고, 판단하지 못한다고 본다
SYSTEMS = [("posix", "linux", "Linux"), ("posix", "darwin", "Darwin"), ("nt", "win32", "Windows"), ("posix", "emscripten", "Emscripten"), ("posix", "cygwin", "(cygwin)"),
           ("posix", "android", "Android"), ("posix", "ios", "iOS"), ("posix", "(그 밖)", "(그 밖)")]
MAKERS = [("cpython", "CPython"), ("pypy", "PyPy"), ("graalpy", "GraalVM"), ("(그 밖)", "(그 밖)")]
KNOWN = {"os_name": {"posix", "nt"}, "sys_platform": {x[1] for x in SYSTEMS}, "platform_system": {x[2] for x in SYSTEMS},
         "implementation_name": {x for pair in MAKERS for x in pair}, "platform_python_implementation": {x for pair in MAKERS for x in pair}}
MACHINES = ["x86_64", "AMD64", "arm64", "aarch64", "ARM64", "i686", "ppc64le", "s390x", "riscv64"]


class MarkerError(ValueError):
    pass


def marker(text):
    """조건 글 → (환경 → 참거짓, 쓰인 비교들 [(이름, 연산, 값)]). 문법이 틀리거나 뜻을 알 수 없는 것이면 MarkerError"""
    if CONTROL_RE.search(text):      # 따옴표 안의 줄바꿈도 requirements.txt 에서는 줄이 끊긴다
        raise MarkerError("줄바꿈이나 제어 글자가 있음")
    tokens, at = [], 0
    text = text.strip()
    while at < len(text):
        m = TOKEN_RE.match(text, at)
        if not m:
            raise MarkerError(f"읽을 수 없는 글자({at + 1}번째)")
        tokens.append((("(", ")", "op", "value", "word")[m.lastindex - 1], m[m.lastindex]))
        at = m.end()
    tokens.append(("end", ""))
    spot, used = [0], []

    def take(kind, *words):
        k, w = tokens[spot[0]]
        if k == kind and (not words or w in words):
            spot[0] += 1
            return w
        return None

    def either():
        parts = [both()]
        while take("word", "or"):
            parts.append(both())
        return parts[0] if len(parts) == 1 else lambda env: any(p(env) for p in parts)

    def both():
        parts = [one()]
        while take("word", "and"):
            parts.append(one())
        return parts[0] if len(parts) == 1 else lambda env: all(p(env) for p in parts)

    def side():
        if (v := take("value")) is not None:
            return None, v[1:-1]
        if (n := take("word", *VERSION_KEYS, *TEXT_KEYS)) is not None:
            return n, None
        raise MarkerError(f"조건의 이름도 따옴표로 묶은 값도 아님: {tokens[spot[0]][1] or '글의 끝'}")

    def one():
        if take("("):
            inner = either()
            if not take(")"):
                raise MarkerError("괄호가 닫히지 않음")
            return inner
        left = side()
        op = take("op") or take("word", "in") or ("not in" if take("word", "not") and take("word", "in") else None)
        if not op:
            raise MarkerError("견주는 말(==, <, in 등)이 없음")
        right = side()
        if (left[0] is None) == (right[0] is None):
            raise MarkerError("이름 하나와 값 하나를 견주어야 함")
        name, value, turned = (left[0], right[1], False) if left[0] else (right[0], left[1], True)
        used.append((name, op, value))
        return _compare(name, op, value, turned)

    got = either()
    if tokens[spot[0]][0] != "end":
        raise MarkerError(f"남는 글: {tokens[spot[0]][1]}")
    return got, used


def _numbers(text):
    out = [int(x) for x in text.split(".")]
    while len(out) > 1 and not out[-1]:
        out.pop()
    return tuple(out)


def _compare(name, op, value, turned):
    if op in ("in", "not in"):
        return lambda env: ((env[name] in value if not turned else value in env[name]) == (op == "in"))
    if name in TEXT_KEYS:
        if op not in ("==", "!="):
            raise MarkerError(f"{name}은 {op}로 견줄 수 없음")
        return lambda env: (env[name] == value) == (op == "==")
    star = value.endswith(".*") and op in ("==", "!=")
    plain = value[:-2] if star else value
    if not NUMBER_RE.fullmatch(plain) or op == "===" or op == "~=" and ("." not in plain or turned):
        raise MarkerError(f"{name}과 견줄 판이 아님: {op} {value}")
    if star:
        head = plain.split(".")
        return lambda env: ([*env[name].split("."), "0", "0"][:len(head)] == head) == (op == "==")
    if op == "~=":
        head = plain.split(".")[:-1]
        return lambda env: _numbers(env[name]) >= _numbers(plain) and [*env[name].split("."), "0", "0"][:len(head)] == head
    flip = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}
    test = {"==": lambda a, b: a == b, "!=": lambda a, b: a != b, "<": lambda a, b: a < b, ">": lambda a, b: a > b, "<=": lambda a, b: a <= b, ">=": lambda a, b: a >= b}[flip.get(op, op) if turned else op]
    return lambda env: test(_numbers(env[name]), _numbers(plain))


def places_for(*used):
    """견주는 데 나온 값과 그 바로 앞뒤를 모두 거치는 환경들. 두 조건이 함께 참인 곳이 있으면 이 가운데 하나에서 드러난다"""
    said = lambda name: [v for n, _, v in used if n == name]      # noqa: E731
    words = lambda name: [w for v in said(name) for w in (v, *re.split(r"[\s,|]+", v)) if w]      # noqa: E731
    pythons = {(3, n, p) for n in range(8, 17) for p in (0, 5)}
    for name in VERSION_KEYS:
        for v in said(name):
            if m := NUMBER_RE.match(v):
                a, b, c = (*map(int, m[0].split(".")), 0, 0)[:3]
                pythons |= {(a, b, c), (a, b, c + 1), (a, b + 1, 0), *([(a, b, c - 1)] if c else []), *([(a, b - 1, 99)] if b else [])}
    for os_name, sys_platform, system in SYSTEMS:
        for python in sorted(pythons):
            full = ".".join(map(str, python))
            for machine in dict.fromkeys([*MACHINES, *words("platform_machine"), "other"]):
                for name, shown in MAKERS:
                    yield {"os_name": os_name, "sys_platform": sys_platform, "platform_system": system, "platform_machine": machine, "implementation_name": name,
                           "platform_python_implementation": shown, "python_full_version": full, "python_version": f"{python[0]}.{python[1]}"}


def _unjudged(used):
    """표본에 없는 값. 그것이 든 조건은 다른 조건과 겹치는지 판단하지 못한다. 기계 종류는 운영체제와 모두 짝지어 보므로 어떤 값이든 된다"""
    return [v for n, _, v in used if n in KNOWN and any(w not in KNOWN[n] for w in re.split(r"[\s,|]+", v))]


def lock_problems(rows):
    """[(이름, 판, 조건)]의 문제들: 읽을 수 없는 조건, 한 곳에서 함께 요구되는 같은 꾸러미의 다른 판"""
    out, by_name = [], {}
    for name, version, condition in rows:
        try:
            got = marker(condition) if condition else (lambda env: True, [])
        except MarkerError as e:
            out.append(f"{name}의 조건을 읽을 수 없음({condition}): {e}")
            continue
        by_name.setdefault(_plain(name), []).append((name, version, *got))
    for same in by_name.values():
        for n, (name, version, holds, used) in enumerate(same):
            for _, other, also, more in same[n + 1:]:
                if version != other and (odd := _unjudged([*used, *more])):
                    out.append(f"{name}의 두 판({version}, {other})이 한 곳에서 함께 요구되는지 판단하지 못함({odd[0]}). 받지 않음")
                elif version != other and any(holds(env) and also(env) for env in places_for(*used, *more)):
                    out.append(f"{name}의 두 판({version}, {other})이 한 곳에서 함께 요구됨. 조건이 겹침")
    return out


# ---------- npm ----------

REGISTRY = "https://registry.npmjs.org/"
NODE = "24"      # 이 PC 의 Node.js 판을 모를 때 이미지에 쓰는 판(LTS)
NPM_NAME = r"(?:@[a-z0-9~-][a-z0-9._~-]*/)?[A-Za-z0-9._~-]+"
NPM_PLACE_RE = re.compile(rf"node_modules/{NPM_NAME}(?:/node_modules/{NPM_NAME})*")
NPM_VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.+-]+)?")
TEXTS = ("name", "version", "resolved", "integrity")
MAPS = ("dependencies", "optionalDependencies", "peerDependencies")
FLAGS = ("optional", "peer", "dev", "devOptional", "hasInstallScript", "inBundle")
LISTS = ("os", "cpu", "libc")
INTEGRITY_RE = re.compile(r"sha(?:512|1)-[A-Za-z0-9+/]+=*(?: sha(?:512|1)-[A-Za-z0-9+/]+=*)*")
# 잠금 파일에 남기는 칸. 까는 데 쓰이지 않는 것(funding, license)과 남이 적은 글(deprecated)은 뺀다
LOCK_KEYS = ("name", "version", "resolved", "integrity", "dependencies", "optionalDependencies", "peerDependencies", "peerDependenciesMeta", "optional", "peer", "dev", "devOptional",
             "engines", "os", "cpu", "libc", "bin", "hasInstallScript", "inBundle", "bundleDependencies")


def _outside(name):
    """PATH 의 프로그램의 온전한 자리. 지금 폴더(받아 온 저장소)의 것은 돌리지 않는다(run_uv 와 같음)"""
    found = shutil.which(name)
    return found if found and os.path.isabs(found) and not inside(os.getcwd(), found) else None


def node_here():
    """이 PC 의 Node.js 큰 판("26"). 없거나 모르면 None"""
    if not (node := _outside("node")):
        return None
    try:
        got = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10, cwd=os.path.dirname(node))
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.fullmatch(r"v(\d{1,3})\.\d+\.\d+\S*", got.stdout.strip())
    return m[1] if m and got.returncode == 0 else None


def run_npm(wanted, seconds):
    """{이름: 판} → (끝 코드, 잠금 파일의 글, 오류 글). 깔지 않고 꾸러미의 코드도 돌리지 않는다. npm 이 없으면 None. 시험이 바꿔 끼우는 자리."""
    npm, node = _outside("npm"), _outside("node")
    if not npm or not node:
        return None
    cli = os.path.join(os.path.dirname(npm), "node_modules", "npm", "bin", "npm-cli.js")
    start = [node, cli] if os.name == "nt" and os.path.isfile(cli) else [npm]      # 윈도의 npm.cmd 를 거치면 시간이 넘었을 때 안의 것이 남는다
    # 사용자의 설정(다른 등록소, 열쇠)은 읽지도 넘기지도 않는다. 캐시 자리만 남김
    env = {k: v for k, v in os.environ.items() if k.upper() != "NODE_OPTIONS" and (not k.upper().startswith("NPM_CONFIG_") or k.upper() == "NPM_CONFIG_CACHE")}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as at:
        empty, work = os.path.join(at, "empty"), os.path.join(at, "setup")
        os.mkdir(work)
        open(empty, "w").close()
        with open(os.path.join(work, "package.json"), "w", encoding="utf-8") as f:
            json.dump(package_json(wanted), f)
        try:
            got = subprocess.run([*start, "install", "--package-lock-only", "--ignore-scripts", "--no-audit", "--no-fund", "--no-update-notifier", "--loglevel=error",
                                  f"--registry={REGISTRY}", f"--userconfig={empty}", f"--globalconfig={empty}-global"],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=max(1, seconds), cwd=work, env=env)
        except subprocess.TimeoutExpired:
            return 124, "", "시간 넘음"
        except OSError as e:
            return 127, "", type(e).__name__
        try:
            with open(os.path.join(work, "package-lock.json"), encoding="utf-8") as f:
                return got.returncode, f.read(), got.stderr
        except OSError:
            return got.returncode or 1, "", got.stderr


def package_json(wanted):
    return {"name": "setup", "version": "1.0.0", "private": True, "dependencies": dict(sorted(wanted.items()))}


def _words(x):
    return isinstance(x, list) and all(isinstance(v, str) for v in x)


def _pairs(x):
    return isinstance(x, dict) and all(isinstance(v, str) for v in x.values())


def _shape_ok(x):
    """잠금 파일의 한 항목이 칸마다 정한 자료형인가. 값을 보기 전에 먼저 본다"""
    return isinstance(x, dict) and all(
        isinstance(v, str) if k in TEXTS else _pairs(v) if k in MAPS else isinstance(v, bool) if k in FLAGS else _words(v) if k in LISTS
        else _pairs(v) or _words(v) if k == "engines" else _pairs(v) or isinstance(v, str) if k == "bin" else isinstance(v, bool) or _words(v) if k == "bundleDependencies"
        else isinstance(v, dict) and all(isinstance(m, dict) and all(isinstance(b, bool) for b in m.values()) for m in v.values()) if k == "peerDependenciesMeta"
        else True for k, v in x.items())


def tarball(name, version):
    """공식 등록소에서 그 꾸러미 그 판의 주소. 다른 꾸러미의 주소를 적어 넣지 못하게 이것과 같은지 본다"""
    return f"{REGISTRY}{name}/-/{name.rpartition('/')[2]}-{version}.tgz"


def clean_lock(lock):
    """npm 이 만든 잠금 파일에서 까는 데 쓰는 칸만 남긴다. 꼴이 다르면 None"""
    if not isinstance(lock, dict) or not isinstance(lock.get("packages"), dict) or not all(isinstance(p, str) and _shape_ok(x) for p, x in lock["packages"].items()):
        return None
    root = package_json(lock["packages"].get("", {}).get("dependencies") or {})
    kept = {place: {k: x[k] for k in LOCK_KEYS if k in x} for place, x in lock["packages"].items() if place}
    return {"name": root["name"], "version": root["version"], "lockfileVersion": lock.get("lockfileVersion"), "requires": True,
            "packages": {"": {k: root[k] for k in ("name", "version", "dependencies")}, **kept}}


def npm_lock_problems(lock, wanted):
    """잠금 파일의 문제들: 고른 것과 다른 판, 공식 등록소가 아닌 자리, 모르는 칸. 고친 잠금 파일로 다른 것이 깔리지 않게"""
    if clean_lock(lock) is None or clean_lock(lock) != lock or lock["lockfileVersion"] != 3 or type(lock["lockfileVersion"]) is not int:
        return ["npm_lock 이 정한 꼴(package-lock.json 3판에서 까는 데 쓰는 칸만)이 아님"]
    out, places = [], lock["packages"]
    if places[""]["dependencies"] != wanted:
        out.append("npm_lock 의 맨 위에 적힌 것이 고른 npm 꾸러미와 다름")
    for name, version in wanted.items():
        got = places.get(f"node_modules/{name}", {})
        if got.get("version") != version or "name" in got:
            out.append(f"npm_lock 에 고른 꾸러미 {name} {version}이 그 판으로 들어 있지 않음")
    for place, x in places.items():
        if not place:
            continue
        if not NPM_PLACE_RE.fullmatch(place) or not isinstance(x.get("version"), str) or not NPM_VERSION_RE.fullmatch(x["version"]) or "name" in x and not re.fullmatch(NPM_NAME, str(x["name"])):
            out.append(f"npm_lock 의 이름이나 판의 꼴이 다름: {place[:80]}")
        elif x.get("inBundle") is True and "resolved" not in x and place.removeprefix("node_modules/") not in wanted:
            continue      # 다른 꾸러미의 tarball 안에 함께 든 것이라 따로 받지 않는다
        elif x.get("resolved") != tarball(x.get("name") or place.rpartition("node_modules/")[2], x["version"]):
            out.append(f"npm_lock 의 {place[:80]}이 공식 등록소에 있는 그 꾸러미, 그 판의 주소가 아님")
        elif not INTEGRITY_RE.fullmatch(x.get("integrity", "")):
            out.append(f"npm_lock 의 {place[:80]}에 지문이 없음")
    return out


def npm_together(packages, npm=run_npm, prints=None):
    """[(이름, 판)] → 함께 풀리는지와 잠금 파일. state 는 together 와 같다(ok, clash, unseen). prints: 등록소에서 따로 받은 {(이름, 판): 지문}"""
    wanted = dict(packages)
    if len(wanted) < len(set(packages)):
        return Together("clash", "npm 꾸러미 하나를 두 판으로 골랐음. 하나만 남길 것")
    got = npm(wanted, SECONDS)
    if got is None:
        return Together("unseen", "npm 꾸러미들이 함께 풀리는지 못 봄: npm 이 없음")
    code, text, err = got
    if code != 0 and "ERESOLVE" in err:
        found = re.search(r"Found: ([\w@./-]+)", err)
        peer = re.search(r"peer(?:Optional)? ([\w@./-]+)@\"([^\"\n]{1,60})\" from ([\w@./-]+)", err)
        why = f": {peer[3]} 는 {peer[1]} {peer[2]} 를 바라는데 {found[1]} 이 있음" if found and peer else ": " + ", ".join(f"{n} {v}" for n, v in wanted.items())
        return Together("clash", f"npm 꾸러미 판이 서로 부딪침{why}")
    try:
        lock = clean_lock(json.loads(text)) if code == 0 else None
    except ValueError:
        lock = None
    if lock is None or npm_lock_problems(lock, wanted):
        return Together("unseen", "npm 꾸러미들이 함께 풀리는지 못 봄: " + ("시간 넘음" if code == 124 else "npm 이 답하지 못함(인터넷이나 등록소)" if code else "npm 이 준 잠금 파일을 쓸 수 없음"))
    said = f"npm 꾸러미 판들이 함께 풀리는 것을 확인함(딸려 오는 것까지 {len(lock['packages']) - 1}개). 깔아 보지는 않음"
    unmatched = []
    for one in wanted.items():
        theirs = (prints or {}).get(one)
        if not isinstance(theirs, str) or not theirs.strip():
            unmatched.append(one[0])
        elif not set(theirs.split()) & set(lock["packages"][f"node_modules/{one[0]}"]["integrity"].split()):
            return Together("clash", f"npm 이 준 {one[0]} {one[1]}의 지문이 등록소의 값과 다름. 다른 것이 깔릴 수 있음")
    said += f". 고른 것의 지문을 등록소의 값과 맞대지 못함({', '.join(unmatched)})" if unmatched else ". 고른 것의 지문은 등록소의 값과 같음"
    return Together("ok", said, lock=lock)


def use_python(version):
    """안내의 python 대신 그 판으로 가상환경을 만드는 법 한 줄."""
    return f"파이썬 {version} 판으로 가상환경을 만들 것(윈도 py -{version} -m venv .venv, 맥과 리눅스 python{version} -m venv .venv)"


def together(packages, python=None, uv=run_uv, clock=time.monotonic, mine=False):
    """packages: [(이름, 판)]. 두 판이 함께 적힌 같은 이름도 그대로 부딪침으로 나온다.
    python: 사용자의 파이썬 판("3.14"). 모르면 이 도구가 도는 판으로 보고 그렇게 적는다. mine: 그 판을 이 PC 에서 알아냈는가."""
    pins = list(dict.fromkeys((str(n), str(v)) for n, v in packages))
    if not pins:
        return Together("ok", "함께 볼 파이썬 꾸러미가 없음")
    end = clock() + SECONDS
    system = {"Windows": "윈도", "Darwin": "맥", "Linux": "리눅스"}.get(platform.system(), platform.system())
    base = python or f"{sys.version_info[0]}.{sys.version_info[1]}"
    where = f"{'이 PC 의 ' if mine and python else ''}파이썬 {base}, {system} 기준" + ("" if python else ", 사용자의 파이썬 판은 모름")
    if bad := [n for n, v in pins if not NAME_RE.fullmatch(n) or not VERSION_RE.fullmatch(v)]:
        return Together("unseen", f"함께 풀리는지 못 봄: 이름이나 판의 꼴이 다름({', '.join(bad)}). 보려던 것은 {where}")
    unbuilt = []                           # 맞는 설치 파일이 없다고 나온 꾸러미

    def solve(lines, version=base):
        """True 풀림(글도 함께), False 안 풀림, None 모름."""
        if clock() >= end:
            return None, "시간 넘음"
        got = uv(lines, version, end - clock())
        if got is None:
            return None, "uv 가 없음"
        code, out, err = got
        if code == 0:
            return True, out
        if NO_ANSWER in err and not NOT_BUILT.search(err):
            return False, err
        unbuilt.extend(NO_WHEEL.findall(err))
        return None, "짓지 않고는 볼 수 없는 꾸러미가 있음" if NOT_BUILT.search(err) else "시간 넘음" if code == 124 else "uv 가 답하지 못함(인터넷이나 저장소)"

    def exact(some):
        return [f"{n}=={v}" for n, v in some]

    ok, text = solve(exact(pins))
    if ok:
        found = PIN_RE.findall(text)
        return Together("ok", f"꾸러미 판들이 함께 풀리는 것을 확인함({where}, 딸려 오는 것까지 {len(found)}개). 깔아 보지는 않음", pins=found)
    if ok is None and unbuilt:
        names = ", ".join(dict.fromkeys(unbuilt))
        other = next((v for v in PYTHONS if v != base and solve(exact(pins), v)[0]), None)
        return Together("unseen", f"꾸러미 판들이 함께 풀리는지 못 봄({where}). 여기에 맞는 설치 파일이 없는 꾸러미: {names}. 깔 때 소스에서 지어야 해서 멈출 수 있음. "
                        + (f"파이썬 {other} 기준으로는 모두 풀림. {use_python(other)}" if other
                           else "다른 파이썬 판에서도 모두 풀리는 것을 찾지 못함. 그 꾸러미를 다른 판이나 다른 것으로 바꾸는 것을 먼저 볼 것"), better=other)
    if ok is None:
        return Together("unseen", f"꾸러미 판들이 함께 풀리는지 못 봄: {text}. 보려던 것은 {where}")
    few = list(pins)                       # 하나씩 빼도 여전히 안 풀리면 그것은 상관없는 것이다
    for one in pins:
        rest = [p for p in few if p != one]
        if rest and solve(exact(rest))[0] is False:
            few = rest
    lower = []
    for n, v in few:
        good, text = solve([f"{n}<={v}", *exact(p for p in pins if p != (n, v))])
        found = good and next((x[2] for x in PIN_RE.finditer(text) if _plain(x[1]) == _plain(n)), None)
        if found and found != v:
            lower.append((n, found))
    names = ", ".join(f"{n} {v}" for n, v in few)
    said = (f"판이 서로 부딪침: {names}" if len(few) > 1 else f"혼자서도 풀리지 않음: {names}") + f"({where})"
    said += (". 낮추면 풀리는 판: " + " 또는 ".join(f"{n} {v}" for n, v in lower) + "(하나만 바꾸면 됨)" if lower
             else ". 하나만 낮춰서는 풀리는 판을 찾지 못함. 하나를 빼거나 다른 것으로 바꿀 것")
    return Together("clash", said, few, lower)
