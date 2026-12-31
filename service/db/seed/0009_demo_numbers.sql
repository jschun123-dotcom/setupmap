-- 시연 자료를 넣은 DB 에서만. 새 번호를 시연 자료의 번호(9억대)보다 크게 시작한다.
-- 한 조사 건 안에서는 번호가 큰 것이 나중 것이다(사건·판정·선택·체험의 "마지막"을 번호로 고름). 시연 조사 건을 이어서
-- 조사하면 새 사건이 옛 사건보다 작은 번호를 받아, 조사가 끝나지 않고 다시 연 것이 열리지 않았다(I-57).
-- 주소와 화면에 보이는 번호와 조사 건을 가로지르는 번호는 그대로 작게 둔다. 그 순서는 판 번호와 시각으로 정한다.
UPDATE id_sequence SET next_val = 910000000
WHERE next_val < 910000000
  AND seq_name NOT IN ('app_user', 'organization', 'taxonomy_slot', 'engine_version', 'research_case', 'setup_version');
