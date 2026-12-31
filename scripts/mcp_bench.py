"""안개지도 MCP 서버의 툴마다 응답 시간(평균·p50·p99·최대)을 잰다(이슈 #186, PlayMCP 기준 평균 100ms·p99 3,000ms).

    python scripts/mcp_bench.py http://127.0.0.1:8765/mcp --job fm-… [--n 200] [--start-n 50]

- 진행 보기·결과 요약: --job 작업 번호로 같은 호출을 n번
- 조사 시작: --start-n번(0이면 건너뜀). 부를 때마다 조사가 하나 뜨므로 가짜 엔진과
  FOGMAP_MCP_MAX_RUNNING을 크게 준 서버에서만 잰다
- 클라이언트 쪽 연결 시간까지 들어간 값(호출 하나 = HTTP 요청 하나, 연결은 다시 씀)
"""

import argparse
import http.client
import json
import statistics
import time
import urllib.parse


def p(values, q):
    s = sorted(values)
    return s[min(len(s) - 1, max(0, round(q / 100 * len(s)) - 1))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--job", required=True)
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--start-n", type=int, default=0)
    a = ap.parse_args()
    u = urllib.parse.urlsplit(a.url)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=30)
    seq = 0

    def call(name, args):
        nonlocal seq
        seq += 1
        body = json.dumps({"jsonrpc": "2.0", "id": seq, "method": "tools/call", "params": {"name": name, "arguments": args}})
        t = time.perf_counter()
        conn.request("POST", u.path, body, {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        r = conn.getresponse()
        data = json.loads(r.read())
        ms = (time.perf_counter() - t) * 1000
        res = data["result"]
        return ms, res["isError"], len(res["content"][0]["text"])

    plan = [("fogmap_research_status", {"job_id": a.job}, a.n), ("fogmap_research_result", {"job_id": a.job}, a.n)]
    if a.start_n:
        plan.insert(0, ("fogmap_start_research", {"purpose": "응답 시간 재기"}, a.start_n))
    print("| 툴 | 횟수 | 평균 ms | p50 ms | p99 ms | 최대 ms | 오류 | 응답 글자(최대) |")
    print("|---|---|---|---|---|---|---|---|")
    for name, args, n in plan:
        call(name, args)          # 데우기(첫 호출은 세지 않음)
        rows = [call(name, args) for _ in range(n)]
        ms = [r[0] for r in rows]
        print(f"| {name} | {n} | {statistics.mean(ms):.1f} | {p(ms, 50):.1f} | {p(ms, 99):.1f} | {max(ms):.1f} | "
              f"{sum(r[1] for r in rows)} | {max(r[2] for r in rows):,} |")


if __name__ == "__main__":
    main()
