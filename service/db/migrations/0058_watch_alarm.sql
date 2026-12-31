-- 0058_watch_alarm.sql — 드리프트 관제의 경보 기록과 점수의 분포 (이슈 #675, data-model X76)
-- 더하기만 한다. 옛 판은 이 표와 칸을 모르고 지나간다. 번호 0056, 0057 은 이슈 #662, #674 의 것
-- 경보가 켜지고 꺼진 때. practice: 운영자가 보낸 시험용 요청으로 켜진 것. open_mark: 켜져 있는 동안만 신호의 이름이 들어, 같은 신호가 두 번 켜지지 않는다
CREATE TABLE IF NOT EXISTS watch_alarm (
  alarm_no           INTEGER           NOT NULL,
  signal_key         VARCHAR(20)       NOT NULL,
  engine_version_id  INTEGER           NOT NULL,
  on_at              TIMESTAMP         NOT NULL,
  on_value           DOUBLE PRECISION  NOT NULL,
  limit_value        DOUBLE PRECISION  NOT NULL,
  off_at             TIMESTAMP         NULL,
  off_value          DOUBLE PRECISION  NULL,
  practice           BOOLEAN           NOT NULL DEFAULT FALSE,
  open_mark          VARCHAR(20)       NULL,
  CONSTRAINT pk_watch_alarm PRIMARY KEY (alarm_no),
  CONSTRAINT uq_watch_open UNIQUE (open_mark),
  CONSTRAINT chk_watch_signal CHECK (signal_key IN ('error_rate','latency','drift')),
  CONSTRAINT fk_watch_ev FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id)
);
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'watch_alarm', 1 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'watch_alarm');
-- 운영자가 보낸 시험용 요청 한 번이 한 줄. 실제 요청의 수(judge_answer_day)에는 더하지 않는다
-- switch_no: 보낼 때까지의 마지막 배포의 번호(ops_action). 다른 모델로 바꿨다가 돌아와도 앞의 시험이 다시 보이지 않게
CREATE TABLE IF NOT EXISTS watch_practice (
  practice_no        INTEGER       NOT NULL,
  engine_version_id  INTEGER       NOT NULL,
  action_kind        VARCHAR(10)   NOT NULL,
  actor_user_id      INTEGER       NOT NULL,
  acted_at           TIMESTAMP     NOT NULL,
  switch_no          INTEGER       NOT NULL,
  requests           INTEGER       NOT NULL,
  use_count          INTEGER       NOT NULL,
  unclear_count      INTEGER       NOT NULL,
  irrelevant_count   INTEGER       NOT NULL,
  score_bins         VARCHAR(400)  NOT NULL,
  CONSTRAINT pk_watch_practice PRIMARY KEY (practice_no),
  CONSTRAINT chk_watch_practice CHECK (action_kind IN ('calm','leaning')),
  CONSTRAINT fk_wp_ev FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT fk_wp_user FOREIGN KEY (actor_user_id) REFERENCES app_user (user_id)
);
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'watch_practice', 1 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'watch_practice');
-- 날마다 확신도의 칸(0.05 씩 스물)마다 답의 수. 목적 글도 후보 이름도 요청도 적지 않는다
CREATE TABLE IF NOT EXISTS judge_score_day (
  answered_on        VARCHAR(10)  NOT NULL,
  engine_version_id  INTEGER      NOT NULL,
  bin_no             INTEGER      NOT NULL,
  answer_count       INTEGER      NOT NULL,
  CONSTRAINT pk_judge_score_day PRIMARY KEY (answered_on, engine_version_id, bin_no),
  CONSTRAINT fk_jsd_ev FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id)
);
-- 학습 때의 같은 칸. 숫자 스물을 쉼표로 이은 것
ALTER TABLE judge_answer_base ADD COLUMN score_bins VARCHAR(400) NULL;
