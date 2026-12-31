# UC_00 유스케이스 개요 — FogMap (DDBM 캔버스)

| 항목 | 값 |
|---|---|
| 원천 | DDBM 캔버스 전문 (13개 블록: mission · key_activities · key_partners · key_barriers · key_enablers · key_data · value_proposition · negative_impacts · benefits · costs · revenues) |
| 대상 시스템 | FogMap — 근거 있는 분야 조사와 셋업 구성 서비스 (웹 "안개지도", 스킬·MCP 통로 포함) |
| 수행 모드 | D (A 개요 → B 개별 8건 → C 개요 갱신) |
| 표기 | 원천 직접 확인 사실은 근거 열에 `Intent [블록 한글 라벨]`, 설계 판단은 `[추론]` |

> 원천 구조 선판정: 캔버스 블록은 11개(mission, key_activities, key_partners, key_barriers, key_enablers, key_data, value_proposition, negative_impacts, benefits, costs, revenues)로 확인된다. 별도의 "제외 범위" 블록·`example_seed` 블록은 없다. 병합 표시(`[팀N 추출]`)는 없으나 **조사·셋업을 쓰는 업무(사용자 측)**와 **엔진·판정 모델을 운영하는 업무(운영자 측)**가 주체가 달라 다이어그램에서 `package` 로 나누고 §3에 `단계` 열을 둔다.

---

## §1 시스템 목적·개요

- **목적** — AI가 대신 찾고 만들어 주는 시대에도 사람이 무엇을 근거로 골랐는지 확인할 수 있게 하고, 누구나 낯선 분야의 문을 근거 있게 열게 한다. (근거: Intent [미션])
- **개요** — 사용자가 말한 구상에서 넓게 모으고(수집) 거르고 골라(판정) 증명한 뒤(본 범위의 숫자 증명·출처 경로) 프로젝트에 필요한 셋업으로 구성한다. 사용자는 **구상 말하기·범위 확인·결과 고르기**만 한다. (근거: Intent [핵심 활동])
- **차별점** — 스스로 나아지고 넓어지는 자율, 사건 단위로 남긴 증명, 고른 이유가 보이는 셋업. (근거: Intent [핵심 활동])
- **가치 우선순위** — 안개지도(본 범위·고른 이유 증명)와 바로 쓰는 셋업이 같은 무게, 그다음이 고른 것을 이해하게 돕는 일. (근거: Intent [가치제안])

## §2 주요 기능

| # | 기능 | 원천 근거 |
|:--:|---|---|
| F1 | 구상 입력 → 범위안 제시·고정 → 자율 조사(찾는 범위 전 영역) | Intent [핵심 활동] 찾는 범위 · 자율형 에이전트 |
| F2 | 모든 사건 기록과 출처 경로(분야→검색어→사이트→페이지), PRISMA식 순서도·도서관식 서가 | Intent [핵심 활동] 모든 사건 기록과 출처 경로 · Intent [핵심 이네이블러] 순서도·서가 화면 |
| F3 | 본 범위의 숫자 증명(본 수·겹침·어느 목록에도 없는 곳·못 찾았을 수 추정) | Intent [핵심 활동] 본 범위의 숫자 증명 |
| F4 | 연하게 남은 후보 더 가져오기·볼 곳 추가 후 추가분만 조사 | Intent [가치제안] 연하게 남은 것 더 가져오기 |
| F5 | 개념 카드와 확인 문제 | Intent [가치제안] 쉽게 익히는 개념 · Intent [부정적 영향] 배우는 힘의 약화 |
| F6 | 내 환경 카드 기반 셋업 구성 미리보기 → 체험 실행 → 도커 컴포즈 내려받기, 갱신 제안 | Intent [핵심 활동] 고른 이유가 보이는 셋업 |
| F7 | 외부 에이전트의 스킬·MCP 조사 위임(범위안 확인·상태·쓴 양 조회·결과 수령) | Intent [혜택] AI 에이전트 · Intent [핵심 파트너] 에이전트 플랫폼 |
| F8 | 조직 서가 겹쳐 보기(같은 분류 체계), 열람 권한·보관 기간 | Intent [혜택] 조직과 팀 · Intent [핵심 데이터] 내 환경 카드 |
| F9 | 조사 엔진·판정 모델 판 승격 알림·멈춤·되돌리기 | Intent [혜택] 서비스 운영자 · Intent [핵심 이네이블러] MLOps 파이프라인 |

## §3 유스케이스 목록

