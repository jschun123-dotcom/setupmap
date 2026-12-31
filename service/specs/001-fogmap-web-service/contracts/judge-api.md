# 계약 — 판정 모델 서빙 `fogmap-judge` (최소 ML 심장)

**Revised** 2026-12-22 (5판) — 결정 054·055, 재검토 #1·3·4·5·6·7, PR #235 검토 1·2 반영. 이유와 전체 절차는 [research.md](../research.md) R-08·R-14·R-19·R-20.

- **배치**: 쿠버네티스 `my-namespace`, Deployment `fogmap-judge`, 포트 8000. Service는 ClusterIP(80 → 8000), **`tunnel` 라벨 없음**.
- **호출자**: 웹 파드만. 주소는 `http://fogmap-judge`(`FOGMAP_JUDGE_URL`). `/predict`·`/rank`는 Bearer 공유 토큰을 요구한다. 토큰 값은 k8s Secret에만 둔다.

## 엔드포인트

| 메서드·경로 | 요청 | 응답 | 규칙 |
|---|---|---|---|
| `GET /health` | — | `200 {"status":"ok","version":"…","model_loaded":true,"model_version":"…","data_hash":"…"}` · 준비 전 `503` | 토큰 없이 열림. readinessProbe. **뜰 때 고정 예제로 `/predict`와 `/rank` 경로를 실제로 한 번 돌려 성공해야 200이 된다.** `version`은 이미지 판(`VERSION`) — 모델이 그대로인 교체를 구별하는 값 |
| `POST /predict` | `{"purpose":"…","candidate":{"name":"…","kind":"…"}}` | `{"confidence":0~1,"model_version":"…"}` | 토큰 필수(401). 빈 문자열 → 422, 4,000자 넘는 입력 → 400 |
| `POST /rank` | `{"purpose":"…","candidates":[…]}` (≤200) | `{"order":[{"index":0,"confidence":…}],"model_version":"…"}` 항목마다 `"reason"`(R2부터): 점수를 크게 움직인 피처 둘까지와 그 크기. 예 `"유사 연구 사용률 +0.82, 이름 유사도 -0.10"` | 토큰 필수. 같은 입력이면 같은 순서 |

**`kind`의 쓰임**(결정 076): `package`·`method`·`task`면 비슷한 연구가 그 후보를 썼는지도 본다(그 피처를 고른 판에서). 비우거나 다른 값이면 그 칸만 '기록 없음'으로 두고 답한다. 요청과 응답의 꼴은 그대로다. 웹은 자리 번호에서, 쓰던 AI의 도구는 후보를 모을 때 적은 자리에서 종류를 정하고 두 표가 같다(결정 090, `POST /api/v1/agent/rank`의 `kind`). 자리를 적지 않은 후보와 0.4.0까지의 도구는 종류 없이 온다.

**자료 판의 더한 칸**(결정 076): `pairs.jsonl`의 줄마다 `paper`(논문 제목 번호, 겹침 검사에도 씀)·`fold`·`month`·`kind`가 있어야 학습한다. 낱말 규칙이나 설명 유사도를 고른 판은 `about`(후보의 공개 설명, 없으면 빈 글)도 있어야 한다. 없으면 끝 코드 2다. 후보 쪽 값은 자료 판이 아니라 학습할 때 서빙과 같은 함수로 뽑는다.

**피처와 분류기**(결정 081): `model_config.yaml`의 `features`와 `learner`가 정한다. 이름은 `app/model.py`의 `FEATURES`, 학습과 서빙은 같은 함수(`values`, `columns`)로 센다. 고른 목록은 모델 파일에 적혀 서빙이 그대로 따른다. `only_record` 줄은 가르치지 않고 쓴 기록으로만 센다.

