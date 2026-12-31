# SD_04 아키텍처 설계서 — FogMap (DDBM 캔버스)

| 항목 | 값 |
|---|---|
| 입력 | `UC_00`·`UC_01`~`UC_08`, `SD_01_프로세스설계서_DDBM캔버스.md`(P0~P5 · G1~G9 · H1~H7), `SD_03_데이터베이스설계서_DDBM캔버스.md`(영역 A~G · 뷰 14), `fogmap_ddl.sql`. 12건 모두 실제로 열람했다 |
| 공통모듈 설계서 | 입력에 없다. 자료 없음 — 확인 필요. §7은 시스템 안에서 여러 모듈이 함께 쓰는 공통 모듈 3개(M01·M06·M17)로 대신 그렸다 [추론] |
| 대상 시스템 | FogMap — 웹 "안개지도"와 스킬·MCP 통로가 함께 쓰는 조사 엔진 |
| 산출 | 모듈 17개 · 아키타입 9종 중 8종 사용 · 테이블 38개를 모두 배타 배정 · 의존 간선 47개(순환 0) |
| 도면 | 관점 4종을 도면 5장으로 그렸다. ②는 요소 수가 25개를 넘어 ②-a 본류와 ②-b 운영·조직으로 나눴다 |
| 표기 | 원천 사실은 `Intent [블록 한글 라벨]`, 상류 근거는 `SD_01 G2` · `SD_03 §13` · `BR-xxx-nn` 형식, 설계 판단은 `[추론]` |
| 렌더 | 플랫폼이 렌더한다. 요청에 따라 이 문서에는 렌더 링크를 넣지 않았다. 주의: 렌더 검증 미수행 |

---

## §1 목적과 표기

### 1-1 이 문서가 답하는 질문

| 질문 | 답하는 곳 |
|---|---|
| 테이블 38개는 각각 어느 모듈이 쓰는가. 두 모듈이 같은 테이블에 쓰는 경우는 없는가 | §3 · §6-1 |
| 유스케이스 8건은 각각 어느 모듈이 주도하는가 | §3-2 |
| 게이트 9개는 각각 어느 모듈 사이를 가르는가. 판정은 어느 모듈에서 하는가 | §3-3 · §5 |
| 모듈은 서로 누구를 부르는가. 순환은 없는가 | §6 |
| API 카탈로그에 넘길 제공 인터페이스는 무엇인가 | §8 |

### 1-2 ArchiMate 3.2 표기

**요소**

| 계층 | 매크로 | 이 문서에서의 쓰임 |
|---|---|---|
| Business | `Business_Actor` · `Business_Process` · `Business_Service` · `Business_Object` · `Business_Event` | 액터(UC_00 §4) · 프로세스 P0~P5 · 사용자에게 보이는 서비스 |
| Application | `Application_Component` · `Application_Service` · `Application_Function` · `Application_Interface` · `Application_DataObject` | 모듈 M01~M17 · 공통 모듈의 제공 서비스 · **게이트 판정 지점은 `Application_Function`** 으로 표기 |
| Technology | `Technology_Node` · `Technology_Service` · `Technology_Artifact` | DB 인스턴스 · 실행 기반(도커·쿠버네티스·MLflow) |

**관계**

| 관계 | 매크로 | 이 문서에서의 쓰임 |
|---|---|---|
| Assignment | `Rel_Assignment(a,b)` | 액터가 서비스를 이용한다 |
| Realization | `Rel_Realization_Up(a,b)` | UC를 주도하는 모듈이 비즈니스 서비스를 실현한다 |
| Serving | `Rel_Serving_Up(a,b)` | a가 b에 기능을 제공한다. **b가 a를 호출한다는 뜻이다**(§6) |
| Access | `Rel_Access(a,b)` | 데이터 읽기·쓰기 |
| Composition | `Rel_Composition(a,b)` | 모듈이 게이트 판정 지점을 포함한다 |
| Triggering | `Rel_Triggering(a,b)` | 게이트를 통과하면 다음 모듈이 시작된다 |
| Association | `Rel_Association(a,b)` | 느슨한 연관 |
| Flow | `Rel_Flow(a,b)` | 인계물 H1~H7의 흐름 |
| Specialization | `Rel_Specialization_Up(a,b)` | 이 문서에서는 쓰지 않았다 |

---

## §2 모듈화 원칙

### 2-1 세 가지 기준

| 기준 | 내용 | 이 문서에서의 적용 |
|---|---|---|
| **1. 데이터 소유** | 한 테이블 묶음의 쓰기 권한은 한 모듈만 가진다 | SD_03 영역 A~G의 테이블 38개를 17개 모듈에 배타적으로 나눴다. 여러 주체가 기록하는 원장 3개(`research_event` · `human_intervention` · `gate_event`)는 한 모듈만 쓰고, 다른 모듈은 그 모듈의 **추가 인터페이스**를 통해서만 기록한다 |
| **2. 유스케이스 정합** | 한 유스케이스는 한 모듈이 주도한다. 보조 모듈은 허용한다 | UC1~UC8마다 주도 모듈을 하나씩 정했다(§3-2) |
| **3. 게이트 경계** | 게이트를 사이에 둔 두 행위는 다른 모듈에 둔다 | SD_01 §10의 게이트 9개가 모듈을 가른다(§3-3). 그래서 수집(M04)과 판정(M05), 구성(M10)·검사(M11)·체험(M12), 채점(M14)과 승격(M15)이 서로 다른 모듈이 되었다 |

기준끼리 충돌하면 기준 1을 따른다. 이 원칙 때문에 생긴 예외 1건(G5와 M10)은 §9 Z2에 적었다.

**의존을 세는 규칙** — 다른 모듈의 인터페이스를 부르거나 다른 모듈이 소유한 뷰를 읽는 것을 의존 1건으로 센다. DB 외래키 검사(예: 모든 테이블 → `app_user`)는 DB 수준의 참조 무결성이므로 의존으로 세지 않는다 [추론].

### 2-2 아키타입 9종

기본 9종을 그대로 쓴다. 추가하거나 뺀 종류는 없다.

| 코드 | 아키타입 | 하는 일 | 전형적 인터페이스 모양 |
|---|---|---|---|
| IN | 수집 | 외부 입력을 시스템 안으로 들인다 | `POST /{res}` · `POST /{res}/import` |
| VA | 검증 | 누락·형식·규칙을 판정한다 | `POST /{res}/validate` · `GET /{res}/findings` |
| RF | 참조 | 기준 데이터를 조회하고 판본을 고정한다 | `GET /{res}` · `POST /{res}/pin` |
| GE | 생성 | 산출물 초안을 만든다 | `POST /{res}/compose` · `GET /{res}/{id}` |
| RV | 검토 | 두 대상을 비교하고 차이를 남긴다 | `POST /{res}/compare` |
| AP | 승인 | 단계 승인과 게이트를 판정하고 해제한다 | `POST /{res}/approve` · `POST /gates/{code}/clear` |
| EX | 반출 | 외부로 내보내고 감사 기록을 남긴다 | `POST /{res}/export` · `POST /{res}/dispatch` |
| EV | 근거 | 근거를 붙이고 역추적을 제공한다 | `POST /evidence` · `GET /trace/{type}/{id}` |
| RU | 실행 | 작업을 돌리고 재현할 수 있게 기록한다 | `POST /runs` · `GET /runs/{id}` |

