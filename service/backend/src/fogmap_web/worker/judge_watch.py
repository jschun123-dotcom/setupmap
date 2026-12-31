"""판정 모델 감시와 되돌리기 (I-20, research R-14, FR-094·096). 사람 없이 되돌린다(결정 056).

되돌리는 까닭 넷. 배포 잠금이 살아 있으면 아무것도 하지 않는다.
    만료된 잠금            배포나 되돌리기가 중간에 죽음. 잠금에 적힌 판부터 정리한다
    운영자 [직접 되돌리기]
    준비된 파드 없음       NOT_READY_SECONDS 동안 이어짐
    실패율                 한 창에서 시도가 judge.min_calls 보다 많고, 실패가 judge.error_rate_max 보다 많음
"""
import logging
import time
from decimal import Decimal

from ..api.errors import ApiError
from ..db import Db, read, tx
from ..integrations import judge_client, k8s
from ..integrations.mlflow import Registry, RegistryDown
from ..modules.m01_accounts import settings
from ..modules.m05_judging import call_stat
from ..modules.m15_release import rollback, service
from ..modules.m18_training import models
from . import image_loop

IDLE_SECONDS = 5  # 할 일이 없을 때 쉬는 시간
# 파드 하나가 다시 뜨는 동안을 고장으로 보지 않을 시간. 근거 자료 없는 시작값 [추론]
NOT_READY_SECONDS = 60
RETRY_SECONDS = 60  # 방이나 MLflow 에 닿지 않아 실패한 뒤 다시 해 보기까지

log = logging.getLogger(__name__)
_unready_since: tuple[int, float] | None = None  # (판, 처음 본 때)
_retry_at = 0.0


def run_once() -> bool:
    """한 일이 있으면 참. 참이면 쉬지 않고 바로 다시 부른다."""
    global _unready_since, _retry_at
    if time.monotonic() < _retry_at:
        return False
    with read() as db:
        state, lock = service.lock_state(db)
        champion = service.champion_id(db, "judge_model")
        manual = champion is not None and service.manual_rollback_waiting(db, champion)
        failing = _too_many_failures(db, champion, lock) if champion is not None else None
        to = service.rollback_target(db, champion) if champion is not None else None
        target = to and {"label": service.version(db, to)["version_label"], "image": (service.release_of(db, to) or {}).get("image_tag")}
        tried = to is not None and service.failed_before(db, champion, to)
        banned = to and models.why_barred(db, to)  # 누른 뒤에 온 삭제 요청
    if state == "held":
        _unready_since = None
        return False
    if state == "expired":
        return _rollback(lock["version_id"], "lock_expired", "배포나 되돌리기가 중간에 멈춤")
    if champion is None:
        return False
    if manual:
        lost = target and not banned and _gone(target["image"], again=True)
        if banned or lost:  # 바꾸기 전에 그만둔다
            with tx() as db:
                service.refuse_rollback(db, champion, f"{target['label']} 은 {banned}" if banned else f"{target['label']} 의 {lost}")
            return True
        return _rollback(champion, "operator", "운영자 요청")
    why = failing or _not_ready(champion)
    if why is None:
        return False
    if target is None:
        _alert(champion, f"{why}. 돌아갈 직전 판이 없어 되돌리지 못했습니다.")
        return False
    if banned:
        _alert(champion, f"{why}. 돌아갈 {target['label']} 은 {banned} 사람이 봐야 합니다.")
        return False
    if tried:
        _alert(champion, f"{why}. {target['label']} 로 되돌리다 이미 실패해 다시 하지 않습니다. 사람이 봐야 합니다.")
        return False
    if lost := _gone(target["image"]):
        _alert(champion, f"{why}. 돌아갈 {target['label']} 의 {lost} 되돌리지 못했습니다.")
        return False
    return _rollback(champion, "watch", why)


