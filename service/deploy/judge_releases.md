# 판정 모델 릴리스 R1~R5 순서와 증거

한 번에 하나만 올린다. 앞의 것이 끝나기 전에 다음 커밋을 병합하지 않는다.
서버 명령은 로그인 셸에서 `~/my-project`로 간 뒤 돌린다.

## 릴리스 표

수업 템플릿: 한 번에 하나만 바꾸고, 릴리스 이름 하나를 한 줄로 적는다. 떨어진 판도 적는다. 값을 미리 적지 않는다.

| R | 변화(하나만) | 코드 sha | 데이터 해시 | TEST_HASH | MLflow run | 이미지 태그 | 게이트 | 처음 보는 분야 | 결과 |
|---|---|---|---|---|---|---|---|---|---|
| R1 | 첫 판: 피처 둘(이름 유사도, 유사 연구 사용률), 로지스틱 회귀, 우주 자료 | 2744e91 | cf816155 | 80dda6fd | 2fc3a356 | 0.1.3 | 통과. recall@3 48.6(45.8~51.4), k-NN 규칙보다 +5.9(3.6~8.2), p95 21.3ms, 775MB | 재지 않음 | 배포(12-23 22:01, 파이프라인 541). 앞의 0.1.1은 p95 301ms로 탈락, 0.1.2는 기록 빈칸으로 스스로 되돌아감 |
| R2 | 코드만: 응답에 고른 까닭 칸. 재학습 없음 | 8dcbcf6 | cf816155 | 80dda6fd | 2fc3a356(R1과 같음, run 수 3 그대로) | 0.1.4 | 통과. recall@3 48.6(R1과 같음), p95 19.4ms, 777MB | 재지 않음 | 배포(12-23 23:08, 파이프라인 546). 교체 중 화면과 API 1,564번, 판정 2,777번 가운데 실패 0 |
| R3 | 자료만: 다섯 도메인으로 가르침, 도구 정답을 공식 저장소의 것으로 | 724763f | 7daac9f5 | 80dda6fd | c79398ce | 0.1.5 | 통과. recall@3 49.6(46.7~52.6), 앞 판 48.6과 구간이 겹침, k-NN 규칙(44.8)보다 +4.9(2.9~6.8), p95 21.2ms, 776MB | 재지 않음 | 배포(12-23 23:54, 파이프라인 548). 교체 중 화면과 API 1,452번, 판정 2,562번 가운데 실패 0 |
| R4 | 모델만(앞의 0.1.6은 탈락, 아래 '탈락한 판'): 피처 아홉에 쓴 연구 프로필 유사도(두 칸)를 더하고 분류기를 LightGBM으로. 자료는 그대로 | 58086ca | 7daac9f5 | 80dda6fd | 70648e3a | 0.1.7 | 통과. recall@3 53.9(50.9~56.5), 앞 판 49.6과 구간이 일부 겹침, k-NN 규칙(44.8)보다 +9.1(6.4~11.7), p95 27.8ms, 777MB | 재지 않음 | 배포(12-24 12:10, 파이프라인 571). 교체 중 화면과 API 996번, 판정 1,794번 가운데 실패 0. 판정 확인 주소는 토큰이 없어 재지 않음 |
| R5a | 일부러 고장: 준비되지 않는 판. 재학습 없음 | b23de60 | 7daac9f5 | 80dda6fd | 70648e3a(R4와 같음, 새 학습 기록 0) | 0.1.8 | 통과. recall@3 53.9(R4와 같음), p95 26.0ms, 774MB | 재지 않음 | 배포 작업이 스스로 되돌림(12-24 14:44 시작, 14:46 되돌림, 파이프라인 588). 새 파드가 준비되지 않아 155초 뒤 0.1.7로 돌아가고 작업은 실패로 끝남(뜻한 대로). 떠 있던 파드는 그대로. 재는 동안 화면과 API 1,200번, 판정 2,178번 가운데 실패 0. 판정 확인 주소는 토큰이 없어 재지 않음 |
| R5b | 일부러 고장: 배포 뒤 실패하는 판, 저절로 되돌림. 재학습 없음 | 66613dc | 7daac9f5 | 80dda6fd | 70648e3a(R4와 같음, 새 학습 기록 0) | 0.1.9 | 통과. recall@3 53.9(R4와 같음), p95 24.6ms, 775MB | 재지 않음 | 배포된 뒤 `worker`가 되돌림(12-24 15:17 배포, 15:18:05 0.1.7로 돌아감, 파이프라인 593). 15:17:59에 감시가 '300초 안에 27번 불러 2번 실패'로 알림. 첫 시도 실패 23번, 다시 불러도 실패한 요청 0. 재는 동안 화면과 API 2,892번, 판정 5,169번 가운데 실패 0. 판정 확인 주소는 토큰이 없어 재지 않음 |

**탈락한 판**: 같은 이름으로 다시 올릴 때 앞의 줄을 여기로 옮긴다. 칸은 위와 같고, 여기 적힌 TEST_HASH도 `judge-validate`가 견준다.

| R | 변화(하나만) | 코드 sha | 데이터 해시 | TEST_HASH | MLflow run | 이미지 태그 | 게이트 | 처음 보는 분야 | 결과 |
|---|---|---|---|---|---|---|---|---|---|
| R4 | 모델만: 피처 아홉. 분류기는 규칙이 고른 로지스틱 회귀 그대로 | 20c3049 | 7daac9f5 | 80dda6fd | 0c0617f3 | 없음(0.1.6) | **탈락.** recall@3 48.5(45.3~51.3)로 최소 0.50에 못 미침. 다른 검사는 모두 통과: k-NN 규칙(44.8)보다 +3.7(0.7~6.7), 앞 판 49.6과 구간이 겹침, 누수 열셋, 학습 곡선 정상, p95 28ms, 774MB, 이미지 691MB, 학습 12.7초. hit@3 79.0 | 재지 않음 | 미배포(12-24 02시 무렵, 파이프라인 550). 떠 있는 것은 R3(0.1.5) 그대로 |

