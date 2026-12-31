#!/usr/bin/env bash
# 찾는 곳의 열쇠를 방의 Secret fogmap-source-keys 에 넣는다 (결정 077, Q55·Q57). 사람이 자기 터미널에서 돌린다.
#
# 사용: bash scripts/put-source-keys.sh
#   하나씩 묻고, 붙여 넣은 값은 화면에 보이지 않는다. 그냥 Enter 를 치면 그 열쇠는 건너뛰고 있던 값은 그대로 둔다.
#   값은 명령 인자, 셸 기록, 파일, 화면에 남지 않는다. 다른 Secret 은 건드리지 않는다. 끝에 열쇠마다 있음·없음만 보인다.
#   떠 있는 파드는 다음 배포부터 새 값을 쓴다.
set +x
set -euo pipefail
ulimit -c 0
export NS=my-namespace SECRET=fogmap-source-keys

stop() { echo "멈춤: $*" >&2; exit 1; }
[ -t 0 ] || stop "터미널에서 직접 돌려야 함(값을 파일이나 파이프로 넘기지 않음)"
command -v kubectl >/dev/null || stop "kubectl 이 없음. 서버의 로그인 셸에서 돌림"
command -v python3 >/dev/null || stop "python3 이 없음"

got=""
ask() { # 물을 말 → got. 붙여 넣을 때 딸려 온 공백은 지운다
  got=""
  IFS= read -rsp "$1 (건너뛰려면 Enter): " got || true
  echo >&2
  got="${got//[$'\r\n\t ']/}"
  case "$got" in *[!A-Za-z0-9_.~+/=-]*) stop "열쇠에 없는 글자가 들어 있음. 아무것도 넣지 않음" ;; esac
  [ -z "$got" ] || [ "${#got}" -ge 8 ] || stop "너무 짧음(${#got}자). 아무것도 넣지 않음"
}

ask "GitHub 열쇠"
github="$got"
case "$github" in
  ""|github_pat_*) ;;
  *) stop "GitHub 의 fine-grained 열쇠(github_pat_ 로 시작)가 아님. 공개 저장소 읽기만 되는 것으로 만듦" ;;
esac
ask "OpenAlex 열쇠"
openalex="$got"
ask "유럽 특허청 Consumer Key"
epo_key="$got"
epo_secret=""
if [ -n "$epo_key" ]; then
  ask "유럽 특허청 Consumer Secret"
  epo_secret="$got"
  [ -n "$epo_secret" ] || stop "유럽 특허청은 Key 와 Secret 이 둘 다 있어야 함. 아무것도 넣지 않음"
fi
got=""
[ -n "$github$openalex$epo_key" ] || { echo "넣을 것이 없어 그대로 끝냄"; exit 0; }

# 값은 표준 입력으로만 넘긴다(printf 는 셸 안의 명령이라 프로세스 목록에 나오지 않음)
printf '%s\n' "$github" "$openalex" "$epo_key" "$epo_secret" | python3 -I -c '
import base64, json, os, subprocess, sys
names = ("FOGMAP_GITHUB_TOKEN", "FOGMAP_OPENALEX_KEY", "FOGMAP_EPO_KEY", "FOGMAP_EPO_SECRET")
values = {n: v for n, v in zip(names, sys.stdin.read().split("\n")) if v}
ns, secret = os.environ["NS"], os.environ["SECRET"]

def kube(*args, body=None):
    r = subprocess.run(["kubectl", "-n", ns, *args], input=body or "", capture_output=True, text=True)
    if r.returncode:
        said = r.stderr
        for v in values.values():
            said = said.replace(v, "…").replace(base64.b64encode(v.encode()).decode(), "…")
        sys.exit("멈춤: 넣지 못함. " + " ".join(said.split())[:200])
    return r.stdout

if not kube("get", "secret", secret, "--ignore-not-found", "-o", "name").strip():
    kube("create", "secret", "generic", secret)
kube("patch", "secret", secret, "--type=merge", "--patch-file", "/dev/stdin", body=json.dumps({"stringData": values}))
seen = kube("get", "secret", secret, "-o", "go-template={{range $k, $v := .data}}{{if $v}}{{$k}} {{end}}{{end}}").split()
for n in names:
    print(n + ": " + ("있음" if n in seen else "없음"))
if missing := [n for n in values if n not in seen]:
    sys.exit("멈춤: 넣었는데 보이지 않음 " + " ".join(missing))
'
echo "끝. 다음 배포부터 쓰임"
