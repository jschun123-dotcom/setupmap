-- 0002_spec_additions.sql — 먼저 쓰는 덧붙임 표 20개 (data-model.md §3 의 X01~X08·X13~X15·X23·X24·X27~X32·X34)
-- 기준 DDL(fogmap_ddl.sql)은 고치지 않고 FK 로만 잇는다. MariaDB·SQLite 가 같은 파일을 쓴다.
-- 멱등: IF NOT EXISTS. 이미 만들어진 표의 열은 이 파일로 바뀌지 않는다 — 열을 바꾸려면 새 번호 파일을 만든다.

-- X01 번호표. next_val = 다음에 줄 번호
CREATE TABLE IF NOT EXISTS id_sequence (
  seq_name  VARCHAR(64) NOT NULL,
  next_val  INTEGER     NOT NULL,
  CONSTRAINT pk_id_sequence PRIMARY KEY (seq_name),
  CONSTRAINT chk_seq_next CHECK (next_val >= 1)
);

-- ---------------------------------------------------------------------
-- M01 계정·설정·감사
-- ---------------------------------------------------------------------
-- X02
CREATE TABLE IF NOT EXISTS app_credential (
  user_id        INTEGER      NOT NULL,
  login_id       VARCHAR(100) NOT NULL,
  password_hash  VARCHAR(255) NOT NULL,
  updated_at     TIMESTAMP    NOT NULL,
  CONSTRAINT pk_app_credential PRIMARY KEY (user_id),
  CONSTRAINT uq_cred_login UNIQUE (login_id),
  CONSTRAINT fk_cred_user FOREIGN KEY (user_id) REFERENCES app_user (user_id)
);

-- X03
CREATE TABLE IF NOT EXISTS app_session (
  session_hash  VARCHAR(128) NOT NULL,
  user_id       INTEGER      NOT NULL,
  created_at    TIMESTAMP    NOT NULL,
  expires_at    TIMESTAMP    NOT NULL,
  revoked_at    TIMESTAMP    NULL,
  CONSTRAINT pk_app_session PRIMARY KEY (session_hash),
  CONSTRAINT fk_sess_user FOREIGN KEY (user_id) REFERENCES app_user (user_id)
);

-- X04
CREATE TABLE IF NOT EXISTS agent_token (
  token_id    INTEGER      NOT NULL,
  user_id     INTEGER      NOT NULL,
  kind        VARCHAR(20)  NOT NULL,
  token_hash  VARCHAR(128) NOT NULL,
  label       VARCHAR(100) NOT NULL,
  created_at  TIMESTAMP    NOT NULL,
  revoked_at  TIMESTAMP    NULL,
  CONSTRAINT pk_agent_token PRIMARY KEY (token_id),
  CONSTRAINT uq_token_hash UNIQUE (token_hash),
  CONSTRAINT fk_token_user FOREIGN KEY (user_id) REFERENCES app_user (user_id),
  CONSTRAINT chk_token_kind CHECK (kind IN ('agent','ci'))
);

-- X13 setting_value 가 NULL 이면 "정하지 않음"(data-model §3-2)
CREATE TABLE IF NOT EXISTS service_setting (
  setting_key    VARCHAR(100) NOT NULL,
  setting_value  VARCHAR(500) NULL,
  updated_by     INTEGER      NULL,
  updated_at     TIMESTAMP    NOT NULL,
  CONSTRAINT pk_service_setting PRIMARY KEY (setting_key),
  CONSTRAINT fk_set_user FOREIGN KEY (updated_by) REFERENCES app_user (user_id)
);

-- X14 추가만. 행위자 없음은 시스템 작업(anonymize)뿐
CREATE TABLE IF NOT EXISTS admin_audit (
  audit_id       INTEGER       NOT NULL,
  actor_user_id  INTEGER       NULL,
  action_kind    VARCHAR(30)   NOT NULL,
  target_kind    VARCHAR(30)   NOT NULL,
  target_id      VARCHAR(100)  NOT NULL,
  before_value   VARCHAR(1000) NULL,
  after_value    VARCHAR(1000) NULL,
  acted_at       TIMESTAMP     NOT NULL,
  CONSTRAINT pk_admin_audit PRIMARY KEY (audit_id),
  CONSTRAINT fk_aud_actor FOREIGN KEY (actor_user_id) REFERENCES app_user (user_id),
  CONSTRAINT chk_aud_kind CHECK (action_kind IN ('issue_user','reset_password','org_create','org_join','org_role_set',
                                                 'org_leave','setting_set','retention_set','policy_set','access_decide',
                                                 'approval_decide','token_issue','token_revoke','anonymize')),
  CONSTRAINT chk_aud_actor CHECK (actor_user_id IS NOT NULL OR action_kind = 'anonymize')
);

