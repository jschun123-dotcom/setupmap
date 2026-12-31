-- 0056_roll_record.sql — 무중단의 증거: 교체마다 부른 수와 실패 수, 이어서 잰 가용률 (이슈 #662, data-model X74)
-- 더하기만 한다. 옛 판은 이 표를 모르고 지나간다
CREATE TABLE IF NOT EXISTS roll_record (
  roll_no       INTEGER      NOT NULL,
  source_key    VARCHAR(64)  NOT NULL,
  target        VARCHAR(10)  NOT NULL,
  kind          VARCHAR(10)  NOT NULL,
  before_label  VARCHAR(50)  NULL,
  after_label   VARCHAR(50)  NULL,
  result        VARCHAR(20)  NOT NULL,
  began_at      TIMESTAMP    NOT NULL,
  ended_at      TIMESTAMP    NOT NULL,
  total         INTEGER      NOT NULL,
  failed        INTEGER      NOT NULL,
  over_1s       INTEGER      NOT NULL,
  back_s        INTEGER      NULL,
  CONSTRAINT pk_roll_record PRIMARY KEY (roll_no),
  CONSTRAINT uq_roll_source UNIQUE (source_key),
  CONSTRAINT chk_roll_target CHECK (target IN ('web','judge')),
  CONSTRAINT chk_roll_kind CHECK (kind IN ('deploy','rollback'))
);
-- 하루에 한 줄. asking: last_at 에 시작한 재기가 아직 끝나지 않음. gap_s: 재지 못한 시간(초). 0 이 아니면 그동안은 살아 있었는지 모른다
CREATE TABLE IF NOT EXISTS uptime_day (
  day_on          VARCHAR(10)  NOT NULL,
  total           INTEGER      NOT NULL,
  failed          INTEGER      NOT NULL,
  over_1s         INTEGER      NOT NULL,
  gap_s           INTEGER      NOT NULL,
  first_at        TIMESTAMP    NOT NULL,
  last_at         TIMESTAMP    NOT NULL,
  last_failed_at  TIMESTAMP    NULL,
  asking          BOOLEAN      NOT NULL,
  CONSTRAINT pk_uptime_day PRIMARY KEY (day_on)
);
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'roll_record', 1 FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'roll_record');
