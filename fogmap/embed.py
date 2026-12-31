"""작은 문장 임베딩(이슈 #159 ③): multilingual-e5-small(MIT, 384차원)의 8비트 양자화 ONNX 를 이 PC 메모리 안에서 돌림.
모델 파일은 저장소에 넣지 않고 incoming/models/multilingual-e5-small/ 에 둠(커밋 안 함, 로그인 없이 받음).

    python -X utf8 -m fogmap.embed download        # model_quantized.onnx(약 118 MB)·tokenizer.json(약 17 MB)

필요한 것: requirements-embed.txt(onnxruntime·tokenizers·numpy). 판정 모델은 이 모듈을 쓸 때만 불러옴(없어도 다른 검사는 돎)
- e5 꼴: 글 앞에 "query: " 를 붙이고, 마지막 층을 평균(패딩 뺌)한 뒤 L2 정규화
- 한 번에 batch 개씩, 글 길이는 max_len 토큰까지 잘라 메모리를 묶음
- 같은 글은 캐시 파일(npz, incoming/ 아래)에 두고 다시 계산하지 않음
"""

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "incoming" / "models" / "multilingual-e5-small"
BASE = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/main/"
FILES = {"model_quantized.onnx": "onnx/model_quantized.onnx", "tokenizer.json": "tokenizer.json"}
DIM = 384


class EmbedError(Exception):
    pass


def text_key(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


class E5Small:
    def __init__(self, model_dir=MODEL_DIR, max_len=128, batch=32, threads=2):
        try:
            import numpy as np
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as e:
            raise EmbedError(f"임베딩 라이브러리가 없음({e.name}): pip install -r requirements-embed.txt") from e
        d = Path(model_dir)
        if not all((d / f).exists() for f in FILES):
            raise EmbedError(f"모델 파일이 없음: python -m fogmap.embed download ({d})")
        self.np = np
        self.tok = Tokenizer.from_file(str(d / "tokenizer.json"))
        self.tok.enable_truncation(max_len)  # tokenizers 0.x 함수 이름(1.0 은 바뀜, requirements-embed.txt 에서 <1 로 고정)
        self.tok.enable_padding()
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(d / "model_quantized.onnx"), so, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.sess.get_inputs()}
        self.batch = batch
        self.ident = encoder_ident(d, max_len)

    def encode(self, texts):
        np = self.np
        out = []
        for i in range(0, len(texts), self.batch):
            enc = self.tok.encode_batch(["query: " + t for t in texts[i:i + self.batch]])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            h = self.sess.run(None, feed)[0]
            m = mask[..., None].astype(np.float32)
            v = (h * m).sum(1) / np.maximum(m.sum(1), 1e-9)
            out.append(v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12))
        return np.concatenate(out) if out else np.zeros((0, DIM), dtype=np.float32)


def file_sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def encoder_ident(model_dir, max_len):
    """캐시에 남길 인코더 식별자: 모델 이름 · 모델·토크나이저 파일 해시 · 최대 토큰 길이 · e5 앞붙이"""
    d = Path(model_dir)
    hashes = ",".join(file_sha1(d / f)[:16] for f in sorted(FILES))
    return f"multilingual-e5-small|{hashes}|max_len={max_len}|prefix=query"


class Cached:
    """encoder 앞에 붙는 캐시. path(npz)가 있으면 읽고, 새로 센 글만 계산해 덧붙여 씀.
    캐시 파일에 인코더 식별자(encoder.ident)를 함께 남기고, 읽을 때 지금 인코더와 다르거나 없으면 버리고 다시 셈
    (PR #195 검토 2 지적 3: 모델·길이를 바꿔도 옛 벡터를 쓰던 문제)"""

    def __init__(self, encoder, path=None):
        import numpy as np
        self.np, self.enc, self.path, self.mem = np, encoder, path, {}
        self.ident = str(getattr(encoder, "ident", "") or "")
        if not self.ident:
            raise ValueError("encoder.ident 가 없음(캐시에 남길 인코더 식별자)")
        self.discarded = False
        if path and Path(path).exists():
            z = np.load(path)
            saved = str(z["ident"]) if "ident" in z.files else ""
            if saved == self.ident:
                self.mem = dict(zip(z["keys"].tolist(), z["vecs"]))
            else:
                self.discarded = True

    def encode(self, texts):
        np = self.np
        keys = [text_key(t) for t in texts]
        new = sorted({k: t for k, t in zip(keys, texts) if k not in self.mem}.items())
        if new:
            vecs = self.enc.encode([t for _, t in new])
            for (k, _), v in zip(new, vecs):
                self.mem[k] = np.asarray(v, dtype=np.float32)
            if self.path:
                Path(self.path).parent.mkdir(parents=True, exist_ok=True)
                ks = list(self.mem)
                np.savez(self.path, keys=np.array(ks), vecs=np.stack([self.mem[k] for k in ks]), ident=np.array(self.ident))
        return np.stack([self.mem[k] for k in keys]) if keys else np.zeros((0, DIM), dtype=np.float32)


def download(model_dir=MODEL_DIR):
    d = Path(model_dir)
    d.mkdir(parents=True, exist_ok=True)
    for name, remote in FILES.items():
        if (d / name).exists():
            continue
        req = urllib.request.Request(BASE + remote, headers={"User-Agent": "fogmap-judge (research)"})
        with urllib.request.urlopen(req, timeout=300) as r, open(d / (name + ".part"), "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        (d / (name + ".part")).replace(d / name)
    return d


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.embed", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["download"])
    ap.parse_args(argv)
    print(f"받음 → {download()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
