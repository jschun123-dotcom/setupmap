"""셋업의 세 층 (결정 066): 범용 → 분야 → 프로젝트. 층은 자료 파일이다.

    general.json        어느 프로젝트에나. 이미지로 미리 만들어 둔다(deploy/base/)
    domains/<분야>.json  그 분야에서 거의 늘 쓰는 것. 분야를 더할 때는 이 폴더에 파일 하나를 더하고 코드는 고치지 않는다
    screen.json         편집 화면(JupyterLab). 층이 아니라 내려받는 셋업에만 따로 깐다. 체험이 쓰는 범용 이미지가 무거워지지 않게
    프로젝트             그 조사에서만 고른 것. 셋업마다 고른 부품으로 만든다

판과 해시는 scripts/layers.py 가 고정한다. 고른 부품이 앞의 두 층에 있으면 검사도 그 층의 판으로 한다(m11_scan).
"""
import json
import re
from pathlib import Path

HOME = Path(__file__).parent
IMAGE = "my-namespace/fogmap-base"  # deploy/ci/service.gitlab-ci.yml 의 base-build 가 짓는다. 창고에 없고 서버에만 있다
BLANK = "python:3.12-slim"  # 범용 이미지의 바탕이자, 범용 이미지가 없을 때 돌아갈 곳
NODE = "node:22-slim"  # 노드 부품을 까는 이미지
PROJECT = {"layer": "project", "title": "프로젝트", "explain": "이 조사에서 고른 것. 맨 위에 더함"}


