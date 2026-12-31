"""T019·T020·T021 — 기준 자료, 시연 자료, 적용 도구."""
import os
import shutil
import subprocess
import threading

import pytest

import dbkit
from conftest import make_backend
from db import apply as dbapply

ENGINE_LABEL = "sd@eeb1672f180df6ffea507424cf3d8ed439e74be2"  # tasks.md I-07
SLOTS = ["진행 방법론·표준", "알고리즘·모델·연구 방법", "다른 분야의 같은 원리·비AI 해결책", "데이터", "라이브러리",
         "사전학습 모델", "스킬·MCP", "인프라", "평가지표·기준선", "비슷한 서비스·선례", "라이선스·비용·보안",
         "꼭 알아야 할 개념"]
NEW_SLOTS = [("아키텍처", 1), ("일하는 방식", 1), ("표준과 파일 형식", 1),
             ("도는 바탕", 8), ("바깥 서비스", 8), ("설정과 비밀값의 이름", 8), ("남겨 둘 곳", 8),
             ("붙는 프로그램", 8), ("끼워 넣는 법", 8), ("주고받는 방식", 8), ("명령과 선택지", 8)]  # 13~15번 (결정 096), 16~19번 (결정 132), 20~23번 (결정 138). 위가 비면 옛 판이 저도 모르게 쓴다
MESSAGES = {  # data-model §3-1
    ("G1", "S1", "default"): "범위안을 확인해야 조사를 시작합니다",
    ("G1", "S4", "default"): "바뀐 범위안을 확인해야 추가 조사를 시작합니다",
    ("G6", "S5", "resource"): "지금은 체험 실행을 띄울 수 없습니다 - 자원 부족",
    ("G6", "S5", "unset"): "지금은 체험 실행을 띄울 수 없습니다 - 제한값 자료 없음",
    ("G9", "S0", "not_deployed"): "관문을 통과하지 못해 배포하지 않았습니다 - 현행 판 유지",
    ("G9", "S0", "rolled_back"): "배포 뒤 문제로 이전 판으로 되돌렸습니다",
}
SETTINGS = {  # data-model §3-2
    "trial.max_concurrent": None, "trial.expire_seconds": None, "trial.cpu": None, "trial.memory": None,
    "crawl.min_interval_ms": "3000", "scope.skip_confidence": None, "shelf.sample_size": None,
    "gate.engine.min_gain": None, "gate.engine.missed_ask_max": None, "agent.rate_limit": None,
    "agent.scope_wait_seconds": None, "llm.case_token_max": None,
    "judge.watch_window_s": "300", "judge.min_calls": "20", "judge.error_rate_max": "0.05",
    "ops.promote_wait_minutes": "10",
    "guest.login_id": None, "guest.password": None, "guest.max_running": "1", "guest.per_day": "10",
    "device.per_day": "200", "device.per_address": "50", "device.calls_each": "100", "device.calls_all": "2000",
}
MIGRATIONS = ["migrations/0002_spec_additions.sql", "migrations/0044_view_version.sql", "migrations/0002_views.{db}.sql", "seed/0003_seed.sql",
              "migrations/0005_rest_tables.sql", "migrations/0042_understanding.sql", "migrations/0005_views.{db}.sql",
              "migrations/0008_llm_usage.sql", "migrations/0007_case_timing.sql", "migrations/0010_known_first.sql",
              "migrations/0012_setup_example.sql", "migrations/0013_method_compare.sql",
              "migrations/0014_shared_map.sql", "migrations/0015_promote_wait.sql",
              "migrations/0020_concept_levels.sql", "migrations/0021_item_needs.sql",
              "migrations/0022_case_example.sql", "migrations/0030_evidence.sql",
              "migrations/0031_guest.sql", "migrations/0033_project_tools.sql",
              "migrations/0034_paper_search.sql", "migrations/0035_name_gloss.sql",
              "migrations/0036_case_level.sql", "migrations/0037_method_stages.sql",
              "migrations/0039_chosen_reason.sql",
              "migrations/0040_slot_sets.sql", "migrations/0041_project_types.sql",
              "migrations/0043_compared_slot.sql", "migrations/0045_infra_slots.sql",
              "migrations/0046_more_project_types.sql", "migrations/0047_kind_slots.sql", "migrations/0048_training_data.sql", "migrations/0049_training_run.sql",
              "migrations/0050_device_token.sql", "migrations/0051_judge_drift.sql", "migrations/0052_training_table.sql", "migrations/0053_training_augmented.sql",
              "migrations/0054_training_table_tools.sql", "migrations/0055_rollback_target.sql", "migrations/0056_roll_record.sql", "migrations/0057_service_state.sql", "migrations/0058_watch_alarm.sql", "migrations/0059_project_type_names.sql"]
