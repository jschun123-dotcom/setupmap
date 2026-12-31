"""저장한 자료 판으로 다시 학습하고, 게이트를 지난 판을 운영자가 눌러 배포한다 (M18, 이슈 #582 단계 2와 3, 결정 148, 151).

    [저장], [다시 학습] asked → (worker 가 GitLab 을 부름) called → (CI 가 시작함) running → passed · failed · lost
    [배포]      asked → called → running → done · failed · lost

- api 는 요청만 적는다. 열쇠는 worker 에만 있다. 결과는 CI 가 자기 토큰으로 알려 온다(GitLab 을 읽는 열쇠는 없다)
- 한 번에 하나. 끝나지 않은 학습이 있으면 다시 누를 수 없고, 실패하거나 소식이 끊기면 다시 누를 수 있다. 누를 때마다 새 판 번호를 쓴다
- 자료는 그때 저장한 판의 것이다. 학습하는 동안에는 새 판을 저장할 수 없다(service.save). 그 사이 지워 달라는 요청이 오면 넘기지 않는다
- 학습이 끝난 뒤에 온 삭제 요청도 배포를 막는다. [배포], 꾸러미, 배포 작업의 물음과 시작, 마지막 올림에서 다시 본다
"""
import re
import secrets
from datetime import timedelta

from ...api.errors import Conflict, NotFound
from ...db import Db, now
from ..m14_scoring import judge_gate
from ..m15_release import service as release
from . import rules, service

OPEN, SHOWN = ("asked", "called", "running"), 20
QUIET = timedelta(hours=2)       # 이만큼 소식이 없으면 끊긴 것으로 본다. 가장 긴 작업(이미지 짓기)이 60분
CALLING = timedelta(minutes=15)  # 부르는 중에 worker 가 바뀌어 파이프라인 번호를 받지 못한 것
NO_KEY = "열쇠가 등록되지 않았습니다. GitLab의 파이프라인 트리거 열쇠를 방에 등록해야 합니다."
READY = "저장하면 점검과 학습과 게이트가 저절로 돕니다. 실패했을 때 [다시 학습]으로 다시 돌립니다. 게이트를 지난 판은 [배포]를 눌러야 나갑니다."
ERASED = "이 판이 배운 자료에 지워 달라는 요청이 왔습니다. 그 자료를 뺀 새 판을 저장해 다시 학습해 주세요."
ENDED = "이미 끝난 학습입니다. 화면에서 다시 눌러야 합니다."
OTHER = "다른 파이프라인이 맡은 학습입니다."
LOST = "소식이 끊겼습니다. 다시 누를 수 있습니다."
FIRST_FREE = 5  # R5b 까지는 저장소의 판이 썼다


# ---------- 화면 ----------

def overview(db: Db) -> dict:
    ready = _has_key(db)
    runs = db.all("SELECT r.*, u.masked_name AS asked_name FROM training_run r JOIN v_user_masked u ON u.user_id = r.asked_by ORDER BY r.run_no DESC LIMIT %s", SHOWN)
    numbers = [v["version_no"] for v in db.all("SELECT version_no FROM training_version ORDER BY version_no DESC")]
    return {"ready": ready, "message": READY if ready else NO_KEY, "runs": [_shown(db, r) for r in runs],
            "versions": [{"version_no": n, "why_not": why_not(db, n)} for n in numbers]}


