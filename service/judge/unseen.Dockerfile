# 처음 보는 분야 검사(unseen.py)만 도는 이미지. 배포하지 않음. scripts/judge_ci.py 가 학습 뒤에 부름
#   docker build -f judge/unseen.Dockerfile --output type=local,dest=out --build-context data=<자료 판> \
#     --build-context champion=<현행 판의 judge> --build-context champion_data=<현행 판이 배운 자료 판> judge
# Dockerfile 과 따로 둔 까닭: 거기에 더하면 서빙 이미지는 그대로인데도 변화 종류가 code 가 되어 웹의 [다시 학습]이 멈춤
# base, encoder, 학습 의존성의 줄은 Dockerfile 과 글자까지 같게 둠(시험이 견줌): 지어 둔 층을 다시 써 새로 받지 않음
FROM scratch AS data
FROM scratch AS champion
FROM scratch AS champion_data

FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv

FROM base AS encoder
COPY app/__init__.py app/encoder.py app/
RUN python -m app.encoder /encoder

# 현행 판의 임베딩. encoder.py 가 같으면 위의 것을 그대로 다시 씀
FROM base AS champion_encoder
COPY --from=champion app/__init__.py app/encoder.py app/
RUN python -m app.encoder /encoder

FROM base AS measure
RUN apt-get update && apt-get install -y --no-install-recommends make && rm -rf /var/lib/apt/lists/*
COPY requirements-train.txt .
RUN pip install -r requirements-train.txt
COPY --from=encoder /encoder /encoder
COPY --from=champion_encoder /encoder /champion_encoder
COPY . judge/
COPY --from=champion . champion/
RUN --mount=type=bind,from=data,target=/data --mount=type=bind,from=champion_data,target=/champion_data \
    mkdir /out && make -s -C judge capped PY=python RUN="python unseen.py --data /data --encoder /encoder --champion /srv/champion --champion-encoder /champion_encoder \
      --champion-data /champion_data --out /out/unseen.json"

FROM scratch AS result
COPY --from=measure /out/ /
