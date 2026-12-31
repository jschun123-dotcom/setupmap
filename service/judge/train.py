"""판정 모델 학습. 이미지를 만드는 동안에만 돈다. 어느 피처와 분류기를 쓰는지는 model_config.yaml 이 정함.
피처의 셈은 서빙과 같은 app/model.py 의 values. 네 라벨 학습 줄은 fogmap/judge_compare.py train_examples 를 옮긴 것.

    python train.py --data <자료 폴더>/<hash8> --encoder <폴더> --out <폴더> [--git-sha 커밋]

- 순서: 기록 열기 → 자료 판 검사(prepare_exclude) → 학습 → 모델·카드 → 기록 닫기
- 나오는 것: stage.json(언제나) · model.json 과 card.json(끝 코드 0일 때만. 없으면 최종 이미지가 만들어지지 않음)
- 끝 코드: 0 학습함 · 1 학습 자료가 겹침 · 2 못 함(미준비, 해시 불일치, 오류)
- FOGMAP_MLFLOW_URI 가 있으면 학습 기록을 보냄. 학습 전에 열어서 실패한 판도 번호가 남음
"""
import argparse
import hashlib
import json
import math
import os
import platform
import sys
import tempfile
import time
import traceback
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
LABELS4 = ("used", "fit_alt", "unfit", "unknown")
LIGHTGBM = {"objective": "rank_xendcg", "bagging_freq": 1, "deterministic": True, "force_row_wise": True, "verbose": -1}  # 견준 설정 가운데 바꾸지 않는 것. 스레드 수가 달라도 같은 나무
CONFIG_KEYS = {"learner", "features", "seed", "blank", "params"}
OK, LEAK, HELD = 0, 1, 2


class TrainError(Exception):
    pass


class Once:
    """같은 글은 한 번만 벡터로 바꿈"""

    def __init__(self, encoder):
        self.encoder, self.ident, self.kept = encoder, encoder.ident, {}

    def encode(self, texts):
        import numpy as np
        new = [t for t in dict.fromkeys(texts) if t not in self.kept]
        if new:
            self.kept.update(zip(new, self.encoder.encode(new), strict=True))
        return np.stack([self.kept[t] for t in texts]) if texts else np.zeros((0, 384), dtype=np.float32)


def read_config(path):
    import yaml
    from app.model import FEATURES
    c = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(c, dict) or set(c) != CONFIG_KEYS:
        raise TrainError("model_config.yaml 의 칸이 정한 것과 다름")
    if not c["features"]:
        raise TrainError("model_config.yaml 의 features 가 비어 있음(Q64 의 답을 기다림)")
    if not isinstance(c["features"], list) or set(map(str, c["features"])) - set(FEATURES) or len(set(c["features"])) != len(c["features"]):
        raise TrainError(f"model_config.yaml 의 features 에 모르거나 두 번 적은 이름이 있음(있는 것: {', '.join(FEATURES)})")
    if c["learner"] not in LEARNERS:
        raise TrainError(f"모르는 분류기(아는 것: {', '.join(LEARNERS)})")
    want, p = LEARNERS[c["learner"]][1], c["params"]
    good = (type(c["seed"]) is int and c["seed"] >= 0 and type(c["blank"]) in (int, float) and 0 <= c["blank"] < 1
            and isinstance(p, dict) and set(p) == set(want)
            and all(type(p[k]) in ((int,) if t is int else (int, float)) and math.isfinite(p[k]) and (p[k] > 0 or k == "shrink" and p[k] == 0) for k, t in want.items())
            and p.get("shrink", 0) <= 1 and p.get("share", 1) <= 1)
    if not good:
        raise TrainError("model_config.yaml 의 값이 잘못됨")
    return c


