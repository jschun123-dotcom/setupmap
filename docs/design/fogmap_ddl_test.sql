-- fogmap_ddl.sql 실행 검증 ③ 위반 시도(SD_03 15-2)
-- 문장마다 앞 줄에 기대를 적음: ok 는 들어가야 함, fail 뒤 이름은 거부돼야 하는 규칙
-- 예시 값은 모두 지어낸 시험 값(달멍 예)

-- expect ok
INSERT INTO common_cell (cell_code, name) VALUES ('C4', '자료와 출처');
-- expect ok
INSERT INTO domain_pack (domain_pack_id, name) VALUES (1, '우주');
-- expect ok
INSERT INTO domain_pack_version (pack_version_id, domain_pack_id, version, changed_at, author, content_ref)
VALUES (1, 1, 'v2', '2026-12-15', 'human:pack-author', 'packs/space/v2');
-- expect ok
INSERT INTO project (project_id, purpose, pack_version_id, created_at) VALUES (1, '우주를 보며 쉬는 서비스', 1, '2026-12-16T10:00');
-- expect fail G1 빈 목적
INSERT INTO project (project_id, purpose, created_at) VALUES (2, '', '2026-12-16T10:00');
-- expect ok
INSERT INTO research_run (run_id, project_id, cell_code, started_at) VALUES ('run-1', 1, 'C4', '2026-12-16T10:29');
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by)
VALUES (1, 'run-1', 1, '관측 자료 찾기', '새 후보 0', '2026-12-16T10:30', 'ai:model(1)');
-- expect fail G3 이유 없는 둘째 판(BR-REC-02)
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by)
VALUES (2, 'run-1', 2, '관측 자료 찾기', '새 후보 0', '2026-12-16T10:40', 'human:requester');
-- expect fail G4 새 판을 처음부터 skipped로 넣기(근거 없이, 이유도 없음. 이유 없는 건너뜀은 아래 #63 검토 1/2 블록)
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason, status)
VALUES (3, 'run-1', 2, '관측 자료 찾기', '새 후보 0', '2026-12-16T10:40', 'ai:model(1)', '사람 없음', 'skipped');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, scope_plan_id)
VALUES ('run-1', 1, 'scope', 'draft', 'ai:model(1)', 'skill', '2026-12-16T10:45', 1);
-- expect fail G4 확정 전 모으기(BR-SCP-03)
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, item_name)
VALUES ('run-1', 2, 'collect', 'candidate', 'ai:model(1)', 'catalog-a', '2026-12-16T10:50', 1, '관측 자료 목록');
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason)
VALUES (4, 'run-1', 2, '관측 자료 찾기', '새 후보 0', '2026-12-16T10:46', 'human:requester', '볼 곳 하나 더함');
-- expect ok
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 4;
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, scope_plan_id, reason)
VALUES ('run-1', 2, 'scope', 'confirmed', 'human:requester', 'screen S2', '2026-12-16T10:46', 4, '볼 곳 하나 더함');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, item_name)
VALUES ('run-1', 3, 'collect', 'candidate', 'ai:model(1)', 'catalog-a', '2026-12-16T10:50', 1, '관측 자료 목록');
-- expect fail seq 빠짐(E_SEQ_GAP)
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, stage)
VALUES ('run-1', 9, 'filter', 'pass', 'rule:topic', 'rule', '2026-12-16T10:52', 1, 1);
-- expect fail 이유 없는 버림(E_NO_REASON)
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, stage)
VALUES ('run-1', 4, 'filter', 'drop', 'rule:topic', 'rule', '2026-12-16T10:52', 1, 1);
-- expect fail 누가 정했나 형식(E_BY)
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, stage)
VALUES ('run-1', 4, 'filter', 'pass', 'someone', 'rule', '2026-12-16T10:52', 1, 1);
-- expect fail 단계에 없는 결과
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no)
VALUES ('run-1', 4, 'read', 'done', 'ai:model(1)', 'url', '2026-12-16T11:00', 1);
-- expect fail G6 읽음 없는 고름(E_PICK_UNREAD)
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, reason)
VALUES ('run-1', 4, 'pick', 'picked', 'human:requester', 'screen S6', '2026-12-16T11:01', 1, '쓸 만함');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no)
VALUES ('run-1', 4, 'read', 'read', 'ai:model(1)', 'https://example.org/a', '2026-12-16T11:05', 1);
-- expect fail G6 이유 없는 고름(BR-SEL-01)
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no)
VALUES ('run-1', 5, 'pick', 'picked', 'human:requester', 'screen S6', '2026-12-16T14:20', 1);
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, reason)
VALUES ('run-1', 5, 'pick', 'picked', 'human:requester', 'screen S6', '2026-12-16T14:20', 1, '쓸 만함');
-- expect fail 사건 고치기
UPDATE run_event SET reason = '바꿈' WHERE run_id = 'run-1' AND seq = 5;
-- expect fail 사건 지우기
DELETE FROM run_event WHERE run_id = 'run-1' AND seq = 5;
-- expect ok
INSERT INTO release_version (release_id, kind, version, created_at) VALUES (1, 'ranker', 'v1', '2026-12-16');
-- expect ok
INSERT INTO release_version (release_id, kind, version, created_at) VALUES (2, 'ranker', 'v2', '2026-12-16');
-- expect fail 판정 점수 1 넘음
INSERT INTO rank_score (run_id, item_no, ranker_release_id, score, scored_at) VALUES ('run-1', 1, 2, 1.5, '2026-12-16');
-- expect ok
INSERT INTO bundle (bundle_id, project_id, run_id, version_no, created_at) VALUES (1, 1, 'run-1', 1, '2026-12-16T15:00');
-- expect fail BR-ENV-04 이유 없는 빼기
INSERT INTO bundle_change (bundle_id, change_no, component_name, action, reason, changed_at)
VALUES (1, 1, '시각화 도구', 'remove', '', '2026-12-16T15:05');
-- (구성은 첫 검사 전에 넣음: 검사 통과 뒤에는 구성을 바꾸지 않음)
-- expect fail 고른 도구가 고름이 아닌 사건(읽음)을 가리킴
INSERT INTO bundle_component (bundle_id, component_no, kind, name, source_grade, pick_run_id, pick_seq)
VALUES (1, 2, 'tool', '관측 자료 목록', 'official', 'run-1', 4);
-- expect ok
INSERT INTO bundle_component (bundle_id, component_no, kind, name, source_grade, pick_run_id, pick_seq)
VALUES (1, 2, 'tool', '관측 자료 목록', 'official', 'run-1', 5);
-- expect ok
INSERT INTO bundle_check (bundle_id, check_no, result, checked_at) VALUES (1, 1, 'pass', '2026-12-16T15:02');
-- expect fail G7 증명 없이 checked(검사는 통과)
UPDATE bundle SET status = 'checked' WHERE bundle_id = 1;
-- expect ok
UPDATE bundle SET proof_snapshot = '{"seen":212}', proof_counted_at = '2026-12-16T15:01' WHERE bundle_id = 1;
-- expect ok
INSERT INTO bundle_check (bundle_id, check_no, result, failed_component, reason, checked_at)
VALUES (1, 2, 'fail', '시각화 도구', '포트 충돌', '2026-12-16T15:10');
-- expect fail G8 마지막 검사 실패인데 checked
UPDATE bundle SET status = 'checked' WHERE bundle_id = 1;
-- expect fail G8 검사 안 된 묶음 받기
INSERT INTO deployment (deployment_id, bundle_id, method, status, deployed_at) VALUES (1, 1, 'download', 'delivered', '2026-12-16T15:20');
-- expect ok
INSERT INTO bundle_check (bundle_id, check_no, result, checked_at) VALUES (1, 3, 'pass', '2026-12-16T15:15');
-- expect ok
UPDATE bundle SET status = 'checked' WHERE bundle_id = 1;
-- expect fail G8 처음부터 checked로 넣기
INSERT INTO bundle (bundle_id, project_id, run_id, version_no, status, proof_snapshot, proof_counted_at, created_at)
VALUES (2, 1, 'run-1', 2, 'checked', '{"seen":212}', '2026-12-16T15:30', '2026-12-16T15:30');
-- expect fail 실패한 웹 배포에 주소
INSERT INTO deployment (deployment_id, bundle_id, method, status, address, fail_reason, deployed_at)
VALUES (1, 1, 'web', 'failed', 'https://env.example', '부품 안 뜸', '2026-12-16T15:20');
-- expect fail G9 실패 이유 없음
INSERT INTO deployment (deployment_id, bundle_id, method, status, deployed_at) VALUES (1, 1, 'web', 'failed', '2026-12-16T15:20');
-- expect ok
INSERT INTO deployment (deployment_id, bundle_id, method, status, address, deployed_at)
VALUES (1, 1, 'web', 'up', 'https://env.example', '2026-12-16T15:21');
-- expect ok
INSERT INTO bundle_check (bundle_id, check_no, result, failed_component, reason, checked_at)
VALUES (1, 4, 'fail', '관측 자료 받는 스크립트', '판 바뀜', '2026-12-16T16:00');
-- expect fail G8 통과 뒤 다시 검사에 실패한 묶음 내려받기
INSERT INTO deployment (deployment_id, bundle_id, method, status, deployed_at) VALUES (2, 1, 'download', 'delivered', '2026-12-16T16:05');
-- expect ok
INSERT INTO release_version (release_id, kind, version, created_at) VALUES (3, 'method', 'm2', '2026-12-16');
-- expect ok
INSERT INTO test_task (task_id, domain_name, purpose, task_source) VALUES (1, '우주', '우주를 보며 쉬는 서비스', 'task-file');
-- expect fail G10 미완료 시험에 점수
INSERT INTO test_result (release_id, task_id, run_no, completed, score, ran_at) VALUES (3, 1, 1, 0, 0.5, '2026-12-16');
-- expect ok
INSERT INTO test_result (release_id, task_id, run_no, completed, ran_at) VALUES (3, 1, 1, 0, '2026-12-16');
-- expect fail G10 미완료가 있는데 통과 판정
INSERT INTO gate_result (release_id, result, decided_at) VALUES (3, 'pass', '2026-12-16');
-- expect ok
INSERT INTO release_version (release_id, kind, version, created_at) VALUES (4, 'method', 'm3', '2026-12-16');
-- expect ok
INSERT INTO test_result (release_id, task_id, run_no, completed, score, ran_at) VALUES (4, 1, 1, 1, 0.4, '2026-12-16');
-- expect fail BR-GATE-02 이유 없는 탈락
INSERT INTO gate_result (release_id, result, decided_at) VALUES (4, 'reject', '2026-12-16');
-- expect ok
INSERT INTO gate_result (release_id, result, failed_gate, reason, decided_at) VALUES (4, 'reject', 2, '이전 판보다 낫지 않음', '2026-12-16');
-- expect fail G11 판정 없는 판을 champion
INSERT INTO champion (kind, release_id, moved_at) VALUES ('method', 3, '2026-12-16');
-- expect fail 게이트 이름
INSERT INTO gate_event (gate_event_id, gate_code, target_type, target_id, reason, occurred_at) VALUES (1, 'G99', 'project', '1', 'x', '2026-12-16');
-- expect fail 해제 시각만 있고 해제한 쪽 없음
INSERT INTO gate_event (gate_event_id, gate_code, target_type, target_id, reason, occurred_at, cleared_at)
VALUES (1, 'G5', 'research_run', 'run-1', '기록 문제', '2026-12-16', '2026-12-16');
-- expect ok
INSERT INTO gate_event (gate_event_id, gate_code, target_type, target_id, reason, occurred_at) VALUES (1, 'G5', 'research_run', 'run-1', '기록 문제', '2026-12-16');
-- expect fail 없는 조사를 가리키는 범위안(외래키)
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by)
VALUES (9, 'run-99', 1, '관측 자료 찾기', 'x', '2026-12-16', 'ai:model(1)');
-- expect ok
INSERT INTO project (project_id, purpose, created_at) VALUES (3, '다른 프로젝트', '2026-12-16T17:00');
-- expect ok
INSERT INTO research_run (run_id, project_id, cell_code, started_at) VALUES ('run-3', 3, 'C4', '2026-12-16T17:00');
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by)
VALUES (10, 'run-3', 1, '관측 자료 찾기', '새 후보 0', '2026-12-16T17:01', 'human:requester');
-- expect ok
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 10;
-- expect ok
INSERT INTO research_run (run_id, project_id, cell_code, started_at) VALUES ('run-2', 1, 'C4', '2026-12-16T17:02');
-- expect fail G4 다른 조사(다른 프로젝트)의 확정 범위안을 가리키는 범위안 사건
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, scope_plan_id)
VALUES ('run-2', 1, 'scope', 'confirmed', 'human:requester', 'screen S2', '2026-12-16T17:03', 10);
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason)
VALUES (5, 'run-1', 3, '관측 자료 찾기', '새 후보 0', '2026-12-16T17:04', 'human:requester', '칸 하나 더 봄');
-- expect fail G4 새 판(초안)이 생긴 뒤 옛 확정 판으로 모으기
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, item_name)
VALUES ('run-1', 6, 'collect', 'candidate', 'ai:model(1)', 'catalog-a', '2026-12-16T17:05', 2, '두 번째 후보');
-- expect rows 1 고른 것 목록에 run-1 항목 1이 있음
SELECT * FROM v_pick_current WHERE run_id = 'run-1' AND item_no = 1;
-- expect fail 이유 없는 고름 빼기(BR-SEL-01)
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no)
VALUES ('run-1', 6, 'pick', 'unpicked', 'human:requester', 'screen S6', '2026-12-16T17:10', 1);
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, reason)
VALUES ('run-1', 6, 'pick', 'unpicked', 'human:requester', 'screen S6', '2026-12-16T17:10', 1, '다른 도구로 바꿈');
-- expect rows 0 빼고 나면 고른 것 목록에서 빠짐(UC07 A3)
SELECT * FROM v_pick_current WHERE run_id = 'run-1' AND item_no = 1;
-- expect fail 묶음과 조사 기록의 프로젝트가 다름
INSERT INTO bundle (bundle_id, project_id, run_id, version_no, created_at) VALUES (3, 3, 'run-1', 1, '2026-12-16T17:20');
-- expect ok
INSERT INTO bundle (bundle_id, project_id, run_id, version_no, created_at) VALUES (4, 1, 'run-2', 3, '2026-12-16T17:21');
-- expect fail 고른 도구가 다른 조사의 고름 사건을 가리킴
INSERT INTO bundle_component (bundle_id, component_no, kind, name, source_grade, pick_run_id, pick_seq)
VALUES (4, 1, 'tool', '관측 자료 목록', 'official', 'run-1', 5);
-- expect ok
INSERT INTO release_version (release_id, kind, version, created_at) VALUES (5, 'method', 'm4', '2026-12-16');
-- expect fail G10 시험 결과가 한 건도 없는 판을 통과 판정
INSERT INTO gate_result (release_id, result, decided_at) VALUES (5, 'pass', '2026-12-16');
-- expect fail G11 시험 없는 판을 champion
INSERT INTO champion (kind, release_id, moved_at) VALUES ('method', 5, '2026-12-16');
-- expect ok
INSERT INTO gate_result (release_id, result, decided_at) VALUES (3, 'incomplete', '2026-12-16');
-- expect fail G10 미완료 판정을 나중에 통과로 바꾸기
UPDATE gate_result SET result = 'pass' WHERE release_id = 3;
-- ===== 검토 반영 2/2: 넣은 뒤 연결값을 바꿔 빠져나가는 길 =====
-- expect fail 묶음의 조사 기록 바꾸기(계보 우회, 같은 프로젝트의 다른 조사)
UPDATE bundle SET run_id = 'run-2' WHERE bundle_id = 1;
-- expect fail 묶음의 프로젝트 바꾸기
UPDATE bundle SET project_id = 3 WHERE bundle_id = 4;
-- expect ok
INSERT INTO bundle_component (bundle_id, component_no, kind, name, source_grade) VALUES (4, 1, 'guide', '사용 안내', 'official');
-- expect fail 구성의 고름 참조를 다른 조사의 고름 사건으로 바꾸기
UPDATE bundle_component SET pick_run_id = 'run-1', pick_seq = 5 WHERE bundle_id = 4 AND component_no = 1;
-- expect fail 구성을 다른 묶음으로 옮기기
UPDATE bundle_component SET bundle_id = 1, component_no = 9 WHERE bundle_id = 4 AND component_no = 1;
-- expect fail 받기의 묶음을 검사 안 된 묶음으로 바꾸기
UPDATE deployment SET bundle_id = 4 WHERE deployment_id = 1;
-- expect ok
UPDATE deployment SET status = 'removed', address = NULL WHERE deployment_id = 1;
-- ===== 검토 반영 2/2: 검사 통과 뒤 구성 바꾸기 =====
-- expect fail 검사 통과(묶음 1) 뒤 구성 더하기
INSERT INTO bundle_component (bundle_id, component_no, kind, name, source_grade) VALUES (1, 3, 'tool', '새 시각화 도구', 'community');
-- expect fail 검사 통과 뒤 구성 바꾸기(이름·판)
UPDATE bundle_component SET name = '다른 도구', version = '9.9' WHERE bundle_id = 1 AND component_no = 2;
-- expect fail 검사 통과 뒤 구성 빼기
DELETE FROM bundle_component WHERE bundle_id = 1 AND component_no = 2;
-- expect fail 실패한 검사를 통과로 고치기
UPDATE bundle_check SET result = 'pass', failed_component = NULL, reason = NULL WHERE bundle_id = 1 AND check_no = 4;
-- expect fail 마지막 실패 검사 지우기
DELETE FROM bundle_check WHERE bundle_id = 1 AND check_no = 4;
-- expect ok
INSERT INTO bundle_check (bundle_id, check_no, result, failed_component, reason, checked_at)
VALUES (4, 1, 'fail', '사용 안내', '파일 없음', '2026-12-16T17:30');
-- expect ok
INSERT INTO bundle_component (bundle_id, component_no, kind, name, source_grade) VALUES (4, 2, 'tool', '관측 자료 받는 스크립트', 'official');
-- expect ok
INSERT INTO bundle_check (bundle_id, check_no, result, checked_at) VALUES (4, 2, 'pass', '2026-12-16T17:40');
-- expect fail 통과한 검사 뒤 구성 더하고 그 통과로 받으려 함
INSERT INTO bundle_component (bundle_id, component_no, kind, name, source_grade) VALUES (4, 3, 'tool', '검사 안 한 도구', 'unverified');
-- expect ok
INSERT INTO bundle (bundle_id, project_id, run_id, version_no, created_at) VALUES (5, 1, 'run-2', 4, '2026-12-16T17:50');
-- expect ok
INSERT INTO bundle_component (bundle_id, component_no, kind, name, source_grade) VALUES (5, 1, 'tool', '검사 안 한 도구', 'unverified');
-- expect fail 새 판은 다시 검사하기 전에는 checked가 아님
UPDATE bundle SET status = 'checked', proof_snapshot = '{"seen":1}', proof_counted_at = '2026-12-16T17:51' WHERE bundle_id = 5;
-- ===== 검토 반영 2/2: 판정 행의 판 번호 바꾸기 =====
-- expect ok
INSERT INTO release_version (release_id, kind, version, created_at) VALUES (6, 'method', 'm5', '2026-12-16');
-- expect ok
INSERT INTO test_result (release_id, task_id, run_no, completed, score, ran_at) VALUES (6, 1, 1, 1, 0.7, '2026-12-16');
-- expect ok
INSERT INTO gate_result (release_id, result, decided_at) VALUES (6, 'pass', '2026-12-16');
-- expect fail 통과 행의 판 번호를 시험 없는 판으로 바꾸기(G10·G11 우회)
UPDATE gate_result SET release_id = 5 WHERE release_id = 6;
-- expect fail G11 판 번호를 바꾸지 못해 시험 없는 판은 여전히 champion 안 됨
INSERT INTO champion (kind, release_id, moved_at) VALUES ('method', 5, '2026-12-16');
-- expect ok
INSERT INTO champion (kind, release_id, moved_at) VALUES ('method', 6, '2026-12-16');
-- expect fail 미완료 판정 행의 판 번호 바꾸기
UPDATE gate_result SET release_id = 5 WHERE release_id = 3;
-- expect fail champion이 가리키는 통과 판정을 탈락으로 바꾸기
UPDATE gate_result SET result = 'reject', failed_gate = 1, reason = '다시 봄' WHERE release_id = 6;
-- expect fail 통과 판정 지우기
DELETE FROM gate_result WHERE release_id = 6;
-- ===== 검토 반영 2/2: 같은 종류(넣을 때만 검사하고 나중에 바꾸면 빠져나감) =====
-- expect fail G4 조사의 프로젝트 바꾸기(범위안 사건 검사 우회)
UPDATE research_run SET project_id = 3 WHERE run_id = 'run-2';
-- expect ok
UPDATE research_run SET ended_at = '2026-12-16T18:00' WHERE run_id = 'run-2';
-- expect fail BR-REC-01 확정 범위안 판의 멈출 기준 고치기
UPDATE scope_plan SET stop_rule = '후보 100개' WHERE scope_plan_id = 4;
-- expect fail G4 확정 범위안을 초안으로 되돌리기
UPDATE scope_plan SET status = 'draft' WHERE scope_plan_id = 4;
-- expect fail G4 확정 범위안에 볼 곳 더하기
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (4, 'source', 1, '나중에 더한 볼 곳');
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (5, 'source', 1, '초안의 볼 곳');
-- expect ok
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 5;
-- expect fail G4 확정 뒤 볼 곳 바꾸기
UPDATE scope_plan_list SET value = '바꾼 볼 곳' WHERE scope_plan_id = 5 AND kind = 'source' AND position = 1;
-- expect fail G4 확정 뒤 볼 곳 빼기
DELETE FROM scope_plan_list WHERE scope_plan_id = 5 AND kind = 'source' AND position = 1;
-- expect ok
UPDATE scope_plan SET status = 'replaced' WHERE scope_plan_id = 4;
-- expect fail G10 통과 판정 뒤 시험 결과 더하기(미완료)
INSERT INTO test_result (release_id, task_id, run_no, completed, ran_at) VALUES (6, 1, 2, 0, '2026-12-16');
-- expect fail G10 통과 판정 뒤 시험을 미완료로 바꾸기
UPDATE test_result SET completed = 0, score = NULL WHERE release_id = 6;
-- expect fail G10 통과 판정 뒤 시험 결과 지우기
DELETE FROM test_result WHERE release_id = 6;
-- expect fail G10 미완료 시험을 통과한 판으로 옮기기
UPDATE test_result SET release_id = 6, run_no = 3 WHERE release_id = 3;
-- expect ok
INSERT INTO test_result (release_id, task_id, run_no, completed, score, ran_at) VALUES (3, 1, 2, 1, 0.6, '2026-12-16');
-- expect fail G8 거둔 받기를 마지막 검사가 실패인 묶음으로 다시 띄우기
UPDATE deployment SET status = 'up', address = 'https://env.example' WHERE deployment_id = 1;
-- ===== 검토 반영 3번째: 이미 있는 키로 다시 넣어 바꿔치기(INSERT OR REPLACE) =====
-- (SQLite는 recursive_triggers가 꺼져 있으면 REPLACE가 지우는 행에 DELETE 트리거를 돌리지 않음)
-- expect fail G10·G11 champion 판의 통과 판정을 다시 넣어 미완료로 바꿔치기
INSERT OR REPLACE INTO gate_result (release_id, result, decided_at) VALUES (6, 'incomplete', '2026-12-17');
-- expect fail G11 탈락 판정을 다시 넣어 미완료로 바꿔치기
INSERT OR REPLACE INTO gate_result (release_id, result, decided_at) VALUES (4, 'incomplete', '2026-12-17');
-- expect fail G10 미완료 판정을 다시 넣기(바꾸려면 UPDATE로, 그때 판정 검사를 다시 거침)
INSERT OR REPLACE INTO gate_result (release_id, result, decided_at) VALUES (3, 'incomplete', '2026-12-17');
-- expect fail G8 실패한 검사를 다시 넣어 통과로 바꿔치기
INSERT OR REPLACE INTO bundle_check (bundle_id, check_no, result, checked_at) VALUES (1, 4, 'pass', '2026-12-17');
-- expect fail G8 통과한 검사를 다시 넣어 실패로 바꿔 구성 고정 풀기
INSERT OR REPLACE INTO bundle_check (bundle_id, check_no, result, failed_component, reason, checked_at)
VALUES (4, 2, 'fail', '관측 자료 받는 스크립트', '다시 넣음', '2026-12-17');
-- expect fail 사건을 다시 넣어 바꿔치기
INSERT OR REPLACE INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, reason)
VALUES ('run-1', 5, 'pick', 'picked', 'human:requester', 'screen S6', '2026-12-17', 1, '바꿈');
-- expect fail G4 조사를 다시 넣어 프로젝트 바꿔치기
INSERT OR REPLACE INTO research_run (run_id, project_id, cell_code, started_at) VALUES ('run-2', 3, 'C4', '2026-12-17');
-- expect fail BR-REC-01 확정 범위안 판을 다시 넣어 멈출 기준 바꿔치기
INSERT OR REPLACE INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason, status)
VALUES (5, 'run-1', 3, '관측 자료 찾기', '후보 100개', '2026-12-17', 'human:requester', '칸 하나 더 봄', 'confirmed');
-- expect fail BR-REC-01 다른 번호로 같은 판(조사·판 번호)을 다시 넣어 바꿔치기
INSERT OR REPLACE INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason, status)
VALUES (11, 'run-1', 3, '관측 자료 찾기', '후보 100개', '2026-12-17', 'human:requester', '칸 하나 더 봄', 'confirmed');
-- expect fail G4 확정 범위안의 볼 곳을 다시 넣어 바꿔치기
INSERT OR REPLACE INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (5, 'source', 1, '바꾼 볼 곳');
-- expect fail BR-ENV-02 묶음을 다시 넣어 조사 기록 바꿔치기
INSERT OR REPLACE INTO bundle (bundle_id, project_id, run_id, version_no, created_at) VALUES (1, 1, 'run-2', 1, '2026-12-17');
-- expect fail BR-ENV-02 다른 번호로 같은 판(프로젝트·판 번호)의 묶음을 다시 넣어 바꿔치기
INSERT OR REPLACE INTO bundle (bundle_id, project_id, run_id, version_no, created_at) VALUES (6, 1, 'run-2', 3, '2026-12-17');
-- expect fail G8 검사 통과 뒤 구성을 다시 넣어 바꿔치기
INSERT OR REPLACE INTO bundle_component (bundle_id, component_no, kind, name, source_grade) VALUES (1, 2, 'tool', '다른 도구', 'community');
-- expect fail G8 받기를 다시 넣어 바꿔치기
INSERT OR REPLACE INTO deployment (deployment_id, bundle_id, method, status, fail_reason, deployed_at)
VALUES (1, 1, 'web', 'failed', '다시 넣음', '2026-12-17');
-- expect fail G10 시험 결과를 다시 넣어 바꿔치기(판정 전에도 다시 넣기로 바꾸지 않음, UPDATE로)
INSERT OR REPLACE INTO test_result (release_id, task_id, run_no, completed, score, ran_at) VALUES (3, 1, 1, 1, 0.9, '2026-12-17');
-- expect rows 1 champion 판의 통과 판정이 그대로 있음
SELECT * FROM gate_result WHERE release_id = 6 AND result = 'pass';
-- expect rows 1 마지막 실패 검사가 그대로 있음
SELECT * FROM bundle_check WHERE bundle_id = 1 AND check_no = 4 AND result = 'fail';
-- ===== 이슈 #63: 범위안 판 줄기는 조사 단위(PR #61 안 맞는 곳 2번, 결정 019) =====
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by)
VALUES (12, 'run-2', 1, '관측 자료 찾기', '새 후보 0', '2026-12-16T18:10', 'human:other');
-- expect ok
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 12;
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, scope_plan_id)
VALUES ('run-2', 1, 'scope', 'confirmed', 'human:other', 'screen S2', '2026-12-16T18:10', 12);
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, item_name)
VALUES ('run-2', 2, 'collect', 'candidate', 'ai:model(1)', 'catalog-b', '2026-12-16T18:11', 1, '다른 사람의 첫 후보');
-- expect rows 2 같은 프로젝트·칸에 조사마다 지금 판이 하나씩(run-1 판 3, run-2 판 1)
SELECT * FROM v_scope_current WHERE project_id = 1 AND cell_code = 'C4';
-- expect fail G3 같은 조사 안 둘째 판은 여전히 이유 필수(BR-REC-02)
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by)
VALUES (13, 'run-2', 2, '관측 자료 찾기', '새 후보 0', '2026-12-16T18:20', 'human:other');
-- expect fail BR-REC-01 범위안 판을 다른 조사로 옮기기
UPDATE scope_plan SET run_id = 'run-1' WHERE scope_plan_id = 12;
-- ===== 이슈 #63: 범위안 목적, 같은 원천 표시, 다시 세지 못한 숫자(PR #61 안 맞는 곳 4·5번) =====
-- expect fail 범위안 목적이 빈 글
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason)
VALUES (14, 'run-3', 2, '', '새 후보 0', '2026-12-16T18:30', 'ai:model(1)', '볼 곳 더함');
-- expect fail 범위안 목적 없음(기록 plan.purpose는 필수)
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, stop_rule, written_at, written_by, change_reason)
VALUES (14, 'run-3', 2, '새 후보 0', '2026-12-16T18:30', 'ai:model(1)', '볼 곳 더함');
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason, not_reproduced)
VALUES (14, 'run-3', 2, '다른 사람이 본 관측 자료', '새 후보 0', '2026-12-16T18:30', 'ai:model(1)', '볼 곳 더함', '읽기 37개는 어느 항목인지 미확인');
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (14, 'verify', 1, 'list-a');
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (14, 'same_origin', 1, 'list-a');
-- expect fail 같은 원천 표시가 그 판의 검증 목록에 없는 이름
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (14, 'same_origin', 2, 'list-z');
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason)
VALUES (15, 'run-2', 2, '관측 자료 찾기', '새 후보 0', '2026-12-16T18:40', 'human:other', '볼 곳 더함');
-- expect fail 같은 원천 표시가 다른 판(다른 조사)의 검증 목록 이름(초안 판, 판마다 따로)
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (15, 'same_origin', 1, 'list-a');
-- expect rows 1 다시 세지 못한 숫자 글이 판에 남음
SELECT * FROM scope_plan WHERE scope_plan_id = 14 AND not_reproduced IS NOT NULL;
-- expect fail BR-REC-01 확정 범위안의 목적 고치기
UPDATE scope_plan SET purpose = '다른 목적' WHERE scope_plan_id = 12;
-- expect fail BR-REC-01 범위안의 다시 세지 못한 숫자 글 고치기(초안이어도 판 내용은 고치지 않음)
UPDATE scope_plan SET not_reproduced = '다 셈' WHERE scope_plan_id = 14;
-- ===== 이슈 #63: 맡긴 순서와 읽은 순서를 다른 칸으로(PR #61 안 맞는 곳 7번) =====
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, worker, assign_order)
VALUES ('run-2', 3, 'assign', 'assigned', 'rule:split', 'read_index', '2026-12-16T18:50', 1, '하위 에이전트 1', 0);
-- expect fail 맡긴 순서를 읽음 사건에
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, assign_order)
VALUES ('run-2', 4, 'read', 'read', 'ai:model(1)', 'https://example.org/b', '2026-12-16T18:55', 1, 0);
-- expect fail 읽은 순서를 맡김 사건에
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, worker, read_order)
VALUES ('run-2', 4, 'assign', 'assigned', 'rule:split', 'read_index', '2026-12-16T18:55', 1, '하위 에이전트 1', 0);
-- expect fail 음수 순서
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, read_order)
VALUES ('run-2', 4, 'read', 'read', 'ai:model(1)', 'https://example.org/b', '2026-12-16T18:55', 1, -1);
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, read_order)
VALUES ('run-2', 4, 'read', 'read', 'ai:model(1)', 'https://example.org/b', '2026-12-16T18:55', 1, 0);
-- expect rows 1 맡긴 순서와 읽은 순서가 각자 칸에 남음
SELECT * FROM run_event a JOIN run_event r ON r.run_id = a.run_id AND r.item_no = a.item_no
WHERE a.run_id = 'run-2' AND a.step = 'assign' AND a.assign_order = 0 AND a.read_order IS NULL
  AND r.step = 'read' AND r.read_order = 0 AND r.assign_order IS NULL;
