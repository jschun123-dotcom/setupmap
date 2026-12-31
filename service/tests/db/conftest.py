"""DDL 시험 대상 고르기.

FOGMAP_TEST_BACKEND=sqlite (기본, 빠름) | mariadb (수업 MariaDB, FOGMAP_DB_* 환경 변수로 접속)
mariadb 일 때만 저장소 루트의 .env 를 읽는다(이미 있는 환경 변수가 우선).
"""
import faulthandler
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import dbkit  # noqa: E402

BACKEND = os.environ.get("FOGMAP_TEST_BACKEND", "sqlite")
_cleanup_report: list[str] = []

# 시험 전체의 시간 상한(초). 넘으면 다음 시험으로 가지 않고 만든 표를 지운 뒤 실패로 끝난다.
# 시험 하나가 아예 안 끝나면 그 뒤 HARD_EXTRA 초에 멈춘 자리를 찍고 강제로 끝낸다(이때는 표가 남을 수 있음).
LIMIT = float(os.environ.get("FOGMAP_TEST_LIMIT_S") or 900)
HARD_EXTRA = float(os.environ.get("FOGMAP_TEST_HARD_EXTRA_S") or dbkit.SOCKET_TIMEOUT + 30)
_started = time.monotonic()


def pytest_configure(config):
    # 시험 중에는 화면 출력이 가려지므로 지금의 오류 출력을 따로 잡아 둔다
    faulthandler.dump_traceback_later(LIMIT + HARD_EXTRA, exit=True, file=os.dup(2))


def pytest_unconfigure(config):
    faulthandler.cancel_dump_traceback_later()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item):
    result = yield
    if time.monotonic() - _started > LIMIT:
        item.session.shouldfail = f"DB 시험이 {LIMIT:g}초를 넘어 멈춤 (마지막 시험 {item.nodeid})"
    return result


def make_backend(tmp_dir):
    if BACKEND == "sqlite":
        return dbkit.SQLiteBackend(str(tmp_dir / "fogmap.sqlite"))
    if BACKEND == "mariadb":
        from dotenv import load_dotenv
        load_dotenv(dbkit.ROOT / ".env", override=False)
        return dbkit.MariaDBBackend()
    raise ValueError(f"FOGMAP_TEST_BACKEND 는 sqlite 또는 mariadb: {BACKEND!r}")


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    """빈 DB(또는 공용 DB 안의 새 접두사)를 만들고, 끝나면 그 접두사 객체를 지운다."""
    b = make_backend(tmp_path_factory.mktemp("db"))
    try:
        yield b
    finally:
        dropped, left = b.cleanup()
        if b.name == "mariadb":
            _cleanup_report.append(f"정리: 접두사 {b.prefix} 객체 {dropped}개 지움, 남은 {dbkit.PREFIX_ROOT}* 객체 {left}개")


def pytest_report_header(config):
    return f"FogMap DDL backend: {BACKEND} · DDL: {dbkit.DDL_PATH.relative_to(dbkit.ROOT)}"


def pytest_terminal_summary(terminalreporter):
    for line in _cleanup_report:
        terminalreporter.write_line(line)
