"""T-01·T-02·T-03 — FogMap DDL 적용·멱등·위반 거부 (IMPL 2-1, SD_03 §17·§18 W1).

기대값은 DDL 파일 자체에서 읽는다: 준비 데이터와 위반 문장 V01~V20 은 DDL ⑤ 주석,
'어느 제약이 막아야 하나' 는 위반 줄의 제약 이름과 DDL 의 제약 정의.
"""
import re

import pytest

import dbkit

TABLES, VIEWS, GATES, VIOLATION_COUNT = 38, 14, 9, 20  # IMPL 2-1 T-01·T-03


def section5(ddl: str):
    """DDL ⑤ 주석에서 (준비 문장들, [(V번호, 제약 이름, 문장)]) 을 읽는다."""
    tail = ddl[ddl.index("-- [준비]"):ddl.index("-- [게이트 뷰 동작 확인")]
    prep_part, viol_part = tail.split("-- [위반 시도")
    seed = [ln[3:].strip() for ln in prep_part.splitlines() if ln.startswith("-- INSERT")]
    viol = []
    for ln in viol_part.splitlines():
        m = re.match(r"-- (V\d\d) (\w+)\s*: (?:\([^)]*\) )?(.+)$", ln)
        if m:
            viol.append((m.group(1), m.group(2), m.group(3).strip()))
    return seed, viol


def key_constraints(ddl: str) -> dict[str, tuple[str, list[str]]]:
    """PK·UNIQUE 제약 이름 → (테이블, 열들). SQLite 는 오류에 제약 이름 대신 테이블.열을 낸다."""
    out = {}
    body = dbkit.strip_comments(ddl)
    for table, block in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);", body, re.S):
        for name, cols in re.findall(r"CONSTRAINT (\w+) (?:PRIMARY KEY|UNIQUE) \(([^)]*)\)", block):
            out[name] = (table, [c.strip() for c in cols.split(",")])
    return out


DDL = dbkit.DDL_PATH.read_text(encoding="utf-8")
SEED, VIOLATIONS = section5(DDL)
KEYS = key_constraints(DDL)
# V17 은 '(org·member 준비 후)' — 조직 하나와 구성원 둘(사용자 1·2)을 더 넣는다
EXTRA_SEED = [
    "INSERT INTO organization VALUES (1,'조직')",
    "INSERT INTO org_member VALUES (1,1,'member')",
    "INSERT INTO org_member VALUES (1,2,'admin')",
]


@pytest.fixture(scope="module")
def applied(db):
    db.apply_ddl()
    return db


@pytest.fixture(scope="module")
def seeded(applied):
    for s in SEED + EXTRA_SEED:
        applied.execute(applied.sql(s))
    applied.commit()
    return applied


def counts(db):
    return (db.count("table"), db.count("view"), db.scalar(db.sql("SELECT COUNT(*) FROM gate_def")))


def test_t01_ddl_applies_without_error(applied):
    assert counts(applied) == (TABLES, VIEWS, GATES)
    if applied.name == "mariadb":  # 공용 DB: 제약 이름까지 모두 이번 접두사여야 남과 겹치지 않는다
        assert applied.unprefixed_constraints() == []


def test_t02_ddl_is_idempotent(applied):
    applied.apply_ddl()
    assert counts(applied) == (TABLES, VIEWS, GATES)


def test_t03_section5_has_twenty_violations():
    assert len(VIOLATIONS) == VIOLATION_COUNT
    assert [v for v, _, _ in VIOLATIONS] == [f"V{i:02d}" for i in range(1, 21)]


@pytest.mark.parametrize("vid,constraint,stmt", VIOLATIONS, ids=[f"{v}-{c}" for v, c, _ in VIOLATIONS])
def test_t03_violation_rejected(seeded, vid, constraint, stmt):
    msg = seeded.try_violation(stmt)
    assert msg is not None, f"{vid} 가 받아들여짐: {stmt}"
    if constraint in KEYS:  # PK·UNIQUE
        table, cols = KEYS[constraint]
        if seeded.name == "sqlite":
            want = "UNIQUE constraint failed: " + ", ".join(f"{table}.{c}" for c in cols)
        else:
            want = "'PRIMARY'" if constraint.startswith("pk_") else constraint
        assert want in msg, f"{vid}: 다른 이유로 거부됨 — {msg}"
    else:  # CHECK — 두 DB 모두 오류에 제약 이름을 낸다
        assert constraint in msg, f"{vid}: 다른 이유로 거부됨 — {msg}"


def test_masked_name_view_concatenates(seeded):
    """'||' 가 OR 로 해석되면 0·1 이 나온다(MariaDB 기본 sql_mode). 새 접속(PIPES_AS_CONCAT 없음)에서 본다."""
    c = seeded.fresh_conn()
    try:
        cur = c.cursor()
        cur.execute(seeded.sql("SELECT user_id, masked_name FROM v_user_masked ORDER BY user_id"))
        rows = [tuple(r) for r in cur.fetchall()]
    finally:
        if c is not seeded.conn:
            c.close()
    assert rows == [(1, "김**"), (2, "박**")]
