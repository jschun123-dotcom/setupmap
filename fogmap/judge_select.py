"""판정 모델 고르기(이슈 #279): 분류기 여섯, 임베딩 넷, 재순위 모델, 자료 양을 학습 자료 안쪽 검증으로 견줌.

고르는 규칙은 이슈 #279 댓글(돌리기 전에 적음). 고정 비교 묶음은 final 에서만 읽음.

    python -m fogmap.judge_select splits --data 자료판 --repos R1 R2 --work W              # 안쪽 묶음 다섯(judge_hard, 결정 065)
    python -m fogmap.judge_select embed  --work W --encoder e5-small --model-dir M         # 글 → 벡터(+ 걸린 시간)
    python -m fogmap.judge_select fit    --work W --encoder e5-small --clf logreg [--train matched] [--frac 0.5]
    python -m fogmap.judge_select table  --work W --base e5-small.logreg [--names ...]      # 점수·차이 표
    python -m fogmap.judge_select rules  --work W                                           # 고정 비교 묶음에서 단순 규칙만
    python -m fogmap.judge_select final  --work W --names a b                                # 고른 것과 지금 것만 한 번

학습 줄(--train)
- four: 지금 서비스 그대로(네 라벨, 논문·키워드는 언제나 틀린 답)   - nopaper: four 에서 논문·키워드를 뺌
- matched: 같은 종류끼리 짝지음(judge_hard.matched_rows)             - inferred: matched 에 인용·키워드 짝을 정답·오답으로 더함

- W 는 커밋하지 않는 폴더(자료 내용이 들어 있음). 결과 JSON(W/res)에는 저장소 이름 대신 번호만 남김
- 필요한 것: numpy, scikit-learn, onnxruntime, tokenizers<1
- 스레드는 부르는 쪽이 OMP_NUM_THREADS 로 묶음
"""
import argparse
import itertools
import json
import math
import os
import random
import sys
import time
from pathlib import Path

from fogmap import judge_compare as jc
from fogmap import judge_grow as jg
from fogmap import judge_hard as jh
from fogmap import judge_pack as jp

SEEDS = (1, 2, 3, 4, 5)
KS = (3, 5, 10)
FIRST, SECOND = 3, 5  # 첫째·둘째 숫자(이슈 #279: 단순 규칙 점수만 보고 정함)
TRAINS = ("matched", "four", "nopaper", "inferred", "clean", "linked", "grown")
RULES = ("random", "kindonly", "popular", "overlap")  # 학습 없이 후보만 보고 매기는 규칙
BOOT_N, BOOT_SEED, INTERVAL = 2000, 0, 0.99

# 분류기마다 설정 여덟. 앞에 있을수록 단순함(동점이면 앞의 것)
GRIDS = {
    "logreg": [{"C": c} for c in (1e-5, 3e-5, 1e-4, 3e-4, 1e-3, 1e-2, 1e-1, 1.0)],
    "linsvm": [{"C": c} for c in (1e-6, 3e-6, 1e-5, 3e-5, 1e-4, 1e-3, 1e-2, 1e-1)],
    "forest": [{"max_depth": d, "min_samples_leaf": m, "max_features": f}
               for d, m, f in itertools.product((12, None), (5, 1), ("sqrt", 0.05))],
    "boost": [{"max_iter": n, "max_leaf_nodes": m, "learning_rate": r}
              for n, m, r in itertools.product((150, 300), (7, 31), (0.05, 0.1))],
    "mlp": [{"hidden_layer_sizes": (h,), "alpha": a, "max_iter": n}
            for h, a, n in itertools.product((16, 64), (100.0, 10.0), (15, 40))],
    "nb": [{"var_smoothing": v} for v in (100.0, 10.0, 3.0, 1.0, 0.3, 0.1, 1e-2, 1e-4)],
    "service": [{"hidden": 64, "epochs": 40, "batch": 256, "learning_rate": 0.001, "l2": a / 256} for a in (3.0, 10.0, 30.0)],
    "wide": [{"hidden": h, "epochs": n, "batch": 256, "learning_rate": 0.001, "l2": b / 256, "many": 3}
             for h, n, b in itertools.product((64, 256), (10, 30), (1.0, 5.0))],  # 신경망 셋의 평균
    "now": [{}],   # 지금 서비스 학습기(학습률 0.1, 100걸음, l2 0.001)
    "cos": [{}],   # 학습 없는 코사인
    "random": [{}],
}
GRIDS.update({k: [{}] for k in RULES})
GRIDS["candonly"] = GRIDS["logreg"]  # 대조: 목적을 보지 않고 후보 글의 벡터만 보는 로지스틱