DEMO = "seed/0004_demo.sql"


@pytest.fixture
def fresh(tmp_path):
    """시험마다 빈 DB."""
    b = make_backend(tmp_path)
    try:
        yield b
    finally:
        b.cleanup()


def next_id(b, name: str) -> int:
    """앱이 번호를 받는 방식(research R-07): 읽고 하나 올린다."""
    n = b.rows(f"SELECT next_val FROM id_sequence WHERE seq_name = '{name}'")[0][0]
    b.run(f"UPDATE id_sequence SET next_val = next_val + 1 WHERE seq_name = '{name}'")
    return n


# --- 기준 자료 ------------------------------------------------------------
@pytest.fixture(scope="module")
def seeded(db):
    first = db.apply_all()
    second = db.apply_all()
    db.files = (first, second)
    return db


def test_file_order_and_base_ddl_only_once(seeded):
    rest = [f.format(db=seeded.name) for f in MIGRATIONS]
    assert seeded.files == (["fogmap_ddl.sql", *rest], rest)


def test_seed_after_two_runs(seeded):
    assert seeded.rows("SELECT c.kind, e.version_label, e.status FROM champion c "
                       "JOIN engine_version e ON e.engine_version_id = c.engine_version_id") == [
        ("engine", ENGINE_LABEL, "promoted")]
    assert seeded.rows("SELECT slot_name, parent_slot_id FROM taxonomy_slot ORDER BY slot_id") == [(s, None) for s in SLOTS] + NEW_SLOTS
    assert {(g, s, v): m for g, s, v, m in seeded.rows("SELECT gate_id, screen, variant, message FROM gate_message")} == MESSAGES
    assert dict(seeded.rows("SELECT setting_key, setting_value FROM service_setting")) == SETTINGS


def test_slot_sets_after_two_runs(seeded):
    """묶음 1은 처음의 열둘 그대로, 묶음 2는 나눈 1번을 빼고 새 셋을 더한 열넷, 묶음 3은 인프라 뒤에 넷을 더한 열여덟."""
    sets = {n: [s for (s,) in seeded.rows(f"SELECT slot_id FROM slot_set WHERE set_no = {n} ORDER BY show_no")] for n in (1, 2, 3)}
    assert sets == {1: list(range(1, 13)), 2: [14, *range(2, 13), 13, 15], 3: [14, *range(2, 9), 16, 17, 18, 19, *range(9, 14), 15]}
    assert seeded.rows("SELECT MAX(set_no) FROM slot_set") == [(3,)] and seeded.rows("SELECT COUNT(*) FROM case_slot_set") == [(0,)]


def test_four_more_types_are_added_to_a_db_that_had_six(fresh):
    """이슈 #549. 여섯이던 DB 에 넷의 줄만 더한다. 있던 여섯의 줄과 정해 둔 값은 그대로다."""
    fresh.apply_all()
    new = "('cli', 'plugin', 'server', 'notebook')"
    fresh.run(f"DELETE FROM slot_type_fit WHERE type_key IN {new}")
    fresh.run("DELETE FROM slot_for_type")
    fresh.run(f"DELETE FROM project_type WHERE type_key IN {new}")
    fresh.run("UPDATE slot_type_fit SET fit = 'rare', seen = 1, total = 18 WHERE slot_id = 6 AND type_key = 'web'")
    old = [fresh.rows(f"SELECT * FROM {t} ORDER BY 1, 2") for t in ("project_type", "slot_type_fit")]
    for _ in range(2):
        fresh.apply_all()
    now = [fresh.rows(f"SELECT * FROM {t} ORDER BY 1, 2") for t in ("project_type", "slot_type_fit")]
    slots = fresh.rows("SELECT COUNT(*) FROM taxonomy_slot WHERE slot_id >= 2")[0][0]
    assert len(old[0]) == 6 and all(set(was) < set(is_) for was, is_ in zip(old, now))
    assert len(now[0]) == 10 and len(now[1]) == slots * 10


