-- 0049_training_run.sql — 웹에서 누른 다시 학습과 배포 (이슈 #582 단계 2와 3, 결정 148, 151, data-model X68)
-- 더하기만 한다. 옛 판은 이 표와 칸을 모르고 지나간다
-- 열쇠는 여기 적지 않는다. training_link 는 worker 가 열쇠를 가졌는지만 적는다(api 에는 열쇠를 주지 않는다)
CREATE TABLE IF NOT EXISTS training_run (
  run_no             INTEGER        NOT NULL,
  version_no         INTEGER        NOT NULL,
  version_label      VARCHAR(50)    NOT NULL,
  release_number     INTEGER        NULL,
  state              VARCHAR(10)    NOT NULL,
  open_mark          VARCHAR(4)     NULL,
  stage              VARCHAR(10)    NULL,
  reason             VARCHAR(1000)  NULL,
  pipeline_id        INTEGER        NULL,
  pipeline_url       VARCHAR(300)   NULL,
  data_hash          VARCHAR(64)    NULL,
  manifest_sha       VARCHAR(64)    NULL,
  engine_version_id  INTEGER        NULL,
  asked_by           INTEGER        NOT NULL,
  asked_at           TIMESTAMP      NOT NULL,
  moved_at           TIMESTAMP      NOT NULL,
  deploy_state       VARCHAR(10)    NULL,
  deploy_reason      VARCHAR(1000)  NULL,
  -- 부를 때마다 새로 만들어 변수로 넘기는 표. GitLab 의 답보다 먼저 온 배포 작업을 이것으로 알아보고 번호를 적는다
  deploy_ticket      VARCHAR(32)    NULL,
  deploy_pipeline_id INTEGER        NULL,
  deploy_url         VARCHAR(300)   NULL,
  deploy_moved_at    TIMESTAMP      NULL,
  CONSTRAINT pk_training_run PRIMARY KEY (run_no),
  CONSTRAINT uq_tru_label UNIQUE (version_label),
  -- 한 번에 하나만 학습한다: 끝나지 않은 것만 'open' 을 갖는다
  CONSTRAINT uq_tru_open UNIQUE (open_mark),
  CONSTRAINT fk_tru_version FOREIGN KEY (version_no) REFERENCES training_version (version_no),
  CONSTRAINT fk_tru_engine FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT fk_tru_user FOREIGN KEY (asked_by) REFERENCES app_user (user_id),
  CONSTRAINT chk_tru_state CHECK (state IN ('asked','called','running','passed','failed','lost')),
  CONSTRAINT chk_tru_deploy CHECK (deploy_state IS NULL OR deploy_state IN ('asked','called','running','done','failed','lost'))
);
CREATE TABLE IF NOT EXISTS training_link (
  link_name  VARCHAR(20)  NOT NULL,
  has_key    INTEGER      NOT NULL,
  told_at    TIMESTAMP    NOT NULL,
  CONSTRAINT pk_training_link PRIMARY KEY (link_name),
  CONSTRAINT chk_trl_key CHECK (has_key IN (0, 1))
);
-- 1 이면 저절로 승격하지 않고 운영자의 누름을 기다린다(결정 148: 웹에서 올린 자료의 판)
ALTER TABLE release_record ADD COLUMN hand_only INTEGER NULL;
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'training_run', 1 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'training_run');
