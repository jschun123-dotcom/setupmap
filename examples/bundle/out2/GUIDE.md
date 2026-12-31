# 예시 관측 자료와 화면 묶음 v1 가이드

프로젝트 예시 프로젝트\(지어낸 기록\), 조사 기록 example-bundle, example-bundle-2에서 고른 것으로 만든 환경 묶음.

## 들어 있는 것

| 이름 | 종류 | 출처 등급 | 판 | 고른 이유 |
|---|---|---|---|---|
| 관측 자료 받는 스크립트 | 고른 도구(데이터 받는 스크립트) | 공식 [출처](<https://example.org/observatory/fetch>) | `ghcr.io/example/obs-fetch:1.4.2` | 공식 기관 자료를 바로 받음 (조사 example-bundle) |
| 자료 검색 MCP 서버 | 고른 도구(MCP 서버) | 커뮤니티 [출처](<https://example.org/community/search-mcp>) | `ghcr.io/example/search-mcp:0.9.0` | 에이전트가 자료를 검색할 수 있음 (조사 example-bundle) |
| 별 위치 계산 라이브러리 | 고른 도구(라이브러리) | 공식 [출처](<https://example.org/libs/star-calc>) | npm `star-calc@2.1.0` | 브라우저에서 별 위치를 바로 계산함 (조사 example-bundle-2) |
| 출처 기록 스킬 | 범용 스킬 | 확인 못 함 | 이 저장소 `skills/example-skill` | 이 저장소가 가진 것(고름 면제) |
| 예시 분야 부품 | 분야 부품 | 확인 못 함 | 이 저장소 `docs/research/분야부품_예시.md` | 이 저장소가 가진 것(고름 면제) |

묶을 때 확인한 것(위 '고른 이유'는 조사 기록 그대로, 아래는 묶음 정의에 적은 뒤의 확인):
- 관측 자료 받는 스크립트: 받은 자료를 지우지 않으려면 저장 공간이 필요함을 공식 문서에서 확인\(지어낸 예\)

## 띄우는 법

1. `.env.example`을 `.env`로 복사하고 아래 '필요한 계정과 키'의 값을 채움
2. `docker compose config -q`로 파일이 맞는지 확인
3. `docker compose up -d`로 띄움
4. 프로필이 있는 것은 켤 때만: `docker compose --profile search up -d`

붙이는 저장 공간(컨테이너를 지워도 남음. `docker compose down -v`로 함께 지움):
- `obs-data` → `/data` (관측 자료 받는 스크립트)

설치하는 라이브러리·패키지(판 고정):
- 별 위치 계산 라이브러리: `npm install star-calc@2.1.0`

컨테이너 없이 쓰는 것:
- 별 위치 계산 라이브러리: 화면 코드에서 import로 불러 별 위치를 계산
- 출처 기록 스킬: files/skills/example-skill 폴더를 에이전트 스킬 위치에 복사 (묶음 안 `files/skills/example-skill/SKILL.md`)
- 예시 분야 부품: files/packs 문서를 조사 때 분야 부품으로 읽음 (묶음 안 `files/packs/분야부품_예시.md`)

쓰는 법:
- 관측 자료 받는 스크립트: 띄우면 obs-data 저장 공간의 /data에 오늘 자료를 받음
- 자료 검색 MCP 서버: 에이전트 설정에 http://localhost:8765 를 MCP 서버로 넣음

## 확인한 공식 주소

이미지·패키지마다 묶음 정의에 적은 공식 주소와 본 날짜.

- 관측 자료 받는 스크립트: 이미지 `ghcr.io/example/obs-fetch:1.4.2`, [확인한 곳](<https://ghcr.io/v2/example/obs-fetch/tags/list>), 본 날짜 2026-12-16
- 자료 검색 MCP 서버: 이미지 `ghcr.io/example/search-mcp:0.9.0`, [확인한 곳](<https://ghcr.io/v2/example/search-mcp/tags/list>), 본 날짜 2026-12-16
- 별 위치 계산 라이브러리: 패키지 npm `star-calc@2.1.0`, [확인한 곳](<https://registry.npmjs.org/star-calc/2.1.0>), 본 날짜 2026-12-16

## 필요한 계정과 키

- `OBS_API_KEY`: 관측 자료 받는 스크립트
- `SEARCH_TOKEN`: 자료 검색 MCP 서버
- 컨테이너 없이 쓰는 것에 계정이나 키가 필요한지는 이 묶음이 확인하지 않음. 위 '컨테이너 없이 쓰는 것'의 쓰는 법과 출처 페이지를 볼 것

## 어떻게 골랐나

조사 기록마다 따로 센 숫자(합치지 않음).

조사 기록 example-bundle의 숫자(`python -m fogmap count`와 같은 값).

- ① 범위 안에서 본 수: 3 / 3 (100.0%)
- ② 다른 목록과 겹침(W): 1 / 2 (50.0%)
- ③ 어느 목록에도 없는 곳(이름만 앎): 1곳(학회 발표 자료)
- 흐름: 후보 4, 읽음 3, 쓸모 2, 고름 2

조사 기록 example-bundle-2의 숫자(`python -m fogmap count`와 같은 값).

- ① 범위 안에서 본 수: 2 / 2 (100.0%)
- ② 다른 목록과 겹침(V): 1 / 1 (100.0%)
- ③ 어느 목록에도 없는 곳(이름만 앎): 1곳(사내 코드)
- 흐름: 후보 2, 읽음 2, 쓸모 1, 고름 1

고른 이유와 계보, 전체 흐름은 `PROOF.md`.

## 확인하지 않은 것

- 뜨는지 검사(G8)는 하지 않음. 묶음 판은 draft
- 출처 등급은 묶음 정의에 적힌 값. 공식 저장소를 열어 다시 확인하지 않음
- 실행 명령 인자 안의 글은 검사에 한계가 있음. 코드 글을 넘기는 꼴(sh -c, python -c 등)과 비밀 인자 모양만 막고, 프로그램이 인자를 어떻게 읽는지는 확인하지 않음
- 확인한 공식 주소와 본 날짜는 묶음 정의에 적힌 값. 이 명령이 그 주소를 열어 다시 확인하지 않음
