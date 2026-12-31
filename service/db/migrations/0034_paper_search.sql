-- 0034_paper_search.sql — 논문 목록에 물은 것과 받은 것 (결정 077 끝의 ②, data-model X50)
-- 모든 조사가 나눠 쓴다. 누가 물었는지, 어느 조사인지, 검색어의 글은 적지 않는다. ask_hash 는 고르게 한 검색어와 받는 수의 sha256
-- works 는 [번호, 제목, 해, 종류] 줄들의 JSON. 30일(0건은 하루)이 지나면 지운다
-- 더하기만 한다. 옛 판은 이 표를 모르고 지나가므로 함께 떠 있어도 되고, 되돌려도 표는 그대로 둔다
CREATE TABLE IF NOT EXISTS paper_search (
  ask_hash     CHAR(64)   NOT NULL,
  works        LONGTEXT   NOT NULL,
  work_count   INTEGER    NOT NULL,
  received_at  TIMESTAMP  NOT NULL,
  CONSTRAINT pk_paper_search PRIMARY KEY (ask_hash)
);
