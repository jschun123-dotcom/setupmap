"""고정된 셋업의 갱신 제안 (M10, FR-067). 바뀌는 자리만 담고, 받아들이면 새 판을 고정한다. 앞 판의 부품과 파일은 그대로다.

제안이 생기는 때는 둘이다(작업 루프가 봄, scans.py).
- 바깥 변화: 고정한 뒤에 부품에서 취약점이 나옴 → 같은 자리의 다른 후보. 없으면 빼기
- 더 나은 근거: 같은 조사 건에서 선택을 새로 확정함 → 자리마다 하나씩 바뀐 것
"""
import json

from ...api.errors import Conflict, NotFound
from ...db import Db, read, tx
from ..m11_scan import service as scan
from . import blobs, bundle, compose, scans, scoring

Change = tuple[int, int | None, int | None]  # (자리, 옛 후보, 새 후보)

SLOT_PARTS = ("SELECT p.candidate_id, c.slot_id FROM setup_part p JOIN candidate c ON c.candidate_id = p.candidate_id "
              "WHERE p.setup_id = %s AND p.included = TRUE ORDER BY p.candidate_id")


def of_setup(db: Db, setup_id: int) -> list[dict]:
    rows = db.all("SELECT proposal_id, reason, status FROM update_proposal WHERE setup_id = %s ORDER BY proposal_id", setup_id)
    return [{**r, "changes": [{"slot": c["slot_name"], "old_name": c["old_name"] or "없음", "new_name": c["new_name"] or "빼기"}
                              for c in db.all(
        "SELECT t.slot_name, o.cand_name AS old_name, n.cand_name AS new_name FROM proposal_change p "
        "JOIN taxonomy_slot t ON t.slot_id = p.slot_id LEFT JOIN candidate o ON o.candidate_id = p.old_candidate_id "
        "LEFT JOIN candidate n ON n.candidate_id = p.new_candidate_id WHERE p.proposal_id = %s ORDER BY p.slot_id",
        r["proposal_id"])]} for r in rows]


def propose(db: Db, setup_id: int, reason: str, changes: list[Change]) -> int | None:
    """같은 바꾸기를 이미 제안했으면(받아들였든 아니든) 다시 하지 않는다."""
    if not changes:
        return None
    for r in db.all("SELECT proposal_id FROM update_proposal WHERE setup_id = %s", setup_id):
        if set(_changes(db, r["proposal_id"])) == set(changes):
            return None
    proposal_id = db.next_id("update_proposal")
    db.insert("update_proposal", proposal_id=proposal_id, setup_id=setup_id, reason=reason[:1000], status="open")
    for slot_id, old, new in changes:
        db.insert("proposal_change", proposal_id=proposal_id, slot_id=slot_id, old_candidate_id=old, new_candidate_id=new)
    return proposal_id


def after_failure(db: Db, setup_id: int) -> int | None:
    """고정한 판에서 불통과한 부품마다 같은 자리의 다른 후보를 권한다."""
    bad = set(scan.closed(db, setup_id))
    parts = db.all(SLOT_PARTS, setup_id)
    used, changes = {p["candidate_id"] for p in parts}, {}
    for p in parts:
        if p["candidate_id"] in bad and p["slot_id"] not in changes:
            new = _other(db, p["candidate_id"], p["slot_id"], used)
            changes[p["slot_id"]] = (p["slot_id"], p["candidate_id"], new)
    if not any(new for _, _, new in changes.values()) and len(parts) == len(changes):
        return None  # 다 빼면 남는 것이 없다. 불통과라는 사실은 G5 가 보인다
    return propose(db, setup_id, "고정한 뒤에 알려진 취약점이 나온 부품이 있음", list(changes.values()))


def _other(db: Db, candidate_id: int, slot_id: int, used: set[int]) -> int | None:
    """같은 조사 건, 같은 자리에서 열어 봤고 쓸모 있다고 판정한 것 가운데 확신이 가장 큰 것."""
    rows = db.all(
        "SELECT c.candidate_id, (SELECT j.confidence FROM judgement j WHERE j.candidate_id = c.candidate_id AND j.judge_kind <> 'judge_model' "
        "ORDER BY j.judgement_id DESC LIMIT 1) AS confidence FROM candidate c "
        "WHERE c.case_id = (SELECT x.case_id FROM candidate x WHERE x.candidate_id = %s) AND c.slot_id = %s "
        "AND EXISTS (SELECT 1 FROM source_path s WHERE s.candidate_id = c.candidate_id) "
        "AND (SELECT j.label FROM judgement j WHERE j.candidate_id = c.candidate_id AND j.judge_kind <> 'judge_model' ORDER BY j.judgement_id DESC LIMIT 1) = 'use'",
        candidate_id, slot_id)
    free = [r for r in rows if r["candidate_id"] not in used]
    return max(free, key=lambda r: (r["confidence"] or 0, -r["candidate_id"]))["candidate_id"] if free else None


