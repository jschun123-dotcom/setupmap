# 학습 데이터의 표(table.py)만 만드는 이미지. 배포하지 않음. scripts/judge_ci.py 가 학습 뒤나 '표만 올리기'에서 부름
#   docker build -f judge/table.Dockerfile --output type=local,dest=out --build-context data=<자료 판> judge
# base, encoder, 학습 의존성의 줄은 Dockerfile 과 글자까지 같게 둠(시험이 견줌): 지어 둔 층을 다시 써 새로 받지 않음
FROM scratch AS data

FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv

FROM base AS encoder
COPY app/__init__.py app/encoder.py app/
RUN python -m app.encoder /encoder

FROM base AS made
RUN apt-get update && apt-get install -y --no-install-recommends make && rm -rf /var/lib/apt/lists/*
COPY requirements-train.txt .
RUN pip install -r requirements-train.txt
COPY --from=encoder /encoder /encoder
COPY . judge/
RUN --mount=type=bind,from=data,target=/data mkdir /out && make -s -C judge capped PY=python RUN="python table.py --data /data --encoder /encoder --out /out"

FROM scratch AS result
COPY --from=made /out/ /