def learned(pairs):
    """[(줄, 정답)]. '실제로 씀'은 양성, 근거가 약한 양성(모름)과 '조건에 맞는 대안'은 뺌, 나머지는 음성.
    only_record 는 너무 흔해 가르치지는 않고 쓴 기록으로만 세는 줄"""
    out = []
    for r in pairs:
        if r.get("label4") not in LABELS4 or r.get("label") not in (0, 1):
            raise TrainError("학습 줄의 라벨이 정한 값이 아님")
        if r.get("only_record"):
            continue
        if r["label4"] == "used":
            out.append((r, 1))
        elif r["label"] == 0 and r["label4"] != "fit_alt":
            out.append((r, 0))
    return out


def train_examples(pairs):
    return [(r["purpose"], r["candidate"], y) for r, y in learned(pairs)]


def recorded(pairs):
    """학습 짝 → 기록에 싣는 연구들 [(목적, 묶음, 달, 쓴 것, 그룹, 도메인)]. 나온 달을 모르는 연구는 먼저 나왔는지 알 수 없어 뺌.
    그룹: 저장소를 함께 쓰는 논문들의 번호. 한 그룹은 늘 한 묶음이라, 자기 묶음을 가리면 자기 그룹도 가려짐"""
    from app.model import name_key
    papers, homes, folds = {}, {}, {}
    for r in pairs:
        try:
            fold, month, group = r["fold"], r["month"], r["group"]
            p = papers.setdefault(r["paper"], (r["purpose"], fold, month, set(), group, r.get("domain", "")))
        except KeyError as e:
            raise TrainError(f"자료 판에 고른 피처의 칸이 없음: {e.args[0]}") from e
        if (p[0], p[1], p[2], p[4]) != (r["purpose"], fold, month, group):
            raise TrainError("같은 논문의 줄마다 목적, 묶음, 달, 그룹이 다름")
        if homes.setdefault(r["repo"].lower(), group) != group:
            raise TrainError("같은 저장소의 논문이 다른 그룹에 있음")
        if folds.setdefault(group, fold) != fold:
            raise TrainError("한 그룹의 논문이 다른 묶음에 있음")
        if r["label4"] == "used":
            p[3].add((r["kind"], name_key(r["candidate"])))
    kept = sorted((p for p in papers.values() if p[2] and p[3]), key=lambda p: p[0])  # 목적 글 차례: 같은 자료면 같은 모델
    if not kept:
        raise TrainError("쓴 기록이 없음")
    return kept


def make_record(pairs, encoder, features=()):
    """학습 짝 → (쓴 기록, 연구마다 묶음)"""
    from app.model import FROM_WORDS, Record, name_key, tags_of
    kept, said, words, desc = recorded(pairs), {}, bool(set(features) & set(FROM_WORDS)), "desc" in features
    for r in pairs if words or desc else ():
        key = r["kind"], name_key(r["candidate"])
        if "about" not in r:
            raise TrainError("자료 판에 고른 피처의 칸이 없음: about")
        if r["about"] or key not in said:  # 같은 후보의 설명이 어떤 줄에만 있으면 있는 것을 씀
            said[key] = r["candidate"], r["about"]
    told = {k: a for k, (_, a) in sorted(said.items()) if a} if desc else {}
    texts = sorted(set(told.values()))
    vec = dict(zip(texts, encoder.encode(texts), strict=True)) if texts else {}
    return Record([p[3] for p in kept], encoder.encode([p[0] for p in kept]), [p[2] for p in kept],
                  {k: tags_of(*v) for k, v in said.items()} if words else {}, {k: vec[a] for k, a in told.items()}, [p[5] for p in kept]), [p[1] for p in kept]