def after_new_choice(db: Db) -> int | None:
    """선택을 새로 확정했는데 아직 옛 선택의 고정 판이 가장 새것인 조사 건 하나."""
    for v in db.all(
            "SELECT v.setup_id, s.selection_id FROM setup_version v JOIN selection o ON o.selection_id = v.selection_id "
            "JOIN selection s ON s.case_id = v.case_id "
            "WHERE v.status = 'fixed' AND s.status = 'confirmed' AND s.confirmed_at > o.confirmed_at "
            "AND NOT EXISTS (SELECT 1 FROM setup_version w WHERE w.case_id = v.case_id AND w.version_no > v.version_no) "
            "AND NOT EXISTS (SELECT 1 FROM selection n WHERE n.case_id = v.case_id AND n.status = 'confirmed' "
            "AND n.confirmed_at > s.confirmed_at) ORDER BY v.setup_id"):
        old = _by_slot(db.all(SLOT_PARTS, v["setup_id"]))
        new = _by_slot(db.all("SELECT i.candidate_id, c.slot_id FROM selection_item i JOIN candidate c "
                              "ON c.candidate_id = i.candidate_id WHERE i.selection_id = %s", v["selection_id"]))
        changes = []
        for slot_id in sorted(old.keys() | new.keys()):
            gone = old.get(slot_id, set()) - new.get(slot_id, set())
            came = new.get(slot_id, set()) - old.get(slot_id, set())
            if len(gone) <= 1 and len(came) == 1:  # 한 자리에서 여럿이 바뀌면 짝을 지을 수 없다. 새 셋업을 구성할 일이다
                changes.append((slot_id, next(iter(gone), None), next(iter(came))))
        if made := propose(db, v["setup_id"], "다시 고른 결과에 더 나은 근거가 있는 후보가 있음", changes):
            return made
    return None


def _by_slot(rows: list[dict]) -> dict[int, set[int]]:
    found: dict[int, set[int]] = {}
    for r in rows:
        found.setdefault(r["slot_id"], set()).add(r["candidate_id"])
    return found


def _changes(db: Db, proposal_id: int) -> list[Change]:
    return [(r["slot_id"], r["old_candidate_id"], r["new_candidate_id"])
            for r in db.all("SELECT * FROM proposal_change WHERE proposal_id = %s", proposal_id)]


def _open(db: Db, setup_id: int, proposal_id: int, lock: bool = False) -> tuple[dict, list[Change]]:
    setup = compose.get(db, setup_id, lock=lock)
    row = db.one("SELECT * FROM update_proposal WHERE proposal_id = %s", proposal_id, lock=lock)
    if row is None or row["setup_id"] != setup_id:
        raise NotFound()
    if row["status"] != "open" or setup["status"] != "fixed":
        raise Conflict("이미 처리한 제안이거나 더 새 판이 있습니다.")
    return setup, _changes(db, proposal_id)


def accept(setup_id: int, proposal_id: int, user_id: int) -> int:
    """새 후보를 지금 검사하고, 모두 통과해야 새 판을 고정한다. 하나라도 아니면 아무것도 남지 않는다(G5)."""
    with read() as db:
        _, changes = _open(db, setup_id, proposal_id)
        urls = {new: scans.addresses(db, new) for _, _, new in changes if new}
    results = {}
    for new, found in urls.items():
        try:
            results[new] = scan.examine(scan.best_address(found))
        except scan.NotRun:
            pass  # 검사 전으로 남아 아래에서 G5 가 막는다
    with tx() as db:
        setup, now_changes = _open(db, setup_id, proposal_id, lock=True)
        if now_changes != changes:
            raise Conflict()
        gone = {old: new for _, old, new in changes if old}
        kept = db.all("SELECT * FROM setup_part WHERE setup_id = %s AND included = TRUE ORDER BY candidate_id", setup_id)
        grades = {p["candidate_id"]: p["grade"] for p in kept}
        fresh_id = compose.start(db, setup["case_id"], setup["selection_id"], setup["env_card_id"], setup_id)
        for p in kept:
            if p["candidate_id"] not in gone:
                compose.add_part(db, fresh_id, p["candidate_id"], p["grade"], True, p["conflict_warning"])
                scan.carry(db, setup_id, fresh_id, p["candidate_id"])
        for _, old, new in changes:
            if new and new not in grades:
                compose.need_evidence(db, setup["case_id"], new, user_id)
                compose.add_part(db, fresh_id, new, grades.get(old, "optional"), True)
                if got := results.get(new):
                    scan.record(db, fresh_id, new, got, blobs.put(db, "application/json", _dump(got.sbom)))
        if not db.scalar("SELECT COUNT(*) FROM setup_part WHERE setup_id = %s", fresh_id):
            raise Conflict("받아들이면 남는 부품이 없습니다. 새 셋업을 구성해 주세요.")
        scoring.refresh(db, fresh_id)
        bundle.freeze(db, fresh_id, user_id)
        compose.supersede(db, setup_id)
        db.run("UPDATE update_proposal SET status = 'accepted', new_setup_id = %s WHERE proposal_id = %s", fresh_id, proposal_id)
    return fresh_id


def _dump(sbom: dict) -> str:
    return json.dumps(sbom, ensure_ascii=False, sort_keys=True)
