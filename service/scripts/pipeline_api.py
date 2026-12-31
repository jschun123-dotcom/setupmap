"""CI 작업이 웹의 기록 API(/api/v1/ops/pipeline/*)를 부르는 연결부. 표준 라이브러리만 쓴다.

    python scripts/pipeline_api.py current     토큰이 되는지 읽기만 해 봄(I-06). 200이면 끝 코드 0
    python scripts/pipeline_api.py roll probe.json 종류 앞판 뒤판 결과 [물러나기 시작한 때 답한 때]
                                               웹의 교체에서 잰 값을 올림(이슈 #662). 때는 ISO 8601. 부르는 쪽은 실패해도 배포의 끝을 바꾸지 않는다

토큰은 환경 변수 FOGMAP_CI_TOKEN 으로만 받는다. 토큰도 응답 본문도 오류 글에 넣지 않는다.
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

BASE = "https://setupmap.example.com"
AGENT = "fogmap-ci/1.0"  # 도메인 앞단(Cloudflare)이 파이썬의 기본 이름(Python-urllib)을 403(1010)으로 막음


class ApiError(Exception):
    """화면에 보여도 되는 오류. status 는 응답이 없었으면 None"""

    def __init__(self, text, status=None):
        super().__init__(text)
        self.status = status


def is_ours(got):
    """앱의 오류 꼴인가(backend/src/fogmap_web/api/errors.py): {"code": 글, "message": 글}, 422 면 fields 도"""
    return isinstance(got, dict) and {"code", "message"} <= set(got) <= {"code", "message", "fields"} and isinstance(got["code"], str) and isinstance(got["message"], str)


def refused(method, path, e):
    """거절당한 까닭. 403 은 누가 막았는지 아는 표식이 있을 때만 적음: 앱의 오류 꼴이거나
    앞단(Cloudflare)의 'error code: 1010' 꼴. 둘 다 아니면 모른다고 적음. 본문은 옮기지 않고 앞단의 오류 번호만.
    409 는 앱이 쓴 까닭을 붙인다"""
    text = f"{method} {path} 가 {e.code}"
    if e.code not in (403, 409):
        return ApiError(text, e.code)
    try:
        body = e.read(4096)
    except OSError:
        body = b""
    try:
        got = json.loads(body)
    except ValueError:
        got = None
    if e.code == 409:  # 409 의 message 는 앱이 화면에 보이려고 쓴 글이라 옮겨도 된다
        return ApiError(f"{text} ({got['message'][:200]})" if is_ours(got) else text, e.code)
    number = re.search(rb"error code: (1\d{3})\b", body)
    if is_ours(got):
        text += " (앱이 거절함: 토큰의 종류나 권한을 볼 것)"
    elif number:
        text += f" (앞단이 막음, 오류 번호 {number[1].decode()}: 앱에 닿지 못해 토큰과 상관없음)"
    else:
        text += " (누가 거절했는지 모름: 앱의 꼴도 앞단의 꼴도 아님)"
    return ApiError(text, e.code)


class Stay(urllib.request.HTTPRedirectHandler):
    """옮겨 간 주소를 따라가지 않는다. 따라가면 토큰이 다른 곳으로 간다"""

    def redirect_request(self, *_):
        return None


class Api:
    def __init__(self, env=os.environ, wait=time.sleep):
        self.token = env.get("FOGMAP_CI_TOKEN", "").strip()
        if not self.token:
            raise ApiError("토큰 없음: CI 변수 FOGMAP_CI_TOKEN 이 비었음(보호된 변수면 보호된 브랜치에서만 보임)")
        # 웹이 부른 파이프라인에서는 주소를 바꿀 수 없다. 부를 때 넘긴 변수는 프로젝트 변수보다 앞서, 토큰이 다른 곳으로 갈 수 있다(#582)
        root = BASE if env.get("CI_PIPELINE_SOURCE") == "trigger" else env.get("FOGMAP_BASE_URL", BASE)
        self.root = root.rstrip("/") + "/api/v1"
        self.wait, self.open = wait, urllib.request.build_opener(Stay).open

    def call(self, method, path, body=None, retries=0, timeout=30):
        """JSON 응답. retries 는 답을 받지 못했거나 502~504 일 때만 다시 부르는 횟수"""
        req = urllib.request.Request(self.root + path, None if body is None else json.dumps(body).encode(), method=method,
                                     headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json", "User-Agent": AGENT})
        for left in range(retries, -1, -1):
            try:
                with self.open(req, timeout=timeout) as r:
                    text = r.read()
                return json.loads(text) if text else {}
            except urllib.error.HTTPError as e:
                error = refused(method, path, e)
                if e.code not in (502, 503, 504):
                    break
            except (OSError, ValueError) as e:
                error = ApiError(f"{method} {path} 를 부르지 못함({type(e).__name__})")
            if left:
                self.wait(5)
        raise error from None


def when(text):
    return datetime.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))


def roll_body(probe, kind, before, after, result, times=(), env=os.environ):
    """roll_probe.sh 의 결과 → 올릴 것. 경로 넷의 수를 더한다"""
    body = {"source_key": f"job-{env['CI_JOB_ID']}" if env.get("CI_JOB_ID") else f"hand-{probe['started_at']}", "kind": kind, "before_label": before or None, "after_label": after or None,
            "result": result, "began_at": probe["started_at"], "ended_at": probe["ended_at"], "total": probe["total"], "failed": probe["failed"],
            "over_1s": sum(p["over_1s"] for p in probe["paths"])}
    if len(times) == 2 and all(times):
        body["back_s"] = max(0, round((when(times[1]) - when(times[0])).total_seconds()))
    return body


def send_roll(argv):
    path, kind, before, after, result, *times = argv
    try:
        with open(path, encoding="utf-8") as f:
            body = roll_body(json.load(f), kind, before, after, result, times)
        Api().call("POST", "/ops/pipeline/rolls", body, retries=2, timeout=10)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"교체에서 잰 값을 올리지 못함: {type(e).__name__}", file=sys.stderr)
        return 1
    except ApiError as e:
        print(f"교체에서 잰 값을 올리지 못함: {e}", file=sys.stderr)
        return 1
    print(f"교체에서 잰 값을 올림: 부름 {body['total']}, 실패 {body['failed']}, 1초 넘음 {body['over_1s']}")
    return 0


def main(argv):
    if argv[:1] == ["roll"] and len(argv) in (6, 8):
        return send_roll(argv[1:])
    if argv != ["current"]:
        print("사용: python scripts/pipeline_api.py current | roll probe.json 종류 앞판 뒤판 결과 [시작 답함]", file=sys.stderr)
        return 2
    try:
        now = Api().call("GET", "/ops/pipeline/current")
    except ApiError as e:
        print(f"실패: {e}", file=sys.stderr)
        return 1
    print("토큰 확인: 200, 현행 판", now.get("version_label") or "없음")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main(sys.argv[1:]))
