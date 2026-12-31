-- 0042_understanding.sql — 조사 엔진 채점표의 이해 재료의 비율 (결정 111, 이슈 #422, data-model X61·X62)
-- tasks_json: 과제마다 새 판과 앞 판의 비율 [{"task", "new", "base"}]. 구간과 판정은 적지 않고 읽을 때마다 이 숫자로 다시 센다(m14_scoring/engine_gate.py)
--   NULL = 이 조건을 들이기 전에 채점한 기록(조건을 건너뜀). '[]' = 보고에 비율이 없었음(못 잼). 줄이 없음 = 이 표를 모르는 옛 코드가 그 뒤에 채점함(못 잼)
-- NULL 인 줄은 이 파일이 처음 돌 때 그때까지의 채점표에만 한 번 넣는다. understanding_start 의 줄이 그 한 번을 기억한다. 앱은 NULL 을 쓰지 않는다
-- 채점표(scorecard)의 줄에 묶여 있어, 옛 코드가 채점표를 지우고 다시 쓰면 앞의 비율도 함께 지워진다(ON DELETE CASCADE). 시각으로 견주지 않는다
-- 0005_views 의 v_gate_g8_live 가 이 표를 보므로 그 파일보다 먼저 돌린다
-- 더하기만 한다. 되돌려도 표는 그대로 둔다
CREATE TABLE IF NOT EXISTS scorecard_understanding (
  engine_version_id  INTEGER  NOT NULL,
  tasks_json         TEXT     NULL,
  CONSTRAINT pk_scorecard_understanding PRIMARY KEY (engine_version_id),
  CONSTRAINT fk_scu_sc FOREIGN KEY (engine_version_id) REFERENCES scorecard (engine_version_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS understanding_start (
  start_no    INTEGER    NOT NULL,
  started_at  TIMESTAMP  NOT NULL,
  CONSTRAINT pk_understanding_start PRIMARY KEY (start_no),
  CONSTRAINT chk_understanding_start CHECK (start_no = 1)
);
INSERT INTO scorecard_understanding (engine_version_id, tasks_json)
SELECT s.engine_version_id, NULL FROM scorecard s
WHERE NOT EXISTS (SELECT 1 FROM understanding_start);
INSERT INTO understanding_start (start_no, started_at)
SELECT 1, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM understanding_start);
