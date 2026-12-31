#!/usr/bin/env bash
# 올리기 전 시험: GitLab과 같은 이미지에서 같은 명령을 돌린다. 서버에서: bash service/scripts/pretest.sh <커밋> [이름]
# 맥이나 윈도에서 통과해도 GitLab에서 막히는 일이 있어(0.1.2, 이미지에 curl 이 없음) 만들었다. 통과한 커밋만 GitLab에 올린다
# 결과: /tmp/pretest_<이름>/{web,root}.log 와 끝 코드. 방에 파드 둘을 띄웠다가 지운다. 이번에 만든 것만 지우고, 같은 이름이 이미 있으면 지우지 않고 멈춘다(scripts/own_pod.sh)
k() { kubectl -n my-namespace "$@"; }; C=$1; N=${2:-t}; R=~/Projects/setupmap; O=/tmp/pretest_$N; K=k; ns=my-namespace UW= UR=
. "$(cd "$(dirname "$0")" && pwd -P)/../../scripts/own_pod.sh"
pod() { # 이름 이미지
cat <<Y | own_pod_make fogmap-pretest-$N-$1
apiVersion: v1
kind: Pod
metadata: {name: fogmap-pretest-$N-$1, labels: {app: fogmap-pretest}}
spec:
  restartPolicy: Never
  automountServiceAccountToken: false
  activeDeadlineSeconds: 3000
  terminationGracePeriodSeconds: 1
  containers:
    - name: t
      image: $2
      command: [bash, -c, "while :; do sleep 5; done"]  # 남겨진 자식을 거두는 bash 가 1번이어야 GitLab 러너와 같다
      resources: {requests: {cpu: "1", memory: 1Gi}, limits: {cpu: "4", memory: 4Gi}}
Y
}
trap 'own_pod_drop fogmap-pretest-$N-web "$UW"; own_pod_drop fogmap-pretest-$N-root "$UR"' EXIT
UW=$(pod web node:22-slim) && UR=$(pod root python:3.14.10-bookworm) || exit 1
rm -rf $O; mkdir -p $O                                 # 이름을 잡은 뒤에 비움(같은 이름으로 도는 시험의 기록을 지우지 않게)
git -C $R fetch -q; git -C $R update-ref refs/heads/pretest-$N $C; git -C $R bundle create -q $O/repo.bundle pretest-$N; git -C $R update-ref -d refs/heads/pretest-$N
run() { # 이름 명령 UID
  P=fogmap-pretest-$N-$1; $K wait --for=condition=Ready pod/$P --timeout=240s >/dev/null 2>$O/$1.err || { echo 안뜸 > $O/$1.code; return; }
  $K exec -i $P -- sh -c 'cat > /repo.bundle' < $O/repo.bundle
  $K exec $P -- bash -c "$2" > $O/$1.log 2>&1; echo $? > $O/$1.code; own_pod_drop $P "$3"; }
CL='set -e; export CI=true GITLAB_CI=true; git clone -q -b pretest-'$N' /repo.bundle /builds; cd /builds; git config --global --add safe.directory /builds; git update-ref refs/remotes/origin/main HEAD;'
run web "export DEBIAN_FRONTEND=noninteractive; apt-get update -qq && apt-get install -y -qq --no-install-recommends ca-certificates curl git libgomp1 make nginx-light python3 python3-venv >/dev/null && python3 -m venv /opt/uv && /opt/uv/bin/pip install --quiet uv==0.13.7 && export PATH=/opt/uv/bin:\$PATH; $CL bash service/scripts/check.sh; bash service/scripts/secret_scan.sh repo" "$UW" &
run root "$CL export TZ=KST-9 CHECK_BASE=origin/main; find examples -name '*.jsonl' -exec touch -d 2026-12-21T19:25:00Z {} +; python3 -m venv .venv; .venv/bin/python -m pip install -q -r requirements-dev.txt; bash scripts/check.sh" "$UR" &
wait; echo "웹 $(cat $O/web.code) 바깥쪽 $(cat $O/root.code)" | tee $O/done
[ "$(cat $O/web.code)$(cat $O/root.code)" = 00 ]
