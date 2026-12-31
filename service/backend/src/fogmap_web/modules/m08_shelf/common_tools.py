"""이번에 본 공개 프로젝트 여럿이 함께 쓰는 꾸러미를 라이브러리 후보로 (결정 074의 6). 셋업에 설치할 것이 생기게 한다.

언어 모델의 판정이 아니라 규칙으로 고른다. PyPI 에 실제로 있는 것만이고, 파이썬에 딸려 오는 것, 시험과 꾸미기 도구, 다른 꾸러미를
깔면 따라오는 밑바닥 꾸러미는 뺀다. 두 곳만 써도 후보가 되면 웹 서비스의 뼈대가 섞여(결정 072 끝) 이렇게 고른다.
- 저장소마다 이번 목적과 맞는 만큼 무게를 준다. 가장 잘 맞는 저장소가 1 이고, 쓴 곳의 무게를 더해 ENOUGH 가 되어야 한다.
- 범용과 분야 층에 없는 것을 앞에 둔다. 층에 있는 것은 고르지 않아도 셋업에 든다.
- 웹과 화면의 뼈대는 구상이 웹이나 화면을 말할 때만 맨 뒤에 둔다. DB 와 계정의 뼈대는 저장이나 로그인까지 말할 때만이다.
"""
import hashlib
import re
import sys
from collections.abc import Callable

from ... import layers
from ...db import Db
from ..m04_collect.record import item_key
from . import project_use

FEWEST = 2  # 이만큼의 프로젝트가 함께 써야 후보가 된다
ENOUGH = 1.0  # 쓴 곳들의 무게를 더한 값. 가장 잘 맞는 저장소의 절반쯤 맞는 곳 둘이면 된다. 시작값 [추론]
MOST = 8  # 한 조사에서 올리는 수. 근거 자료 없는 시작값 [추론]
NOT_FOUND = "공개 프로젝트가 함께 쓰는 꾸러미를 PyPI 에서 확인하지 못함: "
RENAMED = {"sklearn": "scikit-learn", "tensorflow-gpu": "tensorflow", "tensorflow-cpu": "tensorflow", "opencv": "opencv-python", "bs4": "beautifulsoup4"}
HELPERS = frozenset("""pytest pytest-cov pytest-mock pytest-asyncio pytest-xdist nose tox nox coverage hypothesis mock codecov
black ruff flake8 pylint mypy isort autopep8 yapf pre-commit bandit pyright pycodestyle pydocstyle
sphinx sphinx-rtd-theme mkdocs mkdocs-material nbsphinx numpydoc furo
jupyter jupyterlab notebook ipython ipykernel ipywidgets nbconvert nbformat jupyter-client jupyter-core
pip setuptools wheel build twine hatchling poetry poetry-core flit setuptools-scm versioneer cython uv virtualenv
six certifi urllib3 idna chardet charset-normalizer kiwisolver cycler pyparsing python-dateutil pytz tzdata packaging typing-extensions
zipp importlib-metadata importlib-resources markupsafe attrs cffi pycparser decorator traitlets wcwidth colorama fonttools
contourpy threadpoolctl joblib filelock fsspec absl-py werkzeug click itsdangerous blinker platformdirs pluggy iniconfig exceptiongroup tomli
future enum34 futures dataclasses contextlib2 pathlib2 typing""".split())
WEB = frozenset("""fastapi uvicorn starlette flask flask-cors django djangorestframework django-cors-headers gunicorn waitress hypercorn quart sanic
tornado aiohttp httpx websockets python-multipart jinja2 streamlit gradio dash nicegui""".split())
STORE = frozenset("""alembic sqlalchemy sqlmodel flask-sqlalchemy flask-migrate psycopg psycopg2 psycopg2-binary asyncpg aiosqlite pymysql mysqlclient
mysql-connector-python pymongo motor redis celery peewee tortoise-orm email-validator passlib bcrypt python-jose pyjwt flask-login
pydantic-settings""".split())
SAYS_WEB = (re.compile("웹|화면|대시보드|(?<!인)사이트|홈페이지|브라우저|앱"), frozenset("web website webapp dashboard browser frontend ui app".split()))
SAYS_STORE = (re.compile("저장(?!소)|로그인|회원|계정|데이터베이스"), frozenset("database db sql login account accounts signup".split()))
_STANDARD = {n.lower().replace("_", "-") for n in sys.stdlib_module_names}


