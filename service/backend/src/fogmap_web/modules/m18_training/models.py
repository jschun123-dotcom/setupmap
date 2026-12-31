"""배포의 진행, 버전 표와 이력 (M18, 이슈 #637, 수업의 화면 3과 4). 두 화면이 읽는 것은 overview 하나다.

- 상태 말은 학습 중, 탈락, 배포 대기, 배포 중, 서비스 중. 여기에 들지 않는 옛 판은 state 가 비고 note 에 한마디가 있다
- '서비스 중'은 배포 작업의 성공이 아니라 판정 모델의 /health 가 말하는 판(serving)으로 정한다
- 되돌리기는 서비스한 적 있는 앞 판 어느 것으로나 간다(m15_release/service.py why_not_to, 이슈 #658). 지워 달라는 요청을 들어주기 전의 자료로 배운 판으로는 가지 않는다
"""
from collections.abc import Callable

from ...api.errors import Conflict
from ...db import Db
from ..m05_judging import call_stat
from ..m14_scoring import judge_gate
from ..m15_release import service as release
from . import retrain, rules

TRAINING, FAILED, READY, DEPLOYING, SERVING = "학습 중", "탈락", "배포 대기", "배포 중", "서비스 중"
SHOWN, HISTORY = 30, 50
REAL = "NOT (ev.engine_version_id > 900000000 AND ev.engine_version_id < 910000000)"  # 시연 자료의 판은 빼고(auth/tour.py is_example)
BUSY = "배포나 되돌리기가 진행 중입니다. 끝난 뒤에 누를 수 있습니다."
PRESSED = "{} 판의 배포를 눌러 작업이 시작되기를 기다리고 있습니다. 배포가 끝나거나 '판과 채점표'에서 그 판을 멈춘 뒤에 누를 수 있습니다."  # 작업이 끝내 시작하지 않아도 풀 길
ERASED = "지워 달라는 요청이 오기 전의 자료로 배운 판이라 되돌릴 수 없습니다."
MOVED = "그 사이 지금 답하는 모델이 바뀌었습니다. 화면을 다시 보고 눌러 주세요."
NOTE = {"promoted": "앞서 서비스한 판", "rolled_back": "되돌린 판", "stopped": "멈춘 판", "aborted": "중단한 판"}


# 판마다 바뀐 것: ../deploy/judge_releases.md '릴리스 표'의 글(시험이 견줌). 옛 판이라 더 늘지 않는다
RECORDED = {
    "0.1.3": "R1 첫 판: 피처 둘(이름 유사도, 유사 연구 사용률), 로지스틱 회귀, 우주 자료",
    "0.1.4": "R2 코드만: 응답에 고른 까닭 칸. 재학습 없음",
    "0.1.5": "R3 자료만: 다섯 도메인으로 가르침, 도구 정답을 공식 저장소의 것으로",
    "0.1.6": "R4 모델만: 피처 아홉. 분류기는 규칙이 고른 로지스틱 회귀 그대로",
    "0.1.7": "R4 모델만: 피처 아홉에 쓴 연구 프로필 유사도(두 칸)를 더하고 분류기를 LightGBM으로. 자료는 그대로",
    "0.1.8": "R5a 일부러 고장: 준비되지 않는 판. 재학습 없음. 모델과 데이터는 0.1.7과 같음. 155초 뒤 배포 작업이 스스로 되돌림",
    "0.1.9": "R5b 일부러 고장: 배포 뒤 실패하는 판, 저절로 되돌림. 재학습 없음. 모델과 데이터는 0.1.7과 같음",
}
CHANGE = {"baseline": "첫 판", "redeploy": "바뀐 것 없이 다시 올림", "code": "코드만", "data": "데이터만", "model": "모델만", "mixed": "둘 이상을 함께", "incident": "장애 연습(일부러 고장)"}

