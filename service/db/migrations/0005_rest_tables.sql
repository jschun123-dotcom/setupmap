-- 0005_rest_tables.sql — 나중에 쓰는 덧붙임 표 13개 (data-model.md §3 의 X09~X12·X16~X22·X25·X26)와 그 표의 처음 줄
-- 앞 표는 고치지 않고 FK 로만 잇는다. MariaDB·SQLite 가 같은 파일을 쓴다. 멱등: IF NOT EXISTS · WHERE NOT EXISTS.

-- ---------------------------------------------------------------------
-- M01 보관 기간·정책 이력 · M02 익명화·결과 전달
-- ---------------------------------------------------------------------
-- X09 서비스 전체 보관 기간. NULL 이면 만료 처리하지 않음
CREATE TABLE IF NOT EXISTS retention_service (
  data_kind       VARCHAR(20) NOT NULL,
  retention_days  INTEGER     NULL,
  updated_by      INTEGER     NULL,
  updated_at      TIMESTAMP   NOT NULL,
  CONSTRAINT pk_retention_service PRIMARY KEY (data_kind),
  CONSTRAINT fk_ret_user FOREIGN KEY (updated_by) REFERENCES app_user (user_id),
  CONSTRAINT chk_ret_kind CHECK (data_kind IN ('idea_text','env_card','shelf')),
  CONSTRAINT chk_ret_days CHECK (retention_days IS NULL OR retention_days > 0)
);

-- X10 만료 처리한 조사 건
CREATE TABLE IF NOT EXISTS case_anonymized (
  case_id        INTEGER     NOT NULL,
  anonymized_at  TIMESTAMP   NOT NULL,
  rule_source    VARCHAR(50) NOT NULL,
  rule_days      INTEGER     NOT NULL,
  CONSTRAINT pk_case_anonymized PRIMARY KEY (case_id),
  CONSTRAINT fk_can_case FOREIGN KEY (case_id) REFERENCES research_case (case_id),
  CONSTRAINT chk_can_days CHECK (rule_days > 0)
);

-- X11 추가만. org_policy 저장과 같은 트랜잭션. 처음 정한 때는 before_viewer 가 NULL
CREATE TABLE IF NOT EXISTS org_policy_history (
  hist_id           INTEGER     NOT NULL,
  org_id            INTEGER     NOT NULL,
  target_kind       VARCHAR(20) NOT NULL,
  before_viewer     VARCHAR(20) NULL,
  before_retention  INTEGER     NULL,
  after_viewer      VARCHAR(20) NOT NULL,
  after_retention   INTEGER     NULL,
  changed_by        INTEGER     NOT NULL,
  changed_at        TIMESTAMP   NOT NULL,
  CONSTRAINT pk_org_policy_history PRIMARY KEY (hist_id),
  CONSTRAINT fk_oph_org  FOREIGN KEY (org_id)     REFERENCES organization (org_id),
  CONSTRAINT fk_oph_user FOREIGN KEY (changed_by) REFERENCES app_user (user_id),
  CONSTRAINT chk_oph_target CHECK (target_kind IN ('shelf','env_card')),
  CONSTRAINT chk_oph_viewer CHECK (after_viewer IN ('org','self') AND (before_viewer IS NULL OR before_viewer IN ('org','self')))
);

-- X20 결과를 넘긴 사실. 추가만
CREATE TABLE IF NOT EXISTS result_delivery (
  delivery_id   INTEGER     NOT NULL,
  case_id       INTEGER     NOT NULL,
  bundle_id     INTEGER     NOT NULL,
  channel       VARCHAR(20) NOT NULL,
  token_id      INTEGER     NULL,
  delivered_at  TIMESTAMP   NOT NULL,
  CONSTRAINT pk_result_delivery PRIMARY KEY (delivery_id),
  CONSTRAINT fk_rd_case   FOREIGN KEY (case_id)   REFERENCES research_case (case_id),
  CONSTRAINT fk_rd_bundle FOREIGN KEY (bundle_id) REFERENCES research_bundle (bundle_id),
  CONSTRAINT fk_rd_token  FOREIGN KEY (token_id)  REFERENCES agent_token (token_id)
);

-- ---------------------------------------------------------------------
-- M13 조직 서가 기록 · M10 두 점수와 조각 · M09 방법론 템플릿
-- ---------------------------------------------------------------------
-- X12 실제로 본 것만. 추가만
CREATE TABLE IF NOT EXISTS shelf_view_log (
  view_id    INTEGER   NOT NULL,
  org_id     INTEGER   NOT NULL,
  viewer_id  INTEGER   NOT NULL,
  owner_id   INTEGER   NOT NULL,
  viewed_at  TIMESTAMP NOT NULL,
  CONSTRAINT pk_shelf_view_log PRIMARY KEY (view_id),
  CONSTRAINT fk_svl_org    FOREIGN KEY (org_id)    REFERENCES organization (org_id),
  CONSTRAINT fk_svl_viewer FOREIGN KEY (viewer_id) REFERENCES app_user (user_id),
  CONSTRAINT fk_svl_owner  FOREIGN KEY (owner_id)  REFERENCES app_user (user_id)
);

