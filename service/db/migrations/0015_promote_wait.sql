-- 0015_promote_wait.sql — 관문을 통과한 판이 저절로 올라가기까지의 시간 (결정 068)
-- updated_at 도 뜻이 있다: 이 줄이 생기기 전에 통과한 판은 이때부터 센다(배포하자마자 옛 판이 올라가지 않게)
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'ops.promote_wait_minutes', '10', NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'ops.promote_wait_minutes');
