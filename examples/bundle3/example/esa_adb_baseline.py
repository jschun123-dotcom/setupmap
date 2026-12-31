"""ESA-ADB 자료 일부로 이상 구간 탐지 기준선 점수를 한 번 내는 예제(CPU 노트북용).

    python esa_adb_baseline.py [--mission 2] [--channels 21 22] [--out ./work]

하는 일
1. Zenodo의 ESA Anomaly Dataset(기록 12528696)에서 미션 zip 전체(약 4GB)를 받지 않고, HTTP 범위 요청으로
   고른 채널 파일과 표시 파일(labels.csv, anomaly_types.csv)만 꺼낸다(채널 하나 약 40~60MB).
2. 채널 파일(pandas 피클)은 pandas·numpy 클래스만 허용하는 제한된 읽기로 연다(그 밖의 코드는 거부).
3. 논문대로 같은 간격으로 다시 뽑고(마지막 값 유지, 기본 30초), 앞 절반은 학습, 뒤 절반은 시험.
4. 기준선: 창(window) 단위 Isolation Forest(scikit-learn). 학습 구간의 정상 창으로만 맞추고,
   임계값은 학습 점수의 높은 분위수(기본 0.999).
5. 점수: 보정한 사건 단위 F0.5(ESA-ADB 논문 식 1·2를 이 파일에서 다시 구현, 공식 평가 코드 아님).
   Pr_e = TP_e/(TP_e+FP_e) * (1 - FP_t/N_t), Rec_e = TP_e/(TP_e+FN_e), F0.5 = 1.25*Pr*Rec/(0.25*Pr+Rec)
   비교용으로 "모든 시점을 이상으로" 내는 답의 점수도 함께 보인다(보정이 그것을 걸러 내는지).

출처: 논문 https://data.mlr.press/assets/pdf/v03-23.pdf (2.3절 나눔, 3.3절 다시 뽑기, 3.4절 식 1·2, 표 4)
     자료 https://doi.org/10.5281/zenodo.12528696
"""

import argparse
import http.client
import io
import json
import pickle
import re
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

ZENODO = "https://zenodo.org/api/records/12528696/files/ESA-Mission{m}.zip/content"
UA = {"User-Agent": "esa-adb-baseline-example"}


CONTENT_RANGE = re.compile(r"^bytes (\d+)-(\d+)/(\d+|\*)$")
_urlopen = urllib.request.urlopen          # 시험에서 바꿔 끼움


class RangeError(OSError):
    pass


class HttpRange(io.RawIOBase):
    """원격 파일을 범위 요청으로 읽는 seekable 파일(zip 안의 필요한 파일만 받기 위함).
    서버가 범위 요청을 무시하면(200으로 전체를 보냄) 미션 zip 약 4GB를 메모리로 받게 되므로, 응답마다 206과
    Content-Range가 요청한 범위와 같은지 보고 요청한 길이까지만 읽는다. 받은 양의 합이 max_bytes를 넘으려 하면 멈춤."""

    def __init__(self, url, max_bytes):
        self.url, self.pos, self.fetched, self.max_bytes = url, 0, 0, max_bytes
        with _urlopen(urllib.request.Request(url, method="HEAD", headers=UA), timeout=60) as r:
            self.size = int(r.headers["Content-Length"])

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def readinto(self, b):
        if self.pos >= self.size:
            return 0
        end = min(self.pos + len(b), self.size) - 1
        want = end - self.pos + 1
        if self.fetched + want > self.max_bytes:
            raise RangeError(f"받는 양 한도 {self.max_bytes / 1e6:.0f}MB를 넘으려 함(이미 {self.fetched / 1e6:.1f}MB)")
        req = urllib.request.Request(self.url, headers={**UA, "Range": f"bytes={self.pos}-{end}"})
        for attempt in range(3):
            try:
                with _urlopen(req, timeout=120) as r:
                    if getattr(r, "status", None) != 206:
                        raise RangeError(f"범위 요청에 206이 아니라 {getattr(r, 'status', None)}로 답함(전체를 받지 않고 멈춤)")
                    m = CONTENT_RANGE.match(r.headers.get("Content-Range") or "")
                    if not m or (int(m.group(1)), int(m.group(2))) != (self.pos, end):
                        raise RangeError(f"Content-Range {r.headers.get('Content-Range')!r}가 요청한 bytes {self.pos}-{end}와 다름")
                    data = self._read_counted(r, want)
                    if len(data) != want:
                        raise RangeError(f"요청한 {want}바이트가 아니라 {len(data)}바이트가 옴")
                break
            except RangeError:
                raise
            except (OSError, http.client.HTTPException):
                if self.fetched + want > self.max_bytes:   # 실패한 시도에서 받은 양까지 셈(검토 3/3 지적 3)
                    raise RangeError(f"받는 양 한도 {self.max_bytes / 1e6:.0f}MB를 넘어 다시 받지 않음"
                                     f"(이미 {self.fetched / 1e6:.1f}MB)")
                if attempt == 2:
                    raise
                time.sleep(3)
        b[: len(data)] = data
        self.pos += len(data)
        return len(data)

    def _read_counted(self, r, want, chunk=1 << 16):
        """요청 길이 + 1까지 조각으로 읽으며 받은 양을 바로 fetched에 더함. 중간에 끊겨도 받은 만큼은 이미 셈."""
        got = bytearray()
        while len(got) <= want:
            part = r.read(min(chunk, want + 1 - len(got)))
            if not part:
                break
            got += part
            self.fetched += len(part)
            if self.fetched > self.max_bytes:
                raise RangeError(f"받는 양 한도 {self.max_bytes / 1e6:.0f}MB를 넘음")
        return bytes(got)