def plain(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def general() -> dict:
    return _read(HOME / "general.json")


def domains() -> list[dict]:
    return [_read(p) for p in sorted((HOME / "domains").glob("*.json"))]


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def text(layer: dict) -> str:
    return json.dumps(layer, ensure_ascii=False, indent=1) + "\n"


def installer() -> str:
    return (HOME / "install.py").read_text(encoding="utf-8")


def fitter() -> str:
    """프로젝트 층을 화면 없는 판과 CPU 판으로 바꿔 까는 글. 체험과 내려받는 셋업이 함께 쓴다."""
    return (HOME / "fit.py").read_text(encoding="utf-8")


def image() -> str:
    return f"{IMAGE}:{general()['version']}"


def pinned(name: str) -> str | None:
    """앞의 두 층에 있는 부품이면 고정된 판."""
    found = _find(name)
    return found and found[1]


def _find(name: str) -> tuple[dict, str] | None:
    for layer in (general(), *domains()):
        for p in layer["locked"]:
            if p["name"] == plain(name):
                return layer, p["version"]
    return None


def place(package: dict | None) -> dict:
    """부품 하나가 놓일 층과 까닭. package: registry · name · version(검사 전이면 없음)"""
    if package is None:
        return {"layer": "none", "title": "직접 받음", "why": "파이썬이나 노드 꾸러미가 아니라 저절로 깔지 않음"}
    if package["registry"] == "pypi" and (found := _find(package["name"])):
        layer, version = found
        if package.get("version") in (None, version):
            said = next((p for p in layer["packages"] if p["name"] == plain(package["name"])), None)
            why = f"{said['does']}. {said['why']}" if said else "이 층의 다른 부품이 쓰는 것이라 함께 들어 있음"
            return {"layer": layer["layer"], "title": layer["title"], "why": why}
        return {**_project(), "why": f"{layer['title']} 층에는 {version} 판이 있고 고른 판은 {package['version']} 이라 따로 더함"}
    return {**_project(), "why": "범용과 분야 층에 없어 이 조사의 몫으로 더함"}


def _project() -> dict:
    return {k: PROJECT[k] for k in ("layer", "title")}


def picked(packages: list[dict]) -> list[dict]:
    """고른 파이썬 꾸러미들의 이름 · 판 · 해시. 두 부품이 같은 꾸러미면 하나."""
    found = {plain(p["name"]): {"name": p["name"], "version": p["version"], "sha256": p.get("sha256") or []}
             for p in packages if p["registry"] == "pypi"}
    return [found[n] for n in sorted(found)]


def plan(packages: list[dict], fields: frozenset[str] = frozenset()) -> list[dict]:
    """고른 파이썬 부품들로 만든 층들, 아래부터. 범용은 늘 있고, 분야 층은 그 분야의 조사이거나(fields) 거기 든 부품을 하나라도 골랐을 때 통째로 든다."""
    if not any(p["registry"] == "pypi" for p in packages):
        return []
    at = {plain(p["name"]): place(p)["layer"] for p in packages if p["registry"] == "pypi"}
    rest = [p for p in picked(packages) if at[plain(p["name"])] == "project"]
    return [general(), *(d for d in domains() if d["layer"] in {*at.values(), *fields}),
            *([{**PROJECT, "locked": rest}] if rest else [])]


def screen_files() -> dict[str, str]:
    """편집 화면을 까는 파일들. screen.txt 는 화면의 자리에, kernel.txt 는 고른 부품이 깔리는 파이썬에."""
    screen = _read(HOME / "screen.json")

    def lines(packages: list[dict]) -> str:
        return "".join(f"{p['name']}=={p['version']}" + "".join(f" --hash=sha256:{h}" for h in p["sha256"]) + "\n" for p in packages)

    return {"screen.txt": lines(screen["locked"]), "kernel.txt": lines([p for p in screen["locked"] if p["name"] in screen["kernel"]]),
            "start.py": (HOME / "start.py").read_text(encoding="utf-8")}


PIP = "pip install -q --no-cache-dir --disable-pip-version-check --root-user-action=ignore --no-deps --require-hashes"
SCREEN = f"""# 편집 화면(JupyterLab). 제 자리(/opt/screen)에 따로 깔아 고른 부품과 판이 부딪치지 않음. 코드는 고른 부품이 깔린 파이썬으로 돎
COPY screen.txt kernel.txt /opt/fogmap/
RUN python -m venv /opt/screen \\
 && /opt/screen/bin/{PIP} -r /opt/fogmap/screen.txt \\
 && /opt/screen/bin/jupyter labextension disable "@jupyterlab/apputils-extension:announcements" \\
 && {PIP} -r /opt/fogmap/kernel.txt \\
 && python -m ipykernel install --prefix /usr/local"""
# start.py 가 work 폴더의 주인으로 바꿔 돌아서 USER 를 적지 않는다
START = """COPY start.py /opt/fogmap/
ENV HOME=/tmp USER=fogmap SHELL=/bin/bash JUPYTER_PATH=/usr/local/share/jupyter
WORKDIR /setup/work
CMD ["python", "/opt/fogmap/start.py"]"""


def dockerfile(layers: list[dict], npm: list[str] = []) -> str:
    """내려받는 셋업의 이미지. 층마다 한 단계라 프로젝트 부품만 바꾸면 맨 위만 다시 짓는다. 범용 층까지는 deploy/base/Dockerfile 과 같다.
    프로젝트 층만 fit.py 로 깐다. 앞의 두 층은 우리가 고른 것이라 바꿀 것이 없다.
    npm: 이름@판. 다른 단계에서 깔아 /setup/node_modules 로 옮긴다. work 폴더의 코드가 위로 올라가며 거기서 찾는다."""
    node = ["# 노드 부품", f"FROM {NODE} AS node",
            "RUN " + json.dumps(["npm", "install", "--no-audit", "--no-fund", "--prefix", "/setup", *npm])] if npm else []
    out = ["# 안개지도 셋업. 아래부터 범용, 분야, 편집 화면, 프로젝트", *node, f"FROM {BLANK}", "COPY install.py /opt/fogmap/"]
    mine = [x for x in layers if x["layer"] == PROJECT["layer"]]
    for layer in layers:
        if layer not in mine:
            out += [f"# {layer['title']}: {layer['explain']}", f"COPY {layer['layer']}.json /opt/fogmap/",
                    f"RUN python /opt/fogmap/install.py /opt/fogmap/{layer['layer']}.json"]
    out.append(SCREEN)
    for layer in mine:
        out += [f"# {layer['title']}: {layer['explain']}", "# 그래픽카드로 돌리려면 cpu 를 gpu 로", "ARG TORCH=cpu",
                f"COPY fit.py {layer['layer']}.json /opt/fogmap/", f"RUN python /opt/fogmap/fit.py /opt/fogmap/{layer['layer']}.json"]
    if npm:
        out += ["# 노드 부품과 노드", "COPY --from=node /usr/local/bin/node /usr/local/bin/", "COPY --from=node /setup/node_modules /setup/node_modules"]
    return "\n".join([*out, START]) + "\n"