| UC ID | 유스케이스명 | 주액터 | 단계 | 우선순위 | 원천 근거 | 문서 | 상태 |
|:--:|---|---|:--:|:--:|---|---|:--:|
| UC1 | 조사의뢰및범위안확정 | 사용자 | A 조사·활용 | High | Intent [핵심 활동] 자율형 에이전트 · Intent [혜택] 낯선 분야에 도전하는 개인 | `UC_01_조사의뢰및범위안확정.md` | 완료 |
| UC2 | 조사결과열람및선택 | 사용자 | A 조사·활용 | High | Intent [핵심 활동] 모든 사건 기록과 출처 경로 · 본 범위의 숫자 증명 · Intent [가치제안] 고른 이유가 보이는 조사 | `UC_02_조사결과열람및선택.md` | 완료 |
| UC3 | 볼곳추가조사 | 사용자 | A 조사·활용 | Medium | Intent [가치제안] 연하게 남은 것 더 가져오기 | `UC_03_볼곳추가조사.md` | 완료 |
| UC4 | 개념카드학습 | 사용자 | A 조사·활용 | Medium | Intent [가치제안] 쉽게 익히는 개념 · Intent [부정적 영향] 배우는 힘의 약화 | `UC_04_개념카드학습.md` | 완료 |
| UC5 | 셋업구성및체험실행 | 사용자 | A 조사·활용 | High | Intent [핵심 활동] 고른 이유가 보이는 셋업 · Intent [부정적 영향] 셋업의 보안 위험 | `UC_05_셋업구성및체험실행.md` | 완료 |
| UC6 | 에이전트조사위임 | AI 에이전트 | A 조사·활용 | Medium | Intent [혜택] AI 에이전트 · Intent [핵심 파트너] 에이전트 플랫폼 | `UC_06_에이전트조사위임.md` | 완료 |
| UC7 | 조직서가겹쳐보기 | 조직 구성원 | A 조사·활용 | Medium | Intent [혜택] 조직과 팀 · Intent [가치제안] 조직의 조사 중복 줄이기 | `UC_07_조직서가겹쳐보기.md` | 완료 |
| UC8 | 엔진판승격관리 | 서비스 운영자 | B 운영 | Medium | Intent [혜택] 서비스 운영자 · Intent [핵심 이네이블러] MLOps 파이프라인 | `UC_08_엔진판승격관리.md` | 완료 |

우선순위 근거: 가치제안 블록이 "안개지도와 바로 쓰는 셋업이 같은 무게, 그다음이 이해 돕기"라 하므로 UC1·UC2·UC5를 High, 이해 돕기(UC4)와 확장 통로(UC3·UC6·UC7)·운영(UC8)을 Medium으로 둔다. [추론]

### 포함·확장 관계

| 관계 | 내용 | 근거 |
|---|---|---|
| UC1 «include» 자율조사수행 | 범위안이 고정되면 항상 수집·거르기·고르기·사건 기록을 수행 | Intent [핵심 활동] 자율형 에이전트 · 모든 사건 기록과 출처 경로 |
| UC2 «include» 본범위증명보기 | 결과 화면은 항상 네 숫자와 못 본 곳을 함께 보임 | Intent [핵심 활동] 본 범위의 숫자 증명 |
| UC3 «extend» UC2 | 확장점: 사용자가 연하게 남은 후보를 누르거나 볼 곳을 더할 때 | Intent [가치제안] 연하게 남은 것 더 가져오기 |
| UC4 «extend» UC2 | 확장점: 결과에 낯선 개념이 있어 사용자가 개념 카드를 열 때 [추론] | Intent [가치제안] 쉽게 익히는 개념 |
| UC5 «include» 띄워보기검사 | 체험 실행 전 항상 SBOM 생성·취약점 검사 | Intent [부정적 영향] 셋업의 보안 위험 |
| UC6 «include» UC1 | 외부 에이전트의 위임은 같은 조사 엔진의 의뢰·범위안 흐름을 탄다 [추론] | Intent [핵심 이네이블러] 모델에 묶이지 않은 조사 엔진 |

## §4 Actor 카탈로그

| 구분 | 액터 | 설명 | 근거 |
|:--:|---|---|---|
| Primary | 사용자 | 낯선 분야에 도전하는 개인·다른 분야로 넘어가는 전문가. 구상 말하기·범위 확인·결과 고르기 | Intent [혜택] 낯선 분야에 도전하는 개인 · 다른 분야로 넘어가는 전문가 |
| Primary | AI 에이전트 | 스킬·MCP로 조사를 맡기는 외부 에이전트 | Intent [혜택] AI 에이전트 |
| Primary | 조직 구성원 | 같은 분류 체계로 서가를 겹쳐 보는 팀 구성원 | Intent [혜택] 조직과 팀 |
| Primary | 조직 관리자 | 서가 열람 권한과 보관 기간을 정함 | Intent [혜택] 조직과 팀 |
| Primary | 서비스 운영자 | 새 판 승격 알림 수신, 멈춤·되돌리기, 되돌릴 수 없는 일 승인 | Intent [혜택] 서비스 운영자 |
| Secondary | 검색·자료원 | 웹 검색, Google Patents·KIPRIS·논문 저장소 | Intent [핵심 파트너] 검색·자료원 |
| Secondary | 학술 자료원 | OpenAlex·논문 보관본·주요 학술지(최근 3~5년 키 페이퍼) | Intent [핵심 파트너] 학술 자료원 |
| Secondary | 공개 프로젝트 저장소 | GitHub 등(도구·커밋·이슈 기록) | Intent [핵심 파트너] 공개 프로젝트 저장소 |
| Secondary | 오픈소스 점검 자료 | OpenSSF Scorecard 등 관리·보안 점수 | Intent [핵심 파트너] 오픈소스 점검 자료 |
| Secondary | 다른 AI 조사 도구 | 같은 과제 조사 이력 제공(빠진 것 되살리기·범위 증명) | Intent [핵심 파트너] 다른 AI 조사 도구 |
| Secondary | 언어 모델 제공처 | Claude 여러 등급·다른 회사 모델·국산 공개 모델 | Intent [핵심 파트너] 언어 모델 제공처 |
| Secondary | 실행 기반 | 도커·쿠버네티스·MLflow(팟 기동, 판·champion 관리) | Intent [핵심 파트너] 실행 기반 |