def _says(text: str, words: tuple[re.Pattern[str], frozenset[str]]) -> bool:
    return bool(words[0].search(text)) or bool(words[1] & set(re.findall(r"[a-z]+", text.lower())))


def ranked(lists: dict[str, dict[str, str]], near: dict[str, int], purpose: str) -> list[tuple[str, dict[str, str]]]:
    """올릴 꾸러미와 그것을 적은 곳 {저장소: 목록 파일}, 앞선 것부터. near: 저장소가 이번 목적과 맞는 정도, purpose: 사람이 적은 구상."""
    where: dict[str, dict[str, str]] = {}
    for url, tools in lists.items():
        for key, file in tools.items():
            registry, _, name = key.partition(":")
            name = RENAMED.get(name, name)
            if registry == "pypi" and name not in HELPERS and name not in _STANDARD:
                where.setdefault(name, {}).setdefault(url, file)
    web = _says(purpose, SAYS_WEB)
    barred = (frozenset() if web else WEB) | (frozenset() if web and _says(purpose, SAYS_STORE) else STORE)
    best = max((near.get(url, 0) for url in lists), default=0) or 1
    weight = {name: sum(near.get(url, 0) for url in at) / best for name, at in where.items()}
    good = [name for name, at in where.items() if name not in barred and len(at) >= FEWEST and weight[name] >= ENOUGH]
    good.sort(key=lambda name: (name in WEB | STORE, layers.pinned(name) is not None, -weight[name], -len(where[name]), name))
    return [(name, where[name]) for name in good[:MOST]]


def waiting(db: Db, case_id: int, close: Callable[[str], int], purpose: str) -> dict | None:
    """아직 후보로 올리지 않은 꾸러미 하나: name · seen · used · pages(그것을 적은 목록 파일의 주소). close: 이름과 한 줄이 목적과 맞는 정도."""
    lists = project_use.lists(db, case_id)
    lines = project_use.lines(db, case_id)
    made = db.scalar("SELECT COUNT(*) FROM research_event WHERE case_id = %s AND event_kind = 'collect' AND page_url LIKE %s", case_id, page("%"))
    if made >= MOST:  # 첫 단계와 마치기 앞에서 두 번 고르므로 한 조사의 수를 함께 센다
        return None
    top = dict(ranked(lists, {url: close(lines.get(url, "")) for url in lists}, purpose))
    have = {r["item_key"] for r in db.all("SELECT item_key FROM candidate WHERE case_id = %s", case_id)}
    failed = {r["reason"] for r in db.all("SELECT reason FROM research_event WHERE case_id = %s AND event_kind = 'blocked_rate' AND reason LIKE %s",
                                          case_id, NOT_FOUND + "%")}
    name = next((n for n in top if item_key(n, page(n)) not in have and not {NOT_FOUND + n, unnamed(n)} & failed), None)
    return name and {"name": name, "seen": len(lists), "used": len(top[name]),
                     "pages": sorted(f"{url.rstrip('/')}/blob/HEAD/{file}" for url, file in top[name].items())}


def unnamed(name: str) -> str:
    """이름을 적지 않고 다시 올리지 않게 하는 까닭 글. 그 꾸러미의 저장소가 평가에서 막은 곳일 때 쓴다."""
    return f"{NOT_FOUND}{hashlib.sha256(name.encode()).hexdigest()[:12]}"


def page(name: str) -> str:
    return f"https://pypi.org/project/{name}/"
