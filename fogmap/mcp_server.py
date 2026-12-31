"""안개지도 조사 엔진을 부르는 MCP 서버(스트리머블 HTTP, 상태 없음, JSON 응답).

    python -m fogmap.mcp_server --port 8765 --jobs incoming/mcp_jobs [--host 127.0.0.1] [--public-url URL]

길
- POST /mcp          MCP JSON-RPC(initialize, ping, tools/list, tools/call). 알림만 오면 202
- GET  /mcp          405(서버가 먼저 보내는 SSE 흐름은 두지 않음)
- GET  /maps/<번호>?key=<열쇠>  끝난 조사의 안개지도 화면(fogmap.html). 열쇠는 작업마다 따로(job.json map_key),
  툴 응답의 지도 주소에만 붙어 나감. 열쇠가 없거나 틀리면 403(주소·번호만 알아서는 남의 목적·결과를 못 봄, 검토 1/2 지적 6)
- GET  /healthz      ok

툴 셋(이름에 kakao 없음, 응답은 TextContent 마크다운 한 덩이, RESPONSE_MAX자 이하)
- fogmap_start_research(purpose)  → 작업 번호·안개지도 주소만 바로(조사는 뒤에서)
- fogmap_research_status(job_id)  → 진행 상태·지금까지 센 흐름
- fogmap_research_result(job_id)  → 결과 요약(found.md, 센 숫자) + 안개지도 링크

새 의존성을 들이지 않으려고 MCP SDK 대신 표준 라이브러리로 쓴다(이슈 #186, 방향 문서 4절).
설정(환경 변수): FOGMAP_MCP_TOKEN(있으면 POST /mcp에 Authorization: Bearer 요구, 아니면 401),
FOGMAP_MCP_ALLOWED_ORIGINS(쉼표, 브라우저 Origin 허용 목록. Origin 머리가 있는데 목록에 없으면 403),
FOGMAP_MCP_MAX_RUNNING(동시에 도는 조사 수, 기본 1), FOGMAP_ENGINE_CMD·FOGMAP_ENGINE_TIMEOUT(fogmap.mcp_jobs 참고).
"""

import argparse
import hmac
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import alike, mcp_jobs, rpc
from .count import count_file, report
from .record import load
from .rpc import PROTOCOLS
from .rpc import error as _error

SERVER_NAME = "fogmap"
SERVER_VERSION = "0.1.0"
RESPONSE_MAX = 24_000          # PlayMCP: 툴 응답이 24,000자를 넘으면 오류
BODY_MAX = 1_000_000

TOOLS = [
    {
        "name": "fogmap_start_research",
        "title": "안개지도 조사 시작",
        "description": (
            "안개지도: 하려는 일의 목적 한 줄을 받아 그 분야의 방법론·도구·데이터·평가지표를 넓게 찾고, 어디까지 봤는지를 "
            "기록에서 센 숫자와 안개지도 화면, 출처 계보로 보여 주는 조사를 시작합니다. 조사는 서버 뒤에서 수십 분 걸리므로 "
            "이 툴은 작업 번호와 안개지도 주소만 바로 돌려줍니다. 진행은 fogmap_research_status, 결과는 "
            "fogmap_research_result에 작업 번호를 넣어 봅니다."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"purpose": {"type": "string", "description": "하려는 일의 목적 한 줄(500자 이하). 예: 집에 있는 재료로 저녁 요리를 골라 주는 앱을 만들고 싶어요",
                                       "minLength": 1, "maxLength": mcp_jobs.PURPOSE_MAX}},
            "required": ["purpose"],
            "additionalProperties": False,
        },
        "annotations": {"title": "안개지도 조사 시작", "readOnlyHint": False, "destructiveHint": False,
                        "idempotentHint": False, "openWorldHint": True},
    },
    {
        "name": "fogmap_research_status",
        "title": "안개지도 조사 진행 보기",
        "description": (
            "안개지도: fogmap_start_research가 돌려준 작업 번호로 조사가 어디까지 왔는지(돌고 있음·끝남·실패, 마지막 단계, "
            "지금까지 모은 후보·읽은 것·고른 것 수)를 봅니다. 조사 기록만 읽으므로 바로 답합니다."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"job_id": {"type": "string", "description": "작업 번호(fm-로 시작)", "pattern": mcp_jobs.JOB_ID_RE.pattern}},
            "required": ["job_id"],
            "additionalProperties": False,
        },
        "annotations": {"title": "안개지도 조사 진행 보기", "readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "fogmap_research_result",
        "title": "안개지도 조사 결과 요약",
        "description": (
            "안개지도: 끝난 조사의 결과 요약(자리별로 고른 것과 이유, 범위 안에서 본 수·다른 목록과 겹침·이름만 아는 곳 세 숫자)과 "
            "안개지도 화면 링크를 마크다운으로 돌려줍니다. 끝나지 않았으면 진행 상태를 알려 줍니다."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"job_id": {"type": "string", "description": "작업 번호(fm-로 시작)", "pattern": mcp_jobs.JOB_ID_RE.pattern}},
            "required": ["job_id"],
            "additionalProperties": False,
        },
        "annotations": {"title": "안개지도 조사 결과 요약", "readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
    },
]

