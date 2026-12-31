"""판의 상태, 현행 판, 배포 잠금, 알림 (M15, data-model §2-2, research R-14, FR-090~096·112·117).

판정 모델 배포는 CI 의 release 작업이, 되돌리기는 worker(예비로 CI 의 rollback 작업)가 한다. 셋 다 아래 함수를 같은 차례로 부른다.

    begin(mode="release")  → promoted → finish                      배포
    begin(mode="release")  → (어디서든 실패) → rolled_back          배포 실패
    begin(mode="rollback") → rolled_back                            감시·운영자·죽은 작업 뒤처리

서버를 바꾸는 일(이미지·별칭)은 부르는 쪽이 하고, 여기서는 순서와 기록만 지킨다. 잠금 줄을 언제나 먼저 잠근다.
"""
from __future__ import annotations

import json
import secrets
from datetime import timedelta
from typing import Literal

from ...api.errors import Conflict, NotFound
from ...db import Db, now
from ...db.connection import utc
from ..m01_accounts import settings
from ..m05_judging import call_stat, drift
from ..m14_scoring import judge_gate
from ..m16_approvals import service as approvals
from ..m17_gates import service as gates

LOCK = "judge-deploy"
# release 의 rollout 확인 120초, 판정 확인, 되돌리기 120초가 다 들어가고, 작업이 죽었을 때 너무 오래 묶이지 않는 시간 [추론]
LOCK_TTL = timedelta(minutes=15)
ROLLING_BACK, GOING_HOME = "rolling_back", "going_home"  # ops_lock.step
Kind = Literal["engine", "judge_model"]
FailedStep = Literal["promote", "deploy", "verify", "stop_requested", "watch", "operator", "lock_expired", "barred"]  # barred: 돌아갈 판으로 가지 못하고(삭제 요청, 앞선 시도의 실패) 본래 판으로 돌아옴


# --- 읽기 ------------------------------------------------------------------

def champion_id(db: Db, kind: Kind) -> int | None:
    return db.scalar("SELECT engine_version_id FROM champion WHERE kind = %s", kind)


def version(db: Db, version_id: int, *, kind: Kind | None = None, lock: bool = False) -> dict:
    row = db.one("SELECT * FROM engine_version WHERE engine_version_id = %s", version_id, lock=lock)
    if row is None or (kind and row["kind"] != kind):
        raise NotFound()
    return row


def release_of(db: Db, version_id: int) -> dict | None:
    return db.one("SELECT * FROM release_record WHERE engine_version_id = %s ORDER BY release_id DESC LIMIT 1", version_id)


def alias_of(db: Db, version_id: int | None) -> str | None:
    """그 판이 현행이 될 때 MLflow 별칭이 가리킨 모델 판. release 작업이 남긴 promote 기록(행위자 없음)에 있다."""
    reason = db.scalar("SELECT reason FROM ops_action WHERE engine_version_id = %s AND action_kind = 'promote' "
                       "AND actor_user_id IS NULL ORDER BY action_id DESC LIMIT 1", version_id)
    return json.loads(reason)["mlflow_alias_version"] if reason else None


def previous_id(db: Db, kind: Kind) -> int | None:
    """직전 판: 지금 현행 판보다 먼저 현행이었던 것 가운데 가장 최근이고, 되돌리거나 멈추지 않은 판(data-model §2-2)."""
    if kind == "judge_model":
        return _previous_judge(db)
    return db.scalar(
        "SELECT ev.engine_version_id FROM engine_version ev "
        "WHERE ev.kind = %s AND ev.status = 'promoted' "
        "AND ev.engine_version_id <> COALESCE((SELECT c.engine_version_id FROM champion c WHERE c.kind = ev.kind), 0) "
        "ORDER BY COALESCE((SELECT MAX(a.action_id) FROM ops_action a WHERE a.engine_version_id = ev.engine_version_id "
        "AND a.action_kind = 'promote'), 0) DESC, ev.engine_version_id DESC LIMIT 1", kind)


def _previous_judge(db: Db) -> int | None:
    """판마다 견준 판(base_version_id)이 곧 그 판을 배포할 때의 현행 판이라, 이것을 따라 올라간다. 배포한 차례로만 고르면
    더 앞의 판으로 건너뛴 뒤(이슈 #658)에 되돌리기가 건너뛴 판으로 간다. 견준 판이 없는 기록은 먼저 배포한 것 가운데 가장 최근 것."""
    champion, seen = champion_id(db, "judge_model"), set()
    row = version(db, champion) if champion is not None else None
    while row and row["base_version_id"] is not None and row["engine_version_id"] not in seen:
        seen.add(row["engine_version_id"])
        row = version(db, row["base_version_id"])
        if row["status"] == "promoted" and row["engine_version_id"] != champion:
            return row["engine_version_id"]
    # 운영자가 [승격 진행]만 누르고 배포되지 않은 때가 있어 release 작업의 기록만 센다
    live = "SELECT MAX(a.action_id) FROM ops_action a WHERE a.engine_version_id = {} AND a.action_kind = 'promote' AND a.actor_user_id IS NULL"
    now = db.scalar(live.format("%s"), champion) if champion is not None else None
    rows = db.all(f"SELECT ev.engine_version_id AS id, ({live.format('ev.engine_version_id')}) AS at FROM engine_version ev "
                  "WHERE ev.kind = 'judge_model' AND ev.status = 'promoted'")
    before = [(r["at"] or 0, r["id"]) for r in rows if r["id"] != champion and (now is None or (r["at"] or 0) < now)]
    return max(before)[1] if before else None