판정 모델·조사 엔진·평가 하네스는 FogMap 내부 구성요소로 보고 액터에서 뺀다. [추론]

## §5 L1 UseCase Diagram

@startuml uc_ddbm_00
skinparam backgroundColor #F3F1EB
skinparam shadowing false
left to right direction
title FogMap — L1 유스케이스 개요
actor "사용자" as User
actor "AI 에이전트" as Agent
actor "조직 구성원" as Member
actor "조직 관리자" as OrgAdmin
actor "서비스 운영자" as Ops
actor "검색·자료원" as Search
actor "학술 자료원" as Academic
actor "공개 프로젝트 저장소" as Repo
actor "오픈소스 점검 자료" as Scorecard
actor "다른 AI 조사 도구" as OtherTool
actor "언어 모델 제공처" as LLM
actor "실행 기반" as Infra
rectangle "FogMap" {
  package "A 조사·활용" {
    usecase "UC1 조사의뢰및범위안확정" as UC1
    usecase "자율조사수행" as AUTO
    usecase "UC2 조사결과열람및선택" as UC2
    usecase "본범위증명보기" as PROOF
    usecase "UC3 볼곳추가조사" as UC3
    usecase "UC4 개념카드학습" as UC4
    usecase "UC5 셋업구성및체험실행" as UC5
    usecase "띄워보기검사" as SCAN
    usecase "UC6 에이전트조사위임" as UC6
    usecase "UC7 조직서가겹쳐보기" as UC7
  }
  package "B 운영" {
    usecase "UC8 엔진판승격관리" as UC8
  }
}
User --> UC1
User --> UC2
User --> UC3
User --> UC4
User --> UC5
Agent --> UC6
Member --> UC7
OrgAdmin --> UC7
Ops --> UC8
UC1 ..> AUTO : <<include>>
UC2 ..> PROOF : <<include>>
UC3 ..> UC2 : <<extend>>
UC4 ..> UC2 : <<extend>>
UC5 ..> SCAN : <<include>>
UC6 ..> UC1 : <<include>>
AUTO --> Search
AUTO --> Academic
AUTO --> Repo
AUTO --> Scorecard
AUTO --> OtherTool
AUTO --> LLM
UC5 --> Infra
UC8 --> Infra
@enduml

## §6 시스템 경계(하지 않는 것)

원천에 "제외 범위" 블록이 없다. 아래는 원천 문장에서 끌어낸 제안이며 확인이 필요하다.

| # | 하지 않는 것 | 근거 |
|:--:|---|---|
| X1 | 원문 보관·재배포 — 이름·사실만 모으고 원문은 남기지 않는다 | Intent [부정적 영향] 공개 자료의 공유 조건 |
| X2 | 넓은 범위의 본문 수집 — 넓게는 제목·한 줄만 본다 | Intent [부정적 영향] 자료원 부담과 저작권 |
| X3 | robots 규칙·요청 속도를 지키지 못한 곳의 수집 — 못 본 곳으로 남긴다 | Intent [부정적 영향] 자료원 부담과 저작권 |
| X4 | 띄워 보기 검사(CT)를 통과하지 못한 셋업의 배포 | Intent [부정적 영향] 셋업의 보안 위험 |
| X5 | 되돌릴 수 없는 일의 자동 승격 — 운영자 승인 후 진행 | Intent [핵심 활동] 자율형 에이전트 · Intent [혜택] 서비스 운영자 |
| X6 | 서버에서 상시 실행 환경 제공 — 체험 실행은 시간·자원 제한, 계속 쓸 때는 도커 컴포즈 내려받기 [추론] | Intent [비용] 인프라 운영 |
| X7 | 유료 과금 — 현재 수업 과제 단계로 실제 수익 없음, 금액 미정 | Intent [수익] |

@@S7S8@@