-- ===== 이슈 #63: 고른 것의 자리(slot, PR #62 기록 형식, 값은 record.py SLOTS) =====
-- expect fail 자리 값이 네 자리 밖
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, reason, slot)
VALUES ('run-2', 5, 'pick', 'picked', 'human:other', 'screen S6', '2026-12-16T19:00', 1, '같은 일에 쓴 사례', 'model');
-- expect fail 자리를 고름이 아닌 사건(판정)에
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, useful, slot)
VALUES ('run-2', 5, 'judge', 'A', 'ai:model(1)', 'https://example.org/b', '2026-12-16T19:00', 1, 1, 'data');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, reason, slot)
VALUES ('run-2', 5, 'pick', 'picked', 'human:other', 'screen S6', '2026-12-16T19:00', 1, '같은 일에 쓴 사례', 'method');
-- expect rows 1 지금 고른 것에 자리가 함께 나옴
SELECT * FROM v_pick_current WHERE run_id = 'run-2' AND item_no = 1 AND slot = 'method';
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, reason)
VALUES ('run-2', 6, 'pick', 'picked', 'human:other', 'screen S6', '2026-12-16T19:05', 1, '자리를 적기 전 기록처럼');
-- expect rows 1 자리를 적지 않은 고름도 들어가고 지금 고른 것의 자리는 마지막 고름의 것(없음)
SELECT * FROM v_pick_current WHERE run_id = 'run-2' AND item_no = 1 AND slot IS NULL;
-- ===== 이슈 #63 검토 반영 1/2 =====
-- 지적 2: 새 판의 처음 상태와 확정·건너뜀 근거
-- expect fail G4 AI가 새 판을 처음부터 confirmed로 넣기
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason, status)
VALUES (19, 'run-2', 3, '관측 자료 찾기', '새 후보 0', '2026-12-16T19:10', 'ai:model(1)', '스스로 바꿈', 'confirmed');
-- expect fail G4 사람이 적은 판도 처음부터 confirmed로는 넣지 않음(넣은 뒤 상태를 바꿈)
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason, status)
VALUES (19, 'run-2', 3, '관측 자료 찾기', '새 후보 0', '2026-12-16T19:10', 'human:other', '볼 곳 더함', 'confirmed');
-- expect ok
INSERT INTO research_run (run_id, project_id, cell_code, started_at) VALUES ('run-5', 1, 'C4', '2026-12-16T19:20');
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by)
VALUES (20, 'run-5', 1, '관측 자료 찾기', '새 후보 0', '2026-12-16T19:20', 'ai:model(1)');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, scope_plan_id)
VALUES ('run-5', 1, 'scope', 'written', 'ai:model(1)', 'skill', '2026-12-16T19:20', 20);
-- expect fail G4 확정 근거 없이 AI 판을 확정
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 20;
-- expect fail G4 건너뜀 근거 없이 건너뜀
UPDATE scope_plan SET status = 'skipped', status_reason = '사람 없음' WHERE scope_plan_id = 20;
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, reason)
VALUES ('run-5', 2, 'human', 'scope-unconfirmed', 'ai:model(1)', '지시문', '2026-12-16T19:21', '사람이 자리에 없음');
-- expect fail G4 건너뜀 사건(사람 확인이 아님)으로 확정
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 20;
-- expect fail 건너뜀에 이유 없음(BR-SCP-04, 근거 사건은 있음)
UPDATE scope_plan SET status = 'skipped' WHERE scope_plan_id = 20;
-- expect ok
UPDATE scope_plan SET status = 'skipped', status_reason = '사람이 자리에 없음' WHERE scope_plan_id = 20;
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, item_name)
VALUES ('run-5', 3, 'collect', 'candidate', 'ai:model(1)', 'catalog-c', '2026-12-16T19:22', 1, '건너뜀 뒤 후보');
-- expect ok
INSERT INTO research_run (run_id, project_id, cell_code, started_at) VALUES ('run-6', 1, 'C4', '2026-12-16T19:30');
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by)
VALUES (21, 'run-6', 1, '관측 자료 찾기', '새 후보 0', '2026-12-16T19:30', 'ai:model(1)');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, scope_plan_id)
VALUES ('run-6', 1, 'scope', 'written', 'ai:model(1)', 'skill', '2026-12-16T19:30', 21);
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, quote)
VALUES ('run-6', 2, 'human', 'asked', 'ai:총괄(지시문)', '지시문', '2026-12-16T19:31', '그대로 진행');
-- expect fail G4 사람이 아닌 지시문(by ai:)으로 확정
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 21;
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, quote)
VALUES ('run-6', 3, 'human', 'scope-ok', 'human:requester', '대화', '2026-12-16T19:32', '네');
-- expect fail G4 범위안 바로 다음이 아닌 늦은 사람 확인으로 확정(PR #66과 같은 "바로 다음")
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 21;
-- expect fail G4 근거 없이 초안인 채 모으기
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, item_name)
VALUES ('run-6', 4, 'collect', 'candidate', 'ai:model(1)', 'catalog-c', '2026-12-16T19:33', 1, '초안 뒤 후보');
-- expect ok
INSERT INTO research_run (run_id, project_id, cell_code, started_at) VALUES ('run-7', 1, 'C4', '2026-12-16T19:40');
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by)
VALUES (22, 'run-7', 1, '관측 자료 찾기', '새 후보 0', '2026-12-16T19:40', 'ai:model(1)');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, scope_plan_id)
VALUES ('run-7', 1, 'scope', 'written', 'ai:model(1)', 'skill', '2026-12-16T19:40', 22);
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, quote)
VALUES ('run-7', 2, 'human', 'scope-ok', 'human:requester', '대화', '2026-12-16T19:41', '네 그렇게 해 주세요');
-- expect ok
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 22;
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, item_name)
VALUES ('run-7', 3, 'collect', 'candidate', 'ai:model(1)', 'catalog-c', '2026-12-16T19:42', 1, '확인 뒤 후보');
-- 지적 1: 같은 원천 표시를 초안에서 고치거나 검증 목록을 빼고 확정
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason)
VALUES (23, 'run-7', 2, '관측 자료 찾기', '새 후보 0', '2026-12-16T19:50', 'human:requester', '검증 목록 더함');
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (23, 'verify', 1, 'list-l');
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (23, 'same_origin', 1, 'list-l');
-- expect ok
UPDATE scope_plan_list SET value = 'list-m' WHERE scope_plan_id = 23 AND kind = 'same_origin';
-- expect fail 같은 원천 표시를 초안에서 없는 이름으로 고친 뒤 확정
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 23;
-- expect ok
UPDATE scope_plan_list SET value = 'list-l' WHERE scope_plan_id = 23 AND kind = 'same_origin';
-- expect ok
DELETE FROM scope_plan_list WHERE scope_plan_id = 23 AND kind = 'verify';
-- expect fail 검증 목록을 빼고 같은 원천 표시만 남긴 채 확정
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 23;
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (23, 'verify', 1, 'list-l');
-- expect ok
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 23;
-- 지적 3: 판 번호는 조사마다 1부터 빠짐없이
-- expect ok
INSERT INTO research_run (run_id, project_id, cell_code, started_at) VALUES ('run-8', 1, 'C4', '2026-12-16T20:00');
-- expect fail G3 첫 판을 3번으로
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason)
VALUES (24, 'run-8', 3, '관측 자료 찾기', '새 후보 0', '2026-12-16T20:00', 'human:requester', '처음');
-- expect fail G3 판 번호 건너뛰기(run-7은 판 2까지, 4로)
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason)
VALUES (24, 'run-7', 4, '관측 자료 찾기', '새 후보 0', '2026-12-16T20:01', 'human:requester', '건너뜀');
-- expect fail G3 판 번호가 정수가 아님
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by)
VALUES (24, 'run-8', 1.5, '관측 자료 찾기', '새 후보 0', '2026-12-16T20:02', 'human:requester');
-- expect rows 1 고친 횟수는 판 번호 − 1(run-7: 판 2, 고친 횟수 1)
SELECT * FROM v_scope_current WHERE run_id = 'run-7' AND version_no = 2 AND times_changed = 1;
-- 지적 4: 두 순서는 정수만
-- expect fail 맡긴 순서가 소수
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, worker, assign_order)
VALUES ('run-7', 4, 'assign', 'assigned', 'rule:split', 'read_index', '2026-12-16T20:10', 1, '하위 에이전트 1', 1.5);
-- expect fail 맡긴 순서가 글
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, worker, assign_order)
VALUES ('run-7', 4, 'assign', 'assigned', 'rule:split', 'read_index', '2026-12-16T20:10', 1, '하위 에이전트 1', 'first');
-- expect fail 읽은 순서가 소수
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, read_order)
VALUES ('run-7', 4, 'read', 'read', 'ai:model(1)', 'https://example.org/c', '2026-12-16T20:11', 1, 2.5);
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, worker, assign_order)
VALUES ('run-7', 4, 'assign', 'assigned', 'rule:split', 'read_index', '2026-12-16T20:10', 1, '하위 에이전트 1', 3);
-- 지적 5: 판 옮기기 금지를 UNIQUE와 겹치지 않는 조사(판이 없는 run-8)로 시험
-- expect fail BR-REC-01 범위안 판을 판이 없는 다른 조사로 옮기기
UPDATE scope_plan SET run_id = 'run-8' WHERE scope_plan_id = 12;
-- 지적 6: 같은 프로젝트·같은 칸의 다른 조사의 확정 판
-- expect fail G4 run-2의 범위안 사건이 같은 칸 run-1의 확정 판을 가리킴
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, scope_plan_id)
VALUES ('run-2', 7, 'scope', 'written', 'human:other', 'screen S2', '2026-12-16T20:20', 4);
-- 검토가 짚은 것: 없는 프로젝트를 가리키는 조사(외래키)
-- expect fail 없는 프로젝트를 가리키는 조사(외래키)
INSERT INTO research_run (run_id, project_id, cell_code, started_at) VALUES ('run-9', 99, 'C4', '2026-12-16T20:30');
-- 검토 반영 2/2(PR #64 2번째 검토 높음): 사람 확인 사건이 남은 뒤 그 판의 목록 바꾸기. 바꾸려면 새 판
-- expect ok
INSERT INTO research_run (run_id, project_id, cell_code, started_at) VALUES ('run-10', 1, 'C4', '2026-12-16T21:00');
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by)
VALUES (30, 'run-10', 1, '관측 자료 찾기', '새 후보 0', '2026-12-16T21:00', 'ai:model(1)');
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (30, 'source', 1, '보여 준 볼 곳');
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (30, 'verify', 1, 'list-p');
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (30, 'same_origin', 1, 'list-p');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, scope_plan_id)
VALUES ('run-10', 1, 'scope', 'written', 'ai:model(1)', 'skill', '2026-12-16T21:00', 30);
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (30, 'source', 2, '확인 전에 더한 볼 곳');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, quote)
VALUES ('run-10', 2, 'human', 'scope-ok', 'human:requester', '대화', '2026-12-16T21:01', '네 그렇게 해 주세요');
-- expect fail G4 사람 확인 뒤 볼 곳 더하기(초안이어도)
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (30, 'source', 3, '확인 뒤 더한 볼 곳');
-- expect fail G4 사람 확인 뒤 볼 곳 바꾸기
UPDATE scope_plan_list SET value = '바꾼 볼 곳' WHERE scope_plan_id = 30 AND kind = 'source' AND position = 1;
-- expect fail G4 사람 확인 뒤 볼 곳 빼기
DELETE FROM scope_plan_list WHERE scope_plan_id = 30 AND kind = 'source' AND position = 2;
-- expect fail G4 사람 확인 뒤 검증 목록 더하기
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (30, 'verify', 2, 'list-q');
-- expect fail G4 사람 확인 뒤 검증 목록 이름 바꾸기
UPDATE scope_plan_list SET value = 'list-q' WHERE scope_plan_id = 30 AND kind = 'verify';
-- expect fail G4 사람 확인 뒤 같은 원천 표시 빼기
DELETE FROM scope_plan_list WHERE scope_plan_id = 30 AND kind = 'same_origin';
-- expect fail G4 사람 확인 뒤 같은 원천 표시 더하기
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (30, 'same_origin', 2, 'list-p');
-- expect ok
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 30;
-- expect rows 1 확정된 판 30의 목록은 사람이 본 그대로(볼 곳 둘, 검증 목록·같은 원천 표시 list-p)
SELECT 1 FROM scope_plan_list WHERE scope_plan_id = 30 GROUP BY scope_plan_id HAVING COUNT(*) = 4
  AND SUM(kind = 'source' AND value IN ('보여 준 볼 곳', '확인 전에 더한 볼 곳')) = 2
  AND SUM(kind IN ('verify', 'same_origin') AND value = 'list-p') = 2;
