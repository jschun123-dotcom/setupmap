"""DB 적용 — 적힌 파일만, 적힌 순서로, 잠금 하나를 쥐고 돌린다 (research R-06).

사용: python db/apply.py mariadb            접속값은 FOGMAP_DB_HOST·PORT·USER·PASSWORD·NAME
      python db/apply.py sqlite <파일>
FOGMAP_SEED_DEMO=1 이면 시연 자료도 넣는다.

몇 번을 돌려도 결과가 같다. 접속값은 화면에도 오류 문구에도 찍지 않는다.
"""
from __future__ import annotations

import os
import pathlib
import re
import sqlite3
import sys

DB_DIR = pathlib.Path(__file__).resolve().parent
DB_KEYS = ("FOGMAP_DB_HOST", "FOGMAP_DB_PORT", "FOGMAP_DB_USER", "FOGMAP_DB_PASSWORD", "FOGMAP_DB_NAME")

BASE_DDL = "fogmap_ddl.sql"
# 기준 DDL 이 맨 마지막에 만드는 것. 이것이 있으면 기준 DDL 은 끝까지 적용된 것이다.
# 다시 돌리면 뷰를 지웠다 만드는 동안 옛 파드가 읽지 못하므로, 없을 때만 돌린다.
BASE_LAST_INDEX = "ix_case_owner"

# {db} 는 mariadb 또는 sqlite 로 바뀐다
FILES = [
    "migrations/0002_spec_additions.sql",
    "migrations/0044_view_version.sql",  # 아래 뷰를 돌릴지 이 표를 보고 정한다
    "migrations/0002_views.{db}.sql",
    "seed/0003_seed.sql",
    "migrations/0005_rest_tables.sql",
    "migrations/0042_understanding.sql",  # 아래 뷰가 이 표를 본다
    "migrations/0005_views.{db}.sql",
    "migrations/0008_llm_usage.sql",
    "migrations/0007_case_timing.sql",
    "migrations/0010_known_first.sql",
    "migrations/0012_setup_example.sql",
    "migrations/0013_method_compare.sql",
    "migrations/0014_shared_map.sql",
    "migrations/0015_promote_wait.sql",
    "migrations/0020_concept_levels.sql",
    "migrations/0021_item_needs.sql",
    "migrations/0022_case_example.sql",
    "migrations/0030_evidence.sql",
    "migrations/0031_guest.sql",
    "migrations/0033_project_tools.sql",
    "migrations/0034_paper_search.sql",
    "migrations/0035_name_gloss.sql",
    "migrations/0036_case_level.sql",
    "migrations/0037_method_stages.sql",
    "migrations/0039_chosen_reason.sql",
    "migrations/0040_slot_sets.sql",
    "migrations/0041_project_types.sql",
    "migrations/0043_compared_slot.sql",
    "migrations/0045_infra_slots.sql",
    "migrations/0046_more_project_types.sql",
    "migrations/0047_kind_slots.sql",
    "migrations/0048_training_data.sql",
    "migrations/0049_training_run.sql",
    "migrations/0050_device_token.sql",
    "migrations/0051_judge_drift.sql",
    "migrations/0052_training_table.sql",
    "migrations/0053_training_augmented.sql",
    "migrations/0054_training_table_tools.sql",
    "migrations/0055_rollback_target.sql",
    "migrations/0056_roll_record.sql",
    "migrations/0057_service_state.sql",
    "migrations/0058_watch_alarm.sql",
    "migrations/0059_project_type_names.sql",
]
# 뷰의 판 번호 (결정 117). 뷰 파일을 고치면 하나 올린다. 예전 것으로 되돌릴 때도 내리지 않고 올린다.
# DB 에 적힌 번호가 이보다 크면 더 새 코드가 만든 뷰이므로 건드리지 않는다. 판을 바꾸는 동안 옛 파드가 다시 떠도 뷰가 돌아가지 않는다.
VIEW_VERSION = 1
VIEW_FILES = ("migrations/0002_views.{db}.sql", "migrations/0005_views.{db}.sql")
# 시연 자료: (파일, 이미 들어갔는지 세는 문장). 한 번 들어간 뒤에는 건너뛴다 —
# 사람이 시연 자료를 고치거나 지웠는데 파드가 뜰 때마다 되살아나면 안 된다.
DEMO_FILES = [
    ("seed/0004_demo.sql", "SELECT COUNT(*) FROM app_user WHERE user_id = 900000001"),
    ("seed/0006_demo_rest.sql", "SELECT COUNT(*) FROM organization WHERE org_id = 900000001"),
    ("seed/0009_demo_numbers.sql", "SELECT COUNT(*) FROM id_sequence WHERE seq_name = 'research_event' AND next_val >= 910000000"),
    ("seed/0011_plain_names.sql", "SELECT COUNT(*) FROM app_user WHERE user_id = 900000001 AND display_name NOT LIKE '%(시연)%'"),
    # 셋업 예시 파일은 이 파일의 맨 끝에 들어간다. 사람이 예시 글을 고쳐도 이 줄은 남는다
    ("seed/0032_space_examples.sql", "SELECT COUNT(*) FROM file_blob WHERE ref = '0472430351f85f916ef5250d8e0a009e79d9b7155653e1692ff5d1ad190e0f07'"),
    # 마지막에 넣는 파일이 있으면 끝까지 들어간 것이다
    ("seed/0038_example_fetch.sql", "SELECT COUNT(*) FROM file_blob WHERE ref = '0e19ff7f3dc5b3b96ca967aa432548df604d244e1870eb9a021bc6c9003f512c'"),
]