# 어떤 모델인지(이슈 #657): 모델을 바꾼 판만 적는다. 그 판의 커밋에 있는 judge/model_config.yaml 의 learner 와 features. 모델을 바꾸는 판을 올리면 여기에 한 줄 더한다(시험이 막음)
FEATURE = {
    "name": "이름 유사도", "near20r": "유사 연구 사용률", "broad_task": "작업 유형 일치", "broad_data": "데이터 유형 일치",
    "line3": "기대 결과 유사도", "broad_result": "결과물 형태 일치", "popular": "분야 내 사용 빈도", "recent": "요즘 사용", "desc": "설명 유사도",
    "users_mean": "쓴 연구들과의 유사도", "users_max": "쓴 연구 가운데 가장 가까운 것과의 유사도",
}  # ../judge/app/model.py 의 FEATURES 와 같은 이름
LEARNER = {"logreg": "로지스틱 회귀", "lgbm": "LightGBM(순서 매기기)"}
NINE = ("name", "near20r", "broad_task", "broad_data", "line3", "broad_result", "popular", "recent", "desc")
MADE = {"0.1.3": ("logreg", ("name", "near20r")), "0.1.6": ("logreg", NINE), "0.1.7": ("lgbm", (*NINE, "users_mean", "users_max"))}
ENCODER = "E5-small"  # ../judge/app/encoder.py. 첫 판부터 그대로
SAME_MODEL = ("redeploy", "code", "incident")  # 다시 학습하지 않는 종류
SAME_MADE = ("redeploy", "code", "data", "incident")  # 모델을 정하는 파일이 견준 판과 같을 때만 CI 가 이 종류로 적는다(../judge/change_kind.py)


def overview(db: Db, health: dict | None) -> dict:
    """health: 판정 모델의 /health 가 답한 것. 닿지 않으면 None"""
    now = _Now(db, health)
    rows = db.all(f"SELECT ev.* FROM engine_version ev WHERE ev.kind = 'judge_model' AND {REAL} ORDER BY ev.engine_version_id DESC LIMIT %s", SHOWN)
    # 새 후보가 많이 쌓여도 지금의 판, 돌아갈 판, 교체하는 판은 늘 보인다
    must = {now.champion, now.previous, *(now.move[1:3] if now.move else ())} - {None, *(r["engine_version_id"] for r in rows)}
    rows += [release.version(db, n) for n in sorted(must, reverse=True)]
    return {"serving": {"reachable": health is not None, "label": now.serving and _short(now.serving)}, "mismatch": _mismatch(db, now), "previous_id": now.previous,
            "versions": [_version(db, row, now) for row in rows], "more": len(now.kin) > len(rows), "rollout": _rollout(db, now), "history": [{k: h[k] for k in ("at", "kind", "before", "after", "who", "why")} for h in _history(db)[:HISTORY]]}


def back(db: Db, version_id: int, to_version_id: int | None, user_id: int, reason: str | None) -> dict:
    """[되돌리기]. to_version_id: 돌아갈 판. 없으면 직전 판."""
    release.hold_lock(db)
    now = _Now(db, None)
    if now.busy:
        raise Conflict(now.why_busy)
    to = to_version_id if to_version_id is not None else now.previous
    if to is not None and (why := why_barred(db, to)):
        raise Conflict(why)
    return release.request_rollback(db, version_id, user_id, reason, to)


def why_barred(db: Db, version_id: int) -> str | None:
    """돌아가면 안 되는 판이면 까닭. 누를 때, worker 가 시작할 때와 끝낼 때 모두 본다: 지워 달라는 요청은 그 사이에도 온다."""
    return ERASED if retrain.why_erased(db, version_id) else None


def realign(db: Db, health: Callable[[], dict | None], move_alias: Callable[[str], None], user_id: int, seen: str | None = None) -> dict:
    """[다시 맞추기]. seen: 확인 창에 보인 지금 답하는 모델. 배포 잠금 줄을 쥔 채 묻고, 보고, 별칭과 현행 판을 함께 옮긴다. 쥐지 않으면 그 사이 시작한 배포의 별칭을 옛 판으로 돌려놓을 수 있다.
    별칭을 옮긴 뒤 DB 가 실패하면 화면의 어긋남이 그대로 남아 다시 누를 수 있다. 기다리는 배포는 /health 와 학습 기록의 제한 시간만큼 늦어질 뿐이다."""
    release.hold_lock(db)
    now = health()
    if now is None or not now.get("version"):
        raise Conflict("판정 모델이 답하지 않아 맞출 수 없습니다.")
    if seen not in (None, now["version"]):
        raise Conflict(MOVED)
    serving = f"judge@{now['version']}"
    release.check_realign(db, serving)
    move_alias(_realign_alias(db, serving))
    return release.realign(db, serving, user_id)


def _realign_alias(db: Db, serving: str) -> str:
    """맞출 수 있으면 별칭이 가리킬 모델 판. 되돌리기가 잠근 판으로는 맞추지도 않는다."""
    target, alias = release.realign_target(db, serving)
    if why := why_barred(db, target):
        raise Conflict(why)
    return alias