def taught_values(rows, record, folds, encoder, features, hidden=None):
    """학습 줄의 피처 값. 줄마다 자기 묶음을 뺀, 먼저 나온 연구만 봄(자신이 쓴 기록이 답을 알려 주지 않게).
    hidden: 함께 가릴 묶음 하나(check.py 가 validation 으로 떼어 둔 것)"""
    import numpy as np
    from app import model
    by = {}
    for i, r in enumerate(rows):
        by.setdefault((r["purpose"], r["fold"], r["month"]), []).append(i)
    names = {q: [rows[i]["candidate"] for i in at] for q, at in by.items()}
    texts = list(dict.fromkeys(t for q in by for t in model.texts_of(features, q[0], names[q])))
    vec, out = dict(zip(texts, encoder.encode(texts), strict=True)), np.empty((len(rows), len(features)))
    for (purpose, fold, month), at in by.items():
        now = model.month_number(month) if month else 0
        visible = [j for j, f in enumerate(folds) if f != fold and f != hidden and record.when[j] < now]
        out[at] = model.values(features, record, vec, purpose, names[purpose, fold, month], [rows[i]["kind"] for i in at], visible, now)
    return out


def blanked(v, features, share, seed):
    """가르칠 때만 이 비율만큼 일부러 '없음'으로 비움(처음 보는 후보에 버티게). 함께 없어지는 피처는 함께 비움"""
    import numpy as np
    from app.model import groups_of
    rng, out = np.random.default_rng(seed), v.copy()
    for g, at in groups_of(features):
        if g != "name":
            out[np.ix_(rng.random(len(v)) < share, at)] = np.nan
    return out


def balanced(y):
    """(정답, 줄마다의 무게). 쓴 것과 안 쓴 것의 무게 합을 같게"""
    import numpy as np
    y = np.asarray(y, dtype=np.float64)
    pos, neg = float(y.sum()), float(len(y) - y.sum())
    if pos == 0 or neg == 0:
        raise TrainError(f"학습 자료에 양성·음성이 다 있어야 함(양성 {int(pos)}, 음성 {int(neg)})")
    return y, np.where(y == 1, len(y) / (2 * pos), len(y) / (2 * neg))


def fit_logreg(x, y, cfg):
    """로지스틱 회귀(L2). 무게 준 손실의 합 + l2/2 × 계수 제곱합을 뉴턴법으로 줄임(절편은 누르지 않음). scikit-learn 의 C 는 1 / l2"""
    import numpy as np
    y, cw = balanced(y)
    a, w = np.hstack([x, np.ones((len(x), 1))]), np.zeros(x.shape[1] + 1)
    hold = np.array([cfg["l2"]] * x.shape[1] + [1e-9])

    def loss(w):
        z = a @ w
        return float((cw * (np.logaddexp(0, z) - y * z)).sum() + (hold * w * w).sum() / 2)
    now = first = loss(w)
    for step in range(1, 101):
        q = 1 / (1 + np.exp(-np.clip(a @ w, -30, 30)))
        move = np.linalg.solve((a * (cw * q * (1 - q))[:, None]).T @ a + np.diag(hold), a.T @ (cw * (q - y)) + hold * w)
        size = 1.0
        while (after := loss(w - size * move)) > now + 1e-9 * abs(now) and size > 1e-6:  # 지나쳤으면 절반만
            size /= 2
        w, before, now = w - size * move, now, after
        if abs(before - now) <= 1e-12 * max(1.0, abs(now)):
            break
    else:
        raise TrainError("로지스틱 회귀가 멈출 자리를 찾지 못함")
    return {"w": w[:-1], "b": w[-1]}, {"loss_first": first / len(y), "loss_last": now / len(y), "steps_done": step}


def fit_lda(x, y, cfg):
    """선형 판별 분석(LDA). 두 쪽의 평균이 가장 멀어지는 방향. scikit-learn 의 solver="lsqr", shrinkage=shrink 와 계수가 같음.
    절편은 두 쪽이 반반이라고 보고 정함(다른 분류기가 두 쪽의 무게를 같게 하는 것과 맞춤). 절편은 순서를 바꾸지 않음"""
    import numpy as np
    y, cw = balanced(y)
    sides, n = [x[y == t] for t in (0, 1)], x.shape[1]
    means, spread = [s.mean(0) for s in sides], np.zeros((n, n))
    for s, m in zip(sides, means):
        own = (s - m).T @ (s - m) / len(s)
        spread += len(s) / len(x) * ((1 - cfg["shrink"]) * own + cfg["shrink"] * np.trace(own) / n * np.eye(n))
    w = np.linalg.lstsq(spread, means[1] - means[0], rcond=None)[0]  # 늘 같던 칸의 계수는 0
    b = -float(w @ (means[0] + means[1])) / 2

    def loss(z):
        return float((cw * (np.logaddexp(0, z) - y * z)).mean())
    return {"w": w, "b": b}, {"loss_first": loss(np.zeros(len(x))), "loss_last": loss(x @ w + b), "steps_done": 1}


