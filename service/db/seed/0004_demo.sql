-- 0004_demo.sql — 시연 데이터 (tasks.md T020). FOGMAP_SEED_DEMO=1 일 때만, 한 번만 들어간다(db/apply.py DEMO_FILES).
-- 이름·주소·숫자는 모두 지어낸 것이다. 주소는 예시용으로 비워 둔 example.org·example.net 만 쓴다.
-- 시연 표시: ① 번호가 900000001 부터(실제 번호는 id_sequence 가 1 부터 줌) ② 구상 원문·이름 앞이나 뒤에 [시연]·(시연), 판 이름은 demo- 로 시작
-- 판정 모델의 현행 판(champion)은 만들지 않는다 — 만들면 진짜 첫 배포가 '현행 판 없음'으로 시작하지 못한다.
-- 계정에 로그인 정보(app_credential)도 넣지 않는다 — 저장소에 적힌 비밀번호로 들어올 수 있으면 안 된다.
--
-- 대시보드 지표(가온의 조사 건, 손으로 센 값) — tests/db/test_seed.py 가 이 값과 견준다
--   진행 중 조사 2 (2·8) · 범위안 확인 대기 3 (1·7·9) · 못 본 곳 5 (2번 1, 3번 3, 5번 1)
--   근거 없음 1 (3번의 '메모 속 달력 부품') · 검사 불통과 1 (5번 셋업 2판의 '알림 보내기') · 현행 엔진 판 = 기준 판
--   운영자에게 더 보이는 것: 승인 대기 2 (판정 모델 판 1, 조사 건 1)

INSERT INTO app_user (user_id, display_name, user_role, created_at) VALUES
  (900000001, '가온 (시연)', 'user', '2026-12-14 00:00:00'),
  (900000002, '누리 (시연)', 'operator', '2026-12-14 00:00:00');