def current(db: Db) -> dict:
    """CI 의 validate 가 보는 현행 판정 판. 새 판은 여기 적힌 값과 견준다."""
    version_id = champion_id(db, "judge_model")
    lock = _peek_lock(db)
    out = dict.fromkeys(("version_id", "version_label", "code_commit", "mlflow_run_id", "model_version", "model_sha256",
                         "image_tag", "eval_report", "data_hash"))
    if version_id is not None:
        release, gate = release_of(db, version_id) or {}, judge_gate.result(db, version_id) or {}
        out |= {"version_id": version_id, "version_label": version(db, version_id)["version_label"],
                "model_sha256": gate.get("model_sha256"),
                "data_hash": release.get("data_hash"),
                **{k: release.get(k) for k in ("code_commit", "mlflow_run_id", "model_version", "image_tag")},
                # judge/evaluate.py --champion 이 읽는 칸
                "eval_report": gate and {"devset_sha": gate["devset_sha"], "domain_json": gate["domains"],
                                         **{k: gate[k] for k in ("miss10", "miss10_lo", "miss10_hi", "leak_overlap")}}}
    out["expired_lock_version_id"] = lock["version_id"] if lock and _state(lock) == "expired" else None
    return out


# --- 기록(CI record) --------------------------------------------------------

def report(db: Db, body: dict, hand_only: bool = False) -> dict:
    """판·관문 결과·릴리스 기록을 한꺼번에 남긴다. 배포는 하지 않는다. hand_only: 저절로 승격하지 않는 판(웹에서 올린 자료, 결정 148)."""
    judge_gate.check_shape(body["change_kind"], body["stage_reached"], body)
    hold_lock(db)  # 현행 판이 바뀌는 중에 판정하지 않게
    if body["base_version_id"] is not None:
        version(db, body["base_version_id"], kind="judge_model")
    source = _model_source(db, body)
    row = db.one("SELECT * FROM engine_version WHERE kind = 'judge_model' AND version_label = %s",
                 body["version_label"], lock=True)
    release = release_of(db, row["engine_version_id"]) if row else None
    if row and (row["status"] not in ("failed", "held") or not release or release["code_commit"] != body["code_commit"]):
        raise Conflict("같은 이름의 판이 이미 있습니다. 판 번호를 올려야 합니다.")
    if row:
        version_id = row["engine_version_id"]
        rebase(db, version_id, body["irreversible"], body["base_version_id"])
    else:
        version_id = new_version(db, "judge_model", body["version_label"], body["irreversible"], body["base_version_id"])
    verdict = judge_gate.save(db, version_id, body)
    drift.save_base(db, version_id, body["report"])
    _save_release(db, version_id, release, body, source, hand_only)
    warned = sum(r["state"] == "warn" for r in judge_gate.parts_of(body["report"])["rows"])
    status = settle(db, version_id, body["version_label"], verdict, body["irreversible"],
                    f" 현행 판보다 내려간 부분 {warned}개(경고)." if warned else "", hand_only)
    return {"engine_version_id": version_id, "status": status}


def rebase(db: Db, version_id: int, irreversible: bool, base_version_id: int | None) -> None:
    """같은 판을 다시 잰 때. 이번에 견준 판으로 바꿔 적는다."""
    db.run("UPDATE engine_version SET irreversible = %s, base_version_id = %s WHERE engine_version_id = %s",
           irreversible, base_version_id, version_id)


def new_version(db: Db, kind: Kind, label: str, irreversible: bool, base_version_id: int | None) -> int:
    version_id = db.next_id("engine_version")
    db.insert("engine_version", engine_version_id=version_id, kind=kind, version_label=label, status="scored",
              irreversible=irreversible, base_version_id=base_version_id, created_at=now())
    return version_id


def _model_source(db: Db, body: dict) -> dict | None:
    """모델을 받아 온 판의 기록. 학습하지 않은 판은 모델과 학습 run 이 그 판과 같아야 한다."""
    source_id = body.get("model_from_version_id")
    if source_id is None:
        return None
    version(db, source_id, kind="judge_model")
    source = release_of(db, source_id) or {}
    gate = judge_gate.result(db, source_id) or {}
    if source.get("mlflow_run_id") != body.get("mlflow_run_id") or \
            body.get("model_sha256") not in (None, gate.get("model_sha256")):
        raise Conflict("모델을 받아 온 판과 모델이나 학습 run 이 다릅니다.")
    return source


def _save_release(db: Db, version_id: int, release: dict | None, body: dict, source: dict | None, hand_only: bool) -> None:
    rep, source = body["report"], source or {}
    card = rep.get("card") or {}
    pick = {k: rep.get(k) if rep.get(k) is not None else card.get(k) for k in ("model_version", "seed", "lib_versions")}
    libs = pick["lib_versions"] if pick["lib_versions"] is not None else source.get("lib_versions")
    if libs is not None and not isinstance(libs, str):
        libs = json.dumps(libs, ensure_ascii=False, sort_keys=True)
    values = dict(
        release_name=body["version_label"], change_kind=body["change_kind"], code_commit=body["code_commit"],
        training_commit=body.get("training_commit") or source.get("training_commit"), data_hash=body["data_hash"],
        devset_sha=body["devset_sha"], mlflow_run_id=body.get("mlflow_run_id"),
        model_version=pick["model_version"] or source.get("model_version"), image_tag=body.get("image_tag"),
        base_image_id=body["base_image_id"], eval_report_ref=f"judge_gate_result/{version_id}",
        seed=pick["seed"] if pick["seed"] is not None else source.get("seed"), lib_versions=libs and libs[:2000], hand_only=int(hand_only))
    if release:
        sets = ", ".join(f"{k} = %s" for k in values)
        db.run(f"UPDATE release_record SET {sets} WHERE release_id = %s", *values.values(), release["release_id"])
    else:
        db.insert("release_record", release_id=db.next_id("release_record"), engine_version_id=version_id,
                  deployed=False, created_at=now(), **values)


