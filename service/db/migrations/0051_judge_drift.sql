-- 0051_judge_drift.sql — 드리프트 관제: 판정 모델이 날마다 낸 답의 수와, 판마다 학습 때의 답 비율 (이슈 #635, data-model X70, X72)
-- 더하기만 한다. 옛 판은 두 표를 모르고 지나간다
-- 목적 글, 후보 이름, 사람, 조사 번호는 어디에도 적지 않는다. 답의 수와 글자 수와 낱말 수뿐이다
CREATE TABLE IF NOT EXISTS judge_answer_day (
  answered_on        VARCHAR(10)  NOT NULL,
  engine_version_id  INTEGER      NOT NULL,
  requests           INTEGER      NOT NULL DEFAULT 0,
  use_count          INTEGER      NOT NULL DEFAULT 0,
  unclear_count      INTEGER      NOT NULL DEFAULT 0,
  irrelevant_count   INTEGER      NOT NULL DEFAULT 0,
  -- 확신이 0.4 와 0.6 사이인 답. 위의 셋과 겹쳐 센다
  unsure_count       INTEGER      NOT NULL DEFAULT 0,
  purpose_chars      INTEGER      NOT NULL DEFAULT 0,
  name_chars         INTEGER      NOT NULL DEFAULT 0,
  -- 가르친 낱말의 목록이 있을 때만 센다. words 가 0 이면 세지 않은 것
  words              INTEGER      NOT NULL DEFAULT 0,
  new_words          INTEGER      NOT NULL DEFAULT 0,
  CONSTRAINT pk_judge_answer_day PRIMARY KEY (answered_on, engine_version_id),
  CONSTRAINT fk_jad_ev FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id)
);
CREATE TABLE IF NOT EXISTS judge_answer_base (
  engine_version_id  INTEGER      NOT NULL,
  -- 이 수를 낸 모델과 그 학습 자료. 릴리스 기록과 둘 다 같을 때만 쓴다
  model_version      VARCHAR(100) NOT NULL,
  data_hash          VARCHAR(64)  NOT NULL,
  use_count          INTEGER      NOT NULL,
  unclear_count      INTEGER      NOT NULL,
  irrelevant_count   INTEGER      NOT NULL,
  unsure_count       INTEGER      NOT NULL,
  CONSTRAINT pk_judge_answer_base PRIMARY KEY (engine_version_id),
  CONSTRAINT fk_jab_ev FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id)
);
