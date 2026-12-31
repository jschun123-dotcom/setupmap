"""사용자와 같은 길(공개 주소)로 30초마다 한 번 불러 살아 있는지 센다 (이슈 #662). 주소는 배포 설정의 FOGMAP_PUBLIC_URL 이고, 없으면 아무 데도 부르지 않는다.

웹이 통째로 죽으면 이 작업자도 함께 죽어 실패를 세지 못한다. 그래서 재지 못한 시간을 따로 센다(rolls.take_turn)."""
import time

import httpx

from .. import settings
from ..db import tx
from ..modules.m15_release import rolls

IDLE_SECONDS = 5
TIMEOUT = 10.0
SLOW = 1.0  # scripts/roll_probe.sh 와 같다
transport: httpx.BaseTransport | None = None  # 시험이 바꿔 끼우는 자리


def run_once() -> bool:
    """언제나 거짓. 하나를 했어도 바로 다시 부르지 않게 한다."""
    base = settings.load().public_url.rstrip("/")
    if not base:
        return False
    with tx() as db:
        turn = rolls.take_turn(db)
    if turn is None:
        return False
    began = time.monotonic()
    try:
        # 연결을 이어 쓰지 않는다. 옛 파드에 붙은 연결이 남으면 새로 온 사용자와 다른 길을 재게 된다
        with httpx.Client(transport=transport, timeout=TIMEOUT, follow_redirects=False) as client:
            ok = client.get(base + "/api/v1/health", headers={"User-Agent": "fogmap-uptime", "Cache-Control": "no-cache"}).status_code == 200
    except httpx.HTTPError:
        ok = False
    took = time.monotonic() - began
    with tx() as db:
        rolls.count(db, turn, ok, took > SLOW)
    return False