-- ---------------------------------------------------------------------
-- 조사 건 — 상태 여덟마다 하나, 그리고 승인을 기다리는 건(9) 하나
-- ---------------------------------------------------------------------
INSERT INTO research_case (case_id, channel, owner_user_id, idea_text, status, irreversible, engine_version_id, created_at) VALUES
  (900000001, 'web', 900000001, '[시연] 동네 텃밭의 물 주는 날을 알려 주는 화면', 'scope_pending', FALSE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-20 01:00:00'),
  (900000002, 'web', 900000001, '[시연] 오래된 가족 사진을 해마다 묶어 보기', 'researching', FALSE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-20 02:00:00'),
  (900000003, 'web', 900000001, '[시연] 동아리 회의록에서 할 일만 뽑아 모으기', 'shelf', FALSE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-18 01:00:00'),
  (900000004, 'web', 900000001, '[시연] 산책길 소음을 지도에 색으로 보이기', 'selected', FALSE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-17 01:00:00'),
  (900000005, 'web', 900000001, '[시연] 작은 도서관의 반납 알림 보내기', 'setup', FALSE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-15 01:00:00'),
  (900000006, 'web', 900000001, '[시연] 옛 게시판 글을 모두 지우고 새로 옮기기', 'aborted', TRUE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-16 01:00:00'),
  (900000007, 'web', 900000001, '[시연] 별자리 이름을 사진에서 찾아 주기', 'extra_scope_pending', FALSE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-16 02:00:00'),
  (900000008, 'web', 900000001, '[시연] 빵 굽는 온도와 시간을 기록해 견주기', 'extra_researching', FALSE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-16 03:00:00'),
  (900000009, 'web', 900000001, '[시연] 공용 저장소의 겹친 파일을 찾아 지우기', 'scope_pending', TRUE, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-21 01:00:00');

INSERT INTO case_input (case_id, field, value, source) VALUES
  (900000001, 'situation', '텃밭은 처음이고 주말에만 들름', 'human'),
  (900000001, 'want', '작물마다 물 주는 날을 한 화면에서 보기', 'human'),
  (900000001, 'outcome', '휴대폰에서 오늘 할 일만 바로 보임', 'human'),
  (900000001, 'who_where', '이웃 다섯 명, 동네 텃밭 한 곳', 'clarify'),
  (900000001, 'scope_when', '봄 작물만, 한 달 안', 'guess'),
  (900000001, 'have', '작물 이름을 적은 표 한 장', 'human'),
  (900000001, 'cannot', '돈이 드는 서비스', 'guess'),
  (900000002, 'situation', '사진이 폴더 여럿에 흩어져 있음', 'human'),
  (900000002, 'want', '찍은 해마다 저절로 묶기', 'human'),
  (900000002, 'outcome', '가족이 해를 누르면 그해 사진이 열림', 'human'),
  (900000003, 'situation', '회의록이 매주 쌓이는데 다시 읽지 않음', 'human'),
  (900000003, 'want', '할 일과 맡은 사람만 뽑기', 'human'),
  (900000003, 'outcome', '매주 목록 하나로 모임', 'human'),
  (900000004, 'want', '산책길 소음을 지도에 색으로 보이기', 'human'),
  (900000005, 'want', '반납일 하루 전에 알림 보내기', 'human'),
  (900000006, 'want', '옛 글을 지우고 새 게시판으로 옮기기', 'human'),
  (900000007, 'want', '밤하늘 사진에서 별자리 이름 찾기', 'human'),
  (900000008, 'want', '굽는 온도와 시간을 적고 결과를 견주기', 'human'),
  (900000009, 'want', '겹친 파일을 찾아 한꺼번에 지우기', 'human');

INSERT INTO clarify_question (question_id, case_id, round_no, seq, question, suggested_answer, user_answer, accepted, is_fact_like, asked_at, answered_at) VALUES
  (900000001, 900000001, 1, 1, '누가 함께 보나요?', '텃밭을 함께 쓰는 이웃', '이웃 다섯 명, 동네 텃밭 한 곳', FALSE, FALSE, '2026-12-20 01:01:00', '2026-12-20 01:03:00'),
  (900000002, 900000001, 1, 2, '비가 온 날은 물 주기를 미룰까요?', '예, 하루 미룸', NULL, NULL, FALSE, '2026-12-20 01:01:00', NULL);

-- ---------------------------------------------------------------------
-- 범위안 — 1·7(둘째 판)·9 는 초안, 나머지는 고정. 6 은 승인이 거절돼 범위안이 없다.
-- ---------------------------------------------------------------------
INSERT INTO scope_plan (scope_id, case_id, version_no, base_scope_id, status, stop_criterion, purpose_aliases, confidence_label, approved_by_kind, skip_reason, fixed_at) VALUES
  (900000001, 900000001, 1, NULL, 'draft', '새 후보가 연달아 열 개 나오지 않으면 멈춤', '물 주기 달력|관수 일정', 'inferred', NULL, NULL, NULL),
  (900000002, 900000002, 1, NULL, 'fixed', '새 후보가 연달아 열 개 나오지 않으면 멈춤', '사진 묶기', 'inferred', 'user', NULL, '2026-12-20 02:10:00'),
  (900000003, 900000003, 1, NULL, 'fixed', '새 후보가 연달아 열 개 나오지 않으면 멈춤', '할 일 뽑기|회의록 정리', 'inferred', 'user', NULL, '2026-12-18 01:10:00'),
  (900000004, 900000004, 1, NULL, 'fixed', '자리마다 후보 둘을 찾으면 멈춤', NULL, 'inferred', 'user', NULL, '2026-12-17 01:10:00'),
  (900000005, 900000005, 1, NULL, 'fixed', '자리마다 후보 둘을 찾으면 멈춤', NULL, 'verified', 'user', NULL, '2026-12-15 01:10:00'),
  (900000007, 900000007, 1, NULL, 'fixed', '자리마다 후보 둘을 찾으면 멈춤', NULL, 'inferred', 'user', NULL, '2026-12-16 02:10:00'),
  (900000008, 900000008, 1, NULL, 'superseded', '자리마다 후보 둘을 찾으면 멈춤', NULL, 'inferred', 'user', NULL, '2026-12-16 03:10:00'),
  (900000009, 900000009, 1, NULL, 'draft', '자리마다 후보 둘을 찾으면 멈춤', NULL, 'unverified', NULL, NULL, NULL);
INSERT INTO scope_plan (scope_id, case_id, version_no, base_scope_id, status, stop_criterion, purpose_aliases, confidence_label, approved_by_kind, skip_reason, fixed_at) VALUES
  (900000017, 900000007, 2, 900000007, 'draft', '더한 자리에서 후보 둘을 찾으면 멈춤', NULL, 'inferred', NULL, NULL, NULL),
  (900000018, 900000008, 2, 900000008, 'fixed', '더한 자리에서 후보 둘을 찾으면 멈춤', NULL, 'inferred', 'user', NULL, '2026-12-19 03:10:00');

INSERT INTO scope_revision (scope_id, revision_no, confidence, edited_by, created_at) VALUES
  (900000001, 1, 0.5200, NULL, '2026-12-20 01:02:00'),
  (900000001, 2, 0.6100, 900000001, '2026-12-20 01:05:00'),
  (900000002, 1, 0.7000, NULL, '2026-12-20 02:05:00'),
  (900000003, 1, 0.7400, NULL, '2026-12-18 01:05:00'),
  (900000004, 1, 0.7100, NULL, '2026-12-17 01:05:00'),
  (900000005, 1, 0.8300, NULL, '2026-12-15 01:05:00'),
  (900000007, 1, 0.6600, NULL, '2026-12-16 02:05:00'),
  (900000008, 1, 0.6800, NULL, '2026-12-16 03:05:00'),
  (900000009, 1, 0.4100, NULL, '2026-12-21 01:05:00'),
  (900000017, 1, 0.6700, NULL, '2026-12-19 02:05:00'),
  (900000018, 1, 0.6900, NULL, '2026-12-19 03:05:00');

-- 1번 초안: 첫 수정본 여섯 칸 → 둘째 수정본에서 하나 빼고 하나 고치고 하나 더함. 7번 항목은 이름만 아는 곳(주소 빔)
INSERT INTO scope_item (scope_id, revision_no, item_no, slot_id, flow_stage, included, site_name, link_url, look_for, reason, plain_note, is_guess, change_kind) VALUES
  (900000001, 1, 1, 9, 'goal', TRUE, '텃밭 달력 모음', 'https://garden.example.org/calendar', '물 주는 날을 맞혔다고 볼 기준', '다 됐는지 잴 기준이 먼저 있어야 함', '무엇이 되면 끝인지 정하는 칸', FALSE, 'added'),
  (900000001, 1, 2, 4, 'data', TRUE, '작물 물 주기 표', 'https://data.example.org/watering', '작물마다 며칠에 한 번인지', '계산의 바탕이 되는 자료', '작물별 숫자가 든 표', FALSE, 'added'),
  (900000001, 1, 3, 2, 'method', TRUE, '물 주기 셈법 글', 'https://notes.example.org/method', '비 온 날을 빼는 셈법', '날씨에 따라 날이 바뀜', '날짜를 셈하는 규칙', TRUE, 'added'),
  (900000001, 1, 4, 5, 'build', TRUE, '달력 부품 목록', 'https://parts.example.org/calendar', '휴대폰에서 보기 좋은 달력', '화면을 처음부터 만들지 않으려고', '가져다 쓰는 화면 조각', FALSE, 'added'),
  (900000001, 1, 5, 6, 'verify', TRUE, '잎 사진 모델', 'https://models.example.org/leaf', '잎 사진으로 마른 정도 알아보기', '있으면 확인에 쓸 수 있음', '사진을 보고 답하는 모델', TRUE, 'added'),
  (900000001, 1, 6, 8, 'release', TRUE, '무료로 올리는 곳', 'https://host.example.org/free', '서버 없이 올리는 법', '돈이 드는 서비스는 쓸 수 없음', '화면을 인터넷에 올리는 곳', FALSE, 'added'),
  (900000001, 2, 1, 9, 'goal', TRUE, '텃밭 달력 모음', 'https://garden.example.org/calendar', '물 주는 날을 맞혔다고 볼 기준', '다 됐는지 잴 기준이 먼저 있어야 함', '무엇이 되면 끝인지 정하는 칸', FALSE, 'kept'),
  (900000001, 2, 2, 4, 'data', TRUE, '동네 날씨 기록', 'https://weather.example.org/daily', '지난 비 기록과 작물마다의 물 주기', '비 온 날을 알아야 미룰 수 있음', '날짜별 비의 양이 든 표', FALSE, 'changed'),
  (900000001, 2, 3, 2, 'method', TRUE, '물 주기 셈법 글', 'https://notes.example.org/method', '비 온 날을 빼는 셈법', '날씨에 따라 날이 바뀜', '날짜를 셈하는 규칙', TRUE, 'kept'),
  (900000001, 2, 4, 5, 'build', TRUE, '달력 부품 목록', 'https://parts.example.org/calendar', '휴대폰에서 보기 좋은 달력', '화면을 처음부터 만들지 않으려고', '가져다 쓰는 화면 조각', FALSE, 'kept'),
  (900000001, 2, 5, 6, 'verify', FALSE, '잎 사진 모델', 'https://models.example.org/leaf', '잎 사진으로 마른 정도 알아보기', '이번에는 사진을 쓰지 않음', '사진을 보고 답하는 모델', TRUE, 'removed'),
  (900000001, 2, 6, 8, 'release', TRUE, '무료로 올리는 곳', 'https://host.example.org/free', '서버 없이 올리는 법', '돈이 드는 서비스는 쓸 수 없음', '화면을 인터넷에 올리는 곳', FALSE, 'kept'),
  (900000001, 2, 7, 10, 'verify', TRUE, '이웃 마을 텃밭 알림', '', '비슷한 알림이 실제로 쓰이는지', '이름만 들었고 주소는 아직 모름', '먼저 만든 사람의 예', TRUE, 'added'),
  (900000002, 1, 1, 4, 'data', TRUE, '사진 정보 읽는 법', 'https://photo.example.org/meta', '찍은 날짜가 어디 적히는지', '해마다 묶는 바탕', '사진 파일에 든 날짜', FALSE, 'added'),
  (900000002, 1, 2, 5, 'build', TRUE, '사진첩 부품', 'https://parts.example.org/album', '해를 누르면 열리는 화면', '화면을 처음부터 만들지 않으려고', '가져다 쓰는 화면 조각', FALSE, 'added'),
  (900000003, 1, 1, 4, 'data', TRUE, '회의록 예시 모음', 'https://data.example.org/minutes', '할 일이 표시된 회의록', '맞게 뽑았는지 견줄 자료', '정답이 붙은 예시 글', FALSE, 'added'),
  (900000003, 1, 2, 2, 'method', TRUE, '할 일 뽑기 글 모음', 'https://papers.example.org/tasks', '규칙과 모델 가운데 무엇이 나은지', '핵심 방법', '글에서 할 일을 찾는 방법', FALSE, 'added'),
  (900000003, 1, 3, 5, 'build', TRUE, '문장 나누기 부품', 'https://parts.example.org/split', '우리말 문장을 잘 나누는지', '뽑기 전에 문장을 나눠야 함', '글을 문장으로 자르는 부품', FALSE, 'added'),
  (900000003, 1, 4, 10, 'verify', TRUE, '회의 도우미 후기', '', '다른 모임이 쓰는 방법', '이름만 들었고 주소는 아직 모름', '먼저 써 본 사람의 글', TRUE, 'added'),
  (900000004, 1, 1, 4, 'data', TRUE, '소음 측정 기록', 'https://data.example.org/noise', '길마다 잰 값', '지도에 칠할 값', '장소별 소리 크기', FALSE, 'added'),
  (900000004, 1, 2, 5, 'build', TRUE, '지도 색칠 부품', 'https://parts.example.org/heat', '값에 따라 색이 바뀌는 지도', '화면의 핵심', '지도를 그리는 부품', FALSE, 'added'),
  (900000005, 1, 1, 5, 'build', TRUE, '알림 부품 목록', 'https://parts.example.org/notify', '정한 시각에 보내는 부품', '알림의 핵심', '때맞춰 알려 주는 부품', FALSE, 'added'),
  (900000005, 1, 2, 8, 'release', TRUE, '작은 저장소 고르기', 'https://host.example.org/db', '반납일을 적어 둘 곳', '날짜를 기억해야 함', '자료를 담아 두는 곳', FALSE, 'added'),
  (900000007, 1, 1, 6, 'method', TRUE, '별 사진 모델', 'https://models.example.org/stars', '별자리를 알아보는 모델', '핵심 방법', '사진을 보고 답하는 모델', FALSE, 'added'),
  (900000017, 1, 1, 6, 'method', TRUE, '별 사진 모델', 'https://models.example.org/stars', '별자리를 알아보는 모델', '핵심 방법', '사진을 보고 답하는 모델', FALSE, 'kept'),
  (900000017, 1, 2, 4, 'data', TRUE, '별자리 그림 모음', 'https://data.example.org/sky', '이름이 붙은 밤하늘 사진', '맞는지 견줄 사진이 모자람', '정답이 붙은 사진', FALSE, 'added'),
  (900000008, 1, 1, 5, 'build', TRUE, '기록장 부품', 'https://parts.example.org/log', '숫자를 적고 견주는 화면', '화면의 핵심', '적어 두는 부품', FALSE, 'added'),
  (900000018, 1, 1, 5, 'build', TRUE, '기록장 부품', 'https://parts.example.org/log', '숫자를 적고 견주는 화면', '화면의 핵심', '적어 두는 부품', FALSE, 'kept'),
  (900000018, 1, 2, 9, 'verify', TRUE, '맛 견주는 기준', 'https://notes.example.org/taste', '잘 구워졌다고 볼 기준', '무엇이 나은지 정해야 견줌', '점수를 매기는 기준', TRUE, 'added'),
  (900000009, 1, 1, 11, 'goal', TRUE, '파일 지우기 주의 글', 'https://notes.example.org/delete', '되살릴 수 있는지', '지우면 되돌리기 어려움', '지우기 전에 볼 것', FALSE, 'added');

INSERT INTO scope_slot (scope_id, slot_id, included, reason) VALUES
  (900000001, 9, TRUE, '다 됐는지 잴 기준'),
  (900000001, 4, TRUE, '비 온 날을 알아야 미룰 수 있음'),
  (900000001, 2, TRUE, '날씨에 따라 날이 바뀜'),
  (900000001, 5, TRUE, '화면을 처음부터 만들지 않으려고'),
  (900000001, 6, FALSE, '이번에는 사진을 쓰지 않음'),
  (900000001, 8, TRUE, '돈이 드는 서비스는 쓸 수 없음'),
  (900000001, 10, TRUE, '비슷한 알림이 실제로 쓰이는지'),
  (900000002, 4, TRUE, '해마다 묶는 바탕'),
  (900000002, 5, TRUE, '화면을 처음부터 만들지 않으려고'),
  (900000003, 4, TRUE, '맞게 뽑았는지 견줄 자료'),
  (900000003, 2, TRUE, '핵심 방법'),
  (900000003, 5, TRUE, '뽑기 전에 문장을 나눠야 함'),
  (900000003, 10, TRUE, '다른 모임이 쓰는 방법'),
  (900000004, 4, TRUE, '지도에 칠할 값'),
  (900000004, 5, TRUE, '화면의 핵심'),
  (900000005, 5, TRUE, '알림의 핵심'),
  (900000005, 8, TRUE, '날짜를 기억해야 함'),
  (900000007, 6, TRUE, '핵심 방법'),
  (900000017, 6, TRUE, '핵심 방법'),
  (900000017, 4, TRUE, '맞는지 견줄 사진이 모자람'),
  (900000008, 5, TRUE, '화면의 핵심'),
  (900000018, 5, TRUE, '화면의 핵심'),
  (900000018, 9, TRUE, '무엇이 나은지 정해야 견줌'),
  (900000009, 11, TRUE, '지우면 되돌리기 어려움');

INSERT INTO human_intervention (hi_id, case_id, kind, candidate_id, answer, reason, occurred_at) VALUES
  (900000001, 900000002, 'scope_confirm', NULL, NULL, NULL, '2026-12-20 02:10:00'),
  (900000002, 900000003, 'scope_confirm', NULL, NULL, NULL, '2026-12-18 01:10:00'),
  (900000003, 900000004, 'scope_confirm', NULL, NULL, NULL, '2026-12-17 01:10:00'),
  (900000004, 900000005, 'scope_confirm', NULL, NULL, NULL, '2026-12-15 01:10:00'),
  (900000005, 900000007, 'scope_confirm', NULL, NULL, NULL, '2026-12-16 02:10:00'),
  (900000006, 900000008, 'scope_confirm', NULL, NULL, NULL, '2026-12-16 03:10:00'),
  (900000007, 900000008, 'scope_confirm', NULL, NULL, NULL, '2026-12-19 03:10:00');

-- ---------------------------------------------------------------------
-- 후보. 3번 서가: 고름 3(31·32·33) · 탈락 3(34·35·36) · 엇갈림 35 · 근거 없음 37(모델 기억에서 되살림)
-- ---------------------------------------------------------------------
INSERT INTO candidate (candidate_id, case_id, slot_id, first_scope_id, cand_name, origin, generality, item_key, created_at) VALUES
  (900000021, 900000002, 4, 900000002, '사진 날짜 읽개', 'search', 'general', 'demo-photo-date', '2026-12-20 02:20:00'),
  (900000022, 900000002, 5, 900000002, '해마다 사진첩', 'search', 'general', 'demo-year-album', '2026-12-20 02:21:00'),
  (900000031, 900000003, 4, 900000003, '회의록 예시 백 편', 'search', 'domain', 'demo-minutes-100', '2026-12-18 01:20:00'),
  (900000032, 900000003, 2, 900000003, '할 일 문장 고르기', 'search', 'domain', 'demo-task-pick', '2026-12-18 01:21:00'),
  (900000033, 900000003, 5, 900000003, '문장 가위', 'search', 'general', 'demo-sentence-cut', '2026-12-18 01:22:00'),
  (900000034, 900000003, 4, 900000003, '방송 대본 묶음', 'search', 'general', 'demo-script-pack', '2026-12-18 01:23:00'),
  (900000035, 900000003, 2, 900000003, '낱말 규칙 뽑개', 'search', 'general', 'demo-word-rule', '2026-12-18 01:24:00'),
  (900000036, 900000003, 5, 900000003, '긴 글 줄이개', 'search', 'general', 'demo-shortener', '2026-12-18 01:25:00'),
  (900000037, 900000003, 5, 900000003, '메모 속 달력 부품', 'model_memory', 'general', 'demo-memo-calendar', '2026-12-18 01:26:00'),
  (900000041, 900000004, 4, 900000004, '산책길 소리 기록', 'search', 'domain', 'demo-walk-noise', '2026-12-17 01:20:00'),
  (900000042, 900000004, 5, 900000004, '색칠 지도', 'search', 'general', 'demo-color-map', '2026-12-17 01:21:00'),
  (900000051, 900000005, 5, 900000005, '정한 시각 부르미', 'search', 'general', 'demo-timer', '2026-12-15 01:20:00'),
  (900000052, 900000005, 8, 900000005, '작은 표 저장소', 'search', 'general', 'demo-small-table', '2026-12-15 01:21:00'),
  (900000053, 900000005, 5, 900000005, '반납일 화면', 'search', 'domain', 'demo-return-page', '2026-12-15 01:22:00'),
  (900000054, 900000005, 5, 900000005, '알림 보내기', 'search', 'general', 'demo-notifier', '2026-12-15 01:23:00'),
  (900000071, 900000007, 6, 900000007, '별자리 눈', 'search', 'domain', 'demo-star-eye', '2026-12-16 02:20:00'),
  (900000072, 900000007, 6, 900000007, '밤하늘 견주기', 'search', 'domain', 'demo-sky-match', '2026-12-16 02:21:00'),
  (900000081, 900000008, 5, 900000008, '굽기 기록장', 'search', 'domain', 'demo-bake-log', '2026-12-16 03:20:00'),
  (900000082, 900000008, 5, 900000008, '두 줄 그래프', 'search', 'general', 'demo-two-line', '2026-12-16 03:21:00');

-- 사건 번호 = 후보 번호 × 10 + (1 모음 · 2 엶 · 3 고름/고르지 않음). 끝이 따로인 것은 검색과 못 본 곳
INSERT INTO research_event (event_id, case_id, scope_id, candidate_id, event_kind, field_label, query_text, site, page_url, title_line, reason, tokens_used, occurred_at) VALUES
  (900000001, 900000002, 900000002, NULL, 'search', '데이터', '사진 찍은 날짜 읽는 법', 'search.example.net', NULL, NULL, NULL, 120, '2026-12-20 02:19:00'),
  (900000002, 900000002, 900000002, NULL, 'blocked_robots', '라이브러리', NULL, 'closed.example.org', NULL, NULL, '사이트가 자동 수집을 막음(robots)', NULL, '2026-12-20 02:22:00'),
  (900000003, 900000003, 900000003, NULL, 'search', '알고리즘·모델·연구 방법', '회의록 할 일 뽑기', 'search.example.net', NULL, NULL, NULL, 340, '2026-12-18 01:19:00'),
  (900000004, 900000003, 900000003, NULL, 'blocked_robots', '데이터', NULL, 'archive.example.org', NULL, NULL, '사이트가 자동 수집을 막음(robots)', NULL, '2026-12-18 01:30:00'),
  (900000005, 900000003, 900000003, NULL, 'blocked_rate', '라이브러리', NULL, 'busy.example.org', NULL, NULL, '요청 속도 제한에 걸림', NULL, '2026-12-18 01:31:00'),
  (900000006, 900000003, 900000003, NULL, 'blocked_rate', '비슷한 서비스·선례', NULL, 'slow.example.net', NULL, NULL, '요청 간격 미정이라 열지 않음', NULL, '2026-12-18 01:32:00'),
  (900000007, 900000004, 900000004, NULL, 'search', '데이터', '산책길 소음 기록', 'search.example.net', NULL, NULL, NULL, 150, '2026-12-17 01:19:00'),
  (900000008, 900000005, 900000005, NULL, 'search', '라이브러리', '정한 시각에 알림 보내기', 'search.example.net', NULL, NULL, NULL, 210, '2026-12-15 01:19:00'),
  (900000009, 900000005, 900000005, NULL, 'blocked_robots', '인프라', NULL, 'members.example.org', NULL, NULL, '사이트가 자동 수집을 막음(robots)', NULL, '2026-12-15 01:30:00'),
  (900000010, 900000007, 900000007, NULL, 'search', '사전학습 모델', '별자리 알아보는 모델', 'search.example.net', NULL, NULL, NULL, 180, '2026-12-16 02:19:00'),
  (900000011, 900000008, 900000008, NULL, 'search', '라이브러리', '굽기 기록 견주기', 'search.example.net', NULL, NULL, NULL, 160, '2026-12-16 03:19:00'),
  (900000211, 900000002, 900000002, 900000021, 'collect', NULL, NULL, 'search.example.net', NULL, '사진 날짜 읽개 소개', NULL, NULL, '2026-12-20 02:21:30'),
  (900000212, 900000002, 900000002, 900000021, 'open', NULL, NULL, 'photo.example.org', 'https://photo.example.org/demo/21', '사진 날짜 읽개 소개', NULL, 747, '2026-12-20 02:41:00'),
  (900000221, 900000002, 900000002, 900000022, 'collect', NULL, NULL, 'search.example.net', NULL, NULL, NULL, NULL, '2026-12-20 02:22:30'),
  (900000311, 900000003, 900000003, 900000031, 'collect', NULL, NULL, 'search.example.net', NULL, '회의록 예시 백 편 안내', NULL, NULL, '2026-12-18 01:21:30'),
  (900000312, 900000003, 900000003, 900000031, 'open', NULL, NULL, 'data.example.org', 'https://data.example.org/demo/31', '회의록 예시 백 편 안내', NULL, 817, '2026-12-18 01:41:00'),
  (900000313, 900000003, 900000003, 900000031, 'select', NULL, NULL, NULL, NULL, NULL, '할 일이 표시돼 있어 바로 견줄 수 있음', NULL, '2026-12-18 01:51:00'),
  (900000321, 900000003, 900000003, 900000032, 'collect', NULL, NULL, 'search.example.net', NULL, '할 일 문장 고르기 소개', NULL, NULL, '2026-12-18 01:22:30'),
  (900000322, 900000003, 900000003, 900000032, 'open', NULL, NULL, 'papers.example.org', 'https://papers.example.org/demo/32', '할 일 문장 고르기 소개', NULL, 824, '2026-12-18 01:42:00'),
  (900000323, 900000003, 900000003, 900000032, 'select', NULL, NULL, NULL, NULL, NULL, '우리말 회의록에서 가장 잘 뽑음', NULL, '2026-12-18 01:52:00'),
  (900000331, 900000003, 900000003, 900000033, 'collect', NULL, NULL, 'search.example.net', NULL, '문장 가위 쓰는 법', NULL, NULL, '2026-12-18 01:23:30'),
  (900000332, 900000003, 900000003, 900000033, 'open', NULL, NULL, 'parts.example.org', 'https://parts.example.org/demo/33', '문장 가위 쓰는 법', NULL, 831, '2026-12-18 01:43:00'),
  (900000333, 900000003, 900000003, 900000033, 'select', NULL, NULL, NULL, NULL, NULL, '설치가 쉽고 우리말 문장을 잘 나눔', NULL, '2026-12-18 01:53:00'),
  (900000341, 900000003, 900000003, 900000034, 'collect', NULL, NULL, 'search.example.net', NULL, '방송 대본 묶음 안내', NULL, NULL, '2026-12-18 01:24:30'),
  (900000342, 900000003, 900000003, 900000034, 'open', NULL, NULL, 'data.example.org', 'https://data.example.org/demo/34', '방송 대본 묶음 안내', NULL, 838, '2026-12-18 01:44:00'),
  (900000343, 900000003, 900000003, 900000034, 'not_select', NULL, NULL, NULL, NULL, NULL, '회의록이 아니라 방송 대본이라 말투가 다름', NULL, '2026-12-18 01:54:00'),
  (900000351, 900000003, 900000003, 900000035, 'collect', NULL, NULL, 'search.example.net', NULL, '낱말 규칙 뽑개 소개', NULL, NULL, '2026-12-18 01:25:30'),
  (900000352, 900000003, 900000003, 900000035, 'open', NULL, NULL, 'papers.example.org', 'https://papers.example.org/demo/35', '낱말 규칙 뽑개 소개', NULL, 845, '2026-12-18 01:45:00'),
  (900000353, 900000003, 900000003, 900000035, 'not_select', NULL, NULL, NULL, NULL, NULL, '판정이 갈림 - 규칙을 모임마다 다시 써야 함', NULL, '2026-12-18 01:55:00'),
  (900000361, 900000003, 900000003, 900000036, 'collect', NULL, NULL, 'search.example.net', NULL, '긴 글 줄이개 소개', NULL, NULL, '2026-12-18 01:26:30'),
  (900000362, 900000003, 900000003, 900000036, 'open', NULL, NULL, 'parts.example.org', 'https://parts.example.org/demo/36', '긴 글 줄이개 소개', NULL, 852, '2026-12-18 01:46:00'),
  (900000363, 900000003, 900000003, 900000036, 'not_select', NULL, NULL, NULL, NULL, NULL, '할 일이 아니라 줄거리를 만듦', NULL, '2026-12-18 01:56:00'),
  (900000411, 900000004, 900000004, 900000041, 'collect', NULL, NULL, 'search.example.net', NULL, '산책길 소리 기록 안내', NULL, NULL, '2026-12-17 01:21:30'),
  (900000412, 900000004, 900000004, 900000041, 'open', NULL, NULL, 'data.example.org', 'https://data.example.org/demo/41', '산책길 소리 기록 안내', NULL, 887, '2026-12-17 01:41:00'),
  (900000413, 900000004, 900000004, 900000041, 'select', NULL, NULL, NULL, NULL, NULL, '길마다 잰 값이 있음', NULL, '2026-12-17 01:51:00'),
  (900000421, 900000004, 900000004, 900000042, 'collect', NULL, NULL, 'search.example.net', NULL, '색칠 지도 쓰는 법', NULL, NULL, '2026-12-17 01:22:30'),
  (900000422, 900000004, 900000004, 900000042, 'open', NULL, NULL, 'parts.example.org', 'https://parts.example.org/demo/42', '색칠 지도 쓰는 법', NULL, 894, '2026-12-17 01:42:00'),
  (900000423, 900000004, 900000004, 900000042, 'select', NULL, NULL, NULL, NULL, NULL, '값에 따라 색을 바꾸기 쉬움', NULL, '2026-12-17 01:52:00'),
  (900000511, 900000005, 900000005, 900000051, 'collect', NULL, NULL, 'search.example.net', NULL, '정한 시각 부르미 소개', NULL, NULL, '2026-12-15 01:21:30'),
  (900000512, 900000005, 900000005, 900000051, 'open', NULL, NULL, 'parts.example.org', 'https://parts.example.org/demo/51', '정한 시각 부르미 소개', NULL, 957, '2026-12-15 01:41:00'),
  (900000513, 900000005, 900000005, 900000051, 'select', NULL, NULL, NULL, NULL, NULL, '정한 시각에 맞춰 도는 가장 작은 부품', NULL, '2026-12-15 01:51:00'),
  (900000521, 900000005, 900000005, 900000052, 'collect', NULL, NULL, 'search.example.net', NULL, '작은 표 저장소 소개', NULL, NULL, '2026-12-15 01:22:30'),
  (900000522, 900000005, 900000005, 900000052, 'open', NULL, NULL, 'host.example.org', 'https://host.example.org/demo/52', '작은 표 저장소 소개', NULL, 964, '2026-12-15 01:42:00'),
  (900000523, 900000005, 900000005, 900000052, 'select', NULL, NULL, NULL, NULL, NULL, '따로 서버를 두지 않아도 됨', NULL, '2026-12-15 01:52:00'),
  (900000531, 900000005, 900000005, 900000053, 'collect', NULL, NULL, 'search.example.net', NULL, '반납일 화면 예시', NULL, NULL, '2026-12-15 01:23:30'),
  (900000532, 900000005, 900000005, 900000053, 'open', NULL, NULL, 'parts.example.org', 'https://parts.example.org/demo/53', '반납일 화면 예시', NULL, 971, '2026-12-15 01:43:00'),
  (900000533, 900000005, 900000005, 900000053, 'select', NULL, NULL, NULL, NULL, NULL, '도서관에서 쓰는 화면과 비슷함', NULL, '2026-12-15 01:53:00'),
  (900000541, 900000005, 900000005, 900000054, 'collect', NULL, NULL, 'search.example.net', NULL, '알림 보내기 소개', NULL, NULL, '2026-12-15 01:24:30'),
  (900000542, 900000005, 900000005, 900000054, 'open', NULL, NULL, 'parts.example.org', 'https://parts.example.org/demo/54', '알림 보내기 소개', NULL, 978, '2026-12-15 01:44:00'),
  (900000543, 900000005, 900000005, 900000054, 'select', NULL, NULL, NULL, NULL, NULL, '여러 곳으로 알림을 보냄', NULL, '2026-12-15 01:54:00'),
  (900000711, 900000007, 900000007, 900000071, 'collect', NULL, NULL, 'search.example.net', NULL, '별자리 눈 소개', NULL, NULL, '2026-12-16 02:21:30'),
  (900000712, 900000007, 900000007, 900000071, 'open', NULL, NULL, 'models.example.org', 'https://models.example.org/demo/71', '별자리 눈 소개', NULL, 1097, '2026-12-16 02:41:00'),
  (900000713, 900000007, 900000007, 900000071, 'select', NULL, NULL, NULL, NULL, NULL, '별자리 이름을 바로 알려 줌', NULL, '2026-12-16 02:51:00'),
  (900000721, 900000007, 900000007, 900000072, 'collect', NULL, NULL, 'search.example.net', NULL, '밤하늘 견주기 소개', NULL, NULL, '2026-12-16 02:22:30'),
  (900000722, 900000007, 900000007, 900000072, 'open', NULL, NULL, 'models.example.org', 'https://models.example.org/demo/72', '밤하늘 견주기 소개', NULL, 1104, '2026-12-16 02:42:00'),
  (900000723, 900000007, 900000007, 900000072, 'not_select', NULL, NULL, NULL, NULL, NULL, '사진이 흐리면 답하지 못함', NULL, '2026-12-16 02:52:00'),
  (900000811, 900000008, 900000008, 900000081, 'collect', NULL, NULL, 'search.example.net', NULL, '굽기 기록장 소개', NULL, NULL, '2026-12-16 03:21:30'),
  (900000812, 900000008, 900000008, 900000081, 'open', NULL, NULL, 'parts.example.org', 'https://parts.example.org/demo/81', '굽기 기록장 소개', NULL, 1167, '2026-12-16 03:41:00'),
  (900000813, 900000008, 900000008, 900000081, 'select', NULL, NULL, NULL, NULL, NULL, '온도와 시간을 함께 적음', NULL, '2026-12-16 03:51:00'),
  (900000821, 900000008, 900000008, 900000082, 'collect', NULL, NULL, 'search.example.net', NULL, '두 줄 그래프 쓰는 법', NULL, NULL, '2026-12-16 03:22:30'),
  (900000822, 900000008, 900000008, 900000082, 'open', NULL, NULL, 'parts.example.org', 'https://parts.example.org/demo/82', '두 줄 그래프 쓰는 법', NULL, 1174, '2026-12-16 03:42:00'),
  (900000823, 900000008, 900000008, 900000082, 'select', NULL, NULL, NULL, NULL, NULL, '두 번 구운 것을 겹쳐 보임', NULL, '2026-12-16 03:52:00'),
  (900000371, 900000003, 900000003, 900000037, 'reopen', NULL, NULL, NULL, NULL, NULL, '사람이 되살림 - 아직 열어 본 쪽이 없음', NULL, '2026-12-18 03:10:00');

INSERT INTO source_path (candidate_id, open_event_id) VALUES
  (900000021, 900000212),
  (900000031, 900000312),
  (900000032, 900000322),
  (900000033, 900000332),
  (900000034, 900000342),
  (900000035, 900000352),
  (900000036, 900000362),
  (900000041, 900000412),
  (900000042, 900000422),
  (900000051, 900000512),
  (900000052, 900000522),
  (900000053, 900000532),
  (900000054, 900000542),
  (900000071, 900000712),
  (900000072, 900000722),
  (900000081, 900000812),
  (900000082, 900000822);

INSERT INTO judgement (judgement_id, candidate_id, judge_kind, label, confidence, engine_version_id, judged_at) VALUES
  (900000001, 900000031, 'llm', 'use', 0.9100, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-18 02:00:00'),
  (900000002, 900000032, 'llm', 'use', 0.8800, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-18 02:00:00'),
  (900000003, 900000033, 'llm', 'use', 0.8400, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-18 02:00:00'),
  (900000004, 900000034, 'llm', 'irrelevant', 0.7900, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-18 02:00:00'),
  (900000005, 900000035, 'llm', 'use', 0.5400, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-18 02:00:00'),
  (900000006, 900000035, 'human', 'irrelevant', NULL, NULL, '2026-12-18 02:30:00'),
  (900000007, 900000036, 'llm', 'irrelevant', 0.8200, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-18 02:00:00'),
  (900000008, 900000041, 'llm', 'use', 0.8700, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-17 02:00:00'),
  (900000009, 900000042, 'llm', 'use', 0.9000, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-17 02:00:00'),
  (900000010, 900000051, 'llm', 'use', 0.9300, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-15 02:00:00'),
  (900000011, 900000052, 'llm', 'use', 0.8900, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-15 02:00:00'),
  (900000012, 900000053, 'llm', 'use', 0.8600, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-15 02:00:00'),
  (900000013, 900000054, 'llm', 'use', 0.7700, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-15 02:00:00'),
  (900000014, 900000071, 'llm', 'use', 0.8100, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-16 03:00:00'),
  (900000015, 900000072, 'llm', 'unknown', 0.4900, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-16 03:00:00'),
  (900000016, 900000081, 'llm', 'use', 0.8500, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-16 04:00:00'),
  (900000017, 900000082, 'llm', 'use', 0.7200, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), '2026-12-16 04:00:00');

-- ---------------------------------------------------------------------
-- 숫자 증명 — 세는 규칙과 식은 research R-17. 아래는 손으로 센 값이다.
--   3번: 모은 것 6 · 목록 5 · 함께 3(31·32·34) → N̂ = 7×6÷4 − 1 = 9.5, 합집합 8 → 1.5 → 2, 범위 −1.98~4.98 → 0~5
--   5번: 모은 것 4 · 목록 3 · 함께 2(51·52)    → N̂ = 5×4÷3 − 1 = 5.67, 합집합 5 → 0.67 → 1, 범위 −1.40~2.73 → 0~3
--   4·7·8번: 비교 목록이 없어 추정 불가
-- ---------------------------------------------------------------------
INSERT INTO other_tool_result (otr_id, case_id, tool_alias, run_no, item_key) VALUES
  (900000001, 900000003, '도구 1', 1, 'demo-minutes-100'),
  (900000002, 900000003, '도구 1', 1, 'demo-task-pick'),
  (900000003, 900000003, '도구 1', 1, 'demo-script-pack'),
  (900000004, 900000003, '도구 2', 1, 'demo-minutes-100'),
  (900000005, 900000003, '도구 2', 1, 'demo-voice-note'),
  (900000006, 900000003, '도구 2', 1, 'demo-weekly-list'),
  (900000007, 900000005, '도구 1', 1, 'demo-timer'),
  (900000008, 900000005, '도구 1', 1, 'demo-small-table'),
  (900000009, 900000005, '도구 1', 1, 'demo-paper-card');

INSERT INTO research_bundle (bundle_id, case_id, version_no, scope_id, engine_version_id, seen_count, overlap_count, outside_count, est_missing, est_low, est_high, created_at) VALUES
  (900000003, 900000003, 1, 900000003, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), 6, 3, 3, 2, 0, 5, '2026-12-18 03:00:00'),
  (900000004, 900000004, 1, 900000004, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), 2, 0, 2, NULL, NULL, NULL, '2026-12-17 03:00:00'),
  (900000005, 900000005, 1, 900000005, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), 4, 2, 2, 1, 0, 3, '2026-12-15 03:00:00'),
  (900000007, 900000007, 1, 900000007, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), 2, 0, 2, NULL, NULL, NULL, '2026-12-16 04:00:00'),
  (900000008, 900000008, 1, 900000008, (SELECT engine_version_id FROM champion WHERE kind = 'engine'), 2, 0, 2, NULL, NULL, NULL, '2026-12-16 05:00:00');

INSERT INTO bundle_proof (bundle_id, n_route_a, n_route_b, common_found, est_status, formula, optimistic_note) VALUES
  (900000003, 6, 5, 3, 'estimated', 'chapman', '낙관적일 수 있음 - 두 경로가 서로 기대면 적게 나옴'),
  (900000004, 2, 0, 0, 'not_estimable', 'chapman', '낙관적일 수 있음 - 두 경로가 서로 기대면 적게 나옴'),
  (900000005, 4, 3, 2, 'estimated', 'chapman', '낙관적일 수 있음 - 두 경로가 서로 기대면 적게 나옴'),
  (900000007, 2, 0, 0, 'not_estimable', 'chapman', '낙관적일 수 있음 - 두 경로가 서로 기대면 적게 나옴'),
  (900000008, 2, 0, 0, 'not_estimable', 'chapman', '낙관적일 수 있음 - 두 경로가 서로 기대면 적게 나옴');

-- 3번 선택은 초안이고 근거 없는 37 이 섞여 있어 확정이 막힌다(G2)
INSERT INTO selection (selection_id, case_id, bundle_id, status, confirmed_at) VALUES
  (900000003, 900000003, 900000003, 'draft', NULL),
  (900000004, 900000004, 900000004, 'confirmed', '2026-12-17 04:00:00'),
  (900000005, 900000005, 900000005, 'confirmed', '2026-12-15 04:00:00');
INSERT INTO selection_item (selection_id, candidate_id) VALUES
  (900000003, 900000031), (900000003, 900000032), (900000003, 900000033), (900000003, 900000037),
  (900000004, 900000041), (900000004, 900000042),
  (900000005, 900000051), (900000005, 900000052), (900000005, 900000053), (900000005, 900000054);

-- ---------------------------------------------------------------------
-- 셋업 두 판 — 1판은 고정(검사 모두 통과), 2판은 초안(알림 보내기가 검사 불통과 → G5)
-- ---------------------------------------------------------------------
INSERT INTO env_card (env_card_id, user_id, language, framework, dependencies, updated_at) VALUES
  (900000001, 900000001, 'Python 3.12', '작은 웹 틀', '표 저장소 하나', '2026-12-15 04:10:00');

INSERT INTO file_blob (ref, media_type, body, created_at) VALUES
  ('84398633ac9292661140ea4c1c3012d4accc9d284bc6b60a1cfa38d928f95045', 'application/yaml', '# [시연] 작은 도서관의 반납 알림 - 띄우지 않는 예시
services:
  timer:
    image: demo.example.org/timer:1
  table:
    image: demo.example.org/small-table:1
  page:
    image: demo.example.org/return-page:1
', '2026-12-15 04:20:00'),
  ('4407faea24236d2f63d36c9945bc883b0dea2c8f3f1f7f4909e22b7e85a9cf8e', 'text/plain', '[시연] 셋업 설계도
조사 건 번호: 900000005
부품: 정한 시각 부르미 - 작은 표 저장소 - 반납일 화면
', '2026-12-15 04:20:00'),
  ('746d3c40ab2aa13416e15ad9daca289a9cd22c8139bbcf6516b4c4e7155f5cba', 'application/json', '{"name": "demo-sbom", "packages": ["demo-timer", "demo-small-table", "demo-return-page"]}', '2026-12-15 04:20:00');

INSERT INTO setup_version (setup_id, case_id, selection_id, env_card_id, version_no, base_setup_id, status, compose_ref, blueprint_ref, fixed_at) VALUES
  (900000001, 900000005, 900000005, 900000001, 1, NULL, 'fixed', '84398633ac9292661140ea4c1c3012d4accc9d284bc6b60a1cfa38d928f95045', '4407faea24236d2f63d36c9945bc883b0dea2c8f3f1f7f4909e22b7e85a9cf8e', '2026-12-15 05:00:00');
INSERT INTO setup_version (setup_id, case_id, selection_id, env_card_id, version_no, base_setup_id, status, compose_ref, blueprint_ref, fixed_at) VALUES
  (900000002, 900000005, 900000005, 900000001, 2, 900000001, 'draft', NULL, NULL, NULL);
INSERT INTO setup_part (setup_id, candidate_id, grade, included, conflict_warning) VALUES
  (900000001, 900000051, 'required', TRUE, NULL),
  (900000001, 900000052, 'required', TRUE, NULL),
  (900000001, 900000053, 'recommended', TRUE, NULL),
  (900000002, 900000051, 'required', TRUE, NULL),
  (900000002, 900000052, 'required', TRUE, NULL),
  (900000002, 900000053, 'recommended', TRUE, NULL),
  (900000002, 900000054, 'optional', TRUE, '정한 시각 부르미와 같은 포트를 씀');
INSERT INTO scan_result (scan_id, setup_id, candidate_id, sbom_ref, maint_score, vuln_found, passed, fail_reason, scanned_at) VALUES
  (900000001, 900000001, 900000051, '746d3c40ab2aa13416e15ad9daca289a9cd22c8139bbcf6516b4c4e7155f5cba', 8.50, FALSE, TRUE, NULL, '2026-12-15 04:30:00'),
  (900000002, 900000001, 900000052, '746d3c40ab2aa13416e15ad9daca289a9cd22c8139bbcf6516b4c4e7155f5cba', 9.10, FALSE, TRUE, NULL, '2026-12-15 04:31:00'),
  (900000003, 900000001, 900000053, '746d3c40ab2aa13416e15ad9daca289a9cd22c8139bbcf6516b4c4e7155f5cba', NULL, FALSE, TRUE, NULL, '2026-12-15 04:32:00'),
  (900000004, 900000002, 900000051, '746d3c40ab2aa13416e15ad9daca289a9cd22c8139bbcf6516b4c4e7155f5cba', 8.50, FALSE, TRUE, NULL, '2026-12-19 04:30:00'),
  (900000005, 900000002, 900000052, '746d3c40ab2aa13416e15ad9daca289a9cd22c8139bbcf6516b4c4e7155f5cba', 9.10, FALSE, TRUE, NULL, '2026-12-19 04:31:00'),
  (900000006, 900000002, 900000053, '746d3c40ab2aa13416e15ad9daca289a9cd22c8139bbcf6516b4c4e7155f5cba', NULL, FALSE, TRUE, NULL, '2026-12-19 04:32:00'),
  (900000007, 900000002, 900000054, NULL, 3.20, TRUE, FALSE, '알려진 취약점 1건', '2026-12-19 04:33:00');

-- ---------------------------------------------------------------------
-- 운영 — 판정 모델 판 셋(탈락·보류·승인 대기), 승인 대기 둘, 알림 셋
-- ---------------------------------------------------------------------
INSERT INTO engine_version (engine_version_id, kind, version_label, status, irreversible, base_version_id, created_at) VALUES
  (900000001, 'judge_model', 'demo-judge-1', 'failed', FALSE, NULL, '2026-12-18 06:00:00'),
  (900000002, 'judge_model', 'demo-judge-2', 'held', FALSE, NULL, '2026-12-19 06:00:00'),
  (900000003, 'judge_model', 'demo-judge-3', 'awaiting_approval', TRUE, NULL, '2026-12-20 06:00:00');
INSERT INTO judge_gate_result (engine_version_id, gate_spec_sha, devset_sha, stage_reached, verdict, miss10, miss10_lo, miss10_hi, random_miss10, random_lo, random_hi, domain_json, p95_ms, memory_mb, image_mb, leak_overlap, cells_json, reasons) VALUES
  (900000001, 'demo-gate-spec', 'demo-devset', 'evaluate', 'failed', 0.310000, 0.250000, 0.370000, 0.540000, 0.480000, 0.600000, '{"demo-a": 0.35, "demo-b": 0.27}', 42.000, 310.000, 480.000, 0,
   '{"random": "pass", "recall": "fail", "champion": "not_applicable", "domain_values": "pass", "domain_champion": "not_applicable", "p95": "pass", "memory": "pass", "image": "pass", "train_seconds": "pass", "leak": "pass"}', 'recall@10 0.69 - 기준 0.8 보다 낮음'),
  (900000002, 'demo-gate-spec', 'demo-devset', 'evaluate', 'held', 0.120000, 0.080000, 0.170000, 0.540000, 0.480000, 0.600000, '{"demo-a": 0.13, "demo-b": 0.11}', NULL, NULL, 480.000, 0,
   '{"random": "pass", "recall": "pass", "champion": "not_applicable", "domain_values": "pass", "domain_champion": "not_applicable", "p95": "not_measured", "memory": "not_measured", "image": "pass", "train_seconds": "pass", "leak": "pass"}', '응답 시간과 메모리를 재지 못함'),
  (900000003, 'demo-gate-spec', 'demo-devset', 'done', 'passed', 0.090000, 0.050000, 0.140000, 0.540000, 0.480000, 0.600000, '{"demo-a": 0.10, "demo-b": 0.08}', 38.000, 300.000, 470.000, 0,
   '{"random": "pass", "recall": "pass", "champion": "not_applicable", "domain_values": "pass", "domain_champion": "not_applicable", "p95": "pass", "memory": "pass", "image": "pass", "train_seconds": "pass", "leak": "pass"}', NULL);

INSERT INTO approval_request (approval_id, target_kind, engine_version_id, case_id, status, decided_by, requested_at, decided_at) VALUES
  (900000001, 'engine_version', 900000003, NULL, 'pending', NULL, '2026-12-20 06:10:00', NULL),
  (900000002, 'research_case', NULL, 900000009, 'pending', NULL, '2026-12-21 01:06:00', NULL),
  (900000003, 'research_case', NULL, 900000006, 'rejected', 900000002, '2026-12-16 01:06:00', '2026-12-16 02:00:00');

INSERT INTO ops_notification (note_id, engine_version_id, kind, message, created_at, read_by, read_at) VALUES
  (900000001, 900000001, 'failed', '[시연] demo-judge-1 이 관문에서 떨어짐', '2026-12-18 06:05:00', 900000002, '2026-12-18 07:00:00'),
  (900000002, 900000002, 'held', '[시연] demo-judge-2 는 재지 못한 칸이 있어 보류', '2026-12-19 06:05:00', NULL, NULL),
  (900000003, 900000003, 'approval_wait', '[시연] demo-judge-3 이 운영자 승인을 기다림', '2026-12-20 06:10:00', NULL, NULL);
