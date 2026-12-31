"""접속 기록(uvicorn)에 지도 링크의 열쇠를 적지 않는다 (Q129, #561). 앞의 nginx.conf 와 같은 규칙이다."""
import logging
import posixpath
from urllib.parse import unquote

MAPS = "/api/v1/maps/"


def hide_map_key(target: str) -> str:
    """지도 링크면 열쇠부터 끝까지 가리고, 아니면 그대로. 인코딩되거나 / 가 겹친 주소도 풀어서 본다."""
    seen = unquote(target).lower()
    path = posixpath.normpath(unquote(target.partition("?")[0])).lower()
    return f"{MAPS}***" if MAPS in seen or MAPS in path else target


class HideMapKey(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):  # uvicorn 의 차례: 누가, 방법, 주소, HTTP 판, 응답 코드
            record.args = tuple(hide_map_key(a) if isinstance(a, str) else a for a in record.args)
        return True


def install() -> None:
    log = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, HideMapKey) for f in log.filters):
        log.addFilter(HideMapKey())
