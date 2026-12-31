-- 0048_training_data.sql — 운영자가 웹에서 올리고 고치는 학습 자료 (이슈 #582, 결정 147, data-model X67)
-- 더하기만 한다. 옛 판은 이 표들을 모르고 지나가고, 되돌려도 표는 그대로 둔다. 떠 있는 판정 모델은 이 표를 읽지 않는다
-- 임시 자리: 저장하거나 버리면 줄(training_row)은 지운다. 고친 기록에는 글을 옮기지 않는다(개인 정보가 든 줄을 빼도 기록에 남지 않게)
CREATE TABLE IF NOT EXISTS training_draft (
  draft_id      INTEGER      NOT NULL,
  open_mark     VARCHAR(4)   NULL,
  from_version  INTEGER      NULL,
  base_version  VARCHAR(8)   NOT NULL,
  exam_sha      VARCHAR(64)  NOT NULL,
  status        VARCHAR(10)  NOT NULL,
  created_by    INTEGER      NOT NULL,
  created_at    TIMESTAMP    NOT NULL,
  closed_at     TIMESTAMP    NULL,
  CONSTRAINT pk_training_draft PRIMARY KEY (draft_id),
  -- 한 번에 하나만 열린다: 열린 것만 'open' 을 갖고, 닫으면 비운다
  CONSTRAINT uq_trd_open UNIQUE (open_mark),
  CONSTRAINT fk_trd_user FOREIGN KEY (created_by) REFERENCES app_user (user_id),
  CONSTRAINT chk_trd_status CHECK (status IN ('open','saved','dropped'))
);
CREATE TABLE IF NOT EXISTS training_row (
  draft_id   INTEGER       NOT NULL,
  row_no     INTEGER       NOT NULL,
  purpose    TEXT          NOT NULL,
  item_name  VARCHAR(300)  NOT NULL,
  kind       VARCHAR(40)   NOT NULL,
  opened_on  VARCHAR(40)   NOT NULL,
  source     VARCHAR(500)  NOT NULL,
  allowed    VARCHAR(40)   NOT NULL,
  removed    INTEGER       NOT NULL,
  CONSTRAINT pk_training_row PRIMARY KEY (draft_id, row_no),
  CONSTRAINT fk_trr_draft FOREIGN KEY (draft_id) REFERENCES training_draft (draft_id),
  CONSTRAINT chk_trr_removed CHECK (removed IN (0, 1))
);
CREATE TABLE IF NOT EXISTS training_edit (
  draft_id   INTEGER       NOT NULL,
  edit_no    INTEGER       NOT NULL,
  row_no     INTEGER       NOT NULL,
  action     VARCHAR(10)   NOT NULL,
  changed    VARCHAR(200)  NULL,
  reason     VARCHAR(500)  NOT NULL,
  actor_id   INTEGER       NOT NULL,
  acted_at   TIMESTAMP     NOT NULL,
  CONSTRAINT pk_training_edit PRIMARY KEY (draft_id, edit_no),
  CONSTRAINT fk_tre_draft FOREIGN KEY (draft_id) REFERENCES training_draft (draft_id),
  CONSTRAINT fk_tre_user FOREIGN KEY (actor_id) REFERENCES app_user (user_id),
  CONSTRAINT chk_tre_action CHECK (action IN ('edit','remove','restore'))
);
CREATE TABLE IF NOT EXISTS training_version (
  version_no     INTEGER       NOT NULL,
  draft_id       INTEGER       NOT NULL,
  from_version   INTEGER       NULL,
  base_version   VARCHAR(8)    NOT NULL,
  exam_sha       VARCHAR(64)   NOT NULL,
  data_hash      VARCHAR(64)   NOT NULL,
  row_count      INTEGER       NOT NULL,
  added_count    INTEGER       NOT NULL,
  removed_count  INTEGER       NOT NULL,
  edited_count   INTEGER       NOT NULL,
  note           VARCHAR(500)  NULL,
  body           LONGTEXT      NOT NULL,
  saved_by       INTEGER       NOT NULL,
  saved_at       TIMESTAMP     NOT NULL,
  CONSTRAINT pk_training_version PRIMARY KEY (version_no),
  CONSTRAINT uq_trv_draft UNIQUE (draft_id),
  CONSTRAINT fk_trv_draft FOREIGN KEY (draft_id) REFERENCES training_draft (draft_id),
  CONSTRAINT fk_trv_user FOREIGN KEY (saved_by) REFERENCES app_user (user_id)
);
-- 지워 달라는 요청: 무엇을(출처와 목적 글의 해시), 왜, 누가, 언제. 어느 판에서 이어 고치거나 다시 올려도 이 자료는 들지 않는다. 글과 이름은 옮기지 않는다
CREATE TABLE IF NOT EXISTS training_erasure (
  erasure_no    INTEGER       NOT NULL,
  draft_id      INTEGER       NOT NULL,
  source_key    VARCHAR(16)   NOT NULL,
  goal_key      VARCHAR(16)   NOT NULL,
  reason        VARCHAR(500)  NOT NULL,
  asked_by      INTEGER       NOT NULL,
  asked_at      TIMESTAMP     NOT NULL,
  withdrawn_at  TIMESTAMP     NULL,
  CONSTRAINT pk_training_erasure PRIMARY KEY (erasure_no),
  CONSTRAINT fk_ter_draft FOREIGN KEY (draft_id) REFERENCES training_draft (draft_id),
  CONSTRAINT fk_ter_user FOREIGN KEY (asked_by) REFERENCES app_user (user_id)
);
-- 큰 파일을 나눠 보내는 동안의 조각. 마지막 조각이 오면 한 번에 임시 자리로 옮기고 지운다. 실패하면 모두 지운다
-- draft_id: 올리기 시작할 때 열려 있던 임시 자리(없었으면 비움). 그 사이 바뀌었으면 받지 않고, 임시 자리를 닫으면 조각도 모두 지운다
CREATE TABLE IF NOT EXISTS training_piece (
  upload_key  VARCHAR(36)  NOT NULL,
  part_no     INTEGER      NOT NULL,
  part_count  INTEGER      NOT NULL,
  draft_id    INTEGER      NULL,
  user_id     INTEGER      NOT NULL,
  row_count   INTEGER      NOT NULL,
  body        LONGTEXT     NOT NULL,
  created_at  TIMESTAMP    NOT NULL,
  CONSTRAINT pk_training_piece PRIMARY KEY (upload_key, part_no),
  CONSTRAINT fk_trp_user FOREIGN KEY (user_id) REFERENCES app_user (user_id)
);
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'training_erasure', 1 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'training_erasure');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'training_draft', 1 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'training_draft');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'training_version', 1 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'training_version');