def settle(db: Db, version_id: int, label: str, verdict: judge_gate.Verdict, irreversible: bool,
           warning: str = "", hand_only: bool = False) -> str:
    """관문 판정 → 판 상태·게이트 기록·알림. 조사 엔진 판(I-48)도 함께 쓴다."""
    status = "awaiting_approval" if verdict == "passed" and irreversible else verdict
    set_status(db, version_id, status)
    if verdict == "held":
        gates.blocked(db, "G8", "engine_version", [version_id], reason="재지 못한 관문이 있음")
        notify(db, "held", f"{label} 보류. 재지 못한 관문이 있습니다.", version_id)
        return status
    gates.release(db, "G8", "engine_version", [version_id], kind="system", reason="다시 재어 풀림",
                  only_if_blocked=True)
    if verdict == "failed":
        gates.blocked(db, "G9", "engine_version", [version_id], reason="관문 탈락")
        notify(db, "failed", f"{label} 탈락. 배포하지 않았습니다.", version_id)
    elif irreversible:
        approvals.request(db, "engine_version", version_id)
        notify(db, "approval_wait", f"{label} 통과.{warning} 운영자 승인을 기다립니다.", version_id)
    else:
        notify(db, "promote_ready", f"{label} 통과.{warning} {HAND_ONLY if hand_only else _when(db)}", version_id)
    return status


HAND_ONLY = "웹에서 올린 자료의 판이라 저절로 나가지 않습니다. 학습 자료 화면에서 [배포]를 눌러야 합니다."


def _when(db: Db) -> str:
    wait = settings.number(db, WAIT)
    return "승격할 수 있습니다." if wait is None else f"{wait:.0f}분 뒤 저절로 승격합니다. 그 전에 멈추거나 바로 올릴 수 있습니다."


def set_status(db: Db, version_id: int, status: str) -> None:
    db.run("UPDATE engine_version SET status = %s WHERE engine_version_id = %s", status, version_id)


def set_champion(db: Db, kind: Kind, version_id: int | None) -> None:
    """현행 판을 옮긴다. None 이면 비운다(첫 판을 되돌린 때)."""
    if version_id is None:
        db.run("DELETE FROM champion WHERE kind = %s", kind)
        return
    version(db, version_id, kind=kind)  # champion.kind = engine_version.kind (FK 로는 못 막음)
    if db.run("UPDATE champion SET engine_version_id = %s, since_at = %s WHERE kind = %s", version_id, now(), kind) == 0:
        db.insert("champion", kind=kind, engine_version_id=version_id, since_at=now())


def act(db: Db, version_id: int, action: str, actor_user_id: int | None, reason: str | None = None, to: int | None = None) -> int:
    """to: 되돌리기만. 돌아갈 판"""
    action_id = db.next_id("ops_action")
    db.insert("ops_action", action_id=action_id, engine_version_id=version_id, action_kind=action,
              actor_user_id=actor_user_id, reason=reason and reason[:1000], acted_at=now(), to_version_id=to)
    return action_id


def notify(db: Db, kind: str, message: str, version_id: int | None = None) -> int:
    note_id = db.next_id("ops_notification")
    db.insert("ops_notification", note_id=note_id, engine_version_id=version_id, kind=kind, message=message[:1000],
              created_at=now())
    return note_id


def on_approval(db: Db, version_id: int, approved: bool, decided_by: int) -> None:
    """운영자 승인 뒤에 M16 이 부른다."""
    row = version(db, version_id, lock=True)
    if row["status"] != "awaiting_approval":
        raise Conflict("승인을 기다리는 판이 아닙니다.")
    set_status(db, version_id, "passed" if approved else "aborted")
    if approved:
        notify(db, "promote_ready", f"{row['version_label']} 승인됨. 승격할 수 있습니다.", version_id)


# --- 저절로 승격(결정 068) ----------------------------------------------------

WAIT = "ops.promote_wait_minutes"


def promote_at(db: Db, row: dict):
    """이 판이 저절로 올라갈 때. 저절로 올라가지 않는 판이면 None.

    통과했고, 되돌릴 수 없는 일이 없고, 못 잰 관문이 없고, 견준 판이 아직 현행이고, 장애 연습이 아닌 것만.
    통과 알림과 설정을 바꾼 때 가운데 늦은 쪽부터 센다. 그래서 설정을 바꾸면 그때부터 다시 센다."""
    version_id, wait = row["engine_version_id"], settings.number(db, WAIT)
    if wait is None or row["status"] != "passed" or row["irreversible"] or row["base_version_id"] != champion_id(db, row["kind"]):
        return None
    if row["kind"] == "judge_model":
        release = release_of(db, version_id)
        if judge_gate.hold_reason(db, version_id) or release is None or release["change_kind"] == "incident" or release["hand_only"]:
            return None
    told = utc(db.scalar("SELECT MAX(created_at) FROM ops_notification WHERE engine_version_id = %s AND kind = 'promote_ready'", version_id))
    return told and max(told, settings.changed_at(db, WAIT)) + timedelta(minutes=wait)


def turn(db: Db, version_id: int) -> dict:
    """CI 의 release 작업이 시작할 때 묻는다. go(올려도 됨) · wait(아직) · stop(올리지 않음, why 에 까닭)."""
    row = version(db, version_id, kind="judge_model")
    due = promote_at(db, row)
    why = why_not_deploy(db, row)
    asked = why is None and release_of(db, version_id)["approval_ref"] is not None
    if why is None and not asked and due is None:
        why = HAND_ONLY if release_of(db, version_id)["hand_only"] else "저절로 승격하지 않게 되어 있음. 화면에서 [승격 진행]을 누른 뒤 이 작업을 다시 돌려야 함"
    state = "stop" if why else "go" if asked or due <= now() else "wait"
    return {"state": state, "why": why, "promote_at": due}


def why_not_deploy(db: Db, row: dict) -> str | None:
    """[승격 진행]을 눌렀어도 배포할 수 없는 까닭."""
    version_id = row["engine_version_id"]
    if row["status"] != "passed":
        return {"stopped": "운영자가 멈춤", "held": "재지 못한 관문이 있어 보류", "failed": "관문 탈락",
                "awaiting_approval": "운영자 승인을 기다림. 승인하고 [승격 진행]을 누른 뒤 이 작업을 다시 돌려야 함",
                }.get(row["status"], f"배포할 수 없는 상태({row['status']})")
    if judge_gate.hold_reason(db, version_id):
        return "재지 못한 관문이 있는 판"
    if row["irreversible"] and not _approved(db, version_id):
        return "운영자 승인이 없음"
    if release_of(db, version_id) is None:
        return "릴리스 기록이 없는 판"
    if row["base_version_id"] != champion_id(db, row["kind"]):
        return "견준 뒤에 현행 판이 바뀜. 다시 평가해야 함"
    return no_way_back(db)


