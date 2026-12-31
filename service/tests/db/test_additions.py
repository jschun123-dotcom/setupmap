"""T017 — 덧붙임 표 20개: 두 번 적용, 제약마다 위반 한 줄 거부 (data-model.md §3).

기대값은 data-model.md 의 정의에서 옮긴 것이다. 구현을 돌려 만들지 않는다.
"""
import re

import pytest

import dbkit

TABLES = {  # data-model §3 의 "먼저" 묶음
    "id_sequence", "app_credential", "app_session", "agent_token", "case_input", "clarify_question",
    "scope_item", "gate_message", "service_setting", "admin_audit", "trial_run_detail", "bundle_proof",
    "judge_gate_result", "release_record", "ops_notification", "ops_lock", "judge_call_stat",
    "scope_revision", "scope_cancel", "file_blob",
}
NOW = "'2026-12-22 00:00:00'"
SHA = "a" * 64
HEX64 = "0123456789abcdef" * 4  # 쓸 수 있는 글자 모두
GATE = ("INSERT INTO judge_gate_result (engine_version_id, gate_spec_sha, devset_sha, stage_reached, verdict, "
        "miss10, miss10_lo, miss10_hi, random_miss10, random_lo, random_hi, domain_json, p95_ms, memory_mb, "
        "image_mb, leak_overlap) VALUES (50, 'g', 'd', {stage}, {verdict}, {miss}, 0, 1, 0.5, 0.4, 0.6, '{{}}', {p95}, 1, 1, {leak})")
RELEASE = ("INSERT INTO release_record (release_id, release_name, change_kind, engine_version_id, code_commit, data_hash, "
           "devset_sha, base_image_id, deployed, image_tag, model_version, eval_report_ref, seed, lib_versions, created_at) "
           "VALUES (1, 'r', {kind}, 50, 'c', 'h', 'd', {base}, {deployed}, {tag}, 'm', 'e', 1, 'l', " + NOW + ")")
ITEM = "INSERT INTO scope_item VALUES (50, {rev}, 9, 1, {stage}, TRUE, '이름', '', NULL, {reason}, NULL, FALSE, {change})"
AUDIT = "INSERT INTO admin_audit VALUES (1, {actor}, {kind}, 't', '1', NULL, NULL, " + NOW + ")"
PROOF = "INSERT INTO bundle_proof VALUES (50, 5, 4, {common}, {status}, 'chapman', '낙관적일 수 있음')"
ROUTES = "INSERT INTO bundle_proof VALUES (50, {a}, {b}, 3, 'estimated', 'chapman', '낙관적일 수 있음')"
CALLS = "INSERT INTO judge_call_stat VALUES (" + NOW + ", 'check', 50, {attempts}, {failures}, {requests})"
TRIAL = "INSERT INTO trial_run_detail VALUES (50, NULL, NULL, NULL, {left}, NULL, NULL, NULL)"
QUESTION = "INSERT INTO clarify_question VALUES (1, 50, 1, 1, '질문', {answer}, NULL, NULL, FALSE, " + NOW + ", NULL)"

PREP = f"""
INSERT INTO app_user VALUES (50, '가', 'user', {NOW});
INSERT INTO app_user VALUES (51, '나', 'operator', {NOW});
INSERT INTO engine_version VALUES (50, 'judge_model', 'j1', 'passed', FALSE, NULL, {NOW});
INSERT INTO research_case VALUES (50, 'web', 50, NULL, NULL, '구상', 'scope_pending', FALSE, 1, {NOW});
INSERT INTO scope_plan VALUES (50, 50, 1, NULL, 'draft', '멈춤', NULL, 'inferred', NULL, NULL, NULL);
INSERT INTO scope_revision VALUES (50, 1, 0.5, NULL, {NOW});
INSERT INTO research_bundle VALUES (50, 50, 1, 50, 1, 5, 3, 2, NULL, NULL, NULL, {NOW});
INSERT INTO app_credential VALUES (51, 'taken', 'hash', {NOW});
INSERT INTO selection VALUES (50, 50, 50, 'draft', NULL);
INSERT INTO env_card VALUES (50, 50, 'Python', NULL, NULL, {NOW});
INSERT INTO setup_version VALUES (50, 50, 50, 50, 1, NULL, 'draft', NULL, NULL, NULL);
INSERT INTO trial_run VALUES (50, 50, 'pending', {NOW}, NULL, NULL);
INSERT INTO agent_token VALUES (50, 50, 'agent', 'same-hash', '이름', {NOW}, NULL);
"""