def rolls(db: Db) -> list[dict]:
    """판정 모델의 교체마다 잰 값(이슈 #662). 이력의 일 하나에, 그 판을 잠그고 바꾸는 동안 worker 가 /health 를 물은 수를 붙인다.
    물은 적이 없는 교체(재기 전의 것, 1초 안에 끝난 것)도 한 줄로 남기고 수를 비운다: 0 이면 실패가 없던 것처럼 보임.
    교체는 시작할 때마다 빈 줄을 하나 남긴다(call_stat.switching). 그 일이 끝나기 전에 마지막으로 시작한 줄이 그 교체의 것이고, 비었으면 재지 못한 것이다.
    빈 줄을 버리면 같은 판의 앞선 실패에서 잰 수가 뒤의 성공에 붙는다.

    되돌리지 못하고 본래 판으로 남은 것(이슈 #658)은 '실패'로 남긴다. 시작하기 전에 그만둔 것은 바꾼 것이 없어 교체가 아니다.
    되돌린 시간은 화면에서 누른 때부터 앞 판이 답하는 것을 확인할 때까지. 저절로 되돌린 것은 누른 때가 없어 비운다."""
    counted, out = call_stat.probed(db), []
    for h in reversed(_history(db)):  # 옛것부터. 같은 판을 여러 번 바꿨으면 차례대로 하나씩 가져간다
        mine = [c for c in counted if c["version_id"] == h["version_id"] and c["began_at"] <= h["at"]]
        lost = h["kind"] == "rollback_failed"
        if lost and not mine:
            continue
        probe = mine[-1] if mine else {"began_at": h["at"], "total": 0}
        if not probe["total"]:
            probe = {"began_at": probe["began_at"], "total": None, "failed": None, "over_1s": None}
        counted = [c for c in counted if c["version_id"] != h["version_id"] or c["began_at"] > h["at"]]
        back = h["kind"] == "rollback"
        out.append({"key": f"judge-{h['version_id']}-{probe['began_at'].isoformat()}", "target": "judge", "kind": "rollback" if lost else h["kind"], "before_label": h["before"], "after_label": h["after"],
                    "result": "failed" if lost else "rolled_back" if back else "deployed", "began_at": probe["began_at"], "ended_at": h["at"], **{k: probe[k] for k in ("total", "failed", "over_1s")},
                    "back_s": int((h["at"] - h["asked_at"]).total_seconds()) if back and h["asked_at"] else None, "cases": None})
    return out


def deploying(db: Db) -> tuple[int, object] | None:
    """지금 교체하는 판과 시작한 때. worker 가 그동안 답이 끊기지 않는지 센다."""
    _, lock = release.lock_state(db)
    return (lock["version_id"], lock["acquired_at"]) if lock and lock["version_id"] is not None else None


class _Now:
    """한 번 읽어 여러 줄이 함께 보는 지금의 모습"""

    def __init__(self, db: Db, health: dict | None):
        self.serving = f"judge@{health['version']}" if health and health.get("version") else None
        self.state, self.lock = release.lock_state(db)
        self.champion, self.previous = release.champion_id(db, "judge_model"), release.previous_id(db, "judge_model")
        self.pressed = None  # 저장소의 판에 [승격 진행]을 눌렀고 배포 작업이 아직 시작하지 않음
        self.move = self._move(db)  # (deploy · rollback, 앞, 뒤, 시작했나) 또는 None
        self.busy = self.move is not None
        self.kin = {r["engine_version_id"]: r for r in db.all("SELECT engine_version_id, version_label, base_version_id FROM engine_version ev WHERE kind = 'judge_model' AND " + REAL)}
        self.kinds = {r["engine_version_id"]: r["change_kind"] for r in db.all("SELECT engine_version_id, change_kind FROM release_record ORDER BY release_id")}
        self.why_busy = PRESSED.format(_label(db, self.pressed)) if self.pressed is not None else BUSY if self.busy else None

    def _move(self, db: Db) -> tuple[str, int | None, int | None, bool] | None:
        lock = self.lock
        if self.state != "free":  # 만료된 잠금은 worker 가 되돌려 정리한다
            back = lock["holder"].startswith("rollback-") or bool(lock["stop_requested"]) or self.state == "expired"
            ends = (lock["version_id"], lock["prev_version_id"]) if back else (lock["prev_version_id"], lock["version_id"])
            return "rollback" if back else "deploy", *ends, lock["step"] != "promoting"
        if self.champion is not None and release.manual_rollback_waiting(db, self.champion):
            return "rollback", self.champion, release.rollback_target(db, self.champion), False
        asked = db.scalar("SELECT r.engine_version_id FROM training_run r JOIN engine_version ev ON ev.engine_version_id = r.engine_version_id "
                          "WHERE r.deploy_state IN ('asked','called','running') AND ev.status = 'passed' ORDER BY r.run_no DESC LIMIT 1")
        if asked is None:  # 저장소에서 올린 판은 누른 기록으로 안다. 웹의 판은 부르기가 실패했으면 끝난 것
            asked = self.pressed = next((n for n in release.pressed(db) if retrain.run_of(db, n) is None), None)
        return ("deploy", self.champion, asked, False) if asked is not None else None