LOCK_WAIT_SECONDS = 120  # 다른 적용이 끝나기를 기다리는 시간
# 표·뷰·줄 잠금을 기다리는 시간. 옛 파드가 거래를 연 채 쉬면 DDL 이 끝없이 기다리고(서버 기본값은 하루까지),
# 그동안 새로 온 읽기도 그 뒤에 줄을 선다. 짧게 기다리고 실패해 파드가 다시 시도하게 한다.
TABLE_LOCK_WAIT_SECONDS = 10
MARIADB_LOCK_TIMEOUT = 1205


class ApplyError(Exception):
    """화면에 그대로 보여도 되는 오류. 접속값이 들어 있지 않다."""


# --- SQL 나누기 ---------------------------------------------------------
_TOKEN = re.compile(r"('(?:[^']|'')*')|(--[^\n]*)")


def strip_comments(sql: str) -> str:
    """-- 주석을 지운다. 문자열과 주석을 한 번에 훑어야 주석 안의 ' 나 문자열 안의 -- 에 속지 않는다."""
    return _TOKEN.sub(lambda m: m.group(1) or "", sql)


def outside_quotes(text: str):
    """(조각, 따옴표 안인가) 를 차례로 낸다. 주석은 지운다."""
    for i, part in enumerate(re.split(r"('(?:[^']|'')*')", strip_comments(text))):
        yield part, i % 2 == 1


def split_sql(sql: str) -> list[str]:
    """주석을 지우고 따옴표 밖의 ; 로 문장을 나눈다."""
    stmts, cur = [], []
    for part, quoted in outside_quotes(sql):
        if quoted:
            cur.append(part)
            continue
        pieces = part.split(";")
        for j, p in enumerate(pieces):
            cur.append(p)
            if j < len(pieces) - 1:
                stmts.append("".join(cur).strip())
                cur = []
    stmts.append("".join(cur).strip())
    return [s for s in stmts if s]


# --- 접속 ---------------------------------------------------------------
def limit_lock_wait(cur) -> None:
    cur.execute(f"SET SESSION lock_wait_timeout = {TABLE_LOCK_WAIT_SECONDS}")  # 표·뷰(DDL)
    cur.execute(f"SET SESSION innodb_lock_wait_timeout = {TABLE_LOCK_WAIT_SECONDS}")  # 줄


def init_mariadb_session(cur) -> None:
    limit_lock_wait(cur)
    # DDL 의 '||' 는 문자열 잇기여야 한다(기본은 OR)
    cur.execute("SET SESSION sql_mode = CONCAT(@@SESSION.sql_mode, ',PIPES_AS_CONCAT')")
    cur.execute("SET SESSION time_zone = '+00:00'")
    # 꺼져 있으면 NULL 허용 TIMESTAMP 가 NOT NULL 로 바뀌어 CHECK 가 깨진다
    cur.execute("SET SESSION explicit_defaults_for_timestamp = ON")


