"""의존성 파일에서 "무엇을 쓰나"만 읽는다 (점검 26·30번). 파일의 글은 돌려주지도 적지도 않는다.

    parse({"pyproject.toml": 글, …})   → Used(언어, 프레임워크, 부품 이름)
    fetch(fetcher, 저장소 주소)          → GitHub 공개 저장소의 첫 폴더에 있는 의존성 파일들. 저장소 주소가 아니면 None
"""
import json
import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field

import yaml

from . import Blocked, Fetcher, github

PYTHON = ("pyproject.toml", "requirements.txt", "environment.yml", "Pipfile", "setup.cfg")
# 부품 이름까지는 읽지 않고 언어만 아는 파일
OTHER = {"go.mod": "Go", "Cargo.toml": "Rust", "Gemfile": "Ruby", "composer.json": "PHP", "pom.xml": "Java",
         "build.gradle": "Java", "build.gradle.kts": "Kotlin", "pubspec.yaml": "Dart", "Package.swift": "Swift"}
NAMES = (*PYTHON, "package.json", *OTHER)
# 이름이 조금 다른 같은 파일 → 읽는 법이 같은 이름. uv.lock 은 pyproject.toml 이 없을 때만 본다(딸린 것까지 다 적혀 있음)
ALIKE = ((re.compile(r"(?:[\w.-]*[-_.])?requirements[\w.-]*\.txt"), "requirements.txt"), (re.compile(r"environment\.yaml"), "environment.yml"),
         (re.compile(r"uv\.lock"), "uv.lock"))
ORDER = (*NAMES, "uv.lock")
MAX_TEXT = 200_000
MAX_FILES = 20
FRAMEWORKS = {"fastapi": "FastAPI", "django": "Django", "flask": "Flask", "streamlit": "Streamlit", "gradio": "Gradio",
              "torch": "PyTorch", "tensorflow": "TensorFlow", "next": "Next.js", "nuxt": "Nuxt", "react": "React", "vue": "Vue",
              "svelte": "Svelte", "@angular/core": "Angular", "express": "Express", "@nestjs/core": "NestJS",
              "react-native": "React Native", "electron": "Electron", "three": "three.js"}
_NAME = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


@dataclass
class Used:
    languages: list[str] = field(default_factory=list)
    packages: list[str] = field(default_factory=list)
    read: list[str] = field(default_factory=list)  # 읽어 낸 파일
    broken: list[str] = field(default_factory=list)  # 있지만 모양이 틀려 읽지 못한 파일

    @property
    def frameworks(self) -> list[str]:
        return [shown for name, shown in FRAMEWORKS.items() if name in {p.lower() for p in self.packages}]


def kind_of(name: str) -> str | None:
    """이 파일을 어떻게 읽나. 모르는 이름이면 None."""
    return name if name in NAMES else next((kind for like, kind in ALIKE if like.fullmatch(name)), None)


def parse(files: dict[str, str] | Iterable[tuple[str, str]]) -> Used:
    """파일 이름은 폴더를 뺀 것이고, 같은 이름이 여럿일 수 있다(폴더마다 하나). 모르는 이름은 넘어간다."""
    used, versions = Used(), []
    pairs = [(kind, name, text) for name, text in (files.items() if isinstance(files, dict) else files) if (kind := kind_of(name))]
    if any(kind == "pyproject.toml" for kind, _, _ in pairs):
        pairs = [p for p in pairs if p[0] != "uv.lock"]
    for kind, name, text in sorted(pairs, key=lambda p: ORDER.index(p[0])):
        try:
            language, packages = _read(kind, text)
        except (ValueError, TypeError, AttributeError, yaml.YAMLError, RecursionError):
            used.broken += [name] if name not in used.broken else []
            continue
        used.read += [name] if name not in used.read else []
        used.packages += [p for p in packages if p not in used.packages]
        versions.append(language)
    # "Python" 과 "Python 3.12" 가 함께 나오면 판이 있는 쪽 하나
    for language in versions:
        kind = language.split(" ")[0]
        same = next((x for x in used.languages if x.split(" ")[0] == kind), None)
        if same is None:
            used.languages.append(language)
        elif len(language) > len(same):
            used.languages[used.languages.index(same)] = language
    return used