def why_not(db: Db, version_no: int) -> str | None:
    """이 판을 다시 학습할 수 없는 까닭."""
    if not _has_key(db):
        return NO_KEY
    if db.scalar("SELECT COUNT(*) FROM training_run WHERE open_mark = 'open'"):
        return "학습하는 중입니다. 끝난 뒤에 누를 수 있습니다."
    if db.scalar("SELECT COUNT(*) FROM training_run WHERE deploy_state IN ('asked','called','running')"):
        return "배포하는 중입니다. 끝난 뒤에 누를 수 있습니다."
    champion = release.champion_id(db, "judge_model")
    for r in db.all("SELECT engine_version_id FROM training_run WHERE version_no = %s AND engine_version_id IS NOT NULL", version_no):
        row = release.version(db, r["engine_version_id"])
        if row["engine_version_id"] == champion:
            return "지금 쓰는 판정 모델이 이 자료로 배웠습니다."
        if row["status"] == "passed" and row["base_version_id"] == champion:
            return "이 자료로 배운 판이 게이트를 지나 배포를 기다립니다."
    return _why_not_data(db, _version(db, version_no))


def ask(db: Db, version_no: int, user_id: int) -> int:
    """[다시 학습]. 요청만 적는다."""
    release.hold_lock(db)  # 두 사람이 함께 눌러도 차례가 정해지게. 배포에 얽힌 일은 모두 이 줄을 먼저 잡는다
    _version(db, version_no)
    if why := why_not(db, version_no):
        raise Conflict(why)
    number, at = db.next_id("training_run"), now()
    db.insert("training_run", run_no=number, version_no=version_no, version_label=f"judge@{_next_number(db)}", state="asked", open_mark="open",
              asked_by=user_id, asked_at=at, moved_at=at)
    return number


def deploy(db: Db, run_no: int, user_id: int, reason: str | None = None) -> dict:
    """[배포]. 게이트를 지난 판만. 승격을 적고 배포 작업을 부르게 한다. 부르기가 실패했으면 다시 누를 수 있다."""
    release.hold_lock(db)
    run = _run(db, "run_no", run_no)
    if why := _why_not_deploy(db, run):
        raise Conflict(why)
    version_id = run["engine_version_id"]
    release.check_promotable(db, release.version(db, version_id, kind="judge_model", lock=True))
    if release.release_of(db, version_id)["approval_ref"] is None:
        done = release.promote_judge(db, version_id, user_id, reason)
    else:  # 앞서 눌렀지만 배포 작업이 시작되지 못한 판
        done = {"engine_version_id": version_id, "status": "passed", "action_id": release.act(db, version_id, "promote", user_id, reason)}
    db.run("UPDATE training_run SET deploy_state = 'asked', deploy_reason = NULL, deploy_ticket = NULL, deploy_pipeline_id = NULL, deploy_url = NULL, deploy_moved_at = %s WHERE run_no = %s", now(), run_no)
    return done


def promote(db: Db, version_id: int, user_id: int, reason: str | None) -> dict:
    """저장소에서 올린 판의 [배포]. 웹의 판과 같은 까닭으로 거절한다."""
    release.hold_lock(db)  # 두 판을 잇달아 눌러도 차례가 정해지게
    if why := why_busy(db, version_id):
        raise Conflict(why)
    return release.promote_judge(db, version_id, user_id, reason)


def why_busy(db: Db, version_id: int) -> str | None:
    """한 번에 하나만 배포한다. 도는 배포와 되돌리기, 눌렀지만 작업이 아직 시작하지 않은 다른 판까지 본다."""
    if why := release.why_busy(db):
        return why
    web = {r["engine_version_id"]: r["deploy_state"] for r in db.all("SELECT engine_version_id, deploy_state FROM training_run WHERE engine_version_id IS NOT NULL")}
    waiting = {v for v, state in web.items() if state in OPEN} | {v for v in release.pressed(db) if v not in web}  # 웹의 판은 부르기가 실패했으면 끝난 것
    if waiting - {version_id}:
        return "다른 판의 배포가 진행 중입니다. 끝나거나 멈춘 뒤에 누를 수 있습니다."
    return None


def run_of(db: Db, engine_version_id: int) -> int | None:
    """그 판을 만든 웹의 학습. 운영 콘솔의 [승격 진행]도 이 길로 온다."""
    return db.scalar("SELECT run_no FROM training_run WHERE engine_version_id = %s", engine_version_id)


