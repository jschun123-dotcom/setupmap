"""이 컨테이너가 쓰는 CPU 와 메모리를 제 cgroup(v2)에서 읽는다 (이슈 #674). 클러스터에 Metrics API 가 없어 스스로 재는 길뿐이다.

읽지 못하는 칸은 None. 0 으로 적으면 쉬는 것으로 보인다. 한도만은 0 이 '한도 없음'이다(0 인 한도는 없다). 읽지 못한 것(None)과 가른다."""
import threading
import time
from pathlib import Path

ROOT = Path("/sys/fs/cgroup")
SHORT_S, LONG_S = 0.25, 60.0  # 앞에 잰 것이 없거나 오래됐으면 잠깐 사이를 두고 두 번 잰다
_guard = threading.Lock()
_last: tuple[float, int] | None = None


def _text(name: str) -> str | None:
    try:
        return (ROOT / name).read_text().strip()
    except OSError:
        return None


def _number(text: str | None) -> int | None:
    return int(text) if text and text.isdigit() else None  # 한도가 없으면 'max'


def _limit(text: str | None, unit: float) -> int | None:
    """'max' 는 한도 없음(0), 숫자가 아니면 모름"""
    return 0 if text == "max" else None if (n := _number(text)) is None else round(n * unit)


def _stat(name: str, key: str) -> int | None:
    for line in (_text(name) or "").splitlines():
        if line.startswith(key + " "):
            return _number(line.split()[1])
    return None


def _cpu_milli() -> int | None:
    """지난번에 잰 뒤로 쓴 CPU 의 평균(1000 = CPU 하나)."""
    global _last
    with _guard:
        used, at = _stat("cpu.stat", "usage_usec"), time.monotonic()
        if used is None:
            return None
        if _last is None or not SHORT_S <= at - _last[0] <= LONG_S:
            _last = at, used
            time.sleep(SHORT_S)
            used, at = _stat("cpu.stat", "usage_usec"), time.monotonic()
            if used is None:  # 기다리는 사이 읽지 못하게 됨. 다음에는 처음부터 잰다
                _last = None
                return None
        (before, was), _last = _last, (at, used)
        return max(0, round((used - was) / (at - before) / 1000)) if at > before else None


def usage() -> dict:
    """cpu_milli, cpu_limit(1000 = 하나), mem_mib, mem_limit. 한도가 0 이면 한도 없음, None 이면 읽지 못함. 메모리는 언제든 비울 수 있는 파일 자리를 뺀 것(쿠버네티스가 보이는 값과 같은 셈)"""
    quota, _, period = (_text("cpu.max") or "").partition(" ")
    held, spare = _number(_text("memory.current")), _stat("memory.stat", "inactive_file") or 0
    return {"cpu_milli": _cpu_milli(), "cpu_limit": _limit(quota, 1000 / int(period)) if period.isdigit() and int(period) else None,
            "mem_mib": None if held is None else max(0, held - spare) >> 20, "mem_limit": _limit(_text("memory.max"), 1 / (1 << 20))}