### 2-3 아키타입 분포와 해석

| 코드 | 수 | 모듈 |
|---|:--:|---|
| AP | 6 | M01 · M03 · M08 · M15 · M16 · M17 |
| IN | 2 | M02 · M04 |
| VA | 2 | M05 · M11 |
| GE | 2 | M09 · M10 |
| RU | 2 | M12 · M14 |
| RV | 1 | M07 |
| EV | 1 | M06 |
| RF | 1 | M13 |
| EX | 0 | — |

**해석**

- **AP 편중(6/17)은 도메인의 성질이다.** FogMap의 가치는 "근거 있는 고름"이고(Intent [가치제안] 고른 이유가 보이는 조사), SD_01은 이를 게이트 9개로 표현했다. 사람 승인(G1·G4), 근거 무결성(G2), 접근 정책(G7), 품질 관문(G8·G9)이 각각 승인 모듈을 만든다. 따라서 이 시스템은 **산출물을 만드는 시스템이 아니라, 판단을 통과시키는 시스템**이다.
- **IN·VA·RV·EV가 각각 따로 있다.** 조사 엔진의 수집 → 거르기·고르기 → 다른 도구와 대조 → 사건 기록 순서(Intent [핵심 활동])가 아키타입 순서와 그대로 겹친다.
- **EX 0건은 결함이 아니라 상류에 데이터가 없어서다.** 반출 지점은 도커 컴포즈 내려받기(UC5 7)와 에이전트 결과 반환(UC6 5) 두 곳인데, 반출 감사 테이블이 없다(SD_03 W8). 기준 1에 따르면 소유 테이블이 없는 모듈은 만들 수 없다. 그래서 두 반출은 M10과 M02의 인터페이스에 붙였다(§9 Z3).
- **RF 1건(M13)** — 조직 서가 겹쳐 보기는 쓰기가 거의 없고 겹친 지도를 조회하는 모듈이다. 분류 체계(`taxonomy_slot`)는 기준 데이터이지만 쓰는 곳이 범위안 작성(SD_01 1.2)이므로 M03이 관리한다(§3-4).

---

## §3 모듈 목록

### 3-1 모듈 · 아키타입 · 쓰기 소유

| ID | 모듈 | 아키타입 | 주도 UC | 프로세스 | 쓰기 소유 테이블 |
|:--:|---|:--:|---|---|---|
| M01 | 계정·조직 정책 | AP | — | P5 5.0 | app_user · organization · org_member · org_policy · shelf_access_request |
| M02 | 조사 건 조율·의뢰 접수 | IN | UC1 · UC6 | P1 1.1 · 1.6 · 1.7 | research_case |
| M03 | 범위안 확정 | AP | UC3 | P1 1.2~1.3 · P3 3.1~3.3 | taxonomy_slot · scope_plan · scope_slot |
| M04 | 자료 수집기 | IN | — | P1 1.4 · 1.5(다시 열기) · P3 3.4 | candidate |
| M05 | 판정·고르기 | VA | — | P1 1.4 · P2 2.1 | judgement |
| M06 | 조사 사건 원장·출처 경로 | EV | — | P1~P3 전 단계(기록) | research_event · source_path · human_intervention |
| M07 | 범위 증명·조사 묶음 | RV | — | P1 1.5 · 1.7 · P3 3.5 · P2 2.3 | other_tool_result · research_bundle |
| M08 | 서가·선택 확정 | AP | UC2 | P2 2.1~2.4 · 2.6~2.7 | selection · selection_item |
| M09 | 개념 카드 | GE | UC4 | P2 2.5 | concept_card · concept_usage · concept_paragraph · quiz · quiz_attempt |
| M10 | 셋업 구성·판 고정 | GE | UC5 | P4 4.1~4.3 · 4.7~4.8 | env_card · setup_version · setup_part · update_proposal · proposal_change |
| M11 | 띄워 보기 검사 | VA | — | P4 4.4 | scan_result |
| M12 | 체험 실행 | RU | — | P4 4.5~4.6 | trial_run |
| M13 | 조직 서가 겹쳐 보기 | RF | UC7 | P5 5.1~5.6 | org_gap_request |
| M14 | 채점 | RU | — | P0 0.1 | scorecard |
| M15 | 판 승격·운영 | AP | UC8 | P0 0.2~0.6 | engine_version · champion · ops_action |
| M16 | 운영 승인 | AP | — | P0 0.5 · P1 1.1 | approval_request |
| M17 | 게이트 기록 | AP | — | 전 프로세스(G1~G9) | gate_def · gate_event |

**배정 점검** — 5 + 1 + 3 + 1 + 1 + 3 + 2 + 2 + 5 + 5 + 1 + 1 + 1 + 1 + 3 + 1 + 2 = **38**. 이 수는 `fogmap_ddl.sql`의 `CREATE TABLE` 문 38개와 같고, 배정되지 않은 테이블은 0건이다. SD_03 머리 표와 §17은 "테이블 36"이라고 적었는데 이는 실측과 다르다(§9 Z1).

**뷰 소유** — 뷰는 기반 테이블을 소유한 모듈이 관리한다. 기반 테이블이 여러 모듈에 걸친 뷰는 그 뷰로 판정하는 모듈이 관리한다.

| 뷰 | 소유 모듈 | 비고 |
|---|---|---|
| v_gate_g1 · v_scope_diff | M03 | G1 판정 지점 |
| v_candidate_state | M05 | 기반 테이블은 M04·M05·M06에 걸쳐 있다 — §9 Z6 |
| v_unseen_place · v_prisma_counts · v_case_usage | M06 | G3 판정 지점은 v_unseen_place |
| v_gate_g2 | M08 | G2 판정 지점. 기반 테이블 source_path는 M06 소유 |
| v_quiz_result | M09 | |
| v_gate_g5 | M11 | G5 판정 지점. 기반 테이블 setup_part는 M10 소유 |
| v_shelf_visibility · v_gate_g7 · v_user_masked | M01 | G7 판정 지점 |
| v_org_overlay | M13 | 기반 테이블은 M01·M02·M04·M05에 걸쳐 있다 — §9 Z6 |
| v_gate_g8 | M14 | 판정은 M15가 이 뷰를 읽어서 한다 |

### 3-2 유스케이스 주도 모듈