def _read(name: str, text: str) -> tuple[str, list[str]]:
    if name in OTHER:
        return OTHER[name], []
    if name == "package.json":
        got = json.loads(text)
        kept, dev = got.get("dependencies") or {}, got.get("devDependencies") or {}
        return "TypeScript" if "typescript" in {**kept, **dev} else "JavaScript", list(kept)
    if name == "requirements.txt":
        return "Python", _lines(text.splitlines())
    if name == "environment.yml":
        items = (yaml.safe_load(text) or {}).get("dependencies") or []
        plain = [str(i) for i in items if isinstance(i, str)]
        pip = [str(p) for i in items if isinstance(i, dict) for p in i.get("pip") or []]
        python = next((p for p in plain if re.match(r"python\s*[=<>]", p)), "")
        return _python(python), _lines([p for p in plain if not re.match(r"(python|pip)\b", p)] + pip)
    if name == "setup.cfg":
        block = re.search(r"^install_requires\s*=(.*(?:\n[ \t]+.*)*)", text, re.M)
        return _python((re.search(r"^python_requires\s*=(.*)", text, re.M) or [""])[0]), _lines(block[1].splitlines() if block else [])
    got = tomllib.loads(text)
    if name == "uv.lock":
        mine = [p for p in got.get("package") or [] if {"virtual", "editable", "directory"} & set(p.get("source") or {})]
        return _python(str(got.get("requires-python") or "")), [d["name"] for p in mine for d in p.get("dependencies") or [] if "name" in d]
    if name == "Pipfile":
        return _python(str((got.get("requires") or {}).get("python_version") or "")), list(got.get("packages") or {})
    project = got.get("project") or {}
    poetry = ((got.get("tool") or {}).get("poetry") or {}).get("dependencies") or {}
    return (_python(str(project.get("requires-python") or poetry.get("python") or "")),
            _lines(project.get("dependencies") or []) + [p for p in poetry if p != "python"])


def _python(said: str) -> str:
    version = re.search(r"3\.\d+", said)
    return f"Python {version[0]}" if version else "Python"


def _lines(lines: list[str]) -> list[str]:
    """요구 줄에서 이름만. 다른 파일이나 주소를 가리키는 줄은 뺀다."""
    found = [m[1] for x in lines if not re.match(r"\s*(#|-|$)", x) and "://" not in x.split("#")[0] and (m := _NAME.match(x))]
    return list(dict.fromkeys(found))


def fetch(fetcher: Fetcher, url: str) -> dict[str, str] | None:
    """어떤 파일이 있는지 한 번 묻고, 있는 것만 받는다. 열지 못하면 Blocked. API 횟수를 다 썼으면 흔한 이름을 하나씩 물어 본다."""
    m = github.PAGE.fullmatch(url)
    if not m:
        return None
    try:
        listed = json.loads(fetcher.get(f"{github.API}/repos/{m[1]}/contents/", "application/vnd.github+json").text)
        have = {x["name"] for x in listed if x["type"] == "file"}
    except Blocked as b:
        if not b.limited:
            raise
        if found := _usual(fetcher, m[1]):
            return found
        raise
    except (ValueError, TypeError, KeyError):
        raise Blocked("blocked_rate", "사이트의 답을 읽을 수 없음", github.SITE) from None
    wanted = sorted((n for n in have if kind_of(n) and not (n == "uv.lock" and "pyproject.toml" in have)), key=lambda n: (ORDER.index(kind_of(n)), n))
    return {n: fetcher.get(f"{github.RAW}/{m[1]}/HEAD/{n}", "text/plain").text[:MAX_TEXT] for n in wanted[:MAX_FILES]}


