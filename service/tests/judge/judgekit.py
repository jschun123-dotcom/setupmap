"""판정 모델 시험의 가짜 자료·가짜 임베딩·띄운 서버. 저장소 이름은 모두 지어낸 것."""
import hashlib
import json
import random
import re
import socket
import threading
import time
import zlib
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import prepare_exclude as pe
import uvicorn
from app import main as serving

JUDGE = Path(serving.__file__).resolve().parents[1]
GATE = JUDGE / "gate.yaml"
# Q64 의 세 안: 답이 오면 이 값만 두 설정 파일에 채운다(deploy/judge_releases.md)
NINE = ["name", "near20r", "broad_task", "broad_data", "line3", "broad_result", "popular", "recent", "desc"]
Q64 = {"가": ("random", 0.25, ["name"]), "나": ("used_by_similar_10", 0.4, NINE), "다": ("used_by_similar_10", 0.4, ["name", "near20r"])}
TOKEN = "test-only-token"
TOPICS = ["구름", "별빛", "바다", "숲", "눈", "강", "모래", "바람", "세포", "유전자", "단백질", "효소"]


class FakeEncoder:
    """낱말마다 정해진 벡터를 더함: 같은 낱말이 든 글끼리 가까움. 내려받는 파일이 필요 없음.
    토씨 '의'를 떼고 봄: 글자가 달라 단순 규칙(낱말 겹침)은 못 맞히고 모델은 맞히는 자료를 만들려고"""
    ident = "fake"

    def encode(self, texts):
        out = np.zeros((len(texts), 384), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in t.split():
                out[i] += np.random.default_rng(zlib.crc32(w.removesuffix("의").encode())).standard_normal(384)
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


def source(ids=(), status=None, **more):
    ids = sorted(ids)
    return {"status": status or ("ready" if ids else "missing"), "count": len(ids), "sha256": pe.ids_sha(ids), "ids": ids,
            "repos": sum("://" not in i for i in ids), "no_address": 0, "unresolved": 0, **more}


def devset(used=3):
    rng, out = random.Random(1), []
    for n, topic in enumerate(TOPICS):
        others = [t for t in TOPICS if t != topic]
        cands = [(f"{topic} 도구{k}", "used") for k in range(used)] + \
                [(f"{others[k % 11]} 부품{k}", "unknown") for k in range(20 - used)]
        rng.shuffle(cands)
        out.append({"repo": f"fake-dev/r{n}", "paper": f"dev{n:05d}", "group": f"dev{n:05d}", "month": "2024-01", "domain": "space", "purpose": f"{topic}의 관찰 {n}",
                    "candidates": [{"id": f"c{i}", "text": t, "kind": "package", "label4": l} for i, (t, l) in enumerate(cands, 1)]})
    return out


def train_rows():
    rows = []
    for n in range(48):
        topic, other = TOPICS[n % 12], TOPICS[(n + 5) % 12]
        for name, label, label4 in ((f"{topic} 재료{n}", 1, "used"), (f"{other} 재료{n}", 0, "unknown"),
                                    (f"{other} 대안{n}", 0, "fit_alt")):
            rows.append({"repo": f"fake-train/t{n}", "purpose": f"{topic}의 연구 {n}", "candidate": name, "label": label,
                         "sure": 1, "kind": "package", "label4": label4,
                         "paper": f"{n:08x}", "group": f"{n:08x}", "fold": n % 5, "month": f"20{10 + n % 12}-01", "about": ""})
    return rows


def sources(**change):
    base = {"final_test": source(["fake-final/a", "https://paper.example/final"]), "hand_labels": source(["fake-hand/a"]),
            "eval_repos": source(["fake-eval/a", "https://site.example/eval"]),
            "human_eval": source(status="confirmed_empty", confirmed_by="시험")}
    return {**base, **change}


def write_pack(parent, rows=None, dev=None, src=None, manifest=lambda m: None):
    """#239 형식의 자료 판. 돌려줌: (폴더, 비교 묶음 sha256)"""
    dev = dev or devset()
    src = {**(src or sources())}
    src.setdefault("devset", source(e["repo"] for e in dev))

    def lines(xs):
        return "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in xs).encode()
    rows = train_rows() if rows is None else rows
    files = {"pairs.jsonl": lines(rows), "devset.jsonl": lines(dev), "exclude_ids.json": json.dumps({"sources": src}).encode()}
    shas = {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}
    man = {"data_hash": pe.data_hash(shas), "files": {
        "pairs.jsonl": {"sha256": shas["pairs.jsonl"], "count": len(rows)},
        "devset.jsonl": {"sha256": shas["devset.jsonl"], "count": len(dev)},
        "exclude_ids.json": {"sha256": shas["exclude_ids.json"], "sources": {
            s: {k: e[k] for k in ("status", "count", "sha256")} for s, e in src.items()}}}}
    manifest(man)
    d = Path(parent) / man["data_hash"][:8]
    d.mkdir(parents=True)
    for n, b in files.items():
        (d / n).write_bytes(b)
    (d / "MANIFEST.json").write_text(json.dumps(man))
    return d, shas["devset.jsonl"]


def filled(text, **values):
    """설정 글에서 이름표 뒤의 값을 바꿈. 비어 있던 칸도 채움"""
    for key, value in values.items():
        text, n = re.subn(rf"(?m)^( *{key}:)[^#\n]*", lambda m: f"{m[1]} {json.dumps(value)} ", text)
        assert n == 1, key
    return text


def write_gate(path, devset_sha, **change):
    rule, least, _ = Q64["다"]
    text = filled(GATE.read_text(encoding="utf-8"), **{"devset_sha256": devset_sha, "simple_rule": rule, "min_recall_at_k": least, "domains": ["space"], "kinds": ["package"], **change})
    Path(path).write_text(text, encoding="utf-8")
    return path


def write_config(path, features=NINE, **change):
    """시험용 설정: 커밋한 설정에서 분류기만 로지스틱 회귀로(가짜 자료는 줄이 적어 커밋한 나무 설정으로는 아무것도 가르지 못함)"""
    text = (JUDGE / "model_config.yaml").read_text(encoding="utf-8").split("params:")[0] + "params:\n  l2: 1.0\n"
    text = filled(text, **{"learner": "logreg", "features": features, **change})
    Path(path).write_text(text, encoding="utf-8")
    return path


@contextmanager
def serve(loader, monkeypatch, fault=""):
    """진짜 포트에 띄움. 돌려줌: 주소"""
    monkeypatch.setenv("FOGMAP_JUDGE_TOKEN", TOKEN)
    monkeypatch.setenv("JUDGE_VERSION", "0.0.1")
    monkeypatch.setenv("JUDGE_FAULT", fault)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(serving.create_app(loader), log_level="error"))
    t = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    try:
        wait_health(url)
        yield url
    finally:
        server.should_exit = True
        t.join(10)
        sock.close()


def wait_health(url, seconds=10):
    import httpx
    end = time.time() + seconds
    while time.time() < end:
        try:
            if httpx.get(url + "/health").status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.02)
    raise AssertionError("준비되지 않음")