| UC | 유스케이스 | 주도 | 보조 | 주도 판정 근거 |
|:--:|---|:--:|---|---|
| UC1 | 조사의뢰및범위안확정 | M02 | M03 · M04 · M05 · M06 · M07 | 트리거인 구상 입력을 받고, 조사 건 상태(`research_case.status`)를 끝까지 전진시키는 조율자다. SD_01은 UC1과 UC6을 P1 하나로 묶었다 |
| UC2 | 조사결과열람및선택 | M08 | M05 · M06 · M07 | 사후조건 "고른 결과 기록"이 `selection`(M08 소유)이다 |
| UC3 | 볼곳추가조사 | M03 | M02 · M04 · M07 | 사후조건 "바뀐 범위안이 차이로 기록"이 `scope_plan`·`v_scope_diff`(M03 소유)다. 다만 A1(연한 후보 가져오기)은 판을 올리지 않으므로 M04가 바로 처리한다 |
| UC4 | 개념카드학습 | M09 | M06 | 사후조건 "풀이 결과"가 `quiz_attempt`(M09 소유)다 |
| UC5 | 셋업구성및체험실행 | M10 | M11 · M12 | 사후조건 "셋업 판 고정·설계도 저장"이 `setup_version`(M10 소유)이다 |
| UC6 | 에이전트조사위임 | M02 | M03 · M06 · M07 | 스킬·MCP 요청 변환, 상태와 쓴 양 응답, 결과 반환이 모두 통로 처리다. 세 통로가 같은 엔진을 부른다(BR-AGT-04) |
| UC7 | 조직서가겹쳐보기 | M13 | M01 · M02 · M05 | 사후조건 "빈 곳 의뢰 생성"이 `org_gap_request`(M13 소유)다 |
| UC8 | 엔진판승격관리 | M15 | M14 · M16 | 사후조건 "champion 승격 또는 보류·복귀 기록"이 `engine_version`·`champion`·`ops_action`(M15 소유)이다 |

### 3-3 게이트 경계 점검

| 게이트 | 판정 지점(소유 모듈) | 앞 행위 | 뒤 행위 | 다른 모듈인가 |
|:--:|---|---|---|:--:|
| G1 | v_gate_g1 (M03) | 범위안 확정 — M03 | 수집 — M04 | 예 |
| G2 | v_gate_g2 (M08) · 후보 단위는 M05 | 수집·경로 확보 — M04 / 선택 확정 — M08 | 고르기 — M05 / 셋업 구성(H5 소비) — M10 | 예 |
| G3 | v_unseen_place (M06), 판단은 M04 수집기 | 페이지 제공 — 외부 자료원 | 수집 — M04 | 예 (시스템 경계) |
| G4 | approval_request.status (M16) | 위임 요청 — M02 / 승격 요청 — M15 | 운영자 승인 — M16 | 예 |
| G5 | v_gate_g5 (M11) | 구성 — M10 | 체험 — M12 / **판 고정 — M10** | 체험 경로는 예, 판 고정 경로는 **아니오** — §9 Z2 |
| G6 | trial_run.status (M12) | 대기 팟 배정 — 실행 기반 | 써 보기 — M12 / 내려받기 우회 — M10 | 예 (시스템 경계) |
| G7 | v_shelf_visibility (M01) | 정책·열람 허가 — M01 | 겹쳐 보기 — M13 | 예 |
| G8 | v_gate_g8 (M14), 판정은 M15 | 채점 — M14 | 승격 판정 — M15 | 예 |
| G9 | engine_version.status (M15) | 승격 — M15 | 배포·감시 — 실행 기반 | 예 (시스템 경계) |

### 3-4 읽기 전용 기준 데이터

| 기준 데이터 | 관리 모듈 | 읽는 모듈 | 비고 |
|---|---|---|---|
| taxonomy_slot(분류 체계) | M03 | M04(후보 자리) · M07(경로 3 재집계) · M10(proposal_change 자리) · M13(겹친 지도) | 개인과 조직이 같은 체계를 공유한다(BR-ORG-01). 넓히는 쪽은 범위안 작성뿐이다(SD_01 1.2) |
| gate_def(게이트 문구·해제 주체) | M17 | 화면을 가진 전 모듈 · 에이전트 응답(M02) | DDL 적재 상수. 실행 중에는 쓰지 않는다 |
| app_user · org_member(신원·소속) | M01 | 전 모듈(외래키) · M13 · M10(내 환경 카드 정책) | 가입·등록 방식은 자료 없음 — §9 Z5 |
| champion(현행 판) | M15 | M02(의뢰에 판 기록) · M05(판정 판 기록) | H7 |

---

## §4 전체 아키텍처

@startuml
!include <archimate/Archimate>
skinparam backgroundColor #FFFFFF
skinparam nodesep 18
skinparam ranksep 26
title 전체 아키텍처 - FogMap 3계층

package "비즈니스 계층" {
  Business_Actor(ba_user, "사용자")
  Business_Actor(ba_agent, "AI 에이전트")
  Business_Actor(ba_org, "조직 구성원과 조직 관리자")
  Business_Actor(ba_ops, "서비스 운영자")
  Business_Service(bs_main, "근거 있는 조사와 셋업 서비스")
  Business_Service(bs_ops, "엔진 판 운영 서비스")
}
package "애플리케이션 계층" {
  package "조사" {
    Application_Component(m02, "M02 조사 건 조율 의뢰 접수 (IN)")
    Application_Component(m03, "M03 범위안 확정 (AP)")
    Application_Component(m04, "M04 자료 수집기 (IN)")
    Application_Component(m05, "M05 판정 고르기 (VA)")
    Application_Component(m07, "M07 범위 증명 조사 묶음 (RV)")
  }
  package "서가와 학습" {
    Application_Component(m08, "M08 서가 선택 확정 (AP)")
    Application_Component(m09, "M09 개념 카드 (GE)")
  }
  package "셋업" {
    Application_Component(m10, "M10 셋업 구성 판 고정 (GE)")
    Application_Component(m11, "M11 띄워 보기 검사 (VA)")
    Application_Component(m12, "M12 체험 실행 (RU)")
  }
  package "조직" {
    Application_Component(m13, "M13 조직 서가 겹쳐 보기 (RF)")
  }
  package "운영" {
    Application_Component(m14, "M14 채점 (RU)")
    Application_Component(m15, "M15 판 승격 운영 (AP)")
    Application_Component(m16, "M16 운영 승인 (AP)")
  }
  package "공통 기반" {
    Application_Component(m01, "M01 계정 조직 정책 (AP)")
    Application_Component(m06, "M06 조사 사건 원장 출처 경로 (EV)")
    Application_Component(m17, "M17 게이트 기록 (AP)")
  }
}
package "기술 계층" {
  Technology_Node(tn_db, "DB 인스턴스 - fogmap 스키마")
  Technology_Node(tn_run, "실행 기반 - 도커 쿠버네티스 MLflow")
}

