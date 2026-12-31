"""이미지에 든 조사 엔진 찾기 (research R-09). 판마다 폴더가 따로라 이름을 나눠 불러온다.

    engine_home.module("health")                 가장 앞에 적힌 판의 fogmap.health
    engine_home.folder("sd@<커밋>")              PYTHONPATH 로 줄 폴더
개발 PC 에는 engines/ 가 없어 저장소의 fogmap/ 을 그대로 쓴다.
"""
import importlib.util
import sys
from importlib import import_module
from pathlib import Path
from types import ModuleType

from ..api.errors import ApiError

HOME = Path("/app/engines")  # deploy/web/Dockerfile
LISTED = Path("/app/deploy/web/engines.txt")  # 줄 차례가 판의 차례다
REPO = Path(__file__).resolve().parents[5]


class NoEngineFiles(ApiError):
    status, code, message = 503, "no_engine", "이 조사 엔진 판의 파일이 이미지에 없습니다. 운영자에게 알려 주세요."


def folder(version_label: str) -> Path:
    """그 판의 fogmap 패키지가 든 폴더."""
    if HOME.is_dir():
        commit = version_label.removeprefix("sd@")
        found = HOME / commit
        if commit.isalnum() and (found / "fogmap" / "__init__.py").is_file():
            return found
        raise NoEngineFiles()
    if (REPO / "fogmap" / "__init__.py").is_file():
        return REPO
    raise NoEngineFiles()


def newest(name: str) -> ModuleType | None:
    """그 파일이 든 판 가운데 engines.txt 의 가장 뒤 것. 판과 상관없이 함께 쓰는 자료(볼 곳 목록)를 읽을 때. 없으면 None."""
    if not HOME.is_dir():
        return module(name) if (REPO / "fogmap" / f"{name}.py").is_file() else None
    return next((module(name, c) for c in _latest_first() if (HOME / c / "fogmap" / f"{name}.py").is_file()), None)


def latest() -> str:
    """이미지에 든 가장 뒤 판. 조사 건에 매이지 않은 기록(쓰던 AI 안에서 만든 것)을 읽을 때. 설치 파일의 도구와 같은 판이라야
    그 도구가 새로 적는 칸을 안다."""
    if not HOME.is_dir():
        return "sd@repo"
    found = next((c for c in _latest_first() if (HOME / c / "fogmap" / "__init__.py").is_file()), None)
    if found is None:
        raise NoEngineFiles()
    return f"sd@{found}"


def _latest_first() -> list[str]:
    listed = LISTED.read_text(encoding="utf-8").split() if LISTED.is_file() else sorted(p.name for p in HOME.iterdir())
    return listed[::-1]


def module(name: str, version_label: str | None = None) -> ModuleType:
    """판을 주지 않으면 아무 판이나(판과 상관없는 도구를 쓸 때)."""
    if version_label is None:
        labels = sorted(p.name for p in HOME.iterdir() if (p / "fogmap").is_dir()) if HOME.is_dir() else [""]
        if not labels:
            raise NoEngineFiles()
        version_label = labels[0]
    home = folder(version_label)
    alias = "fogmap_engine_" + (home.name if home != REPO else "repo")
    if alias not in sys.modules:
        spec = importlib.util.spec_from_file_location(alias, home / "fogmap" / "__init__.py",
                                                      submodule_search_locations=[str(home / "fogmap")])
        package = importlib.util.module_from_spec(spec)
        sys.modules[alias] = package
        spec.loader.exec_module(package)
    return import_module(f"{alias}.{name}")