# ---------- 재기 ----------

def misses(scores, good, k):
    """점수 → 상위 k 에서 놓친 비율. 같은 점수면 넣은 순서"""
    order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
    return jc.miss_rate(order, good, k)


def extras(scores, good, k):
    """보조 지표(고르는 데 쓰지 않음, 결정 065): 위에서 k 개를 '쓴다'로 보았을 때의 precision · F1 · accuracy"""
    top = set(sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:k])
    hit = len(top & good)
    return {"precision": hit / k, "f1": 2 * hit / (k + len(good)), "accuracy": 1 - (len(top) + len(good) - 2 * hit) / len(scores)}


def same_kind_right(scores, cands):
    """같은 종류끼리만 짝지었을 때 '실제로 씀'을 위에 둔 비율(반반이면 0.5). 종류만 보고 맞힌 몫을 뺀 보충 숫자. 짝이 없으면 None"""
    hit = [1.0 if a > b else 0.5 if a == b else 0.0
           for a, x in zip(scores, cands) if x["label4"] == "used"
           for b, y in zip(scores, cands) if y["label4"] != "used" and y["kind"] == x["kind"]]
    return sum(hit) / len(hit) if hit else None


def cluster_ci(rows, n=BOOT_N, seed=BOOT_SEED, interval=INTERVAL):
    """[(저장소, 값)] 평균의 붓스트랩 구간. 여러 씨앗에 나온 같은 저장소는 한 덩어리로 뽑음"""
    by = {}
    for g, v in rows:
        by.setdefault(g, []).append(v)
    sums = [(sum(v), len(v)) for _, v in sorted(by.items())]
    rng, means = random.Random(seed), []
    for _ in range(n):
        pick = [sums[rng.randrange(len(sums))] for _ in sums]
        means.append(sum(s for s, _ in pick) / sum(c for _, c in pick))
    means.sort()
    tail = (1 - interval) / 2
    return means[int(tail * n)], means[int(math.ceil((1 - tail) * n)) - 1]


def pick_config(res, hold):
    """hold 를 뺀 씨앗들의 평균 놓침@첫째, @둘째 가 가장 낮은 설정 번호. 같으면 앞의 것"""
    def key(i):
        rows = [r for s, by in res[i].items() if s != hold for r in by]
        return tuple(round(sum(r[f"m{k}"] for r in rows) / len(rows), 9) for k in (FIRST, SECOND)) + (i,)
    return min(range(len(res)), key=key)


def nested(res):
    """씨앗마다 나머지 씨앗에서 고른 설정의 줄. res[설정 번호][씨앗] = [{repo, m5, m10}]"""
    out = []
    for s in res[0]:
        i = pick_config(res, s) if len(res) > 1 else 0
        out += [dict(r, seed=s) for r in res[i][s]]
    return out


def verdict(d1, d2):
    """기준과의 차이 구간 둘(첫째, 둘째 숫자) → 뚜렷이 나음 · 뚜렷이 나쁨 · 갈림 · 뚜렷하지 않음 (낮을수록 좋음)"""
    better, worse = any(hi < 0 for _, hi in (d1, d2)), any(lo > 0 for lo, _ in (d1, d2))
    return {(1, 0): "뚜렷이 나음", (0, 1): "뚜렷이 나쁨", (1, 1): "갈림"}.get((int(better), int(worse)), "뚜렷하지 않음")


def keep_repos(repos, frac, seed):
    """저장소를 비율만큼. 작은 비율은 큰 비율의 부분집합"""
    gs = sorted(repos)
    random.Random(seed).shuffle(gs)
    return set(gs[:max(1, math.ceil(frac * len(gs)))])


# ---------- 학습 ----------

def features(np, vecs, at, rows, cand_only=False):
    if cand_only:
        return vecs[[at[r["candidate"]] for r in rows]].astype(np.float64)
    p, c = vecs[[at[r["purpose"]] for r in rows]], vecs[[at[r["candidate"]] for r in rows]]
    return np.hstack([p * c, np.abs(p - c), (p * c).sum(1, keepdims=True)]).astype(np.float64)


def word_overlap(name, purpose):
    """이름의 낱말이 목적 글에 든 비율(주소는 뗌)"""
    w = jh.words(jc.cand_name(name))
    return len(w & jh.words(purpose)) / max(len(w), 1)


