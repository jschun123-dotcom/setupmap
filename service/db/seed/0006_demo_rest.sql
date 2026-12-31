-- 0006_demo_rest.sql — 나머지 화면의 시연 데이터 (tasks.md T112). FOGMAP_SEED_DEMO=1 일 때만, 0004 다음에 한 번만 들어간다.
-- 0004 와 같은 약속: 모두 지어낸 것, 번호는 900000001 부터, 주소는 example.org, 이름과 구상에 시연 표시. 로그인 정보는 넣지 않는다.
--
-- 손으로 센 값 — tests/db/test_rest.py 가 견준다
--   개념 카드(가온의 3번 조사): 카드 2 · 문단 5 · 확인 문제 2 · 방법론 템플릿 1(칸 4)
--   조직 하나, 구성원 셋(가온 관리자·다온·라온). 서가 정책은 본인만, 가온은 다온의 서가만 허락받음
--   가온이 보는 겹친 지도: 가온 자리 2·4·5·8 조사됨 / 다온 1·9 조사됨 / 라온 8·11 가려짐, 나머지는 빈 곳
--   열람 요청 3(허용 1 · 대기 2) · 정책 이력 2 · 열람 기록 2 · 부품 재사용 1 · 환경 카드 3
--   추가 조사로 묶음 판이 둘인 건 1(다온) · 갱신 제안 1 · 조각 1 · 결과 전달 1
--   조사 엔진 새 판 2(보류·탈락)와 채점표 2 · 릴리스 기록 3

INSERT INTO app_user (user_id, display_name, user_role, created_at) VALUES
  (900000011, '다온 (시연)', 'user', '2026-12-14 00:00:00'),
  (900000012, '라온 (시연)', 'user', '2026-12-14 00:00:00');

-- ---------------------------------------------------------------------
-- 조직 서가
-- ---------------------------------------------------------------------
INSERT INTO organization (org_id, org_name) VALUES (900000001, '푸른마을 만들기 모임 (시연)');
INSERT INTO org_member (org_id, user_id, member_role) VALUES
  (900000001, 900000001, 'admin'),
  (900000001, 900000011, 'member'),
  (900000001, 900000012, 'member');
INSERT INTO org_policy (org_id, target_kind, viewer_scope, retention_days, updated_by, updated_at) VALUES
  (900000001, 'shelf', 'self', NULL, 900000001, '2026-12-18 05:00:00'),
  (900000001, 'env_card', 'org', NULL, 900000001, '2026-12-17 05:00:00');
INSERT INTO org_policy_history (hist_id, org_id, target_kind, before_viewer, before_retention, after_viewer, after_retention, changed_by, changed_at) VALUES
  (900000001, 900000001, 'env_card', NULL, NULL, 'org', NULL, 900000001, '2026-12-17 05:00:00'),
  (900000002, 900000001, 'shelf', NULL, NULL, 'self', NULL, 900000001, '2026-12-18 05:00:00');
UPDATE research_case SET org_id = 900000001 WHERE case_id IN (900000003, 900000005);

INSERT INTO shelf_access_request (request_id, org_id, requester_id, owner_id, status, decided_by, requested_at, decided_at) VALUES
  (900000001, 900000001, 900000001, 900000011, 'granted', 900000001, '2026-12-18 06:00:00', '2026-12-18 07:00:00'),
  (900000002, 900000001, 900000001, 900000012, 'pending', NULL, '2026-12-19 06:00:00', NULL),
  (900000003, 900000001, 900000012, 900000001, 'pending', NULL, '2026-12-20 06:00:00', NULL);
INSERT INTO env_card (env_card_id, user_id, language, framework, dependencies, updated_at) VALUES
  (900000011, 900000011, 'TypeScript', '화면 틀 하나', NULL, '2026-12-16 04:10:00'),
  (900000012, 900000012, 'Python 3.12', NULL, '표 읽는 도구', '2026-12-16 05:10:00');