def no_way_back(db: Db) -> str | None:
    """배포가 실패하면 지금 판으로 돌아가야 한다. 그 이미지가 서버에 없으면 시작하지 않는다(이슈 #658)."""
    champion = champion_id(db, "judge_model")
    image = (release_of(db, champion) or {}).get("image_tag") if champion is not None else None
    return "지금 판의 이미지가 서버에서 지워져, 배포가 실패하면 돌아갈 수 없습니다." if (images_kept(db) or {}).get(image) is False else None


# --- 운영자 조작 ------------------------------------------------------------

def check_promotable(db: Db, row: dict) -> None:
    """[승격 진행] 직전 재판정(FR-092·095·107). 막히면 409 GateBlock."""
    version_id = row["engine_version_id"]
    if row["status"] == "awaiting_approval" or (row["irreversible"] and row["status"] == "passed" and not _approved(db, version_id)):
        gates.stop(db, "G4", "engine_version", [version_id], reason="운영자 승인 전", operator=True)
    if row["status"] == "failed":
        gates.stop(db, "G9", "engine_version", [version_id], reason="관문 탈락", screen="S0", variant="not_deployed", operator=True)
    if row["status"] == "held" or (row["status"] == "passed" and judge_gate.hold_reason(db, version_id)):
        gates.stop(db, "G8", "engine_version", [version_id], reason="재지 못한 관문이 있음", operator=True)
    if row["status"] != "passed":
        raise Conflict("통과한 판만 승격할 수 있습니다.")
    if row["base_version_id"] != champion_id(db, row["kind"]):
        raise Conflict("견준 뒤에 현행 판이 바뀌었습니다. 다시 평가해야 합니다.")


def _approved(db: Db, version_id: int) -> bool:
    return approvals.last_decision(db, "engine_version", version_id) == "approved"


def promote_judge(db: Db, version_id: int, actor_user_id: int, reason: str | None) -> dict:
    """[승격 진행]을 적는다. 기다리는 시간을 건너뛴다. 실제 배포는 CI 의 release 작업이 한다."""
    hold_lock(db)
    row = version(db, version_id, kind="judge_model", lock=True)
    check_promotable(db, row)
    release = release_of(db, version_id)
    if release is None:
        raise Conflict("릴리스 기록이 없는 판입니다.")
    if release["approval_ref"] is not None:
        raise Conflict("이미 승격을 진행한 판입니다.")
    action_id = act(db, version_id, "promote", actor_user_id, reason)
    db.run("UPDATE release_record SET approval_ref = %s WHERE release_id = %s", action_id, release["release_id"])
    return {"engine_version_id": version_id, "status": row["status"], "action_id": action_id}


def stop(db: Db, version_id: int, actor_user_id: int, reason: str | None) -> tuple[int, dict]:
    """[멈춤]. (응답 번호, 본문). 배포 잠금을 가장 먼저 본다: promote 뒤에는 배포 중인 판이 이미 현행 판이다."""
    lock = hold_lock(db)
    row = version(db, version_id, lock=True)
    if lock["version_id"] == version_id:
        db.run("UPDATE ops_lock SET stop_requested = TRUE WHERE lock_name = %s", LOCK)
        action_id = act(db, version_id, "stop", actor_user_id, reason)
        return 202, {"engine_version_id": version_id, "status": row["status"], "action_id": action_id}
    if champion_id(db, row["kind"]) == version_id:
        raise Conflict("지금 쓰는 판입니다. 멈춤이 아니라 되돌리기를 써야 합니다.")
    if lock["prev_version_id"] == version_id:
        raise Conflict("지금 배포가 실패하면 돌아갈 판입니다. 배포가 끝난 뒤 멈출 수 있습니다.")
    champion = champion_id(db, "judge_model")
    if champion is not None and manual_rollback_waiting(db, champion) and rollback_target(db, champion) == version_id:
        raise Conflict("이 판으로 되돌리는 중입니다. 끝난 뒤 멈출 수 있습니다.")
    if row["status"] in ("stopped", "aborted", "rolled_back"):
        raise Conflict("이미 끝난 판입니다.")
    if row["status"] == "awaiting_approval":
        approvals.withdraw(db, "engine_version", version_id, actor_user_id)
    set_status(db, version_id, "stopped")
    return 200, {"engine_version_id": version_id, "status": "stopped", "action_id": act(db, version_id, "stop", actor_user_id, reason)}


def request_rollback(db: Db, version_id: int, actor_user_id: int, reason: str | None, to: int | None = None) -> dict:
    """[되돌리기] 요청. to: 돌아갈 판, 없으면 직전 판. worker 가 이어 받아 배포·별칭·현행 판을 함께 되돌린다."""
    lock = hold_lock(db)
    row = version(db, version_id, kind="judge_model", lock=True)
    if champion_id(db, "judge_model") != version_id:
        raise Conflict("지금 쓰는 판만 되돌릴 수 있습니다.")
    if _state(lock) != "free":
        raise Conflict("배포나 되돌리기가 진행 중입니다.")
    if manual_rollback_waiting(db, version_id):
        raise Conflict("이미 되돌리기를 요청했습니다.")
    to = to if to is not None else previous_id(db, "judge_model")
    if to is None:
        raise Conflict("돌아갈 직전 판이 없습니다.")
    if why := why_not_to(db, to):
        raise Conflict(why)
    return {"engine_version_id": version_id, "status": row["status"], "action_id": act(db, version_id, "manual_rollback", actor_user_id, reason, to)}