**사용자 경로에서 부르는 API**: 웹의 `GET /api/v1/judge/check`([openapi.yaml](./openapi.yaml)). 웹이 서비스와 같은 연결부(`judge_client`)로 고정 예제의 `/rank`를 부르고 순서와 판을 돌려준다. 교체 시험과 release의 verify가 이것을 부른다. 두 번 불러도 실패하면 503이다. 현행 판이 없을 때와, 첫 판을 배포하면서 새 파드가 준비되기 전까지도 503이다. 준비된 뒤에는 마침 전이라도 200이라 verify가 이것으로 확인한다.

**`purpose`의 꼴**: 글자열 하나라는 계약은 그대로다. 웹은 상황, 하고 싶은 것, 바라는 결과를 줄바꿈으로 나눈 세 줄로 보낸다(`modules/m05_judging/purpose.py`. 빈 칸은 줄이 없음). 세 줄이면 모델이 셋째 줄에서 바라는 결과를 따로 읽고, 아니면 그 피처만 비운다. 줄을 모르는 옛 판은 줄바꿈을 띄어쓰기로 읽어 그대로 답한다.

## 저장소 안 판정 모델 파일

```text
judge/
├── DATA_VERSION        # 데이터 판 해시 8자
├── VERSION             # 이미지 태그 — 이 파일이 바뀐 push에만 사슬이 돎(같은 태그면 validate에서 멈춤)
├── gate.yaml           # 결정 052 Q43 규칙, 로드맵 숫자(이미지·메모리 1GB, 학습 2분, p95 150ms), 주요 지표 recall@3과 최소 점수, 보조 지표 이름, devset sha256·부트스트랩 설정 — 결정 065와 077로 두 번 바꿈. Q64의 답과 새 시험 묶음을 넣은 뒤 R1부터 R5까지 고정
├── model_config.yaml   # 학습기·하이퍼파라미터
├── prepare_exclude.py  # 자료 준비 때만: 학습 제외 목록 만들기(R-20)
├── train.py · evaluate.py · requirements-train.txt · requirements-serve.txt
├── app/                # 서빙 코드
├── Dockerfile          # 단계 train → 최종(python:3.12-slim, USER 1000)
├── k8s/                # deployment.yaml · service.yaml (Secret은 이름만)
└── SOURCE_COMMIT       # 학습 코드 출처 커밋
```

## 파이프라인 (헌법 순서: validate → build → smoke → promote → deploy → verify)

```text
validate ─▶ build ─▶ smoke ─▶ record(when: always) ─▶ release(10분 뒤 저절로: promote → deploy → verify)
```

