"""수업 서버 Ollama 의 /api/chat (결정 069). 여럿이 함께 쓰는 서버라 안내서(ollama-api-manual.md)의 규칙을 코드로 지킨다.

- 큰 모델은 설정돼 있어도 부르지 않는다. 이름으로 한 번, 서버 목록의 파일 크기로 한 번 본다.
- 읽을 길이(num_ctx)를 꼭 적는다. 적지 않으면 서버의 처음 값(12-22 에 131072)에 자리 넷이 곱해져 메모리를 다 쓴다.
- 부르기 전에 /api/ps 를 본다. 이미 올라온 모델은 길이가 다르기만 해도 내렸다 다시 올라가므로, 그 길이를 그대로 보낸다.
  내려가는 시간(keep_alive)도 우리가 새로 올릴 때만 정한다. ps 를 볼 수 없으면 부르지 않는다.
- 넘치는 글은 말없이 앞이 잘린다. 보내기 전에 어림해 자료를 줄이고, 그래도 넘치면 틀림으로 알린다.
- 답은 나눠 받는다. 100초 동안 한 글자도 오지 않으면 서버 앞에서 524 로 끊는다. 바쁘다는 답에는 곧바로 다시 부르지 않는다.
옵션 이름과 뜻은 Ollama 의 docs/api.md, api/types.go, server/sched.go 에서 확인했다(2026-12-22).

접속 키(FOGMAP_OLLAMA_KEY)가 있으면 인증 머리말로 보낸다. Claude 키는 받지도 보내지도 않는다.
"""
import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime

import httpx

from .base import CONFIG, TIMEOUT_SECONDS, BadReply, LlmError, LlmProvider, WrongShape
from .usage import Used, note

TEMPERATURE = 0.2  # 처음 값(0.8 안팎)보다 낮춰 지어내는 이름과 들쭉날쭉함을 줄인다
NUM_CTX = 8192
KEEP_SECONDS = 300
ANSWER_LEAST, ANSWER_MOST = 1024, 4096  # 답이 쓸 토큰. 적어도 이만큼 자리가 남아야 묻는다
CUTS = (None, 2000, 1000, 500, 250, 120)  # 넘칠 때 자료 속 글 하나하나를 이 길이까지 차례로 줄여 본다
MAX_FILE = 10_000_000_000  # 이보다 큰 모델 파일은 부르지 않는다(사람 12-22)
BIG_NAMES = ("glimmer",)
BIG_SIZE = 17  # 이름에 적힌 크기(17b 부터는 줄인 파일도 10GB 안팎을 넘는다)
MOST_AT_ONCE = 4  # 안내서: 모델마다 함께 처리되는 요청
TOO_BIG = "설정한 언어 모델이 함께 쓰는 서버에는 너무 커서 부르지 않습니다. 운영자에게 알려 주세요."

log = logging.getLogger(__name__)


class TooLong(WrongShape):
    """자료를 줄여도 모델이 읽을 길이를 넘음. 다시 물어도 같다."""


@dataclass
class _Ours:
    """우리가 올린 모델. 끝나고 내려도 되는지 가릴 때 쓴다(release)."""

    ctx: int
    last: float  # 마지막으로 답을 다 받은 때(time.monotonic)
    shared: bool = False  # 그 사이 다른 사람도 씀


_gates: dict[int, threading.BoundedSemaphore] = {}  # 이 프로세스에서 함께 보내는 수. 조사가 여럿이어도 넘지 않는다
_sized: set[tuple[str, str]] = set()  # 파일 크기를 확인한 모델
_ours: dict[tuple[str, str], _Ours] = {}


def too_big(model: str) -> bool:
    """이름만 보고 아는 것. 이름에 크기가 없는 모델은 부르기 전에 서버 목록으로 본다."""
    said = model.lower()
    return any(b in said for b in BIG_NAMES) or any(float(n) >= BIG_SIZE for n in re.findall(r"(\d+(?:\.\d+)?)b\b", said))


def tokens_in(text: str) -> int:
    """넉넉히 잡은 어림. 한글은 한 글자에 하나, 영어와 기호는 세 글자에 하나."""
    plain = sum(c.isascii() for c in text)
    return len(text) - plain + plain // 3 + 1


