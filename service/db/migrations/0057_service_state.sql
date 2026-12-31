-- 0057_service_state.sql — 서비스 상태 화면이 읽는 지금 모습 (이슈 #674, data-model X75)
-- 쿠버네티스를 읽는 것은 worker 만이다(결정 056). api 는 '보는 중'이라고만 적고, worker 가 읽어 여기에 남긴다. 줄은 하나뿐이고 이력을 쌓지 않는다
CREATE TABLE IF NOT EXISTS service_state (
  row_no      INTEGER       NOT NULL,
  watched_at  TIMESTAMP     NOT NULL,
  tried_at    TIMESTAMP     NULL,
  read_at     TIMESTAMP     NULL,
  why_not     VARCHAR(300)  NULL,
  body        LONGTEXT      NULL,
  CONSTRAINT pk_service_state PRIMARY KEY (row_no),
  CONSTRAINT chk_service_state_one CHECK (row_no = 1)
);
-- 컨테이너가 스스로 잰 CPU 와 메모리. 지난 것은 적을 때 지운다. 한도(cpu_limit, mem_limit)는 0 이면 한도 없음, NULL 이면 읽지 못함
CREATE TABLE IF NOT EXISTS container_use (
  pod_name    VARCHAR(100)  NOT NULL,
  box_name    VARCHAR(40)   NOT NULL,
  measured_at TIMESTAMP     NOT NULL,
  cpu_milli   INTEGER       NULL,
  cpu_limit   INTEGER       NULL,
  mem_mib     INTEGER       NULL,
  mem_limit   INTEGER       NULL,
  CONSTRAINT pk_container_use PRIMARY KEY (pod_name, box_name)
);
