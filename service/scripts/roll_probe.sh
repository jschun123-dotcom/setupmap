#!/usr/bin/env bash
# 교체하는 동안 사용자 요청이 끊겼는지 잰다 (I-03, FR-097)
#
# 사용: bash scripts/roll_probe.sh 기준주소 결과파일 [초|-] [더 볼 GET 경로 ...]
#   초를 빼거나 - 를 주면 TERM·INT 신호를 받을 때까지 돈다.
#     bash scripts/roll_probe.sh https://주소 probe.json & pid=$!
#     (교체)
#     kill -TERM "$pid"; wait "$pid"
#
# 1초마다(서로 엇갈려) GET / · GET /health · GET /api/v1/health · POST /api/v1/health 를 부른다.
#   GET은 200, POST는 405가 정상이다. 공용 중계는 실패한 GET을 다시 보내 끊김을 가리지만 POST는 다시 보내지 않는다.
#   앞 요청이 늦어도 기다리지 않고 제때 새로 보낸다. 요청마다 새로 연결하고, 다시 보내거나 옮겨 간 주소를 따라가지 않는다.
# 끝 코드: 0 실패 없음 · 1 실패가 있거나 한 번도 못 부른 경로가 있음 · 2 잘못 부름(주소·초·결과 파일)
set -euo pipefail
command -v python3 >/dev/null || { echo "python3가 없음" >&2; exit 2; }
# exec: 신호가 셸이 아니라 재는 프로그램에 바로 닿게 한다
exec python3 - "$@" <<'PY'
import sys
sys.path[:] = [p for p in sys.path if p]  # 지금 폴더의 파일을 모듈로 읽지 않음
import datetime
import http.client
import json
import math
import os
import signal
import threading
import time
import urllib.parse

# 초. 주소마다 이 간격으로 부르되 서로 엇갈려, 주소가 넷이면 0.25초마다 하나씩 나간다.
# 넷을 0.3초마다 한꺼번에 부르니 도메인으로 들어오는 길이 밀려 판을 바꾸지 않아도 실패가 났다(12-22, 0.5초는 0건)
INTERVAL = float(os.environ.get("FOGMAP_PROBE_INTERVAL") or 1.0)
TIMEOUT = 10.0   # 이만큼 답이 없으면 연결 실패로 센다
SLOW = 1.0       # 이보다 오래 걸린 것은 적기만 한다


def bad_call(text):
    print(text, file=sys.stderr)
    sys.exit(2)


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")


def request(base, method, path):
    """(상태 코드, 본문). 연결·시간 초과·중간에 끊긴 본문은 예외로 나온다."""
    kind = http.client.HTTPSConnection if base.scheme == "https" else http.client.HTTPConnection
    conn = kind(base.hostname, base.port, timeout=TIMEOUT)
    try:
        conn.request(method, base.path.rstrip("/") + path, headers={"Connection": "close", "Cache-Control": "no-cache",
                                                                          "User-Agent": "fogmap-deploy"})
        res = conn.getresponse()
        return res.status, res.read()
    finally:
        conn.close()


def main(argv):
    if len(argv) < 2:
        bad_call("사용: roll_probe.sh 기준주소 결과파일 [초|-] [더 볼 GET 경로 ...]")
    try:
        base = urllib.parse.urlsplit(argv[0])
        base.port  # 잘못된 포트면 여기서 ValueError
    except ValueError:
        bad_call("기준 주소를 읽을 수 없음")
    if base.scheme not in ("http", "https") or not base.hostname or base.username or base.query or base.fragment:
        bad_call("기준 주소는 http(s)://주소 꼴이어야 함(계정·물음표 없이)")
    out, seconds, extra = argv[1], None, argv[3:]
    if len(argv) > 2 and argv[2] != "-":
        try:
            seconds = float(argv[2])
        except ValueError:
            seconds = -1
        if not (math.isfinite(seconds) and seconds >= 0):
            bad_call("초는 0 이상의 숫자나 - 여야 함")
    if any(not p.startswith("/") for p in extra):
        bad_call("더 볼 경로는 / 로 시작해야 함")

    targets = [("GET", "/", 200), ("GET", "/health", 200), ("GET", "/api/v1/health", 200),
               ("POST", "/api/v1/health", 405)]
    targets += [("GET", p, 200) for p in dict.fromkeys(extra) if ("GET", p, 200) not in targets]
    rows = [{"method": m, "path": p, "expected": e, "total": 0, "unexpected": 0, "connect_fail": 0,
             "over_1s": 0, "statuses": {}} for m, p, e in targets]
    versions = []  # (보낸 때, 판)
    lock = threading.Lock()

    try:
        open(out, "w").close()  # 못 쓰는 자리면 재기 전에 알리고, 옛 결과가 새 결과로 읽히지 않게 비운다
    except OSError:
        bad_call("결과 파일을 쓸 수 없음")

    def one(row):
        began, status, body = time.monotonic(), None, b""
        try:
            status, body = request(base, row["method"], row["path"])
        except (OSError, http.client.HTTPException):
            pass
        took = time.monotonic() - began
        version = None
        if row["path"] == "/health" and status == 200:
            try:
                version = json.loads(body).get("version")
            except (ValueError, AttributeError):
                pass
        with lock:
            row["total"] += 1
            row["over_1s"] += took > SLOW
            if status is None:
                row["connect_fail"] += 1
            else:
                row["statuses"][str(status)] = row["statuses"].get(str(status), 0) + 1
                row["unexpected"] += status != row["expected"]
            if version is not None:
                versions.append((began, str(version)))

    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())

    started_at, t0, tick, running = now(), time.monotonic(), 0, []
    while not stop.is_set() and (seconds is None or tick * INTERVAL < seconds):
        for row in rows:
            t = threading.Thread(target=one, args=(row,), daemon=True)
            t.start()
            running.append(t)
            stop.wait(INTERVAL / len(rows) * 0.95)
        running = [t for t in running if t.is_alive()]
        tick += 1
        stop.wait(max(0.0, t0 + tick * INTERVAL - time.monotonic()))
    for t in running:  # 보낸 요청은 끝까지 센다
        t.join()

    versions.sort()
    failed = sum(r["unexpected"] + r["connect_fail"] for r in rows)
    ok = failed == 0 and all(r["total"] for r in rows)
    result = {"base": argv[0], "started_at": started_at, "ended_at": now(), "interval_s": INTERVAL,
              "total": sum(r["total"] for r in rows), "failed": failed, "ok": ok,
              "version_before": versions[0][1] if versions else None,
              "version_after": versions[-1][1] if versions else None, "paths": rows}
    try:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
            f.write("\n")
    except OSError:
        bad_call("결과 파일을 쓸 수 없음")

    print(f"시작 {started_at} · 끝 {result['ended_at']}")
    for r in rows:
        print(f"{r['method']} {r['path']}: 전체 {r['total']} · 기대({r['expected']})와 다름 {r['unexpected']}"
              f" · 연결 실패 {r['connect_fail']} · 1초 넘음 {r['over_1s']}")
    print(f"판 {result['version_before']} → {result['version_after']}")
    print("실패 0" if ok else ("한 번도 못 부른 경로가 있음" if not failed else f"실패 {failed}건"))
    return 0 if ok else 1


sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.exit(main(sys.argv[1:]))
PY
