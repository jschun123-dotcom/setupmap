#!/usr/bin/env bash
# 같은 구성(범용 + 우주 + 프로젝트 부품 하나)을 빈 파이썬에서 깔 때와 범용 이미지에서 시작할 때의 시간을 잰다 (결정 066).
# 서버에서: bash scripts/time_layers.sh [번수(기본 2)] [프로젝트 부품(기본 sgp4==2.25)]
# 컨테이너는 이 스크립트가 만든 것만 쓰고 바로 지운다. 캐시 없이 받으므로 인터넷 빠르기에 따라 달라져 번갈아 잰다. 결과는 한 줄씩과 가운데값
set -euo pipefail
cd "$(dirname "$0")/.."
TIMES="${1:-2}" PART="${2:-sgp4==2.25}"
LAYERS="$PWD/backend/src/fogmap_web/layers"
VERSION="$(tr -d '[:space:]' < deploy/base/VERSION)"
BASE="my-namespace/fogmap-base:$VERSION" BLANK="python:3.12-slim"
for image in "$BASE" "$BLANK"; do
  docker image inspect "$image" >/dev/null 2>&1 || { echo "$image 가 이 서버에 없음. 먼저 짓거나 받아야 함" >&2; exit 1; }
done
now() { python3 -c 'import time; print(time.time())'; }
# 띄우고, 깔고, 다 불러오기까지. 체험 파드와 같은 사용자와 읽기 전용 바탕
once() { # 이미지 층...
  local image="$1" start end; shift
  start="$(now)"
  docker run --rm --user 1000 --read-only --tmpfs /tmp --tmpfs /work:uid=1000,mode=0755 --cap-drop ALL \
    -e HOME=/work -e PYTHONUSERBASE=/work/python -v "$LAYERS:/layers:ro" "$image" python -c '
import json, runpy, subprocess, sys
tool = runpy.run_path("/layers/install.py")
part, *layers = sys.argv[1:]
name, version = part.split("==")
for path in layers:
    assert tool["install"](json.load(open(path, encoding="utf-8")), user=True) == 0
assert tool["install"]({"layer": "project", "locked": [{"name": name, "version": version}]}, user=True) == 0
subprocess.run([sys.executable, "-c", "import numpy, pandas, scipy, matplotlib, fastapi, astropy, corner, emcee, " + name], check=True)
' "$PART" "$@" >&2
  end="$(now)"
  python3 -c "print(f'{$end - $start:.1f}')"
}
blank=() base=()
for n in $(seq "$TIMES"); do
  blank+=("$(once "$BLANK" /layers/general.json /layers/domains/space.json)"); echo "$n번째 빈 파이썬에서: ${blank[-1]}초"
  base+=("$(once "$BASE" /layers/domains/space.json)"); echo "$n번째 범용에서: ${base[-1]}초"
done
python3 - "${blank[*]}" "${base[*]}" "$BASE" "$(uname -m)" <<'PY'
import statistics, sys
a, b = ([float(x) for x in s.split()] for s in sys.argv[1:3])
print(f"가운데값: 빈 파이썬 {statistics.median(a):.1f}초, 범용 {statistics.median(b):.1f}초 ({len(a)}번씩, {sys.argv[3]}, {sys.argv[4]})")
PY
