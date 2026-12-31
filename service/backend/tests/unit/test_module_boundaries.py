"""모듈은 자기 표에만 쓴다 (SD_04 §3-1·§6, tasks.md '상태와 기록을 바꾸는 함수의 주인', FR-080·107)."""
import re
from pathlib import Path

import pytest

import fogmap_web

SRC = Path(fogmap_web.__file__).parent
DB = Path(__file__).resolve().parents[3] / "db"

OWNERS = {
    "m01": """app_user organization org_member org_policy shelf_access_request app_credential app_session agent_token
              retention_service org_policy_history service_setting admin_audit guest_use device_token""",
    "m02": "research_case case_input clarify_question case_anonymized result_delivery case_timing case_example case_level case_project_type",
    "m03": "taxonomy_slot slot_set case_slot_set project_type slot_type_fit slot_for_type case_late_slot scope_plan scope_slot scope_item scope_revision scope_cancel case_research_mode known_item",
    "m04": "candidate paper_search",
    "m05": "judgement judge_call_stat second_opinion training_consent judge_answer_day judge_answer_base judge_score_day watch_practice",
    "m06": "research_event source_path human_intervention llm_usage",
    "m07": "other_tool_result research_bundle bundle_proof",
    "m08": "selection selection_item item_need project_tools name_gloss candidate_load chosen_reason",
    "m09": """concept_card concept_usage concept_paragraph quiz quiz_attempt method_template
              method_template_cell method_choice method_more method_found_fit concept_paragraph_level
              concept_familiarity""",
    "m10": """env_card setup_version setup_part update_proposal proposal_change part_score setup_fragment
              fragment_use file_blob setup_example""",
    "m11": "scan_result",
    "m12": "trial_run trial_run_detail",
    "m13": "org_gap_request shelf_view_log part_reuse_log shared_map",
    "m14": "scorecard scorecard_extra scorecard_understanding understanding_start judge_gate_result final_test_open",
    "m15": "engine_version champion ops_action release_record ops_notification ops_lock judge_image_kept judge_image_look watch_alarm roll_record uptime_day service_state container_use",
    "m16": "approval_request",
    "m17": "gate_def gate_event gate_message",
    "m18": "training_draft training_row training_edit training_version training_erasure training_piece training_run training_link training_table training_table_study training_table_row",
    "db": "id_sequence schema_view_version",
}
OWNER = {table: module for module, tables in OWNERS.items() for table in tables.split()}

# 표마다 쓰는 파일이 하나로 정해진 것. 익명화는 I-45 의 함수만
ONLY_IN = {
    "human_intervention": {"m06_ledger/interventions.py", "m06_ledger/anonymize.py"},
    "research_event": {"m06_ledger/record.py", "m06_ledger/anonymize.py"},
    "source_path": {"m06_ledger/record.py"},
    "judge_call_stat": {"m05_judging/call_stat.py"},
    "judgement": {"m05_judging/record.py"},
    "judge_answer_day": {"m05_judging/drift.py"},
    "judge_answer_base": {"m05_judging/drift.py"},
    "judge_score_day": {"m05_judging/drift.py"},
    "watch_practice": {"m05_judging/drift.py"},
    "watch_alarm": {"m15_release/watch.py"},
    "selection": {"m08_shelf/selection.py"},
    "selection_item": {"m08_shelf/selection.py"},
    "chosen_reason": {"m08_shelf/reasons.py", "m08_shelf/anonymize.py"},
    "scan_result": {"m11_scan/service.py"},
    "judge_gate_result": {"m14_scoring/judge_gate.py"},
    **dict.fromkeys(("engine_version", "champion", "ops_action", "ops_notification", "ops_lock", "release_record", "judge_image_kept", "judge_image_look"),
                    {"m15_release/service.py"}),
    **dict.fromkeys(("roll_record", "uptime_day"), {"m15_release/rolls.py"}),
    **dict.fromkeys(("service_state", "container_use"), {"m15_release/state.py"}),
    "approval_request": {"m16_approvals/service.py"},
    "gate_event": {"m17_gates/service.py", "m17_gates/anonymize.py"},
    "admin_audit": {"m01_accounts/audit.py"},
    "service_setting": {"m01_accounts/settings.py"},
    "app_credential": {"m01_accounts/users.py"},
    "app_session": {"session.py"},
    "agent_token": {"m01_accounts/tokens.py"},
}

