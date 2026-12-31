"""체험이 만든 화면을 우리 웹을 거쳐 여는 길 (M12, 결정 075의 1, FR-063). FOGMAP_TRIAL_VIEW 가 "on" 일 때만 있다.

    [열어 보기] ─▶ 감싸는 창 /trials/{번호}/view     로그인한 주인만. 안쪽 화면의 표를 만든다
                     └ 안쪽 화면 /trial-view/{표}/…   표가 맞을 때만. 우리가 체험 파드에서 대신 받아 온다

안쪽 화면의 글은 믿지 않는다. 그래서 응답마다 SEALED 를 붙여 우리 사이트가 아닌 곳으로 다루게 한다.
표를 쓰는 까닭: 가둔 화면이 딸린 파일을 부를 때 브라우저가 우리 쿠키를 붙이지 않는다. 표로는 이 체험의 파일만 볼 수 있다.
감싸는 까닭: 가둔 화면도 주소로 바로 열면 스스로 바깥 주소로 옮겨 가며 값을 내보낸다. 우리 창 안에서는 창의 frame-src 가 막는다.
남은 구멍: WebRTC 는 CSP 로 막히지 않아, 체험 화면이 자기 내용을 바깥으로 보낼 수 있다. 우리 로그인과 자료는 그 화면에 없다.
시험: docs/research/체험_브라우저로_열기_시험_2026-12-23.md
"""
import asyncio
import hashlib
import hmac
import ipaddress
import json
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from urllib.parse import quote

import httpx
from fastapi.responses import StreamingResponse

from ... import settings
from ...api.errors import ApiError, NotFound
from ...db import Db, now

PORT = 8600  # 체험 파드가 화면을 내는 곳(worker/trial_runner.py SERVE). 웹 파드에게만 열린다(worker/trial_net.py)
MARK = "x-trial-run"  # 체험 파드가 답마다 붙이는 자기 Job 이름. 파드가 사라지면 남이 그 주소를 받을 수 있어 맞는지 본다
MAX_BYTES = 20_000_000  # 파일 하나
MAX_SECONDS = 60  # 파일 하나를 주는 시간
AT_ONCE = 8  # 한꺼번에 받아 오는 수. 웹의 메모리는 384Mi 이고 조각(64KB)만 들고 있는다
TIMEOUT = httpx.Timeout(10, connect=3)

SEALED = {
    "Content-Security-Policy": "sandbox allow-scripts; default-src 'none'; script-src 'self' 'unsafe-inline' 'unsafe-eval' blob:; "
                               "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
                               "media-src 'self' data: blob:; connect-src 'self' data: blob:; worker-src blob:; "
                               "form-action 'none'; base-uri 'none'; frame-ancestors 'self'",
    "Access-Control-Allow-Origin": "*",  # 가둔 화면의 모듈과 fetch 는 남의 곳에서 온 요청이 된다. 쿠키는 함께 오지 않는다
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), display-capture=(), clipboard-read=()"}
AROUND = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-src 'self'; form-action 'none'; base-uri 'none'; "
                               "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}