def why_erased(db: Db, engine_version_id: int) -> str | None:
    """이 판정 모델이 배운 웹의 자료에, 저장한 뒤 지워 달라는 요청이 왔나. 저장소에서 올린 판도 웹의 자료를 합쳐 배웠으면 같다."""
    data = (release.release_of(db, engine_version_id) or {}).get("data_hash")
    learned = db.all("SELECT DISTINCT v.version_no, v.saved_at FROM training_run r JOIN training_version v ON v.version_no = r.version_no "
                     "WHERE r.engine_version_id = %s OR r.data_hash = %s", engine_version_id, data)
    return ERASED if any(service.has_erased(db, v) for v in learned) else None


def stop_erased(db: Db, engine_version_id: int) -> None:
    if why := why_erased(db, engine_version_id):
        raise Conflict(why)


def _shown(db: Db, r: dict) -> dict:
    version_id, gate, rel, status, far = r["engine_version_id"], None, {}, None, None
    if version_id:
        status, rel, got = release.version(db, version_id)["status"], release.release_of(db, version_id) or {}, judge_gate.result(db, version_id) or {}
        gate = {"score": _recall(got.get("miss10")), "lo": _recall(got.get("miss10_hi")), "hi": _recall(got.get("miss10_lo")),
                "champion": _recall(got.get("champion_miss10")), "p95_ms": got.get("p95_ms"), "leaks": got.get("leak_overlap"),
                "cells": [{"name": k, "state": v} for k, v in sorted((got.get("cells") or {}).items())]}
        far = ((got.get("parts") or {}).get("unseen") or {}).get("diff")
    out = {k: r[k] for k in ("run_no", "version_no", "version_label", "state", "stage", "reason", "pipeline_id", "pipeline_url", "data_hash", "asked_at", "moved_at")}
    out |= {"release_name": _name(r["release_number"]), "asked_by": r["asked_name"], "engine_status": status, "code_commit": rel.get("code_commit"),
            "mlflow_run_id": rel.get("mlflow_run_id"), "gate": gate,
            "deploy": {"state": r["deploy_state"], "reason": r["deploy_reason"], "url": r["deploy_url"], "why_not": _why_not_deploy(db, r)}}
    return out | {"line": _line(db, out, rel, far)}


def _recall(miss: float | None) -> float | None:
    return None if miss is None else round(1 - float(miss), 4)


def _line(db: Db, r: dict, rel: dict, far: dict | None = None) -> str | None:
    """deploy/judge_releases.md 의 표에 옮길 한 줄. far: 처음 보는 분야에서 앞 판과의 차이. 이름을 받기 전에 멈춘 것은 판이 아니라 없다."""
    if r["release_name"] is None:
        return None
    short, gate = (lambda v: v[:8] if v else "없음"), r["gate"]
    v = service.version(db, r["version_no"])
    if gate is None or gate["score"] is None:
        told = "재기 전에 멈춤" if r["state"] in ("failed", "lost") else "재는 중"
    else:
        told = f"{'통과' if r['state'] == 'passed' else '탈락'}. recall@3 {gate['score'] * 100:.1f}({gate['lo'] * 100:.1f}~{gate['hi'] * 100:.1f}), p95 {gate['p95_ms']}ms"
    unseen = f"{far['mean'] * 100:+.1f}({far['lo'] * 100:+.1f}~{far['hi'] * 100:+.1f})" if far else "재지 않음"
    end = {"promoted": "배포", "rolled_back": "배포 뒤 되돌림", "stopped": "멈춤", "passed": "배포를 기다림"}.get(r["engine_status"], "미배포")
    cells = [r["release_name"], f"자료만: 웹의 {rules.d_name(r['version_no'])}(더함 {v['added_count']}{f', 그 가운데 증강 {made}' if (made := v['augmented_count']) else ''}, 바꿈 {v['edited_count']}, 뺌 {v['removed_count']})", short(rel.get("code_commit")), short(r["data_hash"]),
             v["exam_print"], short(rel.get("mlflow_run_id")), (rel.get("image_tag") or "없음").rpartition(":")[2], told, unseen,
             end + (f". {r['reason']}" if r["reason"] else "")]
    return "| " + " | ".join(" ".join(c.replace("|", "/").split()) for c in cells) + " |"