def _short(label: str) -> str:
    return label.removeprefix("judge@")


def _label(db: Db, version_id: int | None) -> str | None:
    return None if version_id is None else _short(release.version(db, version_id)["version_label"])


def _run(db: Db, version_id: int, data_hash: str, now: _Now) -> int | None:
    """그 모델을 배운 웹의 학습. 다시 학습하지 않은 판은 견준 판의 것을 잇는다.

    같은 내용을 다른 번호로 저장하면 합친 해시가 같으므로 해시만으로 찾으면 지난 모델의 데이터 번호가 뒤에 바뀐다(PR #685 검토).
    이어진 학습이 없는 판(저장소에서 올렸지만 웹의 자료를 합쳐 배움)만 해시로 찾되, 그 판이 생긴 뒤의 학습은 보지 않는다."""
    at, seen = version_id, set()
    while at in now.kin and at not in seen:
        seen.add(at)
        if (run := db.scalar("SELECT MAX(run_no) FROM training_run WHERE engine_version_id = %s", at)) is not None:
            return run
        if now.kinds.get(at) not in SAME_MODEL:
            break
        at = now.kin[at]["base_version_id"]
    return db.scalar("SELECT MAX(r.run_no) FROM training_run r JOIN engine_version ev ON ev.engine_version_id = %s WHERE r.data_hash = %s AND r.asked_at <= ev.created_at", version_id, data_hash)


def _data(db: Db, version_id: int, data_hash: str | None, now: _Now) -> dict | None:
    """배운 자료: 웹에서 저장한 판이면 그 번호와 저장한 것의 해시, 저장소의 바탕 판이면 바탕의 해시. rows 는 배운 줄 수이고, 표가 남아 있지 않으면 모름(None)

    data_hash 는 바탕과 합친 뒤의 것이라 저장한 것의 해시와 다르다. 화면마다 같은 이름이 보이게 저장한 것의 해시를 준다(이슈 #657)."""
    if not data_hash:
        return None
    saved = db.one("SELECT v.version_no, v.data_hash FROM training_run r JOIN training_version v ON v.version_no = r.version_no WHERE r.run_no = %s", _run(db, version_id, data_hash, now))
    return {"hash": (saved["data_hash"] if saved else data_hash)[:8], "version_no": saved and saved["version_no"],
            "rows": db.scalar("SELECT row_count - rows_erased FROM training_table WHERE data_hash = %s AND state = 'ready' ORDER BY table_no DESC LIMIT 1", data_hash)}


def _changed(db: Db, version_id: int, label: str, rel: dict) -> str | None:
    """앞 판과 견주어 바뀐 것 한 줄(이슈 #657). 저장소에서 올린 판은 릴리스 기록의 글, 웹에서 다시 학습한 판은 배운 데이터, 그 밖은 변화 종류까지만"""
    if label in RECORDED:
        return RECORDED[label]
    saved = db.one("SELECT v.version_no, v.row_count FROM training_run r JOIN training_version v ON v.version_no = r.version_no WHERE r.engine_version_id = %s", version_id)
    if saved:
        return f"데이터만: {rules.d_name(saved['version_no'])}, 웹에서 더한 줄 {saved['row_count']:,}"
    return CHANGE.get(rel.get("change_kind"))


def _made(version_id: int, now: _Now) -> dict | None:
    """분류기, 피처, 임베딩. 모델이 그대로인 판은 견준 판의 것을 잇는다. 이을 수 없으면 모름(None)"""
    seen = set()
    while version_id in now.kin and version_id not in seen:
        seen.add(version_id)
        if made := MADE.get(_short(now.kin[version_id]["version_label"])):
            return {"learner": LEARNER[made[0]], "features": [FEATURE[f] for f in made[1]], "encoder": ENCODER}
        if now.kinds.get(version_id) not in SAME_MADE:
            return None
        version_id = now.kin[version_id]["base_version_id"]
    return None


