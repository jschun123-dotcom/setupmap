# 백엔드 이미지. api 와 worker 가 같은 이미지를 쓴다(research R-01)
# 짓는 법은 deploy/ci/service.gitlab-ci.yml 의 web-build. 볼 곳은 service/ 이고,
# engines 는 engines.txt 의 커밋마다 git archive 로 꺼낸 <커밋>/fogmap 폴더들이다
FROM python:3.12-slim AS build
RUN pip install --no-cache-dir uv==0.13.7
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/src backend/src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim
WORKDIR /app
COPY --from=build /app/.venv .venv
# 셋업의 꾸러미 판들이 함께 풀리는지 볼 때만 부른다(m10_setups/fits.py). 없으면 못 봤다고 적는다
COPY --from=build /usr/local/bin/uv /usr/local/bin/uv
# DB 적용 파일(I-07, I-18 의 initContainer 가 씀)
COPY db db
# 평가 도메인 목록은 I-48 이 만든다. 아직 없어도 지어지게 별표 꼴로 적는다
COPY deploy/web/engines.txt deploy/web/eval_domains.tx[t] deploy/web/
COPY --from=engines / engines/
ARG VERSION
ARG COMMIT
LABEL org.opencontainers.image.version=$VERSION org.opencontainers.image.revision=$COMMIT
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_CACHE_DIR=/tmp/uv \
    FOGMAP_VERSION=$VERSION FOGMAP_COMMIT=$COMMIT
USER 1000
EXPOSE 8000
# 파드 안에서만 듣는다. 끝낼 때 이어지는 응답을 45초까지 기다린다(종료 유예 60초 안)
CMD ["uvicorn", "fogmap_web.main:app", "--host", "127.0.0.1", "--port", "8000", "--timeout-graceful-shutdown", "45"]
