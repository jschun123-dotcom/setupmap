-- 0020_concept_levels.sql — 개념 카드의 세 단계 (점검 27번, 의도 1절, data-model X42·X43)
-- first 처음 봄 · heard 들어 봄 · used 써 봄

-- 문단이 누구에게 필요한가. 줄이 없는 문단(이 표보다 먼저 만든 카드)은 언제나 보인다
CREATE TABLE IF NOT EXISTS concept_paragraph_level (
  concept_id  INTEGER      NOT NULL,
  seq         INTEGER      NOT NULL,
  level       VARCHAR(20)  NOT NULL,
  CONSTRAINT pk_concept_paragraph_level PRIMARY KEY (concept_id, seq),
  CONSTRAINT fk_cpl_concept FOREIGN KEY (concept_id) REFERENCES concept_card (concept_id),
  CONSTRAINT chk_cpl_level CHECK (level IN ('first','heard','used'))
);

-- 그 사람이 스스로 고른 단계. 줄이 없으면 아직 고르지 않음
CREATE TABLE IF NOT EXISTS concept_familiarity (
  concept_id  INTEGER      NOT NULL,
  user_id     INTEGER      NOT NULL,
  level       VARCHAR(20)  NOT NULL,
  chosen_at   TIMESTAMP    NOT NULL,
  CONSTRAINT pk_concept_familiarity PRIMARY KEY (concept_id, user_id),
  CONSTRAINT fk_cf_concept FOREIGN KEY (concept_id) REFERENCES concept_card (concept_id),
  CONSTRAINT fk_cf_user FOREIGN KEY (user_id) REFERENCES app_user (user_id),
  CONSTRAINT chk_cf_level CHECK (level IN ('first','heard','used'))
);
