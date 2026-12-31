"""구상 입력 화면을 연 시각 표 (I-58, data-model X33)."""
import pytest


@pytest.fixture(scope="module")
def ready(db):
    db.apply_all(demo=True)
    return db


def test_one_row_per_case_and_applies_twice(ready):
    ready.run("INSERT INTO case_timing VALUES (900000003, '2026-12-18 01:00:00')")
    for wrong in (900000003, 123):  # 두 번째 줄, 없는 조사 건
        assert ready.try_violation(f"INSERT INTO case_timing VALUES ({wrong}, '2026-12-18 02:00:00')")
    ready.apply_all(demo=True)
    assert ready.rows("SELECT COUNT(*) FROM case_timing") == [(1,)]


def test_time_to_the_confirmed_scope(ready):
    """SC-001 을 재는 물음이 돈다."""
    ready.run("DELETE FROM case_timing")
    ready.run("INSERT INTO case_timing SELECT case_id, fixed_at FROM scope_plan WHERE scope_id = 900000003")
    assert ready.rows("SELECT COUNT(*) FROM case_timing t JOIN scope_plan s ON s.case_id = t.case_id AND s.version_no = 1 "
                      "WHERE s.fixed_at >= t.form_opened_at") == [(1,)]
