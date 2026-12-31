#!/usr/bin/env bash
# 이미 지은 이미지로 web-smoke 를 우리 방에서 미리 돌린다. 서버에서: bash service/scripts/presmoke.sh <판> <커밋 전체>
# GitLab 의 web-smoke 와 같은 차례(진짜 MariaDB 에 두 번 적용 → api·front 확인 → worker 표시와 종료). 팀 DB 는 쓰지 않는다
# 이번에 만든 파드만 끝에 지운다. 같은 이름이 이미 있으면(앞의 것이 남았거나 남이 돌리는 중) 지우지 않고 멈춘다(scripts/own_pod.sh)
set -euo pipefail
V=$1; C=$2; P=fogmap-presmoke; cd "$(dirname "$0")/.."; ns=my-namespace U=
. "$(pwd -P)/../scripts/own_pod.sh"
k() { kubectl -n my-namespace "$@"; }
rnd() { head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
DBPW=$(rnd); SESS=$(rnd)$(rnd)
trap 'own_pod_drop $P "$U"' EXIT
SEC='securityContext: {readOnlyRootFilesystem: true, allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}'
ENVS="[{name: FOGMAP_DB_HOST, value: 127.0.0.1}, {name: FOGMAP_DB_PORT, value: '3306'}, {name: FOGMAP_DB_USER, value: smoke}, {name: FOGMAP_DB_PASSWORD, value: $DBPW}, {name: FOGMAP_DB_NAME, value: smoke}, {name: FOGMAP_SESSION_SECRET, value: $SESS}"
web() { # 이름 명령
  cat <<Y
    - name: $1
      image: my-namespace/fogmap-web:$V
      imagePullPolicy: Never
      command: [sh, -c, "$2"]
      env: $ENVS, {name: FOGMAP_WORKER_BEAT_PATH, value: /beat/worker}]
      $SEC
      volumeMounts: [{name: tmp, mountPath: /tmp}, {name: beat, mountPath: /beat}, {name: go, mountPath: /go}]
Y
}
made() { cat <<Y
apiVersion: v1
kind: Pod
metadata: {name: $P, labels: {app: fogmap-pretest}}
spec:
  restartPolicy: Never
  automountServiceAccountToken: false
  activeDeadlineSeconds: 600
  volumes: [{name: tmp, emptyDir: {}}, {name: beat, emptyDir: {}}, {name: go, emptyDir: {}}, {name: ftmp, emptyDir: {}}]
  containers:
    - name: db
      image: mariadb:12.1
      env: [{name: MARIADB_RANDOM_ROOT_PASSWORD, value: '1'}, {name: MARIADB_DATABASE, value: smoke}, {name: MARIADB_USER, value: smoke}, {name: MARIADB_PASSWORD, value: $DBPW}]
    - name: front
      image: my-namespace/fogmap-web-front:$V
      imagePullPolicy: Never
      $SEC
      volumeMounts: [{name: ftmp, mountPath: /tmp}]
Y
web tool "sleep 600"
web api "until [ -f /go/on ]; do sleep 0.3; done; exec uvicorn fogmap_web.main:app --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 45"
web worker "until [ -f /go/on ]; do sleep 0.3; done; exec python -m fogmap_web.worker"
}
U=$(made | own_pod_make $P)
k wait --for=condition=Ready pod/$P --timeout=180s >/dev/null
for _ in $(seq 60); do k exec $P -c db -- healthcheck.sh --connect --innodb_initialized >/dev/null 2>&1 && break; sleep 1; done
for n in 1 2; do k exec $P -c tool -- env FOGMAP_SEED_DEMO=1 python db/apply.py mariadb | tail -1; echo "DB 적용 $n 번째 통과"; done
k exec $P -c tool -- touch /go/on; sleep 4
k exec $P -c api -- python -c "$(cat tests/deploy/web_smoke.py)" check "$V" "$C" || { k logs $P -c api --tail=30; exit 1; }
for want in front:101 api:1000; do
  uid=$(k exec $P -c "${want%%:*}" -- awk '/^Uid:/ {print $2}' /proc/1/status); [ "$uid" = "${want##*:}" ] || { echo "${want%%:*} 사용자 $uid"; exit 1; }
done
for _ in $(seq 30); do k exec $P -c worker -- test -s /beat/worker 2>/dev/null && break; sleep 1; done
k exec $P -c worker -- test -s /beat/worker || { k logs $P -c worker --tail=30; exit 1; }
k logs $P -c worker --tail=5
echo "통과: 미리 띄워 보기 $V"
