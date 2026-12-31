#!/usr/bin/env bash
# 전체 검사. 사용: bash scripts/check.sh            # SQLite (빠름, 기본)
#                  bash scripts/check.sh mariadb    # 수업 MariaDB (.env 의 FOGMAP_DB_* 로 접속)
#                  bash scripts/check.sh sqlite -k 이름   # 뒤 인자는 웹 쪽 pytest 에 그대로
# DB·백엔드·화면은 꼭 있어야 하고(없으면 실패), 배포·판정은 시험 파일이 생기면 돈다. 뒤 이슈는 시험 파일만 더하고 이 파일은 고치지 않는다.
# 하나가 실패해도 끝까지 돌고, 마지막에 실패한 묶음을 모아 보인다.
set -uo pipefail
cd "$(dirname "$0")/.."

backend="${1:-sqlite}"
case "$backend" in
  sqlite|mariadb) ;;
  *) echo "사용: bash scripts/check.sh [sqlite|mariadb] [pytest 인자...]" >&2; exit 2 ;;
esac
[ $# -gt 0 ] && shift

ran=0
picked=0 # 웹 쪽 pytest 가 실제로 돈 폴더 수
failed=""

# pytest 가 기본으로 찾는 두 이름 꼴
has_tests() { [ -d "$1" ] && [ -n "$(find "$1" \( -name 'test_*.py' -o -name '*_test.py' \) -print -quit)" ]; }

record() { # 이름 끝코드
  ran=$((ran + 1))
  [ "$2" -eq 0 ] || failed="$failed $1"
}

# 폴더마다 따로 돌린다. 이름이 같은 시험 파일·conftest 가 있어도 섞이지 않는다
for dir in tests/db tests/deploy backend/tests; do
  if ! has_tests "$dir"; then
    case "$dir" in
      tests/deploy) echo "== $dir: 시험 없음, 건너뜀" ;; # 아직 없는 묶음(I-04)
      *) echo "== $dir: 있어야 할 시험이 없음"; record "$dir" 1 ;;
    esac
    continue
  fi
  echo "== $dir"
  code=0
  FOGMAP_TEST_BACKEND="$backend" uv run --frozen pytest "$dir" -q -rA "$@" || code=$?
  # 5 = 고른 시험이 이 폴더에 없음. 고르는 인자를 준 때만 넘어간다
  if [ "$code" -eq 5 ] && [ $# -gt 0 ]; then continue; fi
  picked=$((picked + 1))
  record "$dir" "$code"
done
# 이름을 잘못 적어 아무것도 안 고른 것이 통과로 보이지 않게
if [ $# -gt 0 ] && [ "$picked" -eq 0 ]; then echo "고른 시험이 하나도 없음: $*"; record "고른-시험-없음" 1; fi

# 판정 모델은 학습·서빙 의존성을 따로 쓴다. --isolated 가 없으면 웹의 .venv 가 섞여 들어온다
if has_tests tests/judge; then
  echo "== tests/judge"
  code=0
  uv run --isolated --no-project --python 3.12 \
    --with-requirements judge/requirements-train.txt --with-requirements judge/requirements-serve.txt \
    --with pytest --with httpx python -m pytest tests/judge -q || code=$?
  record tests/judge "$code"
else
  echo "== tests/judge: 시험 없음, 건너뜀"
fi

if [ -f frontend/package.json ]; then
  echo "== frontend"
  code=0
  (
    cd frontend || exit 1
    # 잠금 파일이 설치한 것보다 새것이면 다시 설치
    if [ ! node_modules/.package-lock.json -nt package-lock.json ]; then npm ci --no-audit --no-fund || exit 1; fi
    npm run --silent check
  ) || code=$?
  record frontend "$code"
else
  echo "== frontend: 있어야 할 시험이 없음"; record frontend 1
fi

echo
if [ "$ran" -eq 0 ]; then echo "돌린 시험이 없음"; exit 5; fi
if [ -n "$failed" ]; then echo "실패:$failed"; exit 1; fi
echo "통과: 묶음 ${ran}개"