# 채널 파일(DataFrame 피클)을 여는 데 실제로 쓰이는 것만(ESA-Mission2 채널 21·22를 열며 기록한 목록).
# pandas·numpy 전체를 열어 두면 pandas.read_pickle·numpy.load 같은 함수를 불러 다른 코드를 돌릴 수 있어 이름 하나하나로만
SAFE_GLOBALS = frozenset({
    ("builtins", "slice"),
    ("numpy", "dtype"), ("numpy", "ndarray"),
    ("numpy.core.multiarray", "_reconstruct"), ("numpy._core.multiarray", "_reconstruct"),
    ("numpy.core.numeric", "_frombuffer"), ("numpy._core.numeric", "_frombuffer"),
    ("pandas._libs.arrays", "__pyx_unpickle_NDArrayBacked"),
    ("pandas._libs.internals", "_unpickle_block"),
    ("pandas.core.arrays.datetimes", "DatetimeArray"),
    ("pandas.core.frame", "DataFrame"),
    ("pandas.core.indexes.base", "Index"), ("pandas.core.indexes.base", "_new_Index"),
    ("pandas.core.indexes.datetimes", "DatetimeIndex"), ("pandas.core.indexes.datetimes", "_new_DatetimeIndex"),
    ("pandas.core.internals.managers", "BlockManager"),
})


class SafeUnpickler(pickle.Unpickler):
    """SAFE_GLOBALS에 적은 클래스·복원 함수만 허용. 자료 파일이 그 밖의 것을 부르면 거부한다."""

    def find_class(self, module, name):
        if (module, name) in SAFE_GLOBALS:
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"허용하지 않는 클래스: {module}.{name}")


def fetch(mission, channels, out, max_mb=100):
    out.mkdir(parents=True, exist_ok=True)
    need = [f"ESA-Mission{mission}/labels.csv", f"ESA-Mission{mission}/anomaly_types.csv"]
    need += [f"ESA-Mission{mission}/channels/channel_{c}.zip" for c in channels]
    todo = [n for n in need if not (out / Path(n).name).exists()]
    if todo:
        h = HttpRange(ZENODO.format(m=mission), int(max_mb * 1e6))
        z = zipfile.ZipFile(io.BufferedReader(h, 1 << 22))
        for n in todo:
            (out / Path(n).name).write_bytes(z.read(n))
        print(f"[받기] {len(todo)}개 파일, {h.fetched / 1e6:.1f}MB (미션 zip 전체 {h.size / 1e9:.1f}GB 중)")
    else:
        print("[받기] 이미 받아 둠")


def load_channel(path, name):
    with zipfile.ZipFile(path) as z:
        df = SafeUnpickler(io.BytesIO(z.read(name))).load()
    s = df.iloc[:, 0] if isinstance(df, pd.DataFrame) else df
    s.index = pd.to_datetime(s.index, utc=True)
    return s.sort_index().astype("float64")


def events_from_mask(index, mask):
    """참(True)이 이어진 구간을 (시작, 끝) 시각 목록으로."""
    m = np.asarray(mask, dtype=bool)
    if not m.any():
        return []
    d = np.diff(np.r_[0, m.astype(int), 0])
    starts, ends = np.where(d == 1)[0], np.where(d == -1)[0] - 1
    return [(index[a], index[b]) for a, b in zip(starts, ends)]


def corrected_event_f(index, gt_events, pred_mask, beta=0.5):
    """ESA-ADB 식 1·2. gt_events: 시험 구간의 정답 (시작, 끝) 목록, pred_mask: 시점별 예측."""
    pred = np.asarray(pred_mask, dtype=bool)
    gt_mask = np.zeros(len(index), dtype=bool)
    tp = 0
    for s, e in gt_events:
        sel = (index >= s) & (index <= e)
        gt_mask |= sel
        tp += bool((pred & sel).any())
    fn = len(gt_events) - tp
    pred_events = events_from_mask(index, pred)
    fp = sum(1 for s, e in pred_events if not gt_mask[(index >= s) & (index <= e)].any())
    n_t = int((~gt_mask).sum())
    fp_t = int((pred & ~gt_mask).sum())
    pr = (tp / (tp + fp) if tp + fp else 0.0) * (1 - fp_t / n_t if n_t else 0.0)
    rec = tp / (tp + fn) if tp + fn else 0.0
    f = (1 + beta**2) * pr * rec / (beta**2 * pr + rec) if pr + rec else 0.0
    return {"TP_e": tp, "FN_e": fn, "FP_e": fp, "FP_t": fp_t, "N_t": n_t,
            "Pr_e": round(pr, 4), "Rec_e": round(rec, 4), "F0.5_e": round(f, 4)}


