#!/usr/bin/env bash
# 전체 검사 진입점: bash scripts/check.sh
# (.claude/kit.json의 project.check_command. 윈도에서는 Git Bash로 돌림. PowerShell 5.1의 && 문제를 피하려고 한 줄 스크립트로 둠)
#
# 준비(작업 폴더마다 한 번, 전역 설치 없음)
#   윈도:        python -m venv .venv && .venv/Scripts/python -m pip install -r requirements-dev.txt
#   리눅스·맥:   python3 -m venv .venv && .venv/bin/python -m pip install -r requirements-dev.txt
#
# 고르는 것
#   파이썬:    FOGMAP_PYTHON > .venv/Scripts/python.exe > .venv/bin/python > python3 > python 중 pytest가 있는 첫 것
#   비교 기준: CHECK_BASE > origin/main > main 중 있는 첫 것(공백 검사 git diff --check 기준...HEAD)
#   원자료:    FOGMAP_SF_DIR, 없으면 이 폴더의 incoming/sf-survey가 있을 때 그것. 없으면 원자료 대조 테스트는 건너뜀
#   달멍 기록: FOGMAP_DALMEONG_DIR(C1~C10.jsonl 열 개가 다 있어야 함, 빠지면 실패), 없으면 이 폴더의
#              incoming/runs/dalmeong에 열 개가 다 있을 때만 그것. 아니면 달멍 대조 테스트는 건너뜀
set -u
cd "$(dirname "$0")/.." || exit 2

py=""
for c in "${FOGMAP_PYTHON:-}" .venv/Scripts/python.exe .venv/bin/python python3 python; do
  [ -n "$c" ] || continue
  if command -v "$c" >/dev/null 2>&1 && "$c" -c "import pytest" >/dev/null 2>&1; then py="$c"; break; fi
done
if [ -z "$py" ]; then
  echo "검사 실패: pytest가 있는 파이썬을 못 찾음. 위 '준비'대로 .venv를 만드세요(scripts/check.sh 머리말)." >&2
  exit 2
fi

base=""
if [ -n "${CHECK_BASE:-}" ] && ! git rev-parse --verify -q "${CHECK_BASE}^{commit}" >/dev/null; then
  echo "검사 실패: CHECK_BASE=$CHECK_BASE 를 찾지 못함." >&2
  exit 2
fi
for b in "${CHECK_BASE:-}" origin/main main; do
  [ -n "$b" ] || continue
  if git rev-parse --verify -q "$b^{commit}" >/dev/null; then base="$b"; break; fi
done
if [ -z "$base" ]; then
  echo "검사 실패: 비교 기준 브랜치(origin/main, main)가 없음. git fetch origin 하거나 CHECK_BASE를 주세요." >&2
  exit 2
fi

if [ -z "${FOGMAP_SF_DIR:-}" ] && [ -d incoming/sf-survey ]; then
  export FOGMAP_SF_DIR="$PWD/incoming/sf-survey"
fi

# 달멍 칸별 기록 대조: 직접 준 폴더(FOGMAP_DALMEONG_DIR)는 C1~C10.jsonl 열 개가 모두 있어야 함(빠지면 실패).
# 직접 주지 않았으면 이 폴더의 incoming/runs/dalmeong에 열 개가 모두 있을 때만 켬(비었거나 일부만 있으면 건너뜀)
dal_missing() {
  local n out=""
  for n in 1 2 3 4 5 6 7 8 9 10; do [ -f "$1/C$n.jsonl" ] || out="$out C$n.jsonl"; done
  printf '%s' "$out"
}
if [ -n "${FOGMAP_DALMEONG_DIR:-}" ]; then
  miss=$(dal_missing "$FOGMAP_DALMEONG_DIR")
  if [ -n "$miss" ]; then
    echo "검사 실패: FOGMAP_DALMEONG_DIR=$FOGMAP_DALMEONG_DIR 에 달멍 기록이 빠짐:$miss" >&2
    exit 2
  fi
elif [ -d incoming/runs/dalmeong ] && [ -z "$(dal_missing incoming/runs/dalmeong)" ]; then
  export FOGMAP_DALMEONG_DIR="$PWD/incoming/runs/dalmeong"
fi

# 전체 검사는 판을 올릴 근거라, 견줄 옛 판의 커밋이 없으면 받고 못 받으면 실패한다(tests/test_same_words.py). pytest 만 바로 부르면 건너뜀
export FOGMAP_FULL_CHECK=1

echo "파이썬: $py ($("$py" --version 2>&1)) / 비교 기준: $base / 원자료: ${FOGMAP_SF_DIR:-없음(원자료 대조 건너뜀)} / 달멍 기록: ${FOGMAP_DALMEONG_DIR:-없음(달멍 대조 건너뜀)}"
git diff --check "$base"...HEAD || { echo "검사 실패: 공백 문제(git diff --check $base...HEAD)" >&2; exit 1; }
"$py" -m pytest -q -rs
