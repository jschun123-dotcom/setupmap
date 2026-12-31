"""체험 요청과 기록 (M12, FR-063·064, research R-12). 방 안 명령은 하지 않는다. 띄우고 지우는 것은 worker/trial_runner.

    pending ─ 자리를 잡지 않음(job_name 없음) ─ 띄움(job_name·expires_at) ─▶ stopped (남은 수를 센 뒤)
                                            └─ 방에 닿지 않음 ─▶ blocked_resource · 그 사이 불통과 ─▶ blocked_vuln
running 은 쓰지 않는다. 화면이 열려 있어도(access.py) pending 이고, 처음 열린 때만 browser_opened_at 에 적는다. 끝내기는 만료 시각을 지금으로 당기는 것이다.
"""
import secrets
from datetime import timedelta
from typing import NoReturn

from ... import layers
from ...api.errors import Conflict, GateBlocked, NotFound
from ...db import Db, now
from ..m10_setups import blobs, bundle, compose, example
from ..m11_scan import service as scan
from ..m17_gates import service as gates
from . import access, edit

EXAMPLE = "첫 작업 예제: "  # 결과 글에 이 줄이 있으면 예제까지 돈 것, 없으면 설치만 본 것
KEYS = ("trial.max_concurrent", "trial.expire_seconds", "trial.cpu", "trial.memory")


def limits(db: Db, lock: bool = False) -> dict | None:
    """운영자가 정한 제한값 넷. 하나라도 비었으면 None 이고 체험을 잠근다."""
    rows = db.all("SELECT setting_key, setting_value FROM service_setting WHERE setting_key IN (%s, %s, %s, %s) "
                  "ORDER BY setting_key", *KEYS, lock=lock)
    found = {r["setting_key"]: r["setting_value"] for r in rows if r["setting_value"]}
    if len(found) < len(KEYS):
        return None
    return {"max": int(found[KEYS[0]]), "seconds": int(found[KEYS[1]]), "cpu": found[KEYS[2]], "memory": found[KEYS[3]]}


def request(db: Db, setup_id: int, user_id: int) -> int:
    """체험 요청 한 줄. 이미 도는 체험이 있으면 그것(버튼을 두 번 눌러도 하나)."""
    setup = compose.get(db, setup_id, lock=True)
    bundle.check_scans(db, setup, user_id)
    going = db.scalar("SELECT trial_id FROM trial_run WHERE setup_id = %s AND status = 'pending' "
                      "ORDER BY trial_id DESC LIMIT 1", setup_id)
    if going is not None:
        return going
    allowed = limits(db, lock=True)  # 설정 줄을 쥐어 동시에 온 요청이 함께 한도를 넘지 못하게 한다
    if allowed is None:
        _no_room(db, setup, user_id, "unset", "체험 제한값이 비어 있음")
    if db.scalar("SELECT COUNT(*) FROM trial_run WHERE status = 'pending'") >= allowed["max"]:
        _no_room(db, setup, user_id, "resource", "동시에 띄우는 수가 찼음")
    if not bundle.wanted(db, setup_id):
        raise Conflict("띄워 볼 수 있는 부품(PyPI·npm 꾸러미)이 없습니다. 도커 컴포즈 내려받기를 써 주세요.")
    last = _last(db, setup_id)
    if last and last["status"] == "blocked_resource":
        gates.release(db, "G6", "trial_run", [last["trial_id"]], kind="system", reason="체험 요청을 받음",
                      case_id=setup["case_id"])
    return _insert(db, setup_id, "pending", user_id)


def _no_room(db: Db, setup: dict, user_id: int, variant: str, reason: str) -> NoReturn:
    """G6. 409 로 되돌린 뒤에도 막혔다는 한 줄은 남아야 내려받기로 바뀐 것을 적을 수 있다(FR-064)."""
    def keep(fresh: Db) -> None:
        last = _last(fresh, setup["setup_id"])
        if last is None or last["status"] != "blocked_resource" or last["switched_to_download_at"]:
            trial_id = _insert(fresh, setup["setup_id"], "blocked_resource", user_id)
            gates.blocked(fresh, "G6", "trial_run", [trial_id], case_id=setup["case_id"], requested_by=user_id, reason=reason)

    db.after_rollback(keep)
    raise GateBlocked(gates.block(db, "G6", "S5", variant))


def _insert(db: Db, setup_id: int, status: str, user_id: int) -> int:
    trial_id = db.next_id("trial_run")
    db.insert("trial_run", trial_id=trial_id, setup_id=setup_id, status=status, requested_at=now())
    db.insert("trial_run_detail", trial_id=trial_id, owner_label=str(user_id))
    return trial_id


def _last(db: Db, setup_id: int) -> dict | None:
    return db.one("SELECT t.trial_id, t.status, d.switched_to_download_at FROM trial_run t "
                  "LEFT JOIN trial_run_detail d ON d.trial_id = t.trial_id "
                  "WHERE t.setup_id = %s ORDER BY t.trial_id DESC LIMIT 1", setup_id)


def note_download(db: Db, setup_id: int) -> None:
    """체험이 막혀 내려받기로 바꾼 사실(FR-064). 막힌 뒤 처음 받은 때만."""
    last = _last(db, setup_id)
    if last and last["status"] == "blocked_resource" and last["switched_to_download_at"] is None:
        db.run("UPDATE trial_run_detail SET switched_to_download_at = %s WHERE trial_id = %s", now(), last["trial_id"])