-- 바꾸려면 새 판: 새 판(draft)의 목록은 확인 전에 넣고 고칠 수 있음
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by, change_reason)
VALUES (31, 'run-10', 2, '관측 자료 찾기', '새 후보 0', '2026-12-16T21:10', 'ai:model(1)', '확인 뒤 볼 곳 더함');
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (31, 'source', 1, '확인 뒤 더한 볼 곳');
-- expect ok
UPDATE scope_plan_list SET value = '확인 뒤 더한 볼 곳(고침)' WHERE scope_plan_id = 31 AND kind = 'source';
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, scope_plan_id)
VALUES ('run-10', 3, 'scope', 'written', 'ai:model(1)', 'skill', '2026-12-16T21:10', 31);
-- 같은 종류(근거 사건 뒤 목록 바꾸기): 확인 건너뜀 사건 뒤에도 같음
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, reason)
VALUES ('run-10', 4, 'human', 'scope-unconfirmed', 'ai:model(1)', '지시문', '2026-12-16T21:11', '사람이 자리에 없음');
-- expect fail G4 확인 건너뜀 뒤 볼 곳 더하기
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (31, 'source', 2, '건너뜀 뒤 더한 볼 곳');
-- expect fail G4 확인 건너뜀 뒤 볼 곳 바꾸기
UPDATE scope_plan_list SET value = '건너뜀 뒤 바꾼 볼 곳' WHERE scope_plan_id = 31 AND kind = 'source';
-- expect ok
UPDATE scope_plan SET status = 'replaced' WHERE scope_plan_id = 30;
-- expect ok
UPDATE scope_plan SET status = 'skipped', status_reason = '사람이 자리에 없음' WHERE scope_plan_id = 31;