Rel_Assignment(ba_user, bs_main)
Rel_Assignment(ba_agent, bs_main)
Rel_Assignment(ba_org, bs_main)
Rel_Assignment(ba_ops, bs_ops)
Rel_Realization_Up(m02, bs_main)
Rel_Realization_Up(m03, bs_main)
Rel_Realization_Up(m08, bs_main)
Rel_Realization_Up(m09, bs_main)
Rel_Realization_Up(m10, bs_main)
Rel_Realization_Up(m13, bs_main)
Rel_Realization_Up(m15, bs_ops)
Rel_Serving_Up(tn_db, m06)
Rel_Serving_Up(tn_db, m17)
Rel_Serving_Up(tn_db, m01)
Rel_Serving_Up(tn_run, m12)
Rel_Serving_Up(tn_run, m15)

note bottom of tn_db
  모든 모듈이 한 스키마를 쓰되
  테이블 쓰기는 소유 모듈만 한다.
  DBMS 종류는 자료 없음.
end note
@enduml

**읽는 법** — 위에서 아래로 비즈니스, 애플리케이션, 기술 계층이다. 액터 넷 중 서비스 운영자만 "엔진 판 운영 서비스"를 쓴다. UC_00 §3의 단계 열이 A 조사·활용과 B 운영으로 갈리기 때문이다. 비즈니스 서비스로 올라가는 실현 화살표는 UC를 주도하는 모듈(M02·M03·M08·M09·M10·M13·M15)에서만 나온다. 나머지 모듈은 주도 모듈을 돕는 보조 모듈이며, 그 관계는 §6에서 볼 수 있다. "공통 기반" 묶음의 세 모듈은 대부분의 모듈이 부르지만 자신은 아무도 부르지 않는다(§6-1). 기술 계층에는 상류 문서에 이름이 나온 두 노드만 두었다. 웹 "안개지도"와 스킬·MCP 통로를 띄우는 서버 배치는 자료 없음이다(§9 Z8). 외부 시스템은 §6 도면에 있다.

---

## §5 프로세스 대 모듈 배치

### 5-1 본류 — P1~P4 (②-a)

@startuml
!include <archimate/Archimate>
skinparam backgroundColor #FFFFFF
skinparam nodesep 18
skinparam ranksep 26
title 프로세스 대 모듈 배치 - 본류 P1에서 P4

package "비즈니스 계층" {
  Business_Process(p1, "P1 구상 말하고 조사 맡기기")
  Business_Process(p2, "P2 서가 보며 고를 것 정하기")
  Business_Process(p3, "P3 더 볼 곳 넣어 추가 조사")
  Business_Process(p4, "P4 셋업 띄워 보고 내려받기")
}
package "애플리케이션 계층" {
  package "조사" {
    Application_Component(m02, "M02 조사 건 조율 의뢰 접수 (IN)")
    Application_Component(m03, "M03 범위안 확정 (AP)")
    Application_Function(g1, "G1 범위안 확정 판정")
    Application_Component(m04, "M04 자료 수집기 (IN)")
    Application_Function(g3, "G3 수집 준수 판정")
    Application_Component(m05, "M05 판정 고르기 (VA)")
    Application_Component(m07, "M07 범위 증명 조사 묶음 (RV)")
    Application_Component(m06, "M06 조사 사건 원장 (EV)")
  }
  package "서가와 학습" {
    Application_Component(m08, "M08 서가 선택 확정 (AP)")
    Application_Function(g2, "G2 확인 페이지 판정")
    Application_Component(m09, "M09 개념 카드 (GE)")
  }
  package "셋업" {
    Application_Component(m10, "M10 셋업 구성 판 고정 (GE)")
    Application_Component(m11, "M11 띄워 보기 검사 (VA)")
    Application_Function(g5, "G5 띄워 보기 검사 판정")
    Application_Component(m12, "M12 체험 실행 (RU)")
    Application_Function(g6, "G6 체험 실행 판정")
  }
}

Rel_Serving_Up(m02, p1)
Rel_Serving_Up(m03, p1)
Rel_Serving_Up(m04, p1)
Rel_Serving_Up(m05, p1)
Rel_Serving_Up(m07, p2)
Rel_Serving_Up(m08, p2)
Rel_Serving_Up(m09, p2)
Rel_Serving_Up(m03, p3)
Rel_Serving_Up(m10, p4)
Rel_Serving_Up(m12, p4)
Rel_Composition(m03, g1)
Rel_Triggering(g1, m04)
Rel_Composition(m04, g3)
Rel_Composition(m08, g2)
Rel_Triggering(g2, m10)
Rel_Triggering(m04, m05)
Rel_Composition(m11, g5)
Rel_Triggering(m10, m11)
Rel_Triggering(g5, m12)
Rel_Composition(m12, g6)
Rel_Access(m04, m06)
Rel_Access(m05, m06)
Rel_Flow(p1, p2)
Rel_Flow(p2, p3)
Rel_Flow(p3, p2)
Rel_Flow(p2, p4)

note right of g2
  후보 단위 G2 는 M05 가
  사건으로 남기고,
  선택 확정 G2 는 M08 이
  v_gate_g2 로 판정한다.
end note
note bottom of m06
  모든 게이트 차단과 해제는
  M17 게이트 기록에 남는다.
  M17 은 이 도면에서 생략했다.
end note
@enduml

**읽는 법** — 위쪽 프로세스와 아래쪽 모듈을 잇는 제공 화살표는 "이 단계를 이 모듈이 맡는다"는 뜻이다. 게이트는 판정 지점을 가진 모듈에 합성(◆)으로 붙어 있고, 게이트에서 나가는 유발 화살표가 통과했을 때 시작되는 다음 모듈을 가리킨다. 예를 들어 G1은 M03 안에서 판정되고, 통과해야 M04 수집이 시작된다. G3·G6은 판정한 모듈 안에서 끝나 다음 모듈로 가는 화살표가 없다. 둘 다 후보나 체험 경로만 막고 프로세스는 계속되기 때문이다(SD_01 4-3 · 7-3). P1 1.4 안에서 G2는 수집(M04)과 고르기(M05) 사이를 가른다. 그래서 M04 → M05 사이에 유발 화살표가 있고, 고르기는 M05가 맡는다. P3은 P2에서 나와 P2로 되돌아오는 고리이며, 판을 올리는 쪽(범위안 vN+1)만 M03이 맡는다.

### 5-2 운영·조직 — P0 · P5 · P1 입구 (②-b)

@startuml
!include <archimate/Archimate>
skinparam backgroundColor #FFFFFF
skinparam nodesep 18
skinparam ranksep 26
title 프로세스 대 모듈 배치 - 운영 P0 와 조직 P5