class OllamaProvider(LlmProvider):
    name = "ollama"
    split = True

    def __init__(self, model: str, base_url: str, key: str = "", transport: httpx.BaseTransport | None = None,
                 num_ctx: int = NUM_CTX, parallel: int = 1):
        if not model or not base_url:
            raise LlmError("언어 모델 이름이나 주소가 설정되지 않았습니다. 운영자에게 알려 주세요.")
        if too_big(model):
            log.error("큰 모델이라 부르지 않음: %s", model)
            raise LlmError(TOO_BIG)
        self.model, self._base, self._transport = model, base_url.rstrip("/").removesuffix("/v1"), transport
        self._num_ctx = num_ctx
        self._headers = {"Authorization": f"Bearer {key.strip()}"} if key.strip() else {}
        self._gate = _gates.setdefault(n := min(max(1, parallel), MOST_AT_ONCE), threading.BoundedSemaphore(n))

    @property
    def _key(self) -> tuple[str, str]:
        return self._base, _full(self.model)

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=TIMEOUT_SECONDS, transport=self._transport, headers=self._headers)

    def _complete(self, task, system, shared, content, schema):
        try:
            with self._gate, self._client() as client:
                self._check_size(client)
                loaded = self._loaded(client)
                ctx = loaded["context_length"] if loaded else self._num_ctx
                said, room = _fit(system, shared, content, ctx)
                body = {"model": self.model, "stream": True, "think": False, "format": schema, "truncate": False, "shift": False,
                        "messages": [{"role": "system", "content": system}, {"role": "user", "content": said}],
                        "options": {"num_ctx": ctx, "temperature": TEMPERATURE, "num_predict": min(room, ANSWER_MOST)}}
                if not loaded:
                    body["keep_alive"] = f"{KEEP_SECONDS}s"
                    _ours[self._key] = _Ours(ctx, time.monotonic())
                with client.stream("POST", f"{self._base}/api/chat", json=body) as r:
                    if r.status_code != 200:
                        _refuse(r)
                    text, end = _gather(r)
                if mine := _ours.get(self._key):
                    mine.last = time.monotonic()
        except httpx.HTTPError as e:
            log.warning("Ollama 에 닿지 않음: %s", type(e).__name__)
            raise LlmError() from None
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise BadReply() from None
        read, wrote = end.get("prompt_eval_count") or 0, end.get("eval_count") or 0
        used = Used(task, self.model, read, output=wrote, free=True)
        if read + wrote >= ctx:  # 옛 판은 truncate 를 모르고 앞을 자른다. 그때는 읽은 수가 길이에 닿는다
            note(used)
            log.error("모델이 읽을 길이를 넘음(%s, 읽은 것 %d, 길이 %d)", task, read, ctx)
            raise TooLong()
        if end.get("done_reason") != "stop":  # 길이 초과, 도중에 끊김
            raise BadReply(used)
        return text, used

    def _get(self, client: httpx.Client, path: str) -> httpx.Response:
        r = client.get(self._base + path)
        if r.status_code != 200:
            _refuse(r)
        return r

    def _check_size(self, client: httpx.Client) -> None:
        if self._key in _sized:
            return
        size = next((m["size"] for m in self._get(client, "/api/tags").json()["models"] if _full(m["name"]) == self._key[1]), None)
        if size is None:
            log.error("서버에 없는 모델: %s", self.model)
            raise LlmError(CONFIG)
        if size > MAX_FILE:
            log.error("큰 모델이라 부르지 않음: %s(%.1fGB)", self.model, size / 1e9)
            raise LlmError(TOO_BIG)
        _sized.add(self._key)

    def _loaded(self, client: httpx.Client) -> dict | None:
        """이미 올라와 있으면 ps 의 그 줄. 우리가 올린 뒤 다른 사람이 썼는지도 함께 본다."""
        r = self._get(client, "/api/ps")
        found = next((m for m in r.json()["models"] if _full(m["name"]) == self._key[1]), None)
        mine = _ours.get(self._key)
        if found is None:
            _ours.pop(self._key, None)
        elif not found.get("context_length"):
            log.error("올라온 모델의 길이를 알 수 없어 부르지 않음: %s", self.model)
            raise LlmError()
        elif mine and (found["context_length"] != mine.ctx or not _only_ours(found, r, mine.last)):
            mine.shared = True
        return found

    def release(self) -> str:
        """우리가 올렸고 그 뒤로 다른 사람이 쓰지 않은 모델만 내린다. 무엇을 했는지 돌려준다(scripts/scope_probe.py)."""
        with self._gate, self._client() as client:
            if self._key not in _ours:
                return "우리가 올리지 않아 그대로 둠"
            if self._loaded(client) is None:
                return "이미 내려가 있음"
            if _ours[self._key].shared:
                return "다른 사람도 써서 그대로 둠"
            r = client.post(f"{self._base}/api/chat", json={"model": self.model, "messages": [], "keep_alive": 0})
            if r.status_code != 200:
                return f"내리지 못함({r.status_code})"
            _ours.pop(self._key)
            return "내림"