| 칸 | 어디서 옮기나 (`~/judge-evidence/<이름>/after.json`의 `latest`) |
|---|---|
| 코드 sha, 데이터 해시, TEST_HASH, MLflow run | `release`의 `code_commit`, `data_hash`, `devset_sha`, `mlflow_run_id`. 앞 8자 |
| 이미지 태그 | `release.image_tag`. 떨어진 판은 `없음` |
| 게이트 | 통과, 탈락, 보류와 recall@3, 기준(baseline)과의 차이. `judge-build`의 `eval_report.json` |
| 처음 보는 분야 | R6부터. 도메인을 통째로 빼고 배운 recall@3의 앞 판과의 차이와 95% 구간. `eval_report.json`의 `unseen`, `evidence.md`의 표. 다시 학습하지 않은 판은 `해당 없음` |
| 결과 | 배포함, 탈락(현행 판 그대로), 되돌림 |

R2와 R5a, R5b는 다시 학습하지 않으므로 MLflow run이 앞 판과 같은 번호다.

**TEST_HASH는 여섯 줄이 모두 같아야 한다.** CI의 첫 작업(`judge-validate`)이 이 표에 적힌 값, 현행 판을 만든 커밋의 값, 지금 값을 견줘 하나라도 다르면 학습하기 전에 멈춘다. R1이 떨어져 현행 판이 없을 때는 표가 유일한 근거라 떨어진 줄도 꼭 적는다. 시험 묶음이 같아도 `gate.yaml`의 다른 줄이 바뀌면 변화 종류 검사가 멈춘다.

## 게이트와 R1의 값

Q64의 답은 **다**이고(결정 082) 그 값이 들어 있다. 다른 안의 값은 견주어 볼 때를 위해 남긴다. 칸을 비우면 `judge-validate`가 멈춰 아무것도 배포되지 않는다.

| Q64의 답 | `gate.yaml` `simple_rule` | `gate.yaml` `min_recall_at_k` | `model_config.yaml` `features`(R1) |
|---|---|---|---|
| 가 | `random` | `0.25` | `[name]` |
| 나 | `used_by_similar_10` | `0.4` | 아래 아홉 |
| **다 (정함)** | `used_by_similar_10` | `0.4` | `[name, near20r]` |

