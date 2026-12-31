"""예시 서비스를 출발점으로 (M02, 의도 1절, 결정 034, 점검 30번).

"이런 것처럼" 하고 준 주소를 열어 무엇을 하는 것인지와 무엇을 쓰는지만 뽑는다. 그 사실은 되묻기와 범위안 초안이 함께 본다.
- 준 주소 한 쪽만, 조사와 같은 예절(robots, 간격)로 연다. 깃허브 저장소면 README 와 의존성 파일도 읽는다.
- 사실("무엇을 쓰나")만 남긴다. 연 글, 코드, 그림은 남기지 않고, 길게 옮겨 적은 곳은 지운다. 제목과 하는 일에 섞여 온 분명한 비밀값도 지운다(결정 132).
- 쓰는 것의 이름은 연 글에 실제로 있을 때만 받는다. 못 열면 까닭을 남기고 예시 없이 이어 간다.
"""
import json
import logging

from pydantic import BaseModel

from ...db import Db, now
from ...integrations import llm
from ...integrations.sources import Blocked, Fetcher, asked, content, depfiles, github, page
from ...redact import names_only

MAX_EXAMPLES = 3
READ_TOKENS = 3000
MAX_USES = 20
FAILED = "열었지만 읽어 내지 못함"

INSTRUCTION = """example 은 사용자가 "이런 것처럼" 하고 준 서비스나 저장소에서 읽은 글, slots 는 찾는 자리다. 글에 적힌 사실만 뽑는다.
- does: 이것이 무엇을 하는지 네 말로 한두 문장. 글을 그대로 옮기지 않는다. 글에서 알 수 없으면 빈 글.
- uses: 이것이 쓰거나 바탕으로 삼았다고 글에 적힌 자료, 방법, 도구, 서비스. name 은 글에 적힌 이름 그대로, slot_id 는 slots 가운데 맞는 자리.
  글에 이름이 없는 것은 짐작해 적지 않는다. 광고나 다른 서비스 소개에 나온 이름은 빼고, 사람 이름도 적지 않는다."""

log = logging.getLogger(__name__)


class Use(BaseModel):
    name: str
    slot_id: int


class Reply(BaseModel):
    does: str
    uses: list[Use]


def look(urls: list[str], slots: list[dict]) -> list[dict]:
    """주소마다 읽은 사실 한 줄. DB 트랜잭션 밖에서 부른다. 예외를 내지 않는다."""
    urls = list(dict.fromkeys(u.strip() for u in urls if u.strip()))[:MAX_EXAMPLES]
    if not urls:
        return []
    fetcher = asked.ready()
    return [_look(fetcher, url, slots) for url in urls]


def _look(fetcher: Fetcher, url: str, slots: list[dict]) -> dict:
    row = {"url": url, "opened": False, "note": "", "does": None, "uses": []}
    try:
        title = github.read(fetcher, url) or page.read(fetcher, url)
    except Blocked as b:
        return row | {"note": b.reason[:500]}
    text, listed = _text(fetcher, url), _listed(fetcher, url)
    row |= {"opened": True, "note": names_only(title)[:500]}
    known = {s["slot_id"] for s in slots}
    try:
        got = llm.provider().ask("example_facts", INSTRUCTION, {"example": {"title": title, "text": text, "packages": listed},
                                                               "slots": slots}, Reply).data
    except llm.LlmError as e:
        log.warning("예시 서비스를 읽어 내지 못함: %s", type(e).__name__)
        return row | {"note": names_only(f"{FAILED} - {title}")[:500]}
    there = " ".join([title, text, *listed]).lower()
    uses = {u.name.strip().lower(): {"name": u.name.strip()[:100], "slot_id": u.slot_id} for u in got.uses
            if u.name.strip() and u.slot_id in known and u.name.strip().lower() in there}
    return row | {"does": names_only(content.own_words(got.does, text))[:1000] or None, "uses": list(uses.values())[:MAX_USES]}


def _text(fetcher: Fetcher, url: str) -> str:
    return content.read(fetcher, url, READ_TOKENS)[1]


def _listed(fetcher: Fetcher, url: str) -> list[str]:
    """깃허브 저장소면 의존성 파일에 적힌 이름들. 못 받아도 글만으로 이어 간다."""
    try:
        return depfiles.parse(depfiles.fetch(fetcher, url) or {}).packages[:60]
    except Blocked:
        return []


def save(db: Db, case_id: int, rows: list[dict]) -> None:
    for n, r in enumerate(rows, 1):
        db.insert("case_example", case_id=case_id, example_no=n, opened_at=now(),
                  **{**r, "uses": json.dumps(r["uses"], ensure_ascii=False)})


def of_case(db: Db, case_id: int) -> list[dict]:
    names = {s["slot_id"]: s["slot_name"] for s in db.all("SELECT slot_id, slot_name FROM taxonomy_slot")}
    return [{"url": r["url"], "opened": bool(r["opened"]), "note": r["note"], "does": r["does"],
             "uses": [{"name": u["name"], "slot": names.get(u["slot_id"], "")} for u in json.loads(r["uses"])]}
            for r in db.all("SELECT * FROM case_example WHERE case_id = %s ORDER BY example_no", case_id)]


def facts(rows: list[dict]) -> list[dict]:
    """언어 모델에 넘기는 모양. 열지 못했거나 읽어 낸 것이 없는 예시는 뺀다."""
    return [{"title": r["note"], "does": r["does"] or "", "uses": r["uses"]} for r in rows if r["does"] or r["uses"]]