def test_every_integer_key_has_a_sequence_row(seeded):
    """표 정의에서 '혼자 쓰이는 정수 번호이고 다른 표를 가리키지 않는 PK' 를 뽑아 견준다."""
    import re
    want = set()
    for f in ["fogmap_ddl.sql", "migrations/0002_spec_additions.sql", "migrations/0005_rest_tables.sql", "migrations/0014_shared_map.sql", "migrations/0031_guest.sql", "migrations/0048_training_data.sql", "migrations/0049_training_run.sql", "migrations/0050_device_token.sql", "migrations/0051_judge_drift.sql", "migrations/0052_training_table.sql", "migrations/0055_rollback_target.sql", "migrations/0056_roll_record.sql", "migrations/0058_watch_alarm.sql"]:
        body = dbkit.strip_comments((dbkit.ROOT / "db" / f).read_text(encoding="utf-8"))
        for table, block in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);", body, re.S):
            pk = re.search(r"PRIMARY KEY \((\w+)\)", block)
            if (pk and re.search(rf"^\s*{pk[1]}\s+INTEGER", block, re.M)
                    and f"FOREIGN KEY ({pk[1]})" not in block):
                want.add(table)
    got = dict(seeded.rows("SELECT seq_name, next_val FROM id_sequence"))
    assert set(got) == want
    assert len(want) > 32  # 뽑는 식이 깨져 둘 다 비는 일이 없게
    assert got["taxonomy_slot"] == 24 and got["engine_version"] == 2 and got["research_case"] == 1


def test_no_demo_without_flag(seeded):
    for t in ("app_user", "research_case", "file_blob", "approval_request"):
        assert seeded.rows(f"SELECT COUNT(*) FROM {t}") == [(0,)]


def test_reapply_keeps_existing_data_and_issues_new_ids(fresh):
    fresh.apply_all()
    now = "'2026-12-22 00:00:00'"
    uid, cid = next_id(fresh, "app_user"), next_id(fresh, "research_case")
    evid = next_id(fresh, "engine_version")
    fresh.run(f"INSERT INTO app_user VALUES ({uid}, '가', 'operator', {now});"
              f"INSERT INTO engine_version VALUES ({evid}, 'engine', 'sd@new', 'promoted', FALSE, 1, {now});"
              f"UPDATE champion SET engine_version_id = {evid} WHERE kind = 'engine';"
              f"INSERT INTO research_case VALUES ({cid}, 'web', {uid}, NULL, NULL, '내 구상', 'scope_pending', FALSE, {evid}, {now});"
              "UPDATE service_setting SET setting_value = '7' WHERE setting_key = 'judge.min_calls';"
              "UPDATE service_setting SET setting_value = '2' WHERE setting_key = 'trial.max_concurrent';"
              "UPDATE service_setting SET setting_value = NULL WHERE setting_key = 'crawl.min_interval_ms'")
    fresh.apply_all(demo=True)
    fresh.apply_all(demo=True)
    assert fresh.rows(f"SELECT idea_text FROM research_case WHERE case_id = {cid}") == [("내 구상",)]
    assert fresh.rows("SELECT engine_version_id FROM champion WHERE kind = 'engine'") == [(evid,)]
    settings = dict(fresh.rows("SELECT setting_key, setting_value FROM service_setting"))
    assert settings["judge.min_calls"] == "7" and settings["trial.max_concurrent"] == "2"
    assert settings["crawl.min_interval_ms"] is None  # 처음 값 3000 은 새 DB 에만
    assert next_id(fresh, "research_case") == cid + 1  # 시연 자료가 들어와도 번호는 이어진다
    assert next_id(fresh, "engine_version") == evid + 1


def test_first_apply_on_db_that_already_has_versions(fresh):
    """기준 DDL 만 있고 자료가 든 DB: 번호 1 이 다른 판이어도 부딪히지 않는다."""
    now = "'2026-12-01 00:00:00'"
    fresh.apply_ddl()
    fresh.run(f"INSERT INTO engine_version VALUES (1, 'engine', 'sd@old', 'promoted', FALSE, NULL, {now});"
              f"INSERT INTO engine_version VALUES (7, 'judge_model', 'j', 'scored', FALSE, NULL, {now});"
              f"INSERT INTO champion VALUES ('engine', 1, {now})")
    fresh.apply_all()
    fresh.apply_all()
    versions = "SELECT engine_version_id, version_label FROM engine_version ORDER BY engine_version_id"
    assert fresh.rows(versions) == [(1, "sd@old"), (7, "j"), (8, ENGINE_LABEL)]
    assert fresh.rows("SELECT kind, engine_version_id FROM champion") == [("engine", 1)]  # 쓰던 현행 판은 그대로
    assert next_id(fresh, "engine_version") == 9


def test_new_baseline_does_not_take_a_number_twice(fresh):
    """번호 줄이 이미 있는 DB 에 기준 판이 새로 들어와도(커밋이 바뀐 배포) 앱이 같은 번호를 받지 않는다."""
    fresh.apply_all()
    fresh.run(f"UPDATE engine_version SET version_label = 'sd@before' WHERE version_label = '{ENGINE_LABEL}'")
    fresh.apply_all()
    used = {i for (i,) in fresh.rows("SELECT engine_version_id FROM engine_version")}
    assert len(used) == 2 and next_id(fresh, "engine_version") not in used


