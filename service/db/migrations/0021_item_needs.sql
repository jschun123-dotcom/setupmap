-- 0021_item_needs.sql — 고른 것마다 먼저 있어야 하는 것 (결정 036, 점검 28번, data-model X44)
-- needs_candidate_id 가 있으면 같은 조사에서 고른 다른 것, NULL 이면 조사 밖의 준비물(계정, 장비, 자료 따위)
CREATE TABLE IF NOT EXISTS item_need (
  candidate_id        INTEGER       NOT NULL,
  seq                 INTEGER       NOT NULL,
  needs_candidate_id  INTEGER       NULL,
  what                VARCHAR(300)  NOT NULL,
  reason              VARCHAR(1000) NOT NULL,
  CONSTRAINT pk_item_need PRIMARY KEY (candidate_id, seq),
  CONSTRAINT fk_in_cand  FOREIGN KEY (candidate_id)       REFERENCES candidate (candidate_id),
  CONSTRAINT fk_in_needs FOREIGN KEY (needs_candidate_id) REFERENCES candidate (candidate_id),
  CONSTRAINT chk_in_self CHECK (needs_candidate_id IS NULL OR needs_candidate_id <> candidate_id)
);
