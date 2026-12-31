"""검사를 기다리는 부품을 하나씩 검사하고, 고정한 판을 하루에 한 번 다시 본다 (M10 → M11). 작업 루프가 부른다."""
import json
import logging
import time

from ...db import Db, read, tx
from ..m08_shelf import licenses
from ..m11_scan import fetchable
from ..m11_scan import service as scan
from . import blobs, scoring

RETRY_SECONDS = 300  # 돌지 못한 검사를 다시 해 보기까지. 바깥 서비스의 한도에 닿은 때가 많다
_later: dict[tuple[int, int], float] = {}
RECHECK_SECONDS = 24 * 3600  # 고정한 판의 취약점을 다시 묻는 사이. 취약점 목록은 날마다 늘어난다
_checked: dict[tuple[int, int], float] = {}

log = logging.getLogger(__name__)


def addresses(db: Db, candidate_id: int) -> list[str]:
    """그 후보 자신을 연 주소들. 먼저 연 것부터. 라이선스 모음은 다른 후보들의 주소를 담고 있어 설치하거나 검사할 것으로 보지 않는다."""
    return [r["page_url"] for r in db.all(
        "SELECT e.page_url FROM source_path p JOIN research_event e ON e.event_id = p.open_event_id "
        "JOIN candidate c ON c.candidate_id = p.candidate_id WHERE p.candidate_id = %s AND e.candidate_id = p.candidate_id AND e.event_kind = 'open' "
        "AND c.item_key NOT LIKE %s ORDER BY e.event_id", candidate_id, licenses.KEY + "%")]


def run_next() -> bool:
    """부품 하나를 검사했으면 참."""
    with read() as db:
        ready = [w for w in scan.waiting(db) if _later.get((w["setup_id"], w["candidate_id"]), 0) <= time.monotonic()]
        if not ready:
            part = None
        else:
            part = ready[0]
            urls = addresses(db, part["candidate_id"])
    if part is None:
        return watch_next()
    key = (part["setup_id"], part["candidate_id"])
    try:
        result = scan.examine(scan.best_address(urls))
        if not result.sbom.get("main"):  # 꾸러미가 아니면 쓰는 사람의 컴퓨터에서 받을 수 있는지
            result.sbom["fetch"] = fetchable.look(urls)
    except scan.NotRun as e:
        log.warning("셋업 %d 부품 %d 검사를 못 함: %s", *key, e)
        _later[key] = time.monotonic() + RETRY_SECONDS
        return True
    _later.pop(key, None)
    with tx() as db:
        still = db.one("SELECT p.included FROM setup_part p JOIN setup_version s ON s.setup_id = p.setup_id "
                       "WHERE p.setup_id = %s AND p.candidate_id = %s AND s.status = 'draft'", *key, lock=True)
        if still:
            ref = blobs.put(db, "application/json", json.dumps(result.sbom, ensure_ascii=False, sort_keys=True))
            scan.record(db, *key, result, ref)
            scoring.refresh(db, part["setup_id"])
    return True


def watch_next() -> bool:
    """고정한 가장 새 판의 부품 하나를 다시 본다. 취약점이 새로 나왔으면 불통과로 적고 갱신을 제안한다."""
    from . import proposals  # 제안이 이 파일의 addresses 를 쓴다

    with read() as db:
        due = next((r for r in db.all(
            "SELECT p.setup_id, p.candidate_id FROM setup_part p JOIN setup_version v ON v.setup_id = p.setup_id "
            "WHERE v.status = 'fixed' AND p.included = TRUE AND NOT EXISTS (SELECT 1 FROM setup_version w "
            "WHERE w.case_id = v.case_id AND w.status = 'fixed' AND w.version_no > v.version_no) "
            "AND NOT EXISTS (SELECT 1 FROM v_gate_g5_live g WHERE g.setup_id = p.setup_id AND g.candidate_id = p.candidate_id) "
            "ORDER BY p.setup_id, p.candidate_id")
            if _checked.get((r["setup_id"], r["candidate_id"]), 0) <= time.monotonic()), None)
        seen = due and scan.latest(db, due["setup_id"]).get(due["candidate_id"])
        sbom = json.loads(blobs.get(db, seen["sbom_ref"]) or "{}") if seen else {}
    if due is None:
        with tx() as db:
            return proposals.after_new_choice(db) is not None
    key = (due["setup_id"], due["candidate_id"])
    _checked[key] = time.monotonic() + RECHECK_SECONDS
    try:
        result = scan.recheck(sbom)
    except scan.NotRun as e:
        log.warning("셋업 %d 부품 %d 을 다시 보지 못함: %s", *key, e)
        _checked[key] = time.monotonic() + RETRY_SECONDS
        return True
    if result:
        with tx() as db:
            ref = blobs.put(db, "application/json", json.dumps(result.sbom, ensure_ascii=False, sort_keys=True))
            scan.record(db, *key, result, ref)
            scoring.refresh(db, key[0])
            proposals.after_failure(db, key[0])
    return True
