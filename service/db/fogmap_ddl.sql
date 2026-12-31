-- =====================================================================
-- fogmap_ddl.sql — FogMap (DDBM 캔버스) 데이터베이스 DDL
-- 설계서: SD_03_데이터베이스설계서_DDBM캔버스.md
-- 순서  : ① 테이블(FK 위상 정렬) ② gate_def 적재 ③ 뷰 ④ 인덱스 ⑤ 위반 시도(주석)
-- 멱등  : CREATE TABLE/INDEX IF NOT EXISTS · DROP VIEW IF EXISTS 후 CREATE
--         (IF [NOT] EXISTS 는 ISO 표준이 아님 — PostgreSQL·MariaDB·SQLite 지원. 멱등 실행 목적)
-- 문자열 연결 '||' 는 표준. MariaDB 는 sql_mode 에 PIPES_AS_CONCAT 필요.
-- 트리거 없음 — 문법이 DBMS마다 달라 설계서 §15-2 애플리케이션 계약으로 대체.
-- 대리키 자동 채번 없음 — IDENTITY 는 MariaDB 미지원. 애플리케이션·시퀀스가 채운다 [추론].
-- 실행 검증 3종(무오류·멱등·위반 거부): tests/db/test_ddl.py 가 MariaDB 12.1 · SQLite 3.54 에서 수행(이슈 #228).
-- design/ 원본과 다른 곳(#228): v_user_masked 의 SUBSTRING(x FROM 1 FOR 1) → SUBSTRING(x, 1, 1)
--   (SQLite 가 FROM·FOR 꼴을 모름. 쉼표 꼴은 PostgreSQL·MariaDB·SQLite 모두 지원)
-- 원천에 없는 상수(보관 기간·확신 기준·관문 수치·체험 제한값)는 컬럼만 두고 비운다.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 영역 A — 계정·조직
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_user (
  user_id       INTEGER      NOT NULL,
  display_name  VARCHAR(100) NOT NULL,
  user_role     VARCHAR(20)  NOT NULL,
  created_at    TIMESTAMP    NOT NULL,
  CONSTRAINT pk_app_user PRIMARY KEY (user_id),
  CONSTRAINT chk_user_role CHECK (user_role IN ('user','operator'))
);

CREATE TABLE IF NOT EXISTS organization (
  org_id    INTEGER      NOT NULL,
  org_name  VARCHAR(200) NOT NULL,
  CONSTRAINT pk_organization PRIMARY KEY (org_id)
);

CREATE TABLE IF NOT EXISTS org_member (
  org_id       INTEGER     NOT NULL,
  user_id      INTEGER     NOT NULL,
  member_role  VARCHAR(20) NOT NULL,
  CONSTRAINT pk_org_member PRIMARY KEY (org_id, user_id),
  CONSTRAINT fk_om_org  FOREIGN KEY (org_id)  REFERENCES organization (org_id),
  CONSTRAINT fk_om_user FOREIGN KEY (user_id) REFERENCES app_user (user_id),
  CONSTRAINT chk_member_role CHECK (member_role IN ('member','admin'))
);

-- BR-ORG-02 · BR-SET-06: 열람자와 보관 기간은 조직 관리자가 정한다. 보관 기간 값은 원천에 없어 NULL 허용.
CREATE TABLE IF NOT EXISTS org_policy (
  org_id          INTEGER     NOT NULL,
  target_kind     VARCHAR(20) NOT NULL,
  viewer_scope    VARCHAR(20) NOT NULL,
  retention_days  INTEGER,
  updated_by      INTEGER     NOT NULL,
  updated_at      TIMESTAMP   NOT NULL,
  CONSTRAINT pk_org_policy PRIMARY KEY (org_id, target_kind),
  CONSTRAINT fk_op_org  FOREIGN KEY (org_id)     REFERENCES organization (org_id),
  CONSTRAINT fk_op_user FOREIGN KEY (updated_by) REFERENCES app_user (user_id),
  CONSTRAINT chk_op_target CHECK (target_kind IN ('shelf','env_card')),
  CONSTRAINT chk_op_viewer CHECK (viewer_scope IN ('org','self')),
  CONSTRAINT chk_op_retention CHECK (retention_days IS NULL OR retention_days > 0)
);

-- G7 해제 경로: 구성원 요청 → 조직 관리자 처리
CREATE TABLE IF NOT EXISTS shelf_access_request (
  request_id    INTEGER     NOT NULL,
  org_id        INTEGER     NOT NULL,
  requester_id  INTEGER     NOT NULL,
  owner_id      INTEGER     NOT NULL,
  status        VARCHAR(20) NOT NULL,
  decided_by    INTEGER,
  requested_at  TIMESTAMP   NOT NULL,
  decided_at    TIMESTAMP,
  CONSTRAINT pk_sar PRIMARY KEY (request_id),
  CONSTRAINT fk_sar_org   FOREIGN KEY (org_id)       REFERENCES organization (org_id),
  CONSTRAINT fk_sar_req   FOREIGN KEY (requester_id) REFERENCES app_user (user_id),
  CONSTRAINT fk_sar_owner FOREIGN KEY (owner_id)     REFERENCES app_user (user_id),
  CONSTRAINT fk_sar_dec   FOREIGN KEY (decided_by)   REFERENCES app_user (user_id),
  CONSTRAINT chk_sar_status CHECK (status IN ('pending','granted','rejected')),
  CONSTRAINT chk_sar_self CHECK (requester_id <> owner_id),
  -- BR-ORG-02: 처리된 요청은 처리자·시각을 가진다
  CONSTRAINT chk_sar_decided CHECK (
    (status = 'pending' AND decided_by IS NULL AND decided_at IS NULL)
    OR (status <> 'pending' AND decided_by IS NOT NULL AND decided_at IS NOT NULL))
);

-- ---------------------------------------------------------------------
-- 영역 B(분류) · 영역 F(엔진 판) — research_case 가 참조하므로 먼저 만든다
-- ---------------------------------------------------------------------
-- BR-ORG-01: 개인·조직이 같은 분류 체계를 공유한다
CREATE TABLE IF NOT EXISTS taxonomy_slot (
  slot_id         INTEGER      NOT NULL,
  slot_name       VARCHAR(200) NOT NULL,
  parent_slot_id  INTEGER,
  CONSTRAINT pk_taxonomy_slot PRIMARY KEY (slot_id),
  CONSTRAINT fk_slot_parent FOREIGN KEY (parent_slot_id) REFERENCES taxonomy_slot (slot_id)
);

-- status 는 관문 판정 스냅(기준값이 원천에 없어 DB가 재계산할 수 없음)
CREATE TABLE IF NOT EXISTS engine_version (
  engine_version_id  INTEGER      NOT NULL,
  kind               VARCHAR(20)  NOT NULL,
  version_label      VARCHAR(50)  NOT NULL,
  status             VARCHAR(20)  NOT NULL,
  irreversible       BOOLEAN      NOT NULL DEFAULT FALSE,
  base_version_id    INTEGER,
  created_at         TIMESTAMP    NOT NULL,
  CONSTRAINT pk_engine_version PRIMARY KEY (engine_version_id),
  CONSTRAINT fk_ev_base FOREIGN KEY (base_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT uq_ev_label UNIQUE (kind, version_label),
  CONSTRAINT chk_ev_kind CHECK (kind IN ('engine','judge_model')),
  CONSTRAINT chk_ev_status CHECK (status IN ('scored','held','failed','passed','awaiting_approval',
                                             'promoted','stopped','rolled_back','aborted'))
);

-- H7: 종류별 현행 판은 정확히 하나 — PK 가 강제
CREATE TABLE IF NOT EXISTS champion (
  kind               VARCHAR(20) NOT NULL,
  engine_version_id  INTEGER     NOT NULL,
  since_at           TIMESTAMP   NOT NULL,
  CONSTRAINT pk_champion PRIMARY KEY (kind),
  CONSTRAINT fk_ch_ev FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT chk_ch_kind CHECK (kind IN ('engine','judge_model'))
);

-- BR-OPS-05: 도구 이름을 가린 채 잰다 — 도구명 컬럼 없음. 과정 여섯 칸 이름은 원천에 없어 문자열 하나.
CREATE TABLE IF NOT EXISTS scorecard (
  engine_version_id  INTEGER       NOT NULL,
  general_acc        NUMERIC(5,4),
  domain_acc         NUMERIC(5,4),
  process_scores     VARCHAR(1000),
  usage_cost         NUMERIC(18,4),
  domains_measured   INTEGER       NOT NULL,
  domains_total      INTEGER       NOT NULL,
  baseline_compared  BOOLEAN       NOT NULL,
  scored_at          TIMESTAMP     NOT NULL,
  CONSTRAINT pk_scorecard PRIMARY KEY (engine_version_id),
  CONSTRAINT fk_sc_ev FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT chk_sc_domains CHECK (domains_measured >= 0 AND domains_measured <= domains_total)
);

-- ---------------------------------------------------------------------
-- 영역 B — 의뢰·범위안
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS research_case (
  case_id             INTEGER       NOT NULL,
  channel             VARCHAR(20)   NOT NULL,
  owner_user_id       INTEGER,
  agent_client_label  VARCHAR(100),
  org_id              INTEGER,
  idea_text           VARCHAR(4000) NOT NULL,
  status              VARCHAR(30)   NOT NULL,
  irreversible        BOOLEAN       NOT NULL DEFAULT FALSE,
  engine_version_id   INTEGER       NOT NULL,
  created_at          TIMESTAMP     NOT NULL,
  CONSTRAINT pk_research_case PRIMARY KEY (case_id),
  CONSTRAINT fk_rc_owner FOREIGN KEY (owner_user_id)     REFERENCES app_user (user_id),
  CONSTRAINT fk_rc_org   FOREIGN KEY (org_id)            REFERENCES organization (org_id),
  CONSTRAINT fk_rc_ev    FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT chk_rc_status CHECK (status IN ('scope_pending','researching','shelf','extra_scope_pending',
                                             'extra_researching','selected','setup','aborted')),
  -- BR-AGT-04: 스킬·웹·MCP 세 통로가 같은 테이블·같은 규칙으로 기록된다
  CONSTRAINT chk_case_channel CHECK (
    (channel IN ('web','org_gap') AND owner_user_id IS NOT NULL)
    OR (channel = 'agent' AND agent_client_label IS NOT NULL)),
  CONSTRAINT chk_rc_org_gap CHECK (channel <> 'org_gap' OR org_id IS NOT NULL)
);

-- H1 빈 곳 의뢰
CREATE TABLE IF NOT EXISTS org_gap_request (
  gap_request_id  INTEGER   NOT NULL,
  org_id          INTEGER   NOT NULL,
  member_id       INTEGER   NOT NULL,
  slot_id         INTEGER   NOT NULL,
  case_id         INTEGER   NOT NULL,
  created_at      TIMESTAMP NOT NULL,
  CONSTRAINT pk_org_gap_request PRIMARY KEY (gap_request_id),
  CONSTRAINT uq_ogr_case UNIQUE (case_id),
  CONSTRAINT fk_ogr_member FOREIGN KEY (org_id, member_id) REFERENCES org_member (org_id, user_id),
  CONSTRAINT fk_ogr_slot   FOREIGN KEY (slot_id) REFERENCES taxonomy_slot (slot_id),
  CONSTRAINT fk_ogr_case   FOREIGN KEY (case_id) REFERENCES research_case (case_id)
);

-- 범위안 판. 판 고정 후 불변(애플리케이션), 차이는 v_scope_diff 로 유도.
CREATE TABLE IF NOT EXISTS scope_plan (
  scope_id          INTEGER       NOT NULL,
  case_id           INTEGER       NOT NULL,
  version_no        INTEGER       NOT NULL,
  base_scope_id     INTEGER,
  status            VARCHAR(20)   NOT NULL,
  stop_criterion    VARCHAR(1000) NOT NULL,
  purpose_aliases   VARCHAR(1000),
  confidence_label  VARCHAR(20)   NOT NULL,
  approved_by_kind  VARCHAR(20),
  skip_reason       VARCHAR(1000),
  fixed_at          TIMESTAMP,
  CONSTRAINT pk_scope_plan PRIMARY KEY (scope_id),
  -- BR-SCH-01: 판 번호는 조사 건 안에서 유일
  CONSTRAINT uq_scope_version UNIQUE (case_id, version_no),
  CONSTRAINT fk_sp_case FOREIGN KEY (case_id)       REFERENCES research_case (case_id),
  CONSTRAINT fk_sp_base FOREIGN KEY (base_scope_id) REFERENCES scope_plan (scope_id),
  CONSTRAINT chk_sp_version CHECK (version_no >= 1),
  CONSTRAINT chk_sp_base CHECK ((version_no = 1 AND base_scope_id IS NULL) OR (version_no > 1 AND base_scope_id IS NOT NULL)),
  CONSTRAINT chk_sp_status CHECK (status IN ('draft','fixed','superseded')),
  CONSTRAINT chk_sp_confidence CHECK (confidence_label IN ('verified','inferred','unverified')),
  CONSTRAINT chk_sp_approved CHECK (approved_by_kind IS NULL OR approved_by_kind IN ('user','agent','system_skip')),
  -- BR-SCH-01 · BR-AGT-01 · G1: 고정된 판은 승인 주체와 고정 시각을 가진다
  CONSTRAINT chk_scope_fixed CHECK (status = 'draft' OR (approved_by_kind IS NOT NULL AND fixed_at IS NOT NULL)),
  -- BR-SCH-04: 확신이 높아 건너뛰면 그 이유를 남긴다
  CONSTRAINT chk_scope_skip_reason CHECK (approved_by_kind IS NULL OR approved_by_kind <> 'system_skip' OR skip_reason IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS scope_slot (
  scope_id  INTEGER       NOT NULL,
  slot_id   INTEGER       NOT NULL,
  included  BOOLEAN       NOT NULL,
  reason    VARCHAR(1000) NOT NULL,
  CONSTRAINT pk_scope_slot PRIMARY KEY (scope_id, slot_id),
  CONSTRAINT fk_ss_scope FOREIGN KEY (scope_id) REFERENCES scope_plan (scope_id),
  CONSTRAINT fk_ss_slot  FOREIGN KEY (slot_id)  REFERENCES taxonomy_slot (slot_id)
);

-- ---------------------------------------------------------------------
-- 영역 C — 수집·사건 원장 (추가만)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS candidate (
  candidate_id    INTEGER      NOT NULL,
  case_id         INTEGER      NOT NULL,
  slot_id         INTEGER      NOT NULL,
  first_scope_id  INTEGER      NOT NULL,
  cand_name       VARCHAR(300) NOT NULL,
  origin          VARCHAR(20)  NOT NULL,
  generality      VARCHAR(20)  NOT NULL,
  item_key        VARCHAR(300) NOT NULL,
  created_at      TIMESTAMP    NOT NULL,
  CONSTRAINT pk_candidate PRIMARY KEY (candidate_id),
  CONSTRAINT fk_ca_case  FOREIGN KEY (case_id)        REFERENCES research_case (case_id),
  CONSTRAINT fk_ca_slot  FOREIGN KEY (slot_id)        REFERENCES taxonomy_slot (slot_id),
  CONSTRAINT fk_ca_scope FOREIGN KEY (first_scope_id) REFERENCES scope_plan (scope_id),
  CONSTRAINT chk_ca_origin CHECK (origin IN ('search','model_memory','other_tool','reopen')),
  CONSTRAINT chk_ca_generality CHECK (generality IN ('general','domain'))
);

-- 사건 원장. 원문 컬럼 없음(제목·한 줄까지) — Intent [부정적 영향] 공개 자료의 공유 조건
CREATE TABLE IF NOT EXISTS research_event (
  event_id      INTEGER       NOT NULL,
  case_id       INTEGER       NOT NULL,
  scope_id      INTEGER       NOT NULL,
  candidate_id  INTEGER,
  event_kind    VARCHAR(20)   NOT NULL,
  field_label   VARCHAR(200),
  query_text    VARCHAR(1000),
  site          VARCHAR(300),
  page_url      VARCHAR(2000),
  title_line    VARCHAR(500),
  reason        VARCHAR(1000),
  tokens_used   INTEGER,
  occurred_at   TIMESTAMP     NOT NULL,
  CONSTRAINT pk_research_event PRIMARY KEY (event_id),
  CONSTRAINT fk_re_case  FOREIGN KEY (case_id)      REFERENCES research_case (case_id),
  CONSTRAINT fk_re_scope FOREIGN KEY (scope_id)     REFERENCES scope_plan (scope_id),
  CONSTRAINT fk_re_cand  FOREIGN KEY (candidate_id) REFERENCES candidate (candidate_id),
  CONSTRAINT chk_re_kind CHECK (event_kind IN ('search','open','collect','discard','select','not_select',
                                               'reopen','blocked_robots','blocked_rate','compare')),
  -- BR-SCH-03 · BR-EVD-03: 버린 이유·고른 이유·고르지 않은 이유·차단 이유를 남긴다
  CONSTRAINT chk_event_reason CHECK (event_kind NOT IN ('discard','select','not_select','blocked_robots','blocked_rate')
                                     OR reason IS NOT NULL),
  -- BR-SCH-05 · G3: 못 본 곳은 어디인지 남긴다
  CONSTRAINT chk_event_blocked_site CHECK (event_kind NOT IN ('blocked_robots','blocked_rate') OR site IS NOT NULL),
  CONSTRAINT chk_event_open_url CHECK (event_kind <> 'open' OR page_url IS NOT NULL),
  CONSTRAINT chk_event_search_query CHECK (event_kind <> 'search' OR query_text IS NOT NULL),
  CONSTRAINT chk_event_tokens CHECK (tokens_used IS NULL OR tokens_used >= 0)
);

-- G2 근거: 후보 ↔ 그 후보를 연 'open' 사건 (open 여부는 다른 행 조건 → 설계서 §15-3 Q1)
CREATE TABLE IF NOT EXISTS source_path (
  candidate_id   INTEGER NOT NULL,
  open_event_id  INTEGER NOT NULL,
  CONSTRAINT pk_source_path PRIMARY KEY (candidate_id, open_event_id),
  CONSTRAINT fk_spth_cand  FOREIGN KEY (candidate_id)  REFERENCES candidate (candidate_id),
  CONSTRAINT fk_spth_event FOREIGN KEY (open_event_id) REFERENCES research_event (event_id)
);

CREATE TABLE IF NOT EXISTS judgement (
  judgement_id       INTEGER      NOT NULL,
  candidate_id       INTEGER      NOT NULL,
  judge_kind         VARCHAR(20)  NOT NULL,
  label              VARCHAR(20)  NOT NULL,
  confidence         NUMERIC(5,4),
  engine_version_id  INTEGER,
  judged_at          TIMESTAMP    NOT NULL,
  CONSTRAINT pk_judgement PRIMARY KEY (judgement_id),
  CONSTRAINT fk_ju_cand FOREIGN KEY (candidate_id)      REFERENCES candidate (candidate_id),
  CONSTRAINT fk_ju_ev   FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT chk_ju_kind  CHECK (judge_kind IN ('judge_model','llm','human')),
  CONSTRAINT chk_ju_label CHECK (label IN ('use','irrelevant','unknown')),
  CONSTRAINT chk_ju_conf  CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1))
);

-- 사람 개입 기록 (Intent [핵심 데이터] 사람 개입 기록) — 범위 확인·건너뜀·질문 응답·표본 확인
CREATE TABLE IF NOT EXISTS human_intervention (
  hi_id         INTEGER       NOT NULL,
  case_id       INTEGER       NOT NULL,
  kind          VARCHAR(30)   NOT NULL,
  candidate_id  INTEGER,
  answer        VARCHAR(20),
  reason        VARCHAR(1000),
  occurred_at   TIMESTAMP     NOT NULL,
  CONSTRAINT pk_human_intervention PRIMARY KEY (hi_id),
  CONSTRAINT fk_hi_case FOREIGN KEY (case_id)      REFERENCES research_case (case_id),
  CONSTRAINT fk_hi_cand FOREIGN KEY (candidate_id) REFERENCES candidate (candidate_id),
  CONSTRAINT chk_hi_kind CHECK (kind IN ('scope_confirm','scope_skip','low_conf_question','sample_check')),
  CONSTRAINT chk_hi_answer CHECK (answer IS NULL OR answer IN ('use','irrelevant','unknown','correct','incorrect')),
  -- BR-SCH-04: 건너뛴 확인은 이유와 함께
  CONSTRAINT chk_hi_skip_reason CHECK (kind <> 'scope_skip' OR reason IS NOT NULL),
  CONSTRAINT chk_hi_cand CHECK (kind NOT IN ('low_conf_question','sample_check') OR candidate_id IS NOT NULL)
);

-- 다른 AI 조사 도구 결과 — 도구 이름은 가림(alias)
CREATE TABLE IF NOT EXISTS other_tool_result (
  otr_id      INTEGER      NOT NULL,
  case_id     INTEGER      NOT NULL,
  tool_alias  VARCHAR(50)  NOT NULL,
  run_no      INTEGER      NOT NULL,
  item_key    VARCHAR(300) NOT NULL,
  CONSTRAINT pk_other_tool_result PRIMARY KEY (otr_id),
  CONSTRAINT fk_otr_case FOREIGN KEY (case_id) REFERENCES research_case (case_id),
  CONSTRAINT uq_otr_item UNIQUE (case_id, tool_alias, run_no, item_key),
  CONSTRAINT chk_otr_run CHECK (run_no >= 1)
);

-- 조사 묶음 판(H2·H4) + 숫자 증명 스냅. 고정 근거: 판본. 재계산 금지.
CREATE TABLE IF NOT EXISTS research_bundle (
  bundle_id          INTEGER   NOT NULL,
  case_id            INTEGER   NOT NULL,
  version_no         INTEGER   NOT NULL,
  scope_id           INTEGER   NOT NULL,
  engine_version_id  INTEGER   NOT NULL,
  seen_count         INTEGER   NOT NULL,
  overlap_count      INTEGER   NOT NULL,
  outside_count      INTEGER   NOT NULL,
  est_missing        INTEGER,
  est_low            INTEGER,
  est_high           INTEGER,
  created_at         TIMESTAMP NOT NULL,
  CONSTRAINT pk_research_bundle PRIMARY KEY (bundle_id),
  CONSTRAINT uq_bundle_version UNIQUE (case_id, version_no),
  CONSTRAINT fk_rb_case  FOREIGN KEY (case_id)           REFERENCES research_case (case_id),
  CONSTRAINT fk_rb_scope FOREIGN KEY (scope_id)          REFERENCES scope_plan (scope_id),
  CONSTRAINT fk_rb_ev    FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  -- BR-EVD-02: 세 숫자와 추정 범위의 정합
  CONSTRAINT chk_bundle_counts CHECK (
    seen_count >= 0 AND overlap_count >= 0 AND outside_count >= 0
    AND overlap_count <= seen_count AND outside_count <= seen_count
    AND (est_missing IS NULL OR est_missing >= 0)
    AND (est_low IS NULL OR est_high IS NULL OR est_low <= est_high))
);

-- ---------------------------------------------------------------------
-- 영역 D — 서가·선택·학습
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS selection (
  selection_id  INTEGER     NOT NULL,
  case_id       INTEGER     NOT NULL,
  bundle_id     INTEGER     NOT NULL,
  status        VARCHAR(20) NOT NULL,
  confirmed_at  TIMESTAMP,
  CONSTRAINT pk_selection PRIMARY KEY (selection_id),
  CONSTRAINT fk_se_case   FOREIGN KEY (case_id)   REFERENCES research_case (case_id),
  CONSTRAINT fk_se_bundle FOREIGN KEY (bundle_id) REFERENCES research_bundle (bundle_id),
  CONSTRAINT chk_se_status CHECK (status IN ('draft','confirmed')),
  CONSTRAINT chk_se_confirmed CHECK ((status = 'draft' AND confirmed_at IS NULL) OR (status = 'confirmed' AND confirmed_at IS NOT NULL))
);

-- G2: 확정 전 v_gate_g2 0행 검사는 애플리케이션(다중 행 조건)
CREATE TABLE IF NOT EXISTS selection_item (
  selection_id  INTEGER NOT NULL,
  candidate_id  INTEGER NOT NULL,
  CONSTRAINT pk_selection_item PRIMARY KEY (selection_id, candidate_id),
  CONSTRAINT fk_si_sel  FOREIGN KEY (selection_id) REFERENCES selection (selection_id),
  CONSTRAINT fk_si_cand FOREIGN KEY (candidate_id) REFERENCES candidate (candidate_id)
);

CREATE TABLE IF NOT EXISTS concept_card (
  concept_id  INTEGER      NOT NULL,
  case_id     INTEGER      NOT NULL,
  title       VARCHAR(300) NOT NULL,
  CONSTRAINT pk_concept_card PRIMARY KEY (concept_id),
  CONSTRAINT fk_cc_case FOREIGN KEY (case_id) REFERENCES research_case (case_id)
);

CREATE TABLE IF NOT EXISTS concept_usage (
  concept_id    INTEGER NOT NULL,
  candidate_id  INTEGER NOT NULL,
  CONSTRAINT pk_concept_usage PRIMARY KEY (concept_id, candidate_id),
  CONSTRAINT fk_cu_concept FOREIGN KEY (concept_id)   REFERENCES concept_card (concept_id),
  CONSTRAINT fk_cu_cand    FOREIGN KEY (candidate_id) REFERENCES candidate (candidate_id)
);

CREATE TABLE IF NOT EXISTS concept_paragraph (
  concept_id         INTEGER       NOT NULL,
  seq                INTEGER       NOT NULL,
  body               VARCHAR(4000) NOT NULL,
  confidence_label   VARCHAR(20)   NOT NULL,
  evidence_event_id  INTEGER,
  CONSTRAINT pk_concept_paragraph PRIMARY KEY (concept_id, seq),
  CONSTRAINT fk_cp_concept FOREIGN KEY (concept_id)        REFERENCES concept_card (concept_id),
  CONSTRAINT fk_cp_event   FOREIGN KEY (evidence_event_id) REFERENCES research_event (event_id),
  CONSTRAINT chk_para_confidence CHECK (confidence_label IN ('verified','inferred','unverified')),
  -- BR-LRN-03: '확인' 표시 문단은 근거 사건을 가진다
  CONSTRAINT chk_para_verified_evidence CHECK (confidence_label <> 'verified' OR evidence_event_id IS NOT NULL)
);

-- BR-LRN-01: 개념 카드당 확인 문제 하나
CREATE TABLE IF NOT EXISTS quiz (
  quiz_id     INTEGER       NOT NULL,
  concept_id  INTEGER       NOT NULL,
  question    VARCHAR(1000) NOT NULL,
  choices     VARCHAR(2000) NOT NULL,
  answer_key  VARCHAR(100)  NOT NULL,
  CONSTRAINT pk_quiz PRIMARY KEY (quiz_id),
  CONSTRAINT uq_quiz_concept UNIQUE (concept_id),
  CONSTRAINT fk_qz_concept FOREIGN KEY (concept_id) REFERENCES concept_card (concept_id)
);

CREATE TABLE IF NOT EXISTS quiz_attempt (
  attempt_id    INTEGER      NOT NULL,
  quiz_id       INTEGER      NOT NULL,
  user_id       INTEGER      NOT NULL,
  chosen        VARCHAR(100) NOT NULL,
  attempted_at  TIMESTAMP    NOT NULL,
  CONSTRAINT pk_quiz_attempt PRIMARY KEY (attempt_id),
  CONSTRAINT fk_qa_quiz FOREIGN KEY (quiz_id) REFERENCES quiz (quiz_id),
  CONSTRAINT fk_qa_user FOREIGN KEY (user_id) REFERENCES app_user (user_id)
);

-- ---------------------------------------------------------------------
-- 영역 E — 셋업
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS env_card (
  env_card_id   INTEGER       NOT NULL,
  user_id       INTEGER       NOT NULL,
  language      VARCHAR(100)  NOT NULL,
  framework     VARCHAR(200),
  dependencies  VARCHAR(2000),
  updated_at    TIMESTAMP     NOT NULL,
  CONSTRAINT pk_env_card PRIMARY KEY (env_card_id),
  CONSTRAINT fk_ec_user FOREIGN KEY (user_id) REFERENCES app_user (user_id)
);

CREATE TABLE IF NOT EXISTS setup_version (
  setup_id       INTEGER       NOT NULL,
  case_id        INTEGER       NOT NULL,
  selection_id   INTEGER       NOT NULL,
  env_card_id    INTEGER       NOT NULL,
  version_no     INTEGER       NOT NULL,
  base_setup_id  INTEGER,
  status         VARCHAR(20)   NOT NULL,
  compose_ref    VARCHAR(500),
  blueprint_ref  VARCHAR(500),
  fixed_at       TIMESTAMP,
  CONSTRAINT pk_setup_version PRIMARY KEY (setup_id),
  -- BR-SET-05: 셋업 판 번호는 조사 건 안에서 유일
  CONSTRAINT uq_setup_version UNIQUE (case_id, version_no),
  CONSTRAINT fk_sv_case FOREIGN KEY (case_id)       REFERENCES research_case (case_id),
  CONSTRAINT fk_sv_sel  FOREIGN KEY (selection_id)  REFERENCES selection (selection_id),
  CONSTRAINT fk_sv_env  FOREIGN KEY (env_card_id)   REFERENCES env_card (env_card_id),
  CONSTRAINT fk_sv_base FOREIGN KEY (base_setup_id) REFERENCES setup_version (setup_id),
  CONSTRAINT chk_sv_status CHECK (status IN ('draft','fixed','superseded')),
  -- BR-SET-05 · UC5 사후조건: 고정된 판은 설계도·도커 컴포즈·고정 시각을 가진다
  CONSTRAINT chk_setup_fixed CHECK (status = 'draft'
                                    OR (compose_ref IS NOT NULL AND blueprint_ref IS NOT NULL AND fixed_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS setup_part (
  setup_id          INTEGER      NOT NULL,
  candidate_id      INTEGER      NOT NULL,
  grade             VARCHAR(20)  NOT NULL,
  included          BOOLEAN      NOT NULL,
  conflict_warning  VARCHAR(500),
  CONSTRAINT pk_setup_part PRIMARY KEY (setup_id, candidate_id),
  CONSTRAINT fk_part_setup FOREIGN KEY (setup_id)     REFERENCES setup_version (setup_id),
  CONSTRAINT fk_part_cand  FOREIGN KEY (candidate_id) REFERENCES candidate (candidate_id),
  CONSTRAINT chk_part_grade CHECK (grade IN ('required','recommended','optional'))
);

CREATE TABLE IF NOT EXISTS scan_result (
  scan_id       INTEGER      NOT NULL,
  setup_id      INTEGER      NOT NULL,
  candidate_id  INTEGER      NOT NULL,
  sbom_ref      VARCHAR(500),
  maint_score   NUMERIC(6,2),
  vuln_found    BOOLEAN      NOT NULL,
  passed        BOOLEAN      NOT NULL,
  fail_reason   VARCHAR(1000),
  scanned_at    TIMESTAMP    NOT NULL,
  CONSTRAINT pk_scan_result PRIMARY KEY (scan_id),
  -- BR-SET-01: 검사 결과는 부품에 붙는다
  CONSTRAINT fk_scan_part FOREIGN KEY (setup_id, candidate_id) REFERENCES setup_part (setup_id, candidate_id),
  -- BR-SET-02: 취약점이 있으면 통과일 수 없다
  CONSTRAINT chk_scan_vuln CHECK (vuln_found = FALSE OR passed = FALSE),
  CONSTRAINT chk_scan_fail_reason CHECK (passed = TRUE OR fail_reason IS NOT NULL),
  CONSTRAINT chk_scan_sbom CHECK (passed = FALSE OR sbom_ref IS NOT NULL)
);

-- G6 판정 지점: status
CREATE TABLE IF NOT EXISTS trial_run (
  trial_id           INTEGER     NOT NULL,
  setup_id           INTEGER     NOT NULL,
  status             VARCHAR(20) NOT NULL,
  requested_at       TIMESTAMP   NOT NULL,
  browser_opened_at  TIMESTAMP,
  stopped_at         TIMESTAMP,
  CONSTRAINT pk_trial_run PRIMARY KEY (trial_id),
  CONSTRAINT fk_tr_setup FOREIGN KEY (setup_id) REFERENCES setup_version (setup_id),
  CONSTRAINT chk_tr_status CHECK (status IN ('pending','running','blocked_resource','blocked_vuln','stopped')),
  CONSTRAINT chk_tr_running CHECK (status <> 'running' OR browser_opened_at IS NOT NULL),
  -- BR-SET-03: 내린 체험은 내린 시각을 가진다
  CONSTRAINT chk_trial_stopped CHECK (status <> 'stopped' OR stopped_at IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS update_proposal (
  proposal_id   INTEGER       NOT NULL,
  setup_id      INTEGER       NOT NULL,
  reason        VARCHAR(1000) NOT NULL,
  status        VARCHAR(20)   NOT NULL,
  new_setup_id  INTEGER,
  CONSTRAINT pk_update_proposal PRIMARY KEY (proposal_id),
  CONSTRAINT fk_up_setup FOREIGN KEY (setup_id)     REFERENCES setup_version (setup_id),
  CONSTRAINT fk_up_new   FOREIGN KEY (new_setup_id) REFERENCES setup_version (setup_id),
  CONSTRAINT chk_up_status CHECK (status IN ('open','accepted','dismissed')),
  -- BR-SET-05: 수락된 제안만 새 판을 가리킨다
  CONSTRAINT chk_proposal_accept CHECK ((status = 'accepted' AND new_setup_id IS NOT NULL)
                                        OR (status <> 'accepted' AND new_setup_id IS NULL))
);

CREATE TABLE IF NOT EXISTS proposal_change (
  proposal_id       INTEGER NOT NULL,
  slot_id           INTEGER NOT NULL,
  old_candidate_id  INTEGER,
  new_candidate_id  INTEGER,
  CONSTRAINT pk_proposal_change PRIMARY KEY (proposal_id, slot_id),
  CONSTRAINT fk_pc_prop FOREIGN KEY (proposal_id)      REFERENCES update_proposal (proposal_id),
  CONSTRAINT fk_pc_slot FOREIGN KEY (slot_id)          REFERENCES taxonomy_slot (slot_id),
  CONSTRAINT fk_pc_old  FOREIGN KEY (old_candidate_id) REFERENCES candidate (candidate_id),
  CONSTRAINT fk_pc_new  FOREIGN KEY (new_candidate_id) REFERENCES candidate (candidate_id),
  CONSTRAINT chk_pc_any CHECK (old_candidate_id IS NOT NULL OR new_candidate_id IS NOT NULL)
);

-- ---------------------------------------------------------------------
-- 영역 F — 운영(승인·조작)
-- ---------------------------------------------------------------------
-- G4: 대상은 엔진 판 또는 조사 건 중 정확히 하나(배타 아크)
CREATE TABLE IF NOT EXISTS approval_request (
  approval_id        INTEGER     NOT NULL,
  target_kind        VARCHAR(20) NOT NULL,
  engine_version_id  INTEGER,
  case_id            INTEGER,
  status             VARCHAR(20) NOT NULL,
  decided_by         INTEGER,
  requested_at       TIMESTAMP   NOT NULL,
  decided_at         TIMESTAMP,
  CONSTRAINT pk_approval_request PRIMARY KEY (approval_id),
  CONSTRAINT fk_ar_ev   FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT fk_ar_case FOREIGN KEY (case_id)           REFERENCES research_case (case_id),
  CONSTRAINT fk_ar_user FOREIGN KEY (decided_by)        REFERENCES app_user (user_id),
  CONSTRAINT chk_ar_status CHECK (status IN ('pending','approved','rejected')),
  -- BR-OPS-03
  CONSTRAINT chk_approval_target CHECK (
    (target_kind = 'engine_version' AND engine_version_id IS NOT NULL AND case_id IS NULL)
    OR (target_kind = 'research_case' AND case_id IS NOT NULL AND engine_version_id IS NULL)),
  CONSTRAINT chk_approval_decided CHECK (
    (status = 'pending' AND decided_by IS NULL AND decided_at IS NULL)
    OR (status <> 'pending' AND decided_by IS NOT NULL AND decided_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS ops_action (
  action_id          INTEGER       NOT NULL,
  engine_version_id  INTEGER       NOT NULL,
  action_kind        VARCHAR(20)   NOT NULL,
  actor_user_id      INTEGER,
  reason             VARCHAR(1000),
  acted_at           TIMESTAMP     NOT NULL,
  CONSTRAINT pk_ops_action PRIMARY KEY (action_id),
  CONSTRAINT fk_oa_ev   FOREIGN KEY (engine_version_id) REFERENCES engine_version (engine_version_id),
  CONSTRAINT fk_oa_user FOREIGN KEY (actor_user_id)     REFERENCES app_user (user_id),
  CONSTRAINT chk_oa_kind CHECK (action_kind IN ('stop','manual_rollback','auto_rollback','remeasure','promote')),
  -- BR-OPS-04: 자동 되돌림은 행위자 없음, 운영자 조작은 행위자 필수
  CONSTRAINT chk_ops_actor CHECK (
    (action_kind IN ('auto_rollback','promote'))
    OR (action_kind IN ('stop','manual_rollback','remeasure') AND actor_user_id IS NOT NULL)),
  CONSTRAINT chk_oa_auto CHECK (action_kind <> 'auto_rollback' OR actor_user_id IS NULL)
);

-- ---------------------------------------------------------------------
-- 영역 G — 게이트 추적
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gate_def (
  gate_id          VARCHAR(3)   NOT NULL,
  gate_name        VARCHAR(100) NOT NULL,
  block_message    VARCHAR(300) NOT NULL,
  release_subject  VARCHAR(20)  NOT NULL,
  CONSTRAINT pk_gate_def PRIMARY KEY (gate_id),
  CONSTRAINT chk_gd_id CHECK (gate_id IN ('G1','G2','G3','G4','G5','G6','G7','G8','G9')),
  CONSTRAINT chk_gd_subject CHECK (release_subject IN ('self','other','system','mixed'))
);

-- 다형 참조(target_table, target_id) — FK 불가, 설계서 §15-3 Q2 로 주기 점검
CREATE TABLE IF NOT EXISTS gate_event (
  gate_event_id  INTEGER       NOT NULL,
  gate_id        VARCHAR(3)    NOT NULL,
  case_id        INTEGER,
  target_table   VARCHAR(30)   NOT NULL,
  target_id      INTEGER       NOT NULL,
  status         VARCHAR(20)   NOT NULL,
  reason         VARCHAR(1000) NOT NULL,
  requested_by   INTEGER,
  released_by    INTEGER,
  release_kind   VARCHAR(20),
  occurred_at    TIMESTAMP     NOT NULL,
  released_at    TIMESTAMP,
  CONSTRAINT pk_gate_event PRIMARY KEY (gate_event_id),
  CONSTRAINT fk_ge_gate FOREIGN KEY (gate_id)      REFERENCES gate_def (gate_id),
  CONSTRAINT fk_ge_case FOREIGN KEY (case_id)      REFERENCES research_case (case_id),
  CONSTRAINT fk_ge_req  FOREIGN KEY (requested_by) REFERENCES app_user (user_id),
  CONSTRAINT fk_ge_rel  FOREIGN KEY (released_by)  REFERENCES app_user (user_id),
  CONSTRAINT chk_ge_target CHECK (target_table IN ('scope_plan','candidate','selection_item','research_event',
                                                   'setup_part','trial_run','shelf_access_request',
                                                   'engine_version','approval_request')),
  CONSTRAINT chk_ge_status CHECK (status IN ('blocked','release_requested','released')),
  CONSTRAINT chk_ge_kind CHECK (release_kind IS NULL OR release_kind IN ('self','other','system')),
  CONSTRAINT chk_ge_requested CHECK (status <> 'release_requested' OR requested_by IS NOT NULL),
  CONSTRAINT chk_ge_released CHECK (status <> 'released' OR (release_kind IS NOT NULL AND released_at IS NOT NULL)),
  -- SD_02 U6: 타인 해제는 해제자 기록 필수
  CONSTRAINT chk_ge_other CHECK (release_kind IS NULL OR release_kind <> 'other' OR released_by IS NOT NULL)
);

-- ② gate_def 적재 (멱등) — 문구는 SD_02 §11 과 동일 문자열
INSERT INTO gate_def (gate_id, gate_name, block_message, release_subject)
SELECT 'G1','범위안 확정','범위안을 확인해야 조사를 시작합니다','mixed' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_def WHERE gate_id = 'G1');
INSERT INTO gate_def (gate_id, gate_name, block_message, release_subject)
SELECT 'G2','확인 페이지','근거 없는 항목이 선택에 섞여 있습니다','self' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_def WHERE gate_id = 'G2');
INSERT INTO gate_def (gate_id, gate_name, block_message, release_subject)
SELECT 'G3','수집 준수','수집하지 않음 - robots 또는 요청 속도','other' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_def WHERE gate_id = 'G3');
INSERT INTO gate_def (gate_id, gate_name, block_message, release_subject)
SELECT 'G4','되돌릴 수 없는 일 승인','되돌릴 수 없는 일은 운영자 승인 뒤에만 진행합니다','other' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_def WHERE gate_id = 'G4');
INSERT INTO gate_def (gate_id, gate_name, block_message, release_subject)
SELECT 'G5','띄워 보기 검사','띄워 보기 검사를 통과하지 못한 부품은 배포할 수 없습니다','self' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_def WHERE gate_id = 'G5');
INSERT INTO gate_def (gate_id, gate_name, block_message, release_subject)
SELECT 'G6','체험 실행','지금은 체험 실행을 띄울 수 없습니다 - 자원 부족 또는 취약점','self' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_def WHERE gate_id = 'G6');
INSERT INTO gate_def (gate_id, gate_name, block_message, release_subject)
SELECT 'G7','서가 열람','볼 권한이 없거나 보관 기간이 지난 서가가 있습니다','other' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_def WHERE gate_id = 'G7');
INSERT INTO gate_def (gate_id, gate_name, block_message, release_subject)
SELECT 'G8','관문 측정','재지 못한 관문이 있어 승격을 보류합니다','mixed' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_def WHERE gate_id = 'G8');
INSERT INTO gate_def (gate_id, gate_name, block_message, release_subject)
SELECT 'G9','관문 통과와 배포','관문 불통과 또는 배포 후 문제로 이전 판으로 되돌렸습니다','mixed' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM gate_def WHERE gate_id = 'G9');

-- ---------------------------------------------------------------------
-- ③ 뷰 — 유도 속성과 게이트 판정의 단일 지점
--    의존 뷰부터 DROP 한 뒤 기초 뷰부터 CREATE (멱등)
-- ---------------------------------------------------------------------
DROP VIEW IF EXISTS v_org_overlay;
DROP VIEW IF EXISTS v_gate_g7;
DROP VIEW IF EXISTS v_shelf_visibility;
DROP VIEW IF EXISTS v_candidate_state;
DROP VIEW IF EXISTS v_unseen_place;
DROP VIEW IF EXISTS v_prisma_counts;
DROP VIEW IF EXISTS v_case_usage;
DROP VIEW IF EXISTS v_scope_diff;
DROP VIEW IF EXISTS v_quiz_result;
DROP VIEW IF EXISTS v_gate_g1;
DROP VIEW IF EXISTS v_gate_g2;
DROP VIEW IF EXISTS v_gate_g5;
DROP VIEW IF EXISTS v_gate_g8;
DROP VIEW IF EXISTS v_user_masked;

-- 고름/탈락 · 확신 배지 · 근거 칩 · 엇갈림·낮은 쪽 (BR-EVD-03·04·05, G2 표시)
CREATE VIEW v_candidate_state AS
SELECT c.candidate_id, c.case_id, c.slot_id, c.cand_name, c.origin, c.generality, c.first_scope_id,
  (SELECT MAX(e.event_kind) FROM research_event e
    WHERE e.candidate_id = c.candidate_id AND e.event_kind IN ('select','not_select')
      AND e.occurred_at = (SELECT MAX(e2.occurred_at) FROM research_event e2
                            WHERE e2.candidate_id = c.candidate_id
                              AND e2.event_kind IN ('select','not_select'))) AS decision,
  CASE WHEN EXISTS (SELECT 1 FROM source_path p WHERE p.candidate_id = c.candidate_id) THEN 'verified'
       WHEN c.origin = 'model_memory' THEN 'model_memory'
       WHEN EXISTS (SELECT 1 FROM judgement j WHERE j.candidate_id = c.candidate_id) THEN 'inferred'
       ELSE 'unverified' END AS confidence_badge,
  CASE WHEN EXISTS (SELECT 1 FROM source_path p WHERE p.candidate_id = c.candidate_id) THEN 'linked'
       WHEN EXISTS (SELECT 1 FROM research_event b WHERE b.candidate_id = c.candidate_id
                     AND b.event_kind IN ('blocked_robots','blocked_rate')) THEN 'unseen'
       ELSE 'broken' END AS chip_state,
  CASE WHEN (SELECT COUNT(DISTINCT j.label) FROM judgement j WHERE j.candidate_id = c.candidate_id) > 1
       THEN TRUE ELSE FALSE END AS disagree,
  (SELECT MIN(j.confidence) FROM judgement j WHERE j.candidate_id = c.candidate_id) AS min_confidence
FROM candidate c;

-- G3 판정 지점: 못 본 곳과 이유
CREATE VIEW v_unseen_place AS
SELECT e.event_id, e.case_id, e.scope_id, e.site, e.event_kind AS block_kind, e.reason, e.occurred_at
FROM research_event e
WHERE e.event_kind IN ('blocked_robots','blocked_rate');

-- 순서도(PRISMA식) 수와 모은 수
CREATE VIEW v_prisma_counts AS
SELECT e.case_id,
  COUNT(DISTINCT CASE WHEN e.event_kind = 'collect'    THEN e.candidate_id END) AS collected,
  COUNT(DISTINCT CASE WHEN e.event_kind = 'discard'    THEN e.candidate_id END) AS discarded,
  COUNT(DISTINCT CASE WHEN e.event_kind = 'not_select' THEN e.candidate_id END) AS not_selected,
  COUNT(DISTINCT CASE WHEN e.event_kind = 'select'     THEN e.candidate_id END) AS selected,
  COUNT(DISTINCT CASE WHEN e.event_kind = 'reopen'     THEN e.candidate_id END) AS reopened
FROM research_event e
GROUP BY e.case_id;

-- BR-AGT-03: 쓴 양
CREATE VIEW v_case_usage AS
SELECT e.case_id,
  SUM(CASE WHEN e.event_kind = 'search' THEN 1 ELSE 0 END) AS search_count,
  SUM(CASE WHEN e.event_kind = 'open'   THEN 1 ELSE 0 END) AS opened_pages,
  COALESCE(SUM(e.tokens_used), 0) AS tokens_used
FROM research_event e
GROUP BY e.case_id;

-- BR-SCH-08: 범위안 차이 (keep · add · remove)
CREATE VIEW v_scope_diff AS
SELECT s.scope_id, ss.slot_id,
  CASE WHEN bs.slot_id IS NULL THEN 'add' ELSE 'keep' END AS diff_kind
FROM scope_plan s
JOIN scope_slot ss ON ss.scope_id = s.scope_id AND ss.included = TRUE
LEFT JOIN scope_slot bs ON bs.scope_id = s.base_scope_id AND bs.slot_id = ss.slot_id AND bs.included = TRUE
UNION ALL
SELECT s.scope_id, bs.slot_id, 'remove' AS diff_kind
FROM scope_plan s
JOIN scope_slot bs ON bs.scope_id = s.base_scope_id AND bs.included = TRUE
WHERE NOT EXISTS (SELECT 1 FROM scope_slot ss
                   WHERE ss.scope_id = s.scope_id AND ss.slot_id = bs.slot_id AND ss.included = TRUE);

-- UC4: 정오
CREATE VIEW v_quiz_result AS
SELECT a.attempt_id, a.quiz_id, a.user_id, a.attempted_at,
  CASE WHEN a.chosen = q.answer_key THEN TRUE ELSE FALSE END AS is_correct
FROM quiz_attempt a JOIN quiz q ON q.quiz_id = a.quiz_id;

-- G7 판정 지점: 서가 열람 가능 여부 (권한 축만. 보관 기간 만료는 값 확정 후 추가 — 설계서 §18 W3)
CREATE VIEW v_shelf_visibility AS
SELECT v.org_id, v.user_id AS viewer_id, o.user_id AS owner_id,
  CASE WHEN v.user_id = o.user_id THEN TRUE
       WHEN p.viewer_scope = 'org' THEN TRUE
       WHEN EXISTS (SELECT 1 FROM shelf_access_request r
                     WHERE r.org_id = v.org_id AND r.requester_id = v.user_id
                       AND r.owner_id = o.user_id AND r.status = 'granted') THEN TRUE
       ELSE FALSE END AS visible
FROM org_member v
JOIN org_member o ON o.org_id = v.org_id
LEFT JOIN org_policy p ON p.org_id = v.org_id AND p.target_kind = 'shelf';

CREATE VIEW v_gate_g7 AS
SELECT org_id, viewer_id, owner_id FROM v_shelf_visibility WHERE visible = FALSE;

-- S6-M 겹친 지도: 가려진 서가는 수를 내보내지 않는다(NULL)
CREATE VIEW v_org_overlay AS
SELECT sv.org_id, sv.viewer_id, sv.owner_id, c.slot_id, sv.visible,
  CASE WHEN sv.visible = TRUE
       THEN COUNT(DISTINCT CASE WHEN cs.decision = 'select' THEN c.candidate_id END)
       ELSE NULL END AS chosen_count
FROM v_shelf_visibility sv
JOIN research_case rc ON rc.org_id = sv.org_id AND rc.owner_user_id = sv.owner_id
JOIN candidate c ON c.case_id = rc.case_id
JOIN v_candidate_state cs ON cs.candidate_id = c.candidate_id
GROUP BY sv.org_id, sv.viewer_id, sv.owner_id, c.slot_id, sv.visible;

-- G1 판정 지점: 조사 건의 현행(최신) 범위안이 고정되었는가
CREATE VIEW v_gate_g1 AS
SELECT rc.case_id, s.scope_id, s.version_no, s.status, s.approved_by_kind,
  CASE WHEN s.status = 'fixed' THEN TRUE ELSE FALSE END AS is_open
FROM research_case rc
JOIN scope_plan s ON s.case_id = rc.case_id
WHERE s.version_no = (SELECT MAX(s2.version_no) FROM scope_plan s2 WHERE s2.case_id = rc.case_id);

-- G2 판정 지점: 출처 경로 없는 선택 항목 (0행이어야 확정 가능)
CREATE VIEW v_gate_g2 AS
SELECT si.selection_id, si.candidate_id
FROM selection_item si
WHERE NOT EXISTS (SELECT 1 FROM source_path p WHERE p.candidate_id = si.candidate_id);

-- G5 판정 지점: 포함 부품 중 최신 검사가 통과가 아닌 것 (검사 전 포함)
CREATE VIEW v_gate_g5 AS
SELECT sp.setup_id, sp.candidate_id,
  CASE WHEN EXISTS (SELECT 1 FROM scan_result s0
                     WHERE s0.setup_id = sp.setup_id AND s0.candidate_id = sp.candidate_id)
       THEN 'failed' ELSE 'not_scanned' END AS scan_state
FROM setup_part sp
WHERE sp.included = TRUE
  AND NOT EXISTS (
    SELECT 1 FROM scan_result sr
     WHERE sr.setup_id = sp.setup_id AND sr.candidate_id = sp.candidate_id AND sr.passed = TRUE
       AND sr.scanned_at = (SELECT MAX(s2.scanned_at) FROM scan_result s2
                             WHERE s2.setup_id = sp.setup_id AND s2.candidate_id = sp.candidate_id));

-- G8 판정 지점: 재지 못한 관문이 있는 판
CREATE VIEW v_gate_g8 AS
SELECT sc.engine_version_id
FROM scorecard sc
WHERE sc.general_acc IS NULL OR sc.domain_acc IS NULL OR sc.process_scores IS NULL
   OR sc.usage_cost IS NULL OR sc.domains_measured < sc.domains_total OR sc.baseline_compared = FALSE;

-- 개인정보: 조직 화면은 이 뷰만 읽는다 ('||' — MariaDB 는 PIPES_AS_CONCAT 필요)
CREATE VIEW v_user_masked AS
SELECT u.user_id, SUBSTRING(u.display_name, 1, 1) || '**' AS masked_name
FROM app_user u;

-- ---------------------------------------------------------------------
-- ④ 인덱스 (IF NOT EXISTS — 표준 아님, 멱등 목적)
-- ---------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_event_case_kind     ON research_event (case_id, event_kind);
CREATE INDEX IF NOT EXISTS ix_event_candidate     ON research_event (candidate_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_candidate_case_slot ON candidate (case_id, slot_id);
CREATE INDEX IF NOT EXISTS ix_judgement_candidate ON judgement (candidate_id);
CREATE INDEX IF NOT EXISTS ix_scan_part           ON scan_result (setup_id, candidate_id, scanned_at);
CREATE INDEX IF NOT EXISTS ix_gate_event_target   ON gate_event (gate_id, target_table, target_id);
CREATE INDEX IF NOT EXISTS ix_case_owner          ON research_case (owner_user_id, status);

-- ---------------------------------------------------------------------
-- ⑤ 실행 검증 절차 — 미수행(작성 환경에서 DBMS 실행 불가). 대상 DBMS 에서 아래 순서로 수행한다.
--   1) 이 파일 전체 실행 → 오류 0건 확인                       (무오류)
--   2) 같은 파일을 한 번 더 실행 → 오류 0건, gate_def 9행 유지  (멱등)
--   3) 아래 준비 데이터를 넣은 뒤 각 위반 문장을 하나씩 실행 → 모두 거부되어야 한다 (위반 거부)
-- ---------------------------------------------------------------------
-- [준비]
-- INSERT INTO app_user VALUES (1,'김사용','user',CURRENT_TIMESTAMP);
-- INSERT INTO app_user VALUES (2,'박운영','operator',CURRENT_TIMESTAMP);
-- INSERT INTO engine_version VALUES (1,'engine','v7','promoted',FALSE,NULL,CURRENT_TIMESTAMP);
-- INSERT INTO research_case VALUES (1,'web',1,NULL,NULL,'구상','scope_pending',FALSE,1,CURRENT_TIMESTAMP);
-- INSERT INTO taxonomy_slot VALUES (1,'데이터와 사전학습 모델',NULL);
-- INSERT INTO scope_plan VALUES (1,1,1,NULL,'fixed','새 후보가 더 나오지 않을 때',NULL,'inferred','user',NULL,CURRENT_TIMESTAMP);
-- INSERT INTO candidate VALUES (1,1,1,1,'도구 A','search','general','tool-a',CURRENT_TIMESTAMP);
-- INSERT INTO concept_card VALUES (1,1,'개념');
-- INSERT INTO quiz VALUES (1,1,'문제','가|나|다','나');
-- INSERT INTO env_card VALUES (1,1,'Python',NULL,NULL,CURRENT_TIMESTAMP);
-- INSERT INTO research_bundle VALUES (1,1,1,1,1,10,3,2,NULL,NULL,NULL,CURRENT_TIMESTAMP);
-- INSERT INTO selection VALUES (1,1,1,'draft',NULL);
-- INSERT INTO setup_version VALUES (1,1,1,1,1,NULL,'draft',NULL,NULL,NULL);
-- INSERT INTO setup_part VALUES (1,1,'required',TRUE,NULL);
-- INSERT INTO champion VALUES ('engine',1,CURRENT_TIMESTAMP);
--
-- [위반 시도 — 기대: 전부 거부]
-- V01 chk_scope_fixed        : INSERT INTO scope_plan VALUES (2,1,2,1,'fixed','기준',NULL,'inferred',NULL,NULL,NULL);
-- V02 chk_scope_skip_reason  : INSERT INTO scope_plan VALUES (3,1,3,1,'fixed','기준',NULL,'inferred','system_skip',NULL,CURRENT_TIMESTAMP);
-- V03 chk_sp_base            : INSERT INTO scope_plan VALUES (4,1,4,NULL,'draft','기준',NULL,'inferred',NULL,NULL,NULL);
-- V04 uq_scope_version       : INSERT INTO scope_plan VALUES (5,1,1,NULL,'draft','기준',NULL,'inferred',NULL,NULL,NULL);
-- V05 chk_event_reason       : INSERT INTO research_event VALUES (1,1,1,1,'select',NULL,NULL,NULL,NULL,NULL,NULL,NULL,CURRENT_TIMESTAMP);
-- V06 chk_event_blocked_site : INSERT INTO research_event VALUES (2,1,1,NULL,'blocked_robots',NULL,NULL,NULL,NULL,NULL,'robots',NULL,CURRENT_TIMESTAMP);
-- V07 chk_bundle_counts      : INSERT INTO research_bundle VALUES (2,1,2,1,1,5,9,0,NULL,NULL,NULL,CURRENT_TIMESTAMP);
-- V08 chk_para_verified_evidence : INSERT INTO concept_paragraph VALUES (1,1,'문단','verified',NULL);
-- V09 uq_quiz_concept        : INSERT INTO quiz VALUES (2,1,'둘째 문제','가|나','가');
-- V10 chk_scan_vuln          : INSERT INTO scan_result VALUES (1,1,1,'sbom-1',NULL,TRUE,TRUE,NULL,CURRENT_TIMESTAMP);
-- V11 chk_setup_fixed        : UPDATE setup_version SET status = 'fixed' WHERE setup_id = 1;
-- V12 chk_proposal_accept    : INSERT INTO update_proposal VALUES (1,1,'더 나은 근거','accepted',NULL);
-- V13 chk_approval_target    : INSERT INTO approval_request VALUES (1,'engine_version',NULL,NULL,'pending',NULL,CURRENT_TIMESTAMP,NULL);
-- V14 chk_ops_actor          : INSERT INTO ops_action VALUES (1,1,'manual_rollback',NULL,'직접 되돌림',CURRENT_TIMESTAMP);
-- V15 chk_case_channel       : INSERT INTO research_case VALUES (2,'agent',NULL,NULL,NULL,'구상','scope_pending',FALSE,1,CURRENT_TIMESTAMP);
-- V16 pk_champion            : INSERT INTO champion VALUES ('engine',1,CURRENT_TIMESTAMP);
-- V17 chk_sar_decided        : (org·member 준비 후) INSERT INTO shelf_access_request VALUES (1,1,1,2,'granted',NULL,CURRENT_TIMESTAMP,NULL);
-- V18 chk_ge_released        : INSERT INTO gate_event VALUES (1,'G2',1,'selection_item',1,'released','사유',NULL,NULL,'self',CURRENT_TIMESTAMP,NULL);
-- V19 chk_hi_skip_reason     : INSERT INTO human_intervention VALUES (1,1,'scope_skip',NULL,NULL,NULL,CURRENT_TIMESTAMP);
-- V20 chk_trial_stopped      : INSERT INTO trial_run VALUES (1,1,'stopped',CURRENT_TIMESTAMP,NULL,NULL);
--
-- [게이트 뷰 동작 확인 — 기대 결과]
-- INSERT INTO selection_item VALUES (1,1);  →  SELECT * FROM v_gate_g2;  -- 1행(경로 없음) = G2 차단
-- SELECT * FROM v_gate_g5;                  -- (1,1,'not_scanned') = G5 차단
-- SELECT is_open FROM v_gate_g1 WHERE case_id = 1;  -- TRUE
-- =====================================================================