-- 0003_seed.sql — 기준 데이터 (tasks.md I-07 · data-model.md §3-1·§3-2)
-- 멱등: 이미 있는 줄은 건드리지 않는다. 운영자가 바꾼 설정·현행 판·번호가 다시 적용해도 그대로다.
-- 문자 키는 상수와만 견준다(파생 표의 문자 열과 견주면 MariaDB 에서 정렬 규칙이 달라 오류 1267 이 날 수 있음).

-- ---------------------------------------------------------------------
-- 찾는 자리 12줄
-- ---------------------------------------------------------------------
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 1, '진행 방법론·표준', NULL FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 1);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 2, '알고리즘·모델·연구 방법', NULL FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 2);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 3, '다른 분야의 같은 원리·비AI 해결책', NULL FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 3);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 4, '데이터', NULL FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 4);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 5, '라이브러리', NULL FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 5);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 6, '사전학습 모델', NULL FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 6);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 7, '스킬·MCP', NULL FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 7);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 8, '인프라', NULL FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 8);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 9, '평가지표·기준선', NULL FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 9);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 10, '비슷한 서비스·선례', NULL FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 10);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 11, '라이선스·비용·보안', NULL FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 11);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 12, '꼭 알아야 할 개념', NULL FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 12);

-- ---------------------------------------------------------------------
-- 조사 엔진 기준 판과 현행 판 — deploy/web/engines.txt 와 같은 커밋
-- 번호는 비어 있는 다음 번호. 기준 DDL 만 적용된 DB 에 다른 판이 먼저 있을 수 있다.
-- ---------------------------------------------------------------------
INSERT INTO engine_version (engine_version_id, kind, version_label, status, irreversible, base_version_id, created_at)
SELECT d.n, 'engine', 'sd@eeb1672f180df6ffea507424cf3d8ed439e74be2', 'promoted', FALSE, NULL, CURRENT_TIMESTAMP
FROM (SELECT COALESCE(MAX(engine_version_id), 0) + 1 AS n FROM engine_version WHERE engine_version_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM engine_version
                   WHERE kind = 'engine' AND version_label = 'sd@eeb1672f180df6ffea507424cf3d8ed439e74be2');
INSERT INTO champion (kind, engine_version_id, since_at)
SELECT 'engine', ev.engine_version_id, CURRENT_TIMESTAMP
FROM engine_version ev
WHERE ev.kind = 'engine' AND ev.version_label = 'sd@eeb1672f180df6ffea507424cf3d8ed439e74be2'
  AND NOT EXISTS (SELECT 1 FROM champion WHERE kind = 'engine');

-- ---------------------------------------------------------------------
-- 게이트 문구 여섯 줄(나머지 게이트는 gate_def.block_message)
-- ---------------------------------------------------------------------
INSERT INTO gate_message (gate_id, screen, variant, message)
SELECT 'G1', 'S1', 'default', '범위안을 확인해야 조사를 시작합니다' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_message WHERE gate_id = 'G1' AND screen = 'S1' AND variant = 'default');
INSERT INTO gate_message (gate_id, screen, variant, message)
SELECT 'G1', 'S4', 'default', '바뀐 범위안을 확인해야 추가 조사를 시작합니다' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_message WHERE gate_id = 'G1' AND screen = 'S4' AND variant = 'default');
INSERT INTO gate_message (gate_id, screen, variant, message)
SELECT 'G6', 'S5', 'resource', '지금은 체험 실행을 띄울 수 없습니다 - 자원 부족' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_message WHERE gate_id = 'G6' AND screen = 'S5' AND variant = 'resource');
INSERT INTO gate_message (gate_id, screen, variant, message)
SELECT 'G6', 'S5', 'unset', '지금은 체험 실행을 띄울 수 없습니다 - 제한값 자료 없음' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_message WHERE gate_id = 'G6' AND screen = 'S5' AND variant = 'unset');
INSERT INTO gate_message (gate_id, screen, variant, message)
SELECT 'G9', 'S0', 'not_deployed', '관문을 통과하지 못해 배포하지 않았습니다 - 현행 판 유지' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_message WHERE gate_id = 'G9' AND screen = 'S0' AND variant = 'not_deployed');
INSERT INTO gate_message (gate_id, screen, variant, message)
SELECT 'G9', 'S0', 'rolled_back', '배포 뒤 문제로 이전 판으로 되돌렸습니다' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_message WHERE gate_id = 'G9' AND screen = 'S0' AND variant = 'rolled_back');

-- ---------------------------------------------------------------------
-- 설정 키 — NULL 은 "정하지 않음"(사람이 정할 값). judge.* 셋만 시작값(결정 055, 사람 확인 전)
-- ---------------------------------------------------------------------
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'trial.max_concurrent', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'trial.max_concurrent');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'trial.expire_seconds', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'trial.expire_seconds');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'trial.cpu', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'trial.cpu');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'trial.memory', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'trial.memory');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'crawl.min_interval_ms', '3000', NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'crawl.min_interval_ms');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'scope.skip_confidence', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'scope.skip_confidence');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'shelf.sample_size', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'shelf.sample_size');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'gate.engine.min_gain', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'gate.engine.min_gain');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'gate.engine.missed_ask_max', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'gate.engine.missed_ask_max');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'agent.rate_limit', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'agent.rate_limit');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'agent.scope_wait_seconds', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'agent.scope_wait_seconds');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'judge.watch_window_s', '300', NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'judge.watch_window_s');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'judge.min_calls', '20', NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'judge.min_calls');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'judge.error_rate_max', '0.05', NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'judge.error_rate_max');

