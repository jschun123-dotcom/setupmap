# starlink-map v1 가이드

프로젝트 starlink-map, 조사 기록 starlink-map에서 고른 것으로 만든 환경 묶음.

## 이미 있는 비슷한 프로젝트

새로 만들기 전에 먼저 볼 것 6개입니다. 조사가 연 페이지에 적힌 것만 옮겼습니다.

- **tristedw/starlink-tracker** <https://github.com/tristedw/starlink-tracker> (이번에 고름)
  - 의도와 겹치는 정도: 쓸모 있음으로 판정. 스타링크 지금 위치를 3D 지구에 보이는 MIT 화면이 이미 있음
  - 쓴 것: SGP4, CelesTrak 스타링크 자료, 3D 지구와 2D 지도 <https://raw.githubusercontent.com/tristedw/starlink-tracker/HEAD/README.md>
  - 라이선스: MIT <https://raw.githubusercontent.com/tristedw/starlink-tracker/HEAD/README.md>
  - 마지막으로 고친 때: 2026-11-18 <https://api.github.com/repos/tristedw/starlink-tracker>
- **globe.gl 위성 예제** <https://github.com/vasturiano/globe.gl> (이번에 고름)
  - 의도와 겹치는 정도: 쓸모 있음으로 판정. globe.gl 입자 층과 satellite.js 를 잇는 짧은 코드 전체가 있음
  - 쓴 것: globe.gl 입자 층, satellite.js <https://raw.githubusercontent.com/vasturiano/globe.gl/master/example/satellites/index.html>
  - 라이선스: 확인 못 함
  - 마지막으로 고친 때: 확인 못 함
- **Perigee** <https://github.com/dlamarre-dev/Perigee>
  - 의도와 겹치는 정도: 쓸모 없음으로 판정. 위성 전체와 태양계까지 다루는 큰 화면이라 고쳐 쓸 출발점으로는 넓음
  - 쓴 것: SGP4, CelesTrak 요소 <https://raw.githubusercontent.com/dlamarre-dev/Perigee/HEAD/README.md>
  - 라이선스: MIT <https://raw.githubusercontent.com/dlamarre-dev/Perigee/HEAD/README.md>
  - 마지막으로 고친 때: 2026-12-30 <https://api.github.com/repos/dlamarre-dev/Perigee>
- **satellitemap.space** <https://satellitemap.space>
  - 의도와 겹치는 정도: 쓸모 없음으로 판정. 소스를 고칠 수 없는 웹 서비스라 직접 만드는 데 쓸 것이 없음
  - 쓴 것: 확인 못 함
  - 라이선스: 확인 못 함
  - 마지막으로 고친 때: 확인 못 함
- **dsuarezv/satellite-tracker** <https://api.github.com/repos/dsuarezv/satellite-tracker>
  - 의도와 겹치는 정도: 쓸모 없음으로 판정. 2024년 1월 뒤 고침이 없음
  - 쓴 것: 확인 못 함
  - 라이선스: MIT
  - 마지막으로 고친 때: 2024-01-14
- **KeepTrack \(keeptrack.space\)** <https://github.com/thkruz/keeptrack.space>
  - 의도와 겹치는 정도: 쓸모 없음으로 판정. AGPL-3.0 이고 분석 도구라 간단한 개인 화면에는 큼
  - 쓴 것: TypeScript, WebGL 2 <https://raw.githubusercontent.com/thkruz/keeptrack.space/HEAD/README.md>
  - 라이선스: AGPL-3.0 <https://api.github.com/repos/thkruz/keeptrack.space>
  - 마지막으로 고친 때: 2026-12-30 <https://api.github.com/repos/thkruz/keeptrack.space>

## 무엇이 다른가 (AI 초안)

조사한 AI가 읽은 것과 의도를 견준 초안입니다. 틀릴 수 있습니다. 이 글에서 바로 고치고, 고친 줄의 표시는 지웁니다.

