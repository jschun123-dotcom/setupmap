#!/usr/bin/env bash
# 되돌리기. CI 의 수동 작업 rollback 만 부른다 (I-04, FR-096·097, research R-14)
#
# 사용: ROLLBACK=web|judge bash scripts/rollback.sh
#   judge 판정 모델. 배포 잠금을 쥐고 Deployment·별칭·DB 현행 판을 함께 되돌린다(scripts/judge_ci.py rollback)
#   web  바로 앞 교체 기록의 판으로 돌아가고, 새 파드와 도메인의 판을 확인한다. 하는 동안 roll_probe.sh 로 끊김을 잰다
# 웹이 이미 죽어 도메인이 닫혀 있어도 되돌리기는 한다. 그때는 끊김을 재지 않는다.
# 끝 코드: 0 되돌렸고 끊김 0 · 1 되돌리지 못했거나 도메인이 안 열리거나 끊긴 요청이 있음 · 2 ROLLBACK 값이 틀림
set -euo pipefail
cd "$(dirname "$0")/.."
. scripts/kube_lib.sh

start_revision=""
moving=false
asked="${CI_JOB_STARTED_AT:-$(stamp)}" # 누른 때는 알 수 없고, 작업이 시작된 때까지만 안다
answered=""
from=""
to=""

finish() {
  local code=$?
  trap - EXIT
  trap '' TERM INT
  set +e
  # 살리는 것이 먼저다. 잰 값을 올리는 일은 웹이 답하지 않으면 다시 부르며 기다린다
  if $moving && [ "$code" -ne 0 ]; then
    # 앞 판의 파드가 뜨지 않는다. 지금까지 응답하던 판을 그대로 쓴다
    echo "앞 판이 뜨지 않아 처음 상태로 돌아감"
    k rollout undo "deploy/$APP" --to-revision="$start_revision" && wait_rollout || echo "처음 상태로도 못 돌아감. 사람이 봐야 함" >&2
  fi
  end_probe # 처음 상태로 돌아가는 동안도 잰다
  if [ -n "$to" ]; then tell_roll rollback "$from" "$to" "$([ -n "$answered" ] && echo rolled_back || echo failed)" "$asked" "$answered"; fi
  close_kube
  exit "$code"
}

rollback_web() {
  mkdir -p "$OUT"
  deploy_exists || stop "Deployment $APP 이 없음"
  local start_image target
  start_image="$(image_now)"
  start_revision="$(revision_now)"
  if web_open; then
    start_probe
  else
    echo "도메인이 이미 닫혀 있어 끊김은 재지 않음"
  fi

  k rollout undo "deploy/$APP"
  moving=true
  target="$(image_now)"
  [ "$target" != "$start_image" ] || stop "앞 판이 없음(이미지가 그대로 $start_image)"
  echo "$start_image → $target"
  from="${start_image##*:}"
  to="${target##*:}"
  wait_rollout
  check_front "${target##*:}"
  moving=false # 여기부터는 앞 판이 떠 있으므로 다시 바꾸지 않는다

  wait_web_version "${target##*:}" "$WAIT" || stop "되돌렸지만 도메인에서 확인하지 못함(중계 확인: relay-cli status)"
  answered="$(stamp)"
  if [ -n "$PROBE" ]; then
    sleep "$SETTLE"
    end_probe || stop "되돌렸지만 그동안 끊긴 요청이 있음($OUT/probe.json)"
  fi
  echo "되돌리기 끝: 판 ${target##*:}"
}

case "${ROLLBACK:-}" in
  web) ;;
  judge) exec python3 scripts/judge_ci.py rollback ;;
  *) echo "ROLLBACK 은 web 이나 judge 여야 함" >&2; exit 2 ;;
esac
trap finish EXIT
trap 'exit 143' TERM INT
open_kube
rollback_web
