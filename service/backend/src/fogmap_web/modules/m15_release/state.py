"""서비스 상태 화면이 읽는 지금 모습 (M15, 이슈 #674).

api 에는 쿠버네티스의 토큰이 없다(결정 056). 화면이 열리면 api 가 '보는 중'이라고 적고(watch), worker 가 그것을 보고 읽어 남긴다(due, put)."""
import json
import socket
from datetime import timedelta

from ...db import Db, now
from ...db.connection import utc
from ...integrations import cgroup
from .metrics import Timing

WATCH_S = 30   # 마지막으로 화면이 물은 뒤 이만큼 지나면 읽기를 멈춘다
FRESH_S = 10   # 이보다 자주 읽지 않는다
OLD_S = 40     # 읽은 지 이만큼 지났으면 지금 모습이 아니다
USE_S = 60     # 이만큼 지난 자원 값은 버린다


def watch(db: Db) -> None:
    # 처음 여는 두 요청이 나란히 오면 둘 다 줄이 없다고 본다. 부딪히면 때만 고친다
    clash = "ON DUPLICATE KEY UPDATE" if db.kind == "mariadb" else "ON CONFLICT (row_no) DO UPDATE SET"
    db.run(f"INSERT INTO service_state (row_no, watched_at) VALUES (1, %s) {clash} watched_at = %s", *(now(),) * 2)


def due(db: Db) -> bool:
    """지금 읽을 차례인가. 교체하는 동안 두 작업자가 함께 있어도 하나만 읽는다."""
    at, row = now(), db.one("SELECT watched_at, tried_at FROM service_state WHERE row_no = 1")
    if row is None or (at - utc(row["watched_at"])).total_seconds() > WATCH_S:
        return False
    if row["tried_at"] is not None and (at - utc(row["tried_at"])).total_seconds() < FRESH_S:
        return False
    same = "tried_at IS NULL" if row["tried_at"] is None else "tried_at = %s"
    return db.run(f"UPDATE service_state SET tried_at = %s WHERE row_no = 1 AND {same}", at, *([] if row["tried_at"] is None else [row["tried_at"]])) == 1


def put(db: Db, body: dict | None, why_not: str | None = None) -> None:
    """읽은 것을 남긴다. 읽지 못했으면 까닭만 적고 앞에 읽은 것과 그 때는 그대로 둔다."""
    if body is None:
        db.run("UPDATE service_state SET why_not = %s WHERE row_no = 1", (why_not or "까닭 모름")[:300])
    else:
        db.run("UPDATE service_state SET body = %s, read_at = %s, why_not = NULL WHERE row_no = 1", json.dumps(body, ensure_ascii=False), now())


def measure(db: Db, box: str, use: dict | None = None) -> None:
    """이 컨테이너의 CPU 와 메모리. 잰 것이 하나도 없으면 적지 않는다."""
    use = cgroup.usage() if use is None else use
    db.run("DELETE FROM container_use WHERE measured_at < %s", now() - timedelta(seconds=USE_S))
    if use["cpu_milli"] is None and use["mem_mib"] is None:
        return
    names = ("measured_at", *use)
    clash = "ON DUPLICATE KEY UPDATE" if db.kind == "mariadb" else "ON CONFLICT (pod_name, box_name) DO UPDATE SET"  # 두 사람이 함께 보면 같은 줄을 동시에 적는다
    db.run(f"INSERT INTO container_use (pod_name, box_name, {', '.join(names)}) VALUES (%s, %s{', %s' * len(names)}) {clash} {', '.join(f'{n} = %s' for n in names)}",
           socket.gethostname()[:100], box, *(now(), *use.values()) * 2)


def look(db: Db) -> dict:
    row = db.one("SELECT read_at, why_not, body FROM service_state WHERE row_no = 1") or {"read_at": None, "why_not": None, "body": None}
    body = json.loads(row["body"]) if row["body"] else {"pods": [], "deployments": [], "events": []}
    return {**body, "read_at": row["read_at"], "why_not": row["why_not"], "is_old": row["read_at"] is None or (now() - utc(row["read_at"])).total_seconds() > OLD_S,
            "uses": db.all("SELECT pod_name, box_name, measured_at, cpu_milli, cpu_limit, mem_mib, mem_limit FROM container_use WHERE measured_at >= %s ORDER BY pod_name, box_name", now() - timedelta(seconds=USE_S)),
            "requests": {"since": Timing.started_at, "entries": Timing.summary()}}
