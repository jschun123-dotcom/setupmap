-- 예시 자료의 제목과 이름에서 [시연]·(시연) 글자를 뗀다. 쓰는 사람에게는 서비스 화면이지 시연 화면이 아니다(사람 12-22).
-- 예시인지는 번호(900000001 부터)로 가르고, 둘러보기 화면의 띠가 알린다. 사람이 고친 글은 그 글자가 없으면 그대로다.
UPDATE app_user SET display_name = REPLACE(display_name, ' (시연)', '') WHERE user_id >= 900000000 AND display_name LIKE '%(시연)%';
UPDATE organization SET org_name = REPLACE(org_name, ' (시연)', '') WHERE org_id >= 900000000 AND org_name LIKE '%(시연)%';
UPDATE research_case SET idea_text = REPLACE(idea_text, '[시연] ', '') WHERE case_id >= 900000000 AND idea_text LIKE '[시연]%';
UPDATE ops_notification SET message = REPLACE(message, '[시연] ', '') WHERE note_id >= 900000000 AND message LIKE '[시연]%';
