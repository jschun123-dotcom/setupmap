# 판정 모델 이미지. 러너만 짓는다. 빌드 폴더는 judge/ (비밀값과 자료가 없는 폴더).
#
# 학습하는 판(baseline·data·model·mixed): 두 번에 나눠 지음
#   1) docker build --target model --output type=local,dest=out --build-context data=$FOGMAP_TRAIN_DATA_DIR \
#        --build-arg DATA_VERSION=<해시 8자> --build-arg GIT_SHA=<커밋> --build-arg FOGMAP_MLFLOW_URI=<주소> judge
#      out/stage.json 은 학습이 실패해도 나온다. 끝 코드는 그 안의 exit_code
#   2) docker build --build-context model=out --build-arg VERSION=<판 번호> -t <임시 이름> judge
# 학습하지 않는 판(redeploy·code·incident): 현행 판의 model.json·card.json 을 out 에 받아 2)만.
#   --build-context model= 이 아래 model 단계를 갈아 끼워 학습 단계가 돌지 않는다.
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv

# 임베딩 모델: 고정한 판을 받아 sha256 확인
FROM base AS encoder
COPY app/__init__.py app/encoder.py app/
RUN python -m app.encoder /encoder

# 자료 자리. --build-context data= 로 갈아 끼움. 안 주면 비어 있어 학습이 '못 잼'으로 끝남
FROM scratch AS data

FROM base AS train
RUN apt-get update && apt-get install -y --no-install-recommends make && rm -rf /var/lib/apt/lists/*
COPY requirements-train.txt .
RUN pip install -r requirements-train.txt
COPY --from=encoder /encoder /encoder
COPY app/ app/
COPY Makefile train.py check.py keep_checked.py evaluate.py change_kind.py prepare_exclude.py ./
COPY model_config.yaml gate.yaml checks.yaml requirements-train.txt SOURCE_COMMIT DATA_VERSION MANIFEST.json ./
ARG DATA_VERSION=none
ARG GIT_SHA=unknown
ARG FOGMAP_MLFLOW_URI=
# make 로 train 과 check(과적합과 누수 점검)를 차례로. prepare.txt 를 먼저 만들어 자료 검사를 건너뜀: train.py 가 같은 검사를 하고 까닭을 stage.json 에 남김
# 실패해도 빌드를 멈추지 않음: 여기서 멈추면 실패 기록(stage.json)을 꺼낼 수 없음. 대신 make 의 끝 코드를 keep_checked.py 가 받아,
# 점검을 통과한 보고서가 없으면(강제로 죽은 때도) model.json 과 card.json 을 지우고 실패로 적음. 둘이 없으면 최종 이미지가 막힘
RUN --mount=type=bind,from=data,target=/data \
    set -e; mkdir -p /out; touch /out/prepare.txt; code=0; \
    make check PY=python JUDGE_OUT=/out DATA="/data/$DATA_VERSION" ENCODER=/encoder GIT_SHA="$GIT_SHA" || code=$?; \
    python keep_checked.py /out "$code"

FROM scratch AS model
COPY --from=train /out/ /

FROM base AS final
COPY requirements-serve.txt .
RUN pip install -r requirements-serve.txt
COPY --from=encoder /encoder /srv/encoder
COPY --from=model model.json card.json /srv/model/
COPY app/ app/
ARG VERSION
RUN test -n "$VERSION"
ENV JUDGE_VERSION=$VERSION
# 벡터 곱(BLAS)이 서버 코어 수만큼 스레드를 띄우면 CPU 1개 몫을 금세 다 써 멈춤: p95 301ms → 22ms. 답은 같음(docs/research/measure-judge-predict.md)
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
USER 1000
EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
