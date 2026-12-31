-- 0014_shared_map.sql — 쓰던 AI 안에서 한 조사의 지도를 링크로 보이기 (결정 069, #295, data-model X41)
-- 열쇠는 해시로만 둔다. 표를 본 사람도 링크를 만들 수 없다. 지도 글은 서버의 엔진이 기록으로 그린 것이고 file_blob 에 두지 않는다
-- (file_blob 은 같은 내용을 나눠 써서, 한 사람이 지우면 남의 것도 사라진다)
CREATE TABLE IF NOT EXISTS shared_map (
  map_id      INTEGER      NOT NULL,
  user_id     INTEGER      NOT NULL,
  key_hash    VARCHAR(64)  NOT NULL,
  body        LONGTEXT     NOT NULL,
  created_at  TIMESTAMP    NOT NULL,
  expires_at  TIMESTAMP    NOT NULL,
  CONSTRAINT pk_shared_map PRIMARY KEY (map_id),
  CONSTRAINT uq_shared_map_key UNIQUE (key_hash),
  CONSTRAINT fk_shm_user FOREIGN KEY (user_id) REFERENCES app_user (user_id)
);
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'shared_map', d.n FROM (SELECT COALESCE(MAX(map_id), 0) + 1 AS n FROM shared_map WHERE map_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'shared_map');
