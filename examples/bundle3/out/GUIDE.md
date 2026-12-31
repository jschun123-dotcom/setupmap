# 위성 원격 측정 이상 탐지 기준선 묶음 v1 가이드

프로젝트 이슈 \#206 첫 작업 예제 칸\(\#202 ESA-ADB 기준선을 형식 3으로\), 조사 기록 e2e-202에서 고른 것으로 만든 환경 묶음.

## 처음 해 볼 것

**위성 원격 측정 이상 탐지 기준선 점수 한 번 내기** — 조사에서 고른 자료·방법·지표로 한 번 돌려 아래 기대 결과가 나오면 셋업이 된 것.

| 자리 | 고른 것 | 고른 이유(조사 기록 그대로) |
|---|---|---|
| 자료 | ESA-ADB 자료\(ESA Anomalies Dataset, 미션1·2\) | 첫째: 목적의 '우주 기관 위성, 여러 채널, 이상 구간 표시'에 그대로 맞고 가입 없이 받으며, 범위 요청으로 채널 몇 개만 받아 CPU 노트북에서 돌릴 수 있음\(OPS-SAT 41보다 긴 연속 시계열\) |
| 방법 | Isolation Forest\(창 단위\) | 첫째: 공식 표 4의 기준 방법 가운데 CPU에서 가장 가볍고, 미션2 가벼운 묶음 0.949로 단순 방법 중 가장 높음. Telemanom\(59\)보다 학습이 빠름 |
| 지표 | corrected event-wise F0.5 지표\(ESA-ADB 평가\) | 첫째: ESA-ADB가 운영자 우선순위 1로 정한 지표, '모두 이상'으로 내는 답을 0점으로 걸러 냄 |
| 지표 | DMLR v03-23 논문 | 함께: 지표 식\(식 1·2\)과 기준 방법 점수 표\(표 4\)를 주어, 예제 점수를 공식 기준과 견줄 수 있게 함 |

받는 자료(크기 한도 안에서 일부만):

