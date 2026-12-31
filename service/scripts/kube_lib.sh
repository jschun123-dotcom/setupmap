# shellcheck shell=bash
# web_deploy.sh 와 rollback.sh 가 함께 쓰는 함수. 혼자 돌리지 않고 source 로만 부른다.
NS=my-namespace
APP=fogmap-web
DOOR=fogmap-door # 통로가 묶이는 파드. 웹의 판을 바꿔도 그대로다(결정 083)
BASE="${FOGMAP_BASE_URL:-https://setupmap.example.com}"
OUT="${DEPLOY_OUT:-web-deploy}"       # 결과를 남길 폴더
SETTLE="${FOGMAP_SETTLE_SECONDS:-10}" # 판이 바뀐 뒤에도 재는 시간. 옛 파드가 내려가는 때의 끊김을 본다
WAIT="${FOGMAP_WAIT_SECONDS:-60}"       # 도메인에 바란 판이 보일 때까지 기다리는 시간
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KUBE_TMP=""
PROBE=""

stop() { echo "멈춤: $*" >&2; exit 1; }
k() { kubectl -n "$NS" "$@"; }

# CI 에서는 변수에 든 자격을 이 작업만 읽는 임시 파일로 푼다. 서버 로그인 셸에서는 그 계정의 설정을 그대로 쓴다.
# 값도, 푸는 도구의 오류 글도 찍지 않는다
open_kube() {
  if [ -z "${KUBECONFIG_MY_NAMESPACE:-}" ]; then
    [ -z "${CI:-}" ] || stop "KUBECONFIG_MY_NAMESPACE 가 없음(보호된 변수면 보호된 브랜치에서만 보임)"
    return 0
  fi
  KUBE_TMP="$(umask 077 && mktemp)"
  printf '%s' "$KUBECONFIG_MY_NAMESPACE" | base64 -d >"$KUBE_TMP" 2>/dev/null || stop "KUBECONFIG_MY_NAMESPACE 를 base64 로 풀지 못함"
  unset KUBECONFIG_MY_NAMESPACE
  export KUBECONFIG="$KUBE_TMP"
}
close_kube() { [ -z "$KUBE_TMP" ] || rm -f "$KUBE_TMP"; }

deploy_exists() { [ -n "$(k get deploy "$APP" --ignore-not-found -o name)" ]; }
image_now() { k get deploy "$APP" -o 'jsonpath={.spec.template.spec.containers[?(@.name=="front")].image}'; }
revision_now() { k get deploy "$APP" -o 'jsonpath={.metadata.annotations.deployment\.kubernetes\.io/revision}'; }
wait_rollout() { k rollout status "deploy/$APP" --timeout=120s; }

fetch() { # 주소 → "상태코드 판". 판을 모르면 -, 닿지 않으면 000
  python3 -I - "$1" <<'PY'
import json
import sys
import urllib.error
import urllib.request

code, version = 0, "-"
try:
    # 도메인 앞의 Cloudflare 가 파이썬 기본 이름(Python-urllib)을 403 으로 막는다. 우리 이름을 밝힌다
    req = urllib.request.Request(sys.argv[1], headers={"User-Agent": "fogmap-deploy"})
    with urllib.request.urlopen(req, timeout=10) as r:
        code, body = r.status, r.read()
    version = "".join(str(json.loads(body)["version"]).split()) or "-"
except urllib.error.HTTPError as e:
    code = e.code
except (OSError, ValueError, KeyError, TypeError):
    pass
print(f"{code:03d} {version}")
PY
}

through_door() { # 도메인의 요청이 문을 지나 200 으로 오는가
  python3 -I - "$BASE/health" <<'PY'
import sys
import urllib.request

try:
    req = urllib.request.Request(sys.argv[1], headers={"User-Agent": "fogmap-deploy"})
    with urllib.request.urlopen(req, timeout=10) as r:
        sys.exit(0 if r.status == 200 and r.headers.get("X-Fogmap-Door") else 1)
except (OSError, ValueError):
    sys.exit(1)
PY
}

web_open() { # 도메인의 화면과 API 가 모두 200 인가
  local page api
  page="$(fetch "$BASE/")" && api="$(fetch "$BASE/api/v1/health")" || return 1
  [ "${page%% *}" = 200 ] && [ "${api%% *}" = 200 ]
}

wait_web_version() { # 판 초
  local seen="" end=$((SECONDS + $2))
  while :; do
    seen="$(fetch "$BASE/health")" || return 1
    if [ "$seen" = "200 $1" ]; then echo "도메인 /health 판 $1"; return 0; fi
    [ "$SECONDS" -lt "$end" ] || break
    sleep 1
  done
  echo "도메인 /health 가 '$seen', 바란 것은 '200 $1'" >&2
  return 1
}