STATE_NAMES = {"running": "돌고 있음", "done": "끝남", "failed": "실패"}


class App:
    def __init__(self, jobs_root, public_url, max_running=1):
        self.root = os.path.abspath(jobs_root)
        self.public_url = public_url.rstrip("/")
        self.max_running = max_running

    def map_url(self, job_id):
        job = mcp_jobs._read_json(os.path.join(self.root, job_id, "job.json")) or {}
        return f"{self.public_url}/maps/{job_id}?key={job.get('map_key', '')}"

    def map_file(self, job_id, key):
        """열쇠가 맞으면 (상태 코드 200, 화면 파일), 아니면 (403 또는 404, None)."""
        job = mcp_jobs._read_json(os.path.join(self.root, job_id, "job.json"))
        if job is None:
            return 404, None
        want = job.get("map_key")
        if not (isinstance(want, str) and want and isinstance(key, str) and hmac.compare_digest(key, want)):
            return 403, None
        f = os.path.join(self.root, job_id, "fogmap.html")
        return (200, f) if os.path.isfile(f) else (404, None)

    # ---- 툴 ----
    def tool_start(self, args):
        job_id = mcp_jobs.start(self.root, args.get("purpose"), self.max_running)
        return (f"## 안개지도 조사를 시작했습니다\n\n- 작업 번호: `{job_id}`\n- 안개지도: {self.map_url(job_id)} (조사가 끝나면 열림)\n"
                f"- 조사는 서버 뒤에서 보통 20분 안팎 걸립니다. `fogmap_research_status`로 진행을, "
                f"`fogmap_research_result`로 결과를 봅니다.")

    def tool_status(self, args):
        job_id = args.get("job_id")
        d = mcp_jobs.job_dir(self.root, job_id)
        st, done = mcp_jobs.state(d)
        job = mcp_jobs._read_json(os.path.join(d, "job.json")) or {}
        lines = [f"## 안개지도 조사 진행: {STATE_NAMES[st]}", "", f"- 작업 번호: `{job_id}`",
                 f"- 목적: {job.get('purpose', '')}", f"- 시작: {job.get('created_at', '')}"]
        if done:
            lines.append(f"- 끝남: {done.get('finished_at', '')}")
            if done.get("error"):
                lines.append(f"- 문제: {done['error']}")
        elif st == "failed":
            lines.append("- 문제: 실행기가 끝 표시 없이 멈춤(서버가 다시 켜졌거나 프로세스가 죽음)")
        p = mcp_jobs.progress(d)
        if p is None:
            lines.append("- 조사 기록: 아직 없음(엔진이 준비 중)")
        else:
            lines.append(f"- 기록한 사건: {p['events']:,}개, 마지막 단계 `{p['last_step']}` ({p['last_at']})")
            f = p["flow"]
            if f:
                lines.append(f"- 지금까지: 후보 {f['candidates']:,}, 되살림 {f['rescued']:,}, 읽음 {f['read']:,}, "
                             f"판정 {f['judged']:,}, 쓸모 {f['useful']:,}")
        if st == "done":
            lines.append(f"- 결과: `fogmap_research_result`로 보거나 안개지도 {self.map_url(job_id)}")
        return "\n".join(lines)

    def tool_result(self, args):
        job_id = args.get("job_id")
        d = mcp_jobs.job_dir(self.root, job_id)
        st, done = mcp_jobs.state(d)
        if st != "done":
            return self.tool_status(args) + "\n\n결과는 조사가 끝난 뒤에 볼 수 있습니다."
        job = mcp_jobs._read_json(os.path.join(d, "job.json")) or {}
        head = ["## 안개지도 조사 결과", "", f"- 작업 번호: `{job_id}`", f"- 목적: {job.get('purpose', '')}"]
        if done.get("map"):
            head.append(f"- 안개지도(전체 계보·버린 것까지): {self.map_url(job_id)}")
        try:     # 증명으로 내는 숫자라 기록 검사를 통과한 기록에서만 셈(검토 1/2 지적 3)
            counted, why = report(count_file(mcp_jobs.record_path(d))), None
        except Exception as e:
            counted, why = None, str(e)
        found = ""
        fpath = mcp_jobs.found_path(d)
        if os.path.isfile(fpath):
            with open(fpath, encoding="utf-8") as fh:
                found = fh.read()
        if counted is not None:
            events = [e for _, e, _ in load(mcp_jobs.record_path(d)) if e]
            parts = ["\n".join(head), "\n".join(alike.lines(events)).strip(), "### 기록에서 센 숫자\n\n```\n" + counted + "\n```"]
        else:
            parts = ["\n".join(head), f"### 기록에서 센 숫자\n\n숫자를 내지 않음: 조사 기록이 검사를 통과하지 못함({why}). "
                                      "아래 답은 기록으로 뒷받침되지 않습니다."]
        if found.strip():
            parts.append("### 찾은 것 (found.md)\n\n" + found.strip())
        return fit("\n\n".join(parts), self.map_url(job_id))

    def call_tool(self, name, args):
        fn = {"fogmap_start_research": self.tool_start, "fogmap_research_status": self.tool_status,
              "fogmap_research_result": self.tool_result}[name]
        try:
            return fit(fn(args), self.public_url), False
        except mcp_jobs.JobError as e:
            return str(e), True

    # ---- JSON-RPC ----
    def handle(self, msg):
        """요청 하나 → 응답 dict, 알림이면 None."""
        return rpc.handle(msg, TOOLS, self.call_tool, SERVER_NAME, SERVER_VERSION,
                          "안개지도 조사: fogmap_start_research로 시작해 작업 번호를 받고, "
                          "fogmap_research_status로 진행을, fogmap_research_result로 결과를 봅니다.")