def window_has_anomaly(mask, w):
    """길이 w인 창마다(끝 시점 w-1부터) 창 안에 이상 시점이 하나라도 있으면 True. 창 수 = len(mask) - w + 1."""
    out, run = [], 0
    for i, m in enumerate(mask):
        run += bool(m)
        if i >= w:
            run -= bool(mask[i - w])
        if i >= w - 1:
            out.append(run > 0)
    return out


def windows(x, w):
    return np.lib.stride_tricks.sliding_window_view(x, w, axis=0).reshape(len(x) - w + 1, -1)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mission", type=int, default=2, choices=[1, 2])
    ap.add_argument("--channels", type=int, nargs="+", default=[21, 22])
    ap.add_argument("--out", type=Path, default=Path("./work"))
    ap.add_argument("--max-mb", type=float, default=100, help="받는 양 한도(MB, 묶음 정의 data.max_mb와 같게)")
    ap.add_argument("--freq", default="30s", help="다시 뽑는 간격(논문 3.3절 마지막 값 유지)")
    ap.add_argument("--window", type=int, default=10)
    ap.add_argument("--quantile", type=float, default=0.999)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    for st in (sys.stdout, sys.stderr):
        if hasattr(st, "reconfigure"):
            st.reconfigure(encoding="utf-8")
    t0 = time.time()
    fetch(a.mission, a.channels, a.out, a.max_mb)
    t1 = time.time()

    names = [f"channel_{c}" for c in a.channels]
    series = [load_channel(a.out / f"{n}.zip", n) for n in names]
    start = min(s.index[0] for s in series).floor(a.freq)
    end = max(s.index[-1] for s in series).ceil(a.freq)
    grid = pd.date_range(start, end, freq=a.freq)
    X = pd.concat([s[~s.index.duplicated(keep="last")].reindex(grid, method="ffill") for s in series], axis=1)
    X = X.bfill()  # 맨 앞 몇 점만(논문 C.3 2번)
    X.columns = names

    labels = pd.read_csv(a.out / "labels.csv", parse_dates=["StartTime", "EndTime"])
    types = pd.read_csv(a.out / "anomaly_types.csv")
    labels = labels[labels["Channel"].isin(names)].merge(types[["ID", "Category"]], on="ID", how="left")
    # 같은 ID는 한 사건(여러 채널에 걸친 것을 합침)
    ev = labels.groupby("ID").agg(start=("StartTime", "min"), end=("EndTime", "max"), cat=("Category", "first"))

    cut = X.index[len(X) // 2]
    train, test = X[X.index < cut], X[X.index >= cut]
    in_train = np.zeros(len(train), dtype=bool)
    for s, e in zip(ev["start"], ev["end"]):
        in_train |= (train.index >= s) & (train.index <= e)
    mu, sd = train[~in_train].mean(), train[~in_train].std().replace(0, 1)
    tr = ((train - mu) / sd).to_numpy()
    te = ((test - mu) / sd).to_numpy()

    w = a.window
    wtr = windows(tr, w)[~np.asarray(window_has_anomaly(in_train.tolist(), w), dtype=bool)]   # 창 전체가 정상인 것만
    model = IsolationForest(n_estimators=100, max_samples=min(4096, len(wtr)), random_state=a.seed, n_jobs=1).fit(wtr)
    thr = np.quantile(-model.score_samples(wtr), a.quantile)
    score = -model.score_samples(windows(te, w))
    pred = np.r_[np.zeros(w - 1, dtype=bool), score > thr]
    t2 = time.time()

    gt = [(s, e) for s, e in zip(ev["start"], ev["end"]) if e >= cut]
    result = {
        "mission": a.mission, "channels": names, "freq": a.freq, "window": w, "quantile": a.quantile,
        "train": [str(train.index[0]), str(train.index[-1])], "test": [str(test.index[0]), str(test.index[-1])],
        "test_samples": len(test), "test_events": len(gt),
        "test_events_by_category": ev[ev["end"] >= cut]["cat"].value_counts().to_dict(),
        "windowed_iforest": corrected_event_f(test.index, gt, pred),
        "all_anomaly_reference": corrected_event_f(test.index, gt, np.ones(len(test), dtype=bool)),
        "seconds": {"fetch": round(t1 - t0, 1), "model_and_score": round(t2 - t1, 1)},
        "note": "점수는 ESA-ADB 식 1·2를 이 예제에서 다시 구현한 것. 공식 평가 파이프라인(수정 TimeEval)과 숫자가 다를 수 있음",
    }
    (a.out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
