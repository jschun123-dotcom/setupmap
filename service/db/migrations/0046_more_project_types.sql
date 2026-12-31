-- 0046_more_project_types.sql — 프로젝트의 종류에 넷을 더해 열로 (결정 134, 이슈 #549, data-model X58·X59)
-- 줄만 더한다. 표와 칸, 있던 여섯의 열쇠와 이름과 차례, 앞의 조사는 그대로다. 옛 판이 0041 을 다시 돌려도 이 줄들은 남는다.
INSERT INTO project_type (type_key, type_name, show_no)
SELECT v.* FROM (SELECT 'cli' AS a, '명령줄 도구' AS b, 7 AS c
UNION ALL SELECT 'plugin', '끼우는 부품', 8
UNION ALL SELECT 'server', '서버와 API', 9
UNION ALL SELECT 'notebook', '분석 노트북', 10) v
WHERE NOT EXISTS (SELECT 1 FROM project_type p WHERE p.type_key = v.a);
-- 새 종류는 재지 않았으므로 모든 자리에 '해당함'
INSERT INTO slot_type_fit (slot_id, type_key, fit)
SELECT s.slot_id, t.type_key, 'usual' FROM taxonomy_slot s CROSS JOIN project_type t
WHERE s.slot_id >= 2 AND t.type_key IN ('cli', 'plugin', 'server', 'notebook')
  AND NOT EXISTS (SELECT 1 FROM slot_type_fit f WHERE f.slot_id = s.slot_id AND f.type_key = t.type_key);