def _full(name: str) -> str:
    return (name if ":" in name else f"{name}:latest").lower()


def _only_ours(found: dict, r: httpx.Response, last: float) -> bool:
    """내려갈 시각이 우리가 마지막으로 쓴 때에서 센 것과 같은가. 더 뒤면 다른 사람이 쓴 것이다. 알 수 없으면 아니라고 본다."""
    try:
        now = parsedate_to_datetime(r.headers["date"])  # 서버와 이 PC 의 시계가 다를 수 있어 서버의 지금을 쓴다
        left = (datetime.fromisoformat(found["expires_at"]) - now).total_seconds()
    except (KeyError, ValueError, TypeError):
        return False
    return left <= KEEP_SECONDS - (time.monotonic() - last) + 10


def _fit(system: str, shared: str, content: str, ctx: int) -> tuple[str, int]:
    """(보낼 글, 답에 남는 자리). 넘치면 자료 속 긴 글부터 줄이고, 줄였다고 적는다."""
    data = json.loads(content)
    for most in CUTS:
        said = f"{shared}\n{content if most is None else json.dumps(_cut(data, most), ensure_ascii=False)}".strip()
        room = ctx - tokens_in(system) - tokens_in(said)
        if room >= ANSWER_LEAST:
            if most is not None:
                log.warning("자료가 길어 글마다 %d자까지 줄여 보냄(길이 %d)", most, ctx)
            return said, room
    log.error("자료를 줄여도 모델이 읽을 길이 %d 를 넘음", ctx)
    raise TooLong()


def _cut(node, most: int):
    if isinstance(node, str):
        return node if len(node) <= most else node[:most] + "…"
    if isinstance(node, list):
        return [_cut(n, most) for n in node]
    return {k: _cut(v, most) for k, v in node.items()} if isinstance(node, dict) else node


def _refuse(r: httpx.Response) -> None:
    """200 이 아닌 답. 받은 글은 길이를 넘었는지만 보고 적지 않는다."""
    r.read()
    log.error("Ollama 가 거절함: %d", r.status_code)
    if r.status_code in (400, 413, 500) and "context" in r.text.lower() and re.search("exceed|too long|length", r.text, re.I):
        raise TooLong()
    raise LlmError(CONFIG) if r.status_code in (400, 401, 403, 404) else LlmError()


def _gather(r: httpx.Response) -> tuple[str, dict]:
    """(이은 글, 마지막 줄). 조금씩 오래 오는 답도 한 번에 받을 때와 같은 시간까지만 기다린다."""
    end, text = time.monotonic() + TIMEOUT_SECONDS, []
    for line in r.iter_lines():
        if time.monotonic() > end:
            raise httpx.ReadTimeout("답이 너무 오래 걸림")
        if not line.strip():
            continue
        got = json.loads(line)
        if "error" in got:  # 이미 200 을 보낸 뒤의 실패는 글로 온다
            log.error("Ollama 가 답하다가 멈춤")
            raise LlmError()
        text.append((got.get("message") or {}).get("content") or "")
        if got.get("done"):
            return "".join(text), got
    raise BadReply()  # 끝났다는 줄이 없으면 다 온 것이 아니다
