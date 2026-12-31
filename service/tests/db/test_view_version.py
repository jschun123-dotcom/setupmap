"""뷰의 판 번호 — 옛 코드는 자기보다 새 뷰를 건드리지 않는다 (결정 117, 이슈 #422)."""
import hashlib

import pytest

import dbkit
from conftest import make_backend
from db import apply as dbapply

# 뷰 파일을 고치면 이 시험이 깨진다. dbapply.VIEW_VERSION 을 하나 올리고 여기에 (번호, 새 지문)을 적는다
PINNED = (1, "df7fbcfc3dc0fa3b")
MARK = "SELECT 'new' AS made_by"


@pytest.fixture
def b(tmp_path):
    made = make_backend(tmp_path)
    try:
        made.apply_all()
        yield made
    finally:
        made.cleanup()


def noted(b):
    return b.rows("SELECT row_no, version_no FROM schema_view_version")


def put_newer_views(b, version):
    """더 새 코드가 만든 뷰를 흉내 낸다: 뷰 하나의 본문을 바꾸고 번호를 올린다."""
    b.run(f"DROP VIEW v_gate_g8_live; CREATE VIEW v_gate_g8_live AS {MARK}; UPDATE schema_view_version SET version_no = {version}")


def view_files(b):
    return [f.format(db=b.name) for f in dbapply.VIEW_FILES]


def test_older_code_leaves_newer_views_alone(b):
    put_newer_views(b, dbapply.VIEW_VERSION + 1)
    for _ in range(2):
        done = b.apply_all()
        assert not set(view_files(b)) & set(done)
        assert "migrations/0041_project_types.sql" in done  # 뷰가 아닌 파일은 그대로 돈다
        assert b.rows("SELECT * FROM v_gate_g8_live") == [("new",)]
        assert noted(b) == [(1, dbapply.VIEW_VERSION + 1)]


@pytest.mark.parametrize("before", ["same", "lower", "none"])
def test_same_or_newer_code_makes_its_own_views(b, before):
    """같은 번호면 몇 번을 돌려도 같다. 번호를 모르는 옛 코드가 덮은 뷰도 다시 제 것이 된다."""
    put_newer_views(b, dbapply.VIEW_VERSION - (before == "lower"))
    if before == "none":
        b.run("DELETE FROM schema_view_version")
    for _ in range(2):
        assert set(view_files(b)) <= set(b.apply_all())
        assert b.rows("SELECT engine_version_id, kind, hold_reason FROM v_gate_g8_live") == [(1, "engine", "no_result")]
        assert noted(b) == [(1, dbapply.VIEW_VERSION)]


def test_number_is_written_only_after_every_view(b, monkeypatch):
    """새 뷰를 만들다 멈추면 앞 번호가 남아, 다음 적용이 처음부터 다시 만든다."""
    monkeypatch.setattr(dbapply, "VIEW_VERSION", dbapply.VIEW_VERSION + 1)

    def broken(sql):
        return b.sql(sql.replace("CREATE OR REPLACE VIEW v_case_tally", "CREATE VIEW no_such.v").replace("CREATE VIEW v_case_tally", "CREATE VIEW no_such.v"))

    with pytest.raises(dbapply.ApplyError, match="0005_views"):
        dbapply.apply(b.conn, b.name, rename=broken)
    assert noted(b) == [(1, dbapply.VIEW_VERSION - 1)]
    b.apply_all()
    assert noted(b) == [(1, dbapply.VIEW_VERSION)]


def test_number_is_still_the_old_one_while_views_are_being_made(b, monkeypatch):
    """SQLite 는 실패하면 통째로 되돌아가 위 시험이 차례를 가리지 못한다. 마지막 뷰 파일이 돌기 시작할 때의 번호를 본다."""
    b.run("UPDATE schema_view_version SET version_no = 0")
    seen, run = {}, dbapply._run_file

    def watched(cur, *args):  # 받은 인자를 그대로 넘긴다. 인자가 늘어도 깨지지 않게
        name = next((a for a in args if a in view_files(b)), None)
        if name:
            cur.execute(b.sql("SELECT version_no FROM schema_view_version"))
            seen[name] = cur.fetchone()[0]
        run(cur, *args)

    monkeypatch.setattr(dbapply, "_run_file", watched)
    b.apply_all()
    assert seen == dict.fromkeys(view_files(b), 0) and noted(b) == [(1, dbapply.VIEW_VERSION)]


def test_changed_view_files_come_with_a_new_number():
    """번호를 올리지 않고 뷰를 고치면 옛 코드가 새 뷰를 같은 판으로 알고 덮는다."""
    folder = dbkit.ROOT / "db"
    body = "\n".join(" ".join(dbkit.strip_comments((folder / f.format(db=kind)).read_text(encoding="utf-8")).split())
                     for f in dbapply.VIEW_FILES for kind in ("mariadb", "sqlite"))
    assert (dbapply.VIEW_VERSION, hashlib.sha256(body.encode()).hexdigest()[:16]) == PINNED
    listed = [f for f in dbapply.FILES if "VIEW" in dbkit.strip_comments((folder / f.format(db="sqlite")).read_text(encoding="utf-8"))]
    assert tuple(listed) == dbapply.VIEW_FILES  # 다른 파일에 뷰를 만들면 번호가 지키지 못한다