def _usual(fetcher: Fetcher, repo: str) -> dict[str, str]:
    """목록 없이 흔한 이름만. 없는 것은 넘어가고, 없는 것인지 막힌 것인지 모르면 그만둔다."""
    found = {}
    for name in (*PYTHON, "package.json"):
        try:
            found[name] = fetcher.get(f"{github.RAW}/{repo}/HEAD/{name}", "text/plain").text[:MAX_TEXT]
        except Blocked as b:
            if not b.gone:
                raise
    return found


# --- 공개 프로젝트가 스스로 적은 도구 (근거 배지) ------------------------------------

SELF = "self:"
_OWN = re.compile(r"(?:@[\w.-]+/)?[A-Za-z0-9][\w.-]{0,199}")
LISTS = ("pyproject.toml", "requirements.txt", "package.json")  # conda 목록은 PyPI 와 이름이 달라 세지 않는다


def key(registry: str, name: str) -> str:
    """꾸러미 하나를 가리키는 열쇠. PyPI 는 대소문자와 - _ . 을 같게 본다(PEP 503)."""
    return f"{registry}:{re.sub(r'[-_.]+', '-', name).lower() if registry == 'pypi' else name}"


def tools_in(name: str, text: str) -> set[str]:
    """도구 목록 파일 하나에 적힌 꾸러미들. 저장소나 폴더에서 바로 받는 것은 이름이 같아도 다른 것일 수 있어 뺀다."""
    if name == "package.json":
        said = json.loads(text).get("dependencies") or {}
        return {key("npm", n) for n, version in said.items() if isinstance(version, str) and not re.search(r"[:/]", version)}
    if name == "requirements.txt":
        lines, elsewhere = text.splitlines(), set()
    else:
        got = tomllib.loads(text)
        tool = got.get("tool") or {}
        poetry = (tool.get("poetry") or {}).get("dependencies") or {}
        lines = [*((got.get("project") or {}).get("dependencies") or []),
                 *(n for n, v in poetry.items() if n != "python" and not (isinstance(v, dict) and {"git", "path", "url"} & set(v)))]
        elsewhere = {key("pypi", n) for n, v in ((tool.get("uv") or {}).get("sources") or {}).items()
                     if not (isinstance(v, dict) and "index" in v)}
    return {key("pypi", n) for n in _lines([x for x in lines if "/" not in re.split(r"[#;]", x)[0]])} - elsewhere


def own(name: str, text: str) -> set[str]:
    """첫 폴더의 도구 목록 파일에 이 저장소가 스스로 적은 자기 꾸러미의 이름. "self:pypi:torch" 처럼 적어, 쓰는 꾸러미와 섞이지 않는다."""
    try:
        if name == "package.json":
            said, registry = json.loads(text).get("name"), "npm"
        elif name == "pyproject.toml":
            got = tomllib.loads(text)
            said, registry = (got.get("project") or {}).get("name") or ((got.get("tool") or {}).get("poetry") or {}).get("name"), "pypi"
        else:
            return set()
    except (ValueError, TypeError, AttributeError, RecursionError):
        return set()
    return {f"{SELF}{key(registry, said)}"} if isinstance(said, str) and _OWN.fullmatch(said) else set()


def declared(fetcher: Fetcher, url: str) -> dict[str, str] | None:
    """그 공개 저장소의 첫 폴더에 있는 도구 목록에 적힌 것 → 적힌 파일. 하나도 읽어 내지 못하면 None(쓰지 않는다고 세지 않는다).
    저장소 API 는 키 없이 한 시간 60번까지라 쓰지 않고 파일을 바로 묻는다."""
    m = github.PAGE.fullmatch(url)
    found: dict[str, str] = {}
    mine: dict[str, str] = {}
    for name in LISTS if m else ():
        try:
            text = fetcher.get(f"{github.RAW}/{m[1]}/HEAD/{name}", "text/plain").text
            found = {**dict.fromkeys(tools_in(name, text), name), **found}
            mine |= dict.fromkeys(own(name, text), name)
        except Blocked as b:
            if not b.gone:
                return None  # 일부만 읽고 "안 씀"으로 세지 않는다
        except (ValueError, TypeError, AttributeError, RecursionError):
            return None
    return {**found, **mine} if found else None
