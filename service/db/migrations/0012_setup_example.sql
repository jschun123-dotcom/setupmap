-- 0012_setup_example.sql — 셋업의 첫 작업 예제 (결정 047)
-- 꾸러미 묶음(package_mark)마다 하나. 부품을 바꾸면 새 줄이 생긴다. 코드와 기대 결과는 file_blob(body_ref)에 있다.
CREATE TABLE IF NOT EXISTS setup_example (
  setup_id      INTEGER      NOT NULL,
  package_mark  VARCHAR(16)  NOT NULL,
  body_ref      VARCHAR(500) NOT NULL,
  created_at    TIMESTAMP    NOT NULL,
  CONSTRAINT pk_setup_example PRIMARY KEY (setup_id, package_mark),
  CONSTRAINT fk_sex_setup FOREIGN KEY (setup_id) REFERENCES setup_version (setup_id)
);
