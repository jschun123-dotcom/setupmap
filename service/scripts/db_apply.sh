#!/usr/bin/env bash
# DB 적용(몇 번 돌려도 같음). 접속값은 환경 변수로만 받고 .env 는 읽지 않는다.
# 사용: bash scripts/db_apply.sh mariadb          # FOGMAP_DB_HOST·PORT·USER·PASSWORD·NAME
#       bash scripts/db_apply.sh sqlite <파일>
#       FOGMAP_SEED_DEMO=1 을 앞에 붙이면 시연 자료도 넣는다
set -euo pipefail
APPLY="$(cd "$(dirname "$0")/.." && pwd)/db/apply.py"
if command -v uv >/dev/null 2>&1; then
  exec uv run --frozen --project "$(dirname "$APPLY")/.." python "$APPLY" "$@"
fi
exec python3 "$APPLY" "$@"   # 파드: uv 없이 이미지의 파이썬
