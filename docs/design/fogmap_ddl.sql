-- 안개지도 데이터베이스 DDL 초안 (SD_03_데이터베이스설계서_안개지도.md 15절)
-- 이슈 #47 · 2026-12-16 · 사람 확인 전
--
-- 저장 형식(파일, DB 종류)은 정하지 않음(설계 개정 초안 4-5). 지금 조사 기록은 JSON Lines 파일(fogmap/record.py).
-- 이 DDL은 관계형으로 옮길 때의 논리 모델을 표준 SQL로 적은 것.
-- 실행 검증은 SQLite 3로 함(이 PC에 있는 것). 실제 쓸 DBMS는 정하지 않음.
--
-- 표준 SQL이 아닌 곳(이유)
--   1. CREATE TABLE/VIEW/INDEX/TRIGGER ... IF NOT EXISTS : 재실행 가능(멱등)하게 하려고. 표준에는 없음
--   2. CREATE TRIGGER ... BEGIN SELECT RAISE(ABORT, ...) END : SQLite 문법. 여러 행·여러 표를 보는 규칙은
--      CHECK로 못 써서 트리거로 씀. 다른 DBMS로 옮기면 그 DBMS의 트리거 문법으로 다시 씀
--   3. BOOLEAN은 SQLite에서 0/1 정수로 저장됨. CHECK로 0/1만 받게 함
--   4. 외래키 검사는 SQLite에서 PRAGMA foreign_keys = ON 이 켜져 있어야 함(연결마다)
--   5. VARCHAR(n) 길이는 SQLite가 강제하지 않음(넘쳐도 들어감). 길이는 옮길 DBMS를 위한 값이고, 이 PC 시험으로는 확인 못 함
--
-- 생성 순서: 외래키 의존 위상 순서(참조되는 표가 먼저)
--   D 공용 지식(common_cell, domain_pack, domain_pack_version, release_version, champion, test_task, test_result, gate_result)
--   → A 프로젝트(project, project_question) → B 조사 한 번(research_run)
--   → A 범위안(scope_plan, scope_plan_list — 판 줄기가 조사 단위라 research_run 뒤, 이슈 #63)
--   → B 사건(run_event, run_event_value, rank_score)
--   → C 환경 묶음(bundle, bundle_component, bundle_change, bundle_check, deployment)
--   → E 게이트(gate_event) → 뷰 → 트리거 → 인덱스

PRAGMA foreign_keys = ON;

-- ===== D 공용 지식 =====

-- 공통 칸 10개(첫째 겹, 결정 007·016). 초안이라 판을 둠
CREATE TABLE IF NOT EXISTS common_cell (
  cell_code     VARCHAR(4)   NOT NULL PRIMARY KEY,       -- C1 ~ C10
  name          VARCHAR(100) NOT NULL,
  cell_version  INTEGER      NOT NULL DEFAULT 1,
  CONSTRAINT chk_cell_code CHECK (cell_code IN ('C1','C2','C3','C4','C5','C6','C7','C8','C9','C10'))
);

CREATE TABLE IF NOT EXISTS domain_pack (
  domain_pack_id  INTEGER      NOT NULL PRIMARY KEY,
  name            VARCHAR(100) NOT NULL UNIQUE,          -- 우주, 생명과학, 무역
  enabled         INTEGER      NOT NULL DEFAULT 1,
  CONSTRAINT chk_pack_enabled CHECK (enabled IN (0, 1))  -- 끄면 숨기고 자료는 남김(초안 2-7 3)
);

-- 분야 부품의 판(H8). A1~A13 내용은 부품 파일에 두고 여기에는 판·출처만 [가정]
CREATE TABLE IF NOT EXISTS domain_pack_version (
  pack_version_id  INTEGER      NOT NULL PRIMARY KEY,
  domain_pack_id   INTEGER      NOT NULL REFERENCES domain_pack(domain_pack_id),
  version          VARCHAR(20)  NOT NULL,
  changed_at       VARCHAR(25)  NOT NULL,                 -- A13 바뀐 날
  author           VARCHAR(100) NOT NULL,                 -- A13 작성자
  license          VARCHAR(100),                          -- A13 라이선스. 모르면 비움
  content_ref      VARCHAR(300) NOT NULL,                 -- 부품 파일 위치
  CONSTRAINT uq_pack_version UNIQUE (domain_pack_id, version)
);

-- 판(조사 방식 판, 판정 모델 판). P3
CREATE TABLE IF NOT EXISTS release_version (
  release_id   INTEGER      NOT NULL PRIMARY KEY,
  kind         VARCHAR(10)  NOT NULL,
  version      VARCHAR(40)  NOT NULL,
  created_at   VARCHAR(25)  NOT NULL,
  CONSTRAINT chk_release_kind CHECK (kind IN ('method', 'ranker')),
  CONSTRAINT uq_release UNIQUE (kind, version)
);

-- champion 이름표(H7). 종류마다 한 줄 → champion은 종류마다 하나(BR-GATE-04)
CREATE TABLE IF NOT EXISTS champion (
  kind        VARCHAR(10) NOT NULL PRIMARY KEY,
  release_id  INTEGER     NOT NULL REFERENCES release_version(release_id),
  moved_at    VARCHAR(25) NOT NULL,
  CONSTRAINT chk_champion_kind CHECK (kind IN ('method', 'ranker'))
);

-- 시험 과제. 정답 항목은 여기 두지 않음(조사하는 쪽이 못 보는 곳, BR-GATE-03 → SD_03 16절 #7)
CREATE TABLE IF NOT EXISTS test_task (
  task_id      INTEGER      NOT NULL PRIMARY KEY,
  domain_name  VARCHAR(100) NOT NULL,
  purpose      VARCHAR(500) NOT NULL,
  task_source  VARCHAR(300) NOT NULL
);

-- CT 2층 시험 결과(UC19 INC19a). 돌림마다 한 줄
CREATE TABLE IF NOT EXISTS test_result (
  release_id     INTEGER     NOT NULL REFERENCES release_version(release_id),
  task_id        INTEGER     NOT NULL REFERENCES test_task(task_id),
  run_no         INTEGER     NOT NULL,
  completed      INTEGER     NOT NULL,                    -- 0이면 시험 미완료(G10)
  score          DECIMAL(6,4),                            -- 지표 이름·식은 정하지 않음. 미완료면 비움
  cost           DECIMAL(10,4),
  interventions  INTEGER,                                 -- 다시 지시한 횟수(관문 4 재료)
  leak_suspect   INTEGER     NOT NULL DEFAULT 0,          -- UC19 E4
  ran_at         VARCHAR(25) NOT NULL,
  PRIMARY KEY (release_id, task_id, run_no),
  CONSTRAINT chk_tr_completed CHECK (completed IN (0, 1)),
  CONSTRAINT chk_tr_leak CHECK (leak_suspect IN (0, 1)),
  -- G10: 끝나지 않은 시험에는 점수를 두지 않음
  CONSTRAINT chk_tr_incomplete_no_score CHECK (completed = 1 OR score IS NULL)
);

-- 관문 판정(UC19 INC19b). 판마다 한 줄
CREATE TABLE IF NOT EXISTS gate_result (
  release_id    INTEGER     NOT NULL PRIMARY KEY REFERENCES release_version(release_id),
  result        VARCHAR(12) NOT NULL,
  failed_gate   INTEGER,                                  -- 1~4
  reason        VARCHAR(500),
  decided_at    VARCHAR(25) NOT NULL,
  CONSTRAINT chk_gr_result CHECK (result IN ('pass', 'reject', 'incomplete')),
  CONSTRAINT chk_gr_gate CHECK (failed_gate IS NULL OR failed_gate BETWEEN 1 AND 4),
  -- BR-GATE-02: 탈락한 판과 이유를 남긴다
  CONSTRAINT chk_gr_reject_reason CHECK (result <> 'reject' OR (failed_gate IS NOT NULL AND reason IS NOT NULL)),
  CONSTRAINT chk_gr_pass_no_gate CHECK (result <> 'pass' OR failed_gate IS NULL)
);

-- ===== A 프로젝트·범위안 =====

CREATE TABLE IF NOT EXISTS project (
  project_id          INTEGER      NOT NULL PRIMARY KEY,
  purpose             VARCHAR(500) NOT NULL,              -- 목적 한 줄(H1)
  pack_version_id     INTEGER      REFERENCES domain_pack_version(pack_version_id),  -- 맞는 부품 없으면 비움(UC01 E2)
  pack_auto_picked    INTEGER      NOT NULL DEFAULT 0,    -- UC01 A3 [가정]
  created_at          VARCHAR(25)  NOT NULL,
  CONSTRAINT chk_purpose_len CHECK (purpose <> ''),  -- 비었으면 받지 않음(G1, 짧음 기준은 정하지 않음)
  CONSTRAINT chk_auto_picked CHECK (pack_auto_picked IN (0, 1))
);

CREATE TABLE IF NOT EXISTS project_question (
  question_id   INTEGER      NOT NULL PRIMARY KEY,
  project_id    INTEGER      NOT NULL REFERENCES project(project_id),
  question      VARCHAR(500) NOT NULL,
  answer        VARCHAR(500),                             -- 답이 없으면 비움(사람이 없을 때)
  asked_at      VARCHAR(25)  NOT NULL,
  answered_at   VARCHAR(25),
  CONSTRAINT chk_answer_time CHECK ((answer IS NULL) = (answered_at IS NULL))
);

-- ===== B 조사 기록(조사 한 번) =====

-- 조사 한 번(run). 지금은 기록 파일 하나 = run 하나
CREATE TABLE IF NOT EXISTS research_run (
  run_id             VARCHAR(100) NOT NULL PRIMARY KEY,
  project_id         INTEGER      NOT NULL REFERENCES project(project_id),
  cell_code          VARCHAR(4)   NOT NULL REFERENCES common_cell(cell_code),
  method_release_id  INTEGER      REFERENCES release_version(release_id),   -- 돌린 조사 방식 판. 첫 판 전에는 비움
  run_by             VARCHAR(100),                        -- 조사를 맡긴 이 = 조사를 시작한 범위안(판 1)을 적은 이(이슈 #63).
                                                          --   겹쳐 보기에서 이 값과 사건의 by_who 중 무엇으로 셀지는 정하지 않음
  started_at         VARCHAR(25)  NOT NULL,
  ended_at           VARCHAR(25)
);

-- ===== A 범위안 =====

-- 범위안(H2). 조사마다 판을 쌓음. 바꾸면 새 판(BR-REC-01).
--   판 줄기는 조사 단위(이슈 #63, PR #61 안 맞는 곳 2번): 같은 칸을 두 사람이 조사하면 범위안도 조사마다 따로
--   (결정 019 겹쳐 보기에서 기록을 합치지 않음). 프로젝트·칸은 그 조사(research_run)의 것
CREATE TABLE IF NOT EXISTS scope_plan (
  scope_plan_id   INTEGER      NOT NULL PRIMARY KEY,
  run_id          VARCHAR(100) NOT NULL REFERENCES research_run(run_id),
  version_no      INTEGER      NOT NULL,
  purpose         VARCHAR(500) NOT NULL,                  -- 이 범위안의 목적(기록 plan.purpose, 필수). project.purpose와 따로(이슈 #63, 안 맞는 곳 4번)
  stop_rule       VARCHAR(500) NOT NULL,
  useful_rule     VARCHAR(500),
  scope_stage     INTEGER      NOT NULL DEFAULT 1,
  written_at      VARCHAR(25)  NOT NULL,                  -- 먼저 적은 시각
  written_by      VARCHAR(100) NOT NULL,                  -- rule:/ai:/human:
  change_reason   VARCHAR(500),
  not_reproduced  VARCHAR(1000),                          -- 다시 세지 못한 숫자 글(기록 plan.not_reproduced, 없어도 됨. 안 맞는 곳 5번)
  status          VARCHAR(10)  NOT NULL DEFAULT 'draft',
  status_reason   VARCHAR(500),
  CONSTRAINT uq_scope_version UNIQUE (run_id, version_no),
  CONSTRAINT chk_scope_version CHECK (version_no >= 1),
  CONSTRAINT chk_scope_stage CHECK (scope_stage >= 1),
  CONSTRAINT chk_scope_purpose CHECK (purpose <> ''),
  CONSTRAINT chk_scope_status CHECK (status IN ('draft', 'confirmed', 'skipped', 'replaced')),
  CONSTRAINT chk_scope_by CHECK (written_by LIKE 'rule:%' OR written_by LIKE 'ai:%' OR written_by LIKE 'human:%'),
  -- BR-REC-02 / G3: 두 번째 판부터는 바꾼 이유가 있어야 한다
  CONSTRAINT chk_scope_change_reason CHECK (version_no = 1 OR change_reason IS NOT NULL),
  -- BR-SCP-04 / G4: 사람 확인을 건너뛰면 이유를 남긴다
  CONSTRAINT chk_scope_skip_reason CHECK (status <> 'skipped' OR status_reason IS NOT NULL)
);

-- 범위안의 목록 칸(볼 곳, 검증 목록 이름, 이름만 아는 곳, 처음 볼 곳, 일부러 뺀 것, 같은 원천 검증 목록,
--   사람이 더하라고 한 검색어, 사람이 다시 보라고 한 항목).
--   검증 목록은 이름만(내용은 숨김). same_origin: 검증 목록 중 볼 곳과 구조상 같은 원천을 담은 것(기록 plan.same_origin_lists,
--   안 맞는 곳 5번) — 값은 같은 판의 verify 이름(trg_scope_same_origin)
--   query·recheck: 사람의 추가 지시(검색어 더하기·다시 보기)를 받은 것(기록 plan.queries·plan.recheck, 이슈 #89)
CREATE TABLE IF NOT EXISTS scope_plan_list (
  scope_plan_id  INTEGER      NOT NULL REFERENCES scope_plan(scope_plan_id),
  kind           VARCHAR(12)  NOT NULL,
  position       INTEGER      NOT NULL,
  value          VARCHAR(500) NOT NULL,
  PRIMARY KEY (scope_plan_id, kind, position),
  CONSTRAINT chk_spl_kind CHECK (kind IN ('source', 'verify', 'unexplored', 'seed', 'excluded', 'same_origin',
                                          'query', 'recheck'))
);

-- ===== B 조사 기록(사건) =====

-- 사건(record.py 한 줄 = 한 행). 고치지 않고 쌓기만 함(트리거 trg_event_no_update)
CREATE TABLE IF NOT EXISTS run_event (
  run_id         VARCHAR(100) NOT NULL REFERENCES research_run(run_id),
  seq            INTEGER      NOT NULL,
  step           VARCHAR(12)  NOT NULL,
  result         VARCHAR(100) NOT NULL,                  -- 20은 빠듯해 넉넉히(가장 긴 값 17자 scope-unconfirmed, 판정 결과는 글. 이슈 #63, 안 맞는 곳 10번)
  by_who         VARCHAR(100) NOT NULL,
  source         VARCHAR(500) NOT NULL,
  at             VARCHAR(25)  NOT NULL,
  scope_plan_id  INTEGER      REFERENCES scope_plan(scope_plan_id),
  item_no        INTEGER,
  item_name      VARCHAR(300),
  stage          INTEGER,
  reason         VARCHAR(1000),
  worker         VARCHAR(100),
  assign_order   INTEGER,                                 -- 맡긴 순서(assign 사건의 기록 order)
  read_order     INTEGER,                                 -- 실제로 읽은 순서(read 사건의 기록 order). 이름이 같은 두 뜻을 나눔(이슈 #63, 안 맞는 곳 7번)
  list_name      VARCHAR(200),
  entry          VARCHAR(500),
  entry_id       VARCHAR(100),
  useful         INTEGER,
  slot           VARCHAR(10),                             -- 고른 것의 자리(기록 pick의 slot, 없어도 됨). 값은 record.py SLOTS(이슈 #63)
  note           VARCHAR(1000),
  quote          VARCHAR(1000),
  query          VARCHAR(500),                            -- 후보가 나온 검색어(기록 collect의 query, 없어도 됨. 이슈 #77·#89)
  value          VARCHAR(500),                            -- 사람의 추가 지시가 더하거나 빼는 것(기록 directive의 value. 이슈 #81·#89)
  target         VARCHAR(300),                            -- 설치·실행할 것의 온전한 이름(기록 target 단계의 target. 이슈 #72·#89)
  PRIMARY KEY (run_id, seq),
  CONSTRAINT chk_ev_seq CHECK (seq >= 1),
  CONSTRAINT chk_ev_step CHECK (step IN ('scope','collect','filter','sample','crosscheck','rescue','assign',
                                         'read','skip','judge','human','pick','stop','directive','target')),
  -- 누가 정했나(BR-REC-03, 기록 검사 E_BY)
  CONSTRAINT chk_ev_by CHECK (by_who LIKE 'rule:%' OR by_who LIKE 'ai:%' OR by_who LIKE 'human:%'),
  CONSTRAINT chk_ev_source CHECK (source <> ''),
  -- 단계별 결과 값(record.py STEP_RULES)
  CONSTRAINT chk_ev_result CHECK (
       (step = 'collect'    AND result = 'candidate')
    OR (step = 'filter'     AND result IN ('pass', 'drop'))
    OR (step = 'sample'     AND result IN ('right-drop', 'wrong-drop', 'open-failed'))
    OR (step = 'crosscheck' AND result IN ('found', 'missing'))
    OR (step = 'rescue'     AND result = 'rescued')
    OR (step = 'assign'     AND result = 'assigned')
    OR (step = 'read'       AND result IN ('read', 'no-text', 'open-failed'))
    OR (step = 'skip'       AND result = 'skipped')
    OR (step = 'pick'       AND result IN ('picked', 'unpicked'))   -- unpicked: 고른 것 빼기(UC07 A3). 기록 형식에 같은 말로 들어오는 중(PR #62, 이슈 #63에서 확인)
    OR (step = 'stop'       AND result = 'stopped')
    OR (step = 'directive'  AND result IN ('add-source', 'add-query', 'recheck', 'drop-source'))   -- 사람의 추가 지시(이슈 #81·#89)
    OR (step = 'target'     AND result = 'confirmed')                                               -- 설치 대상 확인(이슈 #72·#89)
    OR (step IN ('scope', 'judge', 'human'))),
  -- BR-REC-03 / 기록 검사 E_NO_REASON: 버림·되살림·멈춤·고름·안 읽음·확인 건너뜀에는 이유
  CONSTRAINT chk_ev_reason CHECK (
    NOT ((step = 'filter' AND result = 'drop') OR (step = 'rescue') OR (step = 'stop') OR (step = 'pick')
         OR (step = 'skip') OR (step = 'human' AND result = 'scope-unconfirmed'))
    OR reason IS NOT NULL),
  -- 범위안 사건은 범위안 판을 가리킴
  CONSTRAINT chk_ev_scope_ref CHECK (step <> 'scope' OR scope_plan_id IS NOT NULL),
  -- 항목이 있어야 하는 단계
  CONSTRAINT chk_ev_item CHECK (step IN ('scope', 'crosscheck', 'human', 'stop', 'directive') OR item_no IS NOT NULL),
  -- 기록의 order는 assign(맡긴 순서)과 read(읽은 순서)에만 있음(record.py STEP_DOC). 0부터
  --   SQLite는 INTEGER로 적어도 소수·글을 그대로 받으므로 typeof로 정수만(검토 1/2 지적 4)
  CONSTRAINT chk_ev_assign_order CHECK (assign_order IS NULL
    OR (step = 'assign' AND typeof(assign_order) = 'integer' AND assign_order >= 0)),
  CONSTRAINT chk_ev_read_order CHECK (read_order IS NULL
    OR (step = 'read' AND typeof(read_order) = 'integer' AND read_order >= 0)),
  -- 자리는 고름 사건에만, 값은 record.py SLOTS의 넷(data 데이터, method 방법·모델, tool 도구, metric 평가지표)
  CONSTRAINT chk_ev_slot CHECK (slot IS NULL OR (step = 'pick' AND slot IN ('data', 'method', 'tool', 'metric'))),
  CONSTRAINT chk_ev_useful CHECK (useful IS NULL OR useful IN (0, 1)),
  CONSTRAINT chk_ev_judge CHECK (step <> 'judge' OR useful IS NOT NULL),
  -- 검색어는 모으기 사건에만, 빈 글 안 됨(record.py STEPS collect, 이슈 #89)
  CONSTRAINT chk_ev_query CHECK (query IS NULL OR (step = 'collect' AND query <> '')),
  -- 추가 지시는 지시 사건에만 있고 지시 사건에는 꼭 있음, 빈 글 안 됨. 지시는 사람(human:)만(기록 검사 E_DIRECTIVE_BY).
  --   바로 다음 범위안이 받았나(E_DIRECTIVE_NOT_TAKEN)는 범위안 판을 사건보다 나중에 넣어 트리거로 보지 않음(기록 검사 한 곳, G5)
  CONSTRAINT chk_ev_value CHECK ((step = 'directive') = (value IS NOT NULL) AND (value IS NULL OR value <> '')),
  --   SQLite LIKE는 영문 대소문자를 가리지 않아(HUMAN:도 통과) 대소문자를 가리는 GLOB으로(SQLite 전용, 검토 1/2 지적 1)
  CONSTRAINT chk_ev_directive_by CHECK (step <> 'directive' OR by_who GLOB 'human:*'),
  -- 설치 대상 이름은 설치 대상 확인 사건에만 있고 그 사건에는 꼭 있음, 빈 글 안 됨(record.py STEP_RULES target)
  CONSTRAINT chk_ev_target CHECK ((step = 'target') = (target IS NOT NULL) AND (target IS NULL OR target <> ''))
);

-- 사건의 목록 칸(from, subsets). 한 칸에 여러 값
CREATE TABLE IF NOT EXISTS run_event_value (
  run_id    VARCHAR(100) NOT NULL,
  seq       INTEGER      NOT NULL,
  field     VARCHAR(10)  NOT NULL,
  position  INTEGER      NOT NULL,
  value     VARCHAR(300) NOT NULL,
  PRIMARY KEY (run_id, seq, field, position),
  FOREIGN KEY (run_id, seq) REFERENCES run_event(run_id, seq),
  CONSTRAINT chk_rev_field CHECK (field IN ('from', 'subsets'))
);

-- 판정 모델 점수(P1-10). 줄 세우기에만 씀(BR-SEL-02)
CREATE TABLE IF NOT EXISTS rank_score (
  run_id             VARCHAR(100)  NOT NULL REFERENCES research_run(run_id),
  item_no            INTEGER       NOT NULL,
  ranker_release_id  INTEGER       NOT NULL REFERENCES release_version(release_id),
  score              DECIMAL(6,5)  NOT NULL,
  scored_at          VARCHAR(25)   NOT NULL,
  PRIMARY KEY (run_id, item_no, ranker_release_id),
  -- [가정] 점수는 0~1(쓸모 있을 확률). 판정 모델의 출력 범위는 정하지 않음 — 정해지면 이 제약을 바꿈
  CONSTRAINT chk_rank_score CHECK (score >= 0 AND score <= 1)
);

-- ===== C 환경 묶음 =====

CREATE TABLE IF NOT EXISTS bundle (
  bundle_id         INTEGER       NOT NULL PRIMARY KEY,
  project_id        INTEGER       NOT NULL REFERENCES project(project_id),
  run_id            VARCHAR(100)  NOT NULL REFERENCES research_run(run_id),  -- 만든 조사 기록 번호
  version_no        INTEGER       NOT NULL,
  status            VARCHAR(10)   NOT NULL DEFAULT 'draft',
  proof_snapshot    VARCHAR(8000),          -- 유도인데 저장: 묶음을 만든 때의 세 숫자·흐름(H4)을 고정(2-3)
  proof_counted_at  VARCHAR(25),
  created_at        VARCHAR(25)   NOT NULL,
  CONSTRAINT uq_bundle_version UNIQUE (project_id, version_no),
  CONSTRAINT chk_bundle_status CHECK (status IN ('draft', 'checked', 'failed')),
  -- BR-ENV-02 / G7: 증명 묶음 없이는 검사 통과 묶음이 될 수 없음
  CONSTRAINT chk_bundle_proof CHECK (status <> 'checked' OR (proof_snapshot IS NOT NULL AND proof_counted_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS bundle_component (
  bundle_id         INTEGER      NOT NULL REFERENCES bundle(bundle_id),
  component_no      INTEGER      NOT NULL,
  kind              VARCHAR(15)  NOT NULL,
  name              VARCHAR(200) NOT NULL,
  version           VARCHAR(40),
  source_grade      VARCHAR(12)  NOT NULL,
  pick_run_id       VARCHAR(100),                         -- 고른 도구면 고름 사건을 가리킴(H5)
  pick_seq          INTEGER,
  PRIMARY KEY (bundle_id, component_no),
  FOREIGN KEY (pick_run_id, pick_seq) REFERENCES run_event(run_id, seq),
  CONSTRAINT chk_bc_kind CHECK (kind IN ('tool', 'general_skill', 'domain_pack', 'guide')),
  -- UC09 E2: 열지 못하면 '확인 못 함'
  CONSTRAINT chk_bc_grade CHECK (source_grade IN ('official', 'community', 'unverified')),
  CONSTRAINT chk_bc_pick CHECK ((pick_run_id IS NULL) = (pick_seq IS NULL))
);

-- BR-ENV-04: 뺀 것·더한 것은 이유와 함께
CREATE TABLE IF NOT EXISTS bundle_change (
  bundle_id       INTEGER      NOT NULL REFERENCES bundle(bundle_id),
  change_no       INTEGER      NOT NULL,
  component_name  VARCHAR(200) NOT NULL,
  action          VARCHAR(8)   NOT NULL,
  reason          VARCHAR(500) NOT NULL,
  changed_at      VARCHAR(25)  NOT NULL,
  PRIMARY KEY (bundle_id, change_no),
  CONSTRAINT chk_bch_action CHECK (action IN ('remove', 'add', 'enable', 'disable')),
  CONSTRAINT chk_bch_reason CHECK (reason <> '')
);

-- 뜨는지 검사(INC9b)
CREATE TABLE IF NOT EXISTS bundle_check (
  bundle_id         INTEGER      NOT NULL REFERENCES bundle(bundle_id),
  check_no          INTEGER      NOT NULL,
  result            VARCHAR(6)   NOT NULL,
  failed_component  VARCHAR(200),
  reason            VARCHAR(500),
  checked_at        VARCHAR(25)  NOT NULL,
  PRIMARY KEY (bundle_id, check_no),
  CONSTRAINT chk_bck_result CHECK (result IN ('pass', 'fail')),
  CONSTRAINT chk_bck_fail_reason CHECK (result <> 'fail' OR (failed_component IS NOT NULL AND reason IS NOT NULL))
);

-- 받기(UC10). 배포 판·시각(BR-ENV-06)
CREATE TABLE IF NOT EXISTS deployment (
  deployment_id  INTEGER      NOT NULL PRIMARY KEY,
  bundle_id      INTEGER      NOT NULL REFERENCES bundle(bundle_id),
  method         VARCHAR(10)  NOT NULL,
  status         VARCHAR(10)  NOT NULL,
  address        VARCHAR(300),
  fail_reason    VARCHAR(500),
  deployed_at    VARCHAR(25)  NOT NULL,
  CONSTRAINT chk_dep_method CHECK (method IN ('web', 'download')),
  CONSTRAINT chk_dep_status CHECK (status IN ('up', 'failed', 'removed', 'delivered')),
  -- UC10: 주소는 띄우기 성공 때만
  CONSTRAINT chk_dep_address CHECK ((method = 'web' AND status = 'up') = (address IS NOT NULL)),
  -- G9: 실패하면 이유
  CONSTRAINT chk_dep_fail CHECK (status <> 'failed' OR fail_reason IS NOT NULL)
);

-- ===== E 게이트 =====

-- 게이트 발생·해제 이력(1급 엔티티). 대상은 다형 참조라 외래키를 걸지 못함 → 점검 쿼리(SD_03 13-3)
CREATE TABLE IF NOT EXISTS gate_event (
  gate_event_id  INTEGER      NOT NULL PRIMARY KEY,
  gate_code      VARCHAR(3)   NOT NULL,
  target_type    VARCHAR(20)  NOT NULL,
  target_id      VARCHAR(100) NOT NULL,
  reason         VARCHAR(500) NOT NULL,
  occurred_at    VARCHAR(25)  NOT NULL,
  cleared_at     VARCHAR(25),
  cleared_by     VARCHAR(100),
  CONSTRAINT chk_ge_code CHECK (gate_code IN ('G1','G2','G3','G4','G5','G6','G7','G8','G9','G10','G11')),
  CONSTRAINT chk_ge_target CHECK (target_type IN ('project', 'scope_plan', 'research_run', 'run_event', 'bundle',
                                                  'deployment', 'release_version')),
  CONSTRAINT chk_ge_clear CHECK ((cleared_at IS NULL) = (cleared_by IS NULL)),
  CONSTRAINT chk_ge_clear_by CHECK (cleared_by IS NULL OR cleared_by LIKE 'rule:%' OR cleared_by LIKE 'ai:%'
                                    OR cleared_by LIKE 'human:%')
);

-- ===== 뷰(유도 속성의 단일 판정 지점) =====

-- 범위안: 조사마다 지금 판과 고친 횟수(K04, CT 관문 4 재료). 프로젝트·칸은 조사에서
CREATE VIEW IF NOT EXISTS v_scope_current AS
SELECT r.project_id, r.cell_code, p.run_id, p.scope_plan_id, p.version_no, p.status, p.written_at,
       p.version_no - 1 AS times_changed
FROM scope_plan p JOIN research_run r ON r.run_id = p.run_id
WHERE p.version_no = (SELECT MAX(q.version_no) FROM scope_plan q WHERE q.run_id = p.run_id);

-- 고른 것(H5): 같은 항목은 나중 결정을 따름(BR-SEL-03). 마지막 결정이 picked인 항목만. 자리(slot)는 그 마지막 고름의 것
CREATE VIEW IF NOT EXISTS v_pick_current AS
SELECT e.run_id, e.item_no, e.by_who AS picked_by, e.reason, e.at AS picked_at, e.seq, e.slot
FROM run_event e
WHERE e.step = 'pick' AND e.result = 'picked'
  AND e.seq = (SELECT MAX(f.seq) FROM run_event f
               WHERE f.run_id = e.run_id AND f.item_no = e.item_no AND f.step = 'pick');

-- 묶음: 마지막 뜨는지 검사 결과(G8 판정 지점)
CREATE VIEW IF NOT EXISTS v_bundle_latest_check AS
SELECT c.bundle_id, c.result, c.failed_component, c.reason, c.checked_at
FROM bundle_check c
WHERE c.check_no = (SELECT MAX(d.check_no) FROM bundle_check d WHERE d.bundle_id = c.bundle_id);

-- 게이트: 아직 풀리지 않은 것
CREATE VIEW IF NOT EXISTS v_gate_open AS
SELECT gate_event_id, gate_code, target_type, target_id, reason, occurred_at
FROM gate_event WHERE cleared_at IS NULL;

-- ===== 트리거(CHECK로 쓸 수 없는 규칙) =====

-- 사건은 쌓기만 함. 고치거나 지우지 않음(먼저 적은 시각을 지킴, BR-REC-01)
CREATE TRIGGER IF NOT EXISTS trg_event_no_update BEFORE UPDATE ON run_event
BEGIN SELECT RAISE(ABORT, 'run_event는 고치지 않음: 새 사건을 더함'); END;

CREATE TRIGGER IF NOT EXISTS trg_event_no_delete BEFORE DELETE ON run_event
BEGIN SELECT RAISE(ABORT, 'run_event는 지우지 않음'); END;

-- seq는 1부터 빠짐없이(기록 검사 E_SEQ_GAP)
CREATE TRIGGER IF NOT EXISTS trg_event_seq BEFORE INSERT ON run_event
WHEN NEW.seq <> (SELECT COALESCE(MAX(seq), 0) + 1 FROM run_event WHERE run_id = NEW.run_id)
BEGIN SELECT RAISE(ABORT, 'seq는 1부터 빠짐없이 차례로'); END;

-- BR-SCP-03 / G4: 모으기는 확정(또는 건너뜀) 범위안 뒤에만
--   범위안은 그 조사의 지금 판(가장 큰 판 번호)이어야 함. 조사 중 범위안을 바꾸면(새 판, draft) 그 판을 다시
--   확정하거나 건너뜀을 남겨야 모으기가 됨 — 이 규칙은 그대로 두고 기록 쪽을 맞춤(PR #61 안 맞는 곳 1번, 다음 이슈)
CREATE TRIGGER IF NOT EXISTS trg_collect_after_scope BEFORE INSERT ON run_event
WHEN NEW.step = 'collect' AND NOT EXISTS (
  SELECT 1 FROM run_event s
  JOIN scope_plan p ON p.scope_plan_id = s.scope_plan_id
  WHERE s.run_id = NEW.run_id AND s.step = 'scope' AND p.status IN ('confirmed', 'skipped')
    AND p.run_id = NEW.run_id
    AND p.version_no = (SELECT MAX(q.version_no) FROM scope_plan q WHERE q.run_id = p.run_id))
BEGIN SELECT RAISE(ABORT, 'G4 확정 전 모으기 안 됨'); END;

-- G4: 범위안 사건은 그 조사의 범위안만 가리킴
CREATE TRIGGER IF NOT EXISTS trg_scope_event_match BEFORE INSERT ON run_event
WHEN NEW.step = 'scope' AND NOT EXISTS (
  SELECT 1 FROM scope_plan p WHERE p.scope_plan_id = NEW.scope_plan_id AND p.run_id = NEW.run_id)
BEGIN SELECT RAISE(ABORT, 'G4 다른 조사의 범위안'); END;

-- G4: 위 두 검사는 넣을 때만 돌므로, 그 전제(조사의 프로젝트·칸, 범위안 판의 조사·내용과 확정)는 넣은 뒤 바꾸지 않음
CREATE TRIGGER IF NOT EXISTS trg_run_link_fixed BEFORE UPDATE OF project_id, cell_code ON research_run
WHEN NEW.project_id IS NOT OLD.project_id OR NEW.cell_code IS NOT OLD.cell_code
BEGIN SELECT RAISE(ABORT, 'G4 조사의 프로젝트·칸은 바꾸지 않음'); END;

-- BR-REC-01: 범위안 판은 고치지 않음(바꾸면 새 판). 상태만 draft → confirmed·skipped·replaced, confirmed·skipped → replaced
CREATE TRIGGER IF NOT EXISTS trg_scope_plan_fixed BEFORE UPDATE OF run_id, version_no, purpose, stop_rule,
  useful_rule, scope_stage, written_at, written_by, change_reason, not_reproduced ON scope_plan
WHEN NEW.run_id IS NOT OLD.run_id OR NEW.version_no IS NOT OLD.version_no OR NEW.purpose IS NOT OLD.purpose
  OR NEW.not_reproduced IS NOT OLD.not_reproduced
  OR NEW.stop_rule IS NOT OLD.stop_rule OR NEW.useful_rule IS NOT OLD.useful_rule OR NEW.scope_stage IS NOT OLD.scope_stage
  OR NEW.written_at IS NOT OLD.written_at OR NEW.written_by IS NOT OLD.written_by OR NEW.change_reason IS NOT OLD.change_reason
BEGIN SELECT RAISE(ABORT, 'G4 범위안 판은 고치지 않음: 새 판으로'); END;

CREATE TRIGGER IF NOT EXISTS trg_scope_status_flow BEFORE UPDATE OF status ON scope_plan
WHEN NEW.status IS NOT OLD.status AND NOT (
     (OLD.status = 'draft' AND NEW.status IN ('confirmed', 'skipped', 'replaced'))
  OR (OLD.status IN ('confirmed', 'skipped') AND NEW.status = 'replaced'))
BEGIN SELECT RAISE(ABORT, 'G4 범위안 상태는 되돌리지 않음'); END;

-- BR-REC-01 / G4: 범위안의 목록 칸(볼 곳·검증 목록·같은 원천 표시 등)은 확정·건너뜀 뒤에, 그리고 상태를 바꾸기 전이라도
--   그 판의 범위안 사건 바로 다음에 사람 확인(by human:의 human 사건)이나 확인 건너뜀(human scope-unconfirmed) 사건이
--   남은 뒤에는 더하거나 바꾸거나 빼지 않음. 사람이 본(또는 보지 않고 넘긴) 목록과 확정·건너뜀된 목록이 같게
--   (검토 2/2 높음: 확인 사건 뒤 초안 목록을 바꾸고 그 확인으로 확정하던 길). 바꾸려면 새 판
CREATE TRIGGER IF NOT EXISTS trg_scope_list_ins BEFORE INSERT ON scope_plan_list
WHEN (SELECT status FROM scope_plan WHERE scope_plan_id = NEW.scope_plan_id) <> 'draft'
  OR EXISTS (SELECT 1 FROM run_event s JOIN run_event h ON h.run_id = s.run_id AND h.seq = s.seq + 1
             WHERE s.scope_plan_id = NEW.scope_plan_id AND s.step = 'scope' AND h.step = 'human'
               AND (h.by_who LIKE 'human:%' OR h.result = 'scope-unconfirmed'))
BEGIN SELECT RAISE(ABORT, 'G4 사람 확인·건너뜀 사건이나 확정 뒤 범위안 목록은 바꾸지 않음: 새 판으로'); END;

CREATE TRIGGER IF NOT EXISTS trg_scope_list_upd BEFORE UPDATE ON scope_plan_list
WHEN EXISTS (SELECT 1 FROM scope_plan p WHERE p.scope_plan_id IN (OLD.scope_plan_id, NEW.scope_plan_id) AND p.status <> 'draft')
  OR EXISTS (SELECT 1 FROM run_event s JOIN run_event h ON h.run_id = s.run_id AND h.seq = s.seq + 1
             WHERE s.scope_plan_id IN (OLD.scope_plan_id, NEW.scope_plan_id) AND s.step = 'scope' AND h.step = 'human'
               AND (h.by_who LIKE 'human:%' OR h.result = 'scope-unconfirmed'))
BEGIN SELECT RAISE(ABORT, 'G4 사람 확인·건너뜀 사건이나 확정 뒤 범위안 목록은 바꾸지 않음: 새 판으로'); END;

CREATE TRIGGER IF NOT EXISTS trg_scope_list_del BEFORE DELETE ON scope_plan_list
WHEN (SELECT status FROM scope_plan WHERE scope_plan_id = OLD.scope_plan_id) <> 'draft'
  OR EXISTS (SELECT 1 FROM run_event s JOIN run_event h ON h.run_id = s.run_id AND h.seq = s.seq + 1
             WHERE s.scope_plan_id = OLD.scope_plan_id AND s.step = 'scope' AND h.step = 'human'
               AND (h.by_who LIKE 'human:%' OR h.result = 'scope-unconfirmed'))
BEGIN SELECT RAISE(ABORT, 'G4 사람 확인·건너뜀 사건이나 확정 뒤 범위안 목록은 바꾸지 않음: 새 판으로'); END;

-- 범위안 판은 초안(draft)으로만 넣음. 확정·건너뜀은 근거(아래 두 트리거)가 생긴 뒤 상태를 바꿔서만(검토 1/2 지적 2:
--   AI가 새 판을 처음부터 confirmed로 넣고 모으던 길)
CREATE TRIGGER IF NOT EXISTS trg_scope_plan_insert_draft BEFORE INSERT ON scope_plan
WHEN NEW.status <> 'draft'
BEGIN SELECT RAISE(ABORT, 'G4 범위안 판은 draft로만 넣음: 확정·건너뜀은 근거가 생긴 뒤'); END;

-- BR-REC-02 / G3: 판 번호는 조사마다 1부터 빠짐없이(고친 횟수 = 판 번호 − 1이 맞게, 검토 1/2 지적 3)
CREATE TRIGGER IF NOT EXISTS trg_scope_version_seq BEFORE INSERT ON scope_plan
WHEN typeof(NEW.version_no) <> 'integer'
  OR NEW.version_no <> (SELECT COALESCE(MAX(q.version_no), 0) + 1 FROM scope_plan q WHERE q.run_id = NEW.run_id)
BEGIN SELECT RAISE(ABORT, 'G3 판 번호는 조사마다 1부터 빠짐없이'); END;

-- BR-SCP-03 / G4: 확정의 근거. 판을 사람(human:)이 적었거나, 그 판의 범위안 사건 바로 다음 사건이 사람(by human:)의
--   human 사건(확인 건너뜀 scope-unconfirmed 말고). 기록 검사 E_SCOPE_CHANGE_UNCONFIRMED(PR #66)와 같은 "바로 다음"
CREATE TRIGGER IF NOT EXISTS trg_scope_confirm_evidence BEFORE UPDATE OF status ON scope_plan
WHEN NEW.status = 'confirmed' AND OLD.status <> 'confirmed' AND NOT (
     NEW.written_by LIKE 'human:%'
  OR EXISTS (SELECT 1 FROM run_event s JOIN run_event h ON h.run_id = s.run_id AND h.seq = s.seq + 1
             WHERE s.scope_plan_id = NEW.scope_plan_id AND s.step = 'scope'
               AND h.step = 'human' AND h.by_who LIKE 'human:%' AND h.result <> 'scope-unconfirmed'))
BEGIN SELECT RAISE(ABORT, 'G4 확정 근거 없음: 사람이 적은 판이거나 범위안 바로 다음에 사람 확인 사건'); END;

-- BR-SCP-04 / G4: 건너뜀의 근거. 그 판의 범위안 사건 바로 다음이 확인 건너뜀(human scope-unconfirmed) 사건
CREATE TRIGGER IF NOT EXISTS trg_scope_skip_evidence BEFORE UPDATE OF status ON scope_plan
WHEN NEW.status = 'skipped' AND OLD.status <> 'skipped' AND NOT EXISTS (
  SELECT 1 FROM run_event s JOIN run_event h ON h.run_id = s.run_id AND h.seq = s.seq + 1
  WHERE s.scope_plan_id = NEW.scope_plan_id AND s.step = 'scope' AND h.step = 'human' AND h.result = 'scope-unconfirmed')
BEGIN SELECT RAISE(ABORT, 'G4 건너뜀 근거 없음: 범위안 바로 다음에 확인 건너뜀 사건'); END;

-- 같은 원천 표시는 확정·건너뜀 때 다시 봄: 초안에서 표시를 고치거나 검증 목록을 빼고 확정하던 길(검토 1/2 지적 1).
--   사람 확인·확인 건너뜀 사건 뒤와 확정 뒤에는 목록을 바꾸지 못하므로(trg_scope_list_*) 이 때 맞으면 끝까지 맞음
CREATE TRIGGER IF NOT EXISTS trg_scope_same_origin_confirm BEFORE UPDATE OF status ON scope_plan
WHEN NEW.status IN ('confirmed', 'skipped') AND EXISTS (
  SELECT 1 FROM scope_plan_list o WHERE o.scope_plan_id = NEW.scope_plan_id AND o.kind = 'same_origin'
    AND NOT EXISTS (SELECT 1 FROM scope_plan_list v WHERE v.scope_plan_id = o.scope_plan_id
                    AND v.kind = 'verify' AND v.value = o.value))
BEGIN SELECT RAISE(ABORT, '같은 원천 표시는 그 범위안의 검증 목록 이름만'); END;

-- 같은 원천 표시는 그 판의 검증 목록 이름만(기록 검사 E_FIELD "same_origin_lists의 이름이 verify_lists에 없음"과 같은 규칙).
--   넣을 때 봄. 초안에서 나중에 고친 것은 확정·건너뜀 때 trg_scope_same_origin_confirm이 다시 봄
CREATE TRIGGER IF NOT EXISTS trg_scope_same_origin BEFORE INSERT ON scope_plan_list
WHEN NEW.kind = 'same_origin' AND NOT EXISTS (
  SELECT 1 FROM scope_plan_list v WHERE v.scope_plan_id = NEW.scope_plan_id AND v.kind = 'verify' AND v.value = NEW.value)
BEGIN SELECT RAISE(ABORT, '같은 원천 표시는 그 범위안의 검증 목록 이름만'); END;

-- BR-LIN-01 / G6: 판정·고름은 같은 조사에서 그 항목의 읽음 뒤에만(E_JUDGE_UNREAD, E_PICK_UNREAD)
CREATE TRIGGER IF NOT EXISTS trg_pick_after_read BEFORE INSERT ON run_event
WHEN NEW.step IN ('judge', 'pick') AND NOT EXISTS (
  SELECT 1 FROM run_event r
  WHERE r.run_id = NEW.run_id AND r.item_no = NEW.item_no AND r.step = 'read' AND r.result = 'read')
BEGIN SELECT RAISE(ABORT, 'G6 읽음 표시 없는 판정·고름'); END;

-- BR-ENV-03 / G8: 마지막 검사가 통과인 묶음만 checked
CREATE TRIGGER IF NOT EXISTS trg_bundle_checked BEFORE UPDATE OF status ON bundle
WHEN NEW.status = 'checked' AND COALESCE(
  (SELECT result FROM v_bundle_latest_check WHERE bundle_id = NEW.bundle_id), 'none') <> 'pass'
BEGIN SELECT RAISE(ABORT, 'G8 검사 통과 전 checked 안 됨'); END;

-- BR-ENV-03 / G8: checked 묶음만 받기
-- G8: 처음부터 checked로 넣을 수 없음(검사 행이 묶음보다 먼저 있을 수 없어서). draft로 넣고 검사 뒤 바꿈
CREATE TRIGGER IF NOT EXISTS trg_bundle_insert_draft BEFORE INSERT ON bundle
WHEN NEW.status <> 'draft'
BEGIN SELECT RAISE(ABORT, 'G8 묶음은 draft로만 넣음'); END;

-- BR-ENV-02 증명 계보: 묶음의 프로젝트와 만든 조사 기록의 프로젝트가 같아야 함
CREATE TRIGGER IF NOT EXISTS trg_bundle_run_project BEFORE INSERT ON bundle
WHEN NEW.project_id <> (SELECT project_id FROM research_run WHERE run_id = NEW.run_id)
BEGIN SELECT RAISE(ABORT, '묶음과 조사 기록의 프로젝트가 다름'); END;

-- BR-ENV-02 증명 계보: 고른 도구가 가리키는 사건은 그 묶음을 만든 조사의 picked 고름 사건이어야 함
CREATE TRIGGER IF NOT EXISTS trg_component_pick BEFORE INSERT ON bundle_component
WHEN NEW.pick_run_id IS NOT NULL AND (
     NEW.pick_run_id <> (SELECT run_id FROM bundle WHERE bundle_id = NEW.bundle_id)
  OR NOT EXISTS (SELECT 1 FROM run_event e WHERE e.run_id = NEW.pick_run_id AND e.seq = NEW.pick_seq
                 AND e.step = 'pick' AND e.result = 'picked'))
BEGIN SELECT RAISE(ABORT, '고른 도구가 이 조사의 고름 사건을 가리키지 않음'); END;

-- BR-ENV-02 증명 계보: 위 두 검사는 넣을 때만 돌므로, 연결값은 넣은 뒤 바꾸지 않음(바꾸면 새 판)
CREATE TRIGGER IF NOT EXISTS trg_bundle_link_fixed BEFORE UPDATE OF project_id, run_id ON bundle
WHEN NEW.project_id IS NOT OLD.project_id OR NEW.run_id IS NOT OLD.run_id
BEGIN SELECT RAISE(ABORT, '묶음의 프로젝트·조사 기록은 바꾸지 않음: 새 판으로'); END;

CREATE TRIGGER IF NOT EXISTS trg_component_link_fixed BEFORE UPDATE OF bundle_id, pick_run_id, pick_seq ON bundle_component
WHEN NEW.bundle_id IS NOT OLD.bundle_id OR NEW.pick_run_id IS NOT OLD.pick_run_id OR NEW.pick_seq IS NOT OLD.pick_seq
BEGIN SELECT RAISE(ABORT, '구성의 묶음·고름 사건은 바꾸지 않음: 새 판으로'); END;

-- BR-ENV-03 / G8: 검사한 구성을 그 판에 고정. 통과한 검사가 한 번이라도 있는 묶음은 구성을 더하거나
--   바꾸거나 빼지 않음(바꾸려면 새 판(version_no)을 draft로 만들어 다시 검사). 실패한 검사 뒤 고치는 것은 됨
CREATE TRIGGER IF NOT EXISTS trg_component_frozen_ins BEFORE INSERT ON bundle_component
WHEN EXISTS (SELECT 1 FROM bundle_check c WHERE c.bundle_id = NEW.bundle_id AND c.result = 'pass')
BEGIN SELECT RAISE(ABORT, 'G8 검사 통과 뒤 구성은 바꾸지 않음: 새 판으로'); END;

CREATE TRIGGER IF NOT EXISTS trg_component_frozen_upd BEFORE UPDATE ON bundle_component
WHEN EXISTS (SELECT 1 FROM bundle_check c WHERE c.bundle_id IN (OLD.bundle_id, NEW.bundle_id) AND c.result = 'pass')
BEGIN SELECT RAISE(ABORT, 'G8 검사 통과 뒤 구성은 바꾸지 않음: 새 판으로'); END;

CREATE TRIGGER IF NOT EXISTS trg_component_frozen_del BEFORE DELETE ON bundle_component
WHEN EXISTS (SELECT 1 FROM bundle_check c WHERE c.bundle_id = OLD.bundle_id AND c.result = 'pass')
BEGIN SELECT RAISE(ABORT, 'G8 검사 통과 뒤 구성은 바꾸지 않음: 새 판으로'); END;

-- G8: 검사 결과는 쌓기만 함(마지막이 유효). 고치거나 지우면 위 고정과 마지막 검사 판정을 비켜 갈 수 있음
CREATE TRIGGER IF NOT EXISTS trg_check_no_update BEFORE UPDATE ON bundle_check
BEGIN SELECT RAISE(ABORT, 'G8 검사 결과는 고치지 않음: 새 검사 행으로'); END;

CREATE TRIGGER IF NOT EXISTS trg_check_no_delete BEFORE DELETE ON bundle_check
BEGIN SELECT RAISE(ABORT, 'G8 검사 결과는 지우지 않음'); END;

-- BR-ENV-03 / G8: 받기(웹·내려받기 모두)는 checked이고 받는 때의 마지막 검사도 통과인 묶음만
CREATE TRIGGER IF NOT EXISTS trg_deploy_checked BEFORE INSERT ON deployment
WHEN (SELECT status FROM bundle WHERE bundle_id = NEW.bundle_id) <> 'checked'
  OR COALESCE((SELECT result FROM v_bundle_latest_check WHERE bundle_id = NEW.bundle_id), 'none') <> 'pass'
BEGIN SELECT RAISE(ABORT, 'G8 검사 안 된 묶음은 받을 수 없음'); END;

-- G8: 위 검사는 넣을 때만 돌므로, 받기의 묶음은 넣은 뒤 바꾸지 않음
CREATE TRIGGER IF NOT EXISTS trg_deploy_bundle_fixed BEFORE UPDATE OF bundle_id ON deployment
WHEN NEW.bundle_id IS NOT OLD.bundle_id
BEGIN SELECT RAISE(ABORT, 'G8 받기의 묶음은 바꾸지 않음: 새 받기 행으로'); END;

-- G8: 받기 행을 나중에 띄움·전달로 바꿀 때도 넣을 때와 같은 검사(거둔 뒤 다시 띄우기 등)
CREATE TRIGGER IF NOT EXISTS trg_deploy_checked_upd BEFORE UPDATE OF status ON deployment
WHEN NEW.status IN ('up', 'delivered') AND NEW.status IS NOT OLD.status AND (
     (SELECT status FROM bundle WHERE bundle_id = NEW.bundle_id) <> 'checked'
  OR COALESCE((SELECT result FROM v_bundle_latest_check WHERE bundle_id = NEW.bundle_id), 'none') <> 'pass')
BEGIN SELECT RAISE(ABORT, 'G8 검사 안 된 묶음은 받을 수 없음'); END;

-- BR-GATE-04 / G11: 관문 통과 판만 champion
CREATE TRIGGER IF NOT EXISTS trg_champion_pass_ins BEFORE INSERT ON champion
WHEN COALESCE((SELECT result FROM gate_result WHERE release_id = NEW.release_id), 'none') <> 'pass'
BEGIN SELECT RAISE(ABORT, 'G11 관문 통과 전 champion 안 됨'); END;

CREATE TRIGGER IF NOT EXISTS trg_champion_pass_upd BEFORE UPDATE OF release_id ON champion
WHEN COALESCE((SELECT result FROM gate_result WHERE release_id = NEW.release_id), 'none') <> 'pass'
BEGIN SELECT RAISE(ABORT, 'G11 관문 통과 전 champion 안 됨'); END;

-- G10: 시험 결과가 한 건도 없거나 미완료가 있는 판은 pass/reject로 판정하지 않음(넣을 때와 바꿀 때 모두)
--   [가정] DB가 보는 조건은 "그 판의 시험 결과가 한 건 이상이고 모두 끝남"까지. 어느 과제를 몇 번 돌려야
--   하는지(필수 시험)는 정하지 않아 CT 파이프라인(M12·M13)이 판정 전에 확인할 책임
CREATE TRIGGER IF NOT EXISTS trg_gate_incomplete BEFORE INSERT ON gate_result
WHEN NEW.result IN ('pass', 'reject') AND (
     EXISTS (SELECT 1 FROM test_result t WHERE t.release_id = NEW.release_id AND t.completed = 0)
  OR NOT EXISTS (SELECT 1 FROM test_result t WHERE t.release_id = NEW.release_id))
BEGIN SELECT RAISE(ABORT, 'G10 시험 결과가 없거나 미완료가 있어 판정 안 함'); END;

CREATE TRIGGER IF NOT EXISTS trg_gate_incomplete_upd BEFORE UPDATE OF result ON gate_result
WHEN NEW.result IN ('pass', 'reject') AND (
     EXISTS (SELECT 1 FROM test_result t WHERE t.release_id = NEW.release_id AND t.completed = 0)
  OR NOT EXISTS (SELECT 1 FROM test_result t WHERE t.release_id = NEW.release_id))
BEGIN SELECT RAISE(ABORT, 'G10 시험 결과가 없거나 미완료가 있어 판정 안 함'); END;

-- G10·G11: 판정 행의 판 번호는 넣은 뒤 바꾸지 않음(통과 행을 시험 없는 판으로 옮겨 champion을 받는 길을 막음)
CREATE TRIGGER IF NOT EXISTS trg_gate_release_fixed BEFORE UPDATE OF release_id ON gate_result
WHEN NEW.release_id IS NOT OLD.release_id
BEGIN SELECT RAISE(ABORT, 'G10 판정의 판 번호는 바꾸지 않음'); END;

-- BR-GATE-02 / G11: 통과·탈락으로 내린 판정은 고치거나 지우지 않음(다시 보려면 새 판). incomplete만 나중에 판정으로 바꿈
CREATE TRIGGER IF NOT EXISTS trg_gate_decided_fixed BEFORE UPDATE ON gate_result
WHEN OLD.result IN ('pass', 'reject')
BEGIN SELECT RAISE(ABORT, 'G11 내린 판정은 고치지 않음: 새 판으로'); END;

CREATE TRIGGER IF NOT EXISTS trg_gate_decided_no_delete BEFORE DELETE ON gate_result
WHEN OLD.result IN ('pass', 'reject')
BEGIN SELECT RAISE(ABORT, 'G11 내린 판정은 지우지 않음'); END;

-- G10: 판정의 근거인 시험 결과는 통과·탈락 판정 뒤 더하거나 바꾸거나 빼지 않음(미완료로 바꿔도 통과가 남는 길)
CREATE TRIGGER IF NOT EXISTS trg_test_after_gate_ins BEFORE INSERT ON test_result
WHEN EXISTS (SELECT 1 FROM gate_result g WHERE g.release_id = NEW.release_id AND g.result IN ('pass', 'reject'))
BEGIN SELECT RAISE(ABORT, 'G10 판정 뒤 시험 결과는 바꾸지 않음: 새 판으로'); END;

CREATE TRIGGER IF NOT EXISTS trg_test_after_gate_upd BEFORE UPDATE ON test_result
WHEN EXISTS (SELECT 1 FROM gate_result g WHERE g.release_id IN (OLD.release_id, NEW.release_id) AND g.result IN ('pass', 'reject'))
BEGIN SELECT RAISE(ABORT, 'G10 판정 뒤 시험 결과는 바꾸지 않음: 새 판으로'); END;

CREATE TRIGGER IF NOT EXISTS trg_test_after_gate_del BEFORE DELETE ON test_result
WHEN EXISTS (SELECT 1 FROM gate_result g WHERE g.release_id = OLD.release_id AND g.result IN ('pass', 'reject'))
BEGIN SELECT RAISE(ABORT, 'G10 판정 뒤 시험 결과는 바꾸지 않음: 새 판으로'); END;

-- 넣은 뒤 바꾸지 않는 값이 있는 표(위 트리거들이 지키는 표 10개)는 이미 있는 키(기본키·UNIQUE)로 다시 넣지 않음.
--   INSERT OR REPLACE는 옛 행을 지우고 새 행을 넣는데, SQLite는 recursive_triggers가 꺼져 있으면 그 지움에
--   DELETE 트리거를 돌리지 않고 UPDATE 트리거도 돌리지 않음 → 위의 "바꾸지 않음"을 모두 비켜 감(통과 판정·검사 결과
--   바꿔치기 등). BEFORE INSERT는 충돌 처리 전에 돌므로 여기서 막음. 바꿀 수 있는 값은 UPDATE로, 아니면 새 판·새 행으로
CREATE TRIGGER IF NOT EXISTS trg_event_no_reinsert BEFORE INSERT ON run_event
WHEN EXISTS (SELECT 1 FROM run_event x WHERE x.run_id = NEW.run_id AND x.seq = NEW.seq)
BEGIN SELECT RAISE(ABORT, '이미 있는 키로 다시 넣지 않음'); END;

CREATE TRIGGER IF NOT EXISTS trg_run_no_reinsert BEFORE INSERT ON research_run
WHEN EXISTS (SELECT 1 FROM research_run x WHERE x.run_id = NEW.run_id)
BEGIN SELECT RAISE(ABORT, '이미 있는 키로 다시 넣지 않음'); END;

CREATE TRIGGER IF NOT EXISTS trg_scope_plan_no_reinsert BEFORE INSERT ON scope_plan
WHEN EXISTS (SELECT 1 FROM scope_plan x WHERE x.scope_plan_id = NEW.scope_plan_id
             OR (x.run_id = NEW.run_id AND x.version_no = NEW.version_no))
BEGIN SELECT RAISE(ABORT, '이미 있는 키로 다시 넣지 않음'); END;

CREATE TRIGGER IF NOT EXISTS trg_scope_list_no_reinsert BEFORE INSERT ON scope_plan_list
WHEN EXISTS (SELECT 1 FROM scope_plan_list x
             WHERE x.scope_plan_id = NEW.scope_plan_id AND x.kind = NEW.kind AND x.position = NEW.position)
BEGIN SELECT RAISE(ABORT, '이미 있는 키로 다시 넣지 않음'); END;

CREATE TRIGGER IF NOT EXISTS trg_bundle_no_reinsert BEFORE INSERT ON bundle
WHEN EXISTS (SELECT 1 FROM bundle x WHERE x.bundle_id = NEW.bundle_id
             OR (x.project_id = NEW.project_id AND x.version_no = NEW.version_no))
BEGIN SELECT RAISE(ABORT, '이미 있는 키로 다시 넣지 않음'); END;

CREATE TRIGGER IF NOT EXISTS trg_component_no_reinsert BEFORE INSERT ON bundle_component
WHEN EXISTS (SELECT 1 FROM bundle_component x WHERE x.bundle_id = NEW.bundle_id AND x.component_no = NEW.component_no)
BEGIN SELECT RAISE(ABORT, '이미 있는 키로 다시 넣지 않음'); END;

CREATE TRIGGER IF NOT EXISTS trg_check_no_reinsert BEFORE INSERT ON bundle_check
WHEN EXISTS (SELECT 1 FROM bundle_check x WHERE x.bundle_id = NEW.bundle_id AND x.check_no = NEW.check_no)
BEGIN SELECT RAISE(ABORT, '이미 있는 키로 다시 넣지 않음'); END;

CREATE TRIGGER IF NOT EXISTS trg_deploy_no_reinsert BEFORE INSERT ON deployment
WHEN EXISTS (SELECT 1 FROM deployment x WHERE x.deployment_id = NEW.deployment_id)
BEGIN SELECT RAISE(ABORT, '이미 있는 키로 다시 넣지 않음'); END;

CREATE TRIGGER IF NOT EXISTS trg_gate_no_reinsert BEFORE INSERT ON gate_result
WHEN EXISTS (SELECT 1 FROM gate_result x WHERE x.release_id = NEW.release_id)
BEGIN SELECT RAISE(ABORT, '이미 있는 키로 다시 넣지 않음'); END;

CREATE TRIGGER IF NOT EXISTS trg_test_no_reinsert BEFORE INSERT ON test_result
WHEN EXISTS (SELECT 1 FROM test_result x
             WHERE x.release_id = NEW.release_id AND x.task_id = NEW.task_id AND x.run_no = NEW.run_no)
BEGIN SELECT RAISE(ABORT, '이미 있는 키로 다시 넣지 않음'); END;

-- ===== 인덱스 =====
CREATE INDEX IF NOT EXISTS ix_event_item ON run_event (run_id, item_no, step);
CREATE INDEX IF NOT EXISTS ix_run_project ON research_run (project_id, cell_code);
-- 범위안 지금 판 찾기는 uq_scope_version(run_id, version_no)의 인덱스를 씀(전의 ix_scope_project는 뺌, 이슈 #63)
CREATE INDEX IF NOT EXISTS ix_gate_target ON gate_event (target_type, target_id);
CREATE INDEX IF NOT EXISTS ix_bundle_project ON bundle (project_id);