def fit_mlp(x, y, cfg):
    """처음 값과 섞는 순서만 다른 작은 신경망 cfg["nets"] 개. x 는 이미 평균 0, 표준편차 1"""
    got = [fit(x, y, {**cfg, "seed": cfg["seed"] + 100 * i}) for i in range(cfg["nets"])]
    # fit 은 스스로 다시 크기를 맞춤. 이미 맞춘 칸이라 거의 그대로지만, 서빙과 어긋나지 않게 첫 층에 녹여 넣음
    nets = [{**p, "w1": p["w1"] / sd[:, None], "b1": p["b1"] - (mu / sd) @ p["w1"]} for p, mu, sd, _ in got]
    return {"nets": nets}, {"loss_first": max(g[3]["loss_first"] for g in got), "loss_last": max(g[3]["loss_last"] for g in got), "steps_done": got[0][3]["steps_done"]}


def with_openmp():
    """LightGBM 이 쓰는 시스템 파일 libgomp.so.1 이 없으면(python:3.12-slim) scikit-learn 에 함께 들어 있는 같은 파일을 그 이름으로 이어 주고 파이썬을 한 번 다시 띄움.
    찾는 길(LD_LIBRARY_PATH)은 프로그램이 뜰 때만 읽혀서 다시 띄워야 함. Dockerfile 에 libgomp1 을 더하면 변화 종류가 mixed 가 되어 이 길을 씀"""
    import ctypes
    if sys.platform != "linux":
        return
    try:
        ctypes.CDLL("libgomp.so.1")
        return
    except OSError:
        found = [f.locate() for d in metadata.distributions(name="scikit-learn") for f in d.files or () if f.name.startswith("libgomp")]
    if not found or os.environ.get("FOGMAP_OPENMP"):  # 다시 띄웠는데도 없으면 그냥 둠: LightGBM 을 부를 때 오류가 나고 끝 코드 2 로 기록됨
        return
    folder = tempfile.mkdtemp(prefix="openmp")
    os.symlink(found[0], os.path.join(folder, "libgomp.so.1"))
    path = os.pathsep.join(filter(None, (folder, os.environ.get("LD_LIBRARY_PATH"))))
    sys.stdout.flush()
    os.execve(sys.executable, [sys.executable, *sys.argv], {**os.environ, "LD_LIBRARY_PATH": path, "FOGMAP_OPENMP": folder})