def test_missing_sequence_row_starts_after_existing_ids(fresh):
    """표에 줄이 먼저 있고 번호 줄이 없으면 가장 큰 번호 다음부터. 시연 번호는 세지 않는다."""
    fresh.apply_all(demo=True)
    fresh.run("INSERT INTO app_user VALUES (41, '가', 'user', '2026-12-22 00:00:00');"
              "DELETE FROM id_sequence WHERE seq_name = 'app_user'")
    fresh.apply_all(demo=True)
    assert next_id(fresh, "app_user") == 42


# --- 시연 자료 ------------------------------------------------------------
@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    b = make_backend(tmp_path_factory.mktemp("demo"))
    try:
        b.files = (b.apply_all(demo=True), b.apply_all(demo=True))
        yield b
    finally:
        b.cleanup()


SHELF = "FROM v_candidate_state WHERE case_id = 900000003"
# 화면마다 가장 적은 건수 (tasks.md I-07 "시연 자료의 가장 적은 건수")
MINIMUM = [
    ("HOME 조사 건", "SELECT COUNT(*) FROM research_case", 6),
    ("HOME 상태 종류", "SELECT COUNT(DISTINCT status) FROM research_case", 8),
    ("S1 고정된 범위안", "SELECT COUNT(*) FROM scope_plan WHERE status = 'fixed'", 1),
    ("S1 초안 범위안", "SELECT COUNT(*) FROM scope_plan WHERE status = 'draft'", 1),
    ("S1 초안의 여섯 칸", "SELECT COUNT(DISTINCT flow_stage) FROM scope_item WHERE scope_id = 900000001 AND revision_no = 2", 6),
    ("S1 되묻기", "SELECT COUNT(*) FROM clarify_question", 2),
    ("S2 한 서가의 고름", f"SELECT COUNT(*) {SHELF} AND decision = 'select'", 3),
    ("S2 한 서가의 탈락", f"SELECT COUNT(*) {SHELF} AND decision = 'not_select'", 3),
    ("S2 한 서가의 엇갈림", f"SELECT COUNT(*) {SHELF} AND disagree = TRUE", 1),
    ("S2 한 서가의 근거 없음", f"SELECT COUNT(*) {SHELF} AND chip_state = 'broken'", 1),
    ("S2 못 본 곳", "SELECT COUNT(*) FROM v_unseen_place WHERE case_id = 900000003", 3),
    ("S2 숫자 증명", "SELECT COUNT(*) FROM bundle_proof WHERE est_status = 'estimated'", 1),
    ("S5 셋업 판", "SELECT COUNT(*) FROM setup_version WHERE case_id = 900000005", 2),
    ("S5 검사 불통과 부품", "SELECT COUNT(*) FROM v_gate_g5_live WHERE scan_state = 'failed'", 1),
    ("S0 판정 모델 판", "SELECT COUNT(*) FROM engine_version WHERE kind = 'judge_model'", 3),
    ("S0 승인 대기", "SELECT COUNT(*) FROM approval_request WHERE status = 'pending'", 2),
    ("S0 알림", "SELECT COUNT(*) FROM ops_notification", 1),
]


@pytest.mark.parametrize("name,sql,least", MINIMUM, ids=[m[0] for m in MINIMUM])
def test_demo_fills_each_screen(demo, name, sql, least):
    got = demo.rows(sql)[0][0]
    assert got >= least, f"{name}: {got}건 (적어도 {least}건)"


def test_demo_runs_once(demo):
    assert DEMO in demo.files[0] and DEMO not in demo.files[1]


def test_demo_dashboard_numbers(demo):
    """0004_demo.sql 머리말에 손으로 센 값과 같다. I-10·I-29 시험이 이 값을 쓴다."""
    mine = "research_case rc WHERE rc.owner_user_id = 900000001"
    q = {
        "진행 중 조사": f"SELECT COUNT(*) FROM {mine} AND rc.status IN ('researching','extra_researching')",
        "범위안 확인 대기": f"SELECT COUNT(*) FROM v_gate_g1_live g JOIN {mine} AND rc.case_id = g.case_id AND g.is_open = FALSE",
        "못 본 곳": f"SELECT COUNT(*) FROM v_unseen_place u JOIN {mine} AND rc.case_id = u.case_id",
        "근거 없음": "SELECT COUNT(*) FROM v_gate_g2_live g JOIN selection s ON s.selection_id = g.selection_id "
                 f"JOIN {mine} AND rc.case_id = s.case_id AND s.status = 'draft'",
        "검사 불통과": "SELECT COUNT(*) FROM v_gate_g5_live g JOIN setup_version s ON s.setup_id = g.setup_id "
                  f"JOIN {mine} AND rc.case_id = s.case_id",
    }
    assert {k: demo.rows(v)[0][0] for k, v in q.items()} == {
        "진행 중 조사": 2, "범위안 확인 대기": 3, "못 본 곳": 5, "근거 없음": 1, "검사 불통과": 1}


