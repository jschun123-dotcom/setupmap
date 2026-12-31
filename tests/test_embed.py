"""작은 문장 임베딩 계약(이슈 #159): 캐시가 같은 글을 다시 계산하지 않고 파일로 이어 씀, 모델이 없으면 알아보게 멈춤.
실제 모델은 쓰지 않음(가짜 encoder)."""

import pytest

np = pytest.importorskip("numpy")

from fogmap import embed  # noqa: E402


class Counting:
    def __init__(self, ident="fake|v1|max_len=8"):
        self.seen, self.ident = [], ident

    def encode(self, texts):
        self.seen.append(list(texts))
        return np.array([[len(t), 1.0, 0.0] for t in texts], dtype=np.float32)


def test_cached_computes_each_text_once_and_persists(tmp_path):
    path = tmp_path / "c.npz"
    enc = Counting()
    c = embed.Cached(enc, path)
    v = c.encode(["ab", "a", "ab"])
    assert v.shape == (3, 3) and v[0, 0] == 2 and v[1, 0] == 1 and (v[0] == v[2]).all()
    assert sorted(enc.seen[0]) == ["a", "ab"]                              # 같은 글은 한 번
    c.encode(["a"])
    assert len(enc.seen) == 1                                               # 이미 센 글은 다시 안 셈
    enc2 = Counting()
    v2 = embed.Cached(enc2, path).encode(["ab", "abc"])
    assert enc2.seen == [["abc"]] and v2[0, 0] == 2 and v2[1, 0] == 3       # 파일에서 이어 읽음


def test_missing_model_files_stop_with_hint(tmp_path):
    pytest.importorskip("onnxruntime")
    pytest.importorskip("tokenizers")
    with pytest.raises(embed.EmbedError, match="download"):
        embed.E5Small(tmp_path)


def test_cache_is_discarded_when_encoder_changes(tmp_path):
    path = tmp_path / "c.npz"
    embed.Cached(Counting("fake|v1|max_len=8"), path).encode(["ab"])
    same = Counting("fake|v1|max_len=8")
    c = embed.Cached(same, path)
    c.encode(["ab"])
    assert same.seen == [] and not c.discarded
    other = Counting("fake|v1|max_len=16")                                    # 길이(또는 모델)가 다르면 다시 셈
    c2 = embed.Cached(other, path)
    c2.encode(["ab"])
    assert other.seen == [["ab"]] and c2.discarded
    back = Counting("fake|v1|max_len=8")                                     # 덮어쓴 캐시는 새 식별자
    embed.Cached(back, path).encode(["ab"])
    assert back.seen == [["ab"]]
    np.savez(path, keys=np.array(["k"]), vecs=np.zeros((1, 3), dtype=np.float32))  # 식별자 없는 옛 캐시는 버림
    old = Counting()
    embed.Cached(old, path).encode(["ab"])
    assert old.seen == [["ab"]]
    with pytest.raises(ValueError):
        embed.Cached(Counting(ident=""), path)


def test_encoder_ident_changes_with_files_and_length(tmp_path):
    for f in embed.FILES:
        (tmp_path / f).write_bytes(b"a")
    a = embed.encoder_ident(tmp_path, 128)
    assert a != embed.encoder_ident(tmp_path, 64)
    (tmp_path / "model_quantized.onnx").write_bytes(b"b")
    assert a != embed.encoder_ident(tmp_path, 128)