def flat_trees(trees, features, mu, sd):
    """LightGBM 의 나무들(dump_model 의 tree_info) → 마디를 한 줄로 이은 배열들. 나무는 피처의 원래 값으로 배웠으므로,
    경계를 columns 의 칸(평균 0, 표준편차 1로 맞춘 것)에서 견줄 수 있게 같은 평균과 표준편차로 옮김"""
    from app import model
    place, at = {}, 0  # 피처 → (값의 칸, '없음' 표시의 칸)
    for g, js in model.groups_of(features):
        flag, at = (None, at) if g == "name" else (at, at + 1)
        for j in js:
            place[j], at = (at, flag), at + 1
    out = {k: [] for k in ("col", "cut", "flag", "flag_cut", "gone_left", "left", "right", "value")}

    def put(node):
        i = len(out["col"])
        for v in out.values():
            v.append(0.0)
        out["left"][i] = out["right"][i] = i
        if "leaf_value" in node:
            out["value"][i] = node["leaf_value"]
            return i
        col, flag = place[node["split_feature"]]
        cut = (node["threshold"] - mu[col]) / sd[col]
        if -1e-30 < node["threshold"] < 0:  # 음수와 0 을 가르는 경계(-1e-35). 평균을 빼면 0 과 같은 수가 되므로 바로 아래 수로 내려 0 이 오른쪽으로 가게 함
            cut = math.nextafter(cut, -math.inf)
        out["col"][i], out["cut"][i] = col, min(max(cut, -1e30), 1e30)  # 결측만 가르는 마디의 경계는 1.8e308 이라 넘치지 않게 자름
        # 표시 칸은 0 아니면 1. 가르칠 때 결측이 없던 피처면 LightGBM 은 결측을 0 으로 봄
        out["flag"][i], out["flag_cut"][i] = (col, 1e30) if flag is None else (flag, (0.5 - mu[flag]) / sd[flag])
        out["gone_left"][i] = float(node["default_left"] if node["missing_type"] == "NaN" else 0.0 <= node["threshold"])
        out["left"][i], out["right"][i] = put(node["left_child"]), put(node["right_child"])
        return i
    root = [put(t["tree_structure"]) for t in trees]
    return {**out, "root": root}


def fit_lgbm(x, y, cfg):
    """LightGBM 의 순서 매기기(XE-NDCG). 질문(논문과 종류)이 한 묶음이고, 피처의 원래 값을 결측 그대로 넣음. 견준 코드(eval/judge_candidates/candidate.py 의 fit)와 같은 셈.
    나온 점수는 질문 안의 차례만 뜻하므로, 마지막에 로지스틱 회귀 한 칸으로 0~1 의 확신도에 맞춤(곱하기와 더하기뿐이라 차례는 그대로)"""
    import lightgbm
    import numpy as np
    from app import model
    if cfg["asks"] is None:
        raise TrainError("lgbm 은 줄마다 어느 질문인지가 있어야 함")
    ask = np.unique([f"{paper}|{kind}" for paper, kind in cfg["asks"]], return_inverse=True)[1]
    order = np.argsort(ask, kind="stable")
    data = lightgbm.Dataset(cfg["raw"][order], np.asarray(y)[order], group=np.bincount(ask))
    booster = lightgbm.train({**LIGHTGBM, "learning_rate": cfg["learning_rate"], "num_leaves": cfg["leaves"], "min_data_in_leaf": cfg["least"], "lambda_l2": cfg["l2"],
                              "bagging_fraction": cfg["share"], "seed": cfg["seed"], "num_threads": min(4, os.cpu_count() or 1)}, data, num_boost_round=cfg["trees"])
    p = {k: np.array(v, dtype=np.float64) for k, v in flat_trees(booster.dump_model()["tree_info"], cfg["features"], cfg["mu"], cfg["sd"]).items()}
    s = model.score_trees(x, p)
    if not s.std() > 1e-9:
        raise TrainError("나무가 아무것도 가르지 못함(학습 줄이 너무 적음)")
    line, info = fit_logreg(((s - s.mean()) / s.std())[:, None], y, {"l2": 1.0})
    if not line["w"][0] > 0:
        raise TrainError("배운 점수가 정답과 거꾸로 감")
    # 여섯 자리로 자름: 로지스틱 회귀의 끝자리는 스레드 수에 따라 달라서, 그대로 쓰면 같은 자료에서 다른 모델 파일이 나옴
    size = float(f"{line['w'][0] / s.std():.6g}")
    shift = float(f"{line['b'] - size * s.mean():.6g}")
    p["value"] = p["value"] * size
    p["value"][p["left"] == np.arange(len(p["left"]))] += shift / len(p["root"])  # 더하기는 나무마다 똑같이 나눔
    return p, {**info, "steps_done": cfg["trees"]}


