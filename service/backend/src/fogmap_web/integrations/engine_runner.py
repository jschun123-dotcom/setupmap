"""조사 건의 엔진 판으로 기록을 검사하고 추정한다 (research R-09, FR-028·030·080·121).

엔진은 빈 임시 폴더에서 도는 하위 프로세스다. 환경 변수를 넘기지 않아 비밀값을 모르고, engine_driver 가 파일과 인터넷을 막는다.
"""
import json
import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import engine_home

DRIVER = Path(__file__).with_name("engine_driver.py")
TIMEOUT = 120
KEEP = ("PATH", "SYSTEMROOT", "LANG")  # 파이썬이 뜨는 데 필요한 것만
log = logging.getLogger(__name__)


class EngineFailed(RuntimeError):
    pass


def ask(version_label: str, op: str, **data):
    home = engine_home.folder(version_label)
    env = {k: os.environ[k] for k in KEEP if k in os.environ} | {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
    with tempfile.TemporaryDirectory(prefix="engine-") as empty:
        try:
            done = subprocess.run([sys.executable, "-I", str(DRIVER), str(home)], cwd=empty, env=env, timeout=TIMEOUT,
                                  input=json.dumps({"op": op, **data}, ensure_ascii=False).encode(), capture_output=True)
        except subprocess.TimeoutExpired:
            raise EngineFailed(f"엔진 {op} 시간 초과") from None
    if done.returncode != 0:
        raise EngineFailed(f"엔진 {op} 실패: {done.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    return json.loads(done.stdout)


def check(version_label: str, events: list[dict]) -> list[list[str]]:
    """기록 검사의 문제 목록 [코드, 어디, 무엇]. 비면 통과."""
    return ask(version_label, "check", events=events)


def missing(version_label: str, events: list[dict]) -> list[str]:
    """조사를 끝냈다고 하기 전에 남은 일(엔진의 조사 순서, 결정 069). 그 규칙이 없는 앞의 판이면 빈 목록."""
    return ask(version_label, "missing", events=events)


def draw(version_label: str, events: list[dict]) -> str:
    """검사를 지난 기록의 안개지도 한 장(HTML)."""
    return ask(version_label, "draw", events=events)


def estimate(version_label: str, route_a: int, route_b: int, common: int) -> dict:
    return ask(version_label, "estimate", route_a=route_a, route_b=route_b, common=common)
