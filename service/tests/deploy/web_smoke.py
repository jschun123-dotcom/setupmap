"""web-smoke 작업이 지은 이미지 안에서 돌리는 확인. pytest 시험이 아니다(이름이 test_ 로 시작하지 않음).

사용(표준 라이브러리만 씀):
    python web_smoke.py check 판 커밋     front(8080)와 api(8000)가 함께 뜬 곳에서
    python web_smoke.py serve            api 자리(8000)에 1초마다 한 조각씩 보내는 가짜 백엔드
    python web_smoke.py stream           그 가짜 백엔드 앞의 front 에서 조각이 1초 간격으로 오는지
"""
import hashlib
import http.client
import http.server
import json
import sys
import time

FRONT = 8080
PIECES = 4
LIMIT = 1024 * 1024


def ask(method, path, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", FRONT, timeout=20)
    try:
        try:
            conn.request(method, path, body=body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # 큰 요청은 다 보내기 전에 거절 응답이 올 수 있다
        r = conn.getresponse()
        return r.status, r.getheader("Content-Type", ""), r.read()
    finally:
        conn.close()


def wait_up(path="/api/health", seconds=30):
    end = time.monotonic() + seconds
    while True:
        try:
            if ask("GET", path)[0] == 200:
                return
        except OSError:
            pass
        if time.monotonic() > end:
            sys.exit(f"실패: {seconds}초 안에 {path} 가 200이 되지 않음")
        time.sleep(0.5)


def expect(name, got, want):
    print(f"{'통과' if got == want else '실패'}: {name} — {got}" + ("" if got == want else f", 바란 것 {want}"))
    return got == want


def check(version, commit):
    wait_up()
    ok = []
    for path in ("/health", "/api/health", "/api/v1/health"):
        status, _, body = ask("GET", path)
        want = {"status": "ok", "version": version, "commit": commit}
        got = json.loads(body) if status == 200 else {}
        if path == "/api/v1/health":  # DB 를 쓰는 판은 DB·엔진·판정 모델 상태까지 함께 답한다
            want["db"] = "ok"
            got = {k: got.get(k) for k in want}
        ok.append(expect(f"GET {path}", (status, got), (200, want)))
    ok.append(expect("POST /api/v1/health", ask("POST", "/api/v1/health")[0], 405))

    status, kind, home = ask("GET", "/")
    ok.append(expect("GET /", (status, kind.split(";")[0], b'id="root"' in home), (200, "text/html", True)))
    ok.append(expect("없는 화면 주소는 첫 화면", ask("GET", "/cases/1/shelf")[::2], (200, home)))
    status, _, body = ask("GET", "/api/v1/none")
    ok.append(expect("없는 API 주소는 백엔드의 404", (status, b'"not_found"' in body), (404, True)))
    ok.append(expect("없는 조각 파일은 404", ask("GET", "/assets/none.js")[0], 404))

    status, kind, body = ask("GET", "/install/install.json")
    info = json.loads(body) if status == 200 and kind.startswith("application/json") else {}
    for what in ("wheel", "skill"):
        file = info.get(what, {})
        status, _, body = ask("GET", f"/install/{file.get('path')}")
        ok.append(expect(f"설치 파일 {what}: 로그인 없이 받아지고 적힌 sha256 과 같음", (status, hashlib.sha256(body).hexdigest()), (200, file.get("sha256"))))
    for file, name in (("setupmap.json", "setupmap"), ("marketplace.json", "fogmap")):      # 지금의 이름, 옛 이름
        status, kind, body = ask("GET", f"/install/{file}")
        listed = json.loads(body) if status == 200 and kind.startswith("application/json") else {"plugins": [{}]}
        source = listed["plugins"][0].get("source", {})
        ok.append(expect(f"설치 목록 {file} 의 이름", (listed.get("name"), listed["plugins"][0].get("name")), (name, name)))
        ok.append(expect(f"설치 목록 {file} 이 지금의 묶음을 가리킴", (source.get("sha256"), str(source.get("url")).split("/install/")[-1]), (info.get("skill", {}).get("sha256"), info.get("skill", {}).get("path"))))
    ok.append(expect("없는 설치 파일은 404", ask("GET", "/install/000000000000/none.whl")[0], 404))

    # 백엔드가 본문을 안 읽고 거절하면 502 로도 보일 수 있어, 크기로 막히지 않는 것만 본다
    ok.append(expect("1MB 요청은 크기로 막히지 않음", ask("POST", "/api/v1/health", b"x" * LIMIT)[0] != 413, True))
    ok.append(expect("1MB 넘는 요청", ask("POST", "/api/v1/health", b"x" * (LIMIT + 1))[0], 413))
    return all(ok)


class Slow(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        if self.path != "/api/stream":
            self.wfile.write(b"0\r\n\r\n")
            return
        for n in range(PIECES):
            piece = f"data: {n}\n\n".encode()
            self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
            self.wfile.flush()
            time.sleep(1)
        self.wfile.write(b"0\r\n\r\n")


def stream():
    wait_up()
    conn = http.client.HTTPConnection("127.0.0.1", FRONT, timeout=20)
    began = time.monotonic()
    conn.request("GET", "/api/stream")
    r = conn.getresponse()
    at = []
    while r.readline():
        r.readline()  # 조각 사이의 빈 줄
        at.append(time.monotonic() - began)
    conn.close()
    print("도착 시각(초):", [round(t, 2) for t in at])
    gaps = [b - a for a, b in zip(at, at[1:])]
    # 모았다 보내면 간격이 0에 가깝다. 붐비는 러너에서 늦는 것은 조금 봐준다
    return expect("조각마다 1초 간격", (len(at), all(0.5 < g < 1.8 for g in gaps)), (PIECES, True))


if __name__ == "__main__":
    what, args = sys.argv[1], sys.argv[2:]
    if what == "serve":
        http.server.ThreadingHTTPServer(("127.0.0.1", 8000), Slow).serve_forever()
    sys.exit(0 if {"check": check, "stream": stream}[what](*args) else 1)