# (이름, 통과해야 하는 문장, 거부돼야 하는 문장, 오류에 있어야 할 말 — sqlite, mariadb)
# 통과하는 문장을 함께 두어, 준비가 잘못돼 거부된 것을 제약이 막은 것으로 잘못 보지 않게 한다.
NULLABLE = ("NOT NULL constraint failed: {0}.{1}", "Column '{1}' cannot be null")


def null(table, col):
    return tuple(t.format(table, col) for t in NULLABLE)


CASES = [
    ("case_input.field", "INSERT INTO case_input VALUES (50, 'want', '값', 'human')",
     "INSERT INTO case_input VALUES (50, 'other', '값', 'human')", ("chk_ci_field",) * 2),
    ("case_input.value", "INSERT INTO case_input VALUES (50, 'want', '값', 'guess')",
     "INSERT INTO case_input VALUES (50, 'want', NULL, 'guess')", null("case_input", "value")),
    ("case_input.source", "INSERT INTO case_input VALUES (50, 'want', '값', 'clarify')",
     "INSERT INTO case_input VALUES (50, 'want', '값', 'robot')", ("chk_ci_source",) * 2),
    ("scope_item.flow_stage", ITEM.format(rev=1, stage="'verify'", reason="'이유'", change="'added'"),
     ITEM.format(rev=1, stage="'deploy'", reason="'이유'", change="'added'"), ("chk_sit_stage",) * 2),
    ("scope_item.change_kind", ITEM.format(rev=1, stage="'goal'", reason="'이유'", change="'kept'"),
     ITEM.format(rev=1, stage="'goal'", reason="'이유'", change="'moved'"), ("chk_sit_change",) * 2),
    ("scope_item.reason", ITEM.format(rev=1, stage="'goal'", reason="'이유'", change="'changed'"),
     ITEM.format(rev=1, stage="'goal'", reason="NULL", change="'changed'"), null("scope_item", "reason")),
    ("scope_item.revision", ITEM.format(rev=1, stage="'goal'", reason="'이유'", change="'removed'"),
     ITEM.format(rev=2, stage="'goal'", reason="'이유'", change="'removed'"),
     ("FOREIGN KEY constraint failed", "fk_sit_rev")),
    ("scope_revision.confidence", f"INSERT INTO scope_revision VALUES (50, 2, 1, NULL, {NOW})",
     f"INSERT INTO scope_revision VALUES (50, 2, 1.01, NULL, {NOW})", ("chk_srev_conf",) * 2),
    ("scope_revision.confidence 아래 끝", f"INSERT INTO scope_revision VALUES (50, 2, 0, NULL, {NOW})",
     f"INSERT INTO scope_revision VALUES (50, 2, -0.01, NULL, {NOW})", ("chk_srev_conf",) * 2),
    ("scope_revision.revision_no", f"INSERT INTO scope_revision VALUES (50, 2, 0.5, NULL, {NOW})",
     f"INSERT INTO scope_revision VALUES (50, 0, 0.5, NULL, {NOW})", ("chk_srev_no",) * 2),
    ("id_sequence.next_val", "INSERT INTO id_sequence VALUES ('new', 1)",
     "INSERT INTO id_sequence VALUES ('new', 0)", ("chk_seq_next",) * 2),
    ("scope_cancel.scope_id", f"INSERT INTO scope_cancel VALUES (50, 50, {NOW})",
     f"INSERT INTO scope_cancel VALUES (99, 50, {NOW})", ("FOREIGN KEY constraint failed", "fk_scx_scope")),
    ("clarify_question.suggested_answer", QUESTION.format(answer="'추천'"), QUESTION.format(answer="NULL"),
     null("clarify_question", "suggested_answer")),
    ("agent_token.kind", f"INSERT INTO agent_token VALUES (1, 50, 'ci', 'h', '이름', {NOW}, NULL)",
     f"INSERT INTO agent_token VALUES (1, 50, 'admin', 'h', '이름', {NOW}, NULL)", ("chk_token_kind",) * 2),
    ("agent_token.token_hash", f"INSERT INTO agent_token VALUES (1, 50, 'ci', 'new-hash', '이름', {NOW}, NULL)",
     f"INSERT INTO agent_token VALUES (1, 50, 'ci', 'same-hash', '이름', {NOW}, NULL)",
     ("UNIQUE constraint failed: agent_token.token_hash", "uq_token_hash")),
    ("app_credential.login_id", f"INSERT INTO app_credential VALUES (50, 'free', 'hash', {NOW})",
     f"INSERT INTO app_credential VALUES (50, 'taken', 'hash', {NOW})",
     ("UNIQUE constraint failed: app_credential.login_id", "uq_cred_login")),
    ("admin_audit.action_kind", AUDIT.format(actor=51, kind="'org_create'"), AUDIT.format(actor=51, kind="'promote'"),
     ("chk_aud_kind",) * 2),
    ("admin_audit.actor_user_id", AUDIT.format(actor="NULL", kind="'anonymize'"),
     AUDIT.format(actor="NULL", kind="'setting_set'"), ("chk_aud_actor",) * 2),
    ("judge_gate_result.stage_reached", GATE.format(stage="'smoke'", verdict="'failed'", miss="NULL", p95="NULL", leak="NULL"),
     GATE.format(stage="'deploy'", verdict="'failed'", miss="NULL", p95="NULL", leak="NULL"), ("chk_jgr_stage",) * 2),
    ("judge_gate_result.verdict", GATE.format(stage="'train'", verdict="'held'", miss="NULL", p95="NULL", leak="NULL"),
     GATE.format(stage="'train'", verdict="'ok'", miss="NULL", p95="NULL", leak="NULL"), ("chk_jgr_verdict",) * 2),
    ("passed 인데 놓침 없음", GATE.format(stage="'done'", verdict="'passed'", miss="0.1", p95="30", leak="0"),
     GATE.format(stage="'done'", verdict="'passed'", miss="NULL", p95="30", leak="0"), ("chk_jgr_passed",) * 2),
    ("passed 인데 응답 시간 없음", GATE.format(stage="'done'", verdict="'held'", miss="0.1", p95="NULL", leak="0"),
     GATE.format(stage="'done'", verdict="'passed'", miss="0.1", p95="NULL", leak="0"), ("chk_jgr_passed",) * 2),
    ("passed 인데 누수 없음", GATE.format(stage="'done'", verdict="'failed'", miss="0.1", p95="30", leak="NULL"),
     GATE.format(stage="'done'", verdict="'passed'", miss="0.1", p95="30", leak="NULL"), ("chk_jgr_passed",) * 2),
    ("release_record.change_kind", RELEASE.format(kind="'incident'", base="'i'", deployed="FALSE", tag="NULL"),
     RELEASE.format(kind="'hotfix'", base="'i'", deployed="FALSE", tag="NULL"), ("chk_rel_kind",) * 2),
    ("release_record.base_image_id", RELEASE.format(kind="'code'", base="'i'", deployed="FALSE", tag="NULL"),
     RELEASE.format(kind="'code'", base="NULL", deployed="FALSE", tag="NULL"), null("release_record", "base_image_id")),
    ("release_record.image_tag", RELEASE.format(kind="'code'", base="'i'", deployed="TRUE", tag="'t'"),
     RELEASE.format(kind="'code'", base="'i'", deployed="TRUE", tag="NULL"), ("chk_rel_deployed",) * 2),
    ("ops_notification.kind", f"INSERT INTO ops_notification VALUES (1, 50, 'rollback_needed', '글', {NOW}, NULL, NULL)",
     f"INSERT INTO ops_notification VALUES (1, 50, 'hello', '글', {NOW}, NULL, NULL)", ("chk_note_kind",) * 2),
    ("bundle_proof.est_status", PROOF.format(common=0, status="'not_estimable'"), PROOF.format(common=0, status="'none'"),
     ("chk_bp_status", "chk_bp_")),  # 없는 값은 chk_bp_common 에도 걸려 MariaDB 는 둘 중 하나를 댄다
    ("함께 찾은 것 0 이면 추정 불가", PROOF.format(common=2, status="'estimated'"),
     PROOF.format(common=0, status="'estimated'"), ("chk_bp_common",) * 2),
    ("함께 찾은 것이 있으면 추정함", PROOF.format(common=0, status="'not_estimable'"),
     PROOF.format(common=2, status="'not_estimable'"), ("chk_bp_common",) * 2),
    ("함께 찾은 것이 경로 A 보다 많음", ROUTES.format(a=3, b=4), ROUTES.format(a=2, b=4), ("chk_bp_counts",) * 2),
    ("함께 찾은 것이 경로 B 보다 많음", ROUTES.format(a=4, b=3), ROUTES.format(a=4, b=2), ("chk_bp_counts",) * 2),
    ("judge_call_stat 실패가 시도보다 많음", CALLS.format(attempts=2, failures=2, requests=0),
     CALLS.format(attempts=2, failures=3, requests=0), ("chk_jcs_counts",) * 2),
    ("judge_call_stat 음수", CALLS.format(attempts=2, failures=0, requests=0),
     CALLS.format(attempts=2, failures=0, requests=-1), ("chk_jcs_counts",) * 2),
    ("trial_run_detail.residual_count", TRIAL.format(left=0), TRIAL.format(left=-1), ("chk_trd_residual",) * 2),
    ("file_blob.ref", f"INSERT INTO file_blob VALUES ('{SHA}', 'text/plain', '글', {NOW})",
     f"INSERT INTO file_blob VALUES ('compose-1', 'text/plain', '글', {NOW})", ("chk_fb_ref",) * 2),
    *[(f"file_blob.ref {why}", f"INSERT INTO file_blob VALUES ('{HEX64}', 'text/plain', '글', {NOW})",
       f"INSERT INTO file_blob VALUES ('{bad}', 'text/plain', '글', {NOW})", ("chk_fb_ref",) * 2)
      for why, bad in [("16진수 아닌 글자", HEX64[:-1] + "g"), ("대문자", HEX64.upper()), ("끝이 빈칸", HEX64[:-1] + " "),
                       ("63자", HEX64[:-1])]],
]