INSERT INTO research_case (case_id, channel, owner_user_id, org_id, idea_text, status, irreversible, engine_version_id, created_at) VALUES
  (900000101, 'web', 900000011, 900000001, '[시연] 마을 나눔 장터의 진행표 만들기', 'shelf', FALSE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-16 06:00:00'),
  (900000102, 'web', 900000012, 900000001, '[시연] 마을 방송을 글로 옮겨 모으기', 'shelf', FALSE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-16 07:00:00');
INSERT INTO case_input (case_id, field, value, source) VALUES
  (900000101, 'want', '장터 날까지 할 일을 순서대로 보기', 'human'),
  (900000102, 'want', '방송 내용을 글로 옮겨 날짜별로 모으기', 'human');

-- 다온의 조사는 볼 곳을 더해 범위안과 묶음이 두 판이다
INSERT INTO scope_plan (scope_id, case_id, version_no, base_scope_id, status, stop_criterion, purpose_aliases, confidence_label, approved_by_kind, skip_reason, fixed_at) VALUES
  (900000101, 900000101, 1, NULL, 'superseded', '자리마다 후보 하나를 찾으면 멈춤', NULL, 'inferred', 'user', NULL, '2026-12-16 06:10:00'),
  (900000102, 900000102, 1, NULL, 'fixed', '자리마다 후보 하나를 찾으면 멈춤', NULL, 'inferred', 'user', NULL, '2026-12-16 07:10:00');
INSERT INTO scope_plan (scope_id, case_id, version_no, base_scope_id, status, stop_criterion, purpose_aliases, confidence_label, approved_by_kind, skip_reason, fixed_at) VALUES
  (900000111, 900000101, 2, 900000101, 'fixed', '더한 자리에서 후보 하나를 찾으면 멈춤', NULL, 'inferred', 'user', NULL, '2026-12-17 06:10:00');
INSERT INTO scope_revision (scope_id, revision_no, confidence, edited_by, created_at) VALUES
  (900000101, 1, 0.7000, NULL, '2026-12-16 06:05:00'),
  (900000102, 1, 0.6500, NULL, '2026-12-16 07:05:00'),
  (900000111, 1, 0.7200, NULL, '2026-12-17 06:05:00');
INSERT INTO scope_item (scope_id, revision_no, item_no, slot_id, flow_stage, included, site_name, link_url, look_for, reason, plain_note, is_guess, change_kind) VALUES
  (900000101, 1, 1, 1, 'goal', TRUE, '작은 행사 진행법', 'https://notes.example.org/event', '할 일을 나누는 순서', '순서가 있어야 빠뜨리지 않음', '일을 차례로 나누는 법', FALSE, 'added'),
  (900000111, 1, 1, 1, 'goal', TRUE, '작은 행사 진행법', 'https://notes.example.org/event', '할 일을 나누는 순서', '순서가 있어야 빠뜨리지 않음', '일을 차례로 나누는 법', FALSE, 'kept'),
  (900000111, 1, 2, 9, 'verify', TRUE, '행사 돌아보기 물음', 'https://notes.example.org/review', '잘됐는지 볼 물음', '다음 해에 고칠 것을 알아야 함', '끝나고 점수를 매기는 기준', FALSE, 'added'),
  (900000102, 1, 1, 8, 'release', TRUE, '소리 파일 두는 곳', 'https://host.example.org/audio', '큰 파일을 두는 법', '방송이 매일 쌓임', '자료를 담아 두는 곳', FALSE, 'added'),
  (900000102, 1, 2, 11, 'goal', TRUE, '방송 옮겨 쓰기 주의 글', 'https://notes.example.org/rights', '옮겨 적어도 되는지', '남의 말이 들어 있음', '지켜야 할 약속', FALSE, 'added');
INSERT INTO scope_slot (scope_id, slot_id, included, reason) VALUES
  (900000101, 1, TRUE, '순서가 있어야 빠뜨리지 않음'),
  (900000111, 1, TRUE, '순서가 있어야 빠뜨리지 않음'),
  (900000111, 9, TRUE, '다음 해에 고칠 것을 알아야 함'),
  (900000102, 8, TRUE, '방송이 매일 쌓임'),
  (900000102, 11, TRUE, '남의 말이 들어 있음');
INSERT INTO human_intervention (hi_id, case_id, kind, candidate_id, answer, reason, occurred_at) VALUES
  (900000101, 900000101, 'scope_confirm', NULL, NULL, NULL, '2026-12-16 06:10:00'),
  (900000102, 900000101, 'scope_confirm', NULL, NULL, NULL, '2026-12-17 06:10:00'),
  (900000103, 900000102, 'scope_confirm', NULL, NULL, NULL, '2026-12-16 07:10:00');

INSERT INTO candidate (candidate_id, case_id, slot_id, first_scope_id, cand_name, origin, generality, item_key, created_at) VALUES
  (900000101, 900000101, 1, 900000101, '여섯 칸 진행표', 'search', 'general', 'demo-six-steps', '2026-12-16 06:20:00'),
  (900000102, 900000101, 9, 900000111, '돌아보기 물음 열 개', 'search', 'domain', 'demo-ten-questions', '2026-12-17 06:20:00'),
  (900000103, 900000102, 8, 900000102, '소리 창고', 'search', 'general', 'demo-audio-store', '2026-12-16 07:20:00'),
  (900000104, 900000102, 11, 900000102, '옮겨 쓰기 약속 글', 'search', 'domain', 'demo-rights-note', '2026-12-16 07:21:00');
INSERT INTO research_event (event_id, case_id, scope_id, candidate_id, event_kind, field_label, query_text, site, page_url, title_line, reason, tokens_used, occurred_at) VALUES
  (900001001, 900000101, 900000101, NULL, 'search', '진행 방법론·표준', '작은 행사 진행 순서', 'search.example.net', NULL, NULL, NULL, 130, '2026-12-16 06:19:00'),
  (900001011, 900000101, 900000101, 900000101, 'collect', NULL, NULL, 'search.example.net', NULL, '여섯 칸 진행표 소개', NULL, NULL, '2026-12-16 06:21:00'),
  (900001012, 900000101, 900000101, 900000101, 'open', NULL, NULL, 'notes.example.org', 'https://notes.example.org/demo/101', '여섯 칸 진행표 소개', NULL, 700, '2026-12-16 06:41:00'),
  (900001013, 900000101, 900000101, 900000101, 'select', NULL, NULL, NULL, NULL, NULL, '처음 하는 사람도 칸만 채우면 됨', NULL, '2026-12-16 06:51:00'),
  (900001002, 900000101, 900000111, NULL, 'search', '평가지표·기준선', '행사 돌아보기 물음', 'search.example.net', NULL, NULL, NULL, 110, '2026-12-17 06:19:00'),
  (900001021, 900000101, 900000111, 900000102, 'collect', NULL, NULL, 'search.example.net', NULL, '돌아보기 물음 열 개 소개', NULL, NULL, '2026-12-17 06:21:00'),
  (900001022, 900000101, 900000111, 900000102, 'open', NULL, NULL, 'notes.example.org', 'https://notes.example.org/demo/102', '돌아보기 물음 열 개 소개', NULL, 640, '2026-12-17 06:41:00'),
  (900001023, 900000101, 900000111, 900000102, 'select', NULL, NULL, NULL, NULL, NULL, '작은 모임에 맞는 물음만 있음', NULL, '2026-12-17 06:51:00'),
  (900001003, 900000102, 900000102, NULL, 'search', '인프라', '소리 파일 모아 두기', 'search.example.net', NULL, NULL, NULL, 90, '2026-12-16 07:19:00'),
  (900001031, 900000102, 900000102, 900000103, 'collect', NULL, NULL, 'search.example.net', NULL, '소리 창고 소개', NULL, NULL, '2026-12-16 07:21:00'),
  (900001032, 900000102, 900000102, 900000103, 'open', NULL, NULL, 'host.example.org', 'https://host.example.org/demo/103', '소리 창고 소개', NULL, 590, '2026-12-16 07:41:00'),
  (900001033, 900000102, 900000102, 900000103, 'select', NULL, NULL, NULL, NULL, NULL, '날마다 쌓여도 느려지지 않음', NULL, '2026-12-16 07:51:00'),
  (900001041, 900000102, 900000102, 900000104, 'collect', NULL, NULL, 'search.example.net', NULL, '옮겨 쓰기 약속 글', NULL, NULL, '2026-12-16 07:22:00'),
  (900001042, 900000102, 900000102, 900000104, 'open', NULL, NULL, 'notes.example.org', 'https://notes.example.org/demo/104', '옮겨 쓰기 약속 글', NULL, 480, '2026-12-16 07:42:00'),
  (900001043, 900000102, 900000102, 900000104, 'select', NULL, NULL, NULL, NULL, NULL, '무엇을 물어봐야 하는지 적혀 있음', NULL, '2026-12-16 07:52:00');
INSERT INTO source_path (candidate_id, open_event_id) VALUES
  (900000101, 900001012), (900000102, 900001022), (900000103, 900001032), (900000104, 900001042);
INSERT INTO judgement (judgement_id, candidate_id, judge_kind, label, confidence, engine_version_id, judged_at) VALUES
  (900000101, 900000101, 'llm', 'use', 0.8600, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-16 06:45:00'),
  (900000102, 900000102, 'llm', 'use', 0.8200, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-17 06:45:00'),
  (900000103, 900000103, 'llm', 'use', 0.8800, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-16 07:45:00'),
  (900000104, 900000104, 'llm', 'use', 0.7900, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-16 07:45:00');
INSERT INTO research_bundle (bundle_id, case_id, version_no, scope_id, engine_version_id, seen_count, overlap_count, outside_count, est_missing, est_low, est_high, created_at) VALUES
  (900000101, 900000101, 1, 900000101, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), 1, 0, 1, NULL, NULL, NULL, '2026-12-16 07:00:00'),
  (900000102, 900000101, 2, 900000111, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), 2, 0, 2, NULL, NULL, NULL, '2026-12-17 07:00:00'),
  (900000103, 900000102, 1, 900000102, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), 2, 0, 2, NULL, NULL, NULL, '2026-12-16 08:00:00');
INSERT INTO bundle_proof (bundle_id, n_route_a, n_route_b, common_found, est_status, formula, optimistic_note) VALUES
  (900000101, 1, 0, 0, 'not_estimable', 'chapman', '낙관적일 수 있음 - 두 경로가 서로 기대면 적게 나옴'),
  (900000102, 2, 0, 0, 'not_estimable', 'chapman', '낙관적일 수 있음 - 두 경로가 서로 기대면 적게 나옴'),
  (900000103, 2, 0, 0, 'not_estimable', 'chapman', '낙관적일 수 있음 - 두 경로가 서로 기대면 적게 나옴');

INSERT INTO shelf_view_log (view_id, org_id, viewer_id, owner_id, viewed_at) VALUES
  (900000001, 900000001, 900000001, 900000011, '2026-12-18 08:00:00'),
  (900000002, 900000001, 900000001, 900000011, '2026-12-19 08:00:00');
INSERT INTO part_reuse_log (reuse_id, org_id, user_id, candidate_id, slot_id, reused_at) VALUES
  (900000001, 900000001, 900000001, 900000101, 1, '2026-12-19 08:10:00');

-- ---------------------------------------------------------------------
-- 개념 카드와 방법론 템플릿 — 가온의 3번 조사
-- ---------------------------------------------------------------------
INSERT INTO concept_card (concept_id, case_id, title) VALUES
  (900000001, 900000003, '할 일 문장'),
  (900000002, 900000003, '정답이 붙은 예시');
INSERT INTO concept_usage (concept_id, candidate_id) VALUES
  (900000001, 900000032), (900000001, 900000035), (900000002, 900000031);
INSERT INTO concept_paragraph (concept_id, seq, body, confidence_label, evidence_event_id) VALUES
  (900000001, 1, '할 일 문장은 누가 무엇을 언제까지 하는지가 든 문장이다. 셋 가운데 하나가 빠져도 할 일일 수 있다.', 'verified', 900000322),
  (900000001, 2, '회의록에서는 "하기로 함"처럼 끝나는 문장이 할 일일 때가 많다.', 'inferred', NULL),
  (900000001, 3, '말끝만 보고 고르면 지난 일을 적은 문장도 섞일 수 있다.', 'unverified', NULL),
  (900000002, 1, '정답이 붙은 예시는 사람이 미리 할 일에 표시해 둔 회의록이다. 고른 결과가 맞는지 이것과 견준다.', 'verified', 900000312),
  (900000002, 2, '예시가 우리 회의록과 말투가 다르면 점수가 좋아도 실제로는 덜 맞을 수 있다.', 'inferred', NULL);
INSERT INTO quiz (quiz_id, concept_id, question, choices, answer_key) VALUES
  (900000001, 900000001, '다음 가운데 할 일 문장은 무엇일까요?', '지난주에 의자를 옮겼다|가온이 금요일까지 의자를 옮기기로 함|의자는 창고에 있다', '가온이 금요일까지 의자를 옮기기로 함'),
  (900000002, 900000002, '정답이 붙은 예시는 어디에 쓸까요?', '고른 결과가 맞는지 견주기|회의록을 짧게 줄이기|회의 날짜 정하기', '고른 결과가 맞는지 견주기');
INSERT INTO quiz_attempt (attempt_id, quiz_id, user_id, chosen, attempted_at) VALUES
  (900000001, 900000001, 900000001, '지난주에 의자를 옮겼다', '2026-12-19 02:00:00');

INSERT INTO method_template (template_id, case_id, method_name, spec_weight, verify_weight, created_at) VALUES
  (900000001, 900000003, '작게 만들어 자주 견주기', '가볍게 - 한 쪽 분량', '무겁게 - 바꿀 때마다 예시로 다시 잼', '2026-12-18 03:05:00');
INSERT INTO method_template_cell (template_id, cell_no, cell_name, instruction, record_field, check_rule, measure) VALUES
  (900000001, 1, '목표', '무엇이 되면 끝인지 한 문장으로 적기', '목표 한 문장', '숫자나 눈으로 볼 수 있는 모습이 들어 있음', '모임 사람 둘이 읽고 같은 뜻으로 말함'),
  (900000001, 2, '자료', '견줄 회의록 열 편에 할 일을 표시하기', '표시한 회의록 목록', '편마다 표시가 하나 이상', '두 사람이 따로 표시한 것이 겹치는 비율'),
  (900000001, 3, '만들기', '가장 쉬운 방법으로 먼저 뽑아 보기', '쓴 방법과 날짜', '회의록 한 편이 끝까지 돌아감', '뽑는 데 걸린 시간'),
  (900000001, 4, '견주기', '표시와 견줘 놓친 것과 잘못 뽑은 것 세기', '놓친 수, 잘못 뽑은 수', '지난번 숫자와 나란히 적음', '놓친 비율');

-- ---------------------------------------------------------------------
-- 셋업의 나머지 — 두 점수, 조각, 갱신 제안, 결과 전달 (가온의 5번 조사)
-- ---------------------------------------------------------------------
INSERT INTO part_score (setup_id, candidate_id, score_with_health, score_without_health) VALUES
  (900000001, 900000051, 0.9100, 0.9300), (900000001, 900000052, 0.9000, 0.8900), (900000001, 900000053, NULL, 0.8600),
  (900000002, 900000051, 0.9100, 0.9300), (900000002, 900000052, 0.9000, 0.8900), (900000002, 900000053, NULL, 0.8600),
  (900000002, 900000054, 0.5500, 0.7700);
INSERT INTO setup_fragment (fragment_id, slot_id, candidate_id, source_event_id, scan_id, reason, created_at) VALUES
  (900000001, 5, 900000051, 900000512, 900000001, '정한 시각에 맞춰 도는 가장 작은 부품', '2026-12-15 05:00:00');
INSERT INTO fragment_use (fragment_id, setup_id, used_at) VALUES (900000001, 900000001, '2026-12-15 05:00:00');
INSERT INTO update_proposal (proposal_id, setup_id, reason, status, new_setup_id) VALUES
  (900000001, 900000001, '여러 곳으로 알림을 보내는 부품이 새로 찾아짐', 'open', NULL);
INSERT INTO proposal_change (proposal_id, slot_id, old_candidate_id, new_candidate_id) VALUES
  (900000001, 5, NULL, 900000054);
INSERT INTO result_delivery (delivery_id, case_id, bundle_id, channel, token_id, delivered_at) VALUES
  (900000001, 900000005, 900000005, 'api', NULL, '2026-12-15 06:00:00');

-- ---------------------------------------------------------------------
-- 운영 콘솔 — 조사 엔진 새 판 둘과 채점표, 판정 모델 판의 릴리스 기록 셋
-- ---------------------------------------------------------------------
INSERT INTO engine_version (engine_version_id, kind, version_label, status, irreversible, base_version_id, created_at) VALUES
  (900000011, 'engine', 'demo-engine-1', 'failed', FALSE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-19 07:00:00'),
  (900000012, 'engine', 'demo-engine-2', 'held', FALSE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-20 07:00:00');
INSERT INTO scorecard (engine_version_id, general_acc, domain_acc, process_scores, usage_cost, domains_measured, domains_total, baseline_compared, scored_at) VALUES
  (900000011, 0.7400, 0.6100, '찾기 0.8 · 고르기 0.7', 1.9000, 2, 2, TRUE, '2026-12-19 07:00:00'),
  (900000012, 0.7900, 0.7200, '찾기 0.8 · 고르기 0.8', 1.7000, 2, 2, TRUE, '2026-12-20 07:00:00');
INSERT INTO scorecard_extra (engine_version_id, asks_per_case, missed_ask_rate, baseline_general_acc, baseline_domain_acc, baseline_cost, base_general_acc, base_domain_acc, base_cost, base_asks_per_case, redirects_per_case, base_redirects_per_case, domain_json) VALUES
  (900000011, 2.1000, 0.0500, 0.7000, 0.6000, 1.8000, 0.7300, 0.6600, 1.8000, 2.4000, 0.4000, 0.4000,
   '[{"domain": "demo-a", "acc": 0.70, "baseline_acc": 0.62, "base_acc": 0.66}, {"domain": "demo-b", "acc": 0.52, "baseline_acc": 0.58, "base_acc": 0.66}]'),
  (900000012, 2.0000, NULL, 0.7000, 0.6000, 1.8000, 0.7300, 0.6600, 1.8000, 2.4000, 0.3000, 0.4000,
   '[{"domain": "demo-a", "acc": 0.73, "baseline_acc": 0.62, "base_acc": 0.66}, {"domain": "demo-b", "acc": 0.71, "baseline_acc": 0.58, "base_acc": 0.66}]');
INSERT INTO scorecard_understanding (engine_version_id, tasks_json) VALUES (900000011, NULL), (900000012, NULL);

INSERT INTO release_record (release_id, release_name, change_kind, engine_version_id, code_commit, training_commit, data_hash, devset_sha, mlflow_run_id, model_version, image_tag, image_digest, base_image_id, eval_report_ref, approval_ref, seed, lib_versions, deployed, created_at) VALUES
  (900000001, 'demo-judge-1', 'baseline', 900000001, 'demo-commit-1', 'demo-commit-1', 'demo-data-1', 'demo-devset', 'demo-run-1', 'demo-model-1', NULL, NULL, 'demo-base-image', 'judge_gate_result/900000001', NULL, 0, '{"demo": "1"}', FALSE, '2026-12-18 06:00:00'),
  (900000002, 'demo-judge-2', 'baseline', 900000002, 'demo-commit-2', 'demo-commit-2', 'demo-data-1', 'demo-devset', 'demo-run-2', 'demo-model-2', NULL, NULL, 'demo-base-image', 'judge_gate_result/900000002', NULL, 0, '{"demo": "1"}', FALSE, '2026-12-19 06:00:00'),
  (900000003, 'demo-judge-3', 'baseline', 900000003, 'demo-commit-3', 'demo-commit-3', 'demo-data-2', 'demo-devset', 'demo-run-3', 'demo-model-3', 'demo.example.org/judge:3', NULL, 'demo-base-image', 'judge_gate_result/900000003', NULL, 0, '{"demo": "1"}', FALSE, '2026-12-20 06:00:00');