def _name(db: Db, version_id: int, label: str) -> str | None:
    """릴리스 이름(R4). 릴리스 기록이나 웹의 학습 기록에 있는 것만"""
    if label in RECORDED:
        return RECORDED[label].split()[0]
    number = db.scalar("SELECT release_number FROM training_run WHERE engine_version_id = %s ORDER BY run_no DESC LIMIT 1", version_id)
    return None if number is None else retrain._name(number)


def _version(db: Db, row: dict, now: _Now) -> dict:
    version_id, status = row["engine_version_id"], row["status"]
    rel, got = release.release_of(db, version_id) or {}, judge_gate.result(db, version_id) or {}
    state, note = _state(row, now)
    can_back = status == "promoted" and version_id != now.champion
    # 지금 어떤 상태인지 해시로 가른다(이슈 #657): 모델 파일, 시험 묶음의 앞 여덟 글자. 모델이 같은 판은 해시도 같다
    which = {"release": _name(db, version_id, _short(row["version_label"])), "hash": (got.get("model_sha256") or "")[:8] or None,
             "exam": (rel.get("devset_sha") or "")[:8] or None, "made": _made(version_id, now)}
    return which | {"engine_version_id": version_id, "label": _short(row["version_label"]), "changed": _changed(db, version_id, _short(row["version_label"]), rel), "data": _data(db, version_id, rel.get("data_hash"), now), "score": retrain._recall(got.get("miss10")),
            "gate": {"passed": "pass", "failed": "fail", "held": "held"}.get(got.get("verdict")), "reasons": got.get("reasons") or [],
            "state": state, "note": note, "is_champion": version_id == now.champion,
            "back": {"why_not": _why_not_back(db, version_id, now)} if can_back else None}


def _state(row: dict, now: _Now) -> tuple[str | None, str | None]:
    version_id, status = row["engine_version_id"], row["status"]
    _, source, target, _ = now.move or (None, None, None, None)
    if version_id == target:
        return DEPLOYING, None
    if version_id in (now.champion, source) and status == "promoted":
        if now.serving == row["version_label"]:
            return SERVING, None
        return None, "답하지 않음" if now.serving is None else "지금 답하는 모델과 다름"
    if status in ("failed", "held"):
        return FAILED, "재지 못한 칸이 있음" if status == "held" else None
    if status in ("passed", "awaiting_approval"):
        return READY, "운영자 승인을 기다림" if status == "awaiting_approval" else None
    return (TRAINING, None) if status == "scored" else (None, NOTE.get(status))


def _why_not_back(db: Db, version_id: int, now: _Now) -> str | None:
    return why_barred(db, version_id) or release.why_not_to(db, version_id) or now.why_busy


def _rollout(db: Db, now: _Now) -> dict | None:
    """네 걸음: 1 대기, 2 새 Pod 준비, 3 새 판이 답함(옛 Pod 가 끝났는지는 읽지 않으므로 말하지 않는다), 4 서비스 중(확인까지 마침)"""
    if now.move:
        kind, source, target, started = now.move
        to = _label(db, target)
        step = 1 if not started else 3 if to is not None and now.serving == f"judge@{to}" else 2
        counted = call_stat.probes(db, now.lock["version_id"]) if now.state != "free" else None
        return {"kind": kind, "before": _label(db, source), "after": to, "step": step, "checks": counted}
    last, label = next((h for h in _history(db) if h["kind"] != "rollback_failed"), None), _label(db, now.champion)
    if label is None:
        return None
    done = last is not None and last["after"] == label
    moved = last["before"] if done and last["kind"] == "rollback" else label  # 잠금에 적히는 판: 배포는 새 판, 되돌리기는 물러난 판
    counted = call_stat.probes(db, db.scalar("SELECT engine_version_id FROM engine_version WHERE kind = 'judge_model' AND version_label = %s", f"judge@{moved}")) if done else None
    return {"kind": last["kind"] if done else "deploy", "before": last["before"] if done else None, "after": label,
            "step": 4 if now.serving == f"judge@{label}" else None, "checks": counted}