def _why_not_deploy(db: Db, r: dict) -> str | None:
    if r["state"] != "passed" or r["engine_version_id"] is None:
        return "게이트를 지난 뒤에 배포할 수 있습니다."
    row = release.version(db, r["engine_version_id"])
    if row["status"] != "passed":
        return {"promoted": "배포한 판입니다.", "rolled_back": "배포한 뒤 되돌린 판입니다. 다시 학습해야 합니다.", "stopped": "운영자가 멈춘 판입니다."}.get(row["status"], "배포할 수 없는 판입니다.")
    if r["deploy_state"] in OPEN:
        return "배포하는 중입니다."
    if why := why_busy(db, r["engine_version_id"]):
        return why
    if why := why_erased(db, r["engine_version_id"]):
        return why
    if row["base_version_id"] != release.champion_id(db, "judge_model"):
        return "견준 뒤에 쓰는 판이 바뀌었습니다. 다시 학습해야 합니다."
    if not _has_key(db):
        return NO_KEY
    if db.scalar("SELECT COUNT(*) FROM training_run WHERE open_mark = 'open'"):
        return "다른 학습이 끝난 뒤에 배포할 수 있습니다."
    return None


# ---------- worker ----------

def has_work(db: Db, ready: bool) -> bool:
    """쓸 일이 있을 때만 쓰기 트랜잭션을 연다."""
    link = db.one("SELECT has_key FROM training_link WHERE link_name = 'gitlab'")
    return link is None or bool(link["has_key"]) != ready or bool(_silent(db)) or \
        bool(db.scalar("SELECT COUNT(*) FROM training_run WHERE state = 'asked' OR deploy_state = 'asked'"))


def tell_key(db: Db, ready: bool) -> None:
    if db.run("UPDATE training_link SET has_key = %s, told_at = %s WHERE link_name = 'gitlab'", int(ready), now()) == 0 and \
            db.one("SELECT link_name FROM training_link WHERE link_name = 'gitlab'") is None:
        db.insert("training_link", link_name="gitlab", has_key=int(ready), told_at=now())


def give_up(db: Db) -> None:
    for run_no, what in _silent(db):
        if what == "train":
            _close(db, run_no, "lost", LOST)
        else:
            _deploy(db, run_no, "lost", LOST)


def claim(db: Db) -> dict | None:
    """부를 것 하나를 '불렀음'으로 적고 돌려준다. 무엇을 보내는지는 여기서만 정한다."""
    release.hold_lock(db)
    run = db.one("SELECT * FROM training_run WHERE state = 'asked' OR deploy_state = 'asked' ORDER BY run_no LIMIT 1", lock=True)
    if run is None:
        return None
    number = run["version_label"].partition("@")[2]
    if run["state"] == "asked":
        db.run("UPDATE training_run SET state = 'called', moved_at = %s WHERE run_no = %s", now(), run["run_no"])
        data = db.scalar("SELECT data_hash FROM training_version WHERE version_no = %s", run["version_no"])
        return {"run_no": run["run_no"], "what": "train", "variables": {"JUDGE_DATA": data[:8], "JUDGE_NEXT": number}}
    _deploy(db, run["run_no"], "called")
    ticket = secrets.token_hex(16)
    db.run("UPDATE training_run SET deploy_ticket = %s WHERE run_no = %s", ticket, run["run_no"])
    return {"run_no": run["run_no"], "what": "deploy", "variables": {"JUDGE_DEPLOY": number, "JUDGE_TICKET": ticket}}