def _gone(image: str | None, again: bool = False) -> str | None:
    """돌아갈 판을 띄울 수 없음이 분명하면 까닭. again: 사람이 눌렀으니 앞서 본 것을 믿지 않고 다시 본다. 방에 닿지 않으면 모르는 것이라 되돌리기가 스스로 알리고 멈춘다."""
    try:
        if image is None or image not in k8s.judge_images():
            return "띄웠던 기록이 서버에 남아 있지 않습니다."
        return "이미지가 서버에서 지워졌습니다." if image_loop.is_gone(image, again) else None
    except (k8s.Unavailable, k8s.Unsure):
        return None


def _rollback(version_id: int, step: service.FailedStep, why: str) -> bool:
    global _unready_since, _retry_at
    _alert(version_id, f"되돌립니다: {why}")
    try:
        k8s.judge_image()  # 방에 닿지 않으면 잠금을 쥐기 전에 여기서 멈춘다. 사람이 rollback 작업을 바로 누를 수 있다
        rollback.run(version_id, step, why, k8s, Registry(), _serving, models.why_barred)
    except (k8s.Unavailable, k8s.Unsure, RegistryDown, rollback.RollbackFailed, ApiError) as e:
        _retry_at = time.monotonic() + RETRY_SECONDS
        log.error("판정 모델 되돌리기 실패(%s): %s", type(e).__name__, e)
        return False
    _unready_since = None
    return True


def _serving(image: str) -> bool:
    """새 틀의 파드가 준비됐고, 웹이 쓰는 주소에서 그 판이 고정 예제에 답하는가."""
    try:
        if not k8s.judge_ready() or (judge_client.health() or {}).get("version") != image.rpartition(":")[2]:
            return False
        judge_client.check()
        return True
    except (k8s.Unavailable, k8s.Unsure, ApiError, RuntimeError):  # RuntimeError: 판정 모델이 요청을 거절함(토큰이 다름 등)
        return False


def _alert(version_id: int, message: str) -> None:
    """같은 일로는 한 번만 알린다."""
    with tx() as db:
        if not service.rollback_alerted(db, version_id):
            label = service.version(db, version_id)["version_label"]
            service.notify(db, "rollback_needed", f"{label} {message}", version_id)


def _not_ready(champion: int) -> str | None:
    global _unready_since
    try:
        ready = k8s.judge_has_pod()
    except (k8s.Unavailable, k8s.Unsure) as e:  # 못 본 것은 고장이 아니다. 다시 보일 때부터 센다
        log.warning("판정 파드를 볼 수 없음: %s", e)
        _unready_since = None
        return None
    if ready:
        _unready_since = None
    elif _unready_since is None or _unready_since[0] != champion:
        _unready_since = (champion, time.monotonic())
    elif time.monotonic() - _unready_since[1] >= NOT_READY_SECONDS:
        return f"준비된 판정 파드가 {NOT_READY_SECONDS}초 넘게 없음"
    return None


def _too_many_failures(db: Db, champion: int, lock: dict | None) -> str | None:
    """배포가 끝난 뒤의 지금 판만, 창마다 따로 본다. 설정이 하나라도 비면 세기만 한다."""
    size, calls, rate = (settings.number(db, k) for k in ("judge.watch_window_s", "judge.min_calls", "judge.error_rate_max"))
    if None in (size, calls, rate):
        return None
    rows = db.all("SELECT window_start, SUM(attempts) AS tried, SUM(attempt_failures) AS failed FROM judge_call_stat "
                  "WHERE engine_version_id = %s AND kind <> %s GROUP BY window_start ORDER BY window_start DESC LIMIT 2", champion, call_stat.PROBE)
    since = lock and lock["last_finished_at"]
    for r in rows:
        fresh = since is None or r["window_start"] >= since
        if fresh and r["tried"] > calls and r["failed"] > Decimal(str(rate)) * r["tried"]:
            return f"{size:g}초 안에 {r['tried']}번 불러 {r['failed']}번 실패"
    return None
