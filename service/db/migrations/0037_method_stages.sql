-- 0037_method_stages.sql — 방법론을 단계마다 고르기 (결정 083, data-model X54)
-- 처음 여섯 말고 더 묻는 조건(kind = condition)과, 진행 말고 다른 단계에서 사람이 고른 방법(kind = method). 진행에서 고른 것은 method_choice.method_key 그대로
-- 조건마다 어디서 왔나(kind = source, value = default·guess·human)도 적는다. 하나를 고쳐도 나머지가 사람이 고른 것이 되지 않게
-- 줄이 없으면 처음 조건과 추천을 따른다. 더하기만 하므로 옛 판은 이 표를 모르고 지나가고, 되돌려도 표는 그대로 둔다
CREATE TABLE IF NOT EXISTS method_more (
  case_id  INTEGER      NOT NULL,
  kind     VARCHAR(10)  NOT NULL,
  name     VARCHAR(20)  NOT NULL,
  value    VARCHAR(40)  NOT NULL,
  CONSTRAINT pk_method_more PRIMARY KEY (case_id, kind, name),
  CONSTRAINT fk_mmo_case FOREIGN KEY (case_id) REFERENCES research_case (case_id),
  CONSTRAINT chk_mmo_kind CHECK (kind IN ('condition','method','source'))
);
