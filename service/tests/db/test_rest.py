"""T110~T112 — 나중 묶음 표 13개·뷰 6개와 바뀐 G8, 나머지 시연 자료 (data-model.md §3·§4, FR-009·022·070~073·092)."""
import json
import re

import pytest

import dbkit

N = 900000000
NOW = "CURRENT_TIMESTAMP"
VIEWS = {"v_gate_g1_live", "v_gate_g2_live", "v_gate_g5_live", "v_gate_g8_live", "v_retention_effective",
         "v_shelf_visibility_live", "v_gate_g7_live", "v_org_overlay_live", "v_env_card_visible", "v_case_tally"}


def text(name):
    return dbkit.strip_comments((dbkit.ROOT / "db/migrations" / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def demo(db):
    db.first, db.second = db.apply_all(demo=True), db.apply_all(demo=True)
    return db


@pytest.fixture
def undo(demo):
    """시험이 바꾼 값을 되돌린다."""
    yield demo
    demo.run("UPDATE retention_service SET retention_days = NULL; UPDATE org_policy SET retention_days = NULL;"
             "UPDATE org_policy SET viewer_scope = 'self' WHERE target_kind = 'shelf';"
             "UPDATE org_policy SET viewer_scope = 'org' WHERE target_kind = 'env_card';"
             "UPDATE service_setting SET setting_value = NULL WHERE setting_key LIKE 'gate.engine.%'")


def test_tables_and_views(demo):
    made = [t for f in ("0002_spec_additions.sql", "0005_rest_tables.sql")
            for t in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", text(f))]
    assert len(set(made)) == 33
    assert demo.count("table") == 38 + 33 + 55 and demo.count("view") == 14 + 10  # 쉰다섯은 뒤에 더한 파일의 것(0058의 셋, 0057의 둘, 0056의 둘, 0055의 둘, 0052의 셋, 0051의 둘, 0050의 하나, 0049의 둘, 0048의 여섯, 0047의 둘, 0042의 비율 표 둘과 0044의 뷰 판 번호까지)
    got = {v for f in ("0002_views.sqlite.sql", "0005_views.sqlite.sql") for v in re.findall(r"CREATE VIEW (\w+)", text(f))}
    assert got == VIEWS
    assert "seed/0006_demo_rest.sql" in demo.first and "seed/0006_demo_rest.sql" not in demo.second


def test_both_view_files_have_the_same_body():
    def body(kind):
        t = re.sub(r"DROP VIEW IF EXISTS \w+;", "", text(f"0005_views.{kind}.sql")).replace("CREATE OR REPLACE VIEW", "CREATE VIEW")
        t = t.replace("DATE_ADD(x.started_at, INTERVAL x.retention_days DAY)", "@EXPIRY")
        return t.replace("datetime(x.started_at, '+' || x.retention_days || ' days')", "@EXPIRY").split()
    assert body("mariadb") == body("sqlite") and "@EXPIRY" in body("mariadb")


def test_judge_rule_is_the_same_in_both_g8_files():
    """0002 와 0005 의 판정 모델 식이 갈라지면 적용 순서에 따라 답이 달라진다."""
    def rule(name):
        t = text(name)
        return " ".join(t[t.index("r.verdict <> 'failed'"):t.index("ELSE 0 END = 1")].split())
    assert rule("0002_views.sqlite.sql") == rule("0005_views.sqlite.sql")


T = f"INSERT INTO method_template VALUES (1, {N + 3}, '방법', '가볍게', '무겁게', {NOW});"
CASES = [
    ("chk_ret_kind", f"INSERT INTO retention_service VALUES ('etc', NULL, NULL, {NOW})"),
    ("chk_ret_days", f"UPDATE retention_service SET retention_days = 0 WHERE data_kind = 'shelf'"),
    ("pk_case_anonymized", f"INSERT INTO case_anonymized VALUES ({N + 1}, {NOW}, 'service', 7); INSERT INTO case_anonymized VALUES ({N + 1}, {NOW}, 'service', 7)"),
    ("chk_can_days", f"INSERT INTO case_anonymized VALUES ({N + 1}, {NOW}, 'service', 0)"),
    ("chk_oph_target", f"INSERT INTO org_policy_history VALUES (1, {N + 1}, 'etc', NULL, NULL, 'org', NULL, {N + 1}, {NOW})"),
    ("chk_oph_viewer", f"INSERT INTO org_policy_history VALUES (1, {N + 1}, 'shelf', NULL, NULL, 'all', NULL, {N + 1}, {NOW})"),
    ("spec_weight", f"INSERT INTO method_template VALUES (1, {N + 3}, '방법', NULL, '무겁게', {NOW})"),
    ("verify_weight", f"INSERT INTO method_template VALUES (1, {N + 3}, '방법', '가볍게', NULL, {NOW})"),
    ("instruction", T + "INSERT INTO method_template_cell VALUES (1, 1, '칸', NULL, 'b', 'c', 'd')"),
    ("record_field", T + "INSERT INTO method_template_cell VALUES (1, 1, '칸', 'a', NULL, 'c', 'd')"),
    ("check_rule", T + "INSERT INTO method_template_cell VALUES (1, 1, '칸', 'a', 'b', NULL, 'd')"),
    ("measure", T + "INSERT INTO method_template_cell VALUES (1, 1, '칸', 'a', 'b', 'c', NULL)"),
    ("chk_mtc_filled", T + "INSERT INTO method_template_cell VALUES (1, 1, '칸', 'a', 'b', ' ', 'd')"),
    ("pk_final_test_open", f"INSERT INTO agent_token VALUES (1, {N + 2}, 'ci', 'h', 'ci', {NOW}, NULL);"
                           f"INSERT INTO final_test_open VALUES ({N + 3}, 1, {NOW}); INSERT INTO final_test_open VALUES ({N + 3}, 1, {NOW})"),
    ("fk_ps_part", f"INSERT INTO part_score VALUES ({N + 1}, {N + 54}, NULL, 0.5)"),
]


@pytest.mark.parametrize("name, sql", CASES, ids=[c[0] for c in CASES])
def test_violation_is_refused(demo, name, sql):
    said = demo.try_violation(sql)
    assert said is not None
    if name.startswith("chk_"):
        assert name in said


def test_demo_rows_per_screen(demo):
    want = {
        f"SELECT COUNT(*) FROM concept_card WHERE case_id = {N + 3}": 2,
        "SELECT COUNT(*) FROM concept_paragraph": 5, "SELECT COUNT(*) FROM quiz": 2,
        "SELECT COUNT(*) FROM method_template_cell": 4,
        "SELECT COUNT(*) FROM org_member": 3, "SELECT COUNT(*) FROM env_card": 3,
        "SELECT COUNT(*) FROM shelf_access_request WHERE status = 'pending'": 2,
        "SELECT COUNT(*) FROM shelf_access_request": 3, "SELECT COUNT(*) FROM org_policy_history": 2,
        "SELECT COUNT(*) FROM shelf_view_log": 2, "SELECT COUNT(*) FROM part_reuse_log": 1,
        f"SELECT COUNT(*) FROM research_bundle WHERE case_id = {N + 101}": 2,
        "SELECT COUNT(*) FROM update_proposal": 1, "SELECT COUNT(*) FROM setup_fragment": 1,
        "SELECT COUNT(*) FROM result_delivery": 1, "SELECT COUNT(*) FROM scorecard": 2,
        "SELECT COUNT(*) FROM release_record": 3, "SELECT COUNT(*) FROM app_credential": 0,
        "SELECT COUNT(*) FROM app_user WHERE display_name LIKE '%시연%'": 0,
        "SELECT COUNT(*) FROM research_case WHERE idea_text LIKE '%시연%'": 0,
        "SELECT COUNT(*) FROM quiz q WHERE '|' || q.choices || '|' NOT LIKE '%|' || q.answer_key || '|%'": 0,
    }
    if demo.name == "mariadb":  # 시험 접속은 접두사만 붙이므로 여기서 켠다
        demo.execute("SET SESSION sql_mode = CONCAT(@@SESSION.sql_mode, ',PIPES_AS_CONCAT')")
    assert {q: demo.rows(q)[0][0] for q in want} == want


def cells(b, viewer, owner):
    return {s: (state, n) for s, state, n in b.rows(
        "SELECT slot_id, cell_state, chosen_count FROM v_org_overlay_live "
        f"WHERE org_id = {N + 1} AND viewer_id = {N + viewer} AND owner_id = {N + owner} AND cell_state <> 'empty'")}


def test_overlay_as_drawn(demo):
    assert cells(demo, 1, 1) == {2: ("chosen", 1), 4: ("chosen", 1), 5: ("chosen", 4), 8: ("chosen", 1)}
    assert cells(demo, 1, 11) == {1: ("chosen", 1), 9: ("chosen", 1)}
    assert cells(demo, 1, 12) == {8: ("hidden", None), 11: ("hidden", None)}
    assert set(cells(demo, 11, 1).values()) == {("hidden", None)}  # 다온은 가온의 서가를 허락받지 않았다
    # 구성원 셋 × 셋 × 자리 19(새 조사의 열여덟과 옛 1번) — 후보가 없는 자리도 빠지지 않는다
    assert demo.rows("SELECT COUNT(*) FROM v_org_overlay_live") == [(3 * 3 * 23,)]


def test_policy_opens_everything_until_expired(undo):
    undo.run("UPDATE org_policy SET viewer_scope = 'org' WHERE target_kind = 'shelf'")
    assert cells(undo, 1, 12) == {8: ("chosen", 1), 11: ("chosen", 1)}
    undo.run(f"UPDATE research_bundle SET created_at = {NOW} WHERE bundle_id = {N + 102};"
             "UPDATE org_policy SET retention_days = 1 WHERE target_kind = 'shelf'")
    # 묶음이 오래된 라온의 서가는 허락돼 있어도 가려지고, 방금 묶은 다온의 것은 보인다. 자기 것도 만료면 가려진다
    assert set(cells(undo, 1, 12).values()) == {("hidden", None)} and set(cells(undo, 1, 1).values()) == {("hidden", None)}
    assert cells(undo, 1, 11) == {1: ("chosen", 1), 9: ("chosen", 1)}
    hidden = undo.rows(f"SELECT case_id FROM v_gate_g7_live WHERE viewer_id = {N + 1} ORDER BY case_id")
    assert hidden == [(N + 3,), (N + 5,), (N + 102,)]


def test_retention_order_org_then_service_then_never(undo):
    def got(kind, item):
        return [(d, bool(e)) for d, e in undo.rows("SELECT retention_days, expired FROM v_retention_effective "
                                                  f"WHERE data_kind = '{kind}' AND item_id = {item}")]
    assert got("shelf", N + 3) == [(None, False)] and got("idea_text", N + 3) == [(None, False)]
    undo.run("UPDATE retention_service SET retention_days = 1")
    assert got("shelf", N + 3) == [(1, True)] and got("idea_text", N + 3) == [(1, True)] and got("env_card", N + 1) == [(1, True)]
    assert got("shelf", N + 2) == [(1, False)]  # 묶음이 아직 없으면 시작 시각이 없다
    undo.run("UPDATE org_policy SET retention_days = 30000")
    assert got("shelf", N + 3) == [(30000, False)] and got("env_card", N + 1) == [(30000, False)]
    assert got("idea_text", N + 3) == [(1, True)]  # 구상 원문은 조직이 바꾸지 못한다


def test_env_card_follows_policy_and_time(undo):
    def seen(viewer):
        return [c - N for c, v in undo.rows(f"SELECT env_card_id, visible FROM v_env_card_visible WHERE viewer_id = {N + viewer} "
                                            "ORDER BY env_card_id") if v]
    assert seen(1) == [1, 11, 12]
    undo.run("UPDATE org_policy SET viewer_scope = 'self' WHERE target_kind = 'env_card'")
    assert seen(1) == [1]
    undo.run("UPDATE org_policy SET retention_days = 1 WHERE target_kind = 'env_card'")
    assert seen(1) == []


def test_tally_adds_up(demo):
    rows = demo.rows("SELECT t.case_id, t.questions + t.sample_checks + t.confirms + t.skips + t.agent_skips, "
                     "(SELECT COUNT(*) FROM human_intervention h WHERE h.case_id = t.case_id), t.clarifies FROM v_case_tally t")
    assert all(total == count for _, total, count, _ in rows) and len(rows) == 11
    assert {c - N: q for c, _, _, q in rows if q} == {1: 2}


def engine_hold(b):
    return {i - N: why for i, why in b.rows(f"SELECT engine_version_id, hold_reason FROM v_gate_g8_live WHERE kind = 'engine' AND engine_version_id > {N}")}


def test_engine_hold(undo):
    assert engine_hold(undo) == {12: "not_measured"}  # 11 은 탈락이라 보류가 아니다
    undo.run(f"UPDATE scorecard_extra SET missed_ask_rate = 0.02 WHERE engine_version_id = {N + 12}")
    assert engine_hold(undo) == {12: "not_measured"}  # 관문 숫자가 아직 비어 있음
    undo.run("UPDATE service_setting SET setting_value = '0.01' WHERE setting_key LIKE 'gate.engine.%'")
    assert engine_hold(undo) == {}
    for column, bad, good in (("domains_measured", 1, 2), ("baseline_compared", "FALSE", "TRUE"), ("process_scores", "NULL", "'x'")):
        undo.run(f"UPDATE scorecard SET {column} = {bad} WHERE engine_version_id = {N + 12}")
        assert engine_hold(undo) == {12: "not_measured"}, column
        undo.run(f"UPDATE scorecard SET {column} = {good} WHERE engine_version_id = {N + 12}")
    undo.run(f"UPDATE scorecard SET domains_measured = 0, domains_total = 0 WHERE engine_version_id = {N + 12}")
    assert engine_hold(undo) == {12: "not_measured"}
    undo.run(f"UPDATE scorecard SET domains_total = 2, domains_measured = 2 WHERE engine_version_id = {N + 12};"
             f"UPDATE scorecard_extra SET missed_ask_rate = NULL WHERE engine_version_id = {N + 12}")


def test_only_scores_made_before_the_first_run_are_marked_old(undo):
    """0042 를 다시 돌려도 그 뒤의 채점은 옛 기록이 되지 않는다. 채점표를 지우면 비율도 함께 지워진다."""
    sql, mine = text("0042_understanding.sql"), f"WHERE engine_version_id = {N + 12}"
    row = undo.rows(f"SELECT tasks_json FROM scorecard_understanding {mine}")
    assert row == [(None,)]
    undo.run(f"DELETE FROM scorecard_understanding {mine}")
    undo.run(sql)
    assert undo.rows(f"SELECT * FROM scorecard_understanding {mine}") == []
    undo.run("UPDATE service_setting SET setting_value = '0.01' WHERE setting_key LIKE 'gate.engine.%';"
             f"UPDATE scorecard_extra SET missed_ask_rate = 0.02 {mine}")
    assert engine_hold(undo) == {12: "not_measured"}
    undo.run(f"INSERT INTO scorecard_understanding VALUES ({N + 12}, '[]')")
    assert engine_hold(undo) == {12: "not_measured"}
    undo.run(f"DELETE FROM scorecard_understanding {mine}; DELETE FROM understanding_start")
    undo.run(f"DELETE FROM scorecard_understanding WHERE engine_version_id = {N + 11}")
    undo.run(sql)  # 처음 도는 때: 그때까지의 채점표에 표시
    assert undo.rows(f"SELECT tasks_json FROM scorecard_understanding {mine}") == [(None,)] and engine_hold(undo) == {}
    undo.run(f"UPDATE scorecard_extra SET missed_ask_rate = NULL {mine}")


def test_demo_domain_json_reads(demo):
    for (raw,) in demo.rows("SELECT domain_json FROM scorecard_extra"):
        assert {"domain", "acc", "baseline_acc", "base_acc"} == set(json.loads(raw)[0])