def test_demo_proof_numbers_match_events(demo):
    """저장한 세 숫자와 두 경로의 수가 사건 기록을 다시 센 것과 같다(research R-17)."""
    checked = 0
    for bundle, case_id, seen, overlap, outside, a, b, m in demo.rows(
            "SELECT rb.bundle_id, rb.case_id, seen_count, overlap_count, outside_count, n_route_a, n_route_b, common_found "
            "FROM research_bundle rb JOIN bundle_proof bp ON bp.bundle_id = rb.bundle_id"):
        def keys(kind):
            return {k for (k,) in demo.rows(
                "SELECT c.item_key FROM candidate c JOIN research_event e ON e.candidate_id = c.candidate_id "
                f"WHERE c.case_id = {case_id} AND e.event_kind = '{kind}' "
                # 묶음 판을 만든 뒤의 일은 그 판의 수에 들지 않는다
                f"AND e.occurred_at <= (SELECT b.created_at FROM research_bundle b WHERE b.bundle_id = {bundle})")}
        opened, collected = keys("open"), keys("collect")
        listed = {k for (k,) in demo.rows(f"SELECT item_key FROM other_tool_result WHERE case_id = {case_id}")}
        assert (seen, overlap, outside) == (len(opened), len(opened & listed), len(opened - listed)), bundle
        assert (a, b, m) == (len(collected), len(listed), len(collected & listed)), bundle
        checked += 1
    assert checked == 8
    # 식은 R-17, 손 계산은 0004_demo.sql 의 주석
    assert demo.rows("SELECT case_id, est_missing, est_low, est_high FROM research_bundle "
                     "WHERE est_missing IS NOT NULL ORDER BY case_id") == [(900000003, 2, 0, 5), (900000005, 1, 0, 3)]


def test_demo_file_refs_are_content_hashes(demo):
    import hashlib
    blobs = dict(demo.rows("SELECT ref, body FROM file_blob"))
    assert all(hashlib.sha256(body.encode()).hexdigest() == ref for ref, body in blobs.items())
    used = {r for (r,) in demo.rows("SELECT compose_ref FROM setup_version WHERE status = 'fixed' "
                                    "UNION SELECT blueprint_ref FROM setup_version WHERE status = 'fixed' "
                                    "UNION SELECT sbom_ref FROM scan_result WHERE passed = TRUE")}
    assert len(used) == 6 and used <= set(blobs)  # 1판의 파일 둘과 검사 기록 하나, 2판의 통과한 부품 셋의 받기 기록(0038)


def test_demo_judge_versions_match_the_gate(demo):
    """탈락·승인 대기는 보류 목록에 없고 보류로 적은 판만 나온다."""
    assert demo.rows("SELECT engine_version_id, hold_reason FROM v_gate_g8_live WHERE kind = 'judge_model'") == [
        (900000002, "not_measured")]


def test_demo_stays_out_of_the_way(demo):
    """진짜 첫 배포는 현행 판이 없어야 시작하고, 저장소에 적힌 값으로 로그인되면 안 된다."""
    assert demo.rows("SELECT kind FROM champion") == [("engine",)]
    assert demo.rows("SELECT COUNT(*) FROM app_credential") == [(0,)]
    assert demo.rows("SELECT COUNT(*) FROM agent_token") == [(0,)]
    assert demo.rows("SELECT COUNT(*) FROM research_case WHERE case_id < 900000000 OR idea_text LIKE '%시연%'") == [(0,)]


NAMES = ["달 새 충돌구 탐지 서비스", "외계 행성 후보 선별 도구", "위성 고장 징후 조기 경보 서비스", "태양 폭발 예보 대시보드", "우주 쓰레기 충돌 위험 알림 서비스",
         "화성 표면 지형 분류 서비스", "별자리 사진 인식 서비스", "소행성 접근 알림 서비스", "관측 원본 자료 이전 도구"]  # 결정 076
SPACE = "seed/0032_space_examples.sql"
MINE = "case_id BETWEEN 900000001 AND 900000009"
# 예시 아홉의 글과 링크가 든 표. 새 DB 와 옛 DB 를 견준다
TEXTS = {t: f"SELECT * FROM {t} WHERE {where} ORDER BY 1, 2, 3" for t, where in {
    "research_case": MINE, "case_input": MINE, "clarify_question": MINE, "candidate": MINE, "research_event": MINE, "other_tool_result": MINE, "setup_version": MINE,
    "scope_item": "scope_id < 900000100", "scope_slot": "scope_id < 900000100", "scan_result": "scan_id < 900000100", "judgement": "candidate_id < 900000100",
    "concept_paragraph": "concept_id > 0", "quiz": "quiz_id > 0", "method_template_cell": "template_id > 0", "file_blob": "ref = ref"}.items()}