# 분류기를 갈아 끼우는 자리: 이름 → (배우는 셈, params 의 칸과 꼴). 점수 내는 셈은 app/model.py 의 SCORES 에 같은 이름으로
LEARNERS = {
    "logreg": (fit_logreg, {"l2": float}),
    "lda": (fit_lda, {"shrink": float}),
    "mlp": (fit_mlp, {"nets": int, "hidden": int, "epochs": int, "batch": int, "learning_rate": float, "l2": float}),
    "lgbm": (fit_lgbm, {"trees": int, "learning_rate": float, "leaves": int, "least": int, "l2": float, "share": float}),
}


def asks_of(rows):
    """줄마다 어느 질문의 것인가: (논문, 종류)"""
    return [(r["paper"], r["kind"]) for r in rows]


def fit_table(v, y, cfg, asks=None):
    """피처 값과 타깃 → (계수들, 평균, 표준편차, 기록). 평균과 표준편차는 받은 줄에서만 셈. asks: 줄마다의 질문(순서를 배우는 분류기만 씀)"""
    import numpy as np
    from app import model
    raw = blanked(v, cfg["features"], cfg["blank"], cfg["seed"])
    x = model.columns(cfg["features"], raw)
    mu, sd = x.mean(0), x.std(0)
    sd = np.where(sd < 1e-3, 1.0, sd)  # 늘 같던 칸이 쓰일 때 달라져도 점수가 튀지 않게
    params, info = LEARNERS[cfg["learner"]][0]((x - mu) / sd, y, {**cfg["params"], "seed": cfg["seed"], "raw": raw, "asks": asks, "features": cfg["features"], "mu": mu, "sd": sd})
    return params, mu, sd, info


def teach(pairs, encoder, cfg):
    """학습 짝 → (모델 파일의 바이트, 기록). 설정 하나로 피처와 분류기가 정해짐"""
    import numpy as np
    from app import model
    t0, rows, features, encoder = time.perf_counter(), learned(pairs), cfg["features"], encoder if isinstance(encoder, Once) else Once(encoder)
    if not rows:
        raise TrainError("학습 줄이 없음")
    lines, y = [r for r, _ in rows], [t for _, t in rows]
    record, folds = make_record(pairs, encoder, features)
    v = taught_values(lines, record, folds, encoder, features)
    t1 = time.perf_counter()
    params, mu, sd, info = fit_table(v, y, cfg, asks_of(lines))
    data = model.model_bytes(cfg["learner"], features, params, mu, sd, encoder.ident, record)
    t2 = time.perf_counter()
    info.update(positives=sum(y), negatives=len(y) - sum(y), record_papers=len(record.used), embed_seconds=round(t1 - t0, 2),
                fit_seconds=round(t2 - t1, 2), train_seconds=round(t2 - t0, 2))
    info.update({f"missing_{f}": round(float(np.isnan(v[:, j]).mean()), 4) for j, f in enumerate(features)})
    return data, info


