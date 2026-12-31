"""DDL 시험용 도구 — SQL 나누기, 이름 접두사 붙이기, SQLite·MariaDB 접속과 정리.

접속 정보는 FOGMAP_DB_HOST·PORT·USER·PASSWORD·NAME 환경 변수로만 받는다.
값은 어디에도 출력하지 않는다(오류 문구에도 키 이름만).
"""
from __future__ import annotations

import os
import pathlib
import re
import secrets
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db import apply as dbapply  # noqa: E402
from db.apply import outside_quotes, split_sql, strip_comments  # noqa: E402
from fogmap_web.db.connection import mariadb_options  # noqa: E402

DDL_PATH = pathlib.Path(os.environ.get("FOGMAP_DDL", ROOT / "db" / "fogmap_ddl.sql"))
DB_KEYS = ("FOGMAP_DB_HOST", "FOGMAP_DB_PORT", "FOGMAP_DB_USER", "FOGMAP_DB_PASSWORD", "FOGMAP_DB_NAME")
# 답이 이만큼 안 오면 접속을 끊는다. 적용 잠금 대기(120초)보다 길어야 한다
SOCKET_TIMEOUT = dbapply.LOCK_WAIT_SECONDS + 30
PREFIX_ROOT = "t228"  # 공용 DB에서 이 시험이 만든 것임을 알아보는 머리


def declared_names(ddl: str) -> set[str]:
    """DDL이 만드는 테이블·뷰·제약·인덱스 이름."""
    body = strip_comments(ddl)
    pats = [r"CREATE TABLE IF NOT EXISTS (\w+)", r"CREATE (?:OR REPLACE )?VIEW (\w+)", r"CONSTRAINT (\w+)",
            r"CREATE INDEX IF NOT EXISTS (\w+)"]
    return {n for p in pats for n in re.findall(p, body)}


def add_prefix(sql: str, names: set[str], prefix: str) -> str:
    """따옴표 밖의 이름에만 접두사. 'scope_plan' 같은 값 문자열은 그대로 둔다."""
    if not prefix:
        return sql
    rx = re.compile(r"\b(" + "|".join(sorted(names, key=len, reverse=True)) + r")\b")
    return "".join(part if quoted else rx.sub(lambda m: prefix + m.group(1), part)
                   for part, quoted in outside_quotes(sql))


class Rejected(Exception):
    pass


class Backend:
    name = "?"
    prefix = ""

    def __init__(self):
        self.ddl = DDL_PATH.read_text(encoding="utf-8")
        # 덧붙임 파일의 이름까지 알아야 접두사가 빠짐없이 붙는다
        self.names = declared_names(self.ddl)
        for f in sorted((ROOT / "db" / "migrations").glob("*.sql")):
            self.names |= declared_names(f.read_text(encoding="utf-8"))

    def sql(self, text: str) -> str:
        return add_prefix(text, self.names, self.prefix)

    def apply_ddl(self):
        for s in split_sql(self.sql(self.ddl)):
            self.execute(s)
        self.commit()

    def apply_all(self, demo: bool = False) -> list[str]:
        """운영과 같은 길(db/apply.py)로 적용한다. 다른 점은 접두사뿐."""
        return dbapply.apply(self.conn, self.name, demo=demo, rename=self.sql)

    def rows(self, q: str) -> list[tuple]:
        cur = self.conn.cursor()
        cur.execute(self.sql(q))
        got = [tuple(r) for r in cur.fetchall()]
        self.commit()  # 읽기만 해도 거래가 열려 표 잠금이 남는다(MariaDB)
        return got

    def run(self, text: str) -> None:
        for s in split_sql(self.sql(text)):
            self.execute(s)
        self.commit()

    def scalar(self, q: str):
        cur = self.conn.cursor()
        cur.execute(q)
        got = cur.fetchone()[0]
        self.commit()
        return got

    def execute(self, s: str):
        cur = self.conn.cursor()
        cur.execute(s)

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def try_violation(self, s: str) -> str | None:
        """위반 문장을 돌려 거부 문구를 돌려준다. 받아들여지면 None. 상태는 늘 되돌린다."""
        try:
            for one in split_sql(self.sql(s)):
                self.execute(one)
        except self.integrity_errors as e:  # type: ignore[attr-defined]
            self.rollback()
            return self.describe(e)
        self.rollback()
        return None


