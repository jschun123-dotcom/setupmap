"""영어 이름 밑의 우리말 한 줄 (M08, 사람 요청 2026-12-23). 만들기, 저장하기, 읽기.

- 조사가 끝나 서가가 열린 뒤 뒤에서 한 묶음씩 채운다(worker/gloss_loop). 조사 시간은 늘지 않는다. 옛 조사는 [우리말로 보기]로 채운다(more).
- 같은 이름은 모든 조사가 나눠 쓴다. 그래서 묻는 자료에 구상을 넣지 않는다. 이름의 글도 남기지 않고 해시만 둔다.
- 받은 답은 gloss_rules.fault 를 지난 것만 쓴다. 못 쓰는 답이면 빈 글로 두고 TRIES 번까지만 묻는다. 그 뒤로는 원문만 보인다.
"""
import datetime
import hashlib
import logging

from pydantic import BaseModel

from ...api.errors import Conflict
from ...db import Db, now, read, tx
from ...db.connection import utc
from ...integrations import llm
from ..m01_accounts import settings
from ..m06_ledger import usage
from . import gloss_rules as rules

BATCH = 10  # 한 번에 묻는 이름
FRESH = datetime.timedelta(days=1)  # 조사가 끝난 뒤 저절로 채우는 동안. 시작값 [추론]
TRIES = 2
EDITION = 1  # 지시문이나 규칙을 크게 고치면 올린다. 앞에 저장한 것을 쓰지 않고 새로 만든다

TRANSLATE = """items 는 논문이나 자료의 영어 제목이다. 하나마다 그 분야를 모르는 사람이 읽을 우리말 제목을 ko 에 적는다.
- 적힌 뜻만 옮긴다. 설명, 평가, 제목에 없는 숫자와 이름은 넣지 않는다.
- 사람, 기관, 도구, 자료, 모델의 이름과 줄임말은 영어 글자 그대로 둔다. 소리 나는 대로 적지 않는다. 예: Astropy 를 아스트로파이로 적지 않는다.
- 문장이 아니라 제목처럼 명사로 끝낸다. n 은 받은 번호 그대로 적는다."""
DESCRIBE = """items 는 도구나 자료의 이름(name)과 그것을 소개한 한 줄(line)이다. 하나마다 그것이 무엇인지 ko 에 우리말 한마디로 적는다.
- 예: name 이 Astropy, line 이 Astronomy and astrophysics core library 이면 ko 는 '천문 자료를 다루는 기본 도구'.
- name 은 번역하지도 되풀이하지도 않는다. 소리 나는 대로 적지도 않는다.
- line 에 적힌 것만 쓴다. line 에 없는 숫자, 이름, 쓰임은 넣지 않는다. 모르면 ko 를 빈 글로 둔다.
- 마흔 글자 안쪽, 명사로 끝낸다. n 은 받은 번호 그대로 적는다."""

log = logging.getLogger(__name__)


class One(BaseModel):
    n: int
    ko: str


class Reply(BaseModel):
    items: list[One]


def _hash(name: str, how: str, url: str) -> str:
    """제목은 글이 같으면 같은 것. 도구와 자료는 이름이 같아도 다른 것일 수 있어 주소까지 본다."""
    return hashlib.sha256(f"{EDITION}\n{how}\n{' '.join(name.split())}\n{url if how == 'describe' else ''}".encode()).hexdigest()


def of_case(db: Db, case_id: int) -> tuple[dict[int, str], dict[int, dict]]:
    """(후보 → 우리말 한 줄, 후보 → 아직 만들 수 있는 것). 풀 것이 없거나 원문만 보이기로 한 것은 어느 쪽에도 없다."""
    asks: dict[int, dict] = {}
    for r in db.all("SELECT c.candidate_id, c.cand_name, e.title_line, e.page_url FROM candidate c JOIN research_event e ON e.candidate_id = c.candidate_id "
                    "WHERE c.case_id = %s AND e.event_kind IN ('collect','reopen') AND e.page_url IS NOT NULL ORDER BY e.event_id", case_id):
        name, line = r["cand_name"], r["title_line"] or ""
        if r["candidate_id"] not in asks and (how := rules.way(name, line, r["page_url"])):
            asks[r["candidate_id"]] = {"name": name, "line": line, "how": how, "hash": _hash(name, how, r["page_url"])}
    kept = _kept(db, {a["hash"] for a in asks.values()})
    done = {n: kept[a["hash"]]["gloss"] for n, a in asks.items() if a["hash"] in kept and kept[a["hash"]]["gloss"]}
    left = {n: {**a, "tries": tries} for n, a in asks.items() if n not in done and (tries := kept.get(a["hash"], {"tries": 0})["tries"]) < TRIES}
    return done, left


