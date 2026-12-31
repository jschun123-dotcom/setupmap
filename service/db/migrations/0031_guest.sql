-- 0031_guest.sql — 공개 체험 계정 (결정 073, data-model X48)
-- 체험 계정이 언어 모델을 부르는 일을 시작한 기록. 하루에 몇 번인지 세는 데만 쓴다
-- kind: research = 새 조사나 추가 조사, rework = 범위안과 셋업을 다시 만드는 것처럼 그 안에서 한 번 더 부르는 일
CREATE TABLE IF NOT EXISTS guest_use (
  use_id   INTEGER      NOT NULL,
  user_id  INTEGER      NOT NULL,
  kind     VARCHAR(20)  NOT NULL,
  used_at  TIMESTAMP    NOT NULL,
  CONSTRAINT pk_guest_use PRIMARY KEY (use_id),
  CONSTRAINT fk_gu_user FOREIGN KEY (user_id) REFERENCES app_user (user_id),
  CONSTRAINT chk_gu_kind CHECK (kind IN ('research','rework'))
);
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'guest_use', d.n FROM (SELECT COALESCE(MAX(use_id), 0) + 1 AS n FROM guest_use WHERE use_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'guest_use');

-- 아이디와 비밀번호는 여기 적지 않는다. 운영자가 python -m fogmap_web.guest_user 로 넣는다
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT d.k, d.v, NULL, CURRENT_TIMESTAMP FROM (
  SELECT 'guest.login_id' AS k, NULL AS v UNION ALL SELECT 'guest.password', NULL
  UNION ALL SELECT 'guest.max_running', '1' UNION ALL SELECT 'guest.per_day', '10') d
WHERE NOT EXISTS (SELECT 1 FROM service_setting s WHERE s.setting_key = d.k);