def fit(x, y, cfg):
    """계급 가중 작은 신경망(가운데 한 층), Adam, 작은 묶음. 돌려줌: (숫자들, mu, sd, 기록).
    셈은 numpy 만. scikit-learn MLPClassifier 와 같은 식이고 l2 는 그쪽 alpha / 묶음 크기(#279 에서 견준 것이 그쪽)"""
    import numpy as np
    from app.model import forward
    y = np.asarray(y, dtype=np.float32)
    pos, neg = float(y.sum()), float(len(y) - y.sum())
    if pos == 0 or neg == 0:
        raise TrainError(f"학습 자료에 양성·음성이 다 있어야 함(양성 {int(pos)}, 음성 {int(neg)})")
    mu, sd = x.mean(0), x.std(0)
    sd = np.where(sd < 1e-3, 1.0, sd + 1e-6)  # 늘 같던 칸이 쓰일 때 달라져도 점수가 튀지 않게
    x = ((x - mu) / sd).astype(np.float32)
    cw = np.where(y == 1, len(y) / (2 * pos), len(y) / (2 * neg)).astype(np.float32)
    rng, n_in, n_mid = np.random.default_rng(cfg["seed"]), x.shape[1], cfg["hidden"]

    def start(a, b, size):
        r = math.sqrt(6 / (a + b))
        return rng.uniform(-r, r, size).astype(np.float32)
    p = {"w1": start(n_in, n_mid, (n_in, n_mid)), "b1": start(n_in, n_mid, n_mid), "w2": start(n_mid, 1, n_mid),
         "b2": start(n_mid, 1, ())}

    def loss_of():
        z = forward(x, p)[1]
        return float((cw * (np.logaddexp(0, z) - y * z)).mean())
    m, v = ({k: np.zeros_like(a) for k, a in p.items()} for _ in range(2))
    first, t, size = loss_of(), 0, cfg["batch"]
    for _ in range(cfg["epochs"]):
        order = rng.permutation(len(y))
        for at in range(0, len(y), size):
            i = order[at:at + size]
            h, z = forward(x[i], p)
            d = (1 / (1 + np.exp(-np.clip(z, -30, 30))) - y[i]) * cw[i] / len(i)
            back = np.outer(d, p["w2"]) * (h > 0)
            g = {"w1": x[i].T @ back + cfg["l2"] * p["w1"], "b1": back.sum(0), "w2": h.T @ d + cfg["l2"] * p["w2"], "b2": d.sum()}
            t += 1
            lr = cfg["learning_rate"] * math.sqrt(1 - 0.999 ** t) / (1 - 0.9 ** t)
            for k in p:
                m[k] = 0.9 * m[k] + 0.1 * g[k]
                v[k] = 0.999 * v[k] + 0.001 * g[k] ** 2
                p[k] = (p[k] - lr * m[k] / (np.sqrt(v[k]) + 1e-8)).astype(np.float32)
    last = loss_of()
    if not (all(np.isfinite(a).all() for a in p.values()) and math.isfinite(last)):
        raise TrainError("학습이 발산함")
    return p, mu, sd, {"positives": int(pos), "negatives": int(neg), "loss_first": first, "loss_last": last, "steps_done": t}


