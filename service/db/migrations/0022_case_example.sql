-- 0022_case_example.sql — "이런 것처럼" 하고 준 예시 서비스에서 읽은 사실 (의도 1절, 결정 034, 점검 30번, data-model X45)
-- 연 쪽의 글은 적지 않는다. does 는 우리 말로 적은 한두 문장, uses 는 [{name, slot_id}] 의 JSON
CREATE TABLE IF NOT EXISTS case_example (
  case_id     INTEGER        NOT NULL,
  example_no  INTEGER        NOT NULL,
  url         VARCHAR(2000)  NOT NULL,
  opened      BOOLEAN        NOT NULL,
  note        VARCHAR(500)   NOT NULL,
  does        VARCHAR(1000)  NULL,
  uses        VARCHAR(4000)  NOT NULL,
  opened_at   TIMESTAMP      NOT NULL,
  CONSTRAINT pk_case_example PRIMARY KEY (case_id, example_no),
  CONSTRAINT fk_ce_case FOREIGN KEY (case_id) REFERENCES research_case (case_id)
);