def _kept(db: Db, hashes: set[str]) -> dict[str, dict]:
    found, every = {}, sorted(hashes)
    for at in range(0, len(every), 500):
        some = every[at:at + 500]
        found |= {r["name_hash"]: r for r in db.all(f"SELECT name_hash, gloss, tries FROM name_gloss WHERE name_hash IN ({', '.join(['%s'] * len(some))})", *some)}
    return found


def in_turn(items: list[dict], left: dict[int, dict]) -> tuple[list[dict], bool]:
    """(만들 차례대로, 맨 앞이 고르거나 읽은 것인가). 고른 것, 읽은 것, 나머지. 한 번 물었던 것은 맨 뒤로. items 는 서가의 차례(read.items)."""
    ranked = sorted((i for i in items if i["candidate_id"] in left),
                    key=lambda i: (left[i["candidate_id"]]["tries"], 0 if i["selected"] else 1 if i["has_evidence"] else 2))
    return [left[i["candidate_id"]] for i in ranked], bool(ranked) and (ranked[0]["selected"] or ranked[0]["has_evidence"])


def batches(asks: list[dict]) -> list[list[dict]]:
    """푸는 법이 같은 것끼리 BATCH 개씩. 같은 이름은 한 번만."""
    once = list({a["hash"]: a for a in asks}.values())
    ways = {how: [a for a in once if a["how"] == how] for how in dict.fromkeys(a["how"] for a in once)}
    return [same[at:at + BATCH] for same in ways.values() for at in range(0, len(same), BATCH)]


def make(batch: list[dict]) -> bool:
    """한 묶음을 묻고 바로 저장한다. 저장했으면 참. DB 거래 밖에서 부른다. 모델에 닿지 않으면 LlmError 이고 아무것도 적지 않는다."""
    how = batch[0]["how"]
    items = [{"n": n, "name": a["name"], **({"line": rules.about(a["name"], a["line"])} if how == "describe" else {})} for n, a in enumerate(batch, 1)]
    try:
        said = {i.n: _tidy(i.ko) for i in llm.provider().ask("name_gloss", TRANSLATE if how == "translate" else DESCRIBE, {"items": items}, Reply).data.items}
    except llm.WrongShape:  # 물은 횟수는 센다. 같은 묶음을 끝없이 다시 묻지 않게
        said = {}
    rows = []
    for n, a in enumerate(batch, 1):
        why = "답 없음" if not said.get(n) else rules.fault(how, a["name"], a["line"], said[n])
        if why:
            log.info("우리말 풀이를 버림(%s, %s)", how, why)
        rows.append((a["hash"], "" if why else said[n], a["tries"] + 1))
    return _put(rows)


def _tidy(text: str) -> str:
    return " ".join(text.split()).strip("\"'“”‘’ ").rstrip(".")


def _put(rows: list[tuple[str, str, int]]) -> bool:
    """적지 못해도 부른 쪽은 이어 간다. 다른 조사가 같은 이름을 먼저 적은 때도 여기로 온다."""
    try:
        with tx() as db:
            for name_hash, gloss, tries in rows:
                db.run("DELETE FROM name_gloss WHERE name_hash = %s", name_hash)
                db.insert("name_gloss", name_hash=name_hash, gloss=gloss, tries=tries, made_at=now())
        return True
    except Exception as e:
        log.warning("우리말 풀이를 저장하지 못함(%s)", type(e).__name__)
        return False


def filling(db: Db, case_id: int) -> bool:
    """뒤에서 저절로 채우는 조사인가. 묶음을 만든 지 하루가 안 됐고 쓸 수 있는 양이 남은 것. 그보다 옛것은 [우리말로 보기]로 채운다."""
    made = db.scalar("SELECT MAX(created_at) FROM research_bundle WHERE case_id = %s", case_id)
    return made is not None and utc(made) > utc(now()) - FRESH and not spent(db, case_id)


def spent(db: Db, case_id: int) -> bool:
    limit = settings.number(db, "llm.case_token_max")
    return limit is not None and usage.of_case(db, case_id)["tokens"] >= limit


def more(case_id: int) -> int:
    """[우리말로 보기] 한 번에 한 묶음. 남은 수를 돌려준다. 0 이 될 때까지 화면이 다시 부른다."""
    with read() as db:
        left = of_case(db, case_id)[1]
    if left:
        if not make(batches(sorted(left.values(), key=lambda a: a["tries"]))[0]):  # 남은 수가 줄지 않아 끝없이 부르게 된다
            raise Conflict("우리말 풀이를 저장하지 못했습니다. 잠시 뒤 다시 눌러 주세요.")
        with read() as db:
            left = of_case(db, case_id)[1]
    return len(left)