def view(db: Db, trial_id: int) -> dict:
    t = _get(db, trial_id)
    result = blobs.get(db, t["result_ref"])
    return {"trial_id": trial_id, "setup_id": t["setup_id"], "status": t["status"], "requested_at": t["requested_at"],
            "browser_opened_at": t["browser_opened_at"], "stopped_at": t["stopped_at"], "expires_at": t["expires_at"],
            "result": result, "checked": result and ("example" if EXAMPLE in result else "install"), "residual_count": t["residual_count"],
            "view_ready": access.ready(trial_id, t["status"], t["job_name"])}


def end(db: Db, trial_id: int) -> None:
    """끝내기. 아직 띄우지 않았으면 여기서 끝나고, 띄웠으면 worker 가 지우고 센 뒤에 stopped 가 된다."""
    t = _get(db, trial_id, lock=True)
    if t["status"] != "pending":
        return
    if t["job_name"] is None:
        finish(db, trial_id, 0, "띄우기 전에 끝냄")
    elif t["expires_at"] > now():
        db.run("UPDATE trial_run_detail SET expires_at = %s WHERE trial_id = %s", now(), trial_id)


def _get(db: Db, trial_id: int, lock: bool = False) -> dict:
    t = db.one("SELECT * FROM trial_run WHERE trial_id = %s", trial_id, lock=lock)
    if t is None:
        raise NotFound()
    more = db.one("SELECT job_name, owner_label, expires_at, residual_count, residual_checked_at, result_ref "
                  "FROM trial_run_detail WHERE trial_id = %s", trial_id)
    return {**dict.fromkeys(("job_name", "owner_label", "expires_at", "residual_count", "residual_checked_at",
                             "result_ref")), **t, **(more or {})}


# --- worker 가 부르는 것 -------------------------------------------------

def active(db: Db) -> list[dict]:
    """끝나지 않은 체험. 먼저 요청한 것부터."""
    return [_get(db, r["trial_id"]) for r in db.all("SELECT trial_id FROM trial_run WHERE status = 'pending' "
                                                    "AND trial_id IN (SELECT trial_id FROM trial_run_detail) "
                                                    "ORDER BY trial_id")]


def claim(db: Db, trial_id: int) -> dict | None:
    """띄울 차례를 잡는다. 띄우기 전에 이름을 적어, 띄운 직후 죽어도 다음 worker 가 찾아 지운다."""
    t = _get(db, trial_id, lock=True)
    if t["status"] != "pending" or t["job_name"] is not None:
        return None
    allowed = limits(db)
    if closed := scan.closed(db, t["setup_id"]):  # 요청한 뒤에 부품이 바뀌었거나 불통과가 나옴
        if set(closed) & scan.latest(db, t["setup_id"]).keys():
            db.run("UPDATE trial_run SET status = 'blocked_vuln' WHERE trial_id = %s", trial_id)
        return None  # 검사 전이면 검사가 끝날 때까지 기다린다
    if t["expires_at"] and t["expires_at"] <= now():
        finish(db, trial_id, 0, "만료로 멈춤")
        return None
    if allowed is None:
        block(db, trial_id)
        return None
    wanted = bundle.wanted(db, t["setup_id"])
    if not wanted:
        finish(db, trial_id, 0, "띄워 볼 수 있는 부품이 남지 않음")
        return None
    parts = bundle.packages(db, t["setup_id"])
    job_name = f"fogmap-trial-{trial_id}-{example.mark(wanted)}-{secrets.token_hex(3)}"
    expires_at = t["expires_at"] or now() + timedelta(seconds=allowed["seconds"])  # 다시 띄워도 늘리지 않는다
    db.run("UPDATE trial_run_detail SET job_name = %s, expires_at = %s WHERE trial_id = %s", job_name, expires_at, trial_id)
    return {**allowed, "name": job_name, "seconds": int((expires_at - now()).total_seconds()), "packages": wanted, "layers": bundle.plan(parts),
            "python": layers.picked([p["package"] for p in parts if p["package"]]),
            "example": example.get(db, t["setup_id"], example.mark(wanted)), "owner_label": t["owner_label"]}


def block(db: Db, trial_id: int) -> None:
    """띄우지 못함(G6). 만들어진 것이 없을 때만 부른다."""
    t = _get(db, trial_id, lock=True)
    if t["status"] == "pending":
        db.run("UPDATE trial_run SET status = 'blocked_resource' WHERE trial_id = %s", trial_id)
        gates.blocked(db, "G6", "trial_run", [trial_id], reason="방에 띄울 수 없음",
                      case_id=compose.get(db, t["setup_id"])["case_id"])


def finish(db: Db, trial_id: int, residual: int, result: str) -> bool:
    """남은 수가 0 이면 끝. 아니면 수만 적고 pending 으로 두어 worker 가 다시 지운다."""
    t = _get(db, trial_id, lock=True)
    if t["status"] != "pending":
        return False
    at = now()
    ref = t["result_ref"] or blobs.put(db, "text/plain", result)
    db.run("UPDATE trial_run_detail SET residual_count = %s, residual_checked_at = %s, result_ref = %s "
           "WHERE trial_id = %s", residual, at, ref, trial_id)
    if residual == 0:
        db.run("UPDATE trial_run SET status = 'stopped', stopped_at = %s WHERE trial_id = %s", at, trial_id)
    return residual == 0