def called(db: Db, turn: dict, pipeline_id: int, url: str | None) -> None:
    if turn["what"] == "train":  # CI 가 먼저 알려 왔을 수 있어 상태는 건드리지 않는다
        db.run("UPDATE training_run SET pipeline_id = %s, pipeline_url = %s WHERE run_no = %s", pipeline_id, url, turn["run_no"])
    else:  # 그 사이 다시 눌렀으면 표가 달라 적지 않는다
        db.run("UPDATE training_run SET deploy_pipeline_id = %s, deploy_url = %s WHERE run_no = %s AND deploy_ticket = %s",
               pipeline_id, url, turn["run_no"], turn["variables"]["JUDGE_TICKET"])


def not_called(db: Db, turn: dict, why: str) -> None:
    """부르지 못했다. 답만 받지 못했고 CI 는 벌써 시작했으면 그대로 둔다."""
    run = _run(db, "run_no", turn["run_no"], lock=True)
    if turn["what"] == "train":
        if run["state"] == "called":
            _close(db, turn["run_no"], "failed", why)
    elif run["deploy_state"] == "called" and run["deploy_pipeline_id"] is None and run["deploy_ticket"] == turn["variables"]["JUDGE_TICKET"]:
        _deploy(db, turn["run_no"], "failed", why)


def _silent(db: Db) -> list[tuple[int, str]]:
    old, calling = now() - QUIET, now() - CALLING
    trains = db.all("SELECT run_no FROM training_run WHERE open_mark = 'open' AND state <> 'asked' AND (moved_at < %s OR (state = 'called' AND pipeline_id IS NULL AND moved_at < %s))", old, calling)
    deploys = db.all("SELECT run_no FROM training_run WHERE deploy_state IN ('called','running') AND (deploy_moved_at < %s OR (deploy_state = 'called' AND deploy_pipeline_id IS NULL AND deploy_moved_at < %s))", old, calling)
    return [(r["run_no"], "train") for r in trains] + [(r["run_no"], "deploy") for r in deploys]


# ---------- CI ----------

def for_ci(db: Db) -> dict:
    """validate 가 현행 판과 함께 받는 것. 현행 판이 웹의 자료로 배웠으면 뒤의 판도 그 자료 위에서 잰다."""
    champion = release.champion_id(db, "judge_model")
    data = (release.release_of(db, champion) or {}).get("data_hash") if champion else None
    source = db.one("SELECT r.release_number, v.data_hash FROM training_run r JOIN training_version v ON v.version_no = r.version_no "
                    "WHERE r.data_hash = %s ORDER BY r.run_no DESC LIMIT 1", data) if data else None
    mine = db.scalar("SELECT release_number FROM training_run WHERE engine_version_id = %s", champion) if champion else None
    used = db.all("SELECT version_label, release_number FROM training_run ORDER BY run_no")
    return {"web_data": source and source["data_hash"][:8], "web_release": _name(mine),
            "web_used": {"labels": [u["version_label"] for u in used], "names": [_name(u["release_number"]) for u in used if u["release_number"]]}}


def data_for_ci(db: Db, data8: str) -> dict:
    """합칠 줄. 저장한 뒤에 지워 달라는 요청이 왔거나 바탕이 바뀌었으면 넘기지 않는다."""
    v = db.one("SELECT * FROM training_version WHERE data_hash LIKE %s ORDER BY version_no DESC LIMIT 1", data8 + "%")
    if v is None:
        raise NotFound()
    if why := _why_not_data(db, v):
        raise Conflict(why)
    return {k: v[k] for k in ("data_hash", "base_version", "exam_sha", "body")}


