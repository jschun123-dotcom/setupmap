"""판정 모델 응답 프로그램. 계약의 정본은 specs/001-fogmap-web-service/contracts/judge-api.md.

환경 변수: FOGMAP_JUDGE_TOKEN(필수, 찍지 않음) · JUDGE_VERSION(이미지 판) · JUDGE_MODEL_DIR · JUDGE_ENCODER_DIR ·
          JUDGE_FAULT(장애 연습. 비우면 없음) · JUDGE_THREADS
"""
import asyncio
import hashlib
import hmac
import json
import logging
import os
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.examples import CANDIDATES, PURPOSE
from app.reason import reasons

MAX_CHARS, MAX_CANDIDATES = 4000, 200
FAULTS = ("", "ready_fail", "first_try_500", "predict_500")
RETRY_WINDOW_S = 2.0
log = logging.getLogger("uvicorn.error")


class Candidate(BaseModel):
    name: str
    kind: str | None = None


class PredictIn(BaseModel):
    purpose: str
    candidate: Candidate


class RankIn(BaseModel):
    purpose: str
    candidates: list[Candidate]


def check_text(text, what):
    if not text.strip():
        raise HTTPException(422, f"{what}이(가) 비었음")
    if len(text) > MAX_CHARS:
        raise HTTPException(400, f"{what}이(가) {MAX_CHARS}자를 넘음")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise HTTPException(422, f"{what}에 깨진 글자가 있음") from None


def check_input(purpose, candidates):
    if not candidates:
        raise HTTPException(422, "후보가 없음")
    if len(candidates) > MAX_CANDIDATES:
        raise HTTPException(400, f"후보가 {MAX_CANDIDATES}개를 넘음")
    check_text(purpose, "목적")
    for c in candidates:
        check_text(c.name, "후보 이름")


class TokenGate:
    """/health 말고는 모두 토큰을 요구. 본문을 읽기 전에 막으려고 의존성이 아니라 바깥 껍질로 둠"""

    def __init__(self, app, token):
        self.app, self.want = app, b"Bearer " + token.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] != "/health":
            got = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(got, self.want):
                deny = JSONResponse({"detail": "토큰이 없거나 틀림"}, 401, {"WWW-Authenticate": "Bearer"})
                return await deny(scope, receive, send)
        await self.app(scope, receive, send)


class FirstTryFault:
    """같은 요청의 첫 시도만 실패시킴. 실패한 뒤 RETRY_WINDOW_S 초는 같은 요청을 받아 줌:
    여러 사람이 같은 요청을 한꺼번에 보내도 바로 다시 부르면 늘 성공하게(번갈아 실패시키면 다시 부른 쪽이 또 걸릴 수 있음)"""

    def __init__(self, clock=time.monotonic):
        self.clock, self.failed_at, self.lock = clock, {}, threading.Lock()

    def should_fail(self, key):
        now = self.clock()
        with self.lock:
            self.failed_at = {k: t for k, t in self.failed_at.items() if now - t < RETRY_WINDOW_S}
            if key in self.failed_at:
                return False
            self.failed_at[key] = now
            return True


async def call_self(app, path, body, token):
    """서버를 거치지 않고 앱에 POST 한 번. 토큰·입력 검사·응답 만들기까지 실제 경로를 지남"""
    sent, data = [], json.dumps(body).encode()
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
             "path": path, "raw_path": path.encode(), "root_path": "", "query_string": b"", "client": None, "server": None,
             "headers": [(b"content-type", b"application/json"), (b"authorization", b"Bearer " + token.encode())]}

    async def receive():
        return {"type": "http.request", "body": data, "more_body": False}

    async def send(message):
        sent.append(message)
    await app(scope, receive, send)
    if sent[0]["status"] != 200:
        raise RuntimeError(f"고정 예제 {path} 가 {sent[0]['status']}")
    return json.loads(b"".join(m.get("body", b"") for m in sent[1:]))


def load_from_env():
    from app import encoder, model
    enc = encoder.E5Small(os.environ.get("JUDGE_ENCODER_DIR", "/srv/encoder"), int(os.environ.get("JUDGE_THREADS", "1")))
    return model.load(os.environ.get("JUDGE_MODEL_DIR", "/srv/model"), enc)


def create_app(loader=load_from_env):
    """loader() → (Predictor, card)"""
    token, version = os.environ.get("FOGMAP_JUDGE_TOKEN", ""), os.environ.get("JUDGE_VERSION", "")
    fault = os.environ.get("JUDGE_FAULT", "")
    if not token:
        raise RuntimeError("FOGMAP_JUDGE_TOKEN 이 비었음")
    if fault not in FAULTS:
        raise RuntimeError("모르는 JUDGE_FAULT 값")
    state = {"status": "starting", "predictor": None, "card": {}}
    first_try = FirstTryFault()

    def prepare():
        try:
            state["predictor"], state["card"] = loader()

            async def warm_up():
                await call_self(app, "/predict", {"purpose": PURPOSE, "candidate": CANDIDATES[0]}, token)
                got = await call_self(app, "/rank", {"purpose": PURPOSE, "candidates": CANDIDATES}, token)
                if sorted(o["index"] for o in got["order"]) != list(range(len(CANDIDATES))):
                    raise RuntimeError("고정 예제 /rank 가 후보를 한 번씩 담지 않음")
            asyncio.run(warm_up())
            state["status"] = "ok"
        except Exception:
            state["status"] = "failed"
            log.exception("준비 실패")

    @asynccontextmanager
    async def lifespan(_):
        # 뒤에서 준비해 그동안 /health 가 503 을 답하게 함
        threading.Thread(target=prepare, daemon=True).start()
        yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TokenGate, token=token)

    def predictor_for(path, body):
        if state["predictor"] is None:
            raise HTTPException(503, "아직 준비되지 않음")
        if fault == "predict_500":  # 뜰 때의 고정 예제부터 실패해 준비되지 않는다
            raise HTTPException(500, "장애 연습: 언제나 실패")
        if fault == "first_try_500" and state["status"] == "ok":
            if first_try.should_fail(hashlib.sha256((path + body.model_dump_json()).encode()).digest()):
                raise HTTPException(500, "장애 연습: 첫 시도 실패")
        return state["predictor"]

    @app.get("/health")
    def health():
        ok = state["status"] == "ok" and fault != "ready_fail"
        body = {"status": "ok" if ok else ("failed" if state["status"] == "failed" else "starting"),
                "version": version, "model_loaded": state["predictor"] is not None,
                "model_version": state["card"].get("model_version"), "data_hash": state["card"].get("data_hash")}
        return JSONResponse(body, 200 if ok else 503)

    @app.post("/predict")
    def predict(body: PredictIn):
        check_input(body.purpose, [body.candidate])
        p = predictor_for("/predict", body)
        return {"confidence": p.confidence(body.purpose, [body.candidate.name], [body.candidate.kind])[0], "model_version": p.version}

    @app.post("/rank")
    def rank(body: RankIn):
        check_input(body.purpose, body.candidates)
        p = predictor_for("/rank", body)
        names, kinds = [c.name for c in body.candidates], [c.kind for c in body.candidates]
        x = p.table(body.purpose, names, kinds)
        order, why = p.rank(body.purpose, names, kinds, x), reasons(p, x)
        return {"order": [{"index": i, "confidence": s, "reason": why[i]} for i, s in order], "model_version": p.version}

    return app