-- ---------------------------------------------------------------------
-- M02 구상 입력 · M03 범위안 수정본
-- ---------------------------------------------------------------------
-- X05
CREATE TABLE IF NOT EXISTS case_input (
  case_id  INTEGER       NOT NULL,
  field    VARCHAR(20)   NOT NULL,
  value    VARCHAR(1000) NOT NULL,
  source   VARCHAR(20)   NOT NULL,
  CONSTRAINT pk_case_input PRIMARY KEY (case_id, field),
  CONSTRAINT fk_ci_case FOREIGN KEY (case_id) REFERENCES research_case (case_id),
  CONSTRAINT chk_ci_field CHECK (field IN ('situation','want','outcome','who_where','scope_when','have','cannot')),
  CONSTRAINT chk_ci_source CHECK (source IN ('human','clarify','guess'))
);

-- X06 한 차례에 다섯까지·사실 질문 0 은 M02 가 지킨다
CREATE TABLE IF NOT EXISTS clarify_question (
  question_id       INTEGER       NOT NULL,
  case_id           INTEGER       NOT NULL,
  round_no          INTEGER       NOT NULL,
  seq               INTEGER       NOT NULL,
  question          VARCHAR(1000) NOT NULL,
  suggested_answer  VARCHAR(1000) NOT NULL,
  user_answer       VARCHAR(1000) NULL,
  accepted          BOOLEAN       NULL,
  is_fact_like      BOOLEAN       NOT NULL DEFAULT FALSE,
  asked_at          TIMESTAMP     NOT NULL,
  answered_at       TIMESTAMP     NULL,
  CONSTRAINT pk_clarify_question PRIMARY KEY (question_id),
  CONSTRAINT fk_cq_case FOREIGN KEY (case_id) REFERENCES research_case (case_id)
);

-- X31 고칠 때마다 한 줄. 고정된 것은 마지막 수정본
CREATE TABLE IF NOT EXISTS scope_revision (
  scope_id     INTEGER      NOT NULL,
  revision_no  INTEGER      NOT NULL,
  confidence   NUMERIC(5,4) NOT NULL,
  edited_by    INTEGER      NULL,
  created_at   TIMESTAMP    NOT NULL,
  CONSTRAINT pk_scope_revision PRIMARY KEY (scope_id, revision_no),
  CONSTRAINT fk_srev_scope FOREIGN KEY (scope_id)  REFERENCES scope_plan (scope_id),
  CONSTRAINT fk_srev_user  FOREIGN KEY (edited_by) REFERENCES app_user (user_id),
  CONSTRAINT chk_srev_no CHECK (revision_no >= 1),
  CONSTRAINT chk_srev_conf CHECK (confidence >= 0 AND confidence <= 1)
);

-- X07 수정본마다 항목 전체. 이름만 아는 곳 = site_name 은 있고 link_url 이 빔
CREATE TABLE IF NOT EXISTS scope_item (
  scope_id     INTEGER       NOT NULL,
  revision_no  INTEGER       NOT NULL,
  item_no      INTEGER       NOT NULL,
  slot_id      INTEGER       NOT NULL,
  flow_stage   VARCHAR(20)   NOT NULL,
  included     BOOLEAN       NOT NULL,
  site_name    VARCHAR(300)  NULL,
  link_url     VARCHAR(2000) NULL,
  look_for     VARCHAR(1000) NULL,
  reason       VARCHAR(1000) NOT NULL,
  plain_note   VARCHAR(1000) NULL,
  is_guess     BOOLEAN       NOT NULL,
  change_kind  VARCHAR(20)   NOT NULL,
  CONSTRAINT pk_scope_item PRIMARY KEY (scope_id, revision_no, item_no),
  CONSTRAINT fk_sit_rev  FOREIGN KEY (scope_id, revision_no) REFERENCES scope_revision (scope_id, revision_no),
  CONSTRAINT fk_sit_slot FOREIGN KEY (slot_id) REFERENCES taxonomy_slot (slot_id),
  CONSTRAINT chk_sit_stage CHECK (flow_stage IN ('goal','data','method','build','verify','release')),
  CONSTRAINT chk_sit_change CHECK (change_kind IN ('added','removed','changed','kept'))
);