- [ESA-ADB 자료\(ESA Anomalies Dataset, 미션1·2\)](<https://zenodo.org/api/records/12528696/files/ESA-Mission2.zip/content>) 최대 100MB

돌리는 법(바탕 이미지 `python:3.12.16-slim`, 또는 같은 판 파이썬이 있는 노트북):

```
cd files/example
pip install scikit-learn==1.10.0 pandas==3.1.2 numpy==2.5.5
python esa_adb_baseline.py --mission 2 --channels 21 22 --out ./work
```

시간 한도 1,800초. 끝나면 표준 출력 마지막의 JSON 결과에서 아래 칸을 봄:

| 결과 칸 | 기대 범위 |
|---|---|
| `windowed_iforest.F0.5_e` | 0.09 ~ 0.12 |
| `all_anomaly_reference.F0.5_e` | 0 ~ 0 |
| `test_events` | 314 ~ 314 |

예제 파일: `files/example/esa_adb_baseline.py`, `files/example/requirements.txt`, `files/example/README.md`

## 들어 있는 것

| 이름 | 종류 | 출처 등급 | 판 | 고른 이유 |
|---|---|---|---|---|
| ESA-ADB 자료 일부 받기 | 고른 도구(데이터 받는 스크립트) | 공식 [출처](<https://zenodo.org/api/records/12528696>) | 컨테이너 없음 | 첫째: 목적의 '우주 기관 위성, 여러 채널, 이상 구간 표시'에 그대로 맞고 가입 없이 받으며, 범위 요청으로 채널 몇 개만 받아 CPU 노트북에서 돌릴 수 있음\(OPS-SAT 41보다 긴 연속 시계열\) |
| 파이썬 실행 바탕 이미지 | 고른 도구(프로그램) | 공식 [출처](<https://hub.docker.com/v2/repositories/library/python/tags/3.12.16-slim>) | `python:3.12.16-slim` | 함께: 쿠버네티스 파드에서 예제를 돌릴 바탕\(파이썬 3.12, 도커 없는 서버에서 공개 이미지로 띄움\) |
| scikit-learn | 고른 도구(라이브러리) | 공식 [출처](<https://pypi.org/pypi/scikit-learn/json>) | pypi `scikit-learn==1.10.0` | 첫째: IsolationForest를 직접 제공, PyOD\(9\)보다 의존이 적음 |
| pandas | 고른 도구(라이브러리) | 공식 [출처](<https://pypi.org/pypi/pandas/json>) | pypi `pandas==3.1.2` | 함께: 채널 피클 열기와 30초 간격 다시 뽑기\(마지막 값 유지\)를 맡음 |
| numpy | 고른 도구(라이브러리) | 공식 [출처](<https://pypi.org/pypi/numpy/json>) | pypi `numpy==2.5.5` | 함께: 창 만들기와 분위수 임계 계산을 맡음 |
| 조사 스킬 | 범용 스킬 | 확인 못 함 | 이 저장소 `skills/fogmap-research` | 이 저장소가 가진 것(고름 면제) |

## 띄우는 법

1. `.env.example`을 `.env`로 복사하고 아래 '필요한 계정과 키'의 값을 채움
2. `docker compose config -q`로 파일이 맞는지 확인
3. `docker compose up -d`로 띄움

설치하는 라이브러리·패키지(판 고정):
- scikit-learn: `pip install scikit-learn==1.10.0`
- pandas: `pip install pandas==3.1.2`
- numpy: `pip install numpy==2.5.5`

파이썬 꾸러미를 이 폴더의 새 가상환경에 한 번에 설치(쓰던 파이썬은 바뀌지 않음):

```
python -m venv .venv
.venv\Scripts\python -m pip install scikit-learn==1.10.0 pandas==3.1.2 numpy==2.5.5
```

macOS와 Linux에서는 `.venv\Scripts\python` 자리에 `.venv/bin/python`.

컨테이너 없이 쓰는 것:
- ESA-ADB 자료 일부 받기: 미션 zip\(약 4GB\)을 통째로 받지 않고 HTTP 범위 요청으로 채널 파일\(40\~60MB\)과 labels.csv·anomaly\_types.csv만 꺼냄. 예제 esa\_adb\_baseline.py의 fetch\(\)가 이 일을 함
- scikit-learn: 창 단위 IsolationForest\(sklearn.ensemble.IsolationForest\)
- pandas: 채널 파일\(pandas 피클\) 열기, 30초 간격 다시 뽑기
- numpy: 창 만들기, 분위수 임계
- 조사 스킬: files/skills/fogmap-research 를 에이전트 스킬 위치에 복사해 다음 조사\(방법 바꾸기 등\)에 씀 (묶음 안 `files/skills/fogmap-research/SKILL.md`)

쓰는 법:
- 파이썬 실행 바탕 이미지: 띄우기 검사용으로 8000번에서 파일 목록을 내줌. 예제는 이 이미지 위에서 아래 세 라이브러리를 깔고 python esa\_adb\_baseline.py 로 돌림

## 확인한 공식 주소

이미지·패키지마다 묶음 정의에 적은 공식 주소와 본 날짜.

- 파이썬 실행 바탕 이미지: 이미지 `python:3.12.16-slim`, [확인한 곳](<https://hub.docker.com/v2/repositories/library/python/tags/3.12.16-slim>), 본 날짜 2026-12-21
- scikit-learn: 패키지 pypi `scikit-learn==1.10.0`, [확인한 곳](<https://pypi.org/pypi/scikit-learn/json>), 본 날짜 2026-12-21
- pandas: 패키지 pypi `pandas==3.1.2`, [확인한 곳](<https://pypi.org/pypi/pandas/json>), 본 날짜 2026-12-21
- numpy: 패키지 pypi `numpy==2.5.5`, [확인한 곳](<https://pypi.org/pypi/numpy/json>), 본 날짜 2026-12-21

## 필요한 계정과 키

- 컨테이너 없이 쓰는 것에 계정이나 키가 필요한지는 이 묶음이 확인하지 않음. 위 '컨테이너 없이 쓰는 것'의 쓰는 법과 출처 페이지를 볼 것

## 어떻게 골랐나

조사 기록 e2e-202의 숫자(`python -m fogmap count`와 같은 값).

- ① 범위 안에서 본 수: 19 / 88 (21.6%)
- ② 다른 목록과 겹침(TimeEval 알고리즘 목록): 3 / 81 (3.7%)
- ③ 어느 목록에도 없는 곳(이름만 앎): 2곳(유료 논문 본문, 로그인이 필요한 대회 플랫폼 페이지)
- 흐름: 후보 82, 읽음 19, 쓸모 18, 고름 8

고른 이유와 계보, 전체 흐름은 `PROOF.md`.

## 확인하지 않은 것

- 뜨는지 검사(G8)는 하지 않음. 묶음 판은 draft
- 첫 작업 예제를 실제로 돌려 기대 결과가 나오는지는 이 명령이 보지 않음(띄우기 검사가 봄). 받는 자료 주소는 조사 기록의 출처와 대조만 하고 열어 보지 않음. 자료 크기 한도는 정의에 적은 값이고 실제로 받은 양을 재지 않음
- 출처 등급은 묶음 정의에 적힌 값. 공식 저장소를 열어 다시 확인하지 않음
- 실행 명령 인자 안의 글은 검사에 한계가 있음. 코드 글을 넘기는 꼴(sh -c, python -c 등)과 비밀 인자 모양만 막고, 프로그램이 인자를 어떻게 읽는지는 확인하지 않음
- 확인한 공식 주소와 본 날짜는 묶음 정의에 적힌 값. 이 명령이 그 주소를 열어 다시 확인하지 않음