def fit(text, map_url, limit=RESPONSE_MAX - 1_000):
    """응답을 limit자 이하로. 넘치면 뒤를 자르고 안개지도 링크로 이어 보게 함."""
    if len(text) <= limit:
        return text
    tail = f"\n\n…(응답 길이 제한으로 여기까지. 전체는 안개지도 {map_url})"
    return text[: limit - len(tail)] + tail


MAP_RE = re.compile(r"^/maps/(fm-[0-9a-f]{24})/?$")


def make_handler(app, token=None, allowed_origins=()):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "fogmap-mcp"
        timeout = 30          # 쉬는 연결이 실을 오래 잡지 않게

        def log_message(self, fmt, *a):  # 요청 로그에 목적 글이 남지 않게 줄만 짧게
            sys.stderr.write(f"{self.command} {self.path.split('?')[0]} {a[1] if len(a) > 1 else ''}\n")

        def _send(self, code, body=b"", ctype="application/json", extra=None):
            self.send_response(code)
            if body:
                self.send_header("Content-Type", ctype + ("; charset=utf-8" if "charset" not in ctype else ""))
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

        def _origin_ok(self):
            origin = self.headers.get("Origin")
            return origin is None or origin in allowed_origins

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/healthz":
                return self._send(200, b"ok", "text/plain")
            if path == "/mcp":
                return self._send(405, extra={"Allow": "POST"})
            m = MAP_RE.match(path)
            if m:
                key = (parse_qs(urlsplit(self.path).query).get("key") or [None])[-1]
                code, f = app.map_file(m.group(1), key)
                if code == 403:
                    return self._send(403, "지도 열쇠가 없거나 맞지 않습니다. 툴 응답에 나온 주소를 그대로 여세요.".encode("utf-8"),
                                      "text/plain")
                if f:            # 화면 안 바깥 링크를 눌러도 열쇠 붙은 주소가 Referer로 나가지 않게
                    with open(f, "rb") as fh:
                        return self._send(200, fh.read(), "text/html", {"Referrer-Policy": "no-referrer"})
                return self._send(404, "아직 안개지도가 없습니다(조사가 끝나지 않았거나 없는 번호).".encode("utf-8"), "text/plain")
            return self._send(404)

        def do_DELETE(self):
            return self._send(405, extra={"Allow": "POST"})

        def do_POST(self):
            # 몸을 먼저 다 읽고 거절함. 읽지 않은 몸을 두고 답하면 윈도에서 연결이 끊겨(RST) 클라이언트가 답을 못 받음
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0 or n > BODY_MAX:
                self.close_connection = True
                return self._json(413, _error(None, -32600, "요청이 너무 큼"))
            body = self.rfile.read(n)
            if self.path.split("?")[0] != "/mcp":
                return self._send(404)
            if not self._origin_ok():
                return self._json(403, _error(None, -32000, "허용하지 않은 Origin"))
            if token and self.headers.get("Authorization") != f"Bearer {token}":
                return self._send(401, extra={"WWW-Authenticate": 'Bearer realm="fogmap"'})
            pv = self.headers.get("MCP-Protocol-Version")
            if pv and pv not in PROTOCOLS:
                return self._json(400, _error(None, -32600, f"지원하지 않는 MCP 판: {pv}"))
            try:
                msg = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                return self._json(400, _error(None, -32700, "JSON을 읽지 못함"))
            if isinstance(msg, list):
                out = [r for r in (app.handle(m) for m in msg) if r is not None] if msg else [_error(None, -32600, "빈 묶음")]
            else:
                out = app.handle(msg)
            if out is None or out == []:
                return self._send(202)
            return self._json(200, out)

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # 연결을 기다리게 하는 줄. 기본값 5면 서버가 바쁠 때 동시에 온 요청이 답 없이 끊김(macOS·윈도, 이슈 #480).
    # 동시에 도는 조사 수(max_running)와는 별개. 넘는 시작 요청은 여기서 끊지 않고 mcp_jobs.start가 거절 답을 줌
    request_queue_size = 128

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return            # 클라이언트가 쉬던 연결을 끊은 것(오류 아님)
        super().handle_error(request, client_address)