-- X32 취소한 추가 초안. scope_plan 줄은 지우지 않는다
CREATE TABLE IF NOT EXISTS scope_cancel (
  scope_id      INTEGER   NOT NULL,
  cancelled_by  INTEGER   NOT NULL,
  cancelled_at  TIMESTAMP NOT NULL,
  CONSTRAINT pk_scope_cancel PRIMARY KEY (scope_id),
  CONSTRAINT fk_scx_scope FOREIGN KEY (scope_id)     REFERENCES scope_plan (scope_id),
  CONSTRAINT fk_scx_user  FOREIGN KEY (cancelled_by) REFERENCES app_user (user_id)
);

-- ---------------------------------------------------------------------
-- M17 게이트 문구 · M07 숫자 증명 · M10 파일 · M12 체험
-- ---------------------------------------------------------------------
-- X08
CREATE TABLE IF NOT EXISTS gate_message (
  gate_id  VARCHAR(3)   NOT NULL,
  screen   VARCHAR(5)   NOT NULL,
  variant  VARCHAR(30)  NOT NULL,
  message  VARCHAR(300) NOT NULL,
  CONSTRAINT pk_gate_message PRIMARY KEY (gate_id, screen, variant),
  CONSTRAINT fk_gm_gate FOREIGN KEY (gate_id) REFERENCES gate_def (gate_id)
);

-- X23 세는 규칙은 research R-17. 함께 찾은 것이 0 이면 추정 불가
CREATE TABLE IF NOT EXISTS bundle_proof (
  bundle_id        INTEGER      NOT NULL,
  n_route_a        INTEGER      NOT NULL,
  n_route_b        INTEGER      NOT NULL,
  common_found     INTEGER      NOT NULL,
  est_status       VARCHAR(20)  NOT NULL,
  formula          VARCHAR(50)  NOT NULL,
  optimistic_note  VARCHAR(500) NOT NULL,
  CONSTRAINT pk_bundle_proof PRIMARY KEY (bundle_id),
  CONSTRAINT fk_bp_bundle FOREIGN KEY (bundle_id) REFERENCES research_bundle (bundle_id),
  CONSTRAINT chk_bp_status CHECK (est_status IN ('estimated','not_estimable')),
  CONSTRAINT chk_bp_counts CHECK (common_found >= 0 AND common_found <= n_route_a AND common_found <= n_route_b),
  CONSTRAINT chk_bp_common CHECK ((common_found = 0 AND est_status = 'not_estimable')
                                  OR (common_found > 0 AND est_status = 'estimated'))
);

-- X34 ref = 내용의 sha256(소문자 16진수 64자)
CREATE TABLE IF NOT EXISTS file_blob (
  ref         VARCHAR(64)  NOT NULL,
  media_type  VARCHAR(100) NOT NULL,
  body        LONGTEXT     NOT NULL,
  created_at  TIMESTAMP    NOT NULL,
  CONSTRAINT pk_file_blob PRIMARY KEY (ref),
  -- SQLite 에는 REGEXP 가 없어, 쓸 수 있는 글자를 모두 지우면 남는 것이 없는지로 본다. HEX 는 대문자를 가린다(정렬 규칙과 무관)
  CONSTRAINT chk_fb_ref CHECK (LENGTH(ref) = 64 AND HEX(ref) = HEX(LOWER(ref)) AND LENGTH(
    REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(ref,'0',''),'1',''),'2',''),'3',''),'4',''),'5',''),'6',''),'7',''),'8',''),'9',''),'a',''),'b',''),'c',''),'d',''),'e',''),'f','')) = 0)
);

