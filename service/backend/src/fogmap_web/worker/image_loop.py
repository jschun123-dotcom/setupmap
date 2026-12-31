"""되돌릴 수 있는 판정 모델의 이미지를 보고 적는다 (이슈 #658). 화면은 방을 볼 수 없어 이 기록으로 되돌리기와 배포를 잠근다.

둘 다 있어야 되돌릴 수 있다.
    교체 기록   쿠버네티스가 최근 것만 남긴다
    이미지      창고 없이 서버에만 있고, 서버의 정리가 지울 수 있다(12-29 에 0.1.5 가 지워져 되돌리기가 멈춤). 서버의 이미지 목록은 볼 권한이 없어,
                받지 않게(Never) 한 확인용 파드 하나를 띄워 컨테이너마다 뜨는지로 안다
함께 쓰는 서버라 때마다 띄우지 않는다. 되돌리기가 있는 화면이 열려 있을 때(10분 간직)와, 바꾸기 직전(judge_watch.py)에만 띄운다.
"""
import logging
import secrets
import time

from ..db import tx
from ..integrations import k8s
from ..modules.m15_release import service

IDLE_SECONDS = 5  # 화면이 열렸는지 DB 만 본다
LOST_SECONDS = 600  # 없다고 안 이미지를 다시 확인할 때까지
WAIT_SECONDS = 30  # 확인용 파드가 답할 때까지

log = logging.getLogger(__name__)
_lost: dict[str, float] = {}  # 없다고 안 이미지와 다시 볼 때


def run_once() -> bool:
    with tx() as db:
        if not service.images_due(db):
            return False
    try:
        kept = k8s.judge_images()
        here = present(kept) if kept else {}
    except (k8s.Unavailable, k8s.Unsure) as e:  # 못 본 것은 없어진 것이 아니다
        log.warning("판정 모델의 이미지를 볼 수 없음: %s", e)
        return False
    with tx() as db:
        known = service.images_kept(db)
        seen = {tag: here.get(tag, (known or {}).get(tag)) for tag in kept}
        if seen != known:
            service.note_images(db, seen)
    return False


def is_gone(image: str, again: bool) -> bool:
    """바꾸기 직전에 이 이미지 하나만. 없다고 안 것은 again 이 아니면 한동안 다시 보지 않는다: 고장이 이어지는 동안 감시가 5초마다 물어도 파드는 하나.
    본 것은 기록에도 적는다. 잠금을 쥘 때(service.begin) 그 기록을 보는데, 화면이 닫혀 있으면 아무도 고치지 않아 이미지가 돌아와도 막힌다."""
    if not again and time.monotonic() < _lost.get(image, 0):
        return True
    here = None
    try:
        here = present({image}).get(image)
    finally:
        with tx() as db:
            service.note_image(db, image, here)
    gone = here is False
    if gone:
        _lost[image] = time.monotonic() + LOST_SECONDS
    else:
        _lost.pop(image, None)
    return gone


def present(images: set[str]) -> dict[str, bool]:
    """{이미지: 서버에 있나}. 시간 안에 알지 못한 것은 뺀다. 만든 파드는 스스로 지운다."""
    name, boxes = f"fogmap-image-check-{secrets.token_hex(4)}", {f"c{n}": tag for n, tag in enumerate(sorted(images))}
    k8s.create_job(_manifest(name, boxes))
    try:
        end = time.monotonic() + WAIT_SECONDS
        while len(got := k8s.images_here(name)) < len(boxes) and time.monotonic() < end:
            time.sleep(1)
        return {boxes[c]: here for c, here in got.items() if c in boxes}
    finally:
        k8s.delete_job(name)


def _manifest(name: str, boxes: dict[str, str]) -> dict:
    labels = {k8s.LABEL: name}
    return {"apiVersion": "batch/v1", "kind": "Job", "metadata": {"name": name, "labels": labels},
            "spec": {"backoffLimit": 0, "activeDeadlineSeconds": 60, "ttlSecondsAfterFinished": 60, "template": {"metadata": {"labels": labels}, "spec": {
                "restartPolicy": "Never", "automountServiceAccountToken": False, "terminationGracePeriodSeconds": 0, "securityContext": {"runAsNonRoot": True, "runAsUser": 1000},
                "containers": [{"name": c, "image": tag, "imagePullPolicy": "Never", "command": ["true"],
                                "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
                                "resources": {"requests": {"cpu": "1m", "memory": "8Mi"}, "limits": {"cpu": "100m", "memory": "32Mi"}}} for c, tag in boxes.items()]}}}}