def connect_mariadb():
    import pymysql

    missing = [k for k in DB_KEYS if k != "FOGMAP_DB_PORT" and not os.environ.get(k)]
    if missing:
        raise ApplyError("환경 변수 없음: " + ", ".join(missing))
    try:
        port = int(os.environ.get("FOGMAP_DB_PORT") or 3306)
    except ValueError:
        raise ApplyError("FOGMAP_DB_PORT 가 숫자가 아님") from None
    try:
        conn = pymysql.connect(
            host=os.environ["FOGMAP_DB_HOST"], port=port, user=os.environ["FOGMAP_DB_USER"],
            password=os.environ["FOGMAP_DB_PASSWORD"], database=os.environ["FOGMAP_DB_NAME"],
            charset="utf8mb4", connect_timeout=15, autocommit=False)
    except Exception as e:  # 문구에 주소와 계정이 들어 있어 번호만 남긴다
        code = e.args[0] if e.args and isinstance(e.args[0], int) else type(e).__name__
        raise ApplyError(f"DB 접속 실패 (오류 {code})") from None
    init_mariadb_session(conn.cursor())
    return conn


def connect_sqlite(path: str):
    conn = sqlite3.connect(path, timeout=LOCK_WAIT_SECONDS)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def check_database_name(cur, expected: str) -> None:
    """엉뚱한 DB 에 표를 만들지 않게 본다. 서버 설정에 따라 이름이 소문자로 바뀔 수 있어 대소문자는 보지 않는다."""
    cur.execute("SELECT DATABASE()")
    actual = cur.fetchone()[0]
    if (actual or "").lower() != expected.lower():
        raise ApplyError("접속한 DB 이름이 FOGMAP_DB_NAME 과 다름")


# --- 적용 ---------------------------------------------------------------
def _redact(text: str) -> str:
    for key in DB_KEYS:
        value = os.environ.get(key)
        if value:
            text = text.replace(value, f"<{key}>")
    return text


def _scalar(cur, sql: str):
    cur.execute(sql)
    return cur.fetchone()[0]


_ADD_COLUMN = re.compile(r"ALTER TABLE (\w+) ADD COLUMN (\w+)")


def _has_column(cur, kind: str, table: str, column: str) -> bool:
    if kind == "sqlite":
        sql = f"SELECT COUNT(*) FROM pragma_table_info('{table}') WHERE name = '{column}'"
    else:
        sql = ("SELECT COUNT(*) FROM information_schema.columns "
               f"WHERE table_schema = DATABASE() AND table_name = '{table}' AND column_name = '{column}'")
    return _scalar(cur, sql) > 0


def _run_file(cur, kind: str, name: str, rename) -> None:
    text = (DB_DIR / name).read_text(encoding="utf-8")
    for n, stmt in enumerate(split_sql(rename(text)), 1):
        if (added := _ADD_COLUMN.match(stmt)) and _has_column(cur, kind, *added.groups()):
            continue  # 두 번째 적용. 칸 더하기는 표처럼 IF NOT EXISTS 로 두 DB 에 함께 적을 수 없다
        try:
            cur.execute(stmt)
        except Exception as e:
            head = " ".join(stmt.split())[:80]
            if e.args and e.args[0] == MARIADB_LOCK_TIMEOUT:
                raise ApplyError(_redact(
                    f"{name} 의 {n}번째 문장이 잠금을 {TABLE_LOCK_WAIT_SECONDS}초 안에 얻지 못함: {head} … — "
                    "다른 접속이 같은 표나 뷰를 쓴 거래를 닫지 않고 있음(읽기만 해도 잠금이 남음). "
                    "SHOW FULL PROCESSLIST 에서 오래 쉬는 접속을 찾아 닫은 뒤 다시 적용")) from None
            raise ApplyError(_redact(f"{name} 의 {n}번째 문장 실패: {head} … — {e}")) from None