def step(db: Db, number: str, body: dict) -> dict:
    """CI 가 어디까지 왔는지 알려 온다. 끝난 학습에는 받지 않는다(옛 파이프라인을 GitLab 에서 다시 돌린 때)."""
    if body["stage"] == "check":  # 이름을 정할 수 있다. 다른 길과 같은 차례로 잠근다
        release.hold_lock(db)
    run = _run(db, "version_label", f"judge@{number}", lock=True)
    if body["stage"] == "deploy":
        _check_deploy(db, run, body["pipeline_id"], body["ticket"])
        _deploy(db, run["run_no"], body["state"], body["reason"])
        return {"release_name": _name(run["release_number"])}
    if run["state"] not in ("called", "running"):
        raise Conflict(ENDED)
    if None not in (run["pipeline_id"], body["pipeline_id"]) and run["pipeline_id"] != body["pipeline_id"]:
        raise Conflict(OTHER)
    if body["state"] == "failed":
        _close(db, run["run_no"], "failed", body["reason"])
        return {"release_name": _name(run["release_number"])}
    if body["state"] == "done":
        raise Conflict("학습의 끝은 판의 보고로 정합니다.")
    if run["state"] == "called" and body["stage"] != "check":
        raise Conflict("점검부터 시작해야 합니다.")
    name = run["release_number"]
    if name is None:
        if body["stage"] != "check" or body["floor"] is None:
            raise Conflict("릴리스 이름을 정하지 못했습니다.")
        name = 1 + max(FIRST_FREE, body["floor"], db.scalar("SELECT COALESCE(MAX(release_number), 0) FROM training_run"))
    keep = {k: body[k] for k in ("pipeline_id", "data_hash", "manifest_sha") if body[k] is not None}
    sets = {"state": "running", "stage": body["stage"], "release_number": name, "moved_at": now(), **keep}
    db.run(f"UPDATE training_run SET {', '.join(f'{k} = %s' for k in sets)} WHERE run_no = %s", *sets.values(), run["run_no"])
    return {"release_name": _name(name)}


def is_run(db: Db, version_label: str) -> bool:
    return bool(db.scalar("SELECT COUNT(*) FROM training_run WHERE version_label = %s", version_label))


def check_report(db: Db, version_label: str, pipeline_id: int | None) -> None:
    """지금 도는 학습의, 그 파이프라인이 보낸 보고만 받는다. 소식이 끊겨 끝낸 학습은 늦은 보고로 되살아나지 않는다."""
    release.hold_lock(db)  # 다른 길과 같은 차례로 잠근다. 보고를 적는 동안 끊긴 것으로 바뀌지 않는다
    run = _run(db, "version_label", version_label, lock=True)
    if run["state"] != "running":
        raise Conflict("점검부터 시작해야 합니다." if run["state"] in OPEN else ENDED)
    if pipeline_id is None or run["pipeline_id"] != pipeline_id:
        raise Conflict(OTHER)


def reported(db: Db, version_label: str, version_id: int, status: str, reasons: list) -> None:
    """판의 보고를 적었다(check_report 뒤에). 보고와 같은 트랜잭션에서 학습을 끝낸다."""
    run = _run(db, "version_label", version_label, lock=True)
    db.run("UPDATE training_run SET engine_version_id = %s, stage = 'record' WHERE run_no = %s", version_id, run["run_no"])
    _close(db, run["run_no"], "passed" if status == "passed" else "failed", ". ".join(map(str, reasons)) or None)


def _check_deploy(db: Db, run: dict, pipeline_id: int | None, ticket: str | None) -> None:
    """지금 누른 배포의 파이프라인만. 다시 누른 뒤에 앞 파이프라인이 늦게 와도 받지 않는다.

    번호는 GitLab 의 답을 받은 worker 가 적는다. 배포 작업이 그보다 먼저 왔으면 부를 때 넘긴 표를 보고 여기서 적는다.
    번호가 적힌 뒤에는 표로 바꿀 수 없다. run 은 잠근 줄이라 둘이 함께 와도 하나만 묶인다."""
    if run["deploy_state"] not in ("called", "running"):
        raise Conflict("배포를 누른 판이 아닙니다.")
    if pipeline_id is not None and run["deploy_pipeline_id"] is None and ticket is not None and run["deploy_ticket"] == ticket:
        db.run("UPDATE training_run SET deploy_pipeline_id = %s WHERE run_no = %s", pipeline_id, run["run_no"])
    elif pipeline_id is None or run["deploy_pipeline_id"] != pipeline_id:
        raise Conflict("다른 파이프라인이 맡은 배포입니다.")


