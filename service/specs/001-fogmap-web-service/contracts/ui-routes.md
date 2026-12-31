# 계약 — 화면 경로와 역할 (웹 파드 `fogmap-web`)

**Revised** 2026-12-22 (4판) — 결정 054, PR #235 검토 2 반영.

- **바깥 경로**: `https://setupmap.example.com/<경로>` → 수업 nginx → 18080(학교 공용 중계) → 통로 38080 → 문 파드 `fogmap-door`(결정 083) → 웹 파드의 `front`(nginx 8080), `/api`는 다시 `api`(8000)로(research R-01·R-02). API는 상대 경로 `/api/v1/...`로만 부른다.
- **화면 파일**: 웹 파드의 `front`가 만들어 둔 파일을 내보낸다. 파일이 없는 경로는 첫 화면 파일을 돌려줘 주소로 바로 들어와도 열린다. `/api/`로 시작하는 없는 경로는 404다.
- **설치 파일**: `/install/install.json`과 그 안에 적힌 주소 둘은 로그인 없이 받는다. 없는 주소는 404다(결정 075, `deploy/README.md`).
- **준비 확인**: `GET /health`와 `GET /api/health`는 같은 응답이다 — `200 {"status":"ok","version":"<VERSION>","commit":"<sha>"}`. readinessProbe는 `/api/health`(헌법 V), 바깥에서 판을 볼 때는 `/health`다. DB·판정 모델 상태는 `/api/v1/health`가 맡는다. R1 1단계의 한 줄 화면에서는 `/api/v1/health`도 `/health`와 같은 짧은 응답을 준다(`front` → `api` 길을 확인하기 위함). `POST /api/v1/health`는 언제나 405다(교체 중 끊김을 재는 데 씀, research R-14).
- **로그인**: 로그인하지 않으면 첫 화면 `/`에 스킬 소개와 설치가 한 장으로 보이고(이슈 #614, #633, #669. 수와 탐색 기록은 저장소에서 센 `landing.json`, 지도 보드는 실제 기록에서 뽑은 `board.json`, 조사 자료는 부르지 않음. 색과 글씨 크기를 정할 때까지 주소의 `?color=navy|paper|ink`, `?size=1|2|3`으로 골라 봄), 나머지 경로는 모두 `/login`으로 간다(FR-001). 쓰는 도중 세션이 끝나면 `/`에서도 `/login`으로 간다.
- **역할**: 역할이 맞지 않으면 메뉴에서 빠지고, 주소로 들어오면 "권한 없음" 화면이 뜬다. 최종 판정은 서버의 `x-auth`다([openapi.yaml](./openapi.yaml)).
- **역할 칸 표기**:
  - **본인** = 로그인한 누구나(일반 사용자와 **운영자 모두**), 자기 자원만 — spec 권한표 첫 줄
  - **member** = 그 조직의 구성원 또는 관리자
  - **admin** = 그 조직의 관리자
  - **운영자** = `user_role='operator'`

| 경로 | 화면(SD_02) | 역할 | 주 API | 디자인 시작점 |
|---|---|---|---|---|
| `/login` | 로그인(켜져 있으면 수업용 체험 계정) | 누구나 | `POST /auth/login` · `GET /auth/guest` | 스타일 가이드 |
| `/` | 로그인 전: 스킬 소개와 설치. 로그인 뒤: HOME 새 조사 적기(S1 구상)와 최근 조사 셋 | 누구나(새 조사는 본인) | `GET /cases` · `POST /cases` | `design/01_화면1_구상과범위.html` |
| `/cases` | 내 조사(카드 목록). `?show=examples`는 예시 | 본인 | `GET /cases` | — |
| `/cases/:id/scope` | S1 범위안. 옛 주소 `/cases/new`는 `/`로 보냄 | 본인 | `/cases` · `/scope` · `/scope/approve` · `/clarify` · `/questions` | `design/01_화면1_구상과범위.html` |
| `/cases/:id/shelf` | S2 서가(서가·고른 이유·순서도·숫자 증명·못 본 곳) | 본인 | `/shelf` · `/flow` · `/proof` · `/selection` · `/candidates/{id}/my-reason` | `design/02_화면2_조사과정.html` |
| `/cases/:id/concepts/:cid` | S3 개념 카드 | 본인 | `/concepts/:cid` | `design/03_화면3_개념카드.html` |
| `/cases/:id/method` | 방법론 도입 템플릿 | 본인 | `/cases/:id/method-template` | — |
| `/cases/:id/extra` | S4 볼 곳 추가 | 본인 | `/extra-scope` | `design/05_화면5_새판승격.html`의 차이 표 [추론] |
| `/cases/:id/setup/:sid` | S5 셋업 | 본인 | `/setups` · `/trials` · `/download` | `design/04_화면4_셋업.html` |
| `/env-card` | 내 도구(옛 이름 내 환경 카드) | 본인 | `/env-card` | — |
| `/settings/tokens` | 에이전트 토큰(ci 토큰 발급 칸은 운영자에게만 보임) | 본인 | `/agent/tokens` | — |
| `/orgs/:org/overlay` | S6-M 조직 서가 | member | `/overlay` · `/gaps` · `/reuse` · `/access-requests`(POST) · `/access-requests/mine`과 자기 서가의 결정 | `design/06_화면6_조직서가.html` |
| `/orgs/:org/admin` | S6-A 조직 관리자 | admin | `/policies` · `/policies/history` · `/access-requests`(GET·거두기, 자기가 낸 요청 물리기, 자기 서가의 허용과 거절) | 같음 |
| `/ops` | S0 운영 콘솔(판·채점표·승인·알림·릴리스) | 운영자 | `/ops/*` | `design/05_화면5_새판승격.html` |
| `/ops/training` | 데이터 변화(배우는 데이터의 표, 새로 만들기, 증강, 고치기, 검사, 저장, 저장한 데이터의 이력과 그 데이터로 배운 모델. 학습과 배포는 모델 변화에서) | 운영자 | `/ops/training/*` | — |
| `/ops/model` | 모델 변화(지금 모델과 새 모델을 나란히: 판, 어떤 모델인지, 배운 데이터, 상태 말 여섯, 배포, 저장한 데이터의 다시 학습, 학습의 기록) | 운영자 | `/ops/versions` · `/ops/versions/{version_id}/promote` · `/ops/training`(GET) · `/ops/training/runs` | — |
| `/ops/rollout` | 롤백과 Pod 상태(배포의 네 걸음, 지금 답하는 모델, 바로 앞 판으로 되돌리기, 뜨지 못한 Pod의 알림) | 운영자 | `/ops/models` · `/ops/state` · `/ops/versions/{version_id}/rollback` | — |
| `/ops/models` | 모델 관리(버전 표: 어떤 모델인지와 배운 데이터까지, 앞 판 어느 것으로나 되돌리기, 이력, 다시 맞추기) | 운영자 | `/ops/models` · `/ops/models/realign` · `/ops/versions/{version_id}/rollback` | — |
| `/ops/service` | 서비스 상태(고장 난 것 먼저, Pod, 배포, 사건, CPU와 메모리, 요청, 교체의 기록과 가용률. 보기만) | 운영자 | `/ops/state` · `/ops/rolls` | — |
| `/ops/drift` | 드리프트 관제(세 신호와 경보 기록, 답의 비율, 점수의 분포, 시험용 요청 보내기. 학습과 배포는 시작하지 않음) | 운영자 | `/ops/drift` · `/ops/drift/practice` | — |
| `/ops/admin` | 계정·조직·설정·보관 기간 | 운영자 | `/admin/*` | — |

운영 콘솔의 다섯 화면(`/ops/training`, `/ops/model`, `/ops/rollout`, `/ops/models`, `/ops/drift`)은 위에 같은 한 줄을 보인다: 지금 답하는 모델, 배운 데이터, 시험 묶음(`/ops/models`에서 읽음). 판의 이름은 어디서나 번호와 괄호 안의 해시이고, 누르면 그 줄로 간다: 데이터는 `/ops/training#D3`, 모델은 `/ops/models#v0.1.7`

**공통 컴포넌트**(SD_02 §3, `frontend/src/components/`):

- `EvidenceChip`+`SourceDrawer`(C1)
- `ConfidenceBadge`(C2 — 색+글자)
- `ScopeCard`(C3)
- `GateBlock`(C4 — 닫기 없음, 문구는 `GET /gates/:id?screen=&variant=`, 잠긴 버튼 hover = 첫 줄)
- `VersionBadge`(C5)
- `ProgressRail`(C6 — S0 제외)

**못 본 곳과 이유**(S2, **사람 확인 전**): 수집이 막힌 곳의 목록과 이유 옆에 **"이름만 아는 곳 n"** 칸을 따로 둔다. 범위안에 이름만 적히고 링크가 없는 곳이다(`/proof`의 `name_only`). 이름과 이유를 펼쳐 볼 수 있고, 숫자 증명 네 칸과 진행 레일의 '못 본 곳 n'에는 더하지 않는다.

**잠금 규칙**: 화면은 미리 잠가 보일 뿐이다. API가 409 `GateBlock`을 돌려주면 그대로 그린다(최종 판정은 서버, FR-107).

**키보드**(FR-106):

- 서가 표: ↑↓ 행 이동, Space 체크, Enter 근거 드로어, Esc 닫기
- 잠긴 버튼: `aria-disabled` + 포커스 가능

Playwright 시험이 마우스 없이 US2 흐름을 끝낸다.