-- X19 추가만
CREATE TABLE IF NOT EXISTS part_reuse_log (
  reuse_id      INTEGER   NOT NULL,
  org_id        INTEGER   NOT NULL,
  user_id       INTEGER   NOT NULL,
  candidate_id  INTEGER   NOT NULL,
  slot_id       INTEGER   NOT NULL,
  reused_at     TIMESTAMP NOT NULL,
  CONSTRAINT pk_part_reuse_log PRIMARY KEY (reuse_id),
  CONSTRAINT fk_prl_org  FOREIGN KEY (org_id)       REFERENCES organization (org_id),
  CONSTRAINT fk_prl_user FOREIGN KEY (user_id)      REFERENCES app_user (user_id),
  CONSTRAINT fk_prl_cand FOREIGN KEY (candidate_id) REFERENCES candidate (candidate_id),
  CONSTRAINT fk_prl_slot FOREIGN KEY (slot_id)      REFERENCES taxonomy_slot (slot_id)
);

-- X16 건강도를 넣은 점수와 뺀 점수. 건강도가 없으면 넣은 점수는 NULL
CREATE TABLE IF NOT EXISTS part_score (
  setup_id              INTEGER      NOT NULL,
  candidate_id          INTEGER      NOT NULL,
  score_with_health     NUMERIC(8,4) NULL,
  score_without_health  NUMERIC(8,4) NOT NULL,
  CONSTRAINT pk_part_score PRIMARY KEY (setup_id, candidate_id),
  CONSTRAINT fk_ps_part FOREIGN KEY (setup_id, candidate_id) REFERENCES setup_part (setup_id, candidate_id)
);

-- X17 검사를 통과한 부품만(M10 이 지킨다)
CREATE TABLE IF NOT EXISTS setup_fragment (
  fragment_id      INTEGER       NOT NULL,
  slot_id          INTEGER       NOT NULL,
  candidate_id     INTEGER       NOT NULL,
  source_event_id  INTEGER       NOT NULL,
  scan_id          INTEGER       NOT NULL,
  reason           VARCHAR(1000) NOT NULL,
  created_at       TIMESTAMP     NOT NULL,
  CONSTRAINT pk_setup_fragment PRIMARY KEY (fragment_id),
  CONSTRAINT fk_sf_slot  FOREIGN KEY (slot_id)         REFERENCES taxonomy_slot (slot_id),
  CONSTRAINT fk_sf_cand  FOREIGN KEY (candidate_id)    REFERENCES candidate (candidate_id),
  CONSTRAINT fk_sf_event FOREIGN KEY (source_event_id) REFERENCES research_event (event_id),
  CONSTRAINT fk_sf_scan  FOREIGN KEY (scan_id)         REFERENCES scan_result (scan_id)
);

-- X18 조각을 쓴 셋업. 추가만
CREATE TABLE IF NOT EXISTS fragment_use (
  fragment_id  INTEGER   NOT NULL,
  setup_id     INTEGER   NOT NULL,
  used_at      TIMESTAMP NOT NULL,
  CONSTRAINT pk_fragment_use PRIMARY KEY (fragment_id, setup_id),
  CONSTRAINT fk_fu_frag  FOREIGN KEY (fragment_id) REFERENCES setup_fragment (fragment_id),
  CONSTRAINT fk_fu_setup FOREIGN KEY (setup_id)    REFERENCES setup_version (setup_id)
);

-- X21 두 무게는 따로
CREATE TABLE IF NOT EXISTS method_template (
  template_id    INTEGER      NOT NULL,
  case_id        INTEGER      NOT NULL,
  method_name    VARCHAR(200) NOT NULL,
  spec_weight    VARCHAR(100) NOT NULL,
  verify_weight  VARCHAR(100) NOT NULL,
  created_at     TIMESTAMP    NOT NULL,
  CONSTRAINT pk_method_template PRIMARY KEY (template_id),
  CONSTRAINT fk_mt_case FOREIGN KEY (case_id) REFERENCES research_case (case_id)
);