def _base_applied(cur, kind: str, rename) -> bool:
    index = rename(BASE_LAST_INDEX)
    if kind == "sqlite":
        sql = f"SELECT COUNT(*) FROM sqlite_master WHERE type = 'index' AND name = '{index}'"
    else:
        sql = ("SELECT COUNT(*) FROM information_schema.statistics "
               f"WHERE table_schema = DATABASE() AND index_name = '{index}'")
    return _scalar(cur, sql) > 0


def _views_are_newer(cur, rename) -> bool:
    return (_scalar(cur, rename("SELECT MAX(version_no) FROM schema_view_version")) or 0) > VIEW_VERSION


def _note_view_version(cur, rename) -> None:
    """뷰를 모두 만든 뒤에만 적는다. 가운데에서 멈추면 앞 번호가 남아 다음 적용이 다시 만든다."""
    cur.execute(rename("DELETE FROM schema_view_version"))
    cur.execute(rename(f"INSERT INTO schema_view_version (row_no, version_no, applied_at) VALUES (1, {VIEW_VERSION}, CURRENT_TIMESTAMP)"))


def _lock(conn, cur, kind: str) -> None:
    if kind == "sqlite":
        cur.execute("BEGIN IMMEDIATE")  # 끝까지 한 트랜잭션(SQLite 는 표 만들기도 되돌릴 수 있음)
        return
    # GET_LOCK 이름은 서버 전체가 함께 쓴다. 다른 팀과 겹치지 않게 DB 이름을 앞에 붙인다.
    # 표를 만드는 문장이 트랜잭션을 확정해도 이 잠금은 풀리지 않는다.
    got = _scalar(cur, f"SELECT GET_LOCK(CONCAT(DATABASE(), ':fogmap_apply'), {LOCK_WAIT_SECONDS})")
    if got != 1:
        raise ApplyError(f"다른 적용이 {LOCK_WAIT_SECONDS}초 안에 끝나지 않음")


def apply(conn, kind: str, demo: bool = False, rename=lambda sql: sql) -> list[str]:
    """돌린 파일 이름을 돌려준다. rename 은 시험이 표 이름에 접두사를 붙이는 자리다."""
    done: list[str] = []
    cur = conn.cursor()
    conn.commit()
    _lock(conn, cur, kind)
    try:
        todo = [] if _base_applied(cur, kind, rename) else [BASE_DDL]
        todo += [f.format(db=kind) for f in FILES]
        views = [f.format(db=kind) for f in VIEW_FILES]
        for name in todo:
            if name in views and _views_are_newer(cur, rename):
                continue
            _run_file(cur, kind, name, rename)
            done.append(name)
            if name == views[-1]:
                _note_view_version(cur, rename)
            if kind == "mariadb":
                conn.commit()  # 자료 파일은 통째로 들어가거나 하나도 안 들어간다
        for name, count_sql in DEMO_FILES if demo else []:
            if _scalar(cur, rename(count_sql)) == 0:
                _run_file(cur, kind, name, rename)
                done.append(name)
                if kind == "mariadb":
                    conn.commit()
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        if kind == "mariadb":
            try:
                cur.execute("SELECT RELEASE_LOCK(CONCAT(DATABASE(), ':fogmap_apply'))")
            except Exception:
                pass  # 접속이 끊겼으면 서버가 잠금을 풀었다
    return done


def main(argv: list[str]) -> int:
    kind = argv[1] if len(argv) > 1 else ""
    if (kind, len(argv)) not in (("mariadb", 2), ("sqlite", 3)):
        print("사용: db/apply.py mariadb | sqlite <파일>", file=sys.stderr)
        return 2
    conn = None
    try:
        if kind == "mariadb":
            conn = connect_mariadb()
            check_database_name(conn.cursor(), os.environ["FOGMAP_DB_NAME"])
        else:
            conn = connect_sqlite(argv[2])
        done = apply(conn, kind, demo=os.environ.get("FOGMAP_SEED_DEMO") == "1")
        for name in done:
            print(f"적용: {name}")
        if VIEW_FILES[-1].format(db=kind) not in done:
            print(f"뷰는 그대로 둠: DB 의 뷰가 이 코드의 판({VIEW_VERSION})보다 새것")
        return 0
    except ApplyError as e:
        print(f"적용 실패: {e}", file=sys.stderr)
        return 1
    finally:
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
