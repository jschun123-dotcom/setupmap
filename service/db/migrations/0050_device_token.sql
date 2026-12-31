-- 0050_device_token.sql — 로그인 없이 쓰던 AI의 도구가 받는 좁은 토큰 (이슈 #607, data-model X69)
-- 더하기만 한다. 옛 판은 이 표를 모르고 지나가고, 되돌리면 이 토큰은 모두 401 이 된다
-- 사람, 의도 글, 후보 이름은 어디에도 적지 않는다. made_from 은 주소가 아니라 그날만 쓰는 열쇠로 섞은 값이고 다음 날 지운다
CREATE TABLE IF NOT EXISTS device_token (
  device_id   INTEGER      NOT NULL,
  token_hash  VARCHAR(64)  NOT NULL,
  made_on     VARCHAR(10)  NOT NULL,
  made_from   VARCHAR(64)  NULL,
  created_at  TIMESTAMP    NOT NULL,
  used_on     VARCHAR(10)  NULL,
  used_today  INTEGER      NOT NULL,
  used_total  INTEGER      NOT NULL,
  revoked_at  TIMESTAMP    NULL,
  CONSTRAINT pk_device_token PRIMARY KEY (device_id),
  CONSTRAINT uq_device_hash UNIQUE (token_hash)
);
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'device_token', 1 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'device_token');
-- 근거 자료 없는 시작값이고 사람 확인 전이다. 0 이면 멈춘다
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'device.per_day', '200', NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'device.per_day');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'device.per_address', '50', NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'device.per_address');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'device.calls_each', '100', NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'device.calls_each');
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'device.calls_all', '2000', NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'device.calls_all');
