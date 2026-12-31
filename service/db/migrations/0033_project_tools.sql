-- 0033_project_tools.sql — 그 조사에서 본 공개 저장소가 스스로 적은 도구 이름 (결정 074의 6, data-model X49)
-- 파일의 글은 적지 않는다. tools 는 {"pypi:numpy": "requirements.txt"} 처럼 꾸러미와 적힌 파일 이름의 JSON, NULL 이면 읽어 낼 도구 목록이 없던 저장소
CREATE TABLE IF NOT EXISTS project_tools (
  candidate_id  INTEGER    NOT NULL,
  tools         LONGTEXT   NULL,
  read_at       TIMESTAMP  NOT NULL,
  CONSTRAINT pk_project_tools PRIMARY KEY (candidate_id),
  CONSTRAINT fk_pt_cand FOREIGN KEY (candidate_id) REFERENCES candidate (candidate_id)
);