def package(db: Db, number: str, pipeline_id: int | None, ticket: str | None) -> dict:
    """[배포]를 누른 판의 배포 작업이 받아 가는 것. 학습 파이프라인의 산출물 대신이다."""
    run = _run(db, "version_label", f"judge@{number}", lock=True)
    _check_deploy(db, run, pipeline_id, ticket)
    version_id = run["engine_version_id"]
    stop_erased(db, version_id)
    rel, gate = release.release_of(db, version_id), judge_gate.result(db, version_id)
    _deploy(db, run["run_no"], "running")
    return {"run": {"version": number, "data_version": rel["data_hash"][:8], "commit": rel["code_commit"], "kind": rel["change_kind"], "fault": ""},
            "card": {"mlflow_run_id": rel["mlflow_run_id"], "model_version": rel["model_version"]}, "eval_report": {"cells": gate["cells"]},
            "smoke": {"ok": True, "image_digest": None}, "record": {"engine_version_id": version_id}, "manifest_sha": run["manifest_sha"]}


# ---------- 안쪽 ----------

def _has_key(db: Db) -> bool:
    return bool(db.scalar("SELECT has_key FROM training_link WHERE link_name = 'gitlab'"))


def _name(number: int | None) -> str | None:
    return f"R{number}" if number else None


def _version(db: Db, version_no: int) -> dict:
    v = db.one("SELECT version_no, base_version, exam_sha, saved_at FROM training_version WHERE version_no = %s", version_no)
    if v is None:
        raise NotFound()
    return v


def _run(db: Db, column: str, value: int | str, lock: bool = False) -> dict:
    r = db.one(f"SELECT * FROM training_run WHERE {column} = %s", value, lock=lock)
    if r is None:
        raise NotFound()
    return r


def _why_not_data(db: Db, v: dict) -> str | None:
    k = rules.keys()
    if (v["base_version"], v["exam_sha"]) != (k.base, k.exam_sha):
        return "이 판을 저장한 뒤에 바탕 자료나 시험 묶음이 바뀌었습니다. 새로 올려 저장해 주세요."
    if service.has_erased(db, v):
        return "이 판에는 저장한 뒤에 지워 달라고 한 자료가 있습니다. 이어 고쳐 새 판으로 저장한 뒤에 학습해 주세요."
    return None


def _next_number(db: Db) -> str:
    """지금까지 쓴 판정 모델의 판 번호 다음. 실패한 것의 번호도 다시 쓰지 않는다."""
    labels = [r["version_label"] for r in db.all("SELECT version_label FROM engine_version WHERE kind = 'judge_model' UNION SELECT version_label FROM training_run")]
    used = [tuple(map(int, m.groups())) for x in labels if (m := re.fullmatch(r"judge@(\d+)\.(\d+)\.(\d+)", x))]
    a, b, c = max(used, default=(0, 1, 0))
    return f"{a}.{b}.{c + 1}"


def _close(db: Db, run_no: int, state: str, reason: str | None) -> None:
    db.run("UPDATE training_run SET state = %s, open_mark = NULL, reason = %s, moved_at = %s WHERE run_no = %s", state, reason and reason[:1000], now(), run_no)


def _deploy(db: Db, run_no: int, state: str, reason: str | None = None) -> None:
    db.run("UPDATE training_run SET deploy_state = %s, deploy_reason = %s, deploy_moved_at = %s WHERE run_no = %s", state, reason and reason[:1000], now(), run_no)