def why_not_to(db: Db, version_id: int) -> str | None:
    """이 판으로 되돌릴 수 없는 까닭. 합격해서 서비스한 적이 있고 되돌리거나 멈추지 않은 판이면 얼마나 앞이든 된다(이슈 #658)."""
    if not _served(db, version_id):
        return "서비스한 적이 있고 되돌리거나 멈추지 않은 판으로만 되돌릴 수 있습니다."
    image, kept = (release_of(db, version_id) or {}).get("image_tag"), images_kept(db)
    if image is None:
        return "이 판의 이미지를 몰라 되돌릴 수 없습니다."
    if kept is None:  # worker 가 아직 읽지 못함. 막지 않는다(되돌리기 전에 worker 가 다시 본다)
        return None
    if image not in kept:
        return NOT_KEPT
    return NO_IMAGE if kept[image] is False else None


ASK_AGAIN, OPEN_FOR, LOOK_AGAIN = timedelta(seconds=20), timedelta(seconds=60), timedelta(minutes=10)
NOT_KEPT = "이 판을 띄웠던 기록이 서버에 남아 있지 않아 되돌릴 수 없습니다."
NO_IMAGE = "이 판의 이미지가 서버에서 지워져 되돌릴 수 없습니다."


def _served(db: Db, version_id: int) -> bool:
    row = db.one("SELECT * FROM engine_version WHERE engine_version_id = %s AND kind = 'judge_model'", version_id)
    return row is not None and row["status"] == "promoted" and version_id != champion_id(db, "judge_model") and db.scalar(
        "SELECT MAX(action_id) FROM ops_action WHERE engine_version_id = %s AND action_kind = 'promote' AND actor_user_id IS NULL", version_id) is not None


def images_kept(db: Db) -> dict[str, bool | None] | None:
    """{교체 기록이 남은 이미지: 서버에 있나(모르면 None)}. 아직 한 번도 읽지 못했으면 None. 읽었는데 하나도 없는 것({})과 다르다."""
    if db.scalar("SELECT read_at FROM judge_image_look WHERE look_name = 'judge'") is None:
        return None
    return {r["image_tag"]: None if r["on_node"] is None else bool(r["on_node"]) for r in db.all("SELECT image_tag, on_node FROM judge_image_kept")}


def note_images(db: Db, seen: dict[str, bool | None]) -> None:
    """다 읽은 것만 적는다. 하나도 없었으면 빈 것으로."""
    db.run("UPDATE judge_image_look SET read_at = %s WHERE look_name = 'judge'", now())
    db.run("DELETE FROM judge_image_kept")
    for tag, here in seen.items():
        db.insert("judge_image_kept", image_tag=tag, on_node=here, seen_at=now())


def note_image(db: Db, tag: str, here: bool | None) -> None:
    """바꾸기 직전에 이 이미지 하나만 본 것. 화면이 닫힌 동안의 낡은 기록이 되돌리기를 막지 않게. 보지 못했으면 모르는 것으로 둔다."""
    db.run("UPDATE judge_image_kept SET on_node = %s, seen_at = %s WHERE image_tag = %s", here, now(), tag)


def ask_images(db: Db) -> None:
    """되돌리기가 있는 화면이 열려 있음. 화면이 되풀이해 물어도 자주 적지 않는다."""
    row = db.one("SELECT asked_at FROM judge_image_look WHERE look_name = 'judge'")
    if row and (row["asked_at"] is None or utc(row["asked_at"]) < now() - ASK_AGAIN):
        db.run("UPDATE judge_image_look SET asked_at = %s WHERE look_name = 'judge'", now())


def images_due(db: Db) -> bool:
    """화면이 열려 있고, 본 지 오래됐는가. 함께 쓰는 서버라 아무도 보지 않으면 확인용 파드를 띄우지 않는다. 참이면 본 것으로 적어
    실패해도 곧바로 다시 하지 않고, 교체하는 동안 두 worker 가 함께 있어도 하나만 본다."""
    row, at = db.one("SELECT asked_at, looked_at FROM judge_image_look WHERE look_name = 'judge'", lock=True), now()
    if not row or row["asked_at"] is None or utc(row["asked_at"]) < at - OPEN_FOR or (row["looked_at"] is not None and utc(row["looked_at"]) > at - LOOK_AGAIN):
        return False
    db.run("UPDATE judge_image_look SET looked_at = %s WHERE look_name = 'judge'", at)
    return True


def rollback_target(db: Db, version_id: int) -> int | None:
    """현행 판을 되돌리면 갈 판. 운영자가 고른 판이 기다리고 있으면 그 판, 아니면 직전 판(감시가 되돌릴 때는 늘 이쪽)."""
    asked = _waiting(db, version_id)
    return (asked and asked["to_version_id"]) or previous_id(db, "judge_model")


def refuse_rollback(db: Db, version_id: int, why: str) -> None:
    """받아 둔 요청을 할 수 없어 그만둔다. 잠금을 쥐지 않았고 바꾼 것도 없다."""
    hold_lock(db)
    if asked := _waiting(db, version_id):
        _failed(db, version_id, asked["action_id"], asked["to_version_id"], why)


def rollback_failed(db: Db, version_id: int, holder: str, why: str) -> None:
    """돌아갈 판이 뜨지 못해 본래 판으로 되돌려 놓은 뒤에. 현행 판은 그대로 두고 잠금을 놓아 새 배포를 막지 않는다."""
    lock = _held(db, version_id, holder)
    asked = _waiting(db, version_id)
    _failed(db, version_id, asked["action_id"] if asked else act(db, version_id, "auto_rollback", None, why), lock["prev_version_id"], why)
    _free(db)


def _failed(db: Db, version_id: int, action_id: int, to: int | None, why: str) -> None:
    db.run("UPDATE ops_action SET to_version_id = %s, done_at = %s, fail_reason = %s WHERE action_id = %s", to, now(), why[:1000], action_id)
    notify(db, "failed", f"{version(db, version_id)['version_label']} 을 되돌리지 못했습니다: {why} 현행 판은 그대로입니다.", version_id)


