-- 0045_infra_slots.sql — 찾는 자리 열여덟: 인프라 아래에 넷을 더함 (결정 132, 이슈 #540, data-model X56)
-- 묶음 3 = 묶음 2 의 열넷에 16~19 를 더한 것. 묶음 1·2 와 있던 자리의 번호, 이름은 고치지 않는다.
-- 넷은 8번 아래에 둔다. 위가 빈 자리만 묻는 옛 판이 모르고 지나가게 하려는 것이다(0040 과 같은 까닭).
-- 18번에는 이름만 담는다. 값은 어디에도 적지 않는다(redact.names_only).
-- 줄만 더한다. 표와 칸은 그대로다. 옛 판이 0040 을 다시 돌려도 이 줄들은 남는다.
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 16, '도는 바탕', 8 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 16);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 17, '바깥 서비스', 8 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 17);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 18, '설정과 비밀값의 이름', 8 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 18);
INSERT INTO taxonomy_slot (slot_id, slot_name, parent_slot_id)
SELECT 19, '남겨 둘 곳', 8 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM taxonomy_slot WHERE slot_id = 19);
UPDATE id_sequence SET next_val = 20 WHERE seq_name = 'taxonomy_slot' AND next_val < 20;

-- 차례: 인프라(8) 바로 뒤에 넷, 그 뒤는 묶음 2 의 차례 그대로
INSERT INTO slot_set (set_no, slot_id, show_no)
SELECT 3, t.slot_id, CASE WHEN t.slot_id = 14 THEN 1 WHEN t.slot_id = 15 THEN 18 WHEN t.slot_id BETWEEN 9 AND 13 THEN t.slot_id + 4
                          WHEN t.slot_id >= 16 THEN t.slot_id - 7 ELSE t.slot_id END FROM taxonomy_slot t
WHERE t.slot_id BETWEEN 2 AND 19 AND NOT EXISTS (SELECT 1 FROM slot_set s WHERE s.set_no = 3);
-- 새 자리는 재지 않았으므로 모든 종류에 '해당함'
INSERT INTO slot_type_fit (slot_id, type_key, fit)
SELECT s.slot_id, t.type_key, 'usual' FROM taxonomy_slot s CROSS JOIN project_type t
WHERE s.slot_id BETWEEN 16 AND 19 AND NOT EXISTS (SELECT 1 FROM slot_type_fit f WHERE f.slot_id = s.slot_id AND f.type_key = t.type_key);
