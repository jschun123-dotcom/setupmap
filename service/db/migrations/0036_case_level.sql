-- 0036_case_level.sql — 조사 전에 물은 수준과 후보마다의 사용 난이도 (data-model X52·X53, 결정 078)
-- case_level 에 줄이 없으면 수준을 묻기 전의 조사이거나 에이전트가 정하지 않은 조사. 그때는 예전 차례 그대로 보인다
-- candidate_load 의 빈 칸은 '모름'. 모른다고 뒤로 미루지 않는다. 줄이 없으면 아직 재지 않은 것
-- 더하기만 한다. 옛 판은 이 표를 모르고 지나가므로 함께 떠 있어도 되고, 되돌려도 표는 그대로 둔다
CREATE TABLE IF NOT EXISTS case_level (
  case_id    INTEGER      NOT NULL,
  level      VARCHAR(10)  NOT NULL,
  source     VARCHAR(10)  NOT NULL,
  chosen_at  TIMESTAMP    NOT NULL,
  CONSTRAINT pk_case_level PRIMARY KEY (case_id),
  CONSTRAINT fk_case_level_case FOREIGN KEY (case_id) REFERENCES research_case (case_id),
  CONSTRAINT ck_case_level_level CHECK (level IN ('light','service','expert')),
  CONSTRAINT ck_case_level_source CHECK (source IN ('human','guess'))
);
CREATE TABLE IF NOT EXISTS candidate_load (
  candidate_id  INTEGER       NOT NULL,
  size_mb       INTEGER       NULL,
  part_count    INTEGER       NULL,
  gpu           VARCHAR(10)   NULL,
  access_need   VARCHAR(10)   NULL,
  upkeep        VARCHAR(10)   NULL,
  license_name  VARCHAR(60)   NULL,
  measured_at   TIMESTAMP     NOT NULL,
  CONSTRAINT pk_candidate_load PRIMARY KEY (candidate_id),
  CONSTRAINT fk_candidate_load_candidate FOREIGN KEY (candidate_id) REFERENCES candidate (candidate_id),
  CONSTRAINT ck_candidate_load_size CHECK (size_mb IS NULL OR size_mb >= 0),
  CONSTRAINT ck_candidate_load_parts CHECK (part_count IS NULL OR part_count >= 0),
  CONSTRAINT ck_candidate_load_gpu CHECK (gpu IS NULL OR gpu IN ('needed','none')),
  CONSTRAINT ck_candidate_load_access CHECK (access_need IS NULL OR access_need IN ('needed','none')),
  CONSTRAINT ck_candidate_load_upkeep CHECK (upkeep IS NULL OR upkeep IN ('stopped','alive'))
);
