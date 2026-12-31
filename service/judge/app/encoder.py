"""작은 문장 임베딩 multilingual-e5-small(MIT, 384차원)의 8비트 양자화 ONNX. ../fogmap/embed.py 의 E5Small 을 옮김.

    python -m app.encoder <폴더>      # 고정한 판을 받아 sha256 을 확인(표준 라이브러리만 씀)

원본과 다른 점: 글을 묶지 않고 하나씩 넣는다. 이 양자화 모델은 묶음 안의 다른 글에 따라 같은 글의 벡터가 달라져
(실측 최대 0.008), 묶으면 같은 후보의 확신도가 요청마다 달라진다. 짧은 글에서는 하나씩이 더 빠르기도 하다.
"""
import hashlib
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REVISION = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
BASE = f"https://huggingface.co/Xenova/multilingual-e5-small/resolve/{REVISION}/"
FILES = {
    "model_quantized.onnx": ("onnx/model_quantized.onnx", "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193"),
    "tokenizer.json": ("tokenizer.json", "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"),
}
DIM = 384
MAX_TOKENS = 128


class EncoderError(Exception):
    pass


def file_sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class E5Small:
    def __init__(self, folder, workers=1):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        folder = Path(folder)
        for name, (_, sha) in FILES.items():
            if not (folder / name).is_file() or file_sha256(folder / name) != sha:
                raise EncoderError(f"임베딩 모델 파일이 없거나 고정한 판이 아님: {name}")
        self.np, self.workers = np, workers
        self.tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tok.enable_truncation(MAX_TOKENS)
        self.tok.no_padding()
        so = ort.SessionOptions()
        so.intra_op_num_threads = 1
        self.sess = ort.InferenceSession(str(folder / "model_quantized.onnx"), so, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.sess.get_inputs()}
        # 모델 파일에 함께 적어 두고, 다른 임베딩으로 학습한 모델을 읽으면 거부함
        self.ident = f"multilingual-e5-small|{FILES['model_quantized.onnx'][1][:16]}|max={MAX_TOKENS}|prefix=query|one-by-one"

    def _one(self, text):
        np = self.np
        ids = np.array([self.tok.encode("query: " + text).ids], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": np.ones_like(ids)}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        v = self.sess.run(None, feed)[0][0].mean(0)
        return v / max(float(np.linalg.norm(v)), 1e-12)

    def encode(self, texts):
        """글들 → (n, 384) 길이 1 벡터"""
        if not texts:
            return self.np.zeros((0, DIM), dtype=self.np.float32)
        if self.workers <= 1:
            return self.np.stack([self._one(t) for t in texts])
        with ThreadPoolExecutor(self.workers) as pool:
            return self.np.stack(list(pool.map(self._one, texts)))


def download(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, (remote, sha) in FILES.items():
        part = folder / (name + ".part")
        with urllib.request.urlopen(BASE + remote, timeout=300) as r, open(part, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        if file_sha256(part) != sha:
            raise EncoderError(f"받은 파일의 sha256 이 고정한 값과 다름: {name}")
        part.replace(folder / name)


if __name__ == "__main__":
    download(sys.argv[1])