def _mismatch(db: Db, now: _Now) -> dict | None:
    """현행 판의 이름표(champion)와 지금 답하는 모델이 다름. 교체하는 동안과 답이 없을 때는 보지 않는다"""
    if now.busy or now.serving is None or now.champion is None or now.serving == f"judge@{_label(db, now.champion)}":
        return None
    try:
        _realign_alias(db, now.serving)
        why = None
    except Conflict as e:
        why = e.message
    return {"champion": _label(db, now.champion), "serving": _short(now.serving), "why_not": why}


def _history(db: Db) -> list[dict]:
    """현행 판이 바뀐 일. 새것부터. 차례는 ops_action 의 번호로 정한다: 때는 초까지라 같은 초의 되돌리기와 다음 배포를 가르지 못한다(이슈 #658)."""
    label = {r["engine_version_id"]: _short(r["version_label"]) for r in db.all(f"SELECT ev.engine_version_id, ev.version_label FROM engine_version ev WHERE ev.kind = 'judge_model' AND {REAL}")}
    acts = [a for a in db.all("SELECT a.*, u.masked_name AS who FROM ops_action a LEFT JOIN v_user_masked u ON u.user_id = a.actor_user_id ORDER BY a.action_id") if a["engine_version_id"] in label]
    kept = {a["engine_version_id"] for a in acts if a["done_at"] is not None and a["fail_reason"] is None}  # 되돌리기의 줄에 끝난 때가 있는 판
    events = [(a["action_id"], 0, a) for a in acts]
    # 0055 앞의 되돌리기는 알림으로만 알아, 그때까지 적힌 마지막 줄 뒤에 둔다. 같은 초에 다음 배포가 있으면 때로는 앞뒤를 모른다.
    # 배포한 판은 견준 판(base_version_id)이 그때의 현행 판이므로, 물러난 판과 견주지 않은 배포는 되돌린 뒤의 것이다
    base = {r["engine_version_id"]: r["base_version_id"] for r in db.all("SELECT engine_version_id, base_version_id FROM engine_version WHERE kind = 'judge_model'")}
    for n in db.all("SELECT engine_version_id, created_at FROM ops_notification WHERE kind = 'rolled_back' ORDER BY note_id"):
        gone = n["engine_version_id"]
        if gone in label and gone not in kept:
            later = min((a["action_id"] for a in acts if a["action_kind"] == "promote" and a["actor_user_id"] is None and a["acted_at"] == n["created_at"]
                         and gone not in (a["engine_version_id"], base[a["engine_version_id"]])), default=None)
            events.append((max((a["action_id"] for a in acts if a["acted_at"] <= n["created_at"] and (later is None or a["action_id"] < later)), default=0), 1, n))
    now, stack, asked, out = None, [], {}, []

    def move(kind, one, at, to, who, why, pressed):
        nonlocal now
        out.append({"at": at, "kind": kind, "before": label.get(now), "after": label.get(to), "who": who, "why": why, "asked_at": pressed, "version_id": one})
        now = to

    for _, is_note, e in sorted(events, key=lambda x: x[:2]):
        one = e["engine_version_id"]
        if is_note:
            if one in stack:
                stack.remove(one)
                move("rollback", one, e["created_at"], stack[-1] if stack else None, *asked.pop((one, "manual_rollback"), (None, None, None)))
        elif e["action_kind"] in ("manual_rollback", "auto_rollback") and e["done_at"] is not None:
            if e["fail_reason"] is not None:  # 본래 판으로 남았다. after 는 가려던 판
                out.append({"at": e["done_at"], "kind": "rollback_failed", "before": label.get(one), "after": label.get(e["to_version_id"]), "who": e["who"], "why": e["fail_reason"], "asked_at": e["acted_at"], "version_id": one})
                continue
            stack = [v for v in stack if v != one]
            move("rollback", one, e["done_at"], e["to_version_id"], e["who"], e["reason"], e["acted_at"] if e["actor_user_id"] is not None else None)
        elif e["actor_user_id"] is not None:  # 사람이 누른 것. 멈춤 말고는 요청일 뿐이고, 바뀐 것은 뒤의 기록이 말한다
            asked[one, e["action_kind"]] = e["who"], e["reason"], e["acted_at"]
            if e["action_kind"] == "stop" and one in stack and one != now:
                stack.remove(one)
        elif e["action_kind"] == "promote":
            move("deploy", one, e["acted_at"], one, *asked.pop((one, "promote"), (None, None, None)))
            stack.append(one)
    return out[::-1]
