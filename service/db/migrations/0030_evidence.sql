-- 0030_evidence.sql — 두 판정 견주기와 학습 동의 (결정 067, data-model X46·X47)
-- 범위안마다 판정 모델에게 한 번 더 물은 결과. 줄이 없으면 아직 묻지 않음(이 표보다 먼저 끝난 조사)
-- asked_count: 물은 후보 수, said_count: 그 가운데 뚜렷하게 답해 판정으로 남긴 수
CREATE TABLE IF NOT EXISTS second_opinion (
  scope_id           INTEGER      NOT NULL,
  case_id            INTEGER      NOT NULL,
  state              VARCHAR(10)  NOT NULL,
  engine_version_id  INTEGER      NULL,
  asked_count        INTEGER      NOT NULL,
  said_count         INTEGER      NOT NULL,
  asked_at           TIMESTAMP    NOT NULL,
  CONSTRAINT pk_second_opinion PRIMARY KEY (scope_id),
  CONSTRAINT fk_sop_scope FOREIGN KEY (scope_id) REFERENCES scope_plan (scope_id),
  CONSTRAINT fk_sop_case FOREIGN KEY (case_id) REFERENCES research_case (case_id),
  CONSTRAINT fk_sop_ev FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT chk_sop_state CHECK (state IN ('done','no_model','down')),
  CONSTRAINT chk_sop_count CHECK (said_count >= 0 AND asked_count >= said_count)
);

-- 이 조사 건의 답과 구상 글을 판정 모델 학습에 써도 된다는 동의. 줄이 없거나 withdrawn_at 이 있으면 쓰지 않는다
CREATE TABLE IF NOT EXISTS training_consent (
  case_id       INTEGER    NOT NULL,
  agreed_at     TIMESTAMP  NOT NULL,
  withdrawn_at  TIMESTAMP  NULL,
  CONSTRAINT pk_training_consent PRIMARY KEY (case_id),
  CONSTRAINT fk_trc_case FOREIGN KEY (case_id) REFERENCES research_case (case_id)
);