| 작업 | 하는 일 | 실패하면 |
|---|---|---|
| validate | 시험, VERSION 새 값, 비어 있는 설정 칸, 시험 묶음이 릴리스 표와 현행 판의 것과 같은지, MANIFEST 해시, 비밀값, 기록 API 응답 확인, **현행 판 번호를 `base_version_id`로 고정**, 변화 종류 정하기(`change_kind.py`) | 멈춤. 판으로 세지 않음 |
| build | 기본 이미지 ID 기록 → train(필요한 종류만) → 후보 이미지(임시 이름) → p95·메모리·크기 재기 → `evaluate.py`(**모든 종류에서** 후보의 `/rank`로 동결 비교 묶음을 돌림. 현행 판의 이미지도 같은 문제를 풀고, 러너에 현행 판의 평가 기록이 없으면 그 순서로 현행 판의 값을 다시 셈(#626). 현행 판의 이미지도 없으면 그 판의 커밋과 학습 기록의 모델 파일로 임시 이미지를 지어 풀게 하고, 모델이나 자료의 해시가 판 기록과 다르면 보류하고 까닭과 할 일을 적음) → 끝 코드 0일 때만 최종 이름. 이미지 내용 비밀값 검사 | 끝 코드 그대로 작업 실패. 후보 이미지는 지움. 산출물(`stage.json`·`eval_report.json`·`card.json`)은 언제나 올림(`artifacts: when: always`) |
| smoke | 최종 이미지를 띄워 `/health` 200, 판 일치, 계약(토큰 있음 200·없음 401), 고정 예제 확신도 = `card.json` | 작업 실패, 최종 이름을 지움 |
| **record** | 산출물을 읽어 `POST /ops/pipeline/report`. **앞 작업이 실패해도 돈다.** 네트워크 실패는 두 번 다시 시도 | 기록이 없으면 release를 시작할 수 없음 |
| **release** | 관문을 통과하고 `ops.promote_wait_minutes`(시작값 10분) 뒤 저절로 도는 작업(결정 068). 시작하면 `turn`으로 멈춤·보류·승인 대기를 다시 읽고, 걸리면 올리지 않고 끝냄. 장애 연습(`R5_FAULT`)은 사람이 누름. `resource_group: my-namespace-deploy`. 아래 표 | 되돌림 절차 |
| **rollback** | 수동 파이프라인 `ROLLBACK=judge`. 같은 `resource_group`, 취소 불가. 아래 '되돌리기 작업' | 잠금이 만료되면 다시 돌림 |

### `evaluate.py`·`train.py`의 끝 코드

| 끝 코드 | 뜻 | 판 상태 |
|---|---|---|
| 0 | 관문 ①~⑤ 모두 통과(첫 판은 ①·④·⑤로 판정하고 ③의 분야별 값은 재어 남김) | passed(되돌릴 수 없는 일이면 awaiting_approval) |
| 1 | 관문 탈락 또는 누수 | failed |
| 2 이상 | 못 잼 — 제외 목록 미준비, devset 해시 불일치, 실행 오류 | held |

판정 순서와 단계별 필수 칸은 [data-model.md](../data-model.md) §4-1이 정본이다. 헌법의 "0이면 통과, 0이 아니면 이미지 없음"은 그대로다.

### 변화 종류

현행 판의 `code_commit`과 지금 커밋 사이에 바뀐 `judge/` 파일로 정한다. `VERSION`은 판단에서 뺀다.

| 종류 | 바뀐 파일 | 새 학습 run | 증거 |
|---|---|---|---|
| baseline | 현행 판 없음 | 있음 | R1 |
| redeploy | `VERSION`만 | **없음** | R1 재교체 |
| code | `app/`(`encoder.py`·`model.py` 빼고)·`Dockerfile`·`k8s/`·`requirements-serve.txt` | **없음** | R2: 학습 run 수 그대로, `mlflow_run_id` 같음 |
| data | `DATA_VERSION`·`MANIFEST.json`(재서 적는 칸 `shape`만 다르면 뺌, #522) | 있음 | R3: data_hash 다름, devset_sha 같음 |
| model | `train.py`·`model_config.yaml`·`app/encoder.py`·`app/model.py`·`requirements-train.txt` | 있음 | R4: devset_sha 같음, 비교표 |
| mixed | code·data·model 가운데 둘 이상 | 있음 | — |
| incident | 수동 파이프라인 `R5_FAULT` | 없음 | R5 |

- **관문 ① = 단순 규칙보다 뚜렷이 나음, ⑤ = recall@k ≥ 최소 점수**(결정 065, 값은 `gate.yaml`의 `k`·`min_recall_at_k`. 최소 점수는 릴리스마다 적고 `judge/RELEASE`의 이름으로 고름). recall@k는 위 k개 안에 실제로 쓰인 후보가 든 비율(그룹 평균. 그룹은 저장소를 하나라도 함께 쓰는 논문들)이고 놓침@k = 1 − recall@k다. ①은 그룹마다 뺀 차이의 구간이 0보다 낮아야 통과. 보고서의 `miss10*`에는 놓침@k, `random_*`와 칸 `random`에는 단순 규칙이 들어간다(열 이름은 옛것 그대로). 보조 지표 `extras`(hit·precision·f1·accuracy·roc_auc)는 보고서·산출물의 `card.json`·학습 기록에 남기고 판정에 쓰지 않는다. 현행 판과 견주는 규칙(②·③)과 따로 보며 둘 다 통과해야 한다.
- **서버의 다시 판정**(#464): 서버는 보고의 끝 코드와 칸의 글을 믿지 않는다. **아래 표에서 그 판에 꼭 있어야 하는 칸이 숫자에서 모두 통과로 다시 나올 때만 통과로 받는다.** 숫자로 탈락이면 칸의 글과 상관없이 탈락이다. 숫자가 빠지거나 꼴이 틀리면(글자, null, NaN, 무한대, 음수, 0~1을 벗어난 비율, 뒤집힌 구간, 0 이하의 시간과 크기) 칸에 무엇이라고 적었든 통과가 될 수 없다. 글과 숫자가 어긋나도 보류다. 까닭을 남긴다.

  | 칸 | 꼭 있어야 하는 숫자 | 꼭 있어야 하는 판 |
  |---|---|---|
  | `random` | `simple_diff`의 mean·lo·hi, `random_miss10`·`random_lo`·`random_hi` | 모든 판 |
  | `recall` | `miss10`·`miss10_lo`·`miss10_hi` | 모든 판 |
  | `domain_values` | `domain_json`에 도메인 다섯의 miss10·lo·hi | 모든 판 |
  | `p95`·`memory`·`image` | `p95_ms`·`memory_mb`·`image_mb` | 모든 판 |
  | `leak` | `leak_overlap`(0) | 모든 판 |
  | `champion` | `champion_miss10`·`champion_lo`·`champion_hi` | 첫 판(baseline)이 아닌 판 |
  | `domain_champion` | 위의 `domain_json`과 저장된 견준 판의 것 | 첫 판이 아닌 판 |
  | `train_seconds` | `train_seconds` | 학습한 판(baseline·data·model·mixed) |
  | `rank200` | `rank200_p95_ms` | R6부터(0.1.9보다 뒤) |
  | `slices` | `slice_interval`, 여덟 부분의 questions·groups·recall·lo·hi. 첫 판이 아니면 `champion_recall`과 `diff`도 | R6부터 |
  | `unseen` | `unseen`(questions·groups·recall·champion_recall·diff, `domains`에 도메인 다섯, `kinds`에 종류 셋과 `tools_and_methods`도 같은 꼴. 문제 수의 합이 서로 맞아야 함), `unseen_margin` 0.03 | R6부터 다시 학습한 판(첫 판 빼고) |

  해당 없음은 보고의 글이 아니라 변화 종류와 판 번호로 서버가 정한다. R1~R5b의 보고에는 `slices`와 `rank200`이 원래 없다. 현행 판과의 비교와 도메인마다의 비교는 `base_version_id`로 찾은, 서버가 저장해 둔 견준 판의 값으로 한다. 보고의 `champion_*`가 저장된 값과 저장할 때의 반올림(소수 여섯 자리)보다 더 다르면 보류하고 까닭을 남긴다. 최소 점수는 판 번호로 고른다(0.1.5까지 0.40, 그 뒤 0.50). `gate_spec_sha`와 `devset_sha`는 보고의 바깥과 `report` 안을 둘 다 보아 그 판이 따라야 할 파일의 것과 다르면 보류한다. `gate.yaml`이 바뀌면 `judge_gate.py`의 `GATES`에 줄을 더하고 웹을 판정 모델보다 먼저 배포한다(안 하면 새 판이 보류됨). `report` 안의 해시는 칸이 없을 때만 넘기고, 적혀 있으면 빈 값도 틀린 것으로 본다.
- **적기만 하는 칸**: `extras`(보조 지표)와 `calibration`(점수와 실제 비율의 견줌: `n`, `used`, `ece`, `brier`, `bins` 열 칸, `kinds` 종류마다. 못 재면 null, #504, 결정 123). 게이트도 서버도 판정에 쓰지 않는다.
- **서버가 확인하지 못하는 것**(#464): 서버는 문제마다의 결과와 시험 묶음을 받지 않으므로 보고에 적힌 아래 숫자는 맞다고 믿는다. 믿은 숫자로 판정만 다시 한다.
  - 새 판의 놓침과 구간(`miss10*`, `domain_json`, `slices`의 recall과 구간)
  - 짝지은 차이와 그 구간(`simple_diff`, `slices`의 `diff`). 문제마다의 짝이 있어야 셀 수 있음
  - 단순 규칙의 값(`random_*`)과 현행 판의 종류마다의 값(`slices.kind`의 `champion_recall`)
  - p95, 후보 200개의 p95, 메모리, 이미지 크기, 학습 시간, 누수 건수
  - 적힌 해시의 파일로 정말 쟀는지
  - 짝지은 차이의 평균(`mean`)이 보고의 다른 값에서 뺀 것과 맞는지, `slices.domain`의 값이 `domain_json`이나 저장된 값과 맞는지는 셀 수 있지만 아직 보지 않는다
- **부분별 하락(칸 `slices`)과 후보 200개의 응답(칸 `rank200`)**(결정 098·101, R6부터): build 가 후보를 띄우기 전에 현행 판의 이미지를 띄워 같은 문제를 풀게 하고(`evaluate.py ranks`), 도메인과 종류마다 그룹끼리 뺀 recall 차이의 구간(`gate.yaml`의 `slice_interval`)을 낸다. 구간이 통째로 0 아래인 부분이 있으면 탈락, 분명하지 않지만 `slice_warn_drop`보다 많이 내려가면 `warnings`와 `reasons`에 경고로 남기고 판정은 그대로다. 현행 판의 이미지가 없거나 풀지 못하면 못 잼(끝 코드 2). 순서 파일은 산출물에 남기지 않는다. 서버도 다시 본다: 판 번호가 0.1.9(R5b)보다 뒤이면 `slices`에 도메인 다섯과 종류 셋이 모두 맞는 꼴로 있고 `slice_interval`, `rank200_p95_ms`, 두 칸의 통과가 있을 때만 통과로 받고, 아니면 보류하고 까닭을 남긴다. `slice_interval`은 0.994여야 하고(다르면 보류), `rank200_p95_ms`가 2000을 넘으면 칸의 글과 상관없이 탈락이다. 부분마다의 `state`도 차이의 숫자로 다시 정해, 어긋나면 보류한다(숫자로 탈락이면 탈락). 화면과 알림의 경고 수는 서버가 정한 것이다. 첫 판(baseline)은 차이 없이 값만 있으면 된다.
- **처음 보는 분야(칸 `unseen`)**(결정 154, R6부터 다시 학습한 판): 도메인을 하나씩 통째로 빼고(가르치는 줄과 쓴 기록 모두) 배워 그 도메인을 푼 recall@3을 현행 판과 견준다. 모은 차이의 구간의 아래 끝이 `-unseen_margin`보다 낮으면 탈락. 도메인과 종류마다의 값은 적기만 한다. 서버도 숫자로 다시 보고, 값이 없거나 여유가 다르면 보류한다.
- **①의 기준(baseline)**: `gate.yaml`의 `simple_rule`이 고른다. `random`(무작위 순서의 기댓값) 또는 `used_by_similar_10`. 둘 다 재서 보고서의 `baselines`에 남기고 고른 것으로만 판정한다. 비어 있으면(Q64의 답 전) 끝 코드 2이고 validate가 먼저 멈춘다.
- **`used_by_similar_10`**(결정 077): 목적이 가장 비슷한 연구 열 곳이 많이 쓴 것부터. `evaluate.py --pairs`로 받은, 모델이 배운 것과 같은 학습 짝에서 센다(카드의 `pairs_sha`와 다르면 끝 코드 2). 문제를 낸 연구 자신과 먼저 나오지 않은 연구는 보지 않는다. 모델 쪽은 자료 판 검사가 막는다: 비교 묶음의 논문이나 그 첫 달부터 나온 연구가 학습 짝에 있으면 끝 코드 1. 그래서 `devset.jsonl`의 문제마다 `paper`와 `month`가 있어야 한다.
- **관문 ①~⑤는 모든 종류에서 새로 잰다.** 학습하지 않는 종류는 모델 파일만 현행 판에서 받고(sha256이 같아야 함, `model_from_version_id`), 재학습 없이 새 서빙 코드로 동결 비교 묶음을 다시 평가한다. 정렬이나 전처리가 나빠진 판은 여기서 떨어진다.
- 러너 폴더에 자료만 넣고 `DATA_VERSION`을 안 바꾸면 아무것도 돌지 않는다.

### release 단계

| 순서 | 부르는 것 | 하는 일 | 실패·멈춤이면 |
|---|---|---|---|
| 1 | `POST …/versions/{id}/begin` | 잠금 + 재확인(passed · [승격 진행] · 승인 · 평가 때 고정한 `base_version_id` = 지금 현행 판). 직전 이미지·별칭·현행 판을 돌려줌. 첫 판이면 모두 null | 409와 이유. 아무것도 바뀌지 않음 |
| 2 | MLflow 별칭 → `POST …/promoted` | **배포를 시작하는 요청.** 멈춤 확인과 DB 현행 판 이동·`step=deploying`을 한 트랜잭션에서. 멈춤이 먼저 와 있으면 409이고 3으로 가지 않음. 그 뒤에 온 멈춤은 '끝'에서 되돌리기로 끝냄. 첫 판이면 이때부터 마침까지 `/api/v1/health`가 `starting`·200 | 별칭을 직전 값으로 → 5 |
| 3 | `kubectl apply` | 첫 판이면 만들고, 아니면 이미지가 바뀜 | 4와 같음 |
| 4 | `rollout status --timeout=120s` → `/judge/check` 반복 → `/health` | 새 `version`·`model_version` 확인 | Deployment(직전 번호로 undo) → 별칭 → 5. **첫 판이면 셋 다 빈 상태로**(Deployment·별칭·DB 현행 판을 지움) |
| 끝 | `POST …/finish` | 세 값 일치 + 멈춤 요청 없음 + 배운 웹의 자료에 삭제 요청 없음 → `deployed=true`, 잠금 놓음 | 409면 4의 실패와 같음 |
| 5 | `POST …/rolled-back` | DB 현행 판을 직전 값으로, `rolled_back`, `ops_action(auto_rollback)`, 알림, 잠금 놓음. promote 전 실패면 상태는 passed 그대로. **멈춤 요청이 있었으면 promote 전이든 뒤든 `stopped`로 확정**(다시 배포 안 됨) | 잠금 만료 뒤 `worker`가 알리고 정리(`rollback` 작업으로도 됨) |

### 되돌리기 절차 — `worker`와 `rollback` 작업(`ROLLBACK=judge`)이 함께 씀

보통은 `worker`가 한다(결정 056). `rollback` 작업은 웹이 죽었을 때도 쓰는 예비 길이고 배포와 같은 묶음(`my-namespace-deploy`)이다. 둘 다 아래 1의 배포 잠금을 쥐어야 시작하므로 배포와도, 서로도 겹치지 않는다. 서버 셸에서 직접 되돌리지 않는다.

1. `POST …/versions/{id}/begin`에 `mode=rollback` — id는 만료된 잠금이 있으면 그 잠금의 판(`GET …/current`의 `expired_lock_version_id`. 현행 판이 없어도 됨), 없으면 현행 판. 감시 알림(`rollback_needed`), 운영자 [직접 되돌리기] 요청, 만료된 잠금 가운데 하나가 있어야 잠금을 준다. 직전 판의 세 값을 돌려준다.
2. Deployment(직전 번호로 undo) → `rollout status`와 답 확인 → 삭제 요청 다시 보기(`GET …/current`의 `rollback_barred`) → MLflow 별칭 → `POST …/rolled-back`. 그 사이 돌아갈 판이 배운 자료에 지워 달라는 요청이 왔으면(별칭을 옮긴 뒤면 `rolled-back`이 409) 본래 판의 Deployment와 별칭으로 돌아와 `failed_step=barred`로 끝낸다. 현행 판은 그대로이고 '되돌리기 실패'로 남는다. `begin`의 답에 `going_home`이 참이면 앞선 시도가 본래 판으로 돌아오다 멈춘 것이라, 앞 판으로 가지 않고 같은 길로 본래 판만 세워 끝낸다. 첫 판이 배포 중에 죽어 직전 판이 없으면 Deployment·별칭·DB 현행 판을 빈 상태로 만든다(있는 것만 지움).
3. `/health`와 `/judge/check`로 직전 판인지 확인한다. 빈 상태로 돌아갔으면 `/api/v1/health`가 `judge.status=none`·200인지 본다.

## 배포 후 감시 (웹 파드의 `worker`)

- 배포 잠금이 있는 동안은 보지 않는다.
- 준비된 판정 파드가 없는 상태가 이어지면 숫자와 상관없이 되돌림 대상이다.
- 호출은 판 번호와 함께 세고, **현행 판의 배포가 끝난 뒤 호출만** 본다. 창은 마지막 배포·되돌리기가 끝난 시각부터 새로 시작한다. 그래서 이전 판의 실패가 새 판에 섞이지 않는다.
- 한 창(`judge.watch_window_s`=300초)에서 시도(`judge_call_stat.attempts`)가 `judge.min_calls`=20번보다 많고 실패율이 `judge.error_rate_max`=0.05보다 크면 되돌림 대상이다. 세 숫자는 **근거 자료 없는 시작값 [추론]**(결정 055, 사람 확인 전)이고 설정으로 둔다. 비우면 기록만 한다.
- 대상이면 `worker`가 알림(`rollback_needed`)을 남기고 위 절차로 **사람 없이 되돌린다**(결정 056). 끝나면 `rolled_back` 알림을 낸다. 방에 닿지 않아 실패하면 알림만 남기고, 사람이 `rollback` 작업을 누른다.
- 판정 분포 변화는 알림만 하고 자동 되돌림은 하지 않는다(헌법 V).

## 매니페스트 (헌법 V)

- **image**: 고정 태그 · **imagePullPolicy**: `IfNotPresent` · **readinessProbe**: `GET /health` · **resources**: requests·limits ≤ 1Gi · **Service 라벨**: 없음(`tunnel: "on"`은 `fogmap-web`에만)
- `replicas: 1` · `maxSurge: 1` · `maxUnavailable: 0` · `preStop: sleep 5` · env `DATA_VERSION`. Secret 이름은 판마다 새로 한다(undo 대비).

## 장애 주입 (R5)

환경 변수 `JUDGE_FAULT`를 읽는 분기를 둔다. 기본은 없음이고, build·smoke는 이 변수 없이 돌므로 통과한다.

| 값 | 무엇이 깨지나 | 잡는 곳 | 사용자 요청 |
|---|---|---|---|
| `ready_fail` | `/health`가 계속 503 | verify의 rollout 시간 초과 → 되돌림 | 옛 파드가 계속 받음 — 실패 0 |
| `predict_500` | `/predict`·`/rank`가 언제나 500 | 뜰 때의 고정 예제가 실패해 **준비 상태가 되지 않음** → 위와 같음 | 새 파드가 요청을 받기 전에 걸림 — 실패 0 |
| `first_try_500` | 준비된 뒤, 첫 시도만 500이고 다시 부르면 성공 | release를 지나 **배포 후 감시**가 시도 실패율로 잡음(정한 값 300초·20번·5% 그대로) → 알림 → **`worker`가 사람 없이 되돌림**(결정 056) | 웹이 한 번 다시 불러 성공 — 실패 0, 시도 실패만 쌓임 |

- 실행: 장애마다 `VERSION`을 새 값으로, `RELEASE`를 그 릴리스 이름으로 올린 커밋을 `[skip ci]`로 push하고(장애 둘에 같은 태그를 쓰지 않음), 수동 파이프라인에 `R5_FAULT`를 준다. release가 그 값을 매니페스트의 env로 넣는다. 일반 push에서는 쓸 수 없다(`rules: if: $CI_PIPELINE_SOURCE == "web"`).
- 준비된 뒤에 `/predict`가 완전히 죽는 장애는 replicas 1이라 되돌릴 때까지 사용자 요청이 실패할 수 있다. 이 경우의 0건은 주장하지 않고, 되돌리는 데 걸린 시간을 기록한다.

## 웹이 부르는 파이프라인 (이슈 #582, 결정 148, 151)

운영자가 학습 자료 화면에서 누르면 `worker`가 GitLab의 트리거 주소를 부른다. 기본 브랜치이고 값의 꼴이 맞을 때만 파이프라인이 생기며, 판정 모델 작업만 돈다.

| 누름 | 넘기는 변수 | 도는 작업 |
|---|---|---|
| [다시 학습] | `JUDGE_DATA`(저장한 자료 판의 해시 앞 8자), `JUDGE_NEXT`(새 판 번호. 웹이 정함) | validate, build, smoke, record |
| [배포] | `JUDGE_DEPLOY`(통과한 판의 번호), `JUDGE_TICKET`(부를 때마다 새로 만드는 표. GitLab의 답보다 작업이 먼저 와도 웹이 알아보게) | release 하나. 학습의 산출물 대신 웹의 기록(`package`)을 받음 |

- **자료**: 바탕 판은 지금처럼 러너의 폴더에서 읽고, 웹에서 더한 줄은 `GET /ops/pipeline/training/{해시}`로 받아 `scripts/training_merge.py`가 합침. build는 validate와 같은 것을 다시 만들어 해시로 견줌. 받은 줄과 합친 자료는 산출물에 넣지 않음
- **합칠 때 만드는 것**: 라벨, 연구와 그룹과 묶음 번호, 도메인(`other`), 안 쓴 것, 후보의 설명, 너무 흔한 것. 안 쓴 것은 함께 올린 다른 출처가 쓴 것에서 뽑고 모자라면 바탕 판에서 채움. 안 쓴 것이 빈 질문이 하나라도 있으면 멈춤
- **변화 종류**: `data`. 자료 말고 다른 변화가 저장소에 남아 있으면 멈춤(한 번에 하나만)
- **이름**: `RELEASE` 파일 대신 웹이 R6부터 차례로 줌. 게이트의 최소 점수는 이 이름으로 고름. 웹이 쓴 이름과 번호를 저장소의 판이 다시 쓰면 validate가 멈춤
- **그 뒤 저장소에서 올리는 판**: 현행 판이 웹의 자료로 배웠으면 같은 자료를 합쳐서 잼(옛 자료로 돌아가지 않게). 바탕 판을 바꾸는 판은 멈춤
- **배포**: 저절로 승격하지 않음(`hand_only`). 학습한 뒤 `judge/k8s`가 바뀌었으면 배포하지 않음
- **부르는 열쇠의 힘**: 트리거로 넘긴 변수는 프로젝트 변수보다 앞섬. 그래서 부른 파이프라인에서는 웹의 주소를 코드에 적힌 것으로 고정함(`pipeline_api.py`). 다른 변수까지 막지는 못하므로 열쇠는 배포 자격만큼 조심히 다룸
