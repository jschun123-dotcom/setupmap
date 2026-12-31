"""루프마다 스레드를 따로 돌린다. 긴 조사가 판정 감시를 막지 않게 하기 위함.

뒤 이슈는 자기 루프 파일의 run_once 만 채운다. 이 파일은 고치지 않는다.
"""
import logging
import os
import signal
import threading
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType

from .. import settings
from . import STOP, alarm_loop, extra_loop, gloss_loop, image_loop, judge_watch, load_loop, probe_loop, promote_watch, research_loop, retention, retrain_loop, state_loop, trial_runner, uptime_loop

LOOPS: tuple[ModuleType, ...] = (research_loop, extra_loop, trial_runner, judge_watch, promote_watch, retention, gloss_loop, load_loop, retrain_loop, probe_loop, image_loop, alarm_loop, uptime_loop, state_loop)

BEAT_SECONDS = 5
SIGNAL_CHECK_SECONDS = 0.5  # 종료 신호가 왔는지 보는 주기
ERROR_WAIT_SECONDS = 10
GRACE_SECONDS = 50  # 파드 종료 유예 60초(preStop 5초 포함) 안에 스스로 끝낸다

log = logging.getLogger("fogmap_web.worker")


def run_loop(module: ModuleType, stop: threading.Event) -> None:
    """오류가 나도 루프는 죽지 않는다. 적고 쉬었다가 다시 돈다."""
    while not stop.is_set():
        try:
            wait = 0 if module.run_once() else module.IDLE_SECONDS
        except Exception:
            log.exception("%s 오류, %s초 뒤 다시", module.__name__, ERROR_WAIT_SECONDS)
            wait = ERROR_WAIT_SECONDS
        stop.wait(wait)


def write_beat(path: str) -> None:
    """시각 한 줄(ISO 8601, UTC). 읽는 쪽이 반쯤 쓴 파일을 보지 않게 바꿔치기한다."""
    if not path:
        return
    target = Path(path)
    draft = target.with_name(target.name + ".tmp")
    try:
        draft.write_text(datetime.now(timezone.utc).isoformat(timespec="seconds"))
        os.replace(draft, target)
    except OSError:
        log.exception("박동을 적지 못함")


def run(stop: threading.Event, beat_path: str = "", loops: Sequence[ModuleType] = LOOPS,
        grace: float = GRACE_SECONDS, stop_asked: Callable[[], bool] = lambda: False) -> bool:
    """stop 이 켜지거나 stop_asked 가 참이 될 때까지 돈다. 하던 일을 모두 마치고 끝나면 참."""
    threads = [threading.Thread(target=run_loop, args=(m, stop), name=m.__name__, daemon=True) for m in loops]
    for t in threads:
        t.start()
    log.info("루프 %d개 시작", len(threads))
    next_beat = 0.0
    while not stop.is_set():
        if stop_asked():
            stop.set()
            break
        if time.monotonic() >= next_beat:
            if all(t.is_alive() for t in threads):  # 하나라도 멈췄으면 박동도 멈춘다
                write_beat(beat_path)
            next_beat = time.monotonic() + BEAT_SECONDS
        stop.wait(min(SIGNAL_CHECK_SECONDS, BEAT_SECONDS))
    deadline = time.monotonic() + grace
    for t in threads:
        t.join(max(0, deadline - time.monotonic()))
    left = [t.name for t in threads if t.is_alive()]
    if left:
        log.warning("시간 안에 못 마침: %s", ", ".join(left))
    return not left


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # 신호 처리기는 표시만 한다. 여기서 STOP.set() 을 부르면, 주 스레드가 STOP.wait() 안에서
    # 잠금을 잡은 순간에 신호가 왔을 때 같은 잠금을 기다리다 영영 멈춘다
    asked: list[int] = []
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda signum, _: asked.append(signum))
    return 0 if run(STOP, settings.load().worker_beat_path, stop_asked=lambda: bool(asked)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