def serve(host, port, jobs, public_url=None, max_running=None):
    max_running = max_running or int(os.environ.get("FOGMAP_MCP_MAX_RUNNING", "1"))
    app = App(jobs, public_url or f"http://{host}:{port}", max_running)
    origins = tuple(o.strip() for o in os.environ.get("FOGMAP_MCP_ALLOWED_ORIGINS", "").split(",") if o.strip())
    handler = make_handler(app, os.environ.get("FOGMAP_MCP_TOKEN") or None, origins)
    return Server((host, port), handler)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.mcp_server", description="안개지도 조사 엔진 MCP 서버(스트리머블 HTTP)")
    ap.add_argument("--host", default="127.0.0.1", help="듣는 주소(기본 127.0.0.1, 파드 안에서는 0.0.0.0)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--jobs", default="incoming/mcp_jobs", help="작업 보관소 폴더(커밋하지 않는 곳)")
    ap.add_argument("--public-url", help="안개지도 링크 앞부분(기본 http://host:port). 공개 주소는 사람이 정함")
    a = ap.parse_args(argv)
    httpd = serve(a.host, a.port, a.jobs, a.public_url)
    print(f"안개지도 MCP 서버: http://{a.host}:{httpd.server_address[1]}/mcp (작업 보관소 {os.path.abspath(a.jobs)})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
