# SD_03 데이터베이스 설계서 — FogMap (DDBM 캔버스)

| 항목 | 값 |
|---|---|
| 입력 | `SD_02_UIUX설계서_DDBM캔버스.md`(화면 S0~S6 · 컴포넌트 C1~C6 · 게이트 사상 9/9) · `SD_01_프로세스설계서_DDBM캔버스.md`(IPO · 게이트 G1~G9 · 인계 H1~H7) · `UC_00`·`UC_01`~`UC_08` 전건 실제 열람 · DDBM 캔버스 전문 |
| 대상 시스템 | FogMap — 웹 "안개지도" + 스킬·MCP 통로가 함께 쓰는 조사 엔진 저장소 |
| 산출 | 영역 A~G · 테이블 36 · 뷰 14 · DDL 파일 `fogmap_ddl.sql` |
| 도면 | 10개 (개념 모델 1 · 전체 ERD 1 · 영역별 ERD 7 · 역추적 경로 1) |
| 표기 | 원천 사실은 `Intent [블록 한글 라벨]`, 상류 근거는 `S2 서가 표` · IPO `1.4` · `UC1 사후조건` · `G2` · `BR-xxx-nn`, 설계 판단은 `[추론]` |
| 렌더·실행 | 도면은 플랫폼이 렌더한다 — 렌더 링크 없음. 주의: 렌더 검증 미수행. **DDL 실행 검증 3종(무오류·멱등·위반 거부)도 이 작성 환경에서 수행하지 못했다** — 검증 절차와 위반 시도 문장은 DDL 파일 끝에 실어 두었다(§18 W1) |

---

## §1 설계 원칙

| # | 원칙 | 근거 |
|:--:|---|---|
| D1 | **사건이 원장이다** — 고름·탈락·차단·열어 봄은 모두 `research_event` 한 줄로 남기고, 서가의 진하게/연하게·못 본 곳·순서도 수는 그 원장에서 유도한다 | Intent [핵심 데이터] 조사 사건 기록 · BR-SCH-03 |
| D2 | **판은 행으로 고정한다** — 범위안·조사 묶음·셋업·엔진은 `version_no` 를 가진 새 행으로 쌓고, 앞 판을 덮어쓰지 않는다 | BR-SCH-01 · BR-SCH-08 · BR-SET-05 · SD_01 9-1 인계 사슬 |
| D3 | **근거 없는 고름은 데이터로 존재할 수 없다** — 선택 확정은 출처 경로(`source_path`)가 있는 후보만 받는다 | G2 · BR-SCH-02 · BR-EVD-01 |
| D4 | **게이트는 1급 엔티티** — 차단·해제 요청·해제를 `gate_event` 로 남기고, 판정은 게이트별 단일 지점(뷰 또는 상태 컬럼 하나)에서만 한다 | SD_01 §10 · SD_02 §11 |
| D5 | **같은 유도값은 한 곳에서만 계산한다** — 숫자 증명은 조사 묶음 판에 스냅샷으로 한 번 고정하고, 화면은 그것만 읽는다 | SD_03 규약 · BR-EVD-02 |
| D6 | **원천에 없는 상수는 컬럼만 두고 비운다** — 보관 기간·확신 기준·관문 수치·체험 제한값 | 근거 규율 4 · SD_01 U2·U3·U6·U8 |
| D7 | **원문은 저장하지 않는다** — 제목·한 줄·이름·사실·URL만 둔다 | Intent [부정적 영향] 공개 자료의 공유 조건 · 자료원 부담과 저작권 |

### 1-1 명명·타입 규약

| 항목 | 규약 |
|---|---|
| 테이블·컬럼 | 영문 snake_case 단수형. PK는 `<테이블>_id` 정수 대리키. 조인 테이블은 복합 PK |
| 코드 값 | `VARCHAR(20)` + `CHECK (... IN (...))`. 열거형 타입은 DBMS 전용이라 쓰지 않는다 |
| 시각 | `TIMESTAMP` (시간대 처리 방식: 자료 없음 — 확인 필요) |
| 참/거짓 | `BOOLEAN` |
| 긴 글 | `VARCHAR(4000)` — `TEXT` 는 표준이 아니다. 개념 문단·구상 원문이 넘칠 경우 §18 W5 |
| 확신도 | `NUMERIC(5,4)` 0~1 [추론: 판정 모델 출력 형식 자료 없음] |
| 판 번호 | `version_no INTEGER` 1부터, (소유 키, version_no) UNIQUE |

---

## §2 표출 항목과 유도 속성

### 2-1 화면 표출 항목 전수

성격: **저장** = 컬럼 · **유도** = 뷰·앱 계산 · **스냅** = 유도인데 저장 · **상수** = 코드/정의 테이블

| 화면 | 영역 | 표시 항목 | 성격 | 근거(IPO·UC) |
|---|---|---|---|---|
| HOME | 목록 | 조사 건 번호 · 상태 | 저장 | `research_case` · 1.1 |
| 전 화면(C6) | 레일 | 단계 칸 상태 | 저장 | `research_case.status` · SD_02 2-4 |
| 전 화면(C6) | 레일 | 못 본 곳 n | 유도 | 1.4 G3 기록 |
| 전 화면(C6) | 레일 | 근거 없음 n | 유도 | 2.6 |
| 전 화면(C6) | 레일 | 검사 불통과 n · 체험 불가 | 유도 | 4.4 · 4.5 |
| 전 화면(C5) | 판 배지 | 범위안 vN · 묶음 vN · 셋업 판 vN · 엔진 판 | 저장 | D2 · H2 · H4 · H6 · H7 |
| 전 화면(C5) | 판 배지 | 옛 판 가리킴 · 바뀐 자리 n | 유도 | 4.8 · BR-SET-05 |
| S1 | 내 구상 | 구상 원문 | 저장 | 1.1 · UC1 트리거 |
| S1 | 범위안(C3) | 볼 자리 · 포함 여부 · 이유 | 저장 | 1.2 |
| S1 | 범위안(C3) | 멈춤 기준 · 목적 다른 이름 · 확신 | 저장 | 1.2 · BR-SCH-01 |
| S1 | 범위안(C3) | 확인 건너뜀 · 사유 | 저장 | 1.3 · UC1 A1 · BR-SCH-04 |
| S1 | 차단(C4) | G1 문구 · 해제 주체 | 상수 | `gate_def` |
| S1 | 진행 패널 | 모은 수 | 유도 | 1.4 |
| S1 | 질문 | 확신 낮은 후보 · 목적 · 답(쓸모 있음/무관/모름) | 저장 | 1.4 · UC1 A2 |
| S2 | 서가 표 | 항목 이름 | 저장 | 2.1 |
| S2 | 서가 표 | 고름/탈락(진하게·연하게) | 유도 | 2.1 · D1 |
| S2 | 서가 표 | 탈락 이유 · 고른 이유 | 저장 | 1.4 · BR-SCH-03 |
| S2 | 서가 표 | 확신 배지(확인·추론·미확인·모델 기억) | 유도 | 2.1 · BR-EVD-04 |
| S2 | 서가 표 | 엇갈림 · 낮은 쪽 값 | 유도 | 2.1 · BR-EVD-05 |
| S2 | 서가 표 | 근거 칩 상태(확인됨·경로 끊김·못 봄) | 유도 | 2.4 · G2 · G3 |
| S2 | 서가 표 | 선택 체크 | 저장 | 2.6 |
| S2 | 보기 전환 | 범용/분야 고유 | 저장 | 2.1 · UC2 A2 |
| S2 | 표본 확인 | 표본 후보 · 맞음/아님 | 저장 | 2.1 · UC2 A1 |
| S2 | 숫자 증명 | 본 수 · 겹침 · 목록 밖 | 스냅 | 2.3 · BR-EVD-02 |
| S2 | 숫자 증명 | 추정 수 · 범위 하한·상한 | 스냅 | 2.3 |
| S2 | 숫자 증명 | 한계 문구 | 상수 | UC2 E3 |
| S2 | 순서도 | 들어옴 · 빠짐 · 골라짐 수 | 유도 | 2.2 |
| S2 | 못 본 곳 | 곳 · 이유(robots·속도) · 재수집 요청 상태 | 유도(곳·이유) · 저장(요청) | 1.4 · G3 |
| S2 | 추가분 표시 | 추가분 구분 | 유도 | 3.6 · UC3 기본흐름 6 |
| S2 | 개념 카드 진입 | 개념 수 | 유도 | 2.5 |
| C1 | 드로어 | 분야 · 검색어 · 사이트 · 페이지 · 연 시각 | 저장 | 2.4 · BR-EVD-01 |
| C1 | 드로어 | 판단 주체 · 판정 | 저장 | 1.4 · `judgement` |
| S3 | 개념 | 제목 · 쓰인 곳 | 저장 | 2.5 · UC4 기본흐름 1 |
| S3 | 본문 | 문단 · 문단별 확신 · 근거 | 저장 | 2.5 · BR-LRN-03 |
| S3 | 확인 문제 | 문제 · 선택지 | 저장 | 2.5 |
| S3 | 확인 문제 | 정오 | 유도 | UC4 기본흐름 4 |
| S4 | 입력 | 추가할 볼 곳 | 저장 | 3.1 · H3 |
| S4 | 범위안 차이 | 유지/추가 구분 | 유도 | 3.2 · BR-SCH-08 |
| S4 | 조사 방식 | "추가분만" 문구 | 상수 | BR-SCH-07 |
| S5 | 내 환경 카드 | 언어 · 프레임워크 · 의존성 | 저장 | 4.1 · Intent [핵심 데이터] 내 환경 카드 |
| S5 | 미리보기 | 부품 · 포함 체크 · 세 색 등급 | 저장 | 4.2 · 4.3 |
| S5 | 미리보기 | 부품 근거 칩 | 유도 | 4.2 · BR-SET-01 |
| S5 | 미리보기 | 띄워 보기 검사 결과(통과·불통과·사유) | 저장 | 4.4 · BR-SET-02 |
| S5 | 미리보기 | 관리·보안 점검 점수 | 저장 | 4.4 · Intent [핵심 파트너] 오픈소스 점검 자료 |
| S5 | 체험 | 체험 상태 · 열림까지 경과 | 저장(상태) · 유도(경과) | 4.5 · 4.6 |
| S5 | 체험 | 목표 1분 | 상수 | BR-SET-04 |
| S5 | 체험 | 부딪침 경고 | 저장 | 4.6 · UC5 E3 |
| S5 | 실행 줄 | 판 상태 · 도커 컴포즈 · 설계도 | 저장 | 4.7 · H6 |
| S5 | 갱신 제안 | 제안 · 바뀐 자리 n | 저장 · 유도 | 4.8 |
| S6-M | 겹친 지도 | 분류 자리 × 구성원 서가 조사함/가려짐 | 유도 | 5.2 · 5.1 |
| S6-M | 겹친 지도 | 빈 곳 · 가려진 서가 있음 | 유도 | 5.3 |
| S6-M | 구성원 표기 | 이름(마스킹) | 저장 + 마스킹 뷰 | SD_02 §12 |
| S6-M | 고른 빈 곳 | 공유 분야 부품 수 | 유도 | 5.4 |
| S6-M | 열람 요청 | 요청 상태 | 저장 | G7 해제 |
| S6-A | 정책 | 대상 · 볼 수 있는 사람 · 보관 기간 | 저장(보관 기간 값은 빈 칸) | 5.0 · BR-ORG-02 |
| S6-A | 열람 요청 | 요청자 · 대상 서가 · 처리 | 저장 | 5.0 [추론] |
| S0 | 현행 | 종류별 champion 판 | 저장 | H7 |
| S0 | 새 판 목록 | 판 · 종류 · 상태 | 저장 | 0.2 · 0.3 |
| S0 | 새 판 목록 | 관문 판정(통과·보류·불통과) | 스냅 | 0.2 |
| S0 | 채점표 | 범용 정답률 · 고유 정답률 · 과정 여섯 칸 · 쓴 양 · 잰 도메인 수 | 저장 | 0.1 · BR-OPS-05 |
| S0 | 승인 | 대상 · 승인/거절 | 저장 | 0.5 · 1.1 · G4 |
| S0 | 조작 | 멈춤 · 되돌림 · 재측정 기록 | 저장 | 0.4 · 0.6 |
| 전 화면(C4) | 차단 블록 | 게이트 ID · 문구 · 해제 주체 | 상수 | `gate_def` · SD_02 §11-1 규칙 4 |
| 전 화면(C4) | 차단 블록 | 차단 사유(대상별) · 요청 보냄 · 해제됨 | 저장 | `gate_event` |
| 에이전트(화면 없음) | 응답 | 진행 단계 · 쓴 양(검색 수·연 페이지·토큰) | 저장(단계) · 유도(쓴 양) | 1.6 · BR-AGT-03 |