-- ---------------------------------------------------------------------
-- 번호 줄 — 정수 번호를 쓰는 표마다 하나. 이미 있으면 되돌리지 않는다.
-- 처음 값은 지금 있는 가장 큰 번호 + 1. 900000000 이상은 시연 자료(0004_demo.sql)의 자리라 세지 않는다.
-- ---------------------------------------------------------------------
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'app_user', d.n FROM (SELECT COALESCE(MAX(user_id), 0) + 1 AS n FROM app_user WHERE user_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'app_user');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'organization', d.n FROM (SELECT COALESCE(MAX(org_id), 0) + 1 AS n FROM organization WHERE org_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'organization');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'shelf_access_request', d.n FROM (SELECT COALESCE(MAX(request_id), 0) + 1 AS n FROM shelf_access_request WHERE request_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'shelf_access_request');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'taxonomy_slot', d.n FROM (SELECT COALESCE(MAX(slot_id), 0) + 1 AS n FROM taxonomy_slot WHERE slot_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'taxonomy_slot');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'engine_version', d.n FROM (SELECT COALESCE(MAX(engine_version_id), 0) + 1 AS n FROM engine_version WHERE engine_version_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'engine_version');
-- 번호 줄이 이미 있는데 위에서 기준 판을 새로 넣었으면(커밋이 바뀐 배포) 그 번호를 앱이 또 받지 않게 올린다
UPDATE id_sequence
SET next_val = (SELECT MAX(engine_version_id) + 1 FROM engine_version WHERE engine_version_id < 900000000)
WHERE seq_name = 'engine_version'
  AND next_val <= (SELECT MAX(engine_version_id) FROM engine_version WHERE engine_version_id < 900000000);
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'research_case', d.n FROM (SELECT COALESCE(MAX(case_id), 0) + 1 AS n FROM research_case WHERE case_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'research_case');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'org_gap_request', d.n FROM (SELECT COALESCE(MAX(gap_request_id), 0) + 1 AS n FROM org_gap_request WHERE gap_request_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'org_gap_request');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'scope_plan', d.n FROM (SELECT COALESCE(MAX(scope_id), 0) + 1 AS n FROM scope_plan WHERE scope_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'scope_plan');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'candidate', d.n FROM (SELECT COALESCE(MAX(candidate_id), 0) + 1 AS n FROM candidate WHERE candidate_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'candidate');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'research_event', d.n FROM (SELECT COALESCE(MAX(event_id), 0) + 1 AS n FROM research_event WHERE event_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'research_event');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'judgement', d.n FROM (SELECT COALESCE(MAX(judgement_id), 0) + 1 AS n FROM judgement WHERE judgement_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'judgement');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'human_intervention', d.n FROM (SELECT COALESCE(MAX(hi_id), 0) + 1 AS n FROM human_intervention WHERE hi_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'human_intervention');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'other_tool_result', d.n FROM (SELECT COALESCE(MAX(otr_id), 0) + 1 AS n FROM other_tool_result WHERE otr_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'other_tool_result');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'research_bundle', d.n FROM (SELECT COALESCE(MAX(bundle_id), 0) + 1 AS n FROM research_bundle WHERE bundle_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'research_bundle');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'selection', d.n FROM (SELECT COALESCE(MAX(selection_id), 0) + 1 AS n FROM selection WHERE selection_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'selection');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'concept_card', d.n FROM (SELECT COALESCE(MAX(concept_id), 0) + 1 AS n FROM concept_card WHERE concept_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'concept_card');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'quiz', d.n FROM (SELECT COALESCE(MAX(quiz_id), 0) + 1 AS n FROM quiz WHERE quiz_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'quiz');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'quiz_attempt', d.n FROM (SELECT COALESCE(MAX(attempt_id), 0) + 1 AS n FROM quiz_attempt WHERE attempt_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'quiz_attempt');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'env_card', d.n FROM (SELECT COALESCE(MAX(env_card_id), 0) + 1 AS n FROM env_card WHERE env_card_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'env_card');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'setup_version', d.n FROM (SELECT COALESCE(MAX(setup_id), 0) + 1 AS n FROM setup_version WHERE setup_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'setup_version');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'scan_result', d.n FROM (SELECT COALESCE(MAX(scan_id), 0) + 1 AS n FROM scan_result WHERE scan_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'scan_result');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'trial_run', d.n FROM (SELECT COALESCE(MAX(trial_id), 0) + 1 AS n FROM trial_run WHERE trial_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'trial_run');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'update_proposal', d.n FROM (SELECT COALESCE(MAX(proposal_id), 0) + 1 AS n FROM update_proposal WHERE proposal_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'update_proposal');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'approval_request', d.n FROM (SELECT COALESCE(MAX(approval_id), 0) + 1 AS n FROM approval_request WHERE approval_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'approval_request');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'ops_action', d.n FROM (SELECT COALESCE(MAX(action_id), 0) + 1 AS n FROM ops_action WHERE action_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'ops_action');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'gate_event', d.n FROM (SELECT COALESCE(MAX(gate_event_id), 0) + 1 AS n FROM gate_event WHERE gate_event_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'gate_event');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'agent_token', d.n FROM (SELECT COALESCE(MAX(token_id), 0) + 1 AS n FROM agent_token WHERE token_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'agent_token');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'admin_audit', d.n FROM (SELECT COALESCE(MAX(audit_id), 0) + 1 AS n FROM admin_audit WHERE audit_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'admin_audit');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'clarify_question', d.n FROM (SELECT COALESCE(MAX(question_id), 0) + 1 AS n FROM clarify_question WHERE question_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'clarify_question');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'release_record', d.n FROM (SELECT COALESCE(MAX(release_id), 0) + 1 AS n FROM release_record WHERE release_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'release_record');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'ops_notification', d.n FROM (SELECT COALESCE(MAX(note_id), 0) + 1 AS n FROM ops_notification WHERE note_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'ops_notification');
