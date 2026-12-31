#!/usr/bin/env bash
# 웹 배포 (I-04, FR-097, research R-14)
#
# 사용: bash scripts/web_deploy.sh deploy|check|route
#   deploy  CI 의 web-deploy 가 부른다. deploy/web/VERSION 의 판을 올리고 확인한다. 실패하면 앞 판으로 되돌리고 1
#   check   지금 파드의 front 안 /health 판이 deploy/web/VERSION 과 같은지만 본다(읽기만)
#   route   공용 중계를 켜고, 꺼 보고, 다시 켠 채로 끝낸다. 서버 로그인 셸에서만
#     ssh 로: ssh 서버 'zsh -l -c "cd ~/my-project && bash scripts/web_deploy.sh check"'
#
# 첫 배포(Deployment 가 없음)는 도메인이 아직 닫혀 있으므로 front 안에서 확인하고, 실패하면 만든 Deployment 를 지운다.
# 웹을 바꾸기 전에 문(door.yaml)을 세우고 통로를 거기에 묶는다. 이미 서 있으면 그대로 둔다. 못 세우면 웹은 바꾸지 않는다.
# 두 번째부터는 도메인이 닫혀 있으면 아무것도 바꾸지 않고 멈춘다. 교체하는 동안 roll_probe.sh 로 끊김을 잰다.
set -euo pipefail
cd "$(dirname "$0")/.."
. scripts/kube_lib.sh

version="$(tr -d '[:space:]' <deploy/web/VERSION)"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || stop "deploy/web/VERSION 은 1.2.3 꼴이어야 함"

first=false
old_image=""
old_revision=""
touched=false
door_moving=false
result=failed
back_from="" # 되돌리기를 시작한 때와 앞 판이 답한 때
back_to=""

render() { sed "s/__VERSION__/$version/g" "deploy/web/k8s/$1.yaml"; }

# 통로를 문에 묶는다. 라벨을 옮기는 동안에도 붙은 Service 가 하나는 있게 문에 먼저 붙이고 웹에서 뗀다
open_door() {
  render door | k apply -f -
  k rollout status "deploy/$DOOR" --timeout=120s || stop "문이 뜨지 않음. 통로와 웹은 그대로"
  local before
  before="$(k get service "$DOOR" --ignore-not-found -o name)"
  if ! $first && [ -z "$before" ]; then door_moving=true; fi # 이미 문을 쓰고 있으면 실패해도 떼지 않는다
  render door-service | k apply -f -
  render service | k apply -f -
  if $first; then return; fi # 도메인이 아직 닫혀 있다
  local end=$((SECONDS + WAIT))
  until through_door; do
    [ "$SECONDS" -lt "$end" ] || stop "도메인이 문을 지나지 않음"
    sleep 1
  done
  door_moving=false
  echo "통로 → $DOOR"
}

close_door() { # 통로를 옮기다 실패: 웹에 다시 묶는다
  echo "문으로 옮기지 못함: 통로를 $APP 에 되돌림"
  k label service "$APP" tunnel=on --overwrite && k delete service "$DOOR" --ignore-not-found ||
    echo "통로를 되돌리지 못함. 사람이 봐야 함(tunnel-status)" >&2
}

restore() {
  if $first; then
    echo "첫 배포 실패: 만든 Deployment 를 지움"
    k delete deploy "$APP" --ignore-not-found && result=removed
    return
  fi
  echo "실패: 앞 판 ${old_image##*:} 로 되돌림"
  back_from="$(stamp)"
  if ! { k rollout undo "deploy/$APP" --to-revision="$old_revision" && wait_rollout && check_front "${old_image##*:}"; }; then
    echo "되돌리지 못함. 사람이 봐야 함" >&2
    return
  fi
  # 실패한 판의 기록을 지운다. 남겨 두면 나중의 rollback 작업이 이 판으로 돌아간다
  local name image
  k get rs -l "app=$APP" -o 'jsonpath={range .items[*]}{.metadata.name}{" "}{.spec.template.spec.containers[?(@.name=="front")].image}{"\n"}{end}' |
    while read -r name image; do
      if [ "${image##*:}" = "$version" ]; then k delete rs "$name" </dev/null; fi
    done || echo "실패한 판의 ReplicaSet 을 지우지 못함: rollback 작업 전에 지워야 함" >&2
  # 파드가 떴어도 바깥에서는 아직 실패할 수 있다. 공개 주소에서 앞 판이 답하는 것을 본 때가 되돌린 때다(rollback.sh 와 같은 확인)
  wait_web_version "${old_image##*:}" "$WAIT" || { echo "앞 판은 떴지만 도메인에서 확인하지 못함. 사람이 봐야 함(중계 확인: relay-cli status)" >&2; return; }
  back_to="$(stamp)"
  result=restored
}

