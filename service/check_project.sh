#!/usr/bin/env bash
# 안개지도 웹 켜기·끄기·다시 켜기·상태 (I-30, 결정 057)
#
# 사용: /Users/my-namespace/my-project/check_project.sh {start|stop|restart|status}     서버에서만
#   start    파드 0 → 1, 준비되면 도메인을 이 웹으로(relay-cli k8s)
#   stop     도메인을 떼고(relay-cli host) 파드 1 → 0
#   restart  중계는 켠 채 파드 1 → 0 → 1. 그동안 잠깐 끊긴다
#   status   파드·판 번호·중계·도메인을 한 표로. 모두 정상이면 끝 코드 0
#
# 이미지와 배포 기록은 건드리지 않고 파드 수만 바꾼다. rollout restart 는 기록에 줄을 더해 다음 되돌리기가
# 같은 이미지로 가게 하므로 쓰지 않는다. 배포가 도는 중이면 거절한다. fogmap-web 말고는 바꾸지 않는다.
# 통로가 묶이는 문(fogmap-door)은 stop 에도 켜 둔다
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$PATH:/path/to/shared/bin"
. scripts/kube_lib.sh

field() { # Deployment jsonpath안쪽
  k get deploy "$1" --ignore-not-found -o "jsonpath={$2}"
}
tag() { local image; image="$(field "$1" '.spec.template.spec.containers[0].image')"; echo "${image##*:}"; }

domain() { # 경로 → 상태 코드. 닿지 않으면 000
  curl -s -o /dev/null -m 10 -w '%{http_code}' "$BASE$1" || true
}
domain_version() {
  curl -s -m 10 "$BASE/health" | sed -n 's/.*"version" *: *"\([^"]*\)".*/\1/p' || true
}

not_deploying() {
  local name generation seen total updated reason
  for name in "$APP" fogmap-judge; do
    generation="$(field "$name" .metadata.generation)"
    [ -n "$generation" ] || continue
    seen="$(field "$name" .status.observedGeneration)"
    total="$(field "$name" .status.replicas)"
    updated="$(field "$name" .status.updatedReplicas)"
    reason="$(field "$name" '.status.conditions[?(@.type=="Progressing")].reason')"
    # 파드가 죽어 있는 것은 배포 중이 아니다. 새 판으로 바뀌는 중인지만 본다
    if [ "$generation" != "$seen" ] || [ "${total:-0}" != "${updated:-0}" ] ||
      { [ "$reason" != NewReplicaSetAvailable ] && [ "$reason" != ProgressDeadlineExceeded ]; }; then
      stop "$name 배포가 도는 중. 끝난 뒤에 다시"
    fi
  done
}

pods_down() {
  k scale "deploy/$APP" --replicas=0
  k wait --for=delete pod -l "app=$APP" --timeout=90s
}

start() {
  [ "$(field "$APP" .spec.replicas)" = 1 ] || k scale "deploy/$APP" --replicas=1
  wait_rollout
  # 통로 관문이 새 파드를 알아보는 데 몇 초 걸린다. 그 전에는 켜지지 않는다
  local want end=$((SECONDS + WAIT))
  want="$(tag "$APP")"
  until route_on; do
    [ "$SECONDS" -lt "$end" ] || stop "중계가 켜지지 않음"
    sleep 2
  done
  until [ "$(domain_version)" = "$want" ] && [ "$(domain /)" = 200 ]; do
    [ "$SECONDS" -lt "$end" ] || stop "파드는 떴지만 도메인이 판 $want 로 열리지 않음"
    sleep 1
  done
  echo "켜짐: $BASE 판 $want"
}

status() {
  local ok=0 name want ready version route page api to="$APP"
  printf '%-14s %-8s %s\n' 항목 상태 내용
  [ -z "$(field "$DOOR" .spec.replicas)" ] || to="$DOOR" # 문이 서기 전의 판에서는 통로가 웹에 바로 묶인다
  for name in "$APP" "$DOOR" fogmap-judge; do
    want="$(field "$name" .spec.replicas)"
    ready="$(field "$name" .status.readyReplicas)"
    if [ -z "$want" ]; then
      printf '%-14s %-8s %s\n' "$name" 없음 "배포된 적 없음"
      [ "$name" != "$APP" ] || ok=1
    elif [ "$want" -gt 0 ] && [ "${ready:-0}" = "$want" ]; then
      printf '%-14s %-8s %s\n' "$name" 정상 "파드 $ready/$want, 판 $(tag "$name")"
    else
      printf '%-14s %-8s %s\n' "$name" 멈춤 "파드 ${ready:-0}/$want, 판 $(tag "$name")"
      ok=1
    fi
  done

  route="$(relay-cli status 2>/dev/null || true)"
  if grep -Eq '모드 *: *k8s' <<<"$route" && grep -Eq "통로 대상 *:.*/$to *\$" <<<"$route"; then
    printf '%-14s %-8s %s\n' 중계 정상 "켜짐, 대상 $to"
  else
    printf '%-14s %-8s %s\n' 중계 꺼짐 "$(grep -E '모드|통로 대상' <<<"$route" | tr -s ' ' | paste -sd ',' - || true)"
    ok=1
  fi

  page="$(domain /)" api="$(domain /api/v1/health)" version="$(domain_version)"
  if [ "$page" = 200 ] && [ "$api" = 200 ] && [ -n "$version" ] && [ "$version" = "$(tag "$APP")" ]; then
    printf '%-14s %-8s %s\n' 도메인 정상 "$BASE 판 $version"
  else
    printf '%-14s %-8s %s\n' 도메인 막힘 "$BASE 화면 $page, API $api, 판 ${version:-모름}"
    ok=1
  fi
  return "$ok"
}

case "${1:-}" in
  start | stop | restart | status) ;;
  *) echo "사용: $0 {start|stop|restart|status}" >&2; exit 2 ;;
esac
if [ $# -gt 2 ] || [ "${2:-$APP}" != "$APP" ]; then echo "거절: $APP 만 다룸(수업 배포 champ·mymodel·watch 와 판정 모델은 바꾸지 않음)" >&2; exit 2; fi
command -v relay-cli >/dev/null || stop "relay-cli 가 없음. 서버에서 돌림"

if [ "$1" = status ]; then status; exit; fi
deploy_exists || stop "$APP 이 아직 배포된 적 없거나 방에 닿지 않음"
not_deploying
case "$1" in
  start) start ;;
  stop)
    relay-cli host
    pods_down
    echo "꺼짐: 이미지와 배포 기록은 그대로"
    ;;
  restart) pods_down; start ;;
esac
