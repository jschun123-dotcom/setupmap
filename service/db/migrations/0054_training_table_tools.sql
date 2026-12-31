-- 0054_training_table_tools.sql — 학습 데이터의 표에 모델의 점수와 의심 표시 (이슈 #636, data-model X71)
-- 더하기만 한다. 비어 있으면 이 칸을 모르는 CI 가 올린 표다: 세우기와 의심 줄을 화면에 내지 않는다
-- score: 그 줄을 배우지 않은 모델이 매긴 확신도. doubts: high0 low1 split short 를 쉼표로 이은 것(없으면 빈 글)
ALTER TABLE training_table_row ADD COLUMN score DOUBLE PRECISION NULL;
ALTER TABLE training_table_row ADD COLUMN doubts VARCHAR(40) NULL;
