-- 0008_llm_usage.sql — 조사마다 쓴 언어 모델 토큰과 값 (결정 064)
-- 조사 건·일·모델마다 한 줄에 더해 간다. 값(cost_usd)이 NULL 이면 값을 모르는 모델이다.
CREATE TABLE IF NOT EXISTS llm_usage (
  case_id             INTEGER       NOT NULL,
  task                VARCHAR(40)   NOT NULL,
  model               VARCHAR(100)  NOT NULL,
  calls               INTEGER       NOT NULL,
  input_tokens        INTEGER       NOT NULL,
  cache_read_tokens   INTEGER       NOT NULL,
  cache_write_tokens  INTEGER       NOT NULL,
  output_tokens       INTEGER       NOT NULL,
  cost_usd            NUMERIC(12,6) NULL,
  updated_at          TIMESTAMP     NOT NULL,
  CONSTRAINT pk_llm_usage PRIMARY KEY (case_id, task, model),
  CONSTRAINT fk_llu_case FOREIGN KEY (case_id) REFERENCES research_case (case_id),
  CONSTRAINT chk_llu_counts CHECK (calls >= 1 AND input_tokens >= 0 AND cache_read_tokens >= 0
                                   AND cache_write_tokens >= 0 AND output_tokens >= 0)
);

-- 조사 한 건의 토큰 상한. 비면 제한 없음
INSERT INTO service_setting (setting_key, setting_value, updated_by, updated_at)
SELECT 'llm.case_token_max', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM service_setting WHERE setting_key = 'llm.case_token_max');
