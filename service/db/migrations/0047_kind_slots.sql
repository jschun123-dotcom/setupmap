-- 0047_kind_slots.sql — 어떤 종류의 프로젝트에서만 찾는 자리 넷 (결정 138, 이슈 #556, data-model X65·X66)
-- 묶음(slot_set)에는 넣지 않는다. 묶음은 모든 종류가 함께 쓰는 자리이고, 가장 큰 묶음을 새 조사의 것으로 읽는 옛 판이
-- 배포하는 동안 모든 종류의 조사에 이 자리들을 넣게 된다. 자리와 종류의 짝은 slot_for_type 한 곳에만 있다.
-- 위를 비워 두지 않는다(0040 과 같은 까닭). 더하기만 한다. 옛 판이 0040·0041·0045·0046 을 다시 돌려도 이 줄들은 그대로다.
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 20, '붙는 프로그램', 8 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 20);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 21, '끼워 넣는 법', 8 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 21);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 22, '주고받는 방식', 8 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 22);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 23, '명령과 선택지', 8 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 23);
UPDATE id_sequence SET next_val = 24 WHERE seq_name = 'taxonomy_slot' AND next_val < 24;

CREATE TABLE IF NOT EXISTS slot_for_type (
  slot_id   INTEGER      NOT NULL,
  type_key  VARCHAR(10)  NOT NULL,
  show_no   INTEGER      NOT NULL,
  CONSTRAINT pk_slot_for_type PRIMARY KEY (slot_id, type_key),
  CONSTRAINT fk_sft_slot FOREIGN KEY (slot_id) REFERENCES taxonomy_slot (slot_id),
  CONSTRAINT fk_sft_type FOREIGN KEY (type_key) REFERENCES project_type (type_key)
);
-- 에이전트가 범위를 확인하면서 종류를 고쳐, 사람이 처음 본 범위안에는 없다가 더해진 자리 (Q128 가)
CREATE TABLE IF NOT EXISTS case_late_slot (
  case_id  INTEGER  NOT NULL,
  slot_id  INTEGER  NOT NULL,
  CONSTRAINT pk_case_late_slot PRIMARY KEY (case_id, slot_id),
  CONSTRAINT fk_cls_case FOREIGN KEY (case_id) REFERENCES research_case (case_id),
  CONSTRAINT fk_cls_slot FOREIGN KEY (slot_id) REFERENCES taxonomy_slot (slot_id)
);
INSERT INTO slot_for_type (slot_id, type_key, show_no)
SELECT v.* FROM (SELECT 20 AS a, 'plugin' AS b, 1 AS c
UNION ALL SELECT 21, 'plugin', 2
UNION ALL SELECT 22, 'plugin', 3
UNION ALL SELECT 20, 'cli', 1
UNION ALL SELECT 21, 'cli', 2
UNION ALL SELECT 23, 'cli', 4) v
WHERE NOT EXISTS (SELECT 1 FROM slot_for_type f WHERE f.slot_id = v.a AND f.type_key = v.b);
-- 권하는 말의 표(X59). 재지 않은 자리라 모두 '해당함'이고, 비워 두면 0046 이 다시 돌 때 새 종류 넷의 줄만 생긴다
INSERT INTO slot_type_fit (slot_id, type_key, fit)
SELECT s.slot_id, t.type_key, 'usual' FROM taxonomy_slot s CROSS JOIN project_type t
WHERE s.slot_id BETWEEN 20 AND 23 AND NOT EXISTS (SELECT 1 FROM slot_type_fit f WHERE f.slot_id = s.slot_id AND f.type_key = t.type_key);
