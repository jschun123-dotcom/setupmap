# 범용 셋업 이미지 (결정 066). 어느 프로젝트에나 쓰는 파이썬 부품만 담고, 체험(worker/trial_runner.py)이 여기서 시작한다.
# 무엇이 들고 왜 들었는지는 backend/src/fogmap_web/layers/general.json. 짓는 법은 deploy/ci/service.gitlab-ci.yml 의 base-build.
# general.json 을 고치면 그 파일의 version 과 VERSION 을 함께 올린다
FROM python:3.12-slim
COPY backend/src/fogmap_web/layers/install.py backend/src/fogmap_web/layers/general.json /opt/fogmap/
RUN python /opt/fogmap/install.py /opt/fogmap/general.json
ARG VERSION
ARG COMMIT
LABEL org.opencontainers.image.version=$VERSION org.opencontainers.image.revision=$COMMIT
USER 1000
ENV HOME=/tmp
CMD ["python", "/opt/fogmap/install.py", "show"]