-- X15 남은 수와 확인 시각은 stopped 가 될 때 채운다(M12)
CREATE TABLE IF NOT EXISTS trial_run_detail (
  trial_id                 INTEGER      NOT NULL,
  job_name                 VARCHAR(100) NULL,
  owner_label              VARCHAR(100) NULL,
  expires_at               TIMESTAMP    NULL,
  residual_count           INTEGER      NULL,
  residual_checked_at      TIMESTAMP    NULL,
  switched_to_download_at  TIMESTAMP    NULL,
  result_ref               VARCHAR(500) NULL,
  CONSTRAINT pk_trial_run_detail PRIMARY KEY (trial_id),
  CONSTRAINT fk_trd_trial FOREIGN KEY (trial_id) REFERENCES trial_run (trial_id),
  CONSTRAINT chk_trd_residual CHECK (residual_count IS NULL OR residual_count >= 0)
);

-- ---------------------------------------------------------------------
-- M14·M15·M05 판정 모델 판과 배포
-- ---------------------------------------------------------------------
-- X24 지표는 모두 NULL 허용. passed 면 어느 종류든 필수인 칸(data-model §4-1)이 있어야 한다.
--     champion_*(현행 판 대비)는 첫 판이면 해당 없음이라 v_gate_g8_live 가 본다.
CREATE TABLE IF NOT EXISTS judge_gate_result (
  engine_version_id      INTEGER       NOT NULL,
  gate_spec_sha          VARCHAR(64)   NOT NULL,
  devset_sha             VARCHAR(64)   NOT NULL,
  stage_reached          VARCHAR(20)   NOT NULL,
  verdict                VARCHAR(20)   NOT NULL,
  model_sha256           VARCHAR(64)   NULL,
  model_from_version_id  INTEGER       NULL,
  miss10                 NUMERIC(8,6)  NULL,
  miss10_lo              NUMERIC(8,6)  NULL,
  miss10_hi              NUMERIC(8,6)  NULL,
  random_miss10          NUMERIC(8,6)  NULL,
  random_lo              NUMERIC(8,6)  NULL,
  random_hi              NUMERIC(8,6)  NULL,
  champion_miss10        NUMERIC(8,6)  NULL,
  champion_lo            NUMERIC(8,6)  NULL,
  champion_hi            NUMERIC(8,6)  NULL,
  domain_json            TEXT          NULL,
  p95_ms                 NUMERIC(12,3) NULL,
  memory_mb              NUMERIC(12,3) NULL,
  image_mb               NUMERIC(12,3) NULL,
  leak_overlap           INTEGER       NULL,
  cells_json             TEXT          NULL,
  reasons                TEXT          NULL,
  CONSTRAINT pk_judge_gate_result PRIMARY KEY (engine_version_id),
  CONSTRAINT fk_jgr_ev   FOREIGN KEY (engine_version_id)     REFERENCES engine_version (engine_version_id),
  CONSTRAINT fk_jgr_from FOREIGN KEY (model_from_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT chk_jgr_stage CHECK (stage_reached IN ('train','evaluate','smoke','done')),
  CONSTRAINT chk_jgr_verdict CHECK (verdict IN ('passed','failed','held')),
  CONSTRAINT chk_jgr_passed CHECK (verdict <> 'passed' OR (
    miss10 IS NOT NULL AND miss10_lo IS NOT NULL AND miss10_hi IS NOT NULL
    AND random_miss10 IS NOT NULL AND random_lo IS NOT NULL AND random_hi IS NOT NULL
    AND domain_json IS NOT NULL AND p95_ms IS NOT NULL AND memory_mb IS NOT NULL
    AND image_mb IS NOT NULL AND leak_overlap IS NOT NULL))
);

-- X27 배포하지 않은 판(학습 실패 등)도 적으므로 그때 없을 수 있는 칸은 비워 두고, 배포한 판이면 채운다
CREATE TABLE IF NOT EXISTS release_record (
  release_id         INTEGER       NOT NULL,
  release_name       VARCHAR(100)  NOT NULL,
  change_kind        VARCHAR(20)   NOT NULL,
  engine_version_id  INTEGER       NOT NULL,
  code_commit        VARCHAR(64)   NOT NULL,
  training_commit    VARCHAR(64)   NULL,
  data_hash          VARCHAR(64)   NOT NULL,
  devset_sha         VARCHAR(64)   NOT NULL,
  mlflow_run_id      VARCHAR(64)   NULL,
  model_version      VARCHAR(100)  NULL,
  image_tag          VARCHAR(200)  NULL,
  image_digest       VARCHAR(200)  NULL,
  base_image_id      VARCHAR(200)  NOT NULL,
  eval_report_ref    VARCHAR(500)  NULL,
  approval_ref       INTEGER       NULL,
  seed               INTEGER       NULL,
  lib_versions       VARCHAR(2000) NULL,
  deployed           BOOLEAN       NOT NULL DEFAULT FALSE,
  created_at         TIMESTAMP     NOT NULL,
  CONSTRAINT pk_release_record PRIMARY KEY (release_id),
  CONSTRAINT fk_rel_ev FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT fk_rel_action FOREIGN KEY (approval_ref) REFERENCES ops_action (action_id),
  CONSTRAINT chk_rel_kind CHECK (change_kind IN ('baseline','redeploy','code','data','model','mixed','incident')),
  CONSTRAINT chk_rel_deployed CHECK (deployed = FALSE OR (
    image_tag IS NOT NULL AND model_version IS NOT NULL AND eval_report_ref IS NOT NULL
    AND seed IS NOT NULL AND lib_versions IS NOT NULL))
);

-- X28
CREATE TABLE IF NOT EXISTS ops_notification (
  note_id            INTEGER       NOT NULL,
  engine_version_id  INTEGER       NULL,
  kind               VARCHAR(20)   NOT NULL,
  message            VARCHAR(1000) NOT NULL,
  created_at         TIMESTAMP     NOT NULL,
  read_by            INTEGER       NULL,
  read_at            TIMESTAMP     NULL,
  CONSTRAINT pk_ops_notification PRIMARY KEY (note_id),
  CONSTRAINT fk_note_ev   FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT fk_note_user FOREIGN KEY (read_by)           REFERENCES app_user (user_id),
  CONSTRAINT chk_note_kind CHECK (kind IN ('promote_ready','held','failed','rolled_back','rollback_needed',
                                           'mismatch','approval_wait'))
);

-- X29 'judge-deploy' 한 줄. 배포가 끝나도 줄은 남아 last_finished_at 을 지닌다(그래서 쥔 쪽 칸은 비울 수 있음)
CREATE TABLE IF NOT EXISTS ops_lock (
  lock_name           VARCHAR(50)  NOT NULL,
  holder              VARCHAR(200) NULL,
  acquired_at         TIMESTAMP    NULL,
  expires_at          TIMESTAMP    NULL,
  version_id          INTEGER      NULL,
  prev_version_id     INTEGER      NULL,
  prev_image_tag      VARCHAR(200) NULL,
  prev_alias_version  VARCHAR(100) NULL,
  stop_requested      BOOLEAN      NOT NULL DEFAULT FALSE,
  step                VARCHAR(30)  NULL,
  last_finished_at    TIMESTAMP    NULL,
  CONSTRAINT pk_ops_lock PRIMARY KEY (lock_name),
  CONSTRAINT fk_lock_ev   FOREIGN KEY (version_id)      REFERENCES engine_version (engine_version_id),
  CONSTRAINT fk_lock_prev FOREIGN KEY (prev_version_id) REFERENCES engine_version (engine_version_id)
);

-- X30 시도 실패와, 다시 불러도 실패한 사용자 요청 실패를 따로 센다
CREATE TABLE IF NOT EXISTS judge_call_stat (
  window_start       TIMESTAMP   NOT NULL,
  kind               VARCHAR(20) NOT NULL,
  engine_version_id  INTEGER     NOT NULL,
  attempts           INTEGER     NOT NULL DEFAULT 0,
  attempt_failures   INTEGER     NOT NULL DEFAULT 0,
  request_failures   INTEGER     NOT NULL DEFAULT 0,
  CONSTRAINT pk_judge_call_stat PRIMARY KEY (window_start, kind, engine_version_id),
  CONSTRAINT fk_jcs_ev FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT chk_jcs_counts CHECK (attempts >= 0 AND attempt_failures >= 0 AND request_failures >= 0
                                   AND attempt_failures <= attempts)
);
