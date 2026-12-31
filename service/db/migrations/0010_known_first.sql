-- 0010_known_first.sql — 확인이 필요한 것만 조사 (결정 063, #271, data-model X36·X37)
-- 조사 건마다 고른 방식. 줄이 없으면 전부 조사(이 표가 생기기 전의 건)
CREATE TABLE IF NOT EXISTS case_research_mode (
  case_id     INTEGER      NOT NULL,
  mode        VARCHAR(10)  NOT NULL,
  chosen_at   TIMESTAMP    NOT NULL,
  drafted_at  TIMESTAMP    NULL,
  CONSTRAINT pk_case_research_mode PRIMARY KEY (case_id),
  CONSTRAINT fk_crm_case FOREIGN KEY (case_id) REFERENCES research_case (case_id),
  CONSTRAINT chk_crm_mode CHECK (mode IN ('none','needed','all'))
);

-- 언어 모델이 아는 것으로 만든 항목 초안. 후보(candidate)와 따로 두어 선택과 셋업에 들어갈 길이 없다
-- rule_code: 확인 필요로 나눈 규칙(m03_scope/known_rules.py). NULL 이면 잘 알려진 것
-- check_scope_id·check_item_no: [이것도 확인]으로 만든 추가 범위안의 줄
CREATE TABLE IF NOT EXISTS known_item (
  case_id         INTEGER        NOT NULL,
  known_no        INTEGER        NOT NULL,
  scope_id        INTEGER        NOT NULL,
  scope_item_no   INTEGER        NOT NULL,
  slot_id         INTEGER        NOT NULL,
  name            VARCHAR(300)   NOT NULL,
  note            VARCHAR(1000)  NOT NULL,
  rule_code       VARCHAR(20)    NULL,
  check_scope_id  INTEGER        NULL,
  check_item_no   INTEGER        NULL,
  CONSTRAINT pk_known_item PRIMARY KEY (case_id, known_no),
  CONSTRAINT fk_kni_case FOREIGN KEY (case_id) REFERENCES research_case (case_id),
  CONSTRAINT fk_kni_scope FOREIGN KEY (scope_id) REFERENCES scope_plan (scope_id),
  CONSTRAINT fk_kni_slot FOREIGN KEY (slot_id) REFERENCES taxonomy_slot (slot_id),
  CONSTRAINT fk_kni_check FOREIGN KEY (check_scope_id) REFERENCES scope_plan (scope_id)
);
