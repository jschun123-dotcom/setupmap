-- 0041_project_types.sql — 프로젝트의 종류 여섯과, 자리마다 그 종류에 해당하는지 (결정 099, 이슈 #439, data-model X58·X59·X60)
-- slot_type_fit.fit: usual = 해당함, rare = 보통 필요 없음. rare 는 범위안에서 권하기만 하고 자리를 끄지 않는다.
-- **지금은 모든 칸이 '해당함'이라 아무 자리도 권하지 않는다.** 권하려면 놓쳐도 되는 정도를 사람이 정해야 한다(Q86). 정한 뒤 eval/slot_types/put.py 가 낸 것을 새 파일로 더한다.
-- seen 과 total 은 그때 채운다. 비면 재지 않았거나 아직 넣지 않은 칸이라 언제나 해당함.
-- case_project_type 에 줄이 없으면 종류를 짐작하기 전의 조사이고, 아무것도 권하지 않는다. 더하기만 한다.
CREATE TABLE IF NOT EXISTS project_type (
  type_key   VARCHAR(10)  NOT NULL,
  type_name  VARCHAR(40)  NOT NULL,
  show_no    INTEGER      NOT NULL,
  CONSTRAINT pk_project_type PRIMARY KEY (type_key)
);
CREATE TABLE IF NOT EXISTS slot_type_fit (
  slot_id   INTEGER      NOT NULL,
  type_key  VARCHAR(10)  NOT NULL,
  fit       VARCHAR(10)  NOT NULL,
  seen      INTEGER      NULL,
  total     INTEGER      NULL,
  CONSTRAINT pk_slot_type_fit PRIMARY KEY (slot_id, type_key),
  CONSTRAINT fk_stf_slot FOREIGN KEY (slot_id) REFERENCES taxonomy_slot (slot_id),
  CONSTRAINT fk_stf_type FOREIGN KEY (type_key) REFERENCES project_type (type_key),
  CONSTRAINT chk_stf_fit CHECK (fit IN ('usual','rare'))
);
CREATE TABLE IF NOT EXISTS case_project_type (
  case_id   INTEGER      NOT NULL,
  type_key  VARCHAR(10)  NOT NULL,
  source    VARCHAR(10)  NOT NULL,
  CONSTRAINT pk_case_project_type PRIMARY KEY (case_id, type_key),
  CONSTRAINT fk_cpt_case FOREIGN KEY (case_id) REFERENCES research_case (case_id),
  CONSTRAINT fk_cpt_type FOREIGN KEY (type_key) REFERENCES project_type (type_key),
  CONSTRAINT chk_cpt_source CHECK (source IN ('human','guess'))
);
INSERT INTO project_type (type_key, type_name, show_no)
SELECT v.* FROM (SELECT 'web' AS a, '웹 서비스' AS b, 1 AS c
UNION ALL SELECT 'desktop', '설치형 프로그램', 2
UNION ALL SELECT 'mobile', '휴대전화 앱', 3
UNION ALL SELECT 'library', '라이브러리', 4
UNION ALL SELECT 'research', '연구 코드', 5
UNION ALL SELECT 'data', '자료 처리', 6) v
WHERE NOT EXISTS (SELECT 1 FROM project_type);
INSERT INTO slot_type_fit (slot_id, type_key, fit)
SELECT s.slot_id, t.type_key, 'usual' FROM taxonomy_slot s CROSS JOIN project_type t
WHERE s.slot_id BETWEEN 2 AND 15 AND NOT EXISTS (SELECT 1 FROM slot_type_fit);
