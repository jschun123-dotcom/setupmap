"""DB 접속과 트랜잭션 (research R-04·R-06·R-15). SQL 은 직접 쓰고 ORM 은 두지 않는다.

    with tx() as db:                       # 바꾸기. 예외가 나면 모두 되돌린다
        row = db.one("SELECT ... WHERE case_id = %s", case_id, lock=True)
        db.run("UPDATE ... SET value = %s WHERE case_id = %s", value, case_id)
        db.insert("표 이름", new_id=db.next_id("표 이름"), value=value)
    with read() as db:                     # 읽기만
        rows = db.all("SELECT ...")

- 자리표시는 두 DB 모두 %s. 줄은 dict 이고, 시각은 UTC 를 단 datetime, 소수는 int·float 로 나온다.
- 조건을 보고 바꿀 때는 lock=True 로 그 줄을 먼저 잠근다. 잠근 뒤의 읽기는 남이 확정한 값을 본다(READ COMMITTED).
- 운영은 수업 MariaDB(FOGMAP_DB_*), 시험과 개발 PC 는 SQLite 파일(FOGMAP_DB_SQLITE).
"""
from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from .. import settings
from ..api.errors import ApiError

POOL_IDLE = 5  # 쉬는 접속을 이만큼까지 들고 있는다
POOL_MAX = 20  # 한 프로세스가 한꺼번에 쓰는 접속. 수업 DB 를 다른 팀과 함께 쓴다
POOL_WAIT_SECONDS = 10
LOCK_WAIT_SECONDS = 10
MARIADB_BUSY = {1205, 1213}  # 잠금 대기 초과 · 교착
MARIADB_DOWN = {2003, 2006, 2013}  # 닿지 않음 · 끊김


class DbDown(ApiError):
    status, code, message = 503, "unavailable", "지금은 기록 저장소에 닿지 않습니다. 기록은 보존됩니다."


class Busy(ApiError):
    status, code, message = 503, "busy", "다른 요청과 겹쳤습니다. 잠시 뒤 다시 해 주세요."


def now() -> datetime:
    """DB 에 적는 시각. 표의 TIMESTAMP 가 초까지만 담으므로 초에서 자른다."""
    return datetime.now(timezone.utc).replace(microsecond=0)


def utc(value: Any) -> datetime | None:
    """DB 가 준 시각을 UTC datetime 으로. SQLite 는 MAX() 같은 계산 열을 글자로 준다."""
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _out(value: Any) -> Any:
    if isinstance(value, datetime):
        return utc(value)
    if isinstance(value, Decimal):  # MariaDB 의 SUM()·NUMERIC. SQLite 는 처음부터 int·float
        return int(value) if value.as_tuple().exponent == 0 else float(value)
    return value


def _in(value: Any) -> Any:
    if isinstance(value, datetime):
        return utc(value).strftime("%Y-%m-%d %H:%M:%S")
    return value


sqlite3.register_converter("TIMESTAMP", lambda raw: utc(raw.decode()))


class Db:
    """트랜잭션 하나. tx()·read() 가 만들어 준다."""

    def __init__(self, database: "Database", conn):
        self.database, self.kind, self._conn = database, database.kind, conn
        self._after_rollback: list[Callable[[Db], None]] = []

    def _execute(self, sql: str, args: tuple):
        sql = self.database.rename(sql)
        args = tuple(_in(a) for a in args)
        if self.kind == "sqlite":
            sql = re.sub(r"%([s%])", lambda m: "?" if m.group(1) == "s" else "%", sql)
        cur = self._conn.cursor()
        try:
            cur.execute(sql, args)
        except Exception as e:
            if _is_busy(e):
                raise Busy() from None
            if self.kind == "mariadb" and e.args and e.args[0] in MARIADB_DOWN:
                raise DbDown() from None
            raise
        return cur

    def all(self, sql: str, *args, lock: bool = False) -> list[dict]:
        if lock and self.kind == "mariadb":  # SQLite 는 tx() 가 처음부터 쓰기 잠금을 쥔다
            sql += " FOR UPDATE"
        cur = self._execute(sql, args)
        names = [c[0] for c in cur.description]
        return [{n: _out(v) for n, v in zip(names, row)} for row in cur.fetchall()]

    def one(self, sql: str, *args, lock: bool = False) -> dict | None:
        rows = self.all(sql, *args, lock=lock)
        return rows[0] if rows else None

    def scalar(self, sql: str, *args) -> Any:
        row = self.one(sql, *args)
        return next(iter(row.values())) if row else None

    def run(self, sql: str, *args) -> int:
        """바뀐(찾은) 줄 수."""
        return self._execute(sql, args).rowcount

    def insert(self, table: str, **values) -> None:
        """표 이름과 열 이름은 코드에 적힌 상수만. 값은 모두 자리표시로 넘어간다."""
        marks = ", ".join(["%s"] * len(values))
        self.run(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})", *values.values())

    def next_id(self, seq_name: str) -> int:
        from .ids import next_id
        return next_id(self, seq_name)

    def after_rollback(self, write: Callable[["Db"], None]) -> None:
        """이 트랜잭션이 되돌려져도 남아야 할 기록(게이트 차단). 되돌린 뒤 새 트랜잭션에서 돈다."""
        self._after_rollback.append(write)