SHELL = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>체험 화면</title>
<style>html,body{height:100%;margin:0}body{display:flex;flex-direction:column;font:14px sans-serif}p{margin:0;padding:8px 12px;background:#eee}
iframe{flex:1;border:0}</style>
<p>아래는 체험이 만든 화면입니다. 비밀번호나 개인 정보를 넣지 마세요. 체험이 끝나면 닫힙니다.</p>
<iframe sandbox="allow-scripts" title="체험이 만든 화면" src="SRC"></iframe></html>"""

transport: httpx.AsyncBaseTransport | None = None  # 시험이 가짜 파드로 바꾸는 자리
_taken = 0


class Busy(ApiError):
    status, code, message = 503, "busy", "체험 화면 요청이 몰렸습니다. 잠시 뒤 다시 해 주세요."


class Broken(ApiError):
    status, code, message = 502, "trial_view_failed", "체험에서 화면을 받지 못했습니다."


def is_on() -> bool:
    return settings.load().trial_view == "on"


# --- 파드 주소: worker 가 적고 웹이 읽는다. 둘이 나누는 볼륨에 두어, 웹에 쿠버네티스 토큰을 주지 않는다 -----------------

def _note(trial_id: int) -> Path | None:
    beat = settings.load().worker_beat_path
    return Path(beat).with_name(f"trial-view-{trial_id}") if beat else None


def publish(trial_id: int, job_name: str, ip: str) -> None:
    """화면이 떠 있는 동안 worker 가 되풀이해 부른다. 볼륨이 비어도 다시 채워진다."""
    if path := _note(trial_id):
        draft = path.with_name(path.name + ".tmp")
        draft.write_text(json.dumps({"job": job_name, "ip": str(ipaddress.IPv4Address(ip))}))
        os.replace(draft, path)


def withdraw(trial_id: int) -> None:
    if path := _note(trial_id):
        path.unlink(missing_ok=True)


def _address(trial_id: int, job_name: str | None) -> str | None:
    path = _note(trial_id)
    try:
        found = json.loads(path.read_text()) if path else {}
    except (OSError, ValueError):
        return None
    return found["ip"] if job_name and found.get("job") == job_name else None


def ready(trial_id: int, status: str, job_name: str | None) -> bool:
    return is_on() and status == "pending" and _address(trial_id, job_name) is not None


# --- 표 ------------------------------------------------------------------

def _sign(text: str) -> str:
    return hmac.new(settings.load().session_secret.encode(), f"trial-view.{text}".encode(), hashlib.sha256).hexdigest()


def around(db: Db, trial_id: int, user_id: int) -> str:
    """감싸는 창. 주인인지는 부르는 쪽이 먼저 본다."""
    if not is_on() or not settings.load().session_secret:
        raise NotFound()
    text = f"{trial_id}.{user_id}"
    _open(db, trial_id, user_id)
    return SHELL.replace("SRC", f"/api/v1/trial-view/{text}.{_sign(text)}/")


def enter(db: Db, ticket: str) -> tuple[int, str, str]:
    """표가 맞고 체험이 아직 떠 있으면 (체험 번호, 파드 주소, Job 이름). 아니면 모두 똑같이 404."""
    text, _, sign = ticket.rpartition(".")
    if not is_on() or not settings.load().session_secret or not hmac.compare_digest(_sign(text).encode(), sign.encode()):
        raise NotFound()
    trial_id, user_id = map(int, text.split("."))
    return trial_id, *_open(db, trial_id, user_id)


def _open(db: Db, trial_id: int, user_id: int) -> tuple[str, str]:
    """끝난 체험의 표는 체험과 함께 못 쓰게 된다. 표에 만료를 따로 적지 않는다."""
    t = db.one("SELECT t.status, d.job_name, d.expires_at, c.owner_user_id FROM trial_run t "
               "JOIN trial_run_detail d ON d.trial_id = t.trial_id JOIN setup_version s ON s.setup_id = t.setup_id "
               "JOIN research_case c ON c.case_id = s.case_id WHERE t.trial_id = %s", trial_id)
    if t is None or t["owner_user_id"] != user_id or t["status"] != "pending" or not t["expires_at"] or t["expires_at"] <= now():
        raise NotFound()
    ip = _address(trial_id, t["job_name"])
    if ip is None:
        raise NotFound()
    return ip, t["job_name"]


def opened(db: Db, trial_id: int) -> None:
    """처음 열린 때(SC-008)."""
    db.run("UPDATE trial_run SET browser_opened_at = %s WHERE trial_id = %s AND browser_opened_at IS NULL", now(), trial_id)


# --- 대신 받아 오기 ----------------------------------------------------------

class Relay(StreamingResponse):
    """보내다 끊겨도, 보내기 전에 끊겨도 자리를 돌려준다."""

    def __init__(self, body: AsyncIterator[bytes], headers: dict[str, str], close: Callable[[], Awaitable[None]]):
        super().__init__(body, headers=headers)
        self.close = close

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await asyncio.shield(self.close())


async def fetch(ip: str, job_name: str, path: str) -> Relay:
    """GET 하나. 우리 쿠키와 머리말은 보내지 않고, 받은 머리말은 종류와 길이만 넘긴다. 큰 것은 모으지 않고 흘려보낸다."""
    global _taken
    if _taken >= AT_ONCE:
        raise Busy()
    _taken += 1
    http = httpx.AsyncClient(timeout=TIMEOUT, transport=transport, trust_env=False)

    async def close() -> None:
        global _taken
        _taken -= 1
        await http.aclose()

    try:
        r = await http.send(http.build_request("GET", f"http://{ip}:{PORT}/{quote(path)}", headers={"Accept-Encoding": "identity"}), stream=True)
        if r.status_code == 404:
            raise NotFound()
        size = r.headers.get("content-length", "")
        if r.status_code != 200 or r.headers.get(MARK) != job_name or "content-encoding" in r.headers or not size.isdecimal() or int(size) > MAX_BYTES:
            raise Broken()  # 옮겨 가라는 답과 길이를 모르는 답도 여기서 끝난다
    except BaseException as e:
        await close()
        if isinstance(e, httpx.HTTPError):
            raise Broken() from None
        raise
    until = time.monotonic() + MAX_SECONDS

    async def body() -> AsyncIterator[bytes]:
        async for piece in r.aiter_raw(65536):
            yield piece
            if time.monotonic() > until:
                raise TimeoutError("체험 화면이 너무 느림")

    return Relay(body(), {"Content-Type": r.headers.get("content-type", "application/octet-stream"), "Content-Length": size, **SEALED}, close)