finish() {
  local code=$?
  trap - EXIT
  trap '' TERM INT
  set +e
  end_probe
  if $door_moving; then close_door; fi
  if $touched && [ "$code" -ne 0 ]; then restore; fi
  if [ -d "$OUT" ]; then
    printf '{"version": "%s", "commit": "%s", "first": %s, "previous_image": %s, "previous_revision": %s, "result": "%s", "ended_at": "%s"}\n' \
      "$version" "${CI_COMMIT_SHA:-unknown}" "$first" \
      "$([ -n "$old_image" ] && printf '"%s"' "$old_image" || echo null)" \
      "$([ -n "$old_revision" ] && printf '"%s"' "$old_revision" || echo null)" \
      "$result" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$OUT/deploy.json"
    cat "$OUT/deploy.json"
    if ! $first && [ "$result" != already ]; then tell_roll deploy "${old_image##*:}" "$version" "$result" "$back_from" "$back_to"; fi
  fi
  close_kube
  exit "$code"
}

deploy() {
  mkdir -p "$OUT"
  local exists
  exists="$(k get deploy "$APP" --ignore-not-found -o name)" # 못 읽으면 여기서 멈춘다. '없음'과 섞이지 않게
  if [ -z "$exists" ]; then
    first=true
    echo "직전 이미지 없음: 첫 배포"
  else
    old_image="$(image_now)"
    old_revision="$(revision_now)"
    local old="${old_image##*:}"
    echo "직전 이미지 $old_image (교체 기록 $old_revision 번)"
    if [ "$old" = "$version" ]; then
      echo "이미 이 판이 올라가 있어 확인만 함"
      wait_rollout
      check_front "$version" "${CI_COMMIT_SHA:-}"
      check_no_token "$version"
      result=already
      return
    fi
    if [ "$(printf '%s\n' "$old" "$version" | sort -V | tail -1)" = "$old" ]; then
      stop "더 새 판 $old 이(가) 올라가 있음. 앞 판으로 가려면 rollback 작업을 씀"
    fi
    web_open || stop "중계가 꺼져 있음($BASE 의 화면이나 /api/v1/health 가 200 이 아님). 아무것도 바꾸지 않음"
    start_probe
  fi

  # 문은 뜰 때 웹 Service 의 주소를 찾으므로 첫 배포에서는 그것부터
  if $first; then render service | k apply -f -; fi
  open_door
  touched=true
  render deployment | k apply -f -
  wait_rollout
  check_front "$version" "${CI_COMMIT_SHA:-}" # 이 파이프라인이 시험한 이미지인지도 본다
  check_no_token "$version"
  if ! $first; then
    wait_web_version "$version" "$WAIT"
    sleep "$SETTLE"
    end_probe || stop "교체 중 끊긴 요청이 있음($OUT/probe.json)"
  fi
  result=deployed
}

route() {
  export PATH="$PATH:/path/to/shared/bin"
  command -v relay-cli >/dev/null || stop "relay-cli 가 없음. 서버 로그인 셸에서 돌림"
  check_front "$version" # 이어질 파드가 있어야 켜진다

  turn_on() {
    local state end=$((SECONDS + 30))
    route_on || stop "중계가 켜지지 않음"
    state="$(relay-cli status)"
    grep -Eq "통로 대상 *:.*/$DOOR *\$" <<<"$state" || stop "통로 대상이 $DOOR 이 아님"
    grep -Eq '백엔드 *:.*비어 있음' <<<"$state" || stop "서버 18081 를 누가 쓰고 있음"
    wait_web_version "$version" 30
    until web_open; do [ "$SECONDS" -lt "$end" ] || stop "도메인의 화면이나 /api/v1/health 가 200 이 아님"; sleep 1; done
    echo "켜짐: $BASE 의 화면과 /api/v1/health 200"
  }
  turn_on
  relay-cli host
  local end=$((SECONDS + 30)) seen
  while :; do
    seen="$(fetch "$BASE/health")"
    [ "$seen" = "200 $version" ] || break
    [ "$SECONDS" -lt "$end" ] || stop "중계를 껐는데 도메인이 아직 이 웹으로 이어짐"
    sleep 1
  done
  echo "꺼짐: 도메인 /health 가 '$seen'"
  turn_on
  echo "켜 둔 채로 끝냄"
}

case "${1:-}" in
  deploy | check | route) ;;
  *) sed -n '4,8p' "$0" >&2; exit 2 ;;
esac
trap close_kube EXIT
trap 'exit 143' TERM INT
open_kube
case "$1" in
  deploy) trap finish EXIT; deploy ;;
  check) check_front "$version" ;;
  route) route ;;
esac
