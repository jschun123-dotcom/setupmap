"""논문 목록에서 받은 결과를 모든 조사가 나눠 쓰는 자리 (M04, 결정 077 끝의 ②).

자료는 CC0 라 저장하고 다시 쓸 수 있다(help.openalex.org/access/pricing, 2026-12-23 확인).
누가 물었는지와 검색어의 글은 적지 않는다. 검색어는 고르게 한 뒤 해시로만 남긴다.
"""
import datetime
import hashlib
import json
import logging

from ...db import Db, now, read, tx

KEEP = datetime.timedelta(days=30)
KEEP_NONE = datetime.timedelta(days=1)  # 0건은 하루만. 새 논문이 들어오면 달라진다
log = logging.getLogger(__name__)


def ask_hash(query: str, count: int) -> str:
    """대소문자, 낱말의 차례, 되풀이를 보지 않는다."""
    return hashlib.sha256(json.dumps([sorted(set(query.lower().split())), count], ensure_ascii=False).encode()).hexdigest()


def get(query: str, count: int) -> tuple[list[list], datetime.datetime] | None:
    """기한 안의 결과와 받은 때."""
    with read() as db:
        row = db.one("SELECT works, work_count, received_at FROM paper_search WHERE ask_hash = %s", ask_hash(query, count))
    if row is None or row["received_at"] <= now() - (KEEP if row["work_count"] else KEEP_NONE):
        return None
    return json.loads(row["works"]), row["received_at"]


def put(query: str, count: int, works: list[list]) -> None:
    """받자마자 따로 적는다. 뒤가 실패해도 쓴 몫을 버리지 않게. 적지 못해도 조사는 이어 간다."""
    key = ask_hash(query, count)
    try:
        with tx() as db:
            db.run("DELETE FROM paper_search WHERE ask_hash = %s", key)
            db.insert("paper_search", ask_hash=key, works=json.dumps(works, ensure_ascii=False), work_count=len(works), received_at=now())
    except Exception as e:  # 다른 작업자가 같은 것을 먼저 적은 때도 여기로 온다
        log.warning("논문 목록의 결과를 저장하지 못함(%s)", type(e).__name__)


def sweep(db: Db) -> None:
    db.run("DELETE FROM paper_search WHERE received_at <= %s OR work_count = 0 AND received_at <= %s", now() - KEEP, now() - KEEP_NONE)
