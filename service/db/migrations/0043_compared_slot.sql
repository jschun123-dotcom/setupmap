-- 0043_compared_slot.sql — 견준 목록의 것이 어느 자리의 것인가 (결정 112, 이슈 #499, data-model §3 '있던 표에 더한 칸')
-- 묶음을 만들 때 이름이 같은 후보의 자리를 적는다(m07_proof/record.py). 빈 칸은 어느 자리인지 모르는 것이다.
-- 이미 끝난 조사는 채우지 않는다. 지금의 목록과 후보로 채우면 그때의 값이 아니다.
-- 더하기만 한다. 옛 판은 칸 이름을 적어 넣으므로 이 칸을 비운 채 지나가고, 되돌려도 칸은 그대로 둔다.
-- 칸이 이미 있으면 db/apply.py 가 이 문장을 돌리지 않는다(SQLite 에는 IF NOT EXISTS 가 없고, MariaDB 에서는 파드가 뜰 때마다 표를 잠근다).
-- 바깥 열쇠에 이름을 붙인다. 없으면 MariaDB 가 '1' 같은 이름을 지어 어느 표의 것인지 알 수 없다.
ALTER TABLE other_tool_result ADD COLUMN slot_id INTEGER NULL CONSTRAINT fk_otr_slot REFERENCES taxonomy_slot (slot_id);