-- ===== 이슈 #89: 검색어(query), 사람의 추가 지시(directive·value, 범위안 query·recheck), 설치 대상 확인(target) =====
-- 거부 기대의 설명 첫 낱말은 막아야 할 규칙 이름(tests/test_ddl.py가 그 규칙에 막혔는지도 봄)
-- expect ok
INSERT INTO research_run (run_id, project_id, cell_code, started_at) VALUES ('run-11', 1, 'C4', '2026-12-16T22:00');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, value)
VALUES ('run-11', 1, 'directive', 'add-query', 'human:requester', '지시.json', '2026-12-16T22:00', 'space image API license');
-- expect fail chk_ev_directive_by 사람이 아닌 추가 지시(기록 검사 E_DIRECTIVE_BY)
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, value)
VALUES ('run-11', 2, 'directive', 'recheck', 'ai:model(1)', '지시.json', '2026-12-16T22:00', 'example-C1#3');
-- expect fail chk_ev_directive_by 대문자 HUMAN:은 사람 지시가 아님(기록 검사 BY_RE와 같이 소문자만, 검토 1/2 지적 1)
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, value)
VALUES ('run-11', 2, 'directive', 'recheck', 'HUMAN:requester', '지시.json', '2026-12-16T22:00', 'example-C1#3');
-- expect fail chk_ev_value 무엇을 더하나 없는 추가 지시
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at)
VALUES ('run-11', 2, 'directive', 'recheck', 'human:requester', '지시.json', '2026-12-16T22:00');
-- expect fail chk_ev_value 빈 글 추가 지시
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, value)
VALUES ('run-11', 2, 'directive', 'recheck', 'human:requester', '지시.json', '2026-12-16T22:00', '');
-- expect fail chk_ev_result 지시 종류 넷 밖의 결과
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, value)
VALUES ('run-11', 2, 'directive', 'add-thing', 'human:requester', '지시.json', '2026-12-16T22:00', 'x');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, value)
VALUES ('run-11', 2, 'directive', 'recheck', 'human:requester', '지시.json', '2026-12-16T22:00', 'example-C1#3');
-- expect ok
INSERT INTO scope_plan (scope_plan_id, run_id, version_no, purpose, stop_rule, written_at, written_by)
VALUES (40, 'run-11', 1, '관측 자료 찾기', '새 후보 0', '2026-12-16T22:01', 'human:requester');
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (40, 'source', 1, 'catalog-a');
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (40, 'query', 1, 'space image API license');
-- expect ok
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (40, 'recheck', 1, 'example-C1#3');
-- expect fail chk_spl_kind 목록 종류 밖(기록 칸 이름 queries를 그대로 씀)
INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (40, 'queries', 1, 'space image API license');
-- expect ok
UPDATE scope_plan SET status = 'confirmed' WHERE scope_plan_id = 40;
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, scope_plan_id)
VALUES ('run-11', 3, 'scope', 'written', 'human:requester', '대화', '2026-12-16T22:01', 40);
-- expect rows 2 범위안이 받은 검색어·다시 보기가 판에 남음
SELECT kind FROM scope_plan_list WHERE scope_plan_id = 40 AND kind IN ('query', 'recheck');
-- expect fail chk_ev_value 지시가 아닌 사건에 지시 값
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, item_name, value)
VALUES ('run-11', 4, 'collect', 'candidate', 'ai:model(1)', 'catalog-a', '2026-12-16T22:05', 1, '관측 자료 목록', 'x');
-- expect fail chk_ev_query 빈 검색어
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, item_name, query)
VALUES ('run-11', 4, 'collect', 'candidate', 'ai:model(1)', 'catalog-a', '2026-12-16T22:05', 1, '관측 자료 목록', '');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, item_name, query)
VALUES ('run-11', 4, 'collect', 'candidate', 'ai:model(1)', 'catalog-a', '2026-12-16T22:05', 1, '관측 자료 목록', 'space image API license');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, item_name)
VALUES ('run-11', 5, 'collect', 'candidate', 'ai:model(1)', 'catalog-a', '2026-12-16T22:05', 2, '검색어 없는 후보');
-- expect rows 1 검색어가 그 후보 사건에 남음
SELECT 1 FROM run_event WHERE run_id = 'run-11' AND step = 'collect' AND query = 'space image API license';
-- expect fail chk_ev_query 모으기가 아닌 사건에 검색어
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, stage, query)
VALUES ('run-11', 6, 'filter', 'pass', 'rule:topic', 'rule', '2026-12-16T22:06', 1, 1, 'space image API license');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no)
VALUES ('run-11', 6, 'read', 'read', 'ai:model(1)', 'https://catalog-a.example', '2026-12-16T22:07', 1);
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, reason, slot)
VALUES ('run-11', 7, 'pick', 'picked', 'human:requester', 'screen S6', '2026-12-16T22:08', 1, '쓸 만함', 'tool');
-- expect fail chk_ev_target 설치 대상 이름 없는 설치 대상 확인
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no)
VALUES ('run-11', 8, 'target', 'confirmed', 'ai:model(1)', 'https://hub.example/postgres', '2026-12-16T22:09', 1);
-- expect fail chk_ev_target 빈 글 설치 대상 이름
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, target)
VALUES ('run-11', 8, 'target', 'confirmed', 'ai:model(1)', 'https://hub.example/postgres', '2026-12-16T22:09', 1, '');
-- expect fail chk_ev_item 항목 없는 설치 대상 확인
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, target)
VALUES ('run-11', 8, 'target', 'confirmed', 'ai:model(1)', 'https://hub.example/postgres', '2026-12-16T22:09', 'docker.io/library/postgres');
-- expect fail chk_ev_result 설치 대상 확인의 결과는 confirmed만
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, target)
VALUES ('run-11', 8, 'target', 'checked', 'ai:model(1)', 'https://hub.example/postgres', '2026-12-16T22:09', 1, 'docker.io/library/postgres');
-- expect fail chk_ev_target 설치 대상 확인이 아닌 사건에 설치 대상 이름
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, reason, target)
VALUES ('run-11', 8, 'pick', 'picked', 'human:requester', 'screen S6', '2026-12-16T22:09', 1, '다시 고름', 'docker.io/library/postgres');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, target)
VALUES ('run-11', 8, 'target', 'confirmed', 'ai:model(1)', 'https://hub.example/postgres', '2026-12-16T22:09', 1, 'docker.io/library/postgres');
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, reason)
VALUES ('run-11', 9, 'stop', 'stopped', 'rule:budget', 'rule', '2026-12-16T22:10', '새 후보 0');
-- 설치 대상 확인은 멈춤 뒤에도 덧붙음(record.py STEPS target)
-- expect ok
INSERT INTO run_event (run_id, seq, step, result, by_who, source, at, item_no, target)
VALUES ('run-11', 10, 'target', 'confirmed', 'ai:model(1)', 'https://pypi.example/requests', '2026-12-16T22:20', 1, 'requests==2.32.3');
-- expect rows 2 설치 대상 이름이 남음(멈춤 뒤 덧붙인 것까지)
SELECT target FROM run_event WHERE run_id = 'run-11' AND step = 'target';