package "비즈니스 계층" {
  Business_Process(p0, "P0 엔진 새 판 관문 통과와 승격")
  Business_Process(p5, "P5 조직 서가 겹쳐 빈 곳 찾기")
  Business_Process(p1, "P1 구상 말하고 조사 맡기기")
}
package "애플리케이션 계층" {
  package "운영" {
    Application_Component(m14, "M14 채점 (RU)")
    Application_Function(g8, "G8 관문 측정 판정")
    Application_Component(m15, "M15 판 승격 운영 (AP)")
    Application_Function(g9, "G9 관문 통과와 배포 판정")
    Application_Component(m16, "M16 운영 승인 (AP)")
    Application_Function(g4, "G4 되돌릴 수 없는 일 승인 판정")
  }
  package "조직" {
    Application_Component(m01, "M01 계정 조직 정책 (AP)")
    Application_Function(g7, "G7 서가 열람 판정")
    Application_Component(m13, "M13 조직 서가 겹쳐 보기 (RF)")
  }
  package "조사" {
    Application_Component(m02, "M02 조사 건 조율 의뢰 접수 (IN)")
  }
}
package "기술 계층" {
  Technology_Node(tn_run, "실행 기반 - 도커 쿠버네티스 MLflow")
}

Rel_Serving_Up(m14, p0)
Rel_Serving_Up(m15, p0)
Rel_Serving_Up(m16, p0)
Rel_Serving_Up(m01, p5)
Rel_Serving_Up(m13, p5)
Rel_Serving_Up(m02, p1)
Rel_Composition(m14, g8)
Rel_Triggering(g8, m15)
Rel_Composition(m15, g9)
Rel_Triggering(g9, tn_run)
Rel_Composition(m16, g4)
Rel_Triggering(m15, m16)
Rel_Triggering(m02, m16)
Rel_Composition(m01, g7)
Rel_Triggering(g7, m13)
Rel_Triggering(m13, m02)
Rel_Flow(p5, p1)
Rel_Flow(p0, p1)

note bottom of tn_run
  G9 배포 후 문제는 실행 기반의
  감시 결과를 M15 가 받아
  자동 되돌림으로 기록한다.
end note
@enduml

**읽는 법** — P0은 사용자 흐름과 따로 돈다. M14가 채점하고, 판의 지표가 모두 채워져야(G8, 판정용 뷰 v_gate_g8은 M14 소유) M15가 승격을 판정한다. M15가 판정한 G9를 통과해야 실행 기반에 배포된다. G4는 판정 지점이 M16 하나뿐이고 요청자는 둘이다. 하나는 승격 요청을 보내는 M15, 다른 하나는 되돌릴 수 없는 일이 들어 있는 위임 요청을 보내는 M02다(SD_01 G4 위치 "P1 1.1 · P0 0.5"). P5에서는 M01이 G7을 판정한다. 볼 수 있는 서가만 M13 겹친 지도로 넘어가고, 빈 곳 의뢰(H1)는 M13이 M02를 불러 P1 입구로 합류한다. P0 → P1 흐름은 H7 champion 판이 P1의 전제임을 나타낸다.

---

## §6 모듈 간 의존

@startuml
!include <archimate/Archimate>
skinparam backgroundColor #FFFFFF
skinparam nodesep 18
skinparam ranksep 26
title 모듈 간 의존 - 화살표는 제공 방향, 호출은 반대 방향

package "애플리케이션 계층" {
  Application_Component(m12, "M12 체험 실행 (RU)")
  Application_Component(m13, "M13 조직 서가 겹쳐 보기 (RF)")
  Application_Component(m10, "M10 셋업 구성 판 고정 (GE)")
  Application_Component(m09, "M09 개념 카드 (GE)")
  Application_Component(m08, "M08 서가 선택 확정 (AP)")
  Application_Component(m02, "M02 조사 건 조율 의뢰 접수 (IN)")
  Application_Component(m07, "M07 범위 증명 조사 묶음 (RV)")
  Application_Component(m05, "M05 판정 고르기 (VA)")
  Application_Component(m04, "M04 자료 수집기 (IN)")
  Application_Component(m03, "M03 범위안 확정 (AP)")
  Application_Component(m11, "M11 띄워 보기 검사 (VA)")
  Application_Component(m15, "M15 판 승격 운영 (AP)")
  Application_Component(m16, "M16 운영 승인 (AP)")
  Application_Component(m14, "M14 채점 (RU)")
  Application_Component(m01, "M01 계정 조직 정책 (AP)")
  Application_Component(m06, "M06 조사 사건 원장 출처 경로 (EV)")
  Application_Component(m17, "M17 게이트 기록 (AP)")
}
package "외부 시스템" {
  Application_Component(x_src, "검색 학술 자료원과 공개 프로젝트 저장소")
  Application_Component(x_oss, "오픈소스 점검 자료")
  Application_Component(x_other, "다른 AI 조사 도구")
  Application_Component(x_llm, "언어 모델 제공처")
  Application_Component(x_agent, "에이전트 플랫폼 스킬 MCP")
}

Rel_Serving_Up(m10, m12)
Rel_Serving_Up(m11, m12)
Rel_Serving_Up(m01, m13)
Rel_Serving_Up(m02, m13)
Rel_Serving_Up(m05, m13)
Rel_Serving_Up(m04, m13)
Rel_Serving_Up(m01, m10)
Rel_Serving_Up(m02, m10)
Rel_Serving_Up(m06, m10)
Rel_Serving_Up(m08, m10)
Rel_Serving_Up(m11, m10)
Rel_Serving_Up(m04, m09)
Rel_Serving_Up(m06, m09)
Rel_Serving_Up(m02, m08)
Rel_Serving_Up(m05, m08)
Rel_Serving_Up(m06, m08)
Rel_Serving_Up(m07, m08)
Rel_Serving_Up(m03, m02)
Rel_Serving_Up(m04, m02)
Rel_Serving_Up(m05, m02)
Rel_Serving_Up(m06, m02)
Rel_Serving_Up(m07, m02)
Rel_Serving_Up(m15, m02)
Rel_Serving_Up(m16, m02)
Rel_Serving_Up(m03, m07)
Rel_Serving_Up(m04, m07)
Rel_Serving_Up(m06, m07)
Rel_Serving_Up(m04, m05)
Rel_Serving_Up(m06, m05)
Rel_Serving_Up(m15, m05)
Rel_Serving_Up(m03, m04)
Rel_Serving_Up(m06, m04)
Rel_Serving_Up(m06, m03)
Rel_Serving_Up(m14, m15)
Rel_Serving_Up(m16, m15)
Rel_Serving_Up(x_src, m04)
Rel_Serving_Up(x_oss, m11)
Rel_Serving_Up(x_other, m07)
Rel_Serving_Up(x_llm, m03)
Rel_Serving_Up(x_llm, m05)
Rel_Serving_Up(x_llm, m09)
Rel_Serving_Up(x_agent, m02)

