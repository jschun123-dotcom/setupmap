"""판정 모델을 부르는 하나뿐인 연결부 (contracts/judge-api.md, research R-08, FR-096·105·112).

    order = judge_client.rank(purpose, [{"name": "...", "kind": "package"}, ...])   # [{"index": 0, "confidence": 0.9}, ...]

실패하면 한 번만 다시 부른다. 시도와 사용자 실패를 그때의 현행 판 번호로 따로 센다. 두 번 다 실패하면 JudgeDown(503).
"""
import logging

import httpx

from .. import settings
from ..api.errors import ApiError
from ..db import read, tx
from ..modules.m05_judging import call_stat, drift

TIMEOUT = httpx.Timeout(10, connect=2)  # /rank 는 후보 200개까지
HEALTH_TIMEOUT = httpx.Timeout(2)  # 상태 확인은 화면이 기다린다
TRIES = 2
log = logging.getLogger("fogmap_web.judge")

# judge/app/examples.py 와 같은 문장. 판을 바꿔도 같은 것을 물어 순서를 견준다
CHECK_PURPOSE = "위성 사진에서 구름을 가려내고 땅의 변화를 보고 싶다"
CHECK_CANDIDATES = [
    {"name": "위성 사진을 읽고 자르는 파이썬 도구", "kind": "package"},
    {"name": "구름 가림막이 붙은 위성 사진 묶음", "kind": "dataset"},
    {"name": "그림의 영역을 나누는 신경망", "kind": "method"},
    {"name": "단백질 서열을 맞춰 보는 도구", "kind": "package"},
    {"name": "음악 파일의 박자를 찾는 도구", "kind": "package"},
]


class JudgeDown(ApiError):
    status, code, message = 503, "judge_down", "지금은 조사 엔진에 닿지 않습니다 - 기록은 보존됨"


class JudgeNone(JudgeDown):
    code, message = "judge_none", "아직 배포된 판정 모델이 없습니다."


def _client(timeout: httpx.Timeout) -> httpx.Client:
    """시험이 바꿔 끼우는 자리."""
    s = settings.load()
    if not s.judge_url:
        raise JudgeDown()
    return httpx.Client(base_url=s.judge_url, timeout=timeout, headers={"Authorization": f"Bearer {s.judge_token}"})


def _call(kind: str, path: str, body: dict, count: int) -> dict:
    with read() as db:
        version_id = db.scalar("SELECT engine_version_id FROM champion WHERE kind = 'judge_model'")
    if version_id is None:
        raise JudgeNone()
    failures, answer = 0, None
    with _client(TIMEOUT) as http:
        for _ in range(TRIES):
            try:
                r = http.post(path, json=body)
                if 400 <= r.status_code < 500 and r.status_code != 429:
                    # 우리가 잘못 보낸 것이다. 다시 불러도 같고, 모델의 실패로 세면 멀쩡한 판을 되돌리게 된다
                    raise RuntimeError(f"판정 모델이 요청을 거절함({r.status_code})")
                r.raise_for_status()
                answer = r.json()
                if count and sorted(o["index"] for o in answer["order"]) != list(range(count)):
                    raise KeyError("order")
                break
            except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:  # ValueError: JSON 이 아님
                answer, failures = None, failures + 1
                log.warning("판정 모델 %s 시도 실패: %s", path, type(e).__name__)
    with tx() as db:
        call_stat.add(db, kind, version_id, attempts=failures + (answer is not None), attempt_failures=failures,
                      request_failed=answer is None)
    if answer is None:
        raise JudgeDown()
    if kind == "rank":  # 같은 것만 묻는 판정 확인(check)은 요즘 자료가 아니다
        _watch(version_id, body, answer["order"])
    return answer


def _watch(version_id: int, body: dict, order: list[dict]) -> None:
    """드리프트 관제에 수만 더한다. 세지 못해도 답은 그대로 나간다."""
    try:
        with tx() as db:
            drift.add(db, version_id, body["purpose"], [c["name"] for c in body["candidates"]], [float(o["confidence"]) for o in order])
    except Exception as e:  # 까닭에 글이 섞일 수 있어 종류만 적는다
        log.warning("답의 수를 세지 못함: %s", type(e).__name__)


def rank(purpose: str, candidates: list[dict], kind: str = "rank") -> list[dict]:
    """좋은 것부터. 후보는 200개까지."""
    return _call(kind, "/rank", {"purpose": purpose, "candidates": candidates}, len(candidates))["order"]


def rank_by(purpose: str, candidates: list[dict], kind: str) -> tuple[list[dict], str | None]:
    """rank 와 같고, 답한 모델의 판도. 여러 번 물어 합치는 쪽이 한 모델의 답인지 보려고"""
    got = _call(kind, "/rank", {"purpose": purpose, "candidates": candidates}, len(candidates))
    return got["order"], got.get("model_version")


def predict(purpose: str, candidate: dict) -> float:
    return _call("predict", "/predict", {"purpose": purpose, "candidate": candidate}, 0)["confidence"]


def health() -> dict | None:
    """판정 모델의 상태. 닿지 않거나 준비 전이면 None. 감시용이라 부른 수에 넣지 않는다."""
    try:
        with _client(HEALTH_TIMEOUT) as http:
            r = http.get("/health")
            body = r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, JudgeDown, ValueError):
        return None
    return body if isinstance(body, dict) else None


def check() -> dict:
    """판정 확인: 서비스와 같은 길로 고정 예제의 순서를 받는다."""
    order = rank(CHECK_PURPOSE, CHECK_CANDIDATES, kind="check")
    now = health() or health()
    if now is None:
        raise JudgeDown()
    return {"order": [o["index"] for o in order], **{k: now.get(k) or "" for k in ("version", "model_version", "data_hash")}}
