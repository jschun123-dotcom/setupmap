-- 0007_case_timing.sql — 구상 입력 화면을 연 시각 (I-58, data-model X33)
-- SC-001(처음 쓰는 사람의 90%가 10분 안에 범위안까지)을 잴 때만 쓴다: scope_plan.fixed_at - form_opened_at.
-- 화면이 보내지 않은 조사 건에는 줄이 없다.
CREATE TABLE IF NOT EXISTS case_timing (
  case_id         INTEGER    NOT NULL,
  form_opened_at  TIMESTAMP  NOT NULL,
  CONSTRAINT pk_case_timing PRIMARY KEY (case_id),
  CONSTRAINT fk_ctm_case FOREIGN KEY (case_id) REFERENCES research_case (case_id)
);