- 아홉: `[name, near20r, broad_task, broad_data, line3, broad_result, popular, recent, desc]`
- 어느 답이든 두 기준과의 차이를 다 재어 보고서의 `baselines`에 남긴다. 판정은 고른 기준으로만 한다
- 무작위 기준은 뽑지 않고 기댓값을 센다. 그래서 다시 돌려도 같은 값이다
- 값을 바꾸면 `tests/judge/test_gate.py`의 `test_gate_file_is_what_was_decided`나 `test_train.py`의 `test_committed_settings_are_this_release`가 일부러 떨어진다. 정한 값으로 함께 고친다
- 보조 지표(hit@3, precision, f1, accuracy, roc_auc)는 재서 남기기만 하고 합격과 상관없다. hit@3은 위 셋에 실제로 쓴 것이 하나라도 있는 문제의 비율
- 점수와 실제 비율의 견줌(ECE, Brier, 점수 열 칸의 표. 종류마다도)도 보고의 `calibration` 칸에 적기만 하고 합격과 상관없다(#504, 결정 123). 못 재면 빈 칸이고 판정은 그대로다. 비교 묶음의 틀린 답은 정한 비율로 뽑은 것이라 실제 사용에서의 빈도가 아니다. 다음 판의 게이트부터 남는다

**안 '다'는 우주 문제만으로는 떨어졌다**(2026-12-23, 앞 자료 판과 앞 시험 묶음의 저장소 209곳). recall@3 50.8% 대 k-NN 48.3%, 차이 +2.4%포인트(95% 구간 -1.2~+5.8). 그래서 시험 묶음을 우주와 네 도메인으로 바꿨다. 새 시험 묶음의 점수는 재지 않았고, R1의 게이트가 처음으로 잰다.

## R1의 자료 판 `cf816155`

| 부분 | 무엇 | 수 |
|---|---|---|
| 가르치는 짝 | 우주, 2024-01 앞. 이름을 정리한 판 `a8c177de` | 논문 704편 |
| 기록으로만(`only_record`) | 생명과학 294, 교통 486, 언어 495, 의료 486. 모두 2024-01 앞 | 논문 1,761편 |
| 시험 묶음(TEST_HASH `80dda6fd`) | 우주 172문제(155편), 생명과학 101(69), 교통 96(65), 언어 98(66), 의료 94(65) | 561문제, 논문 420편 |

- **이름은 세 부분 모두 규칙 하나로 정리한다**(`fogmap/judge_clean.py`). 같은 것의 다른 꼴은 하나로, 광고 이름이나 딸려 설치되는 부품이나 뜻이 넓은 이름은 뺀다. 그래서 정답이 둘보다 적어진 논문은 시험 문제를 내지 못한다(우주 211편 가운데 54편, 네 도메인 295편 가운데 29편)
- **저장소를 함께 쓰는 논문은 한 그룹**(`group`)이고 늘 같은 묶음(fold)에 있다. 논문의 저장소를 모두 보고, 판에 없는 논문을 거쳐 이어진 것까지 잇는다. 시험과 한 그룹인 연구(1편)와 옛 마지막 시험 자리와 한 그룹인 연구(생명과학 2편)는 가르치는 짝과 기록에서 모두 뺐다. 게이트의 평균과 신뢰구간도 그룹 하나를 표본 하나로 센다. 비슷한 연구를 찾는 참조와 k-NN 기준도 자기 그룹을 보지 않는다
- **시험에서 도구 문제 9개를 뺐다**(2026-12-23, 첫 배포 전이고 시험 점수를 재기 전). 논문에 이어진 저장소가 저자의 공식 저장소가 아니어서 정답을 믿을 수 없다. 논문에 적힌 저장소 3문제는 두었다. 뺀 수와 까닭은 `MANIFEST.json`의 `quality.exam_dropped`에 있고, 앞 판(`3eabae50`, 시험 `0dff6e41`)의 남은 문제와 학습 짝은 그대로다
- **알려진 한계**(`quality.known_limits`): 우주 학습의 도구 정답 45%, 생명과학 기록의 도구 정답 24%가 공식 저장소가 아닌 곳에서 나왔다. R1은 그대로 가르치고, 고친 자료는 R3의 자료 판에 넣는다
- 우주의 마지막 시험 65문제 자리는 열지 않았고 여기 들어 있지 않다
- 수업 템플릿 3절과 4절의 칸(출처별 쌍, 중복, 라벨 충돌, 개인정보 꼴, 목적 글을 만든 도구)은 `judge/MANIFEST.json`의 `quality`에 있다

## R3의 자료 판 `7daac9f5`

| 부분 | R1 `cf816155` | R3 `7daac9f5` |
|---|---|---|
| 가르치는 도메인 | 우주 | 우주, 생명과학, 교통, 언어, 의료 |
| 가르치는 줄 | 8,668 | 38,094 |
| 연구(가르침과 기록) | 2,465편 | 2,446편 |
| 도구 정답이 있는 연구 | 공식이 아닌 저장소의 것도 섞임 | 우주 58, 생명과학 36, 교통 57, 언어 50, 의료 58편. 모두 공식 저장소 |
| 시험 묶음 | `80dda6fd` | 같음(바이트 그대로) |

- 우주와 생명과학: 공식이 아닌 저장소에서 온 도구만 빼거나(26편) 공식 저장소에서 다시 읽음(15편). 우주의 과제와 방법 줄은 한 글자도 바뀌지 않음. 도구만 있던 논문은 빠짐
- 교통, 언어, 의료: 도메인마다 170편을 읽은 때(12-23 22:37)에 멈추고, 도구를 둘 이상 읽은 논문만 넣음. 읽지 않은 논문의 도구는 '안 씀'이 아니라 '모름'
- validation(같은 문제 2,003개)에서 R1과 견준 recall@3: **45.2 → 44.9, -0.3%포인트(95% 구간 -1.0~+0.4)로 차이가 없음**. 처음에 적은 57.8 → 58.8(+1.0)은 틀린 답을 다른 도메인에서도 뽑은 잘못된 문제로 잰 값이라 바로잡음(`docs/research/판정모델_R4_2026-12-24.md`)
- 같은 재료로 `--teach`와 `--official` 없이 돌리면 R1의 판이 바이트까지 똑같이 다시 나옴

만드는 명령(저장소 뿌리에서. 폴더는 모두 커밋하지 않는 `incoming/` 아래). `--service`를 주면 `DATA_VERSION`, `MANIFEST.json`, `gate.yaml`의 시험 해시와 도메인까지 바꾼다:

```bash
python -m fogmap.judge_bundle --base <a8c177de> --clean <정리한 우주> --before-clean <정리 전 우주> --late <12024022> \
  --papers <papers.json> --hold <hold.json 들> --others bio=<폴더> traffic=<폴더> language=<폴더> medical=<폴더> \
  --used <저장소를 아는 파일들> --exam bio=<폴더> traffic=<폴더> language=<폴더> medical=<폴더> \
  --writers <writers.json> --out incoming/judge-data --frozen incoming/judge-data/<시험을 고정한 판> --service service/judge --before <앞서 배포한 판의 폴더>
```

- **앞 판과의 견줌**(#522, 결정 121): 칸마다의 누락률, 목적 글의 길이(중앙값, 사분위, 가장 긴 것)와 앞 판과의 차이가 `judge/MANIFEST.json`의 `shape` 칸에 적힌다. 재서 적기만 하고 멈추는 기준은 없다. 이 칸만 바뀌면 변화 종류를 '자료'로 보지 않아 다시 학습하지 않는다. 시험 묶음은 열지 않고 학습 짝만 잰다. 다시 세어 적힌 값과 견주는 명령(저장소 뿌리에서. `--check`를 빼면 새로 적음):

```bash
python -m fogmap.judge_shape ~/my-project/data/7daac9f5 --before ~/my-project/data/cf816155 --service service/judge --check
```

- **`--frozen`은 R5까지 늘 준다**(지금은 `cf816155`). 시험 묶음을 다시 만들지 않고 그 판의 것을 바이트 그대로 쓴다. 기록이 조금만 바뀌어도 틀린 답을 뽑는 재료가 달라져, 다시 만들면 TEST_HASH가 바뀐다

- **R3의 자료 판**은 같은 명령에 `--teach --official <judge_official pack 의 폴더> --limits <limits.json>`을 더한다(`--frozen`은 그대로). 네 도메인의 새로 쓴 목적 글로도 가르치고, 도구 정답은 공식 저장소의 것만 쓴다. 시험 묶음은 그대로라 TEST_HASH가 같다
- 후보의 공개 설명(`about`)이 R1의 판부터 들어 있어, R4에서 자료를 바꾸지 않고 피처만 아홉으로 늘릴 수 있다

## 한 릴리스의 흐름

| 차례 | 할 일 | 명령이나 누를 곳 |
|---|---|---|
| 1 | 지금 상태 적기 | `python3 scripts/judge_drill.py start R2 ~/judge-evidence/R2` |
| 2 | 아래 표의 파일을 바꾼 PR 병합, GitLab에 push | `validate → build → smoke → record`가 돎 |
| 3 | 관문 결과 보기. 떨어졌으면 6으로 | 화면 운영 콘솔, `judge-build` 작업 |
| 4 | 통과 알림이 오면 바로 재기 시작(10분 뒤 저절로 배포됨. 막으려면 [승격 멈춤], 당기려면 [승격 진행]) | `python3 scripts/judge_drill.py watch R2 ~/judge-evidence/R2` |
| 5 | 저절로 돌기를 기다림. [승격 진행]을 눌렀으면 `judge-release`의 시계를 끄고 누름 | GitLab `judge-release`. 끝나면 `evidence.md`가 나오고 멈춤 |
| 6 | 떨어진 판: 견주기만 하고, 바꾼 파일을 되돌리는 PR 병합 | `python3 scripts/judge_drill.py check R3 ~/judge-evidence/R3` |

- 끝 코드 0이면 모두 맞음, 1이면 다른 것이 있음(`evidence.md`의 "아니오"), 2면 재지 못함.
- `watch`는 읽기만 한다. Ctrl-C로 멈춰도 배포는 그대로 이어지고 그때까지 잰 것이 남는다.
- 화면, API, 판정 확인 주소(`/api/v1/judge/check`)를 도메인으로 부르고, 보조로 `worker` 안에서 같은 연결부를 0.2초마다 부른다. 판정 호출은 감시가 세는 수에도 들어간다.
- 토큰을 넣을 사람이 없으면 `watch R2 <폴더> --no-token`. 도메인의 화면과 API(GET 셋, POST 하나), `worker` 안의 판정에서 끊긴 수가 남는다. 판정 확인 주소는 "재지 않음"으로 적히고 끝 코드는 1이다.
- `watch`에는 CI 토큰이 있어야 한다. **사람이** 그 셸에서 `read -rs FOGMAP_CI_TOKEN && export FOGMAP_CI_TOKEN`을 치고 값을 붙여 넣는다(화면과 기록에 남지 않음). 값은 GitLab 변수에 넣은 것과 같다. 끝나면 `unset FOGMAP_CI_TOKEN`. 없으면 재지 않고 멈춘다.

## 무엇을 바꾸나

| 이름 | 바꿀 파일(이것만) | 변화 종류 | 떨어졌을 때 되돌릴 것 |
|---|---|---|---|
| R1 첫 배포 (I-22) | `judge/VERSION` 0.1.3(0.1.2는 게이트를 통과하고 파드도 떴으나, 기록에 시드와 라이브러리 판이 빠져 마지막 확인이 409로 거절되어 스스로 되돌아감. 0.1.0은 이미지로 만들 파일을 꺼내는 명령이 틀려 학습 전에 멈춤. 판이나 점수가 남지 않음. 0.1.1은 p95 301ms로 탈락: 벡터 곱의 스레드가 CPU 몫을 다 씀), `judge/model_config.yaml`, `judge/gate.yaml`, `judge/DATA_VERSION`, `judge/MANIFEST.json`(위의 "게이트와 R1의 값") | baseline | 까닭을 고친 뒤 `judge/VERSION`을 새 번호로 |
| R1b 판 번호만 (I-23) | `judge/VERSION`(하게 되면 0.1.4를 쓰고 아래 번호가 하나씩 밀림) | redeploy | 없음 |
| R2 코드 (I-33) | 가지 `feat/judge-r2-why`(12-22의 `feat/judge-r2-reason`은 옛 모델에 맞춘 것이라 쓰지 않음): `judge/app/reason.py`, `judge/app/main.py`, `judge/VERSION` 0.1.4 | code | `judge/app/` |
| R3 자료 (I-34) | `judge/DATA_VERSION`, `judge/MANIFEST.json`, `judge/VERSION` 0.1.5, `judge/RELEASE`. 이때 한 번만 `judge/gate.yaml`(최소 점수를 릴리스마다 적음) | data | `judge/DATA_VERSION`, `judge/MANIFEST.json` |
| R4 모델 (I-35) | `judge/model_config.yaml`의 `features`(아홉), `judge/VERSION` 0.1.6, `judge/RELEASE` R4. 분류기는 규칙이 로지스틱 회귀를 골라 그대로 | model | `judge/model_config.yaml` |
| R4 다시 도전 | `judge/model_config.yaml`(피처와 `lgbm`), `judge/app/model.py`, `judge/train.py`, `judge/requirements-train.txt`, `judge/VERSION` 0.1.7. `judge/RELEASE`는 R4 그대로 | model | `judge/model_config.yaml`, `judge/app/model.py`, `judge/train.py`, `judge/requirements-train.txt` |
| R5a 준비되지 않는 판 (I-36) | `judge/VERSION` 0.1.8, `judge/RELEASE` R5a | incident | 배포 작업이 스스로 되돌림 |
| R5b 배포 뒤 실패하는 판 (I-37) | `judge/VERSION` 0.1.9(R5a와 다른 새 번호), `judge/RELEASE` R5b | incident | `worker`가 스스로 되돌림 |

- 되돌리는 PR에서 `judge/VERSION`은 건드리지 않는다. 그대로 두면 사슬이 돌지 않는다. 되돌리지 않고 다음을 올리면 두 변화가 섞여 `mixed`가 된다.
- **R4부터 `judge/RELEASE`도 함께 올린다**(`R4`, `R5a` …). 게이트가 이 이름으로 최소 점수를 고른다: R1~R3은 0.40, R4부터 0.50(결정 082 '더함'). 이름과 변화 종류가 맞지 않으면 `judge-validate`가 멈춘다. 이름은 R1~R4, R5a, R5b, 그 뒤 R6부터만 되고, 현행 판의 이름보다 앞으로 돌아갈 수 없다.
- 다시 학습하지 않는 판(code, redeploy, incident)도 예외 없이 그 릴리스의 최소 점수로 잰다. R4가 떨어지면 R3의 모델로 하는 R5는 0.50에 막힐 수 있고, 그때 사람에게 묻는다.
- 정해 둔 이름 밖의 급한 고침(예: R3 뒤의 코드 고침)은 지금은 막힌다. 필요할 때 `change_kind.py`와 `judge_ci.py`의 이름 목록에 하나를 더하는 PR로 푼다. 미리 열어 두지 않는다.
- **R6부터 다시 학습한 판은 처음 보는 분야도 본다**(`judge/unseen.py`, 결정 154). 도메인 다섯을 하나씩 통째로 빼고(가르치는 줄과 쓴 기록 모두) 배워 그 도메인을 풀고, 앞 판도 자기 코드와 자료로 같은 문제를 푼다. 모은 차이의 95% 구간의 아래 끝이 -3%포인트보다 낮으면 탈락. 도메인과 종류마다의 값은 적기만 한다. 문제는 학습 짝에서만 만든다. 웹에서 더한 줄(도메인 `other`)은 학습에는 들지만 문제를 내지 않는다(#631). `judge-build` 안에서 학습 뒤에 따로 돌고(`judge/unseen.Dockerfile`) 학습 시간에는 들지 않는다. 현행 판의 자료 판이 서버의 자료 폴더에 남아 있어야 한다.
- R6부터 게이트가 부분(도메인 다섯, 종류 셋)마다의 하락과 후보 200개의 응답 시간도 본다(결정 098, 101). 릴리스 표의 게이트 칸에는 `judge_drill.py`가 만든 증거의 부분마다의 표에서 종류 셋의 값과 경고를 함께 적는다.
- `gate.yaml`은 `change_kind.py`의 `GATE_ONCE`에 적힌 한 가지로만 바뀔 수 있다. 그 뒤로 다시 바꾸면 멈춘다.
- 한 번 쓴 판 번호는 다시 쓰지 않는다. 떨어진 번호도 마찬가지다. 중간에 한 판을 더 올리면 표의 뒤 번호도 하나씩 민다.
- 병합 전에 종류가 하나인지 본다. `<현행 커밋>`은 `~/judge-evidence/<이름>/before.json`의 `champion.release.code_commit`.

```bash
python3 judge/change_kind.py --base <현행 커밋> --head HEAD
```

- **학습과 점검은 코어 넷 안에서만 돈다**(`judge/Makefile`의 `CORES`, #676). 지금 허용된 코어에서 넷까지 고르고, 묶을 수 없으면 시작하지 않는다. 묶지 않고 돌리는 것은 자기 기계에서 `CORES=all`을 줄 때만이다. 함께 쓰는 서버의 부하가 200까지 올라 둔 상한이다. 스레드 수를 하나하나 줄이지 않고 쓸 코어를 묶어, 처음 보는 분야에서 옛 커밋의 코드로 도는 현행 판에도 듣는다. 관문이 문제를 푸는 상자는 `judge_ci.py`의 `CORES`. 수를 바꾸면 둘을 같이 바꾼다. `Makefile`은 변화 종류에 들지 않아 [다시 학습]을 막지 않는다(`Dockerfile`이나 `train.py`에 적으면 코드나 모델의 변화가 됨).
- **서버가 붐비면 시작하지 않는다**: `judge-validate`와 `judge-table`이 1분 부하가 코어의 수보다 많은 동안 30초마다 다시 보고, 10분이 지나도 붐비면 까닭을 남기고 멈춘다. 보이는 것은 도커가 도는 가상 머신의 부하라, 그 밖에서 도는 다른 사람의 프로그램은 모른다.
- 학습기와 그 설정은 `judge/model_config.yaml`에만 적는다. 지금 아는 것은 `logreg`(로지스틱 회귀), `lda`(선형 판별 분석. 분류기 견줌에서 고른 것, `params`는 `shrink: 0.0`), `mlp`(작은 신경망), `lgbm`(LightGBM의 순서 매기기. 배운 나무를 숫자로 모델 파일에 적고 서빙은 numpy로 읽어, LightGBM은 학습 의존성에만 있음). 다른 분류기는 배우는 셈을 `judge/train.py`의 `LEARNERS`에, 점수 내는 셈을 `judge/app/model.py`의 `SCORES`에 같은 이름으로 하나씩 더한다. 둘 다 변화 종류가 model이라 R4 하나로 올릴 수 있다. 서빙 의존성(`requirements-serve.txt`)까지 바뀌면 `mixed`가 된다. `Dockerfile`도 같다. 그래서 LightGBM이 쓰는 시스템 파일 `libgomp`는 이미지에 더하지 않고, 학습 의존성의 scikit-learn에 든 것을 `train.py`의 `with_openmp`가 이어 준다.
- `judge/app/model.py`를 바꾸면 다시 학습한다. R2가 새 파일(`app/reason.py`)로 된 까닭이다.
- **R4 전에 웹이 목적을 세 줄로 보내는 판(가지 `fix/judge-purpose-lines`)이 떠 있어야 한다.** 그 전의 웹은 목적의 세 칸을 띄어쓰기로 이어 한 줄로 보내는데, 기대 결과 유사도와 결과물 형태 일치는 줄바꿈으로 나뉜 세 줄(상황, 하고 싶은 것, 바라는 결과)에서만 값이 나온다. 그대로면 시험 점수는 아홉으로 나오고 실제 서비스는 일곱만 본다. R1~R3에는 영향이 없다.

## 첫 배포 차례 (R1)

`judge/VERSION`이 든 main을 GitLab에 올리는 순간 학습이 돌고, 관문을 통과하면 10분 뒤 저절로 배포된다. 그래서 1~5가 끝나기 전에는 올리지 않는다. 웹만 먼저 올려야 하면 이 묶음을 병합하지 않은 채로 올린다.

| 차례 | 누가 | 할 일 | 확인 |
|---|---|---|---|
| 1 | 담당자 | 마지막 시험(공개본에 없음)을 열지 정하고, 열면 그 결과로 배포할지 정함 | 결정 기록 |
| 2 | 담당자 | 새 시험 묶음을 넣고(위 '게이트와 R1의 값'), 그 자료 판을 서버에 놓음(아래 '자료 폴더'. 거기 적힌 `cf816155`는 지금 판의 예) | "통과", 끝 코드 0 |
| 3 | 사람 | CI 토큰을 만들어 GitLab 변수에 넣음(아래 '사람이 할 일') | main으로 수동 파이프라인, 변수 `CHECK`=`token` → "토큰 확인: 200" |
| 4 | 사람 | Secret `fogmap-judge-1`(키 `FOGMAP_JUDGE_TOKEN`)이 방에 있는지 확인, 없으면 만듦 | `kubectl -n my-namespace get secret fogmap-judge-1` |
| 5 | 담당자 | 학습 기록 서버(5000)가 떠 있는지, `worker`의 되돌리기 권한이 있는지 | [README](README.md)의 '첫 판을 올리기 전에', `judge_drill.py access`가 넷 다 "됨" |
| 6 | 담당자 | main을 GitLab에 올림 | 위 '한 릴리스의 흐름' |

### 사람이 할 일: `FOGMAP_CI_TOKEN` 만들기

**이게 뭔가**: 자동 배포가 안개지도에 "이 판을 올렸다"고 적을 때 쓰는 열쇠다. GitLab이나 GitHub의 토큰이 아니라 **안개지도가 발급하는 것**이고, 만든 것을 GitLab에 넣어 둔다. 5분쯤 걸리고 돈은 들지 않는다. 화면 이름은 웹 0.1.18 기준이다.

**가. 안개지도에서 만들기**
1. https://setupmap.example.com 에 **운영자 계정**으로 로그인. 메뉴에 `운영 콘솔`이 보이면 운영자다
2. 메뉴에서 `에이전트 토큰`을 누름
3. `이름`에 `GitLab 배포`라고 적음
4. `종류`에서 **`CI(배포 기록용)`** 을 고름. 처음에는 `에이전트`가 골라져 있으니 꼭 바꿈. `종류`가 안 보이면 운영자 계정이 아님
5. `토큰 발급`을 누름. `fgm_ci_`로 시작하는 긴 글자가 나옴. **지금 한 번만 보임**
6. `복사`를 누르고, 이 화면을 닫지 말고 나로 감

**나. GitLab에 넣기** (새 탭에서)
1. 수업 GitLab의 fogmap 프로젝트를 엶
2. 왼쪽 메뉴 `Settings`(설정) → `CI/CD` → `Variables`(변수) 줄을 펼침
3. `Add variable`(변수 추가)을 누름
4. 칸 채우기
   - `Key`: `FOGMAP_CI_TOKEN`
   - `Value`: 복사한 글자를 붙여 넣음. 앞뒤에 빈칸이 없게
   - `Visibility`: `Masked`(실행 기록에서 가려짐)
   - `Protect variable`: main이 보호된 브랜치일 때만 켬. 모르면 끔. 켰는데 보호된 브랜치가 아니면 작업에서 값이 비어 보임
   - `Expand variable reference`: 끔
5. 저장하고, 안개지도로 돌아가 `옮겨 적음`을 누름

**다. 됐는지 보기** (아무것도 바꾸지 않고 읽기만 함)
1. GitLab 왼쪽 메뉴 `Build`(빌드) → `Pipelines`(파이프라인) → `New pipeline`(옛 판은 `Run pipeline`)
2. 브랜치는 `main`, 변수에 `CHECK`, 값에 `token`을 적고 시작
3. `token-check` 작업에 **"토큰 확인: 200"** 이 나오면 끝

| 이렇게 나오면 | 하는 일 |
|---|---|
| 토큰 없음 | 나의 `Key` 글자가 똑같은지, `Protect variable`이 켜져 있지 않은지 봄 |
| 401이나 403 | 종류를 `에이전트`로 만들었을 수 있음. 가부터 다시 하고, 앞의 것은 `내 토큰`에서 `폐기` |
| 변수를 적을 권한이 없다고 나옴 | GitLab 설정이 막은 것. 화면을 담당자에게 보여 줌 |

- 토큰을 대화, 이슈, 문서에 붙여 넣지 않는다. 새어 나갔으면 `에이전트 토큰` 화면의 `폐기`를 누르고 다시 만든다
- 되는 것: 배포 기록 주소(`/api/v1/ops/pipeline/*`)와 판정 확인(`GET /api/v1/judge/check`)뿐. 배포 기록 주소에는 판 기록, 배포 잠금, 엔진 채점 기록, 동의한 답을 학습 재료로 읽기가 들어 있다. 조사 내용, 계정, 운영 화면은 열지 못한다
- 발급한 사람이 운영자에서 내려오거나 비밀번호를 새로 받으면 토큰도 멈춘다
- GitLab 메뉴 이름의 출처: https://docs.gitlab.com/ci/variables/ , https://docs.gitlab.com/ci/pipelines/ (2026-12-23 확인). 수업 GitLab의 판에 따라 이름이 조금 다를 수 있음

**첫 판을 되돌리면** 앞 판이 없으므로 판정 모델이 없는 상태(지금과 같음)로 돌아간다. 자료 폴더와 토큰은 그대로 두어도 된다.

## 판정 모델이 없거나 죽었을 때

| 곳 | 없음(첫 배포 전, 되돌린 뒤) | 배포한 뒤 죽음 |
|---|---|---|
| 웹 파드 | 그대로 | 그대로. 준비 확인은 `/api/health`라 판정 모델을 보지 않음 |
| 돌고 있는 조사 | 목적과 많이 겹치는 것부터 읽음 | 같음. 묻는 자리마다 연결 2초, 답 10초까지 두 번 기다린 뒤 이어 감 |
| 두 번째 판정 | 건너뛰고 "모델 없음"으로 적음 | 건너뛰고 "닿지 않음"으로 적음 |
| AI가 부르는 순서 매기기(`/agent/rank`) | 503 | 503 |
| **화면** | 그대로 | **[시작], [셋업 구성] 같은 단추가 잠기고 "지금은 조사 엔진에 닿지 않습니다"가 보임.** `/api/v1/health`가 503이 되기 때문 |
| **웹 배포** | 그대로 | **시작하지 않음.** `web_deploy.sh`가 `/api/v1/health` 200을 요구함 |

판정 모델을 처음 배포하는 순간부터 아래 두 줄의 위험이 생긴다. `worker`가 파드 없음을 알아채 되돌리면 첫 판은 '없음'이 되어 풀린다.

## Makefile

`judge/Makefile`은 한 바퀴를 타깃 하나씩으로 적은 것이다. 셈은 없고 CI가 쓰는 스크립트를 그대로 부른다.

| 타깃 | 부르는 것 | 어디서 |
|---|---|---|
| `prepare` | `prepare_exclude.py` (해시, 건수, 겹침) | 자료가 있는 곳 |
| `train` | `train.py` | 위와 같음 |
| `check` | `check.py` (과적합과 누수 점검). 누수가 하나라도 걸리면 모델 파일을 지우고 멈춤 | 위와 같음 |
| `evaluate` | `evaluate.py` (관문). `KIND`, `URL`, `MEMORY_BYTES`, `IMAGE_BYTES`를 줌 | 후보가 떠 있는 곳 |
| `register` | `judge_ci.py record` | CI의 변수와 산출물이 있는 곳 |
| `deploy` | `judge_ci.py release` | 위와 같음 |
| `verify` | `judge_drill.py check`. `NAME`, `EVIDENCE`를 줌 | 서버의 로그인 셸 |
| `rollback` | `judge_ci.py rollback` | CI의 변수가 있는 곳 |

`make pipeline`은 앞의 넷을 차례로 한다. `evaluate`는 바뀐 것이 없어도 매번 다시 잰다(주소, 종류, 현행 판, 크기는 파일이 아니라 make가 바뀐 줄 모름). 자료 파일 넷 가운데 하나라도 없으면 앞의 결과(`card.json`, `eval_report.json`)를 지우고 멈추며, `register`와 `deploy`도 부르지 않는다. 임베딩 모델(`ENCODER`)은 자리나 내용이 바뀌면 다시 학습한다. 관문이 떨어지면 거기서 멈추고 `judge-out/eval_report.json`이 지워진다. `judge-out/`에는 학습 자료의 이름이 든 모델이 있어 커밋되지 않게 막아 두었다.

**CI는 이미지를 짓는 동안 `make check`로 학습과 점검을 차례로 돌린다**(Dockerfile의 학습 단계). 떨어져도 `stage.json`과 `reports/`를 꺼내 기록에 남긴다. 이어서 `keep_checked.py`가 make의 끝 코드, 점검을 통과한 보고서, 모델 파일의 해시를 보고, 하나라도 빠지면(점검이 강제로 죽은 때도) 모델과 카드를 지워 최종 이미지가 만들어지지 않는다. 자료 검사는 `train.py`가 같은 것을 하고 까닭까지 남기므로 `prepare.txt`를 먼저 만들어 건너뛴다. 나머지 단계는 이 파일로 부르지 않는다. 바꾸면 지금 되는 것이 깨지기 때문이다.
- 떨어진 판의 기록: 관문에서 떨어져도 `record`가 `eval_report.json`을 읽어 점수를 남긴다. 이 파일을 make의 산출로 두면 떨어질 때 지워져 R4의 점수가 남지 않는다
- 관문의 자리: 메모리와 이미지 크기는 지은 이미지를 1GB 상한으로 띄워야 잴 수 있어 빌드 안에서는 관문을 돌릴 수 없다. 떨어진 후보에는 배포용 이름이 붙지 않으므로 '떨어지면 배포할 이미지가 없음'은 같다
- `judge_ci.py build`는 학습, 이미지, 관문을 한 작업 안의 임시 폴더로 잇는다. 셋으로 나누면 모델과 비교 묶음이 산출물에 남을 수 있다
- 배포 작업의 이미지에는 make가 없다

대신 `tests/judge/test_make.py`가 Makefile이 넘기는 인자를 진짜 스크립트의 해석기에 넣어 어긋남을 잡는다.

## R5 장애 연습

떠 있는 모델은 R4(0.1.7, 시험 recall@3 53.9)라 R5의 최소 점수 0.50에 막히지 않는다(2026-12-24 12:10부터). R3이 떠 있던 때는 49.6이라 돌릴 수 없었다. R4가 통과하면 R5a와 R5b를 하기로 정했고(결정 086), 둘 다 2026-12-24에 했다. 결과는 위 릴리스 표. 지금 떠 있는 판은 0.1.7이다.

R5a를 끝까지 마친 뒤 R5b를 같은 차례로 한다. 아래 `R5a`, `0.1.8`, `ready_fail`을 `R5b`, `0.1.9`, `first_try_500`으로 바꾸면 된다. 0.1.7은 R4의 다시 도전이 씀.

| 차례 | 할 일 | 명령이나 누를 곳 | 보이는 것 |
|---|---|---|---|
| 0 | 한 번만: `worker`의 되돌리기 권한 | 서버에서 `python3 scripts/judge_drill.py access` | 넷 다 "됨" |
| 1 | 지금 상태 적기 | 서버에서 `python3 scripts/judge_drill.py start R5a ~/judge-evidence/R5a` | "적음: 현행 판 …" |
| 2 | 떨어진 판의 변화가 main에 남아 있으면 먼저 되돌림(아래 첫 줄). `judge/VERSION`을 0.1.8로, **`judge/RELEASE`를 R5a로** 바꾼 PR 병합. `judge/`의 다른 파일은 바꾸지 않음 | `printf '0.1.8\n' > service/judge/VERSION; printf 'R5a\n' > service/judge/RELEASE` | |
| 3 | GitLab에 파이프라인 없이 올림 | `git push -o ci.skip gitlab main` | 파이프라인이 생기지 않음 |
| 4 | main으로 수동 파이프라인 | 변수 `R5_FAULT` = `ready_fail` | `judge-validate` 끝에 "종류 incident", `judge-record`까지 초록. `judge-release`는 멈춰 있음 |
| 5 | 재기 시작 | 서버에서 `python3 scripts/judge_drill.py watch R5a ~/judge-evidence/R5a` | "재는 중. 이제 judge-release 를 누름" |
| 6 | **운영자 계정으로** 화면 운영 콘솔에서 [승격 진행] | 판 `judge@0.1.8`. CI 토큰으로는 누를 수 없음 | |
| 7 | GitLab에서 `judge-release`를 누름 | | R5a: 2분쯤 뒤 되돌리고 **빨강으로 끝남(정상)**. R5b: 초록으로 끝나고 몇 초 뒤 `worker`가 되돌림 |
| 8 | 아무것도 누르지 않고 `watch`가 끝나기를 기다림 | | `evidence.md`, 끝 코드 0(`--no-token`이면 판정 확인 주소 줄만 "아니오"이고 1) |

- **R4가 떨어진 채로 R5를 하면** main에 남은 모델 쪽 파일(위 표의 'R4 다시 도전') 때문에 "장애 연습 커밋에 다른 변화가 섞임"으로 멈춘다. 떠 있는 판의 커밋에서 그 파일들을 가져와 되돌린다: `git checkout <현행 커밋> -- service/judge/model_config.yaml service/judge/app/model.py service/judge/train.py service/judge/requirements-train.txt`(되돌리면 `check.py`와 시험도 함께 맞춰야 하므로 되돌리는 PR에서 `tests/judge`를 돌림). R3이면 `724763f`. 병합 전에 `python3 judge/change_kind.py --base <현행 커밋> --fault`가 `incident`를 찍는지 본다.
- 2에서 `judge/RELEASE`를 빠뜨리면 `judge-validate`가 "R4 인데 변화 종류가 incident 임"으로 멈춘다. 고친 뒤 같은 판 번호로 다시 해도 된다(이미지를 짓기 전이라 번호가 쓰이지 않음).
- 3에서 `ci.skip`을 빠뜨리면 보통 파이프라인이 돌고, 종류가 `redeploy`라 `judge-validate`가 멈춘다. 배포되지 않는다.
- 3 전에 main에 올리지 않은 웹 판(`deploy/web/VERSION`)이 있으면 그것부터 따로 올린다. `ci.skip`으로 함께 올라가면 그 웹 판의 파이프라인이 돌지 않고, 다음 push에서도 바뀐 파일로 보이지 않는다.
- 6을 빠뜨리고 7을 누르면 작업은 **초록으로 끝나지만 아무것도 배포하지 않는다**(기록에 "올리지 않음: 저절로 승격하지 않게 되어 있음"). 장애 연습은 10분이 지나도 저절로 올라가지 않는다. 6을 한 뒤 7을 다시 돌린다.
- R5b는 감시(I-20)가 든 웹 판이 떠 있어야 한다. 웹 0.1.20(`f956577`)에 들어 있다.
- R5b의 실패율: 같은 요청은 2초에 한 번만 첫 시도가 실패한다. 0.2초 간격이면 약 9%라 5%를 넘는다. 더 자주 부르면 5% 아래로 내려가 되돌리지 않는다. `watch`를 켜지 않으면 부르는 수가 20번을 넘지 않아 되돌리지 않을 수 있다.
- 되돌리는 기준은 결정 055의 300초·20번·5%. 바꾸는 곳은 화면의 설정이고 코드가 아니다.
- `backend/tests/integration/test_judge_fault_live.py`가 두 장애를 진짜 판정 서버, 감시, 재는 도구로 돌려 본다. 쿠버네티스와 MLflow는 가짜다.

## 사람이 되돌리기

| 때 | 하는 법 |
|---|---|
| 보통 | 화면 운영 콘솔 [직접 되돌리기]. `worker`가 배포·별칭·현행 판을 함께 되돌림 |
| `worker`가 못 할 때(알림만 오고 그대로일 때) | main으로 수동 파이프라인, 변수 `ROLLBACK`=`judge`, `rollback` 작업 누름 |
| 배포 작업이 중간에 죽음 | 잠금이 만료되는 15분 뒤 `worker`가 이어서 정리함. 그 전에는 위 둘 다 거절됨 |

`kubectl rollout undo`를 직접 돌리지 않는다. 별칭과 DB 현행 판이 따라오지 않는다.

## 첫 배포 전에 한 번

**되돌리기 권한**: 넷 다 "됨"이어야 `worker`가 스스로 되돌릴 수 있다.

```bash
python3 scripts/judge_drill.py access
```

**자료 폴더**: CI 변수 `FOGMAP_TRAIN_DATA_DIR`은 자료 판 폴더들의 **부모** 폴더다(결정 073: 서버의 `~/my-project/data`, 이미 등록함). 작업이 그 아래 `judge/DATA_VERSION`과 같은 이름의 폴더를 읽기 전용으로 읽는다.

```text
<FOGMAP_TRAIN_DATA_DIR>/
└── cf816155/   MANIFEST.json · pairs.jsonl · devset.jsonl · exclude_ids.json
```

```bash
# 1. 자료가 있는 PC에서 서버로 (저장소 뿌리에서, 폴더 이름 그대로)
ssh my-server 'mkdir -p ~/my-project/data'
scp -r incoming/judge-data/cf816155 my-server:my-project/data/
# 2. 서버의 ~/my-project에서(새 관문이 든 커밋을 받은 뒤): 해시, 건수, 겹침 검사. "통과"와 끝 코드 0
uv run --isolated --no-project --python 3.12 --with pyyaml python judge/prepare_exclude.py data/cf816155
# 3. 도커가 그 폴더를 읽는지. 파일 넷이 보여야 함
docker run --rm --network none --mount type=bind,source=$HOME/my-project/data/cf816155,target=/d,readonly python:3.12-slim ls /d
```

- 폴더에 자료만 넣으면 아무것도 돌지 않는다. `judge/DATA_VERSION`을 바꾼 커밋이 있어야 한다.
- 둘째 자료 판(R3)도 같은 자리에 새 폴더로 넣는다. 앞 판의 폴더는 지우거나 고치지 않는다.
- 자료는 커밋하지 않고 건수, 라벨 분포, 해시, 씨앗, 시험 해시만 `judge/MANIFEST.json`에 커밋한다. `pack` 칸은 자료 판의 `MANIFEST.json` 그대로이고, 다르면 `judge-validate`가 멈춘다. 새 판을 놓을 때 만드는 법(`service/judge`에서, 씨앗은 비교 묶음을 만든 값):

```bash
python -c "import json,sys; p=json.load(open(sys.argv[1]+'/MANIFEST.json',encoding='utf-8')); open('MANIFEST.json','w',encoding='utf-8',newline='\n').write(json.dumps({'seed':int(sys.argv[2]),'test_hash':p['files']['devset.jsonl']['sha256'][:8],'pack':p},ensure_ascii=False,indent=1)+'\n')" ../data/<판 8자> 0
```

이 명령은 `shape` 칸을 적지 않으므로, 이어서 위의 `fogmap.judge_shape`를 `--check` 없이 돌린다. 빠뜨리면 `tests/judge/test_files.py`가 떨어진다.

- 자료의 전체 해시는 `cf81615567eaea8ca492ef601b89264e59b482ab2226b969393c2a6935c533f7`, 비교 묶음은 `80dda6fdc432a5f747d0d49f4958f75649ec0e402ae761c9a112544305a8df19`(관문 파일과 같은 값).
