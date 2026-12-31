"""셋업의 첫 작업 예제 (M10, 결정 047): 고른 꾸러미로 이 프로젝트의 가장 작은 일을 한 번 하는 짧은 코드.

언어 모델이 쓴다. 체험이 그것을 돌리고(worker/trial_runner) 내려받는 묶음에도 같은 코드를 넣는다. 꾸러미가 바뀌면 새로 쓴다.
진짜 자료를 받지 않고 코드가 만든 작은 연습 자료를 쓴다. 코드는 체험 파드 안에서만 돌고, 이 서버에서는 읽기만 한다.
"""
import ast
import hashlib
import json
import logging

from pydantic import BaseModel, Field

from ... import settings as env
from ...db import Db, now, read, tx
from ...integrations import llm
from ..m01_accounts import guest, settings
from ..m06_ledger import usage
from ..m11_scan import service as scan
from . import blobs, compose

CODE_LIMIT = 8000
LANGUAGE = {"pypi": "python", "npm": "node"}
FILE = {"pypi": "example.py", "npm": "example.mjs"}

INSTRUCTION = """inputs 는 만들고 싶은 것, packages 는 그것을 위해 골라 이미 깔아 둔 꾸러미와 고른 이유다. 이 프로젝트의 첫 작업을 한 번 해 보는 짧은 예제 코드를 쓴다.
- code: language 의 파일 하나. node 면 ES 모듈(import)이다. packages 와 표준 라이브러리만 쓰고, 꾸러미 가운데 이 일의 중심이 되는 것을 꼭 실제로 부른다.
- 자료는 코드 안에서 작게 만든다. 만들고 싶은 것의 자료와 모양이 같게 하고, 난수를 쓰면 씨앗을 고정한다. 네트워크, 화면 창, 입력 받기, 환경 변수를 쓰지 않는다. 파일은 임시 폴더에만 쓴다. 1분 안에 끝난다.
- 마지막에 결과를 JSON 객체 한 줄로 표준 출력에 찍는다. 값은 수로, 이름은 영어 소문자와 _ 로 한다.
- expect: 그 결과에서 일이 제대로 됐다면 꼭 지켜질 칸과 범위. 코드가 심어 둔 답에서 셈할 수 있는 것만 적는다. 모르면 넓게 잡는다.
- title: 무엇을 해 보는지 한 줄. explain: 어떤 연습 자료로 무엇을 하고 결과를 어떻게 읽는지 두세 문장. 둘 다 처음 보는 사람이 읽는 쉬운 말로 쓴다.
- packages 로 할 수 있는 뜻 있는 첫 작업이 없으면 possible=false 로 하고 code 는 빈 글로 둔다."""

# 체험 화면을 여는 길이 켜져 있을 때만 덧붙인다(m12_trials/access.py)
VIEW = """
- 결과를 눈으로 보면 좋은 일이면 작업 폴더 아래 view 폴더를 만들고(이미 있어도 됨) 거기에만 그림 파일이나 view/index.html 을 쓴다. 브라우저도 네트워크가 막혀 있으니 HTML 에 필요한 스크립트는 모두 파일 안에 넣는다(plotly 면 include_plotlyjs=True). 볼 것이 없으면 만들지 않는다."""

log = logging.getLogger(__name__)


class Expect(BaseModel):
    key: str
    min: float
    max: float


class Reply(BaseModel):
    possible: bool
    title: str
    explain: str
    code: str
    expect: list[Expect]


class Example(BaseModel):
    """파일로 두는 모양."""
    setup_id: int  # 다른 셋업과 같은 파일이 되지 않게(지울 때 함께 지워지지 않게)
    registry: str
    title: str
    explain: str
    code: str
    expect: list[Expect] = Field(min_length=1)


def mark(packages: dict[str, list[tuple[str, str]]]) -> str:
    """꾸러미 묶음의 표시. 체험의 Job 이름에도 든다."""
    return hashlib.sha256(json.dumps(packages, sort_keys=True).encode()).hexdigest()[:8]


def get(db: Db, setup_id: int, package_mark: str) -> Example | None:
    ref = db.scalar("SELECT body_ref FROM setup_example WHERE setup_id = %s AND package_mark = %s", setup_id, package_mark)
    body = blobs.get(db, ref)
    return Example.model_validate_json(body) if body else None


