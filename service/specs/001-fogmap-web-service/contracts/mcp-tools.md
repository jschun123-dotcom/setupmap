# 계약 — MCP 툴과 스킬 (에이전트 입구, US7)

**Revised** 2026-12-22 — 계획 검토 #10·#16 반영.

- **자리**: 백엔드 안 `/api/v1/mcp`(streamable HTTP). 바깥 주소는 `https://setupmap.example.com/api/v1/mcp`이고 웹 파드가 받는다(research R-02).
- **인증**: `Authorization: Bearer <토큰>`, **kind=agent 토큰만**(R-10). 토큰이 없거나 무효이면 HTTP 401, 사람 세션이나 ci 토큰이면 HTTP 403이다.
- **소유 범위**: `start_research`가 만드는 의뢰의 `owner_user_id`는 언제나 토큰 계정이다. 다른 툴은 그 계정의 의뢰만 다룬다. 남의 `job_id`와 없는 `job_id`는 **같은 오류 `not_found`**를 낸다.
- **빠른 응답**: 어느 툴도 조사 완료를 기다리지 않는다. 툴마다 응답 시간을 기록하고 목표는 평균 0.1초다(지침 §8).
- **같은 엔진·규칙**: 웹 `/api/v1/cases`와 같은 M02·M03 함수를 부르고, 같은 게이트 G1~G4가 걸린다(FR-080).

| 툴 | 입력 | 출력 | 규칙 | FR |
|---|---|---|---|---|
| `start_research` | `{situation?, want?, outcome?, who_where?, scope_when?, have?, cannot?, examples?, level?}` — 세 줄 중 하나 이상. `examples`는 "이런 것처럼" 하고 싶은 주소 셋까지. `level`은 어느 정도로 만들지(`light`·`service`·`expert`), 비우면 정하지 않은 채로 조사 | `{job_id, status, status_text, scope, examples, level, level_text}` | 되돌릴 수 없는 일이면 `awaiting_operator`(G4) | FR-080·083·084·085 |
| `confirm_scope` | `{job_id, skip_reason?, project_types?}`. `project_types`는 사람이 고친 종류의 key 목록. 비우면 짐작 그대로, 빈 목록이면 열에 없음 | `{job_id, status: "researching"}` | **G4 대기 중이면 거부(G4)**. 이어서 G1: `skip_reason`이 없으면 확인으로 본다. 있으면 서버가 ① trim 뒤 공백 아님 ② `scope.skip_confidence` 기준값이 정해짐 ③ 지금 초안의 숫자 확신도(`scope_revision.confidence`, 0~1) ≥ 기준을 모두 확인한다. 하나라도 아니면 오류 `gate_G1`. 생략은 `human_intervention(scope_skip)`에 사유와 함께 기록하고 `v_case_tally.agent_skip`으로 세어 자율 집계에서 뺀다. 열에 없는 종류는 `invalid`. 종류가 바뀌면 그 종류에서만 찾는 자리를 더하거나 빼고 다시 묻지 않고 시작한다(결정 138, Q128). 더 찾는 자리는 처음 준 `scope.project_types.more`에 한 줄로 미리 알린다. 확인을 생략하면서 보낸 종류는 짐작으로 적고, 거절되면 종류도 바뀌지 않는다 | FR-016·080 · 결정 #18 · 결정 110 |
| `get_progress` | `{job_id}` | `{stage, status_text, usage: {searches, pages, tokens}}` | usage = 사건 기록 합계 | FR-081 |
| `get_result_summary` | `{job_id}` | `{items: [{name, reason, source_path: {field, query, site, page_url}}], not_handed: [{name, field, state, reason, page_url?}], model_known: {label, items: [{slot, name}]}, bundle_version}` | 이유·경로가 빠진 항목은 `items`에 내지 않는다. `items`에 없는 후보는 모두 `not_handed`에 까닭과 함께 둔다(`state`: `not_selected` 열어 보고 고르지 않음 · `not_read` 열지 않음 · `incomplete` 골랐지만 경로가 모자람). `field`와 `model_known`의 `slot`의 자리 이름 뒤에 '(범위 확인 때 종류를 고쳐 더해진 자리)'가 붙은 것은 사람이 처음 본 범위안에 없던 자리다. 사람에게 옮길 때 함께 말한다. 부를 때마다 `result_delivery` 한 줄 | FR-082 |
| `get_design_files` | `{job_id}` | `{job_id, files: [{name, text}]}` — 파일 넷(캔버스 열두 칸, 반영지침, 고른 것, json) | 웹과 REST `/agent/cases/{job_id}/handoff`가 주는 것과 같은 글. 반영지침의 맨 위는 이미 있는 비슷한 프로젝트와 다른 점의 AI 초안(결정 095, 글에만 있고 json의 칸은 그대로). 저장된 것만 읽고 없는 칸은 `자료 없음 — 확인 필요`. 끝나지 않은 조사는 `conflict`. 부를 때마다 `result_delivery` 한 줄 | FR-082 · 결정 074 |

**상태 문구**(SD_02 §11과 같은 문자열):

- `scope_pending` → `"범위안 확인 대기"`
- `awaiting_operator` → `"운영자 승인 대기"`

**스킬**: 없음. 쓰던 AI에 넣는 스킬은 `plugin/` 하나다(이슈 #612). 이 입구와 REST `/api/v1/agent/...`는 그대로 두고, 부르는 법은 openapi의 `agent` 태그가 정본이다.

**계약 시험**:

1. 토큰 A의 `job_id`를 토큰 B로 부르면 `not_found`이고, 없는 번호 응답과 바이트 단위로 같다.
2. ci 토큰이나 사람 세션으로 부르면 HTTP 403이다.
3. `confirm_scope`의 `skip_reason`이 `"   "`이거나 기준값이 NULL이거나 확신이 미달이면 `gate_G1`이고, 수집 사건은 0건이다.
4. G4 대기 중 `confirm_scope`는 `gate_G4`이고, 수집 사건은 0건이다.
5. 툴마다 100회 호출의 평균 응답 시간이 기록된다.
6. 같은 구상을 웹과 MCP로 넣으면 G1 차단 사건이 각각 한 줄씩 생긴다.
