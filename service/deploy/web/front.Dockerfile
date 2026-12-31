# 화면 이미지. 화면 파일은 node 로 만들고 nginx 가 내보낸다(결정 058·059)
# 볼 곳은 service/ 이고, engine 은 같은 커밋의 pyproject.toml, fogmap/, plugin/, plugin-map/ 만 든 폴더다(--build-context, web-build 참고)
# 쓰던 AI에 붙이는 설치 파일(결정 075). 정한 것만 들었는지 보고, 풀어서 비밀값도 본다. 걸리면 이미지가 지어지지 않는다
FROM python:3.12-slim AS install
RUN pip install --no-cache-dir uv==0.13.7
COPY scripts/install_files.py scripts/secret_scan.sh /build/scripts/
COPY --from=engine / /engine/
RUN python /build/scripts/install_files.py /engine /install \
 && for f in /install/*/*; do python -m zipfile -e "$f" "/unpacked/$(basename "$f")"; done \
 && bash /build/scripts/secret_scan.sh files /unpacked /install/install.json /install/setupmap.json /install/marketplace.json

FROM node:22-slim AS build
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM nginx:1.30.7-alpine
RUN rm -rf /usr/share/nginx/html/*
COPY deploy/web/nginx.conf /etc/nginx/nginx.conf
COPY --from=build /src/dist /usr/share/nginx/html
COPY --from=install /install /usr/share/nginx/html/install
ARG VERSION
ARG COMMIT
LABEL org.opencontainers.image.version=$VERSION org.opencontainers.image.revision=$COMMIT
# 이 이미지의 nginx 사용자. 쿠버네티스 runAsNonRoot 는 숫자여야 확인할 수 있다
USER 101
EXPOSE 8080
# 바탕 이미지의 시작 스크립트는 우리가 안 쓰는 conf.d 를 고치려 하므로 거치지 않는다
ENTRYPOINT ["nginx", "-g", "daemon off;"]