def make_model(clf, cfg, seed, jobs):
    from sklearn import ensemble, linear_model, naive_bayes, neural_network, svm
    if clf in ("logreg", "candonly"):
        return linear_model.LogisticRegression(max_iter=300, **cfg)
    if clf == "linsvm":
        return svm.LinearSVC(dual=False, max_iter=2000, **cfg)
    if clf == "forest":
        return ensemble.RandomForestClassifier(200, random_state=seed, n_jobs=jobs, **cfg)
    if clf == "boost":
        return ensemble.HistGradientBoostingClassifier(random_state=seed, early_stopping=False, max_features=0.1, **cfg)
    if clf == "mlp":
        return neural_network.MLPClassifier(random_state=seed, batch_size=256, **cfg)
    if clf == "nb":
        return naive_bayes.GaussianNB(**cfg)
    raise SystemExit(f"모르는 분류기: {clf}")


def fit_predict(np, clf, cfg, seed, jobs, x, y, xt):
    """돌려줌: (점수들, 학습 초, 모델 바이트 수)"""
    import pickle
    import warnings
    y = np.asarray(y)
    t0 = time.perf_counter()
    if clf == "cos":
        return xt[:, -1], 0.0, 0
    if clf == "random":
        return np.random.default_rng(seed).random(len(xt)), 0.0, 0
    if clf in ("service", "wide"):  # 서비스 학습기 그대로(service/judge/train.py)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service/judge"))
        import train as service
        from app import model
        many = cfg.get("many", 1)
        z = 0
        for i in range(many):
            p, mu, sd, _ = service.fit(x, y, {**cfg, "seed": seed + 100 * i})
            z = z + model.forward((xt - mu) / sd, p)[1] / many
        return z, time.perf_counter() - t0, many * sum(v.nbytes for v in p.values())
    if clf == "now":
        from fogmap import judge_baseline as jb

        class Ready:  # 특징을 이미 만들었으므로 EmbedLearner 의 셈만 씀
            pass
        old, jb._pair_features = jb._pair_features, lambda _np, _enc, ex: _np.stack([e["x"] for e in ex])
        try:
            m = jb.EmbedLearner(Ready()).fit([{"x": a, "label": int(b)} for a, b in zip(x, y)])
        finally:
            jb._pair_features = old
        sec = time.perf_counter() - t0
        return ((xt - m.mu) / m.sd) @ m.w + m.b, sec, 8 * (3 * len(m.w) + 1)
    mu, sd = x.mean(0), x.std(0) + 1e-6
    w = np.where(y == 1, len(y) / (2 * y.sum()), len(y) / (2 * (len(y) - y.sum())))
    m = make_model(clf, cfg, seed, jobs)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m.fit((x - mu) / sd, y, sample_weight=w)
    sec = time.perf_counter() - t0
    xt = (xt - mu) / sd
    s = m.decision_function(xt) if hasattr(m, "decision_function") else (
        m._joint_log_likelihood(xt) @ np.array([-1.0, 1.0]) if clf == "nb" else m.predict_proba(xt)[:, 1])
    return s, sec, len(pickle.dumps(m))


# ---------- 명령 ----------

def read_splits(work, name="splits.json"):
    return json.loads((Path(work) / name).read_text(encoding="utf-8"))


