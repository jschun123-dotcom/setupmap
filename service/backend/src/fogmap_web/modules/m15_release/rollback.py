"""판정 모델 되돌림 절차 하나 (M15, research R-14, FR-094·096): 배포 → 앞 판이 답하는지 확인 → 별칭 → DB 현행 판.

감시·운영자 요청·만료된 잠금이 모두 이것을 쓴다. CI 의 배포와 같은 잠금(ops_lock)을 쥐므로 겹치지 않는다.
이름표(별칭과 현행 판)는 앞 판이 답하는 것을 본 뒤에만 옮긴다(이슈 #658).
앞 판이 뜨지 못하면 본래 판을 다시 세우고, 그 판이 답하는 것을 본 뒤에 잠금을 놓고 실패로 남긴다. 본래 판도 답하지 않으면 잠금을 쥔 채 사람을 부른다. 같은 실패를 되풀이하며 새 배포를 막지 않게(12-29 에 겪음, 이슈 #658).
돌아갈 판의 교체 기록이 그 사이 사라졌거나, 그 판이 배운 자료에 지워 달라는 요청이 왔을 때도 같은 길로 본래 판에 남는다.
방이나 학습 기록에 닿지 않아 중간에 실패하면 잠금을 놓지 않는다. 만료된 뒤 잠금에 적힌 판과 직전 값으로 처음부터 다시 하고, 이미 된 일은 건너뛴다.
"""
import time
from collections.abc import Callable
from typing import Protocol

from ...db import Db, tx
from . import service

READY_SECONDS = 120  # CI 의 rollout status --timeout=120s 와 같게
POLL_SECONDS = 2


class RollbackFailed(RuntimeError):
    pass


class Cluster(Protocol):
    def rollback_judge(self, image: str | None) -> str | None: ...  # 까닭이 오면 다시 해도 바꿀 수 없는 것. 닿지 않은 것은 예외
    def judge_stuck(self, image: str) -> str | None: ...


class Registry(Protocol):
    def set_champion(self, version: str | None) -> None: ...


def run(version_id: int, step: service.FailedStep, reason: str, cluster: Cluster, registry: Registry,
        serving: Callable[[str], bool], barred: Callable[[Db, int], str | None]) -> dict:
    """serving(이미지) 은 사용자 요청과 같은 길에서 그 판이 답하는지 본다. 본 뒤에만 끝났다고 적는다.
    barred(db, 판) 은 그 판으로 돌아가면 안 되는 까닭. 누른 뒤에도, 바꾸는 동안에도 생길 수 있어 시작할 때와 끝낼 때 모두 본다."""
    with tx() as db:
        untouched = service.hold_lock(db)["version_id"] is None
        got = service.begin(db, version_id, "rollback")
        homeward = got["going_home"]
        banned = _banned(db, got["previous"], barred)
        if banned and untouched:
            raise RollbackFailed(banned)  # 쥔 잠금도 함께 되돌려진다. 바꾼 것이 없다
    before = got["previous"]
    if homeward:  # 앞선 시도가 본래 판을 세우다 멈춤. 뜨지 못한 판으로 다시 가지 않는다
        why = "앞서 멈춘 되돌리기를 정리함."
        _go_home(version_id, got["lock_holder"], before["image_tag"], why, cluster, registry, serving, again=True)
        raise RollbackFailed(why)
    if before["version_id"] is not None and before["image_tag"] is None:
        raise RollbackFailed("직전 판의 이미지를 모름")
    why = banned or cluster.rollback_judge(before["image_tag"])
    if why is None and before["version_id"] is not None:
        why = _wait(before["image_tag"], cluster, serving)
    if why:
        _go_home(version_id, got["lock_holder"], before["image_tag"], why, cluster, registry, serving)
        raise RollbackFailed(why)
    # 직전 판이 있는데 별칭 기록이 없으면 지우지 않고 그대로 둔다. 모르는 것을 빈 상태로 만들지 않기 위함
    if before["version_id"] is None or before["alias_version"] is not None:
        registry.set_champion(before["alias_version"])
    with tx() as db:
        if (why := _banned(db, before, barred)) is None:
            return service.rolled_back(db, version_id, got["lock_holder"], step, reason)
    _go_home(version_id, got["lock_holder"], before["image_tag"], why, cluster, registry, serving)
    raise RollbackFailed(why)


def _banned(db: Db, before: dict, barred: Callable[[Db, int], str | None]) -> str | None:
    """되돌리기만 막는다. 배포하다 멈춘 것을 치울 때 돌아갈 판은 방금까지 답하던 판이다."""
    return barred(db, before["version_id"]) if before["version_id"] is not None and service.is_rolling_back(db) else None


def _wait(image: str, cluster: Cluster, serving: Callable[[str], bool]) -> str | None:
    """그 이미지의 판이 답할 때까지. 답하지 못하면 까닭. 종료 신호가 와도 멈추지 않는다: 유예 50초 안에 끝나는 일이 많고, 못 끝내면 다음 worker 가 잇는다"""
    end = time.monotonic() + READY_SECONDS
    while not serving(image):
        if why := cluster.judge_stuck(image):
            return why
        if time.monotonic() >= end:
            return f"돌아갈 판이 {READY_SECONDS}초 안에 답하지 않음."
        time.sleep(POLL_SECONDS)
    return None


def _go_home(version_id: int, holder: str, tried: str, why: str, cluster: Cluster, registry: Registry, serving: Callable[[str], bool], again: bool = False) -> None:
    """본래 판으로. 현행 판이 된 적 없는 판(배포하다 죽음)이면 돌아갈 곳이 그 직전 판뿐이라 잠금을 쥔 채 두고 다시 해 본다.
    again: 앞에서 실패해 이미 사람을 부른 것. 만료될 때마다 다시 세워 보되 다시 부르지는 않는다."""
    with tx() as db:
        home = service.home_of(db, version_id)
        if home is None or home["image_tag"] in (None, tried):
            return
        service.going_home(db, version_id, holder)
    if lost := cluster.rollback_judge(home["image_tag"]) or _wait(home["image_tag"], cluster, serving):  # 답하는 모델이 없다. 이름표도 잠금도 그대로 두어 새 배포를 열지 않는다
        if not again:
            with tx() as db:
                service.notify(db, "rollback_needed", f"{why} 본래 판을 다시 세웠지만 답하지 않습니다({lost}) 배포를 잠근 채 둡니다. 사람이 봐야 합니다.", version_id)
        return
    if home["alias_version"] is not None:
        registry.set_champion(home["alias_version"])  # 앞선 시도나 옛 판의 코드가 옮겨 놓았을 수 있다
    with tx() as db:
        service.rollback_failed(db, version_id, holder, f"{why} 본래 판으로 두었습니다.")