note bottom of m17
  M17 은 M01 M02 M03 M04 M05 M08
  M10 M11 M12 M13 M15 M16 이 호출한다.
  선 12개는 생략했다.
end note
@enduml

**읽는 법** — 화살표는 ArchiMate Serving 방향, 즉 **기능을 주는 쪽에서 받는 쪽**으로 그렸다. 실제 호출은 화살표의 반대 방향이다. 도면 아래쪽일수록 많이 불리고, 맨 아래의 M06·M17·M14는 아무도 부르지 않는 말단이다. M02는 조사 엔진 모듈 다섯 개(M03·M04·M05·M07·M15)와 M16을 부르는 조율자다. 그 대신 M02를 부르는 쪽은 M08·M10·M13뿐이고, 이들은 조사 건 상태를 전진시킬 때만 M02를 부른다. 셋업 쪽 M10과 M11 사이에서는 M10이 검사를 요청하면서 부품 목록을 넘기므로 M11이 M10을 되부르지 않는다. 이 방향 덕분에 순환이 생기지 않는다(§6-1). 외부 시스템 다섯 개는 UC_00 §4의 보조액터이며, 실행 기반은 §4·§5 도면에 있다.

### 6-1 의존 규칙 점검

**호출 간선 전수 (호출자 → 피호출자, 47건)**

| 호출자 | 피호출자 | 수 |
|:--:|---|:--:|
| M01 | M17 | 1 |
| M02 | M03 · M04 · M05 · M06 · M07 · M15 · M16 · M17 | 8 |
| M03 | M06 · M17 | 2 |
| M04 | M03 · M06 · M17 | 3 |
| M05 | M04 · M06 · M15 · M17 | 4 |
| M07 | M03 · M04 · M06 | 3 |
| M08 | M02 · M05 · M06 · M07 · M17 | 5 |
| M09 | M04 · M06 | 2 |
| M10 | M01 · M02 · M06 · M08 · M11 · M17 | 6 |
| M11 | M17 | 1 |
| M12 | M10 · M11 · M17 | 3 |
| M13 | M01 · M02 · M04 · M05 · M17 | 5 |
| M14 | — | 0 |
| M15 | M14 · M16 · M17 | 3 |
| M16 | M17 | 1 |
| M06 · M17 | — | 0 |

| 점검 | 결과 |
|---|---|
| **순환 의존** | **0건.** 위상 순서 하나: M06 · M17 · M14 → M01 · M16 · M11 · M03 → M15 · M04 → M05 · M07 → M02 → M08 · M09 · M13 → M10 → M12. 모든 간선이 앞 묶음 쪽으로 향한다. 순환이 생기기 쉬웠던 세 곳은 다음과 같이 끊었다. ① M02 ↔ M04·M05·M07: 조사 엔진 모듈은 결과를 반환값으로만 돌려주고, 조사 건 상태는 M02만 바꾼다. ② M10 ↔ M11: 검사 요청에 부품 목록을 실어 보낸다. ③ M15 ↔ M16: M16은 승인 결과를 저장만 하고, M15가 그 결과를 읽는다 |
| **말단 모듈** | M06(사건 원장) · M17(게이트 기록) · M14(채점). 모든 모듈이 필요로 하는 근거·감사 모듈 M06·M17은 아무도 부르지 않는다 |
| **최다 피의존 모듈** | M17 12개 모듈 · M06 8개 모듈 · M04 5개 모듈(M02·M05·M07·M09·M13) |
| **데이터 소유 중복** | **0건.** 테이블 38개가 각각 모듈 하나에 배정되었다(§3-1). 다만 여러 주체가 기록하는 원장 3개는 소유 모듈의 추가 인터페이스로만 받는다. 상류 문서가 쓰기 주체를 둘 이상으로 적은 테이블의 처리는 §9 Z4에 적었다 |

---

## §7 공통모듈 연계

팀 밖의 공통모듈 설계서는 입력에 없다(자료 없음 — 확인 필요). 그래서 이 절은 **시스템 안에서 여러 모듈이 함께 쓰는 공통 모듈 3개(M01·M06·M17)를 대상 모듈들이 어떻게 참조하는지**를 그린다 [추론]. 외부 공통모듈 문서가 생기면, 이 세 모듈 중 그 문서가 제공하는 기능은 공통모듈 참조로 바꾼다.

@@startuml
!include <archimate/Archimate>
skinparam backgroundColor #FFFFFF
skinparam nodesep 18
skinparam ranksep 26
title 공통모듈 연계 - M01 M06 M17 참조

package "애플리케이션 계층" {
  package "참조하는 모듈군" {
    Application_Component(c_res, "조사군 M02 M03 M04 M05 M07")
    Application_Component(c_shelf, "서가 학습군 M08 M09")
    Application_Component(c_setup, "셋업군 M10 M11 M12")
    Application_Component(c_org, "조직 M13")
    Application_Component(c_ops, "운영군 M14 M15 M16")
  }
  package "공통 모듈" {
    Application_Component(m01, "M01 계정 조직 정책 (AP)")
    Application_Service(s01a, "신원과 역할 조회")
    Application_Service(s01b, "서가 열람 판정 G7")
    Application_Service(s01c, "열람 정책 조회 내 환경 카드")
    Application_Component(m06, "M06 조사 사건 원장 출처 경로 (EV)")
    Application_Service(s06a, "사건 추가")
    Application_Service(s06b, "출처 경로 역추적")
    Application_Service(s06c, "사람 개입 기록")
    Application_Component(m17, "M17 게이트 기록 (AP)")
    Application_Service(s17a, "차단 기록")
    Application_Service(s17b, "해제 요청과 해제")
    Application_Service(s17c, "차단 문구 조회")
  }
}

Rel_Realization_Up(m01, s01a)
Rel_Realization_Up(m01, s01b)
Rel_Realization_Up(m01, s01c)
Rel_Realization_Up(m06, s06a)
Rel_Realization_Up(m06, s06b)
Rel_Realization_Up(m06, s06c)
Rel_Realization_Up(m17, s17a)
Rel_Realization_Up(m17, s17b)
Rel_Realization_Up(m17, s17c)
Rel_Serving_Up(s06a, c_res)
Rel_Serving_Up(s06b, c_shelf)
Rel_Serving_Up(s06b, c_setup)
Rel_Serving_Up(s06c, c_res)
Rel_Serving_Up(s06c, c_shelf)
Rel_Serving_Up(s01b, c_org)
Rel_Serving_Up(s01c, c_setup)
Rel_Serving_Up(s01a, c_ops)
Rel_Serving_Up(s17a, c_res)
Rel_Serving_Up(s17a, c_setup)
Rel_Serving_Up(s17b, c_org)
Rel_Serving_Up(s17b, c_ops)
Rel_Serving_Up(s17c, c_shelf)