def going_home(db: Db, version_id: int, holder: str) -> None:
    """돌아갈 판이 뜨지 못해 본래 판을 다시 세우기 시작함. 중간에 멈춰도 이어받은 쪽이 뜨지 못한 판으로 다시 가지 않게 적어 둔다."""
    _held(db, version_id, holder)
    db.run("UPDATE ops_lock SET step = %s WHERE lock_name = %s", GOING_HOME, LOCK)


def is_rolling_back(db: Db) -> bool:
    """쥔 잠금이 되돌리기의 것인가. 배포하다 멈춘 것을 치우는 중이면 아니다."""
    return (_peek_lock(db) or {}).get("step") == ROLLING_BACK


def heading_to(db: Db) -> int | None:
    """되돌리기가 쥔 잠금에 적힌 돌아갈 판. 본래 판으로 돌아오는 중에 멈춘 것도 그 판을 말한다. 배포의 잠금이면 없다."""
    lock = _peek_lock(db) or {}
    return lock["prev_version_id"] if lock.get("step") in (ROLLING_BACK, GOING_HOME) else None


def is_going_home(db: Db) -> bool:
    return (_peek_lock(db) or {}).get("step") == GOING_HOME


def failed_before(db: Db, version_id: int, to: int) -> bool:
    """이 판에서 그 판으로 되돌리다 실패한 적이 있나. 감시가 같은 실패를 되풀이하지 않게. 운영자는 다시 누를 수 있다."""
    return db.scalar("SELECT COUNT(*) FROM ops_action WHERE engine_version_id = %s AND to_version_id = %s AND fail_reason IS NOT NULL", version_id, to) > 0


def home_of(db: Db, version_id: int) -> dict | None:
    """되돌리지 못했을 때 다시 세울 본래 판. 현행 판이 된 적 없는 판이면 없다."""
    return _three(db, version_id) if champion_id(db, "judge_model") == version_id else None


def realign_target(db: Db, serving: str) -> tuple[int, str]:
    """지금 답하는 판(serving 은 판 이름)에 이름표를 맞출 수 있으면 (판, 별칭이 가리킬 모델 판). 서비스한 적 있는 앞 판만: 그 밖은 기록만 고쳐서는 앞뒤가 맞지 않는다"""
    row = db.one("SELECT * FROM engine_version WHERE kind = 'judge_model' AND version_label = %s", serving)
    if row is None or not _served(db, row["engine_version_id"]):
        raise Conflict("지금 답하는 모델이 서비스한 적 있는 앞 판이 아니라 저절로 맞출 수 없습니다. 서버를 맡은 사람이 배포 작업의 기록을 봐야 합니다.")
    alias = alias_of(db, row["engine_version_id"])
    if alias is None:
        raise Conflict("그 판의 학습 기록 번호를 몰라 맞출 수 없습니다.")
    return row["engine_version_id"], alias


def check_realign(db: Db, serving: str) -> int:
    """맞출 것이 있고 교체하는 중이 아니면 지금의 현행 판"""
    champion = champion_id(db, "judge_model")
    if lock_state(db)[0] != "free" or (champion is not None and manual_rollback_waiting(db, champion)):
        raise Conflict("배포나 되돌리기가 진행 중입니다.")
    if champion is None or version(db, champion)["version_label"] == serving:
        raise Conflict("이미 맞습니다.")
    return champion


def realign(db: Db, serving: str, actor_user_id: int) -> dict:
    """[다시 맞추기]. 현행 판의 이름표를 지금 답하는 판으로. 밖에서 앞 판으로 되돌려진 것이라 되돌리기로 적는다. 부르는 쪽(m18_training/models.py)이 잠금 줄을 쥔 채 별칭을 먼저 옮긴다"""
    hold_lock(db)
    champion = check_realign(db, serving)
    target, _ = realign_target(db, serving)
    set_champion(db, "judge_model", target)
    set_status(db, champion, "rolled_back")
    why = "지금 답하는 모델에 이름표를 맞춤"
    action_id = act(db, champion, "manual_rollback", actor_user_id, why, target)
    _done(db, action_id, target)
    gates.blocked(db, "G9", "engine_version", [champion], reason=why)
    call_stat.switching(db, champion, now())
    notify(db, "rolled_back", f"{version(db, champion)['version_label']} 에서 {serving} 로 현행 판의 이름표를 맞췄습니다.", champion)
    _free(db)
    return {"engine_version_id": target, "status": "promoted", "action_id": action_id}


def remeasure(db: Db, version_id: int, actor_user_id: int, reason: str | None) -> dict:
    """[재측정 지시]. 보류한 판만. 다시 재는 일은 CI 가 같은 판 이름으로 다시 보고하는 것이다."""
    row = version(db, version_id, lock=True)
    if row["status"] != "held":
        raise Conflict("보류한 판만 다시 잴 수 있습니다.")
    return {"engine_version_id": version_id, "status": "held", "action_id": act(db, version_id, "remeasure", actor_user_id, reason)}


# --- 배포 잠금 --------------------------------------------------------------

def _peek_lock(db: Db) -> dict | None:
    return db.one("SELECT * FROM ops_lock WHERE lock_name = %s", LOCK)


def hold_lock(db: Db) -> dict:
    """잠금 줄을 쥔다. 배포에 얽힌 모든 조작이 이 줄을 가장 먼저 잡아 차례가 정해진다. 줄은 0005_rest_tables.sql 이 만든다."""
    row = db.one("SELECT * FROM ops_lock WHERE lock_name = %s", LOCK, lock=True)
    if row is None:
        raise LookupError("배포 잠금 줄이 없음. db/apply.py 를 먼저 돌려야 함")
    return row


def _state(lock: dict) -> Literal["free", "held", "expired"]:
    if lock["version_id"] is None:
        return "free"
    return "held" if lock["expires_at"] > now() else "expired"


def lock_state(db: Db) -> tuple[str, dict | None]:
    """감시와 상태 확인이 본다. ('free' | 'held' | 'expired', 잠금 줄)."""
    lock = _peek_lock(db)
    return (_state(lock), lock) if lock else ("free", None)


