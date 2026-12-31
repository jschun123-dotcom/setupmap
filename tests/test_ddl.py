"""DB 정의(docs/design/fogmap_ddl.sql) 실행 검증 계약(SD_03 15-2, 이슈 #89에서 손 검증을 테스트로 옮김).

- ① 무오류 실행, ② 같은 연결에서 두 번 실행(멱등)
- ③ 위반 시험 파일(docs/design/fogmap_ddl_test.sql)의 문장마다 앞 줄 기대와 실제가 같음
  - `-- expect ok`        들어가야 함(오류 없음)
  - `-- expect fail 설명`  DB 규칙(CHECK·UNIQUE·외래키·트리거 RAISE = sqlite3.IntegrityError)이 거부해야 함.
                          문법 오류·없는 칸·없는 표 같은 다른 DB 오류는 거부로 치지 않고 시험 실패(검토 1/2 지적 2).
                          설명의 첫 낱말이 규칙 이름(chk_… / trg_…)이면 그 규칙에 막혀야 함
                          (CHECK는 알림에 이름이 나옴. 트리거는 알림 글에 이름이 없어 첫 낱말을 trg_로 쓰지 않음)
  - `-- expect rows N 설명` SELECT 결과 행 수가 N
"""

import re
import sqlite3

import pytest

from fogmap import db

TEST_SQL = db.DDL.parent / "fogmap_ddl_test.sql"
EXPECT = re.compile(r"^-- expect (ok|fail|rows (\d+))(?:\s+(.*))?$")


def statements(text):
    """(기대 줄 번호, 기대, 행 수, 설명, 문장) 목록. 기대 줄 다음부터 완결된 SQL 문장 하나까지."""
    out, cur, sql = [], None, []
    for no, line in enumerate(text.splitlines(), 1):
        m = EXPECT.match(line.strip())
        if m:
            assert cur is None, f"{no}줄: 앞 기대({cur[0]}줄)의 문장이 끝나지 않음"
            cur, sql = (no, m.group(1).split()[0], int(m.group(2)) if m.group(2) else None, m.group(3) or ""), []
            continue
        if cur is None or (not sql and (not line.strip() or line.lstrip().startswith("--"))):
            continue
        sql.append(line)
        if sqlite3.complete_statement("\n".join(sql)):
            out.append((*cur, "\n".join(sql)))
            cur = None
    assert cur is None, f"{cur[0]}줄: 기대 뒤에 문장이 없음"
    return out


def run(ddl_text, test_text):
    """DDL을 두 번 실행한 뒤 시험 문장을 차례로 돌려, 기대와 다른 것의 목록을 돌려준다."""
    con = sqlite3.connect(":memory:", isolation_level=None)
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(ddl_text)
    con.executescript(ddl_text)                       # ② 멱등
    wrong = []
    for no, kind, rows, why, sql in statements(test_text):
        try:
            got = con.execute(sql).fetchall()
            err, rule_err = None, False
        except sqlite3.DatabaseError as e:
            got, err, rule_err = None, f"{type(e).__name__}: {e}", isinstance(e, sqlite3.IntegrityError)
        rule = why.split()[0] if why.split() and re.match(r"^chk_\w+$", why.split()[0]) else None
        if kind == "ok" and err:
            wrong.append(f"{no}줄 들어가야 하는데 거부: {err}")
        elif kind == "fail" and not err:
            wrong.append(f"{no}줄 거부돼야 하는데 들어감: {why}")
        elif kind == "fail" and not rule_err:
            wrong.append(f"{no}줄 DB 규칙이 아닌 오류로 거부(시험 문장이 틀림): {err}")
        elif kind == "fail" and rule and rule not in err:
            wrong.append(f"{no}줄 {rule}에 막혀야 하는데 다른 것에 막힘: {err}")
        elif kind == "rows" and (err or len(got) != rows):
            wrong.append(f"{no}줄 행 수 {rows}이어야 하는데 {err or len(got)}")
    con.close()
    return wrong


@pytest.fixture(scope="module")
def texts():
    return db.DDL.read_text(encoding="utf-8"), TEST_SQL.read_text(encoding="utf-8")


def test_ddl_test_file_all_as_expected(texts):
    ddl, test = texts
    assert run(ddl, test) == []


@pytest.mark.parametrize("bad, sql", [
    ("문법 오류", "INSERT INTO run_event (run_id, seq VALUES ('x', 1);"),
    ("없는 칸", "INSERT INTO run_event (run_id, seq, no_such) VALUES ('x', 1, 1);"),
    ("없는 표", "INSERT INTO no_such_table (a) VALUES (1);"),
])
def test_non_rule_error_is_not_an_expected_rejection(texts, bad, sql):
    """거부 기대 문장이 DB 규칙이 아닌 오류로 실패하면 기대대로가 아님(검토 1/2 지적 2)."""
    wrong = run(texts[0], f"-- expect fail {bad}\n{sql}\n")
    assert len(wrong) == 1 and "DB 규칙이 아닌 오류" in wrong[0], wrong


def test_rule_error_is_an_expected_rejection(texts):
    assert run(texts[0], "-- expect fail chk_cell_code 칸 번호 밖\nINSERT INTO common_cell (cell_code, name) "
                         "VALUES ('C11', 'x');\n") == []


def test_ddl_test_file_has_all_three_kinds(texts):
    kinds = [s[1] for s in statements(texts[1])]
    assert kinds.count("ok") > 0 and kinds.count("fail") > 0 and kinds.count("rows") > 0


@pytest.mark.parametrize("rule", ["chk_ev_query", "chk_ev_value", "chk_ev_directive_by", "chk_ev_target"])
def test_each_new_rule_is_needed(texts, rule):
    """이슈 #89에서 더한 규칙을 하나씩 뺀 사본에서는 시험이 기대와 달라짐(규칙마다 그 규칙을 보는 시험이 있음)."""
    ddl, test = texts
    head = f"CONSTRAINT {rule} CHECK ("
    assert ddl.count(head) == 1, rule
    without = ddl.replace(head, head + "1 OR ")      # 늘 참인 규칙으로(뺀 것과 같음)
    assert run(without, test), f"{rule}를 빼도 시험이 모두 기대대로"