-- X22 칸마다 네 벌이 모두 있어야 한다
CREATE TABLE IF NOT EXISTS method_template_cell (
  template_id   INTEGER       NOT NULL,
  cell_no       INTEGER       NOT NULL,
  cell_name     VARCHAR(200)  NOT NULL,
  instruction   VARCHAR(1000) NOT NULL,
  record_field  VARCHAR(1000) NOT NULL,
  check_rule    VARCHAR(1000) NOT NULL,
  measure       VARCHAR(1000) NOT NULL,
  CONSTRAINT pk_method_template_cell PRIMARY KEY (template_id, cell_no),
  CONSTRAINT fk_mtc_template FOREIGN KEY (template_id) REFERENCES method_template (template_id),
  CONSTRAINT chk_mtc_filled CHECK (TRIM(instruction) <> '' AND TRIM(record_field) <> '' AND TRIM(check_rule) <> '' AND TRIM(measure) <> '')
);

-- ---------------------------------------------------------------------
-- M14 조사 엔진 채점의 추가 칸 · 최종 시험
-- ---------------------------------------------------------------------
-- X25 baseline_* = 같은 비용의 일반 AI, base_* = 비교 기준 판. 비면 보류(v_gate_g8_live)
CREATE TABLE IF NOT EXISTS scorecard_extra (
  engine_version_id        INTEGER       NOT NULL,
  asks_per_case            NUMERIC(10,4) NULL,
  missed_ask_rate          NUMERIC(5,4)  NULL,
  baseline_general_acc     NUMERIC(5,4)  NULL,
  baseline_domain_acc      NUMERIC(5,4)  NULL,
  baseline_cost            NUMERIC(18,4) NULL,
  base_general_acc         NUMERIC(5,4)  NULL,
  base_domain_acc          NUMERIC(5,4)  NULL,
  base_cost                NUMERIC(18,4) NULL,
  base_asks_per_case       NUMERIC(10,4) NULL,
  redirects_per_case       NUMERIC(10,4) NULL,
  base_redirects_per_case  NUMERIC(10,4) NULL,
  domain_json              TEXT          NULL,
  CONSTRAINT pk_scorecard_extra PRIMARY KEY (engine_version_id),
  CONSTRAINT fk_sce_ev FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id)
);

-- X26 판마다 한 번. 이 줄을 먼저 적고 그다음에 정답 파일을 읽는다(R-20)
CREATE TABLE IF NOT EXISTS final_test_open (
  engine_version_id  INTEGER   NOT NULL,
  opened_by_token    INTEGER   NOT NULL,
  opened_at          TIMESTAMP NOT NULL,
  CONSTRAINT pk_final_test_open PRIMARY KEY (engine_version_id),
  CONSTRAINT fk_fto_ev    FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT fk_fto_token FOREIGN KEY (opened_by_token)   REFERENCES agent_token (token_id)
);

-- ---------------------------------------------------------------------
-- 처음 줄 — 보관 기간 셋(값은 사람이 정함), 배포 잠금 한 줄, 새 표의 번호
-- ---------------------------------------------------------------------
INSERT INTO retention_service (data_kind, retention_days, updated_by, updated_at)
SELECT 'idea_text', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM retention_service WHERE data_kind = 'idea_text');
INSERT INTO retention_service (data_kind, retention_days, updated_by, updated_at)
SELECT 'env_card', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM retention_service WHERE data_kind = 'env_card');
INSERT INTO retention_service (data_kind, retention_days, updated_by, updated_at)
SELECT 'shelf', NULL, NULL, CURRENT_TIMESTAMP FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM retention_service WHERE data_kind = 'shelf');

INSERT INTO ops_lock (lock_name, stop_requested)
SELECT 'judge-deploy', FALSE FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM ops_lock WHERE lock_name = 'judge-deploy');

INSERT INTO id_sequence (seq_name, next_val)
SELECT 'org_policy_history', d.n FROM (SELECT COALESCE(MAX(hist_id), 0) + 1 AS n FROM org_policy_history WHERE hist_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'org_policy_history');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'shelf_view_log', d.n FROM (SELECT COALESCE(MAX(view_id), 0) + 1 AS n FROM shelf_view_log WHERE view_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'shelf_view_log');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'part_reuse_log', d.n FROM (SELECT COALESCE(MAX(reuse_id), 0) + 1 AS n FROM part_reuse_log WHERE reuse_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'part_reuse_log');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'result_delivery', d.n FROM (SELECT COALESCE(MAX(delivery_id), 0) + 1 AS n FROM result_delivery WHERE delivery_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'result_delivery');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'setup_fragment', d.n FROM (SELECT COALESCE(MAX(fragment_id), 0) + 1 AS n FROM setup_fragment WHERE fragment_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'setup_fragment');
INSERT INTO id_sequence (seq_name, next_val)
SELECT 'method_template', d.n FROM (SELECT COALESCE(MAX(template_id), 0) + 1 AS n FROM method_template WHERE template_id < 900000000) d
WHERE NOT EXISTS (SELECT 1 FROM id_sequence WHERE seq_name = 'method_template');