def steady(db: Db) -> tuple | None:
    """교체하는 중이 아니면 (현행 판, 마지막으로 교체가 끝난 때). 앞뒤로 물어 둘이 같으면 그 사이 모델이 바뀌지 않은 것. 되돌리려다 본래 판으로 돌아온 것도 때가 달라 안다."""
    state, lock = lock_state(db)
    return (champion_id(db, "judge_model"), lock and lock["last_finished_at"]) if state == "free" else None


def why_busy(db: Db) -> str | None:
    """다른 배포나 되돌리기가 도는 동안에는 새 배포를 받지 않는다. 받아 적어도 배포 작업이 잠금에 막혀 실패한다(이슈 #637)."""
    champion = champion_id(db, "judge_model")
    if lock_state(db)[0] != "free" or (champion is not None and manual_rollback_waiting(db, champion)):
        return "배포나 되돌리기가 진행 중입니다. 끝난 뒤에 누를 수 있습니다."
    return no_way_back(db)


def pressed(db: Db) -> list[int]:
    """[승격 진행]을 눌렀고 배포 작업이 아직 시작하지 않은 판정 판. 끝난 것은 둘로 안다.

    그 판의 배포가 실패함: 알림의 번호로 가른다. 통과 알림 뒤에 실패 알림이 있으면 끝남(때는 초까지만 적혀 같은 초를 가르지 못한다).
    누른 뒤에 다른 배포가 끝남: 그 작업은 잠금에 막혀 벌써 멈췄다."""
    champion = champion_id(db, "judge_model")
    rows = db.all("SELECT ev.engine_version_id AS id, ev.base_version_id FROM engine_version ev WHERE ev.kind = 'judge_model' AND ev.status = 'passed' "
                  "AND EXISTS (SELECT 1 FROM release_record r WHERE r.engine_version_id = ev.engine_version_id AND r.approval_ref IS NOT NULL)")
    return [r["id"] for r in rows if r["base_version_id"] == champion and db.scalar(
        "SELECT kind FROM ops_notification WHERE engine_version_id = %s AND kind IN ('promote_ready','failed') ORDER BY note_id DESC LIMIT 1", r["id"]) != "failed" and _since_last_finish(
        db, "SELECT acted_at AS at FROM ops_action WHERE engine_version_id = %s AND action_kind = 'promote' AND actor_user_id IS NOT NULL ORDER BY action_id DESC LIMIT 1", r["id"])]


def manual_rollback_waiting(db: Db, version_id: int) -> bool:
    """운영자의 되돌리기 요청이 아직 끝나지 않았는가."""
    return _waiting(db, version_id) is not None


def _waiting(db: Db, version_id: int) -> dict | None:
    """끝나지 않은 되돌리기 요청"""
    last = "SELECT action_id, to_version_id, done_at, acted_at AS at FROM ops_action WHERE engine_version_id = %s AND action_kind = 'manual_rollback' ORDER BY action_id DESC LIMIT 1"
    row = db.one(last, version_id)
    return row if row and row["done_at"] is None and _since_last_finish(db, last, version_id) else None


def _done(db: Db, action_id: int, to: int | None) -> None:
    db.run("UPDATE ops_action SET to_version_id = %s, done_at = %s WHERE action_id = %s", to, now(), action_id)


def rollback_alerted(db: Db, version_id: int) -> bool:
    """감시가 되돌려야 한다고 알렸는가(rollback_needed)."""
    return _since_last_finish(db, "SELECT created_at AS at FROM ops_notification WHERE engine_version_id = %s "
                                  "AND kind = 'rollback_needed' ORDER BY note_id DESC LIMIT 1", version_id)


def _since_last_finish(db: Db, sql: str, version_id: int) -> bool:
    row, lock = db.one(sql, version_id), _peek_lock(db)
    finished = lock and lock["last_finished_at"]
    return row is not None and (finished is None or row["at"] >= finished)


def begin(db: Db, version_id: int, mode: Literal["release", "rollback"]) -> dict:
    """잠금과 재확인을 한 트랜잭션에서. 돌아갈 직전 값 셋을 함께 돌려준다. going_home: 앞선 시도가 본래 판으로 돌아오다 멈춘 것. 이어받은 쪽은 previous 로 다시 가지 않고 본래 판만 세운다."""
    lock = hold_lock(db)
    row = version(db, version_id, kind="judge_model", lock=True)
    state = _state(lock)
    if state == "held":
        raise Conflict("다른 배포나 되돌리기가 잠금을 쥐고 있습니다.")
    champion = champion_id(db, "judge_model")
    if mode == "release":
        if state == "expired":
            raise Conflict("중간에 멈춘 배포를 먼저 정리해야 합니다.")
        previous = _check_release(db, row, champion)
        step = "promoting"
    elif state == "expired":
        if version_id != lock["version_id"]:
            raise Conflict("만료된 잠금에 적힌 판부터 되돌려야 합니다.")
        previous = {"version_id": lock["prev_version_id"], "image_tag": lock["prev_image_tag"],
                    "alias_version": lock["prev_alias_version"]}
        step = lock["step"]  # 어디까지 갔다가 멈췄는지가 끝낼 때의 상태를 정한다
    else:
        if version_id != champion:
            raise Conflict("지금 쓰는 판만 되돌릴 수 있습니다.")
        if not (manual_rollback_waiting(db, version_id) or rollback_alerted(db, version_id)):
            raise Conflict("되돌릴 까닭(감시 알림·운영자 요청·만료된 잠금)이 없습니다.")
        previous = _three(db, rollback_target(db, version_id))
        if previous["version_id"] is None or version(db, previous["version_id"])["status"] != "promoted":
            raise Conflict("돌아갈 앞 판이 없습니다.")
        if (images_kept(db) or {}).get(previous["image_tag"]) is False:
            raise Conflict(NO_IMAGE)
        step = ROLLING_BACK
    began = now()
    holder, expires = f"{mode}-{secrets.token_hex(8)}", began + LOCK_TTL
    db.run("UPDATE ops_lock SET holder = %s, acquired_at = %s, expires_at = %s, version_id = %s, prev_version_id = %s, "
           "prev_image_tag = %s, prev_alias_version = %s, step = %s, stop_requested = %s WHERE lock_name = %s",
           holder, began, expires, version_id, previous["version_id"], previous["image_tag"], previous["alias_version"],
           step, bool(lock["stop_requested"]) if state == "expired" else False, LOCK)
    call_stat.switching(db, version_id, began)
    return {"lock_holder": holder, "expires_at": expires, "previous": previous, "going_home": step == GOING_HOME}