def ensure(setup_id: int) -> None:
    """지금 꾸러미의 예제가 없으면 하나 쓴다. 못 쓰면 없는 채로 두고, 체험은 설치 확인만 한다. 트랜잭션 밖에서 부른다."""
    from . import bundle

    with read() as db:
        setup = compose.get(db, setup_id)
        case_id, packages = setup["case_id"], bundle.wanted(db, setup_id)
        if scan.closed(db, setup_id) or not packages or get(db, setup_id, mark(packages)) or _over_limit(db, case_id):
            return
        registry = "pypi" if "pypi" in packages else "npm"
        # 두 부품이 같은 꾸러미일 수 있다
        parts = {p["package"]["name"]: p for p in bundle.packages(db, setup_id) if p["package"] and p["package"]["registry"] == registry}
        asked = {"inputs": {r["field"]: r["value"] for r in db.all(
                     "SELECT field, value FROM case_input WHERE case_id = %s ORDER BY field", case_id)},
                 "language": LANGUAGE[registry],
                 "packages": [{"name": p["package"]["name"], "version": p["package"]["version"], "slot": p["slot_name"],
                               "reason": p["reason"] or ""} for p in parts.values()]}
        owner = db.scalar("SELECT owner_user_id FROM research_case WHERE case_id = %s", case_id)
    try:
        guest.take(owner, "rework")
    except guest.Spent:
        return  # 예제 없이도 내려받을 수 있다
    made = None
    with llm.meter() as used:
        try:
            made = _checked(setup_id, registry, llm.provider().ask("first_example", INSTRUCTION + (VIEW if env.load().trial_view == "on" else ""), asked, Reply).data)
        except llm.LlmError as e:
            log.warning("셋업 %d 의 첫 작업 예제를 쓰지 못함: %s", setup_id, type(e).__name__)
    with tx() as db:
        usage.add(db, case_id, used)
        if made and not get(db, setup_id, mark(packages)):
            db.insert("setup_example", setup_id=setup_id, package_mark=mark(packages),
                      body_ref=blobs.put(db, "application/json", made.model_dump_json()), created_at=now())


def _checked(setup_id: int, registry: str, got: Reply) -> Example | None:
    """돌려 볼 만한 모양인가. 파이썬은 문법까지 본다(실행하지 않음)."""
    try:
        if not got.possible or not got.code.strip() or len(got.code) > CODE_LIMIT or not got.expect:
            return None
        if registry == "pypi":
            ast.parse(got.code)
    except (SyntaxError, ValueError):
        return None
    return Example(setup_id=setup_id, registry=registry, title=got.title.strip()[:200], explain=got.explain.strip()[:1000],
                   code=got.code, expect=got.expect)


def _over_limit(db: Db, case_id: int) -> bool:
    limit = settings.number(db, "llm.case_token_max")
    return limit is not None and usage.of_case(db, case_id)["tokens"] >= limit


def verdict(example: Example, said: str) -> list[str]:
    """예제가 찍은 글의 마지막 JSON 객체가 기대와 다른 점. 비면 기대대로."""
    result = None
    for line in said.splitlines():
        try:
            found = json.loads(line) if line.startswith("{") else None
        except ValueError:
            continue
        result = found if isinstance(found, dict) else result
    if result is None:
        return ["결과를 찍지 않음"]
    wrong = []
    for e in example.expect:
        value = result.get(e.key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            wrong.append(f"{e.key} 값이 없음")
        elif not e.min <= value <= e.max:
            wrong.append(f"{e.key} 가 {value:g}, 기대는 {e.min:g}" + ("" if e.min == e.max else f"~{e.max:g}"))
    return wrong


def drop(db: Db, case_id: int) -> None:
    """예제에는 구상에서 온 말이 들어 있다. 보관 기한이 지나면 지운다."""
    for r in db.all("SELECT x.setup_id, x.body_ref FROM setup_example x JOIN setup_version v ON v.setup_id = x.setup_id "
                    "WHERE v.case_id = %s", case_id):
        blobs.drop(db, r["body_ref"])
        db.run("DELETE FROM setup_example WHERE setup_id = %s", r["setup_id"])