def test_examples_are_space_projects_with_real_places(demo):
    assert [t for (t,) in demo.rows(f"SELECT idea_text FROM research_case WHERE {MINE} ORDER BY case_id")] == NAMES
    links = [u for (u,) in demo.rows("SELECT link_url FROM scope_item WHERE scope_id < 900000100 AND link_url <> ''")]
    links += [u for (u,) in demo.rows(f"SELECT page_url FROM research_event WHERE {MINE} AND page_url IS NOT NULL")]
    assert len(links) > 40 and all(u.startswith("https://") and "example" not in u for u in links)
    assert demo.rows(f"SELECT COUNT(*) FROM candidate WHERE {MINE} AND item_key LIKE 'demo-%'") == [(0,)]


def test_real_tools_carry_no_made_up_scores(demo):
    assert demo.rows("SELECT COUNT(*) FROM judgement WHERE candidate_id < 900000100 AND confidence IS NOT NULL") == [(0,)]
    assert demo.rows("SELECT COUNT(*) FROM scan_result WHERE setup_id < 900000100 AND (maint_score IS NOT NULL OR vuln_found = TRUE)") == [(0,)]
    assert demo.rows("SELECT COUNT(*) FROM part_score WHERE setup_id < 900000100") == [(0,)]
    [(why,)] = demo.rows("SELECT fail_reason FROM scan_result WHERE setup_id < 900000100 AND passed = FALSE")
    assert "실제로 검사한 결과가 아님" in why


@pytest.fixture
def before_space(fresh, monkeypatch):
    """옛 예시가 이미 들어 있는 DB. 지금 서비스의 DB 와 같은 상태다."""
    whole = dbapply.DEMO_FILES
    monkeypatch.setattr(dbapply, "DEMO_FILES", [d for d in whole if d[0] != SPACE])
    fresh.apply_all(demo=True)
    monkeypatch.setattr(dbapply, "DEMO_FILES", whole)
    assert "텃밭" in fresh.rows("SELECT idea_text FROM research_case WHERE case_id = 900000001")[0][0]
    return fresh


def test_a_db_with_old_examples_ends_up_the_same_as_a_new_one(before_space, demo):
    assert SPACE in before_space.apply_all(demo=True)
    for table, sql in TEXTS.items():
        old, new = before_space.rows(sql), demo.rows(sql)
        if table == "file_blob":  # 옛 파일은 지우지 않는다. 새 DB 에도 0004 가 넣은 것이 남는다
            old, new = sorted(r[0] for r in old), sorted(r[0] for r in new)
        assert old == new, table
    assert SPACE not in before_space.apply_all(demo=True)


def test_what_people_made_or_edited_stays(before_space):
    """사람이 만든 조사는 글이 옛 예시와 똑같아도 그대로다. 예시도 사람이 고친 줄은 그대로다."""
    engine = "(SELECT engine_version_id FROM champion WHERE kind = 'engine')"
    b = before_space
    b.run("INSERT INTO research_case (case_id, channel, owner_user_id, idea_text, status, irreversible, engine_version_id, created_at) VALUES "
          f"(1, 'web', 900000001, '산책길 소음을 지도에 색으로 보이기', 'scope_pending', FALSE, {engine}, '2026-12-22 01:00:00')")
    b.run("INSERT INTO case_input (case_id, field, value, source) VALUES (1, 'want', '산책길 소음을 지도에 색으로 보이기', 'human')")
    b.run("UPDATE research_case SET idea_text = '사람이 고친 이름' WHERE case_id = 900000002")
    b.run("UPDATE candidate SET cand_name = '사람이 고친 후보' WHERE candidate_id = 900000041")
    mine = [b.rows(f"SELECT * FROM {t} WHERE case_id < 900000000") for t in ("research_case", "case_input")]
    b.apply_all(demo=True)
    assert [b.rows(f"SELECT * FROM {t} WHERE case_id < 900000000") for t in ("research_case", "case_input")] == mine
    assert b.rows("SELECT idea_text FROM research_case WHERE case_id IN (900000002, 900000004) ORDER BY case_id") == [("사람이 고친 이름",), (NAMES[3],)]
    assert b.rows("SELECT cand_name FROM candidate WHERE candidate_id = 900000041") == [("사람이 고친 후보",)]