### 2-2 저장/유도 판정 요약

전수 65행 — 저장 35 · 유도 18 · 저장/유도 혼합 4(못 본 곳 · 체험 · 갱신 제안 · 에이전트 응답) · 스냅(유도인데 저장) 3 · 상수 5. 저장 항목은 §5~§11 컬럼으로, 유도·스냅은 아래 2-3 표로 간다. 상수는 `gate_def`(게이트 문구·해제 주체)와 애플리케이션 상수(한계 문구·"추가분만"·1분 목표)로 둔다.

### 2-3 유도 속성 총괄표

| 유도 속성 | 산출식 | 입력 컬럼 | 산출 시점 | 구현 위치 | 저장 여부와 근거 |
|---|---|---|---|---|---|
| 고름/탈락 상태 | 후보의 마지막 `select`/`not_select` 사건 종류 | `research_event.event_kind, occurred_at, candidate_id` | 조회 시 | 뷰 `v_candidate_state` | 저장 안 함 — 원장 D1 |
| 확신 배지 | 출처 경로 있으면 확인 · 없고 origin=model_memory면 모델 기억 · 판정만 있으면 추론 · 그 외 미확인 | `source_path`, `candidate.origin`, `judgement` | 조회 시 | 뷰 `v_candidate_state` | 저장 안 함 |
| 엇갈림 · 낮은 쪽 값 | 후보별 판정 라벨 종류 수 > 1 → 엇갈림, 확신도 MIN | `judgement.label, confidence` | 조회 시 | 뷰 `v_candidate_state` | 저장 안 함 — BR-EVD-05 |
| 근거 칩 상태 | 경로 있음/없음/수집 차단 사건 있음 | `source_path`, `research_event` | 조회 시 | 뷰 `v_candidate_state` | 저장 안 함 |
| 못 본 곳 목록·n | `event_kind IN ('blocked_robots','blocked_rate')` | `research_event` | 조회 시 | 뷰 `v_unseen_place` | 저장 안 함 — G3 |
| 근거 없음 n | 선택 항목 중 출처 경로 없는 수 | `selection_item`, `source_path` | 조회 시 | 뷰 `v_gate_g2` | 저장 안 함 — G2 판정 지점 |
| 순서도 수 | 사건 종류별 COUNT(DISTINCT candidate) | `research_event` | 조회 시 | 뷰 `v_prisma_counts` | 저장 안 함 |
| 쓴 양 | 검색 사건 수 · 연 사건 수 · SUM(tokens_used) | `research_event` | 조회 시 | 뷰 `v_case_usage` | 저장 안 함 — BR-AGT-03 |
| 모은 수 | `collect` 사건 COUNT(DISTINCT candidate) | `research_event` | 조회 시 | 뷰 `v_prisma_counts` | 저장 안 함 |
| **본 수 · 겹침 · 목록 밖** | 묶음 판 범위 안 후보 수 / 다른 도구 결과와 item_key 일치 수 / 어느 목록에도 없는 수 | `candidate`, `other_tool_result` | 묶음 판 생성(1.7 · 3.5) | 애플리케이션 → `research_bundle` | **스냅 저장** — 고정 근거: 판본(H2·H4). 이후 사건이 늘어도 그 판의 증명은 바뀌면 안 된다. 재계산 금지 |
| **추정 수 · 범위** | 두 경로 포획-재포획 추정 [추론: 원천은 "두 경로가 함께 찾은 수로 추정"만 명시, 식과 구간 산정법은 자료 없음] | 위 세 값 | 묶음 판 생성 | 애플리케이션 → `research_bundle` | **스냅 저장** — 같은 근거 |
| 범위안 차이(유지/추가/제외) | vN과 base vN-1의 `scope_slot` 대조 | `scope_slot`, `scope_plan.base_scope_id` | 조회 시 | 뷰 `v_scope_diff` | 저장 안 함 — BR-SCH-08의 "차이"는 두 판이 모두 남아 있으므로 계산 가능 |
| 추가분 구분 | `candidate.first_scope_id` 가 현행 범위안인지 | `candidate`, `research_bundle` | 조회 시 | 애플리케이션 | 저장 안 함 |
| 개념 수 | COUNT(concept_card) | `concept_card` | 조회 시 | 애플리케이션 | 저장 안 함 |
| 정오 | chosen = answer_key | `quiz_attempt`, `quiz` | 조회 시 | 뷰 `v_quiz_result` | 저장 안 함 — `quiz` 는 생성 후 변경 금지 [추론] |
| 부품 근거 칩 | 부품 후보의 출처 경로 유무 | `setup_part`, `source_path` | 조회 시 | 뷰 `v_candidate_state` 재사용 | 저장 안 함 |
| 검사 불통과 n | 포함 부품 중 최신 검사 passed=false 수 | `setup_part`, `scan_result` | 조회 시 | 뷰 `v_gate_g5` | 저장 안 함 — G5 판정 지점 |
| 열림까지 경과 | browser_opened_at − requested_at | `trial_run` | 조회 시 | 애플리케이션 (구간 연산은 DBMS마다 다름) | 저장 안 함 |
| 바뀐 자리 n | COUNT(proposal_change) | `proposal_change` | 조회 시 | 애플리케이션 | 저장 안 함 |
| 옛 판 가리킴 | 참조 판의 status='superseded' | `scope_plan`, `setup_version` | 조회 시 | 애플리케이션 | 저장 안 함 |
| 서가 가려짐 | 정책 viewer_scope · 허용된 열람 요청 · 보관 기간 | `org_policy`, `shelf_access_request` | 조회 시 | 뷰 `v_shelf_visibility` | 저장 안 함 — G7 판정 지점. 보관 기간 값이 비어 있으면 만료 판정 안 함 |
| 빈 곳 · 가려진 서가 있음 | 분류 자리별 볼 수 있는 서가의 고른 후보 존재 여부 | `v_shelf_visibility`, `v_candidate_state` | 조회 시 | 뷰 `v_org_overlay` | 저장 안 함 |
| 공유 분야 부품 수 | 자리별 볼 수 있는 고른 후보 수 | 위와 같음 | 조회 시 | 뷰 `v_org_overlay` | 저장 안 함 |
| **관문 판정** | 채점표 대 기준(기준값 자료 없음) | `scorecard` | 0.2 | 파이프라인 → `engine_version.status` | **스냅 저장** — 고정 근거: 승격·보류 감사. 기준값이 원천에 없어 DB가 재계산할 수 없다 |

**같은 값 두 곳 계산 점검** — 숫자 증명은 애플리케이션이 묶음 생성 때 한 번만 계산하고 화면·에이전트 응답 모두 `research_bundle` 을 읽는다. 확신 배지·근거 칩은 `v_candidate_state` 한 곳, G2·G5·G7 판정은 각 게이트 뷰 한 곳이다. 중복 계산 0건.

---

## §3 영역 구분과 개념 모델

영역 경계는 **쓰기 주체와 생애주기**로 가른다.

