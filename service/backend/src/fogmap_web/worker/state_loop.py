"""서비스 상태 화면이 열려 있는 동안만 방의 파드, 배포, 사건을 읽어 남긴다 (이슈 #674). 함께 쓰는 서버라 10초에 한 번보다 자주 부르지 않는다."""
from ..db import tx
from ..integrations import k8s
from ..modules.m15_release import state

IDLE_SECONDS = 2


def run_once() -> bool:
    """언제나 거짓. 읽은 뒤에도 쉰다."""
    with tx() as db:
        if not state.due(db):
            return False
    try:
        body, why = k8s.look(), None
    except (k8s.Unavailable, k8s.Unsure) as e:
        body, why = None, f"쿠버네티스를 읽지 못함: {e}"
    with tx() as db:
        state.put(db, body, why)
        state.measure(db, "worker")
    return False