note bottom of m17
  공통 모듈 셋은 서로도
  부르지 않는다. M01 이 G7 해제를
  기록할 때만 M17 을 부른다.
end note
@enduml

**읽는 법** — 아래쪽 공통 모듈이 서비스를 실현하고, 그 서비스가 위쪽 모듈군에 제공된다. 모듈군으로 묶은 것은 도면 요소를 25개 이하로 맞추기 위해서다. 개별 호출은 §6-1 표에 있다. 신원 조회(s01a)는 화면을 가진 모든 모듈이 쓰지만, 선은 대표로 운영군에만 그렸다.

**참조 규칙**

| # | 규칙 | 근거 |
|:--:|---|---|
| R1 | 공통 모듈은 다른 모듈을 부르지 않는다. 예외는 M01 → M17(G7 해제 기록) 1건이다 | 말단 원칙 · §6-1 |
| R2 | `research_event` · `source_path` · `human_intervention` 에는 M06의 추가 인터페이스로만 기록한다. 수정·삭제 인터페이스는 없다 | SD_03 D1 · 영역 C "추가만" |
| R3 | `gate_event` 는 M17로만 기록한다. **판정은 M17이 하지 않는다.** 판정은 각 게이트의 판정 지점을 소유한 모듈이 하고(§3-3), M17은 그 결과만 남긴다 | SD_03 §13 판정 단일 지점 원칙 |
| R4 | 게이트 차단 문구는 M17의 `gate_def` 에서만 읽는다. 화면·에이전트 응답에 문구를 따로 두지 않는다 | SD_03 §11-3 |
| R5 | 조직 화면의 사람 이름은 M01의 `v_user_masked` 로만 읽는다 | SD_03 §16 |
| R6 | 해제 주체가 남인 게이트(G4·G7)는 요청을 먼저 M17에 `release_requested` 로 남기고, 해제한 사람은 소유 모듈(M16·M01)의 처리 결과와 함께 기록한다 | SD_03 §11-3 release_kind |

---

## §8 제공 인터페이스 — API 도출 근거

자원 이름은 모두 [추론]이다. MCP 툴명·API명은 자료 없음 — 확인 필요(UC_06 비고). **아키타입이 같으면 인터페이스 모양도 같다.** 세부 엔드포인트와 게이트웨이 배치는 API 문서에서 정한다.

| ID | 아키타입 | 제공 인터페이스(기능) | 모양 | 주 소비자 |
|:--:|:--:|---|---|---|
| M02 | IN | 의뢰 생성(웹·에이전트·빈 곳 세 통로) · 조사 건 상태 전진 · 진행 상태와 쓴 양 조회 · 결과·고른 이유·출처 경로 반환(UC6 5 — 반출) | `POST /cases` · `GET /cases/{id}` | 웹 · 에이전트 플랫폼 · M08 · M10 · M13 |
| M04 | IN | 범위안 기준 수집 · 연한 후보 다시 열기(UC3 A1) | `POST /candidates` · `POST /candidates/import` | M02 · M07(되살리기 대상 키) |
| M05 | VA | 후보 판정 · 후보 상태(고름/탈락·확신 배지·엇갈림) 조회 | `POST /candidates/validate` · `GET /candidates/findings` | M02 · M08 · M13 |
| M11 | VA | 부품 검사(SBOM·취약점) · G5 판정 결과 조회 | `POST /setup-parts/validate` · `GET /setup-parts/findings` | M10 · M12 |
| M13 | RF | 겹친 지도 조회 · 빈 곳 의뢰 | `GET /org-overlay` · `POST /org-overlay/pin`(빈 곳 고정 → 의뢰) | 웹(조직 구성원) |
| M09 | GE | 개념 카드 작성 · 확인 문제 풀이 기록 | `POST /concepts/compose` · `GET /concepts/{id}` | 웹 · M08(서가에서 진입) |
| M10 | GE | 셋업 구성 · 미리보기 · 판 고정 · 갱신 제안 · 도커 컴포즈 내려받기(반출) | `POST /setups/compose` · `GET /setups/{id}` | 웹 · M12 |
| M07 | RV | 다른 도구 결과 대조 · 조사 묶음 판 생성(숫자 증명 스냅) | `POST /bundles/compare` | M02 · M08 |
| M01 | AP | 정책 저장 · 열람 요청과 처리 · G7 판정 · 신원 조회 | `POST /org-policies/approve` · `POST /gates/G7/clear` | M13 · M10 · 전 모듈(신원) |
| M03 | AP | 범위안 초안 · 승인 또는 확신 건너뜀 · 바뀐 범위안과 차이 · G1 판정 | `POST /scopes/approve` · `POST /gates/G1/clear` | M02 · M04 · M07 · 웹 · 에이전트 |
| M08 | AP | 서가 조회 · 선택 · 선택 확정(G2 판정) | `POST /selections/approve` · `POST /gates/G2/clear` | 웹 · M10 |
| M15 | AP | 관문 판정 · 승격 · 멈춤 · 직접 되돌림 · 재측정 지시 · 현행 판 조회 | `POST /engine-versions/approve` · `POST /gates/G9/clear` | 운영 콘솔 · M02 · M05 |
| M16 | AP | 승인 요청 · 승인/거절 처리 · G4 판정 | `POST /approvals/approve` · `POST /gates/G4/clear` | M02 · M15 · 운영 콘솔 |
| M17 | AP | 차단 기록 · 해제 요청 · 해제 · 차단 문구 조회 | `POST /gates/{code}/clear` · `GET /gates/{code}` | 12개 모듈 |
| M06 | EV | 사건 추가 · 사람 개입 기록 · 출처 경로 역추적(SD_03 §12 경로 1·2) · 못 본 곳·순서도·쓴 양 조회 | `POST /evidence` · `GET /trace/{type}/{id}` | 8개 모듈 · 에이전트 응답 |
| M12 | RU | 체험 실행 시작·내리기 · 상태 조회(G6) | `POST /runs` · `GET /runs/{id}` | 웹 |
| M14 | RU | 채점 실행 · 채점표 조회 · G8 미측정 조회 | `POST /runs` · `GET /runs/{id}` | M15 |

**모양 일관성 점검** — 같은 아키타입은 같은 동사 묶음을 쓴다. AP 6개는 모두 `approve` 와 `gates/{code}/clear` 를 쓰고, 게이트 해제 경로는 M17 하나로 모인다. 각 모듈의 `gates/G*/clear` 는 소유 모듈의 처리 결과를 M17에 기록하는 진입점이다. 해제를 실제로 판정하는 곳은 소유 모듈이다(R3). RU 2개(M12·M14)는 같은 `runs` 모양을 쓰지만 자원이 다르므로, API 문서에서 접두어로 구분해야 한다.

