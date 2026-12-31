"""시험용 묶음 예제 스크립트(examples/bundle3/example/esa_adb_baseline.py)의 안전·학습 계약(PR #209 검토 1/2).

검사 환경에는 numpy·pandas·scikit-learn이 없어 가짜 모듈로 스크립트를 불러 순수 파이썬 부분만 본다.
실제 채널 파일로 여는 것은 PR 댓글의 수동 확인(채널 21·22).
"""

import importlib.machinery
import importlib.util
import pickle
import sys
import types
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "examples" / "bundle3" / "example" / "esa_adb_baseline.py"


@pytest.fixture
def script(monkeypatch):
    for name in ("numpy", "pandas", "sklearn", "sklearn.ensemble"):
        m = types.ModuleType(name)
        m.__spec__ = importlib.machinery.ModuleSpec(name, None)       # 오류 알림이 가짜 모듈에서 멈추지 않게
        monkeypatch.setitem(sys.modules, name, m)
    sys.modules["sklearn.ensemble"].IsolationForest = object
    spec = importlib.util.spec_from_file_location("esa_adb_baseline_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _global_pickle(module, name):
    """GLOBAL 하나를 불러 그대로 돌려주는 피클(프로토콜 0 꼴)."""
    return f"c{module}\n{name}\n.".encode()


@pytest.mark.parametrize("module, name", [
    ("pandas.io.pickle", "read_pickle"),      # 제한 없는 역직렬화로 우회
    ("pandas", "read_pickle"),
    ("pandas.core.frame", "eval"),
    ("pandas", "eval"),
    ("numpy", "load"),
    ("numpy.lib.npyio", "load"),
    ("numpy.testing._private.utils", "runstring"),
    ("os", "system"),
    ("builtins", "eval"),
    ("datetime", "datetime"),                 # 채널 파일에 쓰이지 않아 뺌
])
def test_unpickler_rejects_anything_not_listed(script, module, name):
    with pytest.raises(pickle.UnpicklingError, match="허용하지 않는 클래스"):
        script.SafeUnpickler(__import__("io").BytesIO(_global_pickle(module, name))).load()


def test_allowlist_is_exact_names_only(script):
    allowed = script.SAFE_GLOBALS
    assert all(isinstance(m, str) and isinstance(n, str) for m, n in allowed)
    assert ("pandas.core.frame", "DataFrame") in allowed
    names = {n for _, n in allowed}
    assert not names & {"read_pickle", "load", "loads", "eval", "exec", "system", "__import__", "getattr"}
    assert {m.split(".")[0] for m, _ in allowed} <= {"builtins", "numpy", "pandas"}


# ---------------------------------------------------------------- 학습 창(검토 1/2 지적 5)

@pytest.mark.parametrize("mask, w, want", [
    ([0, 0, 0, 0, 0], 3, [False, False, False]),
    ([0, 1, 0, 0, 0, 0], 3, [True, True, False, False]),     # 창 중간에만 이상: 마지막 시점만 보면 놓침
    ([1, 0, 0, 0], 2, [True, False, False]),                  # 창 맨 앞
    ([0, 0, 0, 1], 2, [False, False, True]),                  # 창 끝
    ([0, 0], 3, []),
])
def test_window_has_anomaly_looks_at_whole_window(script, mask, w, want):
    got = script.window_has_anomaly(mask, w)
    assert got == want and len(got) == max(0, len(mask) - w + 1)
    # 규칙에서 직접 계산한 값과 같음
    assert got == [any(mask[i:i + w]) for i in range(len(mask) - w + 1)]


def test_training_uses_whole_window_mask():
    src = SCRIPT.read_text(encoding="utf-8")
    assert "window_has_anomaly(in_train" in src and "[~in_train[w - 1:]]" not in src


# ---------------------------------------------------------------- 범위 요청(검토 2/2 지적 1)

class _Resp:
    def __init__(self, status, headers, body):
        self.status, self.headers, self.body = status, headers, body
        self.asked = None

    def read(self, n=-1):
        self.asked = n if self.asked is None else self.asked + n
        if n < 0:
            out, self.body = self.body, b""
        else:
            out, self.body = self.body[:n], self.body[n:]
        return out

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _server(script, monkeypatch, size, answer):
    """HEAD는 크기, 범위 요청은 answer(start, end) → _Resp."""
    calls = []

    def fake(req, timeout):
        if req.get_method() == "HEAD":
            return _Resp(200, {"Content-Length": str(size)}, b"")
        start, end = map(int, req.get_header("Range").split("=")[1].split("-"))
        calls.append((start, end))
        return answer(start, end)
    monkeypatch.setattr(script, "_urlopen", fake)
    return calls


def test_range_read_ok(script, monkeypatch):
    data = bytes(range(256)) * 4
    _server(script, monkeypatch, len(data),
            lambda s, e: _Resp(206, {"Content-Range": f"bytes {s}-{e}/{len(data)}"}, data[s:e + 1]))
    h = script.HttpRange("https://zenodo.org/x", max_bytes=1000)
    h.seek(10)
    buf = bytearray(100)
    assert h.readinto(buf) == 100 and bytes(buf) == data[10:110] and h.fetched == 100


def test_server_ignoring_range_is_refused_without_reading_all(script, monkeypatch):
    whole = _Resp(200, {"Content-Length": "4000000000"}, b"x" * 5000)
    _server(script, monkeypatch, 5000, lambda s, e: whole)
    h = script.HttpRange("https://zenodo.org/x", max_bytes=10_000)
    with pytest.raises(script.RangeError, match="206이 아니라 200"):
        h.readinto(bytearray(100))
    assert whole.asked is None                     # 본문을 읽지 않음


@pytest.mark.parametrize("cr", [None, "bytes 0-4999/5000", "bytes 1-100/5000", "garbage"])
def test_wrong_content_range_is_refused(script, monkeypatch, cr):
    _server(script, monkeypatch, 5000,
            lambda s, e: _Resp(206, {"Content-Range": cr} if cr else {}, b"x" * 5000))
    h = script.HttpRange("https://zenodo.org/x", max_bytes=10_000)
    with pytest.raises(script.RangeError, match="Content-Range"):
        h.readinto(bytearray(100))


def test_longer_body_than_asked_is_refused(script, monkeypatch):
    resp = _Resp(206, {"Content-Range": "bytes 0-99/5000"}, b"x" * 5000)
    _server(script, monkeypatch, 5000, lambda s, e: resp)
    h = script.HttpRange("https://zenodo.org/x", max_bytes=10_000)
    with pytest.raises(script.RangeError, match="100바이트가 아니라 101바이트"):
        h.readinto(bytearray(100))
    assert resp.asked == 101 and len(resp.body) == 4899      # 요청한 길이 + 1까지만 읽음


def test_cumulative_limit_stops_before_request(script, monkeypatch):
    data = b"y" * 1000
    calls = _server(script, monkeypatch, len(data),
                    lambda s, e: _Resp(206, {"Content-Range": f"bytes {s}-{e}/1000"}, data[s:e + 1]))
    h = script.HttpRange("https://zenodo.org/x", max_bytes=250)
    assert h.readinto(bytearray(200)) == 200
    with pytest.raises(script.RangeError, match="한도"):
        h.readinto(bytearray(100))
    assert len(calls) == 1                         # 한도를 넘을 요청은 보내지 않음


class _Broken(_Resp):
    """partial 바이트를 준 뒤 연결이 끊기는 응답."""

    def __init__(self, s, e, size, partial):
        super().__init__(206, {"Content-Range": f"bytes {s}-{e}/{size}"}, b"z" * partial)

    def read(self, n=-1):
        if not self.body:
            raise ConnectionResetError("끊김")
        return super().read(n)


def test_partial_receive_counts_toward_limit(script, monkeypatch):
    """(검토 3/3 지적 3) 150바이트 받고 끊긴 뒤 다시 받으면 실제로는 350바이트. 한도 250이면 다시 받지 않음."""
    monkeypatch.setattr(script.time, "sleep", lambda s: None)
    tries = []

    def answer(s, e):
        tries.append((s, e))
        return _Broken(s, e, 1000, 150) if len(tries) == 1 else _Resp(206, {"Content-Range": f"bytes {s}-{e}/1000"},
                                                                       b"y" * (e - s + 1))
    _server(script, monkeypatch, 1000, answer)
    h = script.HttpRange("https://zenodo.org/x", max_bytes=250)
    with pytest.raises(script.RangeError, match="한도"):
        h.readinto(bytearray(200))
    assert h.fetched == 150 and len(tries) == 1


def test_partial_receive_retry_within_limit(script, monkeypatch):
    monkeypatch.setattr(script.time, "sleep", lambda s: None)
    tries = []

    def answer(s, e):
        tries.append((s, e))
        return _Broken(s, e, 1000, 50) if len(tries) == 1 else _Resp(206, {"Content-Range": f"bytes {s}-{e}/1000"},
                                                                      b"y" * (e - s + 1))
    _server(script, monkeypatch, 1000, answer)
    h = script.HttpRange("https://zenodo.org/x", max_bytes=1000)
    assert h.readinto(bytearray(200)) == 200
    assert h.fetched == 250 and len(tries) == 2      # 끊긴 50바이트도 셈