| 영역 | 이름 | 쓰기 주체 | 생애주기 | 테이블 |
|:--:|---|---|---|---|
| A | 계정·조직 | 사용자 · 조직 관리자 | 계정·조직이 있는 동안 | app_user · organization · org_member · org_policy · shelf_access_request |
| B | 의뢰·범위안 | 사용자 · 에이전트 · 조사 엔진(확신 건너뜀) | 조사 건 단위, 판으로 누적 | taxonomy_slot · research_case · org_gap_request · scope_plan · scope_slot · human_intervention |
| C | 수집·사건 원장 | 조사 엔진(수집기·판정 모델) | 추가만(append-only), 보관 기간은 미정 | candidate · research_event · source_path · judgement · other_tool_result · research_bundle |
| D | 서가·선택·학습 | 사용자 · 조사 엔진(개념 글) | 묶음 판 단위 | selection · selection_item · concept_card · concept_usage · concept_paragraph · quiz · quiz_attempt |
| E | 셋업 | 사용자 · 셋업 구성기 · 실행 기반 | 셋업 판 단위, 체험 실행은 일시 | env_card · setup_version · setup_part · scan_result · trial_run · update_proposal · proposal_change |
| F | 엔진 판 운영 | MLOps 파이프라인 · 서비스 운영자 | 판 단위, 상시 | engine_version · champion · scorecard · approval_request · ops_action |
| G | 게이트 추적 | 각 게이트 판정 지점 · 해제 주체 | 추가만 | gate_def · gate_event |

@startuml
skinparam backgroundColor #F3F1EB
skinparam shadowing false
title 개념 모델 - 영역과 흐름
package "A 계정 조직" {
  rectangle "사용자\n조직 정책" as A
}
package "F 엔진 판 운영" {
  rectangle "엔진 판\nchampion" as F
}
package "B 의뢰 범위안" {
  rectangle "조사 건\n범위안 vN" as B
}
package "C 수집 사건 원장" {
  rectangle "후보\n사건\n출처 경로\n조사 묶음 vN" as C
}
package "D 서가 선택 학습" {
  rectangle "선택\n개념 카드" as D
}
package "E 셋업" {
  rectangle "셋업 판 vN\n부품 검사" as E
}
package "G 게이트 추적" {
  rectangle "gate_event" as G
}
A --> B : 의뢰한다
F --> B : 동작 판
B --> C : 범위로 모은다
C --> D : 묶음 판을 고른다
D --> E : 선택으로 구성한다
A ..> C : 서가 열람 정책
B ..> G
C ..> G
D ..> G
E ..> G
F ..> G
@enduml

---

## §4 전체 ERD

컬럼은 PK·FK·식별 컬럼만 보인다. 상세는 영역별 절.

