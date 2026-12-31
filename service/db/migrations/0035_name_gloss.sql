-- 0035_name_gloss.sql — 영어 이름 밑에 붙이는 우리말 한 줄 (data-model X51)
-- 모든 조사가 나눠 쓴다. 어느 조사의 것인지와 이름의 글은 적지 않는다. name_hash 는 이름과 만드는 법의 sha256
-- gloss 가 빈 글이면 아직 쓸 만한 답을 못 받은 것. tries 가 상한에 닿으면 다시 묻지 않고 원문만 보인다
-- 더하기만 한다. 옛 판은 이 표를 모르고 지나가므로 함께 떠 있어도 되고, 되돌려도 표는 그대로 둔다
CREATE TABLE IF NOT EXISTS name_gloss (
  name_hash  CHAR(64)      NOT NULL,
  gloss      VARCHAR(200)  NOT NULL,
  tries      INTEGER       NOT NULL,
  made_at    TIMESTAMP     NOT NULL,
  CONSTRAINT pk_name_gloss PRIMARY KEY (name_hash)
);
