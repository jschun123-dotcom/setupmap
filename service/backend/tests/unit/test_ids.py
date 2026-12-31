"""번호 받기와 트랜잭션 (research R-07, FR-107)."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from fogmap_web.db import DbDown, connection


def test_two_takers_never_share_a_number(db):
    with db.read() as t:
        first = t.scalar("SELECT next_val FROM id_sequence WHERE seq_name = 'gate_event'")

    def take(_):
        with db.tx() as t:
            return [t.next_id("gate_event") for _ in range(3)]

    with ThreadPoolExecutor(8) as pool:
        got = [n for three in pool.map(take, range(16)) for n in three]
    assert sorted(got) == list(range(first, first + 48))


def test_unknown_sequence_is_an_error(db):
    with pytest.raises(LookupError), db.tx() as t:
        t.next_id("nope")


def test_number_returns_when_the_work_is_undone(db):
    with pytest.raises(RuntimeError), db.tx() as t:
        taken = t.next_id("gate_event")
        raise RuntimeError
    with db.tx() as t:
        assert t.next_id("gate_event") == taken


def test_pipes_join_text_and_times_are_utc(db, people):
    with db.read() as t:
        assert t.scalar("SELECT 'a' || 'b' AS x") == "ab"
        assert t.scalar("SELECT masked_name FROM v_user_masked WHERE user_id = 1") == "김**"
        made = t.scalar("SELECT created_at FROM app_user WHERE user_id = 1")
        latest = connection.utc(t.scalar("SELECT MAX(created_at) FROM app_user WHERE user_id = 1"))
        assert t.scalar("SELECT COUNT(*) FROM app_user WHERE display_name LIKE '김%%'") == 1
    assert made.utcoffset().total_seconds() == 0 and made == latest
    assert abs((db.now() - made).total_seconds()) < 60


def test_no_address_means_down_not_a_crash(monkeypatch):
    for name in ("FOGMAP_DB_HOST", "FOGMAP_DB_SQLITE"):
        monkeypatch.delenv(name, raising=False)
    connection.use(None)
    with pytest.raises(DbDown), connection.read():
        pass


def test_connection_error_hides_the_address():
    def refuse():
        raise OSError("can't connect to secret-host as secret-user")

    with pytest.raises(DbDown) as e, connection.Database("mariadb", refuse).session(True):
        pass
    assert "secret" not in str(e.value) and e.value.__cause__ is None
