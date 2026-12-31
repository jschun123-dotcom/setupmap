-- 0040_slot_sets.sql — 찾는 자리 열넷 (결정 096, 이슈 #439, data-model X56·X57)
-- 자리의 수와 보이는 차례는 slot_set 한 곳에만 있다. 자리를 바꿀 때는 새 묶음(set_no)을 더하고, 있던 묶음과 자리의 번호, 이름은 고치지 않는다.
-- 묶음 1 = 처음의 열둘, 묶음 2 = 열넷. 가장 큰 번호의 묶음이 새 조사가 쓰는 것이다.
-- 조사마다 쓴 묶음은 case_slot_set 에 적는다. 범위안이 있는데 줄이 없으면 묶음 1 이다(옛 조사, 그리고 배포 중에 옛 판이 만든 조사).
-- 더하기만 한다. 새 자리 셋은 모두 1번 아래에 둔다. 위가 빈 자리만 묻는 옛 판이 배포하는 동안에도 되돌린 뒤에도 정확히 1~12 를 쓰게 하려는 것이고,
-- 아키텍처가 진행 방법론의 한 갈래라는 뜻은 아니다. 지금 판은 위 자리를 보지 않는다. 자리를 더 늘릴 때도 위를 비워 두지 않는다.
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 13, '아키텍처', 1 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 13);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 14, '일하는 방식', 1 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 14);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 15, '표준과 파일 형식', 1 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 15);
UPDATE id_sequence SET next_val = 16 WHERE seq_name = 'taxonomy_slot' AND next_val < 16;

CREATE TABLE IF NOT EXISTS slot_set (
  set_no   INTEGER  NOT NULL,
  slot_id  INTEGER  NOT NULL,
  show_no  INTEGER  NOT NULL,
  CONSTRAINT pk_slot_set PRIMARY KEY (set_no, slot_id),
  CONSTRAINT uq_slot_set_show UNIQUE (set_no, show_no),
  CONSTRAINT fk_slot_set_slot FOREIGN KEY (slot_id) REFERENCES taxonomy_slot (slot_id)
);
CREATE TABLE IF NOT EXISTS case_slot_set (
  case_id  INTEGER  NOT NULL,
  set_no   INTEGER  NOT NULL,
  CONSTRAINT pk_case_slot_set PRIMARY KEY (case_id),
  CONSTRAINT fk_case_slot_set_case FOREIGN KEY (case_id) REFERENCES research_case (case_id)
);
INSERT INTO slot_set (set_no, slot_id, show_no)
SELECT 1, t.slot_id, t.slot_id FROM taxonomy_slot t
WHERE t.slot_id <= 12 AND NOT EXISTS (SELECT 1 FROM slot_set s WHERE s.set_no = 1);
INSERT INTO slot_set (set_no, slot_id, show_no)
SELECT 2, t.slot_id, CASE t.slot_id WHEN 14 THEN 1 WHEN 15 THEN 14 ELSE t.slot_id END FROM taxonomy_slot t
WHERE t.slot_id BETWEEN 2 AND 15 AND NOT EXISTS (SELECT 1 FROM slot_set s WHERE s.set_no = 2);