pod_of() { # 판 → 그 판의 파드. 꺼지는 중인 것은 뺀다. 되돌린 직후에는 방금 물러난 파드가 가장 새것이라 시각으로 고르면 안 된다
  local rows name ending image found=""
  rows="$(k get pods -l "app=$APP" --sort-by=.metadata.creationTimestamp -o 'jsonpath={range .items[*]}{.metadata.name}{"|"}{.metadata.deletionTimestamp}{"|"}{.spec.containers[?(@.name=="front")].image}{"\n"}{end}')" || return 1
  while IFS='|' read -r name ending image; do
    if [ -z "$ending" ] && [ "${image##*:}" = "$1" ]; then found="$name"; fi
  done <<<"$rows"
  [ -n "$found" ] || { echo "판 $1 의 파드가 없음" >&2; return 1; }
  echo "$found"
}
check_front() { # 판 [커밋]. 그 판 파드의 front 안에서 /health 를 부른다. 도메인이 닫혀 있어도 된다
  local pod body seen
  pod="$(pod_of "$1")" || return 1
  body="$(k exec "$pod" -c front -- wget -q -T 10 -O - http://127.0.0.1:8080/health)" || return 1
  seen="$(sed -n 's/.*"version" *: *"\([^"]*\)".*/\1/p' <<<"$body")"
  [ "$seen" = "$1" ] || { echo "front 안 /health 판이 '$seen', 바란 것은 $1" >&2; return 1; }
  if [ -n "${2:-}" ]; then
    seen="$(sed -n 's/.*"commit" *: *"\([^"]*\)".*/\1/p' <<<"$body")"
    [ "$seen" = "$2" ] || { echo "판 $1 은 다른 커밋($seen)으로 지은 이미지임. 바란 것은 $2" >&2; return 1; }
  fi
  echo "front 안 /health 판 $1"
}

check_no_token() { # 판. 사용자 요청을 받는 두 컨테이너에 서비스 계정 토큰이 없는가(결정 056)
  local pod box seen
  pod="$(pod_of "$1")" || return 1
  for box in front api; do
    # 못 들어간 것과 토큰이 없는 것을 섞지 않게 말로 받는다
    seen="$(k exec "$pod" -c "$box" -- sh -c 'if [ -e /var/run/secrets/kubernetes.io/serviceaccount ]; then echo yes; else echo no; fi')" || return 1
    [ "$seen" = no ] || { echo "$box 컨테이너에 서비스 계정 토큰이 보임" >&2; return 1; }
  done
  echo "front·api 에 토큰 없음"
}

relaying() { grep -Eq '모드 *: *k8s' <<<"$(relay-cli status)"; }
route_on() { # 도메인을 파드로 잇는다
  local said end
  if said="$(relay-cli k8s 2>&1)"; then echo "$said"; return 0; fi
  echo "$said"
  # 학교 도구가 pm2 7.1.0 에 없는 --min-uptime 을 써서 여기서 멈춘다(결정 057). 같은 중계를 같은 이름으로 그 옵션만 빼고 켠다.
  # 통로 대상이 없거나 남이 포트를 쓰는 실패는 그대로 실패다
  grep -q '중계 기동 실패' <<<"$said" || return 1
  echo "학교 도구 대신 같은 중계를 바로 켬"
  RELAY_PORT=18080 TUNNEL_PORT=38080 pm2 start /path/to/shared/bin/relay.mjs --name my-k8s-relay \
    --update-env --max-restarts 20 --exp-backoff-restart-delay 200 >/dev/null || return 1
  end=$((SECONDS + 10))
  until relaying; do [ "$SECONDS" -lt "$end" ] || return 1; sleep 1; done
  pm2 save >/dev/null || echo "pm2 목록을 저장하지 못함: 서버가 다시 켜지면 중계도 다시 켜야 함" >&2
}

start_probe() {
  local end=$((SECONDS + 30))
  rm -f "$OUT/probe.json"
  bash "$HERE/roll_probe.sh" "$BASE" "$OUT/probe.json" &
  PROBE=$!
  # 재기 시작할 때 결과 파일을 빈 채로 만든다. 바쁜 서버에서 늦게 뜨는 것까지 기다린다
  until [ -e "$OUT/probe.json" ]; do
    [ "$SECONDS" -lt "$end" ] && kill -0 "$PROBE" 2>/dev/null || stop "끊김을 재는 도구가 뜨지 않음"
    sleep 0.2
  done
  sleep 1 # 바꾸기 전의 판도 재어 둔다
}
stamp() { date -u +%Y-%m-%dT%H:%M:%SZ; }
tell_roll() { # 종류 앞판 뒤판 결과 [되돌리기 시작한 때 앞 판이 답한 때]. 잰 값을 웹에 올린다. 못 올려도 부른 쪽의 끝은 바뀌지 않는다
  [ -s "$OUT/probe.json" ] || return 0 # 재지 않은 교체
  if [ -n "${6:-}" ]; then
    python3 "$HERE/pipeline_api.py" roll "$OUT/probe.json" "$1" "$2" "$3" "$4" "$5" "$6"
  else
    python3 "$HERE/pipeline_api.py" roll "$OUT/probe.json" "$1" "$2" "$3" "$4"
  fi || echo "교체의 기록만 빠짐. 배포의 결과는 그대로" >&2
}
end_probe() { # 실패가 하나라도 있었으면 1
  local pid="$PROBE"
  PROBE=""
  [ -n "$pid" ] || return 0
  kill -TERM "$pid" 2>/dev/null
  wait "$pid"
}
