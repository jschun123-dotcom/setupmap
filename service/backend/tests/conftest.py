"""백엔드 시험 공통. FOGMAP_TEST_BACKEND=sqlite(기본) | mariadb(수업 MariaDB, 시험용 접두사 표).

    def test_x(db): ...                        기준 자료만 든 DB. db.tx()·db.read() 로 직접 넣고 본다
    def test_y(demo): ...                      시연 자료까지 든 DB
    def test_z(db, people, call): ...          call(people.user).get("/cases") — 응답을 계약(openapi.yaml)과도 견준다
"""
import os
import shutil
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
for extra in (Path(__file__).parent, Path(__file__).parent / "contract", ROOT / "tests" / "db"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import dbkit  # noqa: E402
from apikit import Caller  # noqa: E402

from fogmap_web.auth.policy import Principal  # noqa: E402
from fogmap_web.db import connection  # noqa: E402
from fogmap_web.modules.m10_setups import fits  # noqa: E402
from fogmap_web.modules.m18_training import rules  # noqa: E402

BACKEND = os.environ.get("FOGMAP_TEST_BACKEND", "sqlite")


class SqliteTemplates:
    """적용은 느려서 한 번만 하고, 시험마다 파일을 복사해 쓴다."""

    def __init__(self, folder: Path):
        self.folder, self.made = folder, {}

    def open(self, target: Path, demo: bool) -> connection.Database:
        if demo not in self.made:
            path = self.folder / f"template-{demo}.sqlite"
            conn = sqlite3.connect(path)
            conn.execute("PRAGMA foreign_keys = ON")
            dbkit.dbapply.apply(conn, "sqlite", demo=demo)
            conn.close()
            self.made[demo] = path
        shutil.copy(self.made[demo], target)
        made = connection.sqlite(str(target))
        connect = made._connect

        def fast():
            conn = connect()
            conn.execute("PRAGMA synchronous = OFF")  # 버릴 파일이라 디스크에 내려쓰기를 기다리지 않는다
            return conn

        made._connect = fast
        return made

    def close(self):
        pass


class MariadbTables:
    """접두사를 붙인 표 한 벌을 만들고, 시험마다 비운 뒤 자료를 다시 넣는다."""

    def __init__(self):
        from dotenv import load_dotenv
        load_dotenv(dbkit.ROOT / ".env", override=False)
        self.backend = dbkit.MariaDBBackend()
        self.backend.apply_all()

    def open(self, _target: Path, demo: bool) -> connection.Database:
        b = self.backend
        tables = [n for (n,) in b.rows("SELECT table_name FROM information_schema.tables WHERE table_schema = "
                                       f"DATABASE() AND table_type = 'BASE TABLE' AND table_name LIKE '{b._like()}'")]
        b.execute("SET SESSION foreign_key_checks = 0")
        for name in tables:
            if not name.endswith("gate_def"):
                b.execute(f"DELETE FROM `{name}`")
        b.execute("SET SESSION foreign_key_checks = 1")
        b.commit()
        b.apply_all(demo=demo)

        def connect():
            conn = b.fresh_conn()
            connection.init_mariadb_session(conn.cursor())
            return conn

        return connection.Database("mariadb", connect, rename=b.sql)

    def close(self):
        self.backend.cleanup()


@pytest.fixture(scope="session")
def _tables(tmp_path_factory):
    made = SqliteTemplates(tmp_path_factory.mktemp("db")) if BACKEND == "sqlite" else MariadbTables()
    yield made
    made.close()


def _use(tables, tmp_path, demo):
    connection.use(tables.open(tmp_path / "fogmap.sqlite", demo))
    yield connection
    connection.use(None)


@pytest.fixture
def db(_tables, tmp_path):
    yield from _use(_tables, tmp_path, demo=False)


@pytest.fixture
def demo(_tables, tmp_path):
    yield from _use(_tables, tmp_path, demo=True)


@pytest.fixture
def people(db):
    """일반 둘(user·other)과 운영자 하나(operator)."""
    with db.tx() as t:
        for user_id, name, role in ((1, "김가온", "user"), (2, "이누리", "user"), (9, "박운영", "operator")):
            t.insert("app_user", user_id=user_id, display_name=name, user_role=role, created_at=db.now())
        t.run("UPDATE id_sequence SET next_val = 10 WHERE seq_name = 'app_user'")
    return SimpleNamespace(user=Principal("session", 1), other=Principal("session", 2),
                           operator=Principal("session", 9, "operator"))


@pytest.fixture(autouse=True)
def _secret(monkeypatch):
    monkeypatch.setenv("FOGMAP_SESSION_SECRET", "test-only")


@pytest.fixture(autouse=True)
def _no_uv(monkeypatch):
    """판이 함께 풀리는지 볼 때 진짜 uv 로 인터넷에 묻지 않게. 시험이 답을 정하려면 fits._ask 를 바꾼다."""
    monkeypatch.setattr(fits, "_ask", lambda packages: None)
    monkeypatch.setattr(fits, "_seen", {})


@pytest.fixture
def call():
    """call(주체) → 그 주체로 부르는 손님. 주체가 None 이면 로그인하지 않은 손님."""
    opened = []

    def make(principal):
        opened.append(Caller(principal))
        return opened[-1]

    yield make
    for one in opened:
        one.close()

# 공개본에 없는 것(평가 자료, 앞 버전의 커밋)을 읽는 시험. 기대값은 고치지 않고 건너뛴다
NEEDS_PRIVATE = {
    "test_project_types.py::test_the_kept_table_is_the_one_that_was_checked",
    "test_project_types.py::test_the_rule_is_the_one_that_was_measured",
    "test_project_types.py::test_the_answered_table_is_what_was_measured",
    "test_project_types.py::test_a_guess_only_advises",
    "test_project_types.py::test_a_person_changes_the_type_and_the_items_stay",
    "test_project_types.py::test_two_types_are_advised_only_where_both_are_rare",
    "test_project_types.py::test_no_word_means_no_guess",
    "test_project_types.py::test_the_picked_type_is_used_for_the_advice_and_turns_nothing_off",
    "test_toolbox_api.py::test_a_record_of_the_new_tool_is_drawn_by_the_engine_that_ships_with_it",
    "test_toolbox_api.py::test_an_old_record_keeps_its_four_places_in_the_newest_engine",
    "test_engine_eval.py::test_practice_tasks_are_whole_and_never_enough",
    "test_engine_eval.py::test_unpack_takes_the_package_of_that_commit",
    "test_engine_recipe.py::test_the_image_as_it_ships_turns_these_on",
    "test_scope_probe.py::test_runs_without_a_server_and_keeps_the_key_out",
    "test_training.py::test_baked_keys_belong_to_the_current_data_and_hold_only_hashes",
}


def pytest_collection_modifyitems(items):
    skip = pytest.mark.skip(reason="공개본에 없는 평가 자료나 앞 버전의 커밋을 읽는 시험")
    for item in items:
        if f"{item.path.name}::{item.name}".split("[")[0] in NEEDS_PRIVATE:
            item.add_marker(skip)


# 시험 문제와 이어진 저장소의 해시(exam_keys.json)는 공개본에 없다. 시험에서만 빈 목록으로 대신하고, 서비스의 코드는 그대로 둔다.
# 실제로 쓰려면 scripts/training_keys.py 로 자기 자료에서 만든다
if not (Path(rules.__file__).parent / "exam_keys.json").exists():
    _EMPTY = rules.Keys({
        "base_version": (ROOT / "judge/DATA_VERSION").read_text(encoding="utf-8").strip(),
        "exam_sha": next(x.split()[1] for x in (ROOT / "judge/gate.yaml").read_text(encoding="utf-8").splitlines() if x.startswith("devset_sha256:")),
        "before": "2024-01", "exam": {"repos": [], "owners": [], "urls": []}, "base": {"repos": [], "purposes": []}})
    rules.keys = lambda: _EMPTY