# --- 적용 도구 ------------------------------------------------------------
def test_two_appliers_at_once(tmp_path):
    """두 파드가 함께 시작해도 둘 다 성공하고, 시연 자료는 한 번만 들어간다."""
    a = make_backend(tmp_path)
    results, errors = [], []

    def work():
        try:
            if a.name == "sqlite":
                conn = dbapply.connect_sqlite(str(tmp_path / "fogmap.sqlite"))
            else:
                conn = a.fresh_conn(for_ddl=True)
            try:
                results.append(dbapply.apply(conn, a.name, demo=True, rename=a.sql))
            finally:
                conn.close()
        except Exception as e:
            errors.append(e)

    try:
        threads = [threading.Thread(target=work, daemon=True) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(dbkit.SOCKET_TIMEOUT + 30)
        assert not any(t.is_alive() for t in threads), "적용이 시간 안에 끝나지 않음"
        assert errors == []
        assert sorted("fogmap_ddl.sql" in r for r in results) == [False, True]
        assert sorted(DEMO in r for r in results) == [False, True]
        assert a.rows("SELECT COUNT(*) FROM champion") == [(1,)]
    finally:
        a.cleanup()


def test_the_slot_of_a_compared_item_is_added_once_and_left_empty(fresh, monkeypatch):
    """0043 이 없던 DB 의 목록은 그대로 남고 새 칸은 비어 있다. 두 번 적용해도 같고, 칸을 모르는 옛 판의 넣기도 된다."""
    whole = dbapply.FILES
    monkeypatch.setattr(dbapply, "FILES", [f for f in whole if "0043" not in f])
    fresh.apply_all(demo=True)
    before = fresh.rows("SELECT * FROM other_tool_result ORDER BY otr_id")
    monkeypatch.setattr(dbapply, "FILES", whole)
    for _ in range(2):
        fresh.apply_all(demo=True)
        assert before and fresh.rows("SELECT * FROM other_tool_result ORDER BY otr_id") == [(*r, None) for r in before]
    if fresh.name == "mariadb":  # 바깥 열쇠도 하나뿐
        assert fresh.rows("SELECT COUNT(*) FROM information_schema.key_column_usage WHERE table_schema = DATABASE() "
                          f"AND table_name = '{fresh.prefix}other_tool_result' AND column_name = 'slot_id' AND referenced_table_name IS NOT NULL") == [(1,)]
    old = "INSERT INTO other_tool_result (otr_id, case_id, tool_alias, run_no, item_key) VALUES (1, 900000003, '옛 판', 1, 'a')"
    assert fresh.try_violation(old) is None
    assert fresh.try_violation(old.replace("item_key)", "item_key, slot_id)").replace("'a')", "'a', 99)")) is not None


def test_failed_file_leaves_no_partial_data(fresh):
    """자료 파일이 가운데에서 실패하면 그 파일의 앞 줄도 남지 않고, 고친 뒤 다시 돌리면 들어간다."""
    fresh.apply_all()

    def broken(sql):
        return fresh.sql(sql.replace("INSERT INTO ops_notification", "INSERT INTO no_such_table"))

    with pytest.raises(dbapply.ApplyError, match="0004_demo.sql"):
        dbapply.apply(fresh.conn, fresh.name, demo=True, rename=broken)
    assert fresh.rows("SELECT COUNT(*) FROM app_user") == [(0,)]
    assert DEMO in fresh.apply_all(demo=True)


class FakeMariaDB:
    """돌린 문장을 적고, 정한 문장에서 오류를 내는 가짜 접속."""

    def __init__(self, log, name="", fail_on=None, error=None):
        self.log, self.name, self.fail_on, self.error = log, name, fail_on, error

    def cursor(self):
        return self

    def execute(self, sql):
        self.log.append(self.name + sql)
        self.sql = sql
        if self.fail_on and sql.startswith(self.fail_on):
            raise self.error

    def fetchone(self):
        return (1,)

    def fetchall(self):
        return [("t228x_champion", "BASE TABLE"), ("t228x_v_gate_g8", "VIEW")]

    def commit(self):
        self.log.append(self.name + "commit")

    def rollback(self):
        self.log.append(self.name + "rollback")

    def close(self):
        self.log.append(self.name + "close")


def test_lock_wait_is_short_and_failure_says_why():
    """옛 파드가 뷰를 읽은 채 거래를 열어 두면 기다리다 까닭을 적고 실패하고, 적용 잠금도 놓는다."""
    import pymysql
    log = []
    conn = FakeMariaDB(log, fail_on="CREATE OR REPLACE VIEW",
                       error=pymysql.err.OperationalError(1205, "Lock wait timeout exceeded; try restarting transaction"))
    dbapply.init_mariadb_session(conn.cursor())
    assert {"SET SESSION lock_wait_timeout = 10", "SET SESSION innodb_lock_wait_timeout = 10"} <= set(log)
    with pytest.raises(dbapply.ApplyError) as e:
        dbapply.apply(conn, "mariadb")
    for word in ("0002_views.mariadb.sql", "10초", "거래를 닫지 않고", "PROCESSLIST"):
        assert word in str(e.value)
    assert log[-2] == "rollback" and "RELEASE_LOCK" in log[-1]


def test_cleanup_closes_own_connection_before_drop():
    """제 접속의 거래가 남은 채 DROP 하면 스스로를 기다려 멈춘다(12-22 팀 DB)."""
    log = []
    b = object.__new__(dbkit.MariaDBBackend)
    b.prefix, b.conn = "t228x_", FakeMariaDB(log, "own:")
    b.fresh_conn = lambda: FakeMariaDB(log, "new:")
    assert b.cleanup() == (2, 1)
    drops = [i for i, s in enumerate(log) if "DROP" in s]
    assert len(drops) == 2 and log.index("own:close") < drops[0] and log[-1] == "new:close"


def test_open_read_blocks_apply_only_briefly(fresh, monkeypatch):
    """진짜 MariaDB 에서: 다른 접속이 뷰를 읽고 거래를 열어 두면 적용은 짧게 기다리고 실패, 닫으면 된다."""
    if fresh.name != "mariadb":
        pytest.skip("MariaDB 에서만")
    fresh.apply_all()
    fresh.rows("SELECT COUNT(*) FROM champion")
    assert fresh.conn.server_status & 1 == 0  # SERVER_STATUS_IN_TRANS: 읽은 뒤 거래가 남지 않음
    monkeypatch.setattr(dbapply, "TABLE_LOCK_WAIT_SECONDS", 2)
    dbapply.limit_lock_wait(fresh.conn.cursor())
    other = fresh.fresh_conn()
    try:
        other.cursor().execute(fresh.sql("SELECT COUNT(*) FROM v_gate_g1_live"))
        with pytest.raises(dbapply.ApplyError, match="거래를 닫지 않고"):
            fresh.apply_all()
    finally:
        other.close()
    fresh.apply_all()


def test_database_name_check():
    class Cursor:
        def __init__(self, name):
            self.name = name

        def execute(self, sql):
            assert sql == "SELECT DATABASE()"

        def fetchone(self):
            return (self.name,)

    dbapply.check_database_name(Cursor("abc43demo"), "ABC43demo")
    for wrong in ("other", None):
        with pytest.raises(dbapply.ApplyError) as e:
            dbapply.check_database_name(Cursor(wrong), "ABC43demo")
        assert "ABC43demo" not in str(e.value)


def test_connected_database_is_the_configured_one(db):
    if db.name != "mariadb":
        pytest.skip("MariaDB 에서만")
    dbapply.check_database_name(db.conn.cursor(), os.environ["FOGMAP_DB_NAME"])


def run_script(*args, **env):
    base = {k: v for k, v in os.environ.items() if not k.startswith("FOGMAP_")}
    return subprocess.run([shutil.which("bash"), str(dbkit.ROOT / "scripts" / "db_apply.sh"), *args],
                          env={**base, **env}, capture_output=True, text=True, timeout=120)


def test_script_applies_twice_and_honours_demo_flag(tmp_path):
    path = str(tmp_path / "s.sqlite")
    assert "fogmap_ddl.sql" in run_script("sqlite", path).stdout
    r = run_script("sqlite", path, FOGMAP_SEED_DEMO="0")
    assert r.returncode == 0 and "fogmap_ddl.sql" not in r.stdout and DEMO not in r.stdout
    assert DEMO in run_script("sqlite", path, FOGMAP_SEED_DEMO="1").stdout


def test_connection_error_hides_values():
    secret = {"FOGMAP_DB_HOST": "localhost", "FOGMAP_DB_PORT": "1", "FOGMAP_DB_USER": "user-zq1",
              "FOGMAP_DB_PASSWORD": "pass-zq2", "FOGMAP_DB_NAME": "name-zq3"}
    r = run_script("mariadb", **secret)
    assert r.returncode == 1 and "DB 접속 실패" in r.stderr
    for v in ("localhost", "user-zq1", "pass-zq2", "name-zq3"):
        assert v not in r.stdout + r.stderr
    r = run_script("mariadb")
    assert r.returncode == 1 and "FOGMAP_DB_PASSWORD" in r.stderr


def test_statement_error_hides_values(fresh, monkeypatch):
    monkeypatch.setenv("FOGMAP_DB_NAME", "no_such_table")
    with pytest.raises(dbapply.ApplyError) as e:
        dbapply.apply(fresh.conn, fresh.name,
                      rename=lambda s: fresh.sql(s).replace("INSERT INTO", "INSERT INTO no_such_table --"))
    assert "no_such_table" not in str(e.value) and "<FOGMAP_DB_NAME>" in str(e.value)