class SQLiteBackend(Backend):
    name = "sqlite"
    integrity_errors = (sqlite3.IntegrityError,)

    def __init__(self, path: str):
        super().__init__()
        self.conn = sqlite3.connect(path)
        self.conn.execute("PRAGMA foreign_keys = ON")

    @staticmethod
    def describe(e) -> str:
        return f"sqlite: {e}"

    def count(self, kind: str) -> int:
        return self.scalar(f"SELECT COUNT(*) FROM sqlite_master WHERE type = '{kind}' "
                           "AND name NOT LIKE 'sqlite_%'")

    def fresh_conn(self):
        return self.conn

    def cleanup(self) -> tuple[int, int]:
        self.conn.close()
        return 0, 0


def mariadb_params() -> dict:
    missing = [k for k in DB_KEYS if k != "FOGMAP_DB_PORT" and not os.environ.get(k)]
    if missing:
        raise RuntimeError("환경 변수 없음: " + ", ".join(missing))
    return dict(host=os.environ["FOGMAP_DB_HOST"], port=int(os.environ.get("FOGMAP_DB_PORT") or 3306),
                user=os.environ["FOGMAP_DB_USER"], password=os.environ["FOGMAP_DB_PASSWORD"],
                database=os.environ["FOGMAP_DB_NAME"], connect_timeout=15, **mariadb_options())


class MariaDBBackend(Backend):
    name = "mariadb"
    # 1062 중복 키 · 1451/1452 외래키 · 1048 NULL · 4025 CHECK
    CODES = {1062, 1451, 1452, 1048, 4025}

    def __init__(self):
        super().__init__()
        import pymysql
        self.pymysql = pymysql
        self.integrity_errors = (pymysql.err.IntegrityError, pymysql.err.OperationalError)
        self.prefix = f"{PREFIX_ROOT}{secrets.token_hex(2)}_"
        self.conn = self.fresh_conn(for_ddl=True)

    def fresh_conn(self, for_ddl: bool = False):
        c = self.pymysql.connect(**mariadb_params(),
                                 read_timeout=SOCKET_TIMEOUT, write_timeout=SOCKET_TIMEOUT)
        dbapply.limit_lock_wait(c.cursor())
        if for_ddl:
            dbapply.init_mariadb_session(c.cursor())
        return c

    def describe(self, e) -> str:
        code = e.args[0] if e.args else None
        if code not in self.CODES:
            raise e  # 문법 오류·열 수 틀림 등은 '거부'가 아니다
        return f"mariadb {code}: {e.args[1]}"

    def _like(self) -> str:
        return self.prefix.replace("_", r"\_") + "%"

    def count(self, kind: str) -> int:
        t = {"table": "BASE TABLE", "view": "VIEW"}[kind]
        return self.scalar("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() "
                           f"AND table_type = '{t}' AND table_name LIKE '{self._like()}'")

    def unprefixed_constraints(self) -> list[str]:
        cur = self.conn.cursor()
        cur.execute("SELECT constraint_name FROM information_schema.table_constraints "
                    "WHERE constraint_schema = DATABASE() "
                    f"AND table_name LIKE '{self._like()}' AND constraint_name <> 'PRIMARY'")
        got = sorted(n for (n,) in cur.fetchall() if not n.startswith(self.prefix))
        self.commit()
        return got

    def cleanup(self) -> tuple[int, int]:
        """이번 접두사 객체만 지운다. (지운 수, 남은 t228 객체 수) 를 돌려준다."""
        # 먼저 제 접속을 닫는다. 연 거래가 남아 있으면 아래 DROP 이 그 표 잠금을 기다려 스스로 멈춘다
        try:
            self.conn.close()
        except Exception:
            pass  # 이미 닫힘
        c = self.fresh_conn()
        try:
            cur = c.cursor()
            cur.execute("SELECT table_name, table_type FROM information_schema.tables "
                        f"WHERE table_schema = DATABASE() AND table_name LIKE '{self._like()}'")
            rows = cur.fetchall()
            cur.execute("SET SESSION foreign_key_checks = 0")
            for name, typ in sorted(rows, key=lambda r: r[1] != "VIEW"):  # 뷰 먼저
                assert name.startswith(self.prefix)
                cur.execute(f"DROP {'VIEW' if typ == 'VIEW' else 'TABLE'} IF EXISTS `{name}`")
            cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() "
                        f"AND table_name LIKE '{PREFIX_ROOT}%'")
            return len(rows), cur.fetchone()[0]
        finally:
            c.close()