def cmd_splits(a):
    rows, final = jc._read_jsonl(Path(a.data) / "pairs.jsonl"), jc._read_jsonl(Path(a.data) / "devset.jsonl")
    kw = jc.repo_keywords(a.repos)

    grown = jc._read_jsonl(a.grow) if a.grow else []

    def grow(dev, train, seed):
        """늘린 자료(judge_grow)로 짝지은 학습 줄. 비교 묶음의 저장소·같은 목적·같은 논문은 뺌"""
        held = {e["repo"].lower() for e in dev}
        new, _, _ = jp.split_leaks([r for r in grown if not held & set(r["repos"])], {"sources": {"devset": {"ids": sorted(held)}}}, dev)
        old = [r for r in train if r["kind"] in jh.KINDS and r["label"] == 1 and jg.keep_name(jc.bare_name(r["candidate"]))]
        have = {jp.paper_title(r["purpose"]) for r in new}
        old = [r for r in old if jp.paper_title(r["purpose"]) not in have]  # 같은 논문은 늘린 쪽 것으로
        linked = {jp.paper_title(r["purpose"]) for r in new if r["linked"]}
        topic = kw | {r["repo"]: r["keyword"] for r in new}
        sets = {"clean": [r for r in train if jg.keep_name(jc.bare_name(r["candidate"]))],
                "linked": old + [r for r in new if jp.paper_title(r["purpose"]) in linked], "grown": old + new}
        return {k: jh.matched_rows(v, topic, seed, quick=True) for k, v in sets.items()}

    def one(dev, train, seed):
        got = {"matched": jh.matched_rows(train, kw, seed), "four": jc.train_examples(train, four=True),
                                      "nopaper": [r for r in jc.train_examples(train, four=True) if r["kind"] in jh.KINDS],
                                      "inferred": jh.matched_rows(train, kw, seed) + [
                                          r for r in jc.train_examples(train) if r["kind"] not in jh.KINDS]}
        if grown:
            got |= grow(dev, train, seed)
        bare = [jh.strip_urls(v, dev) for v in got.values()]
        return {"dev": bare[0][1], "train": {k: v[0] for k, v in zip(got, bare)},
                "count": {"|".join(k): v for k, v in jh.Usage(train).count.items()}}
    out = {}
    for s in SEEDS:
        dev, train, info = jh.make_bundle(rows, kw, jh.INNER, seed=s)
        out[s] = one(dev, train, s)
        print(s, info, {k: len(v) for k, v in out[s]["train"].items()})
    w = Path(a.work)
    w.mkdir(parents=True, exist_ok=True)
    texts = {t for r in rows for t in (r["purpose"], jc.bare_name(r["candidate"]))}
    texts |= {t for e in final for t in (e["purpose"], *(jc.bare_name(c["text"]) for c in e["candidates"]))}
    texts |= {t for sp in out.values() for v in sp["train"].values() for r in v for t in (r["purpose"], r["candidate"])}
    for name, obj in (("splits", out), ("final", {"0": one(final, rows, 0)}), ("texts", sorted(texts))):
        (w / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def all_texts(work):
    return json.loads((Path(work) / "texts.json").read_text(encoding="utf-8"))


def cmd_embed(a):
    import numpy as np
    from fogmap.judge_encoders import load
    texts = all_texts(a.work)
    enc, old = load(a.encoder, a.model_dir, workers=a.jobs), {}
    if a.reuse:  # 앞서 센 같은 글(목적)은 다시 세지 않음
        old = dict(zip(all_texts(a.reuse), np.load(Path(a.reuse) / f"emb.{a.encoder}.npz")["v"]))
    new = [t for t in texts if t not in old]
    t0 = time.perf_counter()
    old.update(zip(new, enc.encode(new)))
    sec = time.perf_counter() - t0
    v = np.stack([old[t] for t in texts])
    np.savez(Path(a.work) / f"emb.{a.encoder}.npz", v=v.astype(np.float32))
    (Path(a.work) / f"emb.{a.encoder}.json").write_text(json.dumps({"seconds": sec, "texts": len(new), "dim": v.shape[1]}))
    print(a.encoder, v.shape, round(sec, 1), "초")


def train_rows(sp, mode, frac, seed):
    rows = sp["train"][mode]
    if frac < 1:
        keep = keep_repos({r["group"] for r in rows}, frac, seed)
        rows = [r for r in rows if r["group"] in keep]
    return rows


def rule_scores(name, sp, seed):
    """학습 없는 규칙. 이름 열쇠는 judge_compare.cand_name"""
    out = []
    for e in sp["dev"]:
        count, rng = sp["count"], random.Random(f"{seed}:{e['repo']}")
        for c in e["candidates"]:
            n = jc.cand_name(c["text"])
            out.append({"random": rng.random(), "kindonly": float(c["kind"] not in ("paper", "keyword")),
                        "popular": count.get(f"{c['kind']}|{e['domain']}", {}).get(n, 0),
                        "overlap": word_overlap(n, e["purpose"])}[name])
    return out


def run_split(np, sp, seed, clf, configs, mode, frac, jobs, vecs, at, lexical=False):
    """묶음 하나 → 설정마다 (점수 줄, 학습 초, 모델 바이트), 학습 줄 수"""
    if clf in RULES:
        return [(score_rows(sp["dev"], rule_scores(clf, sp, seed)), 0.0, 0)], 0
    rows, only = train_rows(sp, mode, frac, seed), clf == "candonly"
    test = [{"purpose": e["purpose"], "candidate": c["text"]} for e in sp["dev"] for c in e["candidates"]]
    x, xt = features(np, vecs, at, rows, only), features(np, vecs, at, test, only)
    if lexical:  # 낱말 겹침을 특징 한 칸으로 더함(고정 비교 묶음을 연 뒤의 보충, 안쪽 검증만)
        x, xt = (np.hstack([m, [[word_overlap(r["candidate"], r["purpose"])] for r in rs]]) for m, rs in ((x, rows), (xt, test)))
    out = []
    for cfg in configs:
        sc, sec, size = fit_predict(np, clf, cfg, seed, jobs, x, [r["label"] for r in rows], xt)
        out.append((score_rows(sp["dev"], sc), sec, size))
    return out, len(rows)


def load_vecs(np, a, encoder):
    return np.load(Path(a.work) / f"emb.{encoder}.npz")["v"], {t: i for i, t in enumerate(all_texts(a.work))}


def cmd_fit(a):
    import numpy as np
    vecs, at = load_vecs(np, a, a.encoder)
    grid, got, n = GRIDS[a.clf], {}, []
    for s, sp in read_splits(a.work).items():
        got[s], k = run_split(np, sp, int(s), a.clf, grid, a.train, a.frac, a.jobs, vecs, at, a.lexical)
        n.append(k)
    g = range(len(grid))
    save(a.work, f"{a.encoder}.{a.clf}{a.tag}", [{s: got[s][i][0] for s in got} for i in g], grid,
         [[got[s][i][1] for s in got] for i in g], [[got[s][i][2] for s in got] for i in g], n)


def score_rows(dev, sc):
    import hashlib
    out, j = [], 0
    for e in dev:
        c = e["candidates"]
        good = {i for i, x in enumerate(c) if x["label4"] == "used"}
        plain = {i for i in good if jc.cand_name(c[i].get("name") or c[i]["text"]) not in e["purpose"].lower()}  # 이름이 목적에 안 적힌 정답
        part = [float(v) for v in sc[j:j + len(c)]]
        j += len(part)
        if good:
            out.append({"repo": hashlib.sha256(e["repo"].lower().encode()).hexdigest()[:10], "kind": f"{c[0]['kind']}·{e['domain']}",
                        **{f"m{k}": misses(part, good, k) for k in KS}, "plain": misses(part, plain, FIRST),
                        "auc": same_kind_right(part, c), **extras(part, good, FIRST)})
    return out


def save(work, name, res, grid, secs, sizes, n):
    d = Path(work) / "res"
    d.mkdir(exist_ok=True)
    (d / f"{name}.json").write_text(json.dumps({"name": name, "grid": [str(g) for g in grid], "res": res, "seconds": secs,
                                                "bytes": sizes, "train_rows": n}), encoding="utf-8")
    print(name, "끝")


def mean(v):
    return sum(v) / len(v)


def pct(v, sign=False, interval=INTERVAL):
    """[(저장소, 값)] → '평균% (구간)'. 값이 None 인 줄은 뺌"""
    v = [(g, x) for g, x in v if x is not None]
    if not v:
        return "-"
    lo, hi = cluster_ci(v, interval=interval)
    f = "{:+.1f}" if sign else "{:.1f}"
    return " ".join([f.format(100 * mean([x for _, x in v])), "(" + "~".join(f.format(100 * x) for x in (lo, hi)) + ")"])


def cmd_table(a):
    d = Path(a.work) / "res"
    names = a.names or sorted(p.stem for p in d.glob("*.json"))
    if "/" in a.base:  # 다른 작업 폴더의 결과를 기준으로
        bfile = Path(a.base + ".json")
    else:
        bfile = d / f"{a.base}.json"
    base = {(r["seed"], r["repo"]): r for r in nested(json.loads(bfile.read_text())["res"])}
    print(f"| 이름 | @{FIRST} | @{SECOND} | @10 | 차이@{FIRST} | 차이@{SECOND} | 판단 | 이름 안 적힌 정답 @{FIRST} | precision | F1 | accuracy | roc_auc | 설정 | 학습 초 | KB | 학습 줄 |")
    print("|" + "---|" * 16)
    for name in names:
        j = json.loads((d / f"{name}.json").read_text())
        rows = nested(j["res"])
        best = pick_config(j["res"], None)
        dv = {k: [(r["repo"], r[f"m{k}"] - base[r["seed"], r["repo"]][f"m{k}"]) for r in rows] for k in (FIRST, SECOND)}
        v = "기준" if name == a.base else verdict(cluster_ci(dv[FIRST]), cluster_ci(dv[SECOND]))
        col = {k: pct([(r["repo"], r[k]) for r in rows]) for k in ("m3", "m5", "m10", "plain", "precision", "f1", "accuracy", "auc")}
        print(f"| {name} | {col[f'm{FIRST}']} | {col[f'm{SECOND}']} | {col['m10']} | {pct(dv[FIRST], True)} | {pct(dv[SECOND], True)} | {v} | "
              f"{col['plain']} | {col['precision']} | {col['f1']} | {col['accuracy']} | {col['auc']} | {j['grid'][best]} | {mean(j['seconds'][best]):.1f} | {mean(j['bytes'][best]) / 1000:.0f} | "
              f"{mean(j['train_rows']):.0f} |")
        if a.by_kind:
            kinds = sorted({r["kind"] for r in rows})
            print("   ", {k: round(100 * mean([r[f"m{FIRST}"] for r in rows if r["kind"] == k]), 1) for k in kinds})


def show_final(got):
    for name, rows in got.items():
        print(name, *(f"@{k} " + pct([(r["repo"], r[f"m{k}"]) for r in rows], interval=0.95) for k in KS))


def cmd_rules(a):
    """고정 비교 묶음에서 단순 규칙만. 목적을 보는 모델은 재지 않음"""
    import numpy as np
    vecs, at = load_vecs(np, a, a.encoder)
    sp, got = read_splits(a.work, "final.json")["0"], {}
    for r in ("random", "kindonly", "popular"):
        got[r] = run_split(np, sp, 0, r, [{}], None, 1, a.jobs, vecs, at)[0][0][0]
    for mode in ("matched", "four"):
        for cfg in GRIDS["candonly"][3:6]:
            got[f"candonly {mode} {cfg}"] = run_split(np, sp, 0, "candonly", [cfg], mode, 1, a.jobs, vecs, at)[0][0][0]
    show_final(got)


def cmd_final(a):
    """고정 비교 묶음 한 번. 이름은 임베딩.분류기[-학습 줄], 설정은 다섯 씨앗 모두로 고른 것"""
    import numpy as np
    done = Path(a.work) / "final_scores.json"
    if done.exists():
        raise SystemExit("고정 비교 묶음은 이미 한 번 쟀음: " + str(done))
    sp, got = read_splits(a.work, "final.json")["0"], {}
    for name in a.names:
        enc, _, rest = name.partition(".")
        clf, _, mode = rest.partition("-")
        cfg = GRIDS[clf][pick_config(json.loads((Path(a.work) / "res" / f"{name}.json").read_text())["res"], None)]
        got[name] = run_split(np, sp, 0, clf, [cfg], mode or "matched", 1, a.jobs, *load_vecs(np, a, enc))[0][0][0]
    done.write_text(json.dumps(got), encoding="utf-8")
    show_final(got)
    first = {r["repo"]: r for r in got[a.names[0]]}
    for name in a.names[1:]:
        print("차이", name, "−", a.names[0], *(f"@{k} " + pct([(r["repo"], r[f"m{k}"] - first[r["repo"]][f"m{k}"]) for r in got[name]], True, 0.95)
                                              for k in KS))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_select", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["splits", "embed", "fit", "table", "rules", "final"])
    ap.add_argument("--work", required=True)
    ap.add_argument("--data")
    ap.add_argument("--repos", nargs="+")
    ap.add_argument("--grow", help="judge_grow rows 가 만든 파일. 주면 clean·linked·grown 학습 줄을 더 만듦")
    ap.add_argument("--encoder", default="e5-small")
    ap.add_argument("--model-dir")
    ap.add_argument("--reuse", help="같은 글의 벡터를 가져올 다른 작업 폴더")
    ap.add_argument("--clf", choices=sorted(GRIDS))
    ap.add_argument("--frac", type=float, default=1.0)
    ap.add_argument("--train", choices=TRAINS, default="matched")
    ap.add_argument("--lexical", action="store_true", help="낱말 겹침을 특징으로 더함")
    ap.add_argument("--by-kind", action="store_true")
    ap.add_argument("--base", default="e5-small.logreg")
    ap.add_argument("--names", nargs="+")
    ap.add_argument("--jobs", type=int, default=int(os.environ.get("OMP_NUM_THREADS", "1")))
    a = ap.parse_args(argv)
    a.tag = ("" if a.frac == 1 else f"-{round(a.frac * 100)}") + ("" if a.train == "matched" else f"-{a.train}") + ("-lexical" if a.lexical else "")
    {"splits": cmd_splits, "embed": cmd_embed, "fit": cmd_fit, "table": cmd_table, "rules": cmd_rules, "final": cmd_final}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