def _check_release(db: Db, row: dict, champion: int | None) -> dict:
    found = turn(db, row["engine_version_id"])  # 잠금을 쥔 채 다시 본다. 물은 뒤에 온 멈춤도 여기서 걸린다
    if found["state"] != "go":
        raise Conflict(f"배포하지 않습니다: {found['why'] or '아직 승격할 때가 아님'}")
    return _three(db, champion)


def _three(db: Db, version_id: int | None) -> dict:
    release = release_of(db, version_id) if version_id is not None else None
    return {"version_id": version_id, "image_tag": release and release["image_tag"], "alias_version": alias_of(db, version_id)}


def _held(db: Db, version_id: int, holder: str) -> dict:
    lock = hold_lock(db)
    if lock["version_id"] != version_id:
        raise NotFound()
    if lock["holder"] != holder:
        raise Conflict("잠금을 쥔 작업이 아닙니다.")
    return lock


def promoted(db: Db, version_id: int, holder: str, alias_version: str) -> dict:
    """배포를 시작하는 요청. 멈춤 확인과 현행 판 이동이 한 트랜잭션이라, 먼저 온 멈춤은 반드시 배포를 막는다."""
    lock = _held(db, version_id, holder)
    if _state(lock) == "expired":
        raise Conflict("잠금이 만료됐습니다.")
    if lock["step"] != "promoting":
        raise Conflict("승격할 차례가 아닙니다.")
    if lock["stop_requested"]:
        raise Conflict("운영자가 멈췄습니다. 별칭을 되돌리고 rolled-back 을 불러야 합니다.")
    set_champion(db, "judge_model", version_id)
    set_status(db, version_id, "promoted")
    act(db, version_id, "promote", None, json.dumps({"mlflow_alias_version": alias_version}))
    db.run("UPDATE ops_lock SET step = 'deploying' WHERE lock_name = %s", LOCK)
    return {"engine_version_id": version_id, "status": "promoted"}


def finish(db: Db, version_id: int, holder: str, *, image_tag: str, image_digest: str | None, alias_version: str,
           previous_image_tag: str | None) -> dict:
    """확인까지 마침. 배포한 이미지·별칭·현행 판이 같은 판인지 보고 잠금을 놓는다."""
    lock = _held(db, version_id, holder)
    if lock["step"] != "deploying":
        raise Conflict("배포를 시작하지 않은 판입니다.")
    if lock["stop_requested"]:
        raise Conflict("운영자가 멈췄습니다. 되돌려야 합니다.")
    release = release_of(db, version_id)
    if (image_tag, alias_version, previous_image_tag, champion_id(db, "judge_model")) != \
            (release["image_tag"], alias_of(db, version_id), lock["prev_image_tag"], version_id):
        raise Conflict("배포한 이미지·별칭·현행 판이 서로 다릅니다. 되돌려야 합니다.")
    missing = [k for k in ("image_tag", "model_version", "eval_report_ref", "seed", "lib_versions") if release[k] is None]
    if missing:
        raise Conflict("릴리스 기록에 빈 칸이 있습니다: " + ", ".join(missing))
    db.run("UPDATE release_record SET deployed = TRUE, image_digest = %s WHERE release_id = %s", image_digest, release["release_id"])
    gates.release(db, "G9", "engine_version", [version_id], kind="system", reason="배포 확인",
                  only_if_blocked=True)
    _free(db)
    return {"engine_version_id": version_id, "status": "promoted", "deployed": True}


def rolled_back(db: Db, version_id: int, holder: str, failed_step: FailedStep, reason: str | None = None) -> dict:
    """되돌림 마침. 현행 판을 잠금에 적힌 돌아갈 판으로(첫 판이면 비움). 서버의 이미지와 별칭은 부르는 쪽이 먼저 되돌린다."""
    lock = _held(db, version_id, holder)
    row = version(db, version_id, lock=True)
    was_champion = champion_id(db, "judge_model") == version_id
    if was_champion:
        set_champion(db, "judge_model", lock["prev_version_id"])
    # 멈춤이 먼저다. 현행 판이 된 적이 없으면(별칭만 옮기다 실패) 통과한 판 그대로라 다시 배포할 수 있다
    status = "stopped" if lock["stop_requested"] else "rolled_back" if was_champion else row["status"]
    set_status(db, version_id, status)
    label, why = row["version_label"], reason or failed_step
    if was_champion:
        asked = _waiting(db, version_id)
        _done(db, asked["action_id"] if asked else act(db, version_id, "auto_rollback", None, why), lock["prev_version_id"])
        gates.blocked(db, "G9", "engine_version", [version_id], reason=why)
        notify(db, "rolled_back", f"{label} 을 이전 판으로 되돌렸습니다({why}).", version_id)
    else:
        notify(db, "failed", f"{label} 배포를 시작하기 전에 멈췄습니다({why}). 현행 판은 그대로입니다.", version_id)
    _free(db)
    return {"engine_version_id": version_id, "status": status, "champion_version_id": champion_id(db, "judge_model")}


def _free(db: Db) -> None:
    db.run("UPDATE ops_lock SET holder = NULL, acquired_at = NULL, expires_at = NULL, version_id = NULL, "
           "prev_version_id = NULL, prev_image_tag = NULL, prev_alias_version = NULL, stop_requested = FALSE, "
           "step = NULL, last_finished_at = %s WHERE lock_name = %s", now(), LOCK)