class Tracker:
    """MLflow 학습 기록. 주소가 없으면 아무것도 하지 않음"""

    def __init__(self, uri):
        self.run_id = self.client = None
        if uri:
            os.environ.setdefault("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "2")
            from mlflow import MlflowClient
            self.client = MlflowClient(uri)
            exp = self.client.get_experiment_by_name("fogmap-judge")
            exp_id = exp.experiment_id if exp else self.client.create_experiment("fogmap-judge")
            self.run_id = self.client.create_run(exp_id).info.run_id

    def log(self, params, metrics, files):
        if self.client:
            for k, v in params.items():
                self.client.log_param(self.run_id, k, v)
            for k, v in metrics.items():
                self.client.log_metric(self.run_id, k, v)
            for f in files:
                self.client.log_artifact(self.run_id, str(f))

    def close(self, ok):
        if self.client:
            self.client.set_terminated(self.run_id, "FINISHED" if ok else "FAILED")


def lib_versions():
    return {"python": platform.python_version(), **{p: metadata.version(p) for p in ("numpy", "onnxruntime", "tokenizers", "lightgbm")}}


def build(a, stage, tracker, encoder):
    """학습까지. 돌려줌: 끝 코드. stage 에 잰 것을 채워 감"""
    import prepare_exclude
    import yaml
    from app import examples, model
    gate = Path(a.gate).read_bytes()
    stage["gate_spec_sha"] = hashlib.sha256(gate).hexdigest()
    cfg = read_config(a.config)
    stage["seed"] = cfg["seed"]
    pack = prepare_exclude.check(a.data, yaml.safe_load(gate)["devset_sha256"])
    stage.update(data_hash=pack.data_hash, devset_sha=pack.devset_sha, pairs_sha=pack.pairs_sha, leak_overlap=pack.leak_overlap, reasons=pack.reasons)
    if pack.code != OK:
        return pack.code
    if encoder is None:
        from app.encoder import E5Small
        encoder = E5Small(a.encoder, workers=os.cpu_count() or 1)
    data, info = teach(pack.pairs, encoder, cfg)
    stage["train_seconds"] = info["train_seconds"]  # 관문 ④. 임베딩도 넣음: 빌드에서 실제로 걸리는 시간
    predictor = model.Predictor(data, encoder)
    names, kinds = [c["name"] for c in examples.CANDIDATES], [c["kind"] for c in examples.CANDIDATES]
    stage.update(model_sha256=hashlib.sha256(data).hexdigest(), model_version=predictor.version)
    card = {k: stage[k] for k in ("model_version", "model_sha256", "data_hash", "devset_sha", "pairs_sha", "gate_spec_sha", "git_sha",
                                  "source_commit", "mlflow_run_id", "leak_overlap", "seed", "lib_versions", "train_seconds")}
    card.update(params=cfg, metrics=info, encoder=encoder.ident,
                examples=[{"purpose": examples.PURPOSE, "candidate": c, "confidence": s}
                          for c, s in zip(examples.CANDIDATES, predictor.confidence(examples.PURPOSE, names, kinds))])
    out = Path(a.out)
    (out / "model.json").write_bytes(data)
    write_json(out / "card.json", card)
    tracker.log({"learner": cfg["learner"], "features": ",".join(cfg["features"]), "seed": cfg["seed"], "blank": cfg["blank"], **cfg["params"], "data_hash": pack.data_hash, "devset_sha": pack.devset_sha, "git_sha": stage["git_sha"]},
                info, [out / "model.json", out / "card.json"])
    return OK


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def run(a, encoder=None):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in ("model.json", "card.json"):
        (out / name).unlink(missing_ok=True)
    stage = {"stage_reached": "train", "exit_code": HELD, "reasons": [], "leak_overlap": None, "mlflow_run_id": None,
             "git_sha": a.git_sha}
    tracker = None
    try:
        stage.update(source_commit=(HERE / "SOURCE_COMMIT").read_text().strip(), lib_versions=lib_versions())
        tracker = Tracker(os.environ.get("FOGMAP_MLFLOW_URI"))
        stage["mlflow_run_id"] = tracker.run_id
        code = build(a, stage, tracker, encoder)
        tracker.close(code == OK)
    except Exception as e:  # 파이썬 기본 끝 코드 1 은 '탈락'이라 오류는 모두 2 로
        code = HELD
        # 다른 라이브러리의 오류 글에는 주소·자료가 섞일 수 있어 종류만 남김
        stage["reasons"] = [*stage["reasons"], str(e) if isinstance(e, TrainError) else f"학습 오류: {type(e).__name__}"]
        last = traceback.extract_tb(e.__traceback__)[-1]
        print(f"오류 자리: {Path(last.filename).name}:{last.lineno}", file=sys.stderr)
        for name in ("model.json", "card.json"):
            (out / name).unlink(missing_ok=True)
        if tracker:
            try:
                tracker.close(False)
            except Exception:
                stage["reasons"].append("학습 기록을 닫지 못함")
    stage["exit_code"] = code
    stage["cells"] = {"leak": {OK: "pass", LEAK: "fail"}.get(code) or
                      ("pass" if stage["leak_overlap"] == 0 else "not_measured")}
    write_json(out / "stage.json", stage)
    print(json.dumps({k: stage.get(k) for k in ("exit_code", "reasons", "leak_overlap", "train_seconds", "model_version")},
                     ensure_ascii=False))
    return code


def parse(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--encoder", default="/encoder")
    ap.add_argument("--gate", default=str(HERE / "gate.yaml"))
    ap.add_argument("--config", default=str(HERE / "model_config.yaml"))
    ap.add_argument("--git-sha", default="unknown")
    return ap.parse_args(argv)


if __name__ == "__main__":
    with_openmp()
    sys.exit(run(parse()))