WRITE = re.compile(r"\b(INSERT(?:\s+IGNORE)?\s+INTO|REPLACE\s+INTO|DELETE\s+FROM|UPDATE)\s+(?:\\?[\"`])?(\w+)", re.I)
HELPER = re.compile(r"\.insert\(\s*f?[\"'](\w+)[\"']")


def joined(text: str) -> str:
    """줄을 나눠 이어 쓴 문자열("..." "...")을 하나로 붙여, 문장이 나뉘어도 찾게 한다."""
    return re.sub(r"[\"']\s*\n\s*f?[\"']", "", text)


def writes(text: str) -> list[tuple[str, str]]:
    """(동작, 표). 표 이름이 아닌 말(UPDATE 라고 적은 설명)은 뺀다."""
    text = joined(text)
    found = [(verb.split()[0].upper(), table) for verb, table in WRITE.findall(text)]
    found += [("INSERT", table) for table in HELPER.findall(text)]
    return [(verb, table) for verb, table in found if table in OWNER]


def sources() -> list[tuple[str, str]]:
    return [(p.relative_to(SRC).as_posix(), p.read_text(encoding="utf-8")) for p in SRC.rglob("*.py")]


def faults(path: str, text: str) -> list[str]:
    parts = path.split("/")
    module = parts[1][:3] if parts[0] == "modules" and len(parts) > 2 else parts[0]
    module = {"auth": "m01", "admin_user.py": "m01"}.get(module, module)  # 세션과 계정 명령은 M01 의 일부(T053·T055)
    inner = "/".join(parts[1:])
    bad = []
    for verb, table in writes(text):
        if OWNER[table] != module:
            bad.append(f"{path}: {OWNER[table]} 의 표 {table} 에 {verb}")
        elif table in ONLY_IN and inner not in ONLY_IN[table]:
            bad.append(f"{path}: {table} 은 {sorted(ONLY_IN[table])} 에서만 씀")
        elif table == "admin_audit" and verb != "INSERT":
            bad.append(f"{path}: 관리자 기록을 {verb}")
        elif table == "research_event" and verb != "INSERT" and inner != "m06_ledger/anonymize.py":
            bad.append(f"{path}: 사건 기록을 {verb}")
    status = re.search(r"UPDATE\s+research_case\s+SET\s[^\"']*\bstatus\s*=", joined(text), re.I)
    if status and inner != "m02_cases/state.py":
        bad.append(f"{path}: 조사 건 상태는 m02_cases/state.py 에서만 바꿈")
    if "app_user" in text and module != "m01":
        bad.append(f"{path}: 원본 이름 표 app_user 는 m01 만 읽음(R-16). v_user_masked 를 쓸 것")
    return bad


def test_every_table_has_an_owner():
    made = set()
    for f in [DB / "fogmap_ddl.sql", *(DB / "migrations").glob("*.sql")]:
        made |= set(re.findall(r"^CREATE TABLE IF NOT EXISTS (\w+)", f.read_text(encoding="utf-8"), re.M))
    assert made - set(OWNER) == set()


def test_modules_write_only_their_own_tables():
    assert [b for path, text in sources() for b in faults(path, text)] == []


@pytest.mark.parametrize("path, text", [
    ("modules/m13_overlay/service.py", 'db.insert("research_case", case_id=1)'),
    ("api/cases.py", 'db.run("DELETE FROM selection WHERE 1 = 1")'),
    ("modules/m02_cases/service.py", 'db.run("UPDATE research_case "\n       "SET org_id = 1, status = %s")'),
    ("modules/m06_ledger/record.py", 'db.run("UPDATE research_event SET reason = %s")'),
    ("modules/m01_accounts/audit.py", 'db.run("DELETE FROM admin_audit")'),
    ("modules/m06_ledger/record.py", "db.run('UPDATE \"research_event\" SET reason = %s')"),
    ("modules/m06_ledger/record.py", 'db.run("UPDATE `research_event` SET reason = %s")'),
    ("modules/m08_shelf/read.py", 'db.insert(\n    "selection_item", selection_id=1)'),
    ("modules/m13_overlay/service.py", "SELECT display_name FROM app_user"),
])
def test_the_check_catches(path, text):
    assert faults(path, text)