@startuml
hide circle
skinparam backgroundColor #F3F1EB
skinparam shadowing false
skinparam linetype ortho
title 전체 ERD - FogMap
entity "app_user" as u {
  * user_id <<PK>>
}
entity "organization" as o {
  * org_id <<PK>>
}
entity "org_member" as om {
  * org_id <<FK>>
  * user_id <<FK>>
}
entity "engine_version" as ev {
  * engine_version_id <<PK>>
}
entity "research_case" as rc {
  * case_id <<PK>>
  --
  owner_user_id <<FK>>
  engine_version_id <<FK>>
  status
}
entity "scope_plan" as sp {
  * scope_id <<PK>>
  --
  case_id <<FK>>
  version_no
  base_scope_id <<FK>>
}
entity "candidate" as ca {
  * candidate_id <<PK>>
  --
  case_id <<FK>>
  slot_id <<FK>>
  first_scope_id <<FK>>
}
entity "research_event" as re {
  * event_id <<PK>>
  --
  case_id <<FK>>
  candidate_id <<FK>>
  event_kind
}
entity "source_path" as spth {
  * candidate_id <<FK>>
  * open_event_id <<FK>>
}
entity "research_bundle" as rb {
  * bundle_id <<PK>>
  --
  case_id <<FK>>
  version_no
  seen_count <<derived>>
}
entity "selection" as se {
  * selection_id <<PK>>
  --
  bundle_id <<FK>>
}
entity "setup_version" as sv {
  * setup_id <<PK>>
  --
  selection_id <<FK>>
  version_no
}
entity "setup_part" as spart {
  * setup_id <<FK>>
  * candidate_id <<FK>>
}
entity "gate_event" as ge {
  * gate_event_id <<PK>>
  --
  gate_id <<FK>>
  target_table
  target_id
}
u ||--o{ om
o ||--o{ om
u ||--o{ rc
ev ||--o{ rc
rc ||--|{ sp
rc ||--o{ ca
sp ||--o{ ca
rc ||--o{ re
ca ||--o{ re
ca ||--o{ spth
re ||--o{ spth
rc ||--o{ rb
rb ||--o{ se
se ||--o{ sv
sv ||--o{ spart
ca ||--o{ spart
rc ||--o{ ge
ge }o..o| ca : 다형 참조
@enduml

---

## §5 영역 A — 계정·조직

### 5-1 ERD

@startuml
hide circle
skinparam backgroundColor #F3F1EB
skinparam shadowing false
skinparam linetype ortho
title 영역 A ERD - 계정 조직
entity "app_user" as u {
  * user_id <<PK>>
  --
  * display_name
  * user_role
  * created_at
}
entity "organization" as o {
  * org_id <<PK>>
  --
  * org_name
}
entity "org_member" as om {
  * org_id <<FK>>
  * user_id <<FK>>
  --
  * member_role
}
entity "org_policy" as op {
  * org_id <<FK>>
  * target_kind
  --
  * viewer_scope
  retention_days
  updated_by <<FK>>
  * updated_at
}
entity "shelf_access_request" as sar {
  * request_id <<PK>>
  --
  * org_id <<FK>>
  * requester_id <<FK>>
  * owner_id <<FK>>
  * status
  decided_by <<FK>>
  * requested_at
  decided_at
}
o ||--o{ om
u ||--o{ om
o ||--o{ op
o ||--o{ sar
u ||--o{ sar
@enduml

### 5-2 엔티티 명세

| 엔티티 | 용도 | 핵심 컬럼 | 쓰기 주체 | 생애주기 |
|---|---|---|---|---|
| app_user | 사람 계정(사용자·운영자) | display_name(마스킹 뷰로만 노출) · user_role | 계정 등록(방식 자료 없음) | 계정 존속 |
| organization | 조직 | org_name | 자료 없음 — 확인 필요 | 조직 존속 |
| org_member | 구성원·관리자 소속 | member_role(member/admin) | 조직 관리자 | 소속 기간 |
| org_policy | S6-A 정책 표 | target_kind(shelf/env_card) · viewer_scope(org/self) · retention_days(빈 칸) | 조직 관리자 | 갱신 시 덮어씀, 변경 이력은 §16 감사 |
| shelf_access_request | G7 해제 요청·처리 | requester · owner · status · decided_by | 구성원(요청) · 조직 관리자(처리) | 처리 후 보존 |

### 5-3 핵심 컬럼 설계 판단

- **retention_days 를 NULL 허용으로 둔다.** 보관 기간 값이 원천에 없다(SD_01 U8). 값을 넣지 않은 동안 만료 판정은 하지 않으며, 이는 G7이 "권한" 축으로만 작동함을 뜻한다(§18 W3).
- **AI 에이전트는 `app_user` 에 두지 않는다.** 에이전트 인증 방식이 원천에 없고 화면도 없다. 의뢰 행에 `agent_client_label` 로만 남긴다(§6).
- **열람 요청을 별도 테이블로** — 정책(org_policy)은 조직 전체 규칙, 요청은 개인 단위 예외다. 섞으면 "왜 보이는가"를 답할 수 없다.

---

## §6 영역 B — 의뢰·범위안

### 6-1 ERD

@startuml
hide circle
skinparam backgroundColor #F3F1EB
skinparam shadowing false
skinparam linetype ortho
title 영역 B ERD - 의뢰 범위안
entity "taxonomy_slot" as ts {
  * slot_id <<PK>>
  --
  * slot_name
  parent_slot_id <<FK>>
}
entity "research_case" as rc {
  * case_id <<PK>>
  --
  * channel
  owner_user_id <<FK>>
  agent_client_label
  org_id <<FK>>
  * idea_text
  * status
  * irreversible
  * engine_version_id <<FK>>
  * created_at
}
entity "org_gap_request" as og {
  * gap_request_id <<PK>>
  --
  * org_id <<FK>>
  * member_id <<FK>>
  * slot_id <<FK>>
  * case_id <<FK>>
}
entity "scope_plan" as sp {
  * scope_id <<PK>>
  --
  * case_id <<FK>>
  * version_no
  base_scope_id <<FK>>
  * status
  * stop_criterion
  purpose_aliases
  * confidence_label
  approved_by_kind
  skip_reason
  fixed_at
}
entity "scope_slot" as ss {
  * scope_id <<FK>>
  * slot_id <<FK>>
  --
  * included
  * reason
}
entity "human_intervention" as hi {
  * hi_id <<PK>>
  --
  * case_id <<FK>>
  * kind
  candidate_id <<FK>>
  answer
  reason
  * occurred_at
}
ts ||--o{ ts
rc ||--|{ sp
sp |o--o{ sp
sp ||--|{ ss
ts ||--o{ ss
rc ||--o| og
ts ||--o{ og
rc ||--o{ hi
@enduml

### 6-2 엔티티 명세

| 엔티티 | 용도 | 핵심 컬럼 | 쓰기 주체 | 생애주기 |
|---|---|---|---|---|
| taxonomy_slot | 찾는 범위 지도의 자리(분류 체계) — 범위안·서가·조직 겹쳐 보기가 공유 | slot_name · parent_slot_id | 조사 엔진(공인된 틀에서 빌려 만들고 넓힘) | 누적 |
| research_case | 조사 건 하나(웹·에이전트·조직 빈 곳 의뢰 공통) | channel · idea_text · status · irreversible · engine_version_id | 1.1 | 건 종료까지, 이후 보존(미정) |
| org_gap_request | H1 빈 곳 의뢰 | org · member · slot · case | 조직 구성원(5.5) | 의뢰 시 1회 |
| scope_plan | 범위안 판 | version_no · base_scope_id · status · 멈춤 기준 · approved_by_kind · skip_reason | 조사 엔진(초안) · 사용자/에이전트(승인) · 엔진(건너뜀) | 판 고정 후 불변, 다음 판이 오면 superseded |
| scope_slot | 판별 볼 자리 · 포함 · 이유 | included · reason | 조사 엔진 · 사용자(고치기·추가) | 판과 같이 불변 |
| human_intervention | 사람 개입 기록 — 확인·건너뜀·질문 응답·표본 확인 | kind · answer · reason | 사용자 · 조사 엔진 | 추가만 |

### 6-3 핵심 컬럼 설계 판단

- **research_case.status 는 상태 머신이다.** 값: `scope_pending → researching → shelf ⇄ extra_scope_pending → extra_researching → shelf → selected → setup` · 어느 단계에서든 `aborted`(G4 거절). SD_02 2-4 조사 건 상태 전이와 1:1이며, 레일의 칸 상태는 이 컬럼 하나에서 읽는다. 전이 순서 검사는 다중 행·시점 의존이라 CHECK 불가 → 애플리케이션 책임(§15).
- **scope_plan 은 판본 고정.** `(case_id, version_no)` UNIQUE, `base_scope_id` 로 앞 판을 가리킨다. 차이는 저장하지 않고 `v_scope_diff` 로 계산(§2-3). 고정된 판의 `scope_slot` 변경 금지는 트리거가 필요하나 표준 SQL 트리거 문법이 DBMS마다 달라 애플리케이션 책임으로 둔다.
- **approved_by_kind = 'system_skip' 이면 skip_reason 필수** — BR-SCH-04를 CHECK 로 박는다. 건너뛴 사실은 `human_intervention(kind='scope_skip')` 에도 한 줄 남긴다(덜 묻는 판 측정 재료, Intent [핵심 데이터] 사람 개입 기록).
- **channel 별 필수 컬럼** — web·org_gap 은 owner_user_id 필수, agent 는 agent_client_label 필수. CHECK 로 고정.

---

## §7 영역 C — 수집·사건 원장

### 7-1 ERD

@startuml
hide circle
skinparam backgroundColor #F3F1EB
skinparam shadowing false
skinparam linetype ortho
title 영역 C ERD - 수집 사건 원장
entity "candidate" as ca {
  * candidate_id <<PK>>
  --
  * case_id <<FK>>
  * slot_id <<FK>>
  * first_scope_id <<FK>>
  * cand_name
  * origin
  * generality
  * item_key
  * created_at
}
entity "research_event" as re {
  * event_id <<PK>>
  --
  * case_id <<FK>>
  * scope_id <<FK>>
  candidate_id <<FK>>
  * event_kind
  field_label
  query_text
  site
  page_url
  title_line
  reason
  tokens_used
  * occurred_at
}
entity "source_path" as spth {
  * candidate_id <<FK>>
  * open_event_id <<FK>>
}
entity "judgement" as ju {
  * judgement_id <<PK>>
  --
  * candidate_id <<FK>>
  * judge_kind
  * label
  confidence
  engine_version_id <<FK>>
  * judged_at
}
entity "other_tool_result" as ot {
  * otr_id <<PK>>
  --
  * case_id <<FK>>
  * tool_alias
  * run_no
  * item_key
}
entity "research_bundle" as rb {
  * bundle_id <<PK>>
  --
  * case_id <<FK>>
  * version_no
  * scope_id <<FK>>
  * engine_version_id <<FK>>
  * seen_count <<derived>>
  * overlap_count <<derived>>
  * outside_count <<derived>>
  est_missing <<derived>>
  est_low <<derived>>
  est_high <<derived>>
  * created_at
}
ca ||--o{ re
ca ||--o{ spth
re ||--o{ spth
ca ||--o{ ju
@enduml

### 7-2 엔티티 명세

| 엔티티 | 용도 | 핵심 컬럼 | 쓰기 주체 | 생애주기 |
|---|---|---|---|---|
| candidate | 모은 후보(도구·데이터·방법론·개념 등) | slot · origin(search/model_memory/other_tool/reopen) · generality(general/domain) · item_key | 조사 엔진(1.4·1.5·3.4) | 추가만 |
| research_event | **사건 원장** — 검색·열기·모음·버림·고름·고르지 않음·다시 열기·수집 차단·다른 도구 대조 | event_kind · 분야/검색어/사이트/페이지 · 제목·한 줄 · reason · tokens_used | 조사 엔진 | 추가만, 수정·삭제 금지 |
| source_path | 후보 ↔ 그 후보를 확인한 `open` 사건 | (candidate_id, open_event_id) | 조사 엔진 | 추가만 |
| judgement | 판정 모델·언어 모델·사람의 판정 | judge_kind · label(use/irrelevant/unknown) · confidence | 판정 모델 · 사용자(A2 응답) | 추가만 |
| other_tool_result | 다른 AI 조사 도구가 같은 과제에서 찾은 것 | tool_alias(이름 가림) · run_no · item_key | 조사 엔진(1.5) | 추가만 |
| research_bundle | 조사 묶음 판(H2·H4) + 숫자 증명 스냅 | version_no · 세 숫자 · 추정 수·범위 | 조사 엔진(1.7·3.5) | 판 고정, 불변 |

### 7-3 핵심 컬럼 설계 판단

- **고름/탈락을 candidate 컬럼으로 두지 않는다.** 원장의 마지막 select/not_select 사건이 상태다(D1). 다시 열어 건진 경우(reopen 후 select)도 원장 순서로 자연히 반영된다.
- **출처 경로는 사건을 가리킨다.** 분야→검색어→사이트→페이지가 `research_event` 의 field_label·query_text·site·page_url 에 있으므로 `source_path` 는 키 둘만 가진다. 경로 문자열을 복사해 두면 원장과 어긋날 수 있다.
- **`source_path.open_event_id` 가 `event_kind='open'` 인 사건이어야 한다** — 다른 테이블 값에 걸린 조건이라 CHECK 불가. 애플리케이션 + 주기 점검 쿼리(§15-3 Q1).
- **원문 컬럼이 없다.** `title_line` 은 제목·한 줄까지만(D7 · BR-SCH-05). 본문 컬럼을 만들지 않는 것이 X1·X2 경계의 데이터 표현이다.
- **research_bundle 의 숫자는 스냅이다.** 묶음 판이 생기는 순간 애플리케이션이 한 번 계산해 넣고 이후 갱신하지 않는다. 추정 식이 원천에 없으므로 `est_*` 는 NULL 허용(§18 W4).
- **judgement.engine_version_id** — 판정이 어느 판에서 나왔는지 남겨야 P0 관문의 "덜 묻는 판" 비교와 엇갈림 원인을 추적할 수 있다(SD_01 3-3).

---

## §8 영역 D — 서가·선택·학습

### 8-1 ERD

@startuml
hide circle
skinparam backgroundColor #F3F1EB
skinparam shadowing false
skinparam linetype ortho
title 영역 D ERD - 서가 선택 학습
entity "selection" as se {
  * selection_id <<PK>>
  --
  * case_id <<FK>>
  * bundle_id <<FK>>
  * status
  confirmed_at
}
entity "selection_item" as si {
  * selection_id <<FK>>
  * candidate_id <<FK>>
}
entity "concept_card" as cc {
  * concept_id <<PK>>
  --
  * case_id <<FK>>
  * title
}
entity "concept_usage" as cu {
  * concept_id <<FK>>
  * candidate_id <<FK>>
}
entity "concept_paragraph" as cp {
  * concept_id <<FK>>
  * seq
  --
  * body
  * confidence_label
  evidence_event_id <<FK>>
}
entity "quiz" as qz {
  * quiz_id <<PK>>
  --
  * concept_id <<FK>>
  * question
  * choices
  * answer_key
}
entity "quiz_attempt" as qa {
  * attempt_id <<PK>>
  --
  * quiz_id <<FK>>
  * user_id <<FK>>
  * chosen
  * attempted_at
}
se ||--|{ si
cc ||--o{ cu
cc ||--|{ cp
cc ||--|| qz
qz ||--o{ qa
@enduml

### 8-2 엔티티 명세

| 엔티티 | 용도 | 핵심 컬럼 | 쓰기 주체 | 생애주기 |
|---|---|---|---|---|
| selection | 선택 결과(H5) | bundle_id(기준 묶음 판) · status(draft/confirmed) | 사용자(2.6·2.7) | 확정 후 불변 |
| selection_item | 고른 후보 | (selection_id, candidate_id) | 사용자 | 확정 후 불변 |
| concept_card | 개념 카드 | title | 조사 엔진(2.5) | 묶음 판과 함께 |
| concept_usage | 개념이 쓰인 서가 항목 | (concept_id, candidate_id) | 조사 엔진 | 같음 |
| concept_paragraph | 이어지는 글 문단 | seq · body · confidence_label · evidence_event_id | 조사 엔진 | 같음 |
| quiz | 확인 문제 하나 | question · choices · answer_key | 조사 엔진 | 생성 후 변경 금지 [추론] |
| quiz_attempt | 풀이 결과(UC4 사후조건) | chosen · attempted_at | 사용자 | 추가만 |

### 8-3 핵심 컬럼 설계 판단

- **selection.bundle_id 가 기준 묶음 판이다.** P3로 묶음 판이 올라가면 기존 선택은 "옛 판 가리킴"이 되고(H5 무효 조건 [추론]), 새 판에서 다시 확정한다.
- **G2는 확정 시점에만 막는다.** 초안 단계에서는 근거 없는 항목이 들어올 수 있어야 차단 블록(C4)을 보여 줄 수 있다. 확정 전환은 `v_gate_g2` 가 0행일 때만 허용 — 다중 행 조건이라 애플리케이션 책임(§13).
- **문단 확신이 'verified' 면 evidence_event_id 필수** — BR-LRN-03을 CHECK 로.
- **quiz 는 개념 카드당 하나** — `UNIQUE(concept_id)`. 원천 "확인 문제 하나"(Intent [가치제안] 쉽게 익히는 개념).
- **정오를 저장하지 않는다** — chosen 과 answer_key 로 유도(§2-3).
- **표본 확인(UC2 A1)** 은 별도 테이블 없이 `human_intervention(kind='sample_check', candidate_id, answer)` 에 둔다.

---

## §9 영역 E — 셋업

### 9-1 ERD

@startuml
hide circle
skinparam backgroundColor #F3F1EB
skinparam shadowing false
skinparam linetype ortho
title 영역 E ERD - 셋업
entity "env_card" as ec {
  * env_card_id <<PK>>
  --
  * user_id <<FK>>
  * language
  framework
  dependencies
  * updated_at
}
entity "setup_version" as sv {
  * setup_id <<PK>>
  --
  * case_id <<FK>>
  * selection_id <<FK>>
  * env_card_id <<FK>>
  * version_no
  base_setup_id <<FK>>
  * status
  compose_ref
  blueprint_ref
  fixed_at
}
entity "setup_part" as spart {
  * setup_id <<FK>>
  * candidate_id <<FK>>
  --
  * grade
  * included
  conflict_warning
}
entity "scan_result" as sr {
  * scan_id <<PK>>
  --
  * setup_id <<FK>>
  * candidate_id <<FK>>
  sbom_ref
  maint_score
  * vuln_found
  * passed
  fail_reason
  * scanned_at
}
entity "trial_run" as tr {
  * trial_id <<PK>>
  --
  * setup_id <<FK>>
  * status
  * requested_at
  browser_opened_at
  stopped_at
}
entity "update_proposal" as up {
  * proposal_id <<PK>>
  --
  * setup_id <<FK>>
  * reason
  * status
  new_setup_id <<FK>>
}
entity "proposal_change" as pc {
  * proposal_id <<FK>>
  * slot_id <<FK>>
  --
  old_candidate_id <<FK>>
  new_candidate_id <<FK>>
}
ec ||--o{ sv
sv |o--o{ sv
sv ||--|{ spart
spart ||--o{ sr
sv ||--o{ tr
sv ||--o{ up
up ||--|{ pc
@enduml

### 9-2 엔티티 명세

| 엔티티 | 용도 | 핵심 컬럼 | 쓰기 주체 | 생애주기 |
|---|---|---|---|---|
| env_card | 내 환경 카드 | language · framework · dependencies | 사용자 | 갱신 시 덮어씀 [추론], 보관 기간 미정 |
| setup_version | 셋업 판(H6) — 설계도·도커 컴포즈 참조 | version_no · base_setup_id · status · compose_ref · blueprint_ref | 셋업 구성기 | 고정 후 불변 |
| setup_part | 판의 부품과 등급·포함 | grade(required/recommended/optional) · included · conflict_warning | 셋업 구성기 · 사용자(체크) | 고정 전까지 수정 |
| scan_result | 띄워 보기 검사(SBOM·취약점·점검 점수) | sbom_ref · maint_score · vuln_found · passed · fail_reason | 셋업 구성기 | 추가만 |
| trial_run | 체험 실행 | status · requested_at · browser_opened_at | 실행 기반 | 일시 — 내린 뒤 기록만 |
| update_proposal | 갱신 제안 | reason · status · new_setup_id | 셋업 구성기 · 사용자(수락) | 처리 후 보존 |
| proposal_change | 바뀌는 자리 | slot · 옛/새 후보 | 셋업 구성기 | 제안과 함께 |

### 9-3 핵심 컬럼 설계 판단

- **설계도·도커 컴포즈는 참조(`*_ref`)만 둔다.** 원천은 "설계도는 작은 글 파일"(Intent [비용] 인프라 운영)이라 하지만 저장 위치(파일 저장소)는 자료 없음 — 확인 필요. 판 고정 시 두 참조가 모두 있어야 한다(CHECK).
- **검사 결과는 부품 단위 이력.** `(setup_id, candidate_id)` 로 `setup_part` 를 FK 참조한다. G5 판정은 포함 부품의 **최신** 검사만 본다(`v_gate_g5`).
- **vuln_found = TRUE 면 passed = FALSE** — BR-SET-02 를 CHECK 로. 반대로 passed=FALSE 면 fail_reason 필수.
- **trial_run.status 에 막힘 두 종류(blocked_resource · blocked_vuln)** — G6 단일 판정 지점. 체험 제한값(시간·자원)은 원천에 없어 컬럼을 두지 않고 §18 W6.
- **update_proposal 수락 ↔ new_setup_id** — CHECK 로 맞물린다. 이전 판은 status='superseded' 로 보존(BR-SET-05).

---

## §10 영역 F — 엔진 판 운영

### 10-1 ERD

@startuml
hide circle
skinparam backgroundColor #F3F1EB
skinparam shadowing false
skinparam linetype ortho
title 영역 F ERD - 엔진 판 운영
entity "engine_version" as ev {
  * engine_version_id <<PK>>
  --
  * kind
  * version_label
  * status <<derived>>
  * irreversible
  base_version_id <<FK>>
  * created_at
}
entity "champion" as ch {
  * kind <<PK>>
  --
  * engine_version_id <<FK>>
  * since_at
}
entity "scorecard" as sc {
  * engine_version_id <<PK>>
  --
  general_acc
  domain_acc
  process_scores
  usage_cost
  * domains_measured
  * domains_total
  * baseline_compared
  * scored_at
}
entity "approval_request" as ar {
  * approval_id <<PK>>
  --
  * target_kind
  engine_version_id <<FK>>
  case_id <<FK>>
  * status
  decided_by <<FK>>
  * requested_at
  decided_at
}
entity "ops_action" as oa {
  * action_id <<PK>>
  --
  * engine_version_id <<FK>>
  * action_kind
  actor_user_id <<FK>>
  reason
  * acted_at
}
ev ||--o| sc
ev ||--o{ ch
ev ||--o{ ar
ev ||--o{ oa
ev |o--o{ ev
@enduml

### 10-2 엔티티 명세

| 엔티티 | 용도 | 핵심 컬럼 | 쓰기 주체 | 생애주기 |
|---|---|---|---|---|
| engine_version | 조사 엔진·판정 모델의 판 | kind(engine/judge_model) · status · irreversible | MLOps 파이프라인 | 판 단위 영구 |
| champion | 종류별 현행 판(H7) | kind PK · engine_version_id | 파이프라인(승격·되돌림) · 운영자(직접 되돌림) | 교체 시 갱신, 이력은 ops_action |
| scorecard | 채점표(도구 이름 가림) | 범용·고유 정답률 · 과정 여섯 칸 · 쓴 양 · 잰 도메인 수 | 평가 하네스 | 판당 1행 |
| approval_request | G4 승인(승격 · 에이전트 위임 건) | target_kind · 배타 참조 · status | 파이프라인·조사 엔진(요청) · 운영자(처리) | 처리 후 보존 |
| ops_action | 멈춤·직접 되돌림·자동 되돌림·재측정·승격 | action_kind · actor_user_id | 운영자 · 파이프라인 | 추가만 |

### 10-3 핵심 컬럼 설계 판단

- **champion 을 별도 테이블로** — `engine_version.is_champion` 플래그로 두면 "종류별 정확히 하나"를 부분 UNIQUE 인덱스로만 막을 수 있는데 이는 표준이 아니다. `champion(kind PK)` 이면 PK가 그 규칙을 강제한다.
- **status 는 스냅(유도인데 저장)** — 관문 판정 기준값이 원천에 없어 DB가 재계산할 수 없고(§2-3), 승격·보류 감사의 근거로 그 시점 판정을 고정해야 한다. 값: scored · held(G8) · failed(G9) · passed · awaiting_approval(G4) · promoted · stopped(A1) · rolled_back(G9·A2) · aborted(G4 거절).
- **G8 보조 검사** — 판정은 파이프라인이 하지만, `scorecard` 에 NULL 지표가 있거나 `domains_measured < domains_total` 이면 `held` 외의 상태로 갈 수 없음을 `v_gate_g8` 로 점검한다(BR-OPS-02).
- **process_scores 는 문자열 하나** — "과정 여섯 칸"의 칸 이름이 원천에 없다. 이름이 확정되면 6개 컬럼으로 분해한다(§18 W7).
- **approval_request 는 배타 아크** — 대상이 판 또는 조사 건 중 정확히 하나. CHECK 로 강제하고 두 FK 를 모두 건다(다형 참조를 피함).

---

## §11 영역 G — 게이트 추적

### 11-1 ERD

@startuml
hide circle
skinparam backgroundColor #F3F1EB
skinparam shadowing false
skinparam linetype ortho
title 영역 G ERD - 게이트 추적
entity "gate_def" as gd {
  * gate_id <<PK>>
  --
  * gate_name
  * block_message
  * release_subject
}
entity "gate_event" as ge {
  * gate_event_id <<PK>>
  --
  * gate_id <<FK>>
  case_id <<FK>>
  * target_table
  * target_id
  * status
  * reason
  requested_by <<FK>>
  released_by <<FK>>
  release_kind
  * occurred_at
  released_at
}
entity "research_case" as rc {
  * case_id <<PK>>
}
entity "candidate" as ca {
  * candidate_id <<PK>>
}
entity "setup_part" as spart {
  * setup_id
  * candidate_id
}
gd ||--o{ ge
rc ||--o{ ge
ge }o..o| ca : target_table candidate
ge }o..o| spart : target_table setup_part
@enduml

### 11-2 엔티티 명세

| 엔티티 | 용도 | 핵심 컬럼 | 쓰기 주체 | 생애주기 |
|---|---|---|---|---|
| gate_def | 게이트 9건 정의 — 문구·해제 주체(상수) | gate_id · block_message · release_subject | 설계 시 적재 | 고정 |
| gate_event | 차단 발생 · 해제 요청 · 해제 이력 | gate_id · 대상(target_table, target_id) · status · release_kind | 게이트 판정 지점 · 해제 주체 | 추가 후 상태만 전진 |

### 11-3 핵심 컬럼 설계 판단

- **block_message 를 테이블 상수로** — SD_02 §11-1 규칙 4(두 화면에 걸친 게이트의 문구 동일)를 데이터 한 곳에서 보장한다. 비활성 버튼 hover 문구도 여기서 읽는다(규칙 2).
- **대상은 다형 참조** — 게이트마다 대상이 다르다(범위안·후보·선택 항목·부품·체험·서가·판). FK 를 걸 수 없으므로 `target_table` 을 CHECK 로 닫힌 목록에 묶고 주기 점검 쿼리(§15-3 Q2)를 둔다. 복합 키 대상(`setup_part`)은 `target_id` 에 setup_id, 보조 키는 reason 에 남긴다 [추론].
- **release_kind** — self(본인 해제) · other(요청 후 타인 해제) · system(시스템 해제, G1 확신 건너뜀·G9 다음 판). SD_02 U6 "남이 푸는 문은 요청으로만"을 `status='release_requested'` → 타인 `released_by` 로 데이터에 남긴다.

---

## §12 근거 역추적 구현

"화면의 이 숫자·이 칩이 어디서 왔는가"를 세 경로로 설계한다.

@startuml
skinparam backgroundColor #F3F1EB
skinparam shadowing false
title 근거 역추적 경로 - 화면에서 원장까지
rectangle "S2 서가 표\n확신 배지 확인" as A1
rectangle "C1 드로어\n분야 검색어 사이트 페이지" as A2
rectangle "S5 부품 근거 칩" as B1
rectangle "S2 숫자 증명\n본 수 214" as C1
rectangle "source_path" as SP
rectangle "research_event\nevent_kind open" as RE
rectangle "selection_item\nsetup_part" as SI
rectangle "research_bundle\nseen_count 스냅" as RB
rectangle "candidate\nfirst_scope_id" as CA
rectangle "scope_plan vN" as SC
A1 --> SP : 경로 1
SP --> RE
RE --> A2
B1 --> SI : 경로 2
SI --> SP
C1 --> RB : 경로 3
RB --> SC
SC --> CA : 판 범위 안 후보 재집계
@enduml

**경로 1 — 서가 항목의 근거 칩 → 출처 경로(분야→검색어→사이트→페이지)**

```sql
SELECT c.candidate_id, c.cand_name,
       e.field_label, e.query_text, e.site, e.page_url, e.occurred_at AS opened_at
FROM candidate c
JOIN source_path p   ON p.candidate_id = c.candidate_id
JOIN research_event e ON e.event_id = p.open_event_id
WHERE c.case_id = :case_id
  AND c.candidate_id = :candidate_id
  AND e.event_kind = 'open';
```

**경로 2 — 셋업 부품 → 선택 → 출처 경로 + 고른 이유 + 검사 결과 (BR-SET-01)**

```sql
SELECT sp.setup_id, sp.candidate_id, sp.grade,
       ev.query_text, ev.site, ev.page_url,
       sel_ev.reason AS chosen_reason,
       sr.passed, sr.fail_reason, sr.scanned_at
FROM setup_part sp
JOIN setup_version sv   ON sv.setup_id = sp.setup_id
JOIN selection_item si  ON si.selection_id = sv.selection_id AND si.candidate_id = sp.candidate_id
JOIN source_path p      ON p.candidate_id = sp.candidate_id
JOIN research_event ev  ON ev.event_id = p.open_event_id
LEFT JOIN research_event sel_ev
       ON sel_ev.candidate_id = sp.candidate_id AND sel_ev.event_kind = 'select'
LEFT JOIN scan_result sr
       ON sr.setup_id = sp.setup_id AND sr.candidate_id = sp.candidate_id
WHERE sp.setup_id = :setup_id;
```

**경로 3 — 숫자 증명 스냅 → 그 판의 범위안 → 범위 안 후보 재집계(감사용 대조)**

```sql
SELECT b.bundle_id, b.version_no, b.seen_count AS snap_seen,
       COUNT(DISTINCT c.candidate_id) AS recount_seen
FROM research_bundle b
JOIN scope_plan s  ON s.scope_id = b.scope_id
JOIN scope_slot ss ON ss.scope_id = s.scope_id AND ss.included = TRUE
JOIN candidate c   ON c.case_id = b.case_id AND c.slot_id = ss.slot_id
                  AND c.created_at <= b.created_at
WHERE b.bundle_id = :bundle_id
GROUP BY b.bundle_id, b.version_no, b.seen_count;
```

경로 3은 스냅을 **재계산해 덮어쓰기 위한 것이 아니라** 스냅이 원장과 맞는지 감사하기 위한 것이다. 차이가 나면 묶음 생성 로직 결함으로 보고한다.

---

## §13 게이트의 데이터 표현

| 게이트 | 판정 근거 데이터 | 판정 지점(단일) | 차단 구현 | 해제 기록 |
|:--:|---|---|---|---|
| G1 | `scope_plan.status`, `approved_by_kind`, `skip_reason` | 뷰 `v_gate_g1` (조사 건의 현행 범위안이 fixed 인가) | 앱: `v_gate_g1.open=FALSE` 면 `research_case.status` 를 researching/extra_researching 으로 못 바꿈. CHECK: system_skip 이면 skip_reason 필수 | `gate_event(G1, target_table='scope_plan')` released · release_kind self(사용자)/other(에이전트)/system(건너뜀) + `human_intervention` |
| G2 | `selection_item`, `source_path` | 뷰 `v_gate_g2` (경로 없는 선택 항목 목록) | 앱: 행이 있으면 `selection.status='confirmed'` 거부. 후보 단위 원장: 1.4의 E1은 `research_event(not_select, reason)` | `gate_event(G2, 'selection_item')` released — 항목 삭제(self) 또는 경로 추가(system) |
| G3 | `research_event.event_kind IN ('blocked_robots','blocked_rate')` | 뷰 `v_unseen_place` | 수집기: 해당 곳에 `collect`·`open` 사건을 만들지 않음. CHECK: blocked 사건은 site·reason 필수 | `gate_event(G3, 'research_event')` release_requested(사용자 재수집 요청) → released(system, 재수집 성공) |
| G4 | `research_case.irreversible`, `engine_version.irreversible`, `approval_request.status` | 컬럼 `approval_request.status` | 앱: approved 행 없이는 case status 전진·engine status promoted 전이 거부 | `approval_request` decided_by · decided_at + `gate_event(G4)` released(other) |
| G5 | `setup_part.included`, `scan_result.passed`(최신) | 뷰 `v_gate_g5` | 앱: 행이 있으면 trial_run 생성·setup_version 고정 거부. CHECK: vuln_found → passed=FALSE | `gate_event(G5, 'setup_part')` released(self — 부품 빼기) |
| G6 | `trial_run.status IN ('blocked_resource','blocked_vuln')` | 컬럼 `trial_run.status` | 실행 기반이 상태를 막힘으로 기록, 앱은 체험 버튼 비활성 · 내려받기 허용 | `gate_event(G6, 'trial_run')` released(self — 내려받기 우회) |
| G7 | `org_policy.viewer_scope`, `shelf_access_request.status`, `org_member` | 뷰 `v_shelf_visibility` (→ `v_gate_g7`) | 겹친 지도 뷰가 visible=FALSE 서가를 제외 | `shelf_access_request` granted + `gate_event(G7, 'shelf_access_request')` released(other) |
| G8 | `scorecard` NULL 지표 · `domains_measured < domains_total` | 뷰 `v_gate_g8` | 앱·파이프라인: 행이 있으면 status 를 held 외로 못 바꿈 | `ops_action(remeasure)` + `gate_event(G8, 'engine_version')` released(system) |
| G9 | `engine_version.status IN ('failed','rolled_back')`, `ops_action(auto_rollback)` | 컬럼 `engine_version.status` | 파이프라인: champion 교체 금지/복귀 | `champion` 갱신 + `ops_action` + `gate_event(G9)` released(system 다음 판 · other 운영자 직접 되돌림) |

**판정 단일 지점 원칙** — 화면·에이전트 응답·파이프라인 모두 위 "판정 지점"만 읽는다. 게이트별로 다른 곳에서 같은 조건을 다시 짜지 않는다. `gate_event` 는 판정 결과의 **기록**이지 판정 자체가 아니다(기록이 누락돼도 판정은 뷰가 한다).

**CHECK 로 못 막는 이유** — G1·G2·G4·G5·G8 은 모두 "다른 행(또는 다른 테이블)의 상태에 따라 이 행의 전이를 막는" 다중 행 조건이다. 표준 SQL 의 `CREATE ASSERTION` 은 주요 DBMS가 지원하지 않고, 트리거 문법은 DBMS마다 달라 이 DDL 에 싣지 않았다. **애플리케이션이 상태 전이 직전에 해당 게이트 뷰를 같은 트랜잭션에서 읽는다**(§15-2).

---

## §14 IPO·UI 대 테이블 사상

### 14-1 IPO 단계 → 테이블

| IPO | Output | 테이블(쓰기) |
|:--:|---|---|
| 0.1 | 채점표 | scorecard |
| 0.2 | 판정 | engine_version.status · gate_event(G8·G9) |
| 0.3~0.4 | 승격 알림 · 멈춤 | ops_action(stop) |
| 0.5 | champion 판 | approval_request · champion · ops_action(promote) |
| 0.6 | 승격·복귀 기록 | ops_action(auto_rollback · manual_rollback) · champion |
| 1.1 | 조사 요청 | research_case · org_gap_request · approval_request(G4) |
| 1.2 | 범위안 초안 | scope_plan(draft) · scope_slot · taxonomy_slot |
| 1.3 | 고정 범위안 | scope_plan(fixed) · human_intervention · gate_event(G1) |
| 1.4 | 후보·판정·사건 | candidate · research_event · source_path · judgement · human_intervention(A2) · gate_event(G2·G3) |
| 1.5 | 보완 후보 | other_tool_result · research_event(compare · reopen) · candidate |
| 1.6 | 상태 응답 | (읽기) research_case.status · v_case_usage |
| 1.7 | 조사 묶음(H2) | research_bundle · research_case.status |
| 2.1~2.4 | 서가 · 순서도 · 숫자 증명 · 출처 | (읽기) v_candidate_state · v_prisma_counts · research_bundle · 경로 1 · human_intervention(A1 표본) |
| 2.5 | 풀이 결과 | concept_card · concept_usage · concept_paragraph · quiz · quiz_attempt |
| 2.6~2.7 | 선택 결과(H5) | selection · selection_item · gate_event(G2) |
| 3.1~3.3 | 범위안 vN+1 | scope_plan · scope_slot · gate_event(G1) |
| 3.4~3.5 | 갱신 묶음(H4) | candidate · research_event · research_bundle |
| 4.1~4.3 | 셋업 초안·조정 | env_card · setup_version(draft) · setup_part |
| 4.4 | 검사 결과 | scan_result · gate_event(G5) |
| 4.5~4.6 | 체험 환경 | trial_run · gate_event(G6) · setup_part.conflict_warning |
| 4.7 | 셋업 판(H6) | setup_version(fixed) |
| 4.8 | 갱신 제안 | update_proposal · proposal_change · setup_version |
| 5.0 | 조직 정책 | org_policy · shelf_access_request |
| 5.1~5.4 | 겹친 지도 · 빈 곳 | (읽기) v_shelf_visibility · v_org_overlay · gate_event(G7) |
| 5.5~5.6 | 빈 곳 의뢰(H1) | org_gap_request · research_case(channel='org_gap') |

### 14-2 UI 컴포넌트 → 테이블

| 컴포넌트·화면 | 읽는 곳 | 쓰는 곳 |
|---|---|---|
| C1 근거 칩·드로어 | v_candidate_state · source_path · research_event · judgement | — |
| C2 확신 배지 | v_candidate_state · concept_paragraph.confidence_label · scope_plan.confidence_label | — |
| C3 범위안 카드 | scope_plan · scope_slot · v_scope_diff | scope_plan · scope_slot · human_intervention |
| C4 게이트 차단 블록 | gate_def · 각 게이트 판정 지점 · gate_event | gate_event(요청) · shelf_access_request |
| C5 판 배지 | scope_plan · research_bundle · setup_version · champion | — |
| C6 진행 레일 | research_case.status · v_unseen_place · v_gate_g2 · v_gate_g5 · trial_run | — |
| S0 운영 콘솔 | engine_version · scorecard · champion · approval_request · v_gate_g8 | approval_request · ops_action |
| S6-A 관리자 뷰 | org_policy · shelf_access_request · v_user_masked | org_policy · shelf_access_request |

### 14-3 UC 사후조건 → 컬럼 변화

| UC | 사후조건 | 컬럼 변화 |
|:--:|---|---|
| UC1 | 범위안·멈춤 기준 고정, 사건·사람 개입 기록 | scope_plan.status→fixed · stop_criterion · fixed_at / research_event INSERT / human_intervention INSERT |
| UC2 | 고른 결과 기록, 열람 기록 [추론] | selection.status→confirmed · confirmed_at / selection_item INSERT. **열람 기록은 표시 항목이 없어 컬럼을 만들지 않았다**(§18 W8) |
| UC3 | 바뀐 범위안 차이 기록, 추가분 합침 | scope_plan INSERT(version_no+1, base_scope_id) · 이전 판 status→superseded / research_bundle INSERT |
| UC4 | 풀이 결과 | quiz_attempt INSERT |
| UC5 | 셋업 판 고정·설계도 저장, 체험 팟 내림 | setup_version.status→fixed · compose_ref · blueprint_ref · fixed_at / trial_run.status→stopped · stopped_at |
| UC6 | 결과·고른 이유 전달, 쓴 양 기록 | research_event(tokens_used) INSERT — 쓴 양은 v_case_usage 로 유도. 전달 사실 기록 [추론]은 표시 항목이 없어 컬럼 없음(§18 W8) |
| UC7 | 빈 곳 의뢰 생성 또는 부품 재사용 | org_gap_request INSERT · research_case INSERT / 재사용은 기록 컬럼 없음(§18 W8) |
| UC8 | champion 승격 또는 보류·복귀 기록 | engine_version.status · champion.engine_version_id · ops_action INSERT |

---

## §15 무결성 제약과 인덱스

### 15-1 업무규칙 → 제약 (BR 35건 전건)

| BR | 내용(요약) | 강제 위치 | 구현 |
|---|---|---|---|
| BR-SCH-01 | 범위안 시작 시 고정·차이·멈춤 기준 기록 | CHECK + UNIQUE + 앱 | `chk_scope_fixed` (fixed → fixed_at·approved_by_kind) · `stop_criterion NOT NULL` · `uq_scope_version` · 고정 판 수정 금지는 앱 |
| BR-SCH-02 | 열어 본 쪽이 붙어야만 고름 | 뷰 + 앱 | `v_gate_g2` · source_path→open 사건 검사 Q1 |
| BR-SCH-03 | 사건마다 이유 기록 | CHECK | `chk_event_reason` (discard·select·not_select·blocked → reason NOT NULL) |
| BR-SCH-04 | 건너뛰면 사실·이유 기록 | CHECK | `chk_scope_skip_reason` · `chk_hi_skip_reason`. "묻지 않은 실수 기준 이하"는 기준값 자료 없음 → P0 관문(앱) |
| BR-SCH-05 | 제목·한 줄, 출처, robots·속도 | 스키마 + CHECK + 앱 | 본문 컬럼 없음 · `chk_event_blocked_site` · 준수 자체는 수집기(앱) |
| BR-SCH-06 | 처음 보는 분야는 확인된 것만으로 넓힘 | 앱 | 볼 곳 목록 확장은 엔진 로직 — 데이터로 표현할 판정 기준 자료 없음 |
| BR-SCH-07 | 확인 뒤 추가분만 조사 | 뷰 + 앱 | `v_gate_g1` · 추가분은 `candidate.first_scope_id` |
| BR-SCH-08 | 범위안 변경은 차이로 | FK + 뷰 | `base_scope_id` FK · `v_scope_diff` |
| BR-SCH-09 | 넓게는 얕게·분야 부품 재사용 | 앱 | 비용 정책 — 데이터 제약 아님 |
| BR-EVD-01 | 고른 것은 모두 경로 보유 | 뷰 + 앱 | `v_gate_g2` (확정 전이 거부) |
| BR-EVD-02 | 세 숫자 + 추정 수(범위·한계) | CHECK | `chk_bundle_counts` (음수 금지 · overlap≤seen · outside≤seen · est_low≤est_high) |
| BR-EVD-03 | 탈락도 이유와 함께 다 보임 | CHECK + 뷰 | `chk_event_reason` · `v_candidate_state` 가 필터 없이 전 후보 반환 |
| BR-EVD-04 | 확인/추론/미확인 표시 | 뷰 + CHECK | `v_candidate_state.confidence_badge` · `chk_*_confidence` 코드 목록 |
| BR-EVD-05 | 엇갈림은 낮은 쪽 | 뷰 | `v_candidate_state.disagree · min_confidence` |
| BR-LRN-01 | 이어지는 글 + 확인 문제 하나 | UNIQUE | `uq_quiz_concept` |
| BR-LRN-02 | 이해를 함께 쌓음 | 스키마 | quiz_attempt 기록 — 제약 없음 |
| BR-LRN-03 | 개념 문단에도 확신 표시 | CHECK | `chk_para_verified_evidence` |
| BR-SET-01 | 부품마다 출처·이유·검사 결과 | FK + 경로 2 | `fk_scan_part` · 경로 2 SQL |
| BR-SET-02 | CT 통과만 배포, SBOM·취약점 검사 | CHECK + 뷰 + 앱 | `chk_scan_vuln` · `chk_scan_fail_reason` · `v_gate_g5` |
| BR-SET-03 | 체험 시간·자원 제한, 안 쓰면 내림 | CHECK + 앱 | `chk_trial_stopped` · 제한값 자료 없음 → 실행 기반(앱) |
| BR-SET-04 | 1분 안 목표 | 앱 | 목표치 상수 — 위반이 차단 사유가 아니므로 제약 아님 |
| BR-SET-05 | 판 고정·바뀐 자리만 제안 | CHECK + UNIQUE | `chk_setup_fixed` · `uq_setup_version` · `chk_proposal_accept` |
| BR-SET-06 | 내 환경 카드 열람자·보관 기간 | 스키마 + 앱 | `org_policy(target_kind='env_card')` · 기간 값 빈 칸 |
| BR-AGT-01 | 에이전트에게 범위안 확인 | CHECK + 뷰 | `chk_scope_fixed` 의 approved_by_kind='agent' · `v_gate_g1` |
| BR-AGT-02 | 결과와 고른 이유 함께 전달 | 경로 1·2 | 응답 조립은 앱 |
| BR-AGT-03 | 진행 상태·쓴 양 조회 | 뷰 | `v_case_usage` |
| BR-AGT-04 | 스킬·웹·MCP 같은 엔진 | CHECK | `chk_case_channel` — 세 통로가 같은 테이블에 같은 규칙으로 기록 |
| BR-ORG-01 | 같은 분류 체계로 겹침 | FK | `candidate.slot_id → taxonomy_slot` (조직 공용 분류) |
| BR-ORG-02 | 관리자가 열람 권한·보관 기간 결정 | PK + CHECK + 앱 | `org_policy` PK · `chk_sar_decided` · 결정자가 admin 인지는 앱(다중 테이블) |
| BR-ORG-03 | 빈 곳만 맡김 | 뷰 + 앱 | `v_org_overlay` · 의뢰 시 제외 범위는 새 범위안의 `scope_slot(included=FALSE)` |
| BR-OPS-01 | 더 나은 판만 승격 | 스냅 + 앱 | `engine_version.status` — 기준값 자료 없음 |
| BR-OPS-02 | 재지 못한 관문 → 보류 | 뷰 + 앱 | `v_gate_g8` |
| BR-OPS-03 | 되돌릴 수 없는 일은 운영자 승인 | CHECK + 앱 | `chk_approval_target` · `chk_approval_decided` · 전이 검사는 앱 |
| BR-OPS-04 | 불통과·문제 시 자동 되돌림 | CHECK + PK | `chk_ops_actor` (auto_rollback 은 actor NULL, manual 은 필수) · `champion` PK |
| BR-OPS-05 | 도구 이름 가림, 시험용 정답 한 번 | 스키마 + 앱 | scorecard·other_tool_result 에 실제 도구명 컬럼 없음(alias만) · 정답 목록은 이 DB 밖(§18 W9) |

**숨은 규칙 점검** — "앱" 으로만 강제되는 규칙: BR-SCH-06 · 09, BR-SET-04, BR-AGT-02, BR-OPS-01 및 각 게이트의 상태 전이 검사. 모두 위 표에 이유와 함께 드러냈다.

### 15-2 애플리케이션 책임 계약

상태 전이를 하는 코드는 **같은 트랜잭션 안에서** 다음을 먼저 읽는다.

| 전이 | 먼저 읽을 것 | 0행·참이 아니면 |
|---|---|---|
| research_case → researching / extra_researching | `v_gate_g1.open` | 거부 + gate_event(G1, blocked) |
| selection → confirmed | `v_gate_g2` | 거부 + gate_event(G2, blocked) |
| trial_run INSERT · setup_version → fixed | `v_gate_g5` | 거부 + gate_event(G5, blocked) |
| research_case 전진 · engine_version → promoted (irreversible=TRUE) | approval_request approved 존재 | 거부 + gate_event(G4, blocked) |
| engine_version → passed/promoted | `v_gate_g8` | held 로 기록 |

### 15-3 다형 참조·교차 조건 주기 점검

```sql
-- Q1: source_path 는 반드시 'open' 사건을 가리켜야 한다 (BR-SCH-02)
SELECT p.candidate_id, p.open_event_id, e.event_kind
FROM source_path p JOIN research_event e ON e.event_id = p.open_event_id
WHERE e.event_kind <> 'open' OR e.candidate_id <> p.candidate_id;

-- Q2: gate_event 다형 참조 고아 점검 (대상 테이블별)
SELECT g.gate_event_id, g.target_table, g.target_id FROM gate_event g
WHERE (g.target_table = 'scope_plan'      AND NOT EXISTS (SELECT 1 FROM scope_plan x      WHERE x.scope_id = g.target_id))
   OR (g.target_table = 'candidate'       AND NOT EXISTS (SELECT 1 FROM candidate x       WHERE x.candidate_id = g.target_id))
   OR (g.target_table = 'selection_item'  AND NOT EXISTS (SELECT 1 FROM selection x       WHERE x.selection_id = g.target_id))
   OR (g.target_table = 'research_event'  AND NOT EXISTS (SELECT 1 FROM research_event x  WHERE x.event_id = g.target_id))
   OR (g.target_table = 'setup_part'      AND NOT EXISTS (SELECT 1 FROM setup_version x   WHERE x.setup_id = g.target_id))
   OR (g.target_table = 'trial_run'       AND NOT EXISTS (SELECT 1 FROM trial_run x       WHERE x.trial_id = g.target_id))
   OR (g.target_table = 'shelf_access_request' AND NOT EXISTS (SELECT 1 FROM shelf_access_request x WHERE x.request_id = g.target_id))
   OR (g.target_table = 'engine_version'  AND NOT EXISTS (SELECT 1 FROM engine_version x  WHERE x.engine_version_id = g.target_id))
   OR (g.target_table = 'approval_request' AND NOT EXISTS (SELECT 1 FROM approval_request x WHERE x.approval_id = g.target_id));

-- Q3: 확정된 선택에 근거 없는 항목이 남아 있지 않은가 (G2 사후 감사)
SELECT g.* FROM v_gate_g2 g JOIN selection s ON s.selection_id = g.selection_id
WHERE s.status = 'confirmed';

-- Q4: 고정 셋업 판에 검사 불통과 부품이 포함되어 있지 않은가 (G5 사후 감사)
SELECT g.* FROM v_gate_g5 g JOIN setup_version v ON v.setup_id = g.setup_id
WHERE v.status = 'fixed';
```

### 15-4 인덱스

| 인덱스 | 대상 | 이유 |
|---|---|---|
| ix_event_case_kind | research_event(case_id, event_kind) | 순서도·못 본 곳·쓴 양 집계 |
| ix_event_candidate | research_event(candidate_id, occurred_at) | v_candidate_state 마지막 사건 |
| ix_candidate_case_slot | candidate(case_id, slot_id) | 서가·겹친 지도·경로 3 |
| ix_judgement_candidate | judgement(candidate_id) | 엇갈림 계산 |
| ix_scan_part | scan_result(setup_id, candidate_id, scanned_at) | v_gate_g5 최신 검사 |
| ix_gate_event_target | gate_event(gate_id, target_table, target_id) | 차단 블록 상태 조회 |
| ix_case_owner | research_case(owner_user_id, status) | HOME 목록 |

---

## §16 보존·마스킹·감사

| 대상 | 방침 | 근거 |
|---|---|---|
| 원문 | 저장하지 않는다 — 제목·한 줄·URL·이름·사실만 | Intent [부정적 영향] 공개 자료의 공유 조건 · X1 |
| 사람 이름 | `app_user.display_name` 은 원형 저장, 조직 화면은 마스킹 뷰 `v_user_masked`(첫 글자 + `**`)만 읽는다. 이메일 등 연락처 컬럼은 화면에 없어 만들지 않았다 | SD_02 §12 개인정보 |
| 내 환경 카드 · 조직 서가 | 열람자: `org_policy.viewer_scope` · 보관 기간: `retention_days` — **값 자료 없음**, 만료 삭제 작업은 값 확정 후 | Intent [핵심 데이터] 내 환경 카드 · BR-SET-06 · BR-ORG-02 |
| 사건 원장 | 추가만, 수정·삭제 금지(감사 원천). 보관 기간 자료 없음 | D1 · Intent [수익] 조직용 판 라이선스 "감사용 조사 기록" |
| 정책 변경 이력 | `org_policy` 는 덮어쓰므로 변경 이력 감사 테이블이 필요할 수 있으나 표시 항목이 없어 만들지 않았다 | §18 W10 |
| 외부 반출 | 에이전트 응답(경로 1·2)과 도커 컴포즈 내려받기가 반출 지점. 반출 감사 컬럼은 표시 항목이 없어 없음 — `research_event(tokens_used)` 가 쓴 양 기록만 남는다 | §18 W8 |
| 운영 조작 | `ops_action` · `approval_request` 에 행위자·시각 필수 | BR-OPS-03 · 04 |

---

## §17 DDL 전문

별도 파일 `fogmap_ddl.sql` 로 싣는다(이 응답의 다음 문서). 구성: ① 테이블 36개 FK 위상 순 ② `gate_def` 9행 적재 ③ 뷰 14개(DROP 후 CREATE) ④ 인덱스 ⑤ 위반 시도 문장(주석 처리, 기대 결과 표기).

**DBMS 전용 구문과 이유**

| 구문 | 이유 |
|---|---|
| `CREATE TABLE IF NOT EXISTS` · `DROP VIEW IF EXISTS` · `CREATE INDEX IF NOT EXISTS` | 멱등 실행을 위해. ISO 표준이 아니나 PostgreSQL·MariaDB·SQLite 가 지원 |
| `GENERATED BY DEFAULT AS IDENTITY` 미사용 | 표준이지만 MariaDB 미지원 — 대리키는 애플리케이션·시퀀스로 채운다 [추론] |
| `INSERT … WHERE NOT EXISTS` | `gate_def` 적재 멱등화. 표준 구문 |
| 트리거 없음 | 문법이 DBMS마다 달라 §15-2 애플리케이션 계약으로 대체 |

---

## §18 미해결·확인 필요

| # | 항목 | 관련 | 상태 |
|:--:|---|---|---|
| W1 | **DDL 실행 검증 3종(무오류·멱등·위반 거부)을 이 작성 환경에서 수행하지 못했다.** 대상 DBMS도 원천에 없다. DDL 파일 끝의 절차대로 대상 DBMS 에서 실행하고 결과를 이 절에 적어야 완료다 | §17 | 미수행 — 확인 필요 |
| W2 | 인증 방식 · 에이전트 클라이언트 식별 · 호출 한도 | app_user · research_case.agent_client_label | 자료 없음 — 확인 필요 |
| W3 | 보관 기간 값(내 환경 카드·조직 서가·사건 원장) — 값이 생기면 G7 만료 판정을 `v_shelf_visibility` 에 더한다(날짜 연산은 DBMS 전용) | org_policy.retention_days | 자료 없음 — 확인 필요 |
| W4 | 못 찾았을 수 추정 식과 범위(구간) 산정법 | research_bundle.est_* | 자료 없음 — 확인 필요 (식 자체가 [추론]) |
| W5 | 구상 원문·개념 문단 최대 길이 | VARCHAR(4000) | 자료 없음 — 확인 필요 |
| W6 | 체험 실행 시간·자원 제한값, 팟 회수 시점 | trial_run | 자료 없음 — 확인 필요 |
| W7 | "과정 여섯 칸"의 칸 이름 · 관문 수치 기준 · 확신 기준값 · 표본 크기 | scorecard · engine_version.status · scope_plan | 자료 없음 — 확인 필요 |
| W8 | UC2 "열람 기록" · UC6 "전달 사실" · UC7 "부품 재사용" · 외부 반출 감사 — 사후조건/원천에는 있으나 화면 표시 항목이 없어 컬럼을 만들지 않았다. 필요하면 SD_02 에 표시 항목을 먼저 추가해야 한다 | UC2 · UC6 · UC7 | 상류 결정 필요 |
| W9 | 정답 목록·판정 학습 자료·키 페이퍼·분야 부품 목록·셋업 조각은 원천 핵심 데이터지만 UC·화면이 없어 이 스키마에 없다(SD_01 U12 · SD_02 V11) | Intent [핵심 데이터] | 상류 UC 추가 여부 결정 필요 |
| W10 | 정책 변경 이력 감사 테이블 | org_policy | 상류 결정 필요 |
| W11 | 시간대 처리(TIMESTAMP WITH TIME ZONE 여부) | 전 테이블 | 자료 없음 — 확인 필요 |
| W12 | 입력 결함 — UC_00 의 블록 수 불일치·자리 표식, SD_01 절 참조 어긋남(SD_02 V10), SD_02 머리 표의 도면 수(13개·와이어프레임 9)가 본문 실측(12개·와이어프레임 8)과 다르다 | UC_00 · SD_01 · SD_02 | 앞 단계 보완 필요 |