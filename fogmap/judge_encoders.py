"""판정 모델 견주기(이슈 #279)에 쓰는 임베딩 넷과 재순위 모델. 모두 8비트 ONNX, CPU, 글을 하나씩 넣음(service/judge/app/encoder.py 와 같은 방식).

    python -m fogmap.judge_encoders <이름> <폴더>     # 고정한 판을 받음(로그인 없이)

KURE-v1 은 공개된 ONNX 가 없어 원본을 받아 직접 바꾼 파일을 폴더에 둠(model_quantized.onnx, tokenizer.json).
라이선스: e5 둘·bge-m3·KURE-v1 은 MIT, bge-reranker-v2-m3 는 Apache-2.0(모두 원본 모델 카드에서 확인)
"""
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# 이름: (저장소, 판, 모으는 법, 앞붙이)
MODELS = {
    "e5-small": ("Xenova/multilingual-e5-small", "761b726dd34fb83930e26aab4e9ac3899aa1fa78", "mean", "query: "),
    "e5-base": ("Xenova/multilingual-e5-base", "1ec9243030a27d1a115d5c340572074c125b58b2", "mean", "query: "),
    "bge-m3": ("Xenova/bge-m3", "4de13258303883538bd53b696b452bf8099f0858", "cls", ""),
    "kure-v1": (None, "713cb98d202144a8b153da9fe023a4304a7fd097", "cls", ""),
    "reranker": ("onnx-community/bge-reranker-v2-m3-ONNX", "6f5ff65298512715a1e669753bc754d2bc8f367b", "pair", ""),
}
MAX_TOKENS = 128        # 지금 서비스와 같음
MAX_PAIR_TOKENS = 256   # 재순위 모델은 목적과 후보를 한 번에 넣음


def download(name, folder):
    repo, rev, _, _ = MODELS[name]
    if repo is None:
        raise SystemExit(f"{name} 은 공개된 ONNX 가 없음")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for out, remote in (("model_quantized.onnx", "onnx/model_quantized.onnx"), ("tokenizer.json", "tokenizer.json")):
        if (folder / out).exists():
            continue
        part = folder / (out + ".part")
        with urllib.request.urlopen(f"https://huggingface.co/{repo}/resolve/{rev}/{remote}", timeout=300) as r, open(part, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        part.replace(folder / out)


class Encoder:
    def __init__(self, name, folder, workers=1):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.np, self.workers = np, workers
        _, _, self.pool, self.prefix = MODELS[name]
        self.tok = Tokenizer.from_file(str(Path(folder) / "tokenizer.json"))
        self.tok.enable_truncation(MAX_PAIR_TOKENS if self.pool == "pair" else MAX_TOKENS)
        self.tok.no_padding()
        so = ort.SessionOptions()
        so.intra_op_num_threads = 1
        self.sess = ort.InferenceSession(str(Path(folder) / "model_quantized.onnx"), so, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.sess.get_inputs()}

    def _run(self, enc):
        np = self.np
        ids = np.array([enc.ids], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": np.ones_like(ids)}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        return self.sess.run(None, feed)[0][0]

    def _one(self, text):
        h = self._run(self.tok.encode(self.prefix + text))
        v = h.mean(0) if self.pool == "mean" else h[0]
        return v / max(float(self.np.linalg.norm(v)), 1e-12)

    def _map(self, fn, xs):
        with ThreadPoolExecutor(self.workers) as pool:
            return list(pool.map(fn, xs))

    def encode(self, texts):
        return self.np.stack(self._map(self._one, texts))

    def score_pairs(self, pairs):
        return [float(self.np.ravel(s)[0]) for s in self._map(lambda p: self._run(self.tok.encode(*p)), pairs)]


def load(name, folder, workers=1):
    return Encoder(name, folder, workers)


if __name__ == "__main__":
    download(sys.argv[1], sys.argv[2])
