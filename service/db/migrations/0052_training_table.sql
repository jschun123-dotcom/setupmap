-- 0052_training_table.sql — 판정 모델이 배우는 학습 데이터 그 자체를 화면에 보이는 표 (이슈 #636, 결정 156, data-model X71)
-- 더하기만 한다. 옛 판은 이 표들을 모르고 지나간다. 러너의 CI 가 줄과 피처의 값을 만들어 올리고, 웹은 보이기만 한다. 학습은 이 표를 읽지 않는다
-- 시험 묶음의 줄은 올리지 않는다. 문제 수만 적는다
CREATE TABLE IF NOT EXISTS training_table (
  table_no     INTEGER       NOT NULL,
  data_hash    VARCHAR(64)   NOT NULL,
  version_no   INTEGER       NULL,
  base_rows    INTEGER       NOT NULL,
  row_count    INTEGER       NOT NULL,
  study_count  INTEGER       NOT NULL,
  exam_count   INTEGER       NOT NULL,
  features     VARCHAR(1000) NOT NULL,
  state        VARCHAR(10)   NOT NULL,
  parts        INTEGER       NOT NULL,
  rows_erased  INTEGER       NOT NULL,
  made_at      TIMESTAMP     NOT NULL,
  CONSTRAINT pk_training_table PRIMARY KEY (table_no),
  CONSTRAINT chk_ttb_state CHECK (state IN ('loading','ready')),
  CONSTRAINT fk_ttb_version FOREIGN KEY (version_no) REFERENCES training_version (version_no)
);
-- 목적 글은 연구마다 하나라 줄에서 떼어 둔다. erased 가 1이면 지워 달라는 요청으로 글과 줄을 지운 자리(올리는 중에 그 연구의 줄이 뒤에 와도 잘못된 줄과 가름). source_key, goal_key: 지워 달라는 요청(training_erasure)과 견주는 해시
CREATE TABLE IF NOT EXISTS training_table_study (
  table_no    INTEGER       NOT NULL,
  study_no    INTEGER       NOT NULL,
  purpose     TEXT          NOT NULL,
  domain      VARCHAR(40)   NOT NULL,
  month       VARCHAR(10)   NOT NULL,
  repo        VARCHAR(500)  NOT NULL,
  fold        INTEGER       NOT NULL,
  source_key  VARCHAR(16)   NOT NULL,
  goal_key    VARCHAR(16)   NOT NULL,
  erased      INTEGER       NOT NULL,
  CONSTRAINT pk_training_table_study PRIMARY KEY (table_no, study_no),
  CONSTRAINT chk_tts_erased CHECK (erased IN (0, 1)),
  CONSTRAINT fk_tts_table FOREIGN KEY (table_no) REFERENCES training_table (table_no)
);
CREATE TABLE IF NOT EXISTS training_table_row (
  table_no    INTEGER       NOT NULL,
  row_no      INTEGER       NOT NULL,
  study_no    INTEGER       NOT NULL,
  item_name   VARCHAR(300)  NOT NULL,
  kind        VARCHAR(40)   NOT NULL,
  label       INTEGER       NOT NULL,
  role        VARCHAR(10)   NOT NULL,
  features    VARCHAR(500)  NOT NULL,
  CONSTRAINT pk_training_table_row PRIMARY KEY (table_no, row_no),
  CONSTRAINT fk_ttr_study FOREIGN KEY (table_no, study_no) REFERENCES training_table_study (table_no, study_no),
  CONSTRAINT chk_ttr_label CHECK (label IN (0, 1)),
  CONSTRAINT chk_ttr_role CHECK (role IN ('taught','record','left'))
);
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'training_table', 1 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'training_table');
