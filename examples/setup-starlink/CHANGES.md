# 셋업에서 더하거나 바꾼 것 (2026-12-30)

고른 꾸러미와 판은 그대로. 추가 꾸러미 없음.

- `package.json`: `"type": "module"`, `fetch`·`dev` 실행 줄 추가
- `vite.config.js`: 127.0.0.1:5173 고정, `worker.format: 'es'` (satellite.js 7.2.0 에 딸린 WASM 코드의 top-level await 때문에 기본 형식으로는 빌드 실패)
- `src/worker.js`: 준비 알림 뒤에 자료를 받음 (준비 전 메시지가 버려져 "불러오는 중"에서 멈춤)
- `scripts/fetch-data.mjs`: 2시간 간격, 200 아닌 답 뒤에는 `--retry` 전까지 요청 안 함
- `Dockerfile`·`docker-compose.yml` 은 고치지 않음. 화면은 컨테이너에 들어가지 않고 예제만 돎