@pytest.fixture(scope="module")
def ready(db):
    db.apply_all()
    db.apply_all()
    db.run(PREP)
    return db


def test_counts_after_two_runs(ready):
    assert len(TABLES) == 20
    assert (ready.count("table"), ready.count("view")) == (38 + 20 + 13 + 55, 14 + 10)  # 나중 묶음은 test_rest.py, 쉰다섯은 뒤에 더한 파일의 것(0058의 셋, 0057의 둘, 0056의 둘, 0055의 둘, 0052의 셋, 0051의 둘, 0050의 하나, 0049의 둘, 0048의 여섯, 0047의 둘, 0042의 비율 표 둘과 0044의 뷰 판 번호까지)
    if ready.name == "mariadb":
        assert ready.unprefixed_constraints() == []


def test_every_constraint_is_named():
    """이름 없는 제약은 MariaDB 가 '1' 같은 이름을 짓는다. SQLite 는 이름을 알려 주지 않아 SQL 글에서 본다."""
    rx = re.compile(r"(CONSTRAINT\s+\w+\s+)?\b(FOREIGN\s+KEY\s*\([^)]*\)\s*REFERENCES|REFERENCES|CHECK\s*\(|UNIQUE\b(?!\s+INDEX))", re.I)
    files = sorted((dbkit.ROOT / "db").rglob("*.sql"))
    found = [(f.name, m) for f in files for part, quoted in dbkit.outside_quotes(f.read_text(encoding="utf-8")) if not quoted
             for m in rx.finditer(part)]
    assert any(name == "0043_compared_slot.sql" for name, _ in found)  # ALTER 로 더한 것도 본다
    assert [(name, m.group(2)) for name, m in found if not m.group(1)] == []


def test_all_twenty_tables_are_readable(ready):
    for t in sorted(TABLES):
        ready.rows(f"SELECT COUNT(*) FROM {t}")


@pytest.mark.parametrize("name,good,bad,want", CASES, ids=[c[0] for c in CASES])
def test_violation_rejected(ready, name, good, bad, want):
    accepted = ready.try_violation(good)
    assert accepted is None, f"{name}: 맞는 줄이 거부됨 — {accepted}"
    msg = ready.try_violation(bad)
    assert msg is not None, f"{name}: 위반이 받아들여짐 — {bad}"
    token = want[0] if ready.name == "sqlite" else want[1]
    assert token in msg, f"{name}: 다른 이유로 거부됨 — {msg}"


def test_every_check_has_a_violation_case():
    """덧붙임 표에 CHECK 를 더하고 위반 시험을 빠뜨리면 여기서 걸린다."""
    sql = (dbkit.ROOT / "db/migrations/0002_spec_additions.sql").read_text(encoding="utf-8")
    checks = set(re.findall(r"CONSTRAINT (chk_\w+)", dbkit.strip_comments(sql)))
    assert len(checks) > 15 and checks == {c[3][0] for c in CASES if c[3][0].startswith("chk_")}