def _is_busy(e: Exception) -> bool:
    if isinstance(e, sqlite3.OperationalError):
        return "locked" in str(e)
    return bool(e.args) and e.args[0] in MARIADB_BUSY and type(e).__module__.startswith("pymysql")


class Database:
    """접속을 만들고 빌려준다. rename 은 시험이 공용 DB 에서 표 이름에 접두사를 붙이는 자리."""

    def __init__(self, kind: str, connect: Callable[[], Any], rename: Callable[[str], str] = lambda sql: sql):
        self.kind, self._connect, self.rename = kind, connect, rename
        self._idle: list[Any] = []
        self._guard = threading.Lock()
        self._slots = threading.BoundedSemaphore(POOL_MAX)

    def _take(self):
        while True:
            with self._guard:
                conn = self._idle.pop() if self._idle else None
            if conn is None:
                break
            try:
                conn.ping(reconnect=False)  # 다시 잇게 두면 세션 설정이 빠진 접속이 된다
                return conn
            except Exception:
                _quiet(conn.close)
        try:
            return self._connect()
        except Exception:  # 문구에 주소와 계정이 들어 있어 옮기지 않는다
            raise DbDown() from None

    def _give(self, conn, healthy: bool) -> None:
        if healthy and self.kind == "mariadb":
            with self._guard:
                if len(self._idle) < POOL_IDLE:
                    self._idle.append(conn)
                    return
        _quiet(conn.close)

    @contextmanager
    def session(self, write: bool) -> Iterator[Db]:
        if not self._slots.acquire(timeout=POOL_WAIT_SECONDS):
            raise Busy()
        try:
            conn = self._take()
            healthy = False
            try:
                db = Db(self, conn)
                self._begin(conn, write)
                try:
                    yield db
                    conn.commit()
                    healthy = True
                except BaseException as e:
                    if isinstance(e, DbDown):
                        raise  # 끊긴 접속은 되돌릴 것도 없다. 서버가 되돌린다
                    conn.rollback()
                    if db._after_rollback:
                        self._keep_notes(conn, db)
                    healthy = isinstance(e, Exception)
                    raise
            finally:
                self._give(conn, healthy)
        finally:
            self._slots.release()

    def _keep_notes(self, conn, db: Db) -> None:
        notes = Db(self, conn)
        self._begin(conn, True)
        try:
            for write in db._after_rollback:
                write(notes)
            conn.commit()
        except BaseException:
            conn.rollback()
            raise

    def _begin(self, conn, write: bool) -> None:
        if self.kind == "sqlite":
            try:
                conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            except sqlite3.OperationalError as e:
                if _is_busy(e):
                    raise Busy() from None
                raise
        else:
            conn.begin()

    def close(self) -> None:
        with self._guard:
            idle, self._idle = self._idle, []
        for conn in idle:
            _quiet(conn.close)


def _quiet(call: Callable[[], Any]) -> None:
    try:
        call()
    except Exception:
        pass


def init_mariadb_session(cur) -> None:
    """접속마다 한 번 (R-06)."""
    cur.execute("SET SESSION sql_mode = CONCAT(@@SESSION.sql_mode, ',PIPES_AS_CONCAT')")
    cur.execute("SET SESSION time_zone = '+00:00'")
    cur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
    cur.execute(f"SET SESSION innodb_lock_wait_timeout = {LOCK_WAIT_SECONDS}")


def mariadb_options() -> dict[str, Any]:
    """결과를 바꾸는 접속 설정. 시험용 연결(tests/db/dbkit.py)도 이것을 쓴다."""
    from pymysql.constants import CLIENT

    # FOUND_ROWS: 같은 값으로 고쳐도 찾은 줄 수를 센다(SQLite 와 같게)
    return {"charset": "utf8mb4", "autocommit": False, "client_flag": CLIENT.FOUND_ROWS}


def mariadb(s: settings.Settings) -> Database:
    def connect():
        import pymysql

        conn = pymysql.connect(
            host=s.db_host, port=s.db_port, user=s.db_user, password=s.db_password, database=s.db_name,
            connect_timeout=5, read_timeout=30, write_timeout=30, **mariadb_options())
        init_mariadb_session(conn.cursor())
        return conn

    return Database("mariadb", connect)


def sqlite(path: str) -> Database:
    def connect():
        # FastAPI 는 요청을 여는 스레드와 닫는 스레드가 다를 수 있다. 접속 하나를 동시에 쓰지는 않는다
        conn = sqlite3.connect(path, timeout=LOCK_WAIT_SECONDS, isolation_level=None, check_same_thread=False,
                               detect_types=sqlite3.PARSE_DECLTYPES)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    return Database("sqlite", connect)


_current: Database | None = None
_current_guard = threading.Lock()


def use(database: Database | None) -> None:
    """쓸 DB 를 정한다(시험). None 이면 다음에 쓸 때 환경 변수로 다시 정한다."""
    global _current
    with _current_guard:
        if _current is not None:
            _current.close()
        _current = database


def current() -> Database:
    global _current
    with _current_guard:
        if _current is None:
            s = settings.load()
            if s.db_host:
                _current = mariadb(s)
            elif s.db_sqlite:
                _current = sqlite(s.db_sqlite)
            else:
                raise DbDown()
        return _current


def tx():
    return current().session(write=True)


def read():
    return current().session(write=False)