- **tristedw/starlink-tracker**: 이미 하려던 것을 하며 직접 만든 것은 아님 (AI 초안)
- **globe.gl 위성 예제**: 저장된 예시 궤도를 빠르게 감아 돌리며 스타링크의 지금 위치가 아님 (AI 초안)
- **Perigee**: 스타링크만이 아니라 위성 전체와 태양계까지 다루는 큰 화면 (AI 초안)
- **satellitemap.space**: 첫 화면에 소스와 라이선스가 적혀 있지 않은 웹 서비스라 고쳐 쓸 수 없음 (AI 초안)
- **dsuarezv/satellite-tracker**: 스타링크 전용이 아니고 2024년 뒤 고침이 없음 (AI 초안)
- **KeepTrack \(keeptrack.space\)**: 위성 전반의 큰 분석 도구 (AI 초안)
- **내가 만들 것만의 점**: 아직 적지 않음. 위를 보고 사람이 적는 줄

## 들어 있는 것

| 이름 | 종류 | 출처 등급 | 판 | 고른 이유 |
|---|---|---|---|---|
| satellite.js | 고른 도구(라이브러리) | 확인 못 함 [출처](<https://github.com/shashwatak/satellite-js>) | npm `satellite.js@7.2.0` | 첫째: OMM 을 받아 위경도·고도로 바꿈 |
| globe.gl | 고른 도구(라이브러리) | 확인 못 함 [출처](<https://raw.githubusercontent.com/vasturiano/globe.gl/master/README.md>) | npm `globe.gl@2.46.2` | 함께: 3D 지구와 입자 층 |
| Vite | 고른 도구(라이브러리) | 확인 못 함 [출처](<https://registry.npmjs.org/vite/8.4.6>) | npm `vite@8.4.6` | 함께: 화면을 띄우고 묶는 도구 |
| three-globe 예제 지구 그림 \(NASA Blue Marble\) | 고른 도구(라이브러리) | 확인 못 함 [출처](<https://unpkg.com/three-globe@2.45.7/?meta>) | npm `three-globe@2.45.7` | 함께: 지구 표면 그림. 꾸러미에 들어 있음 |

## 까는 법

두 길 가운데 하나만 하면 됨.

### 컨테이너로 (도커가 있을 때)

```
docker compose up --build
```

**아직 지어 보거나 띄워 보지 않음.** 처음 지을 때 멈출 수 있고, 그러면 나온 글을 쓰던 AI에게 보여 주고 고쳐 달라고 하면 됨.

`Dockerfile`로 라이브러리가 깔린 이미지를 짓고(처음에는 몇 분), 첫 작업 예제를 한 번 돌리고 끝남.

내 코드를 그 안에서 돌리기(이 폴더의 파일이 `/setup/work`로 보임):

```
docker compose run --rm -v "${PWD}:/setup/work" -w /setup/work setup node 내파일.mjs
```

### 이 PC에 바로

설치하는 라이브러리·패키지(판 고정):
- satellite.js: `satellite.js@7.2.0`
- globe.gl: `globe.gl@2.46.2`
- Vite: `vite@8.4.6`
- three-globe 예제 지구 그림 \(NASA Blue Marble\): `three-globe@2.45.7`

npm 꾸러미 판들이 함께 풀리는 것을 확인함\(딸려 오는 것까지 90개\). 깔아 보지는 않음. 고른 것의 지문은 등록소의 값과 같음

npm 꾸러미는 `package.json`에 있음. 이 폴더에 한 번에 설치(Node.js가 있어야 함):

```
npm ci
```

컨테이너 없이 쓰는 것:
- satellite.js: CelesTrak CSV\(OMM\)를 읽어 지금 시각의 위도·경도·고도를 셈함
- globe.gl: 3D 지구에 입자 층으로 위성을 점 구름으로 표시
- Vite: PC에서 화면을 띄움
- three-globe 예제 지구 그림 \(NASA Blue Marble\): 지구 표면 그림 example/img/earth-blue-marble.jpg \(출처 NASA 표기\)

## 처음 해 볼 것

**연습용 위성 1,000개의 지금 위치를 한 번에 셈하기**

고도 약 550 km, 기울기 53도인 가짜 위성 1,000개를 6자리 번호의 CSV로 만들어 satellite.js로 읽고 위치를 셈합니다. 1,000개가 모두 셈되고 위도가 53도 안팎, 고도가 550 km 근처면 화면에 점으로 찍을 자료가 준비된 것입니다.

위의 '까는 법'대로 깐 뒤 이 폴더에서:

```
node files/example/example.mjs
```

60초 안에 끝나고, 마지막에 나오는 결과가 아래와 맞으면 된 것. 자료는 예제가 스스로 만든 작은 연습 자료라 인터넷과 키가 필요 없음.

| 결과 칸 | 기대 범위 |
|---|---|
| `count` | 1000 ~ 1000 |
| `max_abs_lat` | 52 ~ 54 |
| `min_alt_km` | 520 ~ 570 |
| `max_alt_km` | 545 ~ 600 |

AI가 쓴 코드(`files/example/example.mjs`)이고 아직 돌려 보지 않음. 내 자료에 쓰기 전에 읽어 볼 것. 안 돌면 쓰던 AI에게 고쳐 달라고 하면 됨(세 번까지, 고친 것은 `FIXES.md`).

## 확인한 공식 주소

이미지·패키지마다 묶음 정의에 적은 공식 주소와 본 날짜.

- satellite.js: 패키지 npm `satellite.js@7.2.0`, [확인한 곳](<https://registry.npmjs.org/satellite.js/7.2.0>), 본 날짜 2026-12-30
- globe.gl: 패키지 npm `globe.gl@2.46.2`, [확인한 곳](<https://registry.npmjs.org/globe.gl/2.46.2>), 본 날짜 2026-12-30
- Vite: 패키지 npm `vite@8.4.6`, [확인한 곳](<https://registry.npmjs.org/vite/8.4.6>), 본 날짜 2026-12-30
- three-globe 예제 지구 그림 \(NASA Blue Marble\): 패키지 npm `three-globe@2.45.7`, [확인한 곳](<https://registry.npmjs.org/three-globe/2.45.7>), 본 날짜 2026-12-30

## 필요한 계정과 키

- 키 없이 쓰는 것(셋업을 만든 AI가 적음): satellite.js, globe.gl, Vite, three-globe 예제 지구 그림 \(NASA Blue Marble\)

## 쓰던 AI가 저절로 읽는 파일

- `AGENTS.md`: 만들려는 것, 고른 것과 판, 돌리고 확인하는 명령. `CLAUDE.md`: Claude Code가 그 글을 끌어와 읽게 하는 한 줄
- 이 폴더를 바로 열어 AI를 켜면 더 할 일이 없음
- 이 폴더가 작업 폴더의 아래에 있으면 켤 때 읽히지 않음. 작업 폴더 맨 위의 `CLAUDE.md`에 아래 한 줄을 더함(없으면 새로 만들고, 있으면 있던 글은 그대로 둠. 폴더 이름이 다르면 그 이름으로)

```
@fogmap-setup/AGENTS.md
```

- `AGENTS.md`를 읽는 다른 도구(Codex 등)는 작업 폴더 맨 위의 `AGENTS.md`에 '`fogmap-setup/AGENTS.md`를 먼저 읽고 따름'이라고 한 줄 더함
- 이 폴더를 남에게 건넬 때는 `AGENTS.md`의 '만들려는 것'을 먼저 봄. 조사할 때 적은 목적이 그대로 들어 있음

## 어떻게 골랐나

조사 기록 starlink-map의 숫자(`python -m fogmap count`와 같은 값).

- ① 범위 안에서 본 수: 27 / 27 (100.0%)
- ② 다른 목록과 겹침(GitHub 주제 starlink): 0 / 15 (0.0%)
- ③ 어느 목록에도 없는 곳(이름만 앎): 2곳(유료 위성 추적 API, 데스크톱 게임 엔진)
- 흐름: 후보 33, 읽음 27, 쓸모 20, 고름 20

고른 이유와 계보, 전체 흐름은 `PROOF.md`.

## 확인하지 않은 것

- 뜨는지 검사(G8)는 하지 않음. 묶음 판은 draft
- 첫 작업 예제는 AI가 쓴 코드이고 이 셋업을 만들 때 돌려 보지 않음. 코드 글에서 셋업 밖의 꾸러미, 인터넷, 키를 쓰는 곳이 없는지만 봄. 꾸러미가 안에서 하는 일은 보지 못함
- 출처 등급은 묶음 정의에 적힌 값. 공식 저장소를 열어 다시 확인하지 않음
- 확인한 공식 주소와 본 날짜는 묶음 정의에 적힌 값. 이 명령이 그 주소를 열어 다시 확인하지 않음
