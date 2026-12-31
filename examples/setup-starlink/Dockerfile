# 고른 npm 라이브러리를 깔 이미지. 짓고 돌리기: docker compose up --build
# 아직 지어 보거나 띄워 보지 않음. 공식 Node.js 이미지에서 시작
FROM node:26-slim

WORKDIR /setup
RUN chown node /setup

COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY --chown=node files/example ./files/example

# 뿌리 권한이 아닌 사용자로 돎
USER node
CMD ["node", "files/example/example.mjs"]
