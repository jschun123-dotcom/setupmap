-- 0053_training_augmented.sql — 자료 판마다 증강으로 더한 줄의 수 (이슈 #636, data-model X67)
-- 더하기만 한다. 비어 있으면 이 칸이 생기기 전에 저장한 판이고, 그때는 증강이 없었다
-- 저장할 때 더한 줄의 표시에서 센 수를 적는다. 두 판의 합계를 빼서 구하면, 빼고 더한 것이 함께 있을 때 틀린다
ALTER TABLE training_version ADD COLUMN augmented_count INTEGER NULL;
