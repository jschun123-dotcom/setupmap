-- 0013_method_compare.sql — 진행 방법론 여러 개 견주기 (결정 067, 점검표 19번, data-model X39·X40)
-- 내 조건과 고른 무게. 줄이 없으면 처음 조건(m09_concepts/method_fit.py)으로 계산한다
-- spec_level·verify_level·method_key 가 NULL 이면 추천을 따른다
CREATE TABLE IF NOT EXISTS method_choice (
  case_id       INTEGER      NOT NULL,
  people        VARCHAR(20)  NOT NULL,
  period        VARCHAR(20)  NOT NULL,
  familiarity   VARCHAR(20)  NOT NULL,
  ai_share      VARCHAR(20)  NOT NULL,
  risk          VARCHAR(20)  NOT NULL,
  outside       VARCHAR(20)  NOT NULL,
  source        VARCHAR(10)  NOT NULL,
  spec_level    INTEGER      NULL,
  verify_level  INTEGER      NULL,
  method_key    VARCHAR(40)  NULL,
  updated_at    TIMESTAMP    NOT NULL,
  CONSTRAINT pk_method_choice PRIMARY KEY (case_id),
  CONSTRAINT fk_mch_case FOREIGN KEY (case_id) REFERENCES research_case (case_id),
  CONSTRAINT chk_mch_source CHECK (source IN ('guess','human')),
  CONSTRAINT chk_mch_spec CHECK (spec_level IS NULL OR spec_level BETWEEN 1 AND 4),
  CONSTRAINT chk_mch_verify CHECK (verify_level IS NULL OR verify_level BETWEEN 1 AND 4)
);

-- 조사에서 찾은 방법론의 맞는 조건과 안 맞는 조건(언어 모델의 추론)
CREATE TABLE IF NOT EXISTS method_found_fit (
  candidate_id    INTEGER       NOT NULL,
  condition_name  VARCHAR(20)   NOT NULL,
  condition_value VARCHAR(20)   NOT NULL,
  fits            BOOLEAN       NOT NULL,
  reason          VARCHAR(500)  NOT NULL,
  CONSTRAINT pk_method_found_fit PRIMARY KEY (candidate_id, condition_name, condition_value),
  CONSTRAINT fk_mff_candidate FOREIGN KEY (candidate_id) REFERENCES candidate (candidate_id)
);