---

## §9 미해결·확인 필요

| # | 항목 | 관련 | 상태 |
|:--:|---|---|---|
| Z1 | **테이블 수 불일치** — SD_03 머리 표와 §17은 "테이블 36"이라고 적었지만, `fogmap_ddl.sql` 실측과 SD_03 §3 영역표 합계는 모두 38이다. 이 문서는 38개를 기준으로 배정했다 | SD_03 · DDL | 앞 단계 보완 필요 |
| Z2 | **기준 3 예외 — G5와 M10.** G5(v_gate_g5)는 체험(M12)뿐 아니라 셋업 판 고정(M10)도 막는다(SD_03 §15-2). 그래서 게이트 앞의 구성과 뒤의 고정이 둘 다 M10에 있다. `setup_version` 을 두 모듈로 나누면 기준 1(쓰기 소유 단일)이 깨지므로 기준 1을 따랐다. 판정 지점은 M11에 있으므로 M10은 G5를 스스로 우회할 수 없다. 대신 고정 전이 직전에 같은 트랜잭션 안에서 M11을 불러야 한다. 비슷한 경우로 G1 앞의 의뢰 접수와 뒤의 상태 전진이 모두 M02에 있는데, M02는 조율자이고 G1 판정은 M03에 있다 | M10 · M11 · M02 · M03 | 설계 판단 — 승인 필요 |
| Z3 | **EX 아키타입 미배정.** 반출 지점 두 곳(도커 컴포즈 내려받기, 에이전트 결과 반환)에 반출 감사 테이블이 없어(SD_03 W8) 모듈을 세우지 않았다. 반출은 각각 M10과 M02의 인터페이스로 둔다. 반출 감사가 필요하면 SD_02 표시 항목 → SD_03 테이블 → EX 모듈 순서로 추가한다 | M02 · M10 | 상류 결정 필요 |
| Z4 | **쓰기 주체가 여럿인 테이블의 처리** — SD_03이 쓰기 주체를 둘 이상으로 적은 테이블은 소유 모듈 하나로 모으고, 나머지 주체는 그 모듈의 인터페이스를 부른다. 행 종류로 갈리는 경우가 대부분이라 사실과 충돌하지 않는다. `research_case.status`(여러 단계 → M02 상태 전진) · `research_event`(수집 M04 · 고르기 M05 · 대조 M07 → M06) · `human_intervention`(범위 확인 M03 · 질문 응답 M05 · 표본 확인 M08 → M06) · `shelf_access_request`(구성원 요청 M13 · 관리자 처리 → M01) · `champion`(파이프라인 · 운영자 → M15) · `setup_part.conflict_warning`(체험 중 부품 변경 A1 → M10, 구성 변경이기 때문) · `gate_event`(판정 지점 9곳 → M17) | §3-1 | 설계 판단 — 승인 필요 |
| Z5 | `app_user` · `organization` 의 쓰기 주체(가입·등록 방식)가 자료 없음이다. M01에 잠정 배정했다 | M01 · SD_03 W2 | 자료 없음 — 확인 필요 |
| Z6 | **모듈 경계를 넘는 뷰** — `v_candidate_state`(M05, 기반 테이블 M04·M06), `v_org_overlay`(M13, 기반 테이블 M01·M02·M04·M05), `v_gate_g2`(M08, 기반 테이블 M06), `v_gate_g5`(M11, 기반 테이블 M10)는 다른 모듈의 테이블을 직접 읽는다. 읽기 전용이라 소유 중복은 아니지만, API 단계에서는 소유 모듈의 조회 인터페이스로 바꿀지, 같은 DB 안의 뷰 조회를 허용할지 정해야 한다 | §3-1 뷰 소유 | 설계 판단 — 승인 필요 |
| Z7 | 공통모듈 설계서가 입력에 없다. §7은 시스템 안의 공통 모듈 3개로 대신 그렸다 | §7 | 자료 없음 — 확인 필요 |
| Z8 | 기술 계층 배치 — DBMS 종류, 웹 "안개지도"·스킬·MCP 서버의 배치, 판정 모델 서빙 위치, 정답 목록 저장 위치(SD_03 W9)가 자료 없음이다. 기술 노드는 상류 문서에 이름이 나온 DB 인스턴스와 실행 기반(도커·쿠버네티스·MLflow) 두 개만 그렸다 | §4 | 자료 없음 — 확인 필요 |
| Z9 | 언어 모델 제공처는 M03(목적 이름 바꾸기)·M05(판정)·M09(개념 글)가 각각 부른다. 모델 선택·경유 모듈은 상류에 없어 만들지 않았다 | §6 | 상류 결정 필요 |
| Z10 | §8의 자원 이름과 엔드포인트 모양은 모두 [추론]이다. MCP 툴명·API명·호출 한도는 자료 없음이다 | §8 · UC_06 | 자료 없음 — 확인 필요 |
| Z11 | 원천 핵심 데이터 중 UC가 없는 것(정답 목록·판정 학습 자료·키 페이퍼·분야 부품 목록·셋업 조각, 방법론 도입 템플릿)은 테이블이 없어 모듈도 없다 | SD_01 U12 · SD_03 W9 | 상류 UC 추가 여부 결정 필요 |
| Z12 | 입력 결함 — UC_00은 머리 표의 블록 수(13)와 본문(11)이 다르고, 끝에 자리 표식이 남아 있다. SD_01 §11-1의 예외흐름 수 문장이 꼬여 있다(정정값: 예외흐름 17건 · 게이트 승격 13건 · 비게이트 4건). SD_01 §1-1 · §1-2의 절 참조(§11 게이트 맵 · §10 인계 · §13 미해결)가 본문 절 번호(§10 · §9 · §12)와 어긋난다 | UC_00 · SD_01 | 앞 단계 보완 필요 |
| Z13 | 이 문서의 렌더 검증(문법 오류·요소 수·URL 길이)을 수행하지 못했다. 요청에 따라 렌더 링크도 넣지 않았다. 매크로는 §1-2 표에 있는 이름만 썼다 | §4~§7 | 미수행 — 확인 필요 |

---

## 관련 문서

- UC_00_개요_DDBM캔버스.md
- UC_01_조사의뢰및범위안확정.md
- UC_02_조사결과열람및선택.md
- UC_03_볼곳추가조사.md
- UC_04_개념카드학습.md
- UC_05_셋업구성및체험실행.md
- UC_06_에이전트조사위임.md
- UC_07_조직서가겹쳐보기.md
- UC_08_엔진판승격관리.md
- SD_01_프로세스설계서_DDBM캔버스.md
- SD_03_데이터베이스설계서_DDBM캔버스.md
- fogmap_ddl.sql
- 공통모듈 설계서: 입력에 없음 — 자료 없음