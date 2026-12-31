"""판정 모델 기준선(이슈 #141, 결정 004·032): (목적, 후보) 짝에서 후보가 목적에 실제로 쓰였는지 가리는 가벼운 모델.
TF-IDF 가중 낱말 특징 + 로지스틱 회귀를 표준 라이브러리만으로. 우리 라벨에서 과제째로 빼 가며(한 과제를 학습과 평가에 함께 쓰지 않음)
① 우리 라벨만 ② 공개 짝만 ③ 둘 다로 학습해 견줌.

    python -X utf8 -m fogmap.judge_baseline --labels eval/labels/labels.jsonl --hand eval/labels/hand_labels.jsonl \
        --public incoming/runs/q26/pairs.jsonl [--seed 0] [--drop-frequent 0.5] [--out 결과.md]

우리 라벨(load_ours)
- labels.jsonl 의 기계 라벨에, 기계 라벨이 unknown 인 쌍만 hand_labels.jsonl 의 손 라벨을 덮음(같은 task·run_dir·item)
- used → 1, unrelated → 0, 끝까지 unknown 이면 뺌. 후보 글 = 이름 + 주소. 묶음(group) = 과제
- 손 라벨이 unknown 아닌 쌍을 가리키거나, 가리키는 쌍이 없거나, 같은 쌍이 두 번이면 멈춤

특징(features): 목적 낱말 × 후보 낱말 짝(x:), 후보 낱말(c:), 후보 이름 전체(n:), 겹친 낱말 수(o:겹침, 0~1)
- 낱말: 영문·숫자 2자 이상(소문자), 한글은 이어진 글자와 두 글자 조각. 목적에서 괄호 속 논문 제목도 낱말로 씀
- TF-IDF: 학습 자료의 문서 빈도로 idf = ln((1+N)/(1+df)) + 1, 줄마다 L2 정규화(겹침 칸은 정규화 밖)

흔한 이름(frequent_names, --drop-frequent F): 공개 짝에서 양성으로 나온 저장소 비율이 F 이상인 후보 이름. 주면 그 이름의 짝(양성·음성)을
  모두 빼고 잼 — 목적을 배웠는지, 이름이 자주 나오는 것만 배웠는지 가리려고. 결과 끝에 이름별 양성·음성 수(name_balance)를 붙임

학습(train): 로지스틱 회귀, 확률적 경사 하강(epochs·lr·l2 고정, 섞는 순서 --seed), 계급 가중(양성·음성 합이 같게)
평가(evaluate): 판정 문턱 0.5, 양성(used)을 기준으로 정확도·정밀도·재현율. 과제마다 혼동 수를 더해(micro) 셈.
  문턱과 상관없는 순위 AUC(양성을 음성보다 위에 둘 확률)도 함께

2판(이슈 #159)
- 학습기(--model): tfidf(1판 그대로) · embed(작은 문장 임베딩 multilingual-e5-small 의 목적·후보 벡터로 만든 특징
  [곱, 차의 절댓값, 코사인]에 로지스틱 회귀, numpy) · cos(학습 없이 목적·후보 코사인으로만 순위). ② 공개 짝만은 과제마다 같으니 한 번만 학습
- 후보 종류별 점수: 우리 라벨 후보를 주소 호스트로 package(코드·패키지 등록처) · paper(논문) · other 로 나눠 순위 AUC 를 따로 냄
  (공개 짝은 대부분 패키지 이름이라, 같은 종류끼리 본 점수를 따로 보려고)
- 공개 짝 2판 칸(kind·sure)을 읽음. 확정 아닌 짝(sure 0, 인용·키워드)은 --with-inferred 를 줄 때만 씀
- 학습 곡선(--curve 0.25,0.5,1): 공개 짝의 저장소(목적)를 비율만큼 뽑아(--seed) ②·③ 순위 AUC 를 잼
- 판 기록(--version v2 --record 파일.json): 판 번호, 자료 수(저장소·목적·짝, 종류별), 점수 표, 학습 곡선을 JSON 으로 남김
"""

import argparse
import json
import math
import random
import re
import sys
from collections import Counter
from pathlib import Path

EN_RE = re.compile(r"[a-z0-9]{2,}")
KO_RE = re.compile(r"[가-힣]+")
MODES = (("ours", "① 우리 라벨만"), ("public", "② 공개 짝만"), ("both", "③ 둘 다"))
PACKAGE_HOSTS = {"pypi.org", "npmjs.com", "www.npmjs.com", "bioconductor.org", "www.bioconductor.org", "cran.r-project.org",
                 "github.com", "raw.githubusercontent.com", "anaconda.org", "conda-forge.org", "crates.io",
                 "pkg.go.dev", "rubygems.org", "packagist.org", "huggingface.co"}
PAPER_HOSTS = {"arxiv.org", "ar5iv.labs.arxiv.org", "ar5iv.org", "doi.org", "dx.doi.org", "pmc.ncbi.nlm.nih.gov",
               "pubmed.ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov", "biorxiv.org", "www.biorxiv.org", "academic.oup.com",
               "www.nature.com", "nature.com", "iopscience.iop.org", "ui.adsabs.harvard.edu", "link.springer.com",
               "www.sciencedirect.com", "openreview.net", "aclanthology.org", "papers.nips.cc", "proceedings.mlr.press",
               "openalex.org", "semanticscholar.org", "www.semanticscholar.org"}
KINDS_OURS = ("package", "paper", "other")
HOST_RE = re.compile(r"https?://([^/\s]+)")


def source_kind(source):
    """후보 주소 → package · paper · other (호스트로만)"""
    m = HOST_RE.match((source or "").strip().lower())
    if not m:
        return "other"
    host = m.group(1)
    if host in PACKAGE_HOSTS:
        return "package"
    if host in PAPER_HOSTS or host.endswith(".arxiv.org"):
        return "paper"
    return "other"


class BaselineError(Exception):
    pass


# ---------- 자료 ----------

def _read_jsonl(path):
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def load_ours(label_rows, hand_rows):
    """돌려줌: [{group, purpose, candidate, label}] (label 1·0), 센 것"""
    index = {}
    for r in label_rows:
        k = (r["task"], r["run_dir"], r["item"])
        if k in index:
            raise BaselineError(f"같은 쌍이 두 번: {k}")
        index[k] = r
    final = {k: r["label"] for k, r in index.items()}
    hand_seen = set()
    for h in hand_rows:
        k = (h["task"], h["run_dir"], h["item"])
        if k not in index:
            raise BaselineError(f"손 라벨이 가리키는 쌍이 없음: {k}")
        if k in hand_seen:
            raise BaselineError(f"손 라벨이 두 번: {k}")
        if index[k]["label"] != "unknown":
            raise BaselineError(f"손 라벨이 unknown 아닌 쌍을 가리킴: {k}")
        if h["hand_label"] not in ("used", "unrelated", "unknown"):
            raise BaselineError(f"모르는 손 라벨: {h['hand_label']}")
        hand_seen.add(k)
        final[k] = h["hand_label"]
    out, dropped = [], 0
    for k, r in index.items():
        lab = final[k]
        if lab == "unknown":
            dropped += 1
            continue
        if lab not in ("used", "unrelated"):
            raise BaselineError(f"모르는 라벨: {lab}")
        cand = " ".join(x for x in (r.get("name"), r.get("source")) if x)
        out.append({"group": r["task"], "purpose": r["purpose"], "candidate": cand, "label": 1 if lab == "used" else 0,
                    "kind": source_kind(r.get("source"))})
    return out, {"rows": len(index), "hand": len(hand_seen), "unknown_dropped": dropped, "kept": len(out)}


def load_public(rows, with_inferred=False):
    """공개 짝 → 학습 줄. 2판 칸 kind(없으면 package)·sure(없으면 1). sure 0 짝은 with_inferred 일 때만"""
    out = []
    for i, r in enumerate(rows, 1):
        if r.get("label") not in (0, 1) or not r.get("purpose") or not r.get("candidate"):
            raise BaselineError(f"공개 짝 {i}번 줄 꼴이 다름(purpose·candidate·label 0/1 필요)")
        if r.get("sure", 1) not in (0, 1):
            raise BaselineError(f"공개 짝 {i}번 줄 sure 는 0·1")
        if r.get("sure", 1) == 0 and not with_inferred:
            continue
        out.append({"group": "public:" + r.get("group", r.get("repo", "")), "purpose": r["purpose"],
                    "candidate": r["candidate"], "label": r["label"], "kind": r.get("kind", "package"),
                    "domain": r.get("domain")})
    return out


def frequent_names(public, frac):
    """양성으로 나온 저장소 수 / 전체 저장소 수 ≥ frac 인 후보 이름 모음"""
    if not 0 < frac <= 1:
        raise BaselineError("--drop-frequent 는 0 초과 1 이하")
    groups = {e["group"] for e in public}
    if not groups:
        return set()
    pos = Counter()
    for g, c in {(e["group"], e["candidate"]) for e in public if e["label"] == 1}:
        pos[c] += 1
    return {c for c, n in pos.items() if n / len(groups) >= frac}


def name_balance(public, top=10):
    """후보 이름별 (양성 수, 음성 수), 전체 수가 많은 차례로 top 개. 같으면 이름 순"""
    cnt = {}
    for e in public:
        cnt.setdefault(e["candidate"], [0, 0])[0 if e["label"] == 1 else 1] += 1
    return sorted(((c, p, n) for c, (p, n) in cnt.items()), key=lambda x: (-(x[1] + x[2]), x[0]))[:top]


# ---------- 특징 ----------

def tokens(text):
    t = (text or "").lower()
    out = EN_RE.findall(t)
    for run in KO_RE.findall(t):
        out.append(run)
        out += [run[i:i + 2] for i in range(len(run) - 1)] if len(run) > 2 else []
    return out


def raw_features(ex):
    p = set(tokens(ex["purpose"]))
    c = set(tokens(ex["candidate"]))
    f = Counter()
    for a in p:
        for b in c:
            f["x:" + a + "|" + b] += 1
    for b in c:
        f["c:" + b] += 1
    f["n:" + ex["candidate"].strip().lower()] += 1
    return f, len(p & c)


class Vectorizer:
    def fit(self, examples):
        df = Counter()
        for ex in examples:
            df.update(raw_features(ex)[0].keys())
        n = len(examples)
        self.idf = {k: math.log((1 + n) / (1 + v)) + 1 for k, v in df.items()}
        return self

    def transform(self, ex):
        f, overlap = raw_features(ex)
        v = {k: c * self.idf[k] for k, c in f.items() if k in self.idf}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        v = {k: x / norm for k, x in v.items()}
        v["o:겹침"] = min(overlap, 3) / 3
        return v


# ---------- 모델 ----------

def _sigmoid(z):
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    e = math.exp(z)
    return e / (1 + e)


def train(examples, seed=0, epochs=20, lr=0.5, l2=1e-4):
    if not examples:
        raise BaselineError("학습 자료가 없음")
    vec = Vectorizer().fit(examples)
    xs = [(vec.transform(ex), ex["label"]) for ex in examples]
    pos = sum(y for _, y in xs)
    neg = len(xs) - pos
    if pos == 0 or neg == 0:
        raise BaselineError(f"학습 자료에 양성·음성이 다 있어야 함(양성 {pos}, 음성 {neg})")
    cw = {1: len(xs) / (2 * pos), 0: len(xs) / (2 * neg)}
    w, b = {}, 0.0
    rng = random.Random(seed)
    order = list(range(len(xs)))
    for ep in range(epochs):
        rng.shuffle(order)
        step = lr / (1 + ep)
        for i in order:
            x, y = xs[i]
            z = b + sum(w.get(k, 0.0) * v for k, v in x.items())
            g = (_sigmoid(z) - y) * cw[y]
            for k, v in x.items():
                w[k] = w.get(k, 0.0) - step * (g * v + l2 * w.get(k, 0.0))
            b -= step * g
    return {"vec": vec, "w": w, "b": b}


def predict_proba(model, ex):
    x = model["vec"].transform(ex)
    return _sigmoid(model["b"] + sum(model["w"].get(k, 0.0) * v for k, v in x.items()))


def scores(y_true, y_pred):
    """양성 1 기준. 정밀도는 양성으로 판정한 것이 없으면 None, 재현율은 실제 양성이 없으면 None"""
    if len(y_true) != len(y_pred):
        raise BaselineError("정답과 판정 수가 다름")
    tp = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 1)
    fp = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 1)
    fn = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 0)
    tn = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 0)
    n = len(y_true)
    return {"n": n, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "accuracy": (tp + tn) / n if n else None,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None}


def auc(y_true, prob):
    """순위 AUC: 양성 하나·음성 하나를 골랐을 때 양성 확률이 더 높을 비율(같으면 반). 한쪽이 없으면 None"""
    pos = [p for t, p in zip(y_true, prob) if t == 1]
    neg = [p for t, p in zip(y_true, prob) if t == 0]
    if not pos or not neg:
        return None
    ranked = sorted(pos + neg)
    rank, i = {}, 0
    while i < len(ranked):
        j = i
        while j < len(ranked) and ranked[j] == ranked[i]:
            j += 1
        rank[ranked[i]] = (i + j + 1) / 2
        i = j
    return (sum(rank[p] for p in pos) - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


# ---------- 학습기 ----------

class TfidfLearner:
    """1판 모델(train·predict_proba)"""
    name = "tfidf"

    def fit(self, examples, seed=0):
        self.model = train(examples, seed=seed)
        return self

    def proba(self, examples):
        return [predict_proba(self.model, e) for e in examples]


def _pair_features(np, encoder, examples):
    p = encoder.encode([e["purpose"] for e in examples])
    c = encoder.encode([e["candidate"] for e in examples])
    cos = (p * c).sum(1, keepdims=True)
    return np.hstack([p * c, np.abs(p - c), cos])


class EmbedLearner:
    """문장 임베딩 특징 + 로지스틱 회귀(전체 경사 하강, 계급 가중, 특징 표준화). encoder.encode(글들) → (n, d) 정규화 벡터.
    손실이 오르는 걸음은 무르고 학습률을 반으로 줄임(#245: 학습률이 커서 끝에서 두 상태를 오가던 문제) → losses 는 오르지 않음.
    steps·lr 기본값은 학습 자료 안쪽 검증으로 고름(#245). 2판과 견주기 v2-compare 의 숫자는 옛 값(300걸음, 0.5, 되돌리기 없음)으로 낸 것"""
    name = "embed"

    def __init__(self, encoder, steps=100, lr=0.1, l2=1e-3):
        import numpy as np
        self.np, self.enc, self.steps, self.lr, self.l2 = np, encoder, steps, lr, l2

    def fit(self, examples, seed=0, on_step=None):
        """on_step(걸음 번호, 학습기): 걸음마다 부름(걸음 수를 고를 때 중간 모델을 재려고)"""
        np = self.np
        if not examples:
            raise BaselineError("학습 자료가 없음")
        y = np.array([e["label"] for e in examples], dtype=np.float64)
        pos, neg = y.sum(), len(y) - y.sum()
        if pos == 0 or neg == 0:
            raise BaselineError(f"학습 자료에 양성·음성이 다 있어야 함(양성 {int(pos)}, 음성 {int(neg)})")
        x = _pair_features(np, self.enc, examples).astype(np.float64)
        self.mu, self.sd = x.mean(0), x.std(0) + 1e-6
        x = (x - self.mu) / self.sd
        cw = np.where(y == 1, len(y) / (2 * pos), len(y) / (2 * neg))

        def loss_of(w, z):
            # 계급 가중 로그 손실 + 벌점: 아래 기울기가 이 값의 기울기
            return float((cw * (np.logaddexp(0, z) - y * z)).mean() + self.l2 / 2 * (w @ w))

        w, b, lr = np.zeros(x.shape[1]), 0.0, self.lr
        z = x @ w + b
        loss = loss_of(w, z)
        self.losses, self.halved = [loss], 0
        self.w, self.b = w, b
        for i in range(1, self.steps + 1):
            g = (1 / (1 + np.exp(-np.clip(z, -30, 30))) - y) * cw
            gw, gb = x.T @ g / len(y) + self.l2 * w, g.mean()
            while True:
                w2, b2 = w - lr * gw, b - lr * gb
                z2 = x @ w2 + b2
                loss2 = loss_of(w2, z2)
                if loss2 <= loss or lr < 1e-8:
                    break
                lr /= 2
                self.halved += 1
            if loss2 <= loss:
                w, b, z, loss = w2, b2, z2, loss2
            self.losses.append(loss)
            self.w, self.b = w, b
            if on_step:
                on_step(i, self)
        self.lr_end = lr
        return self

    def proba(self, examples):
        np = self.np
        if not examples:
            return []
        x = (_pair_features(np, self.enc, examples) - self.mu) / self.sd
        return (1 / (1 + np.exp(-np.clip(x @ self.w + self.b, -30, 30)))).tolist()


class CosLearner:
    """학습 없음: 목적·후보 코사인을 0~1 로 옮겨 순위만(문턱 0.5 의 정확도 등은 뜻이 약함)"""
    name = "cos"

    def __init__(self, encoder):
        self.enc = encoder

    def fit(self, examples, seed=0):
        return self

    def proba(self, examples):
        if not examples:
            return []
        p = self.enc.encode([e["purpose"] for e in examples])
        c = self.enc.encode([e["candidate"] for e in examples])
        return [(float(x) + 1) / 2 for x in (p * c).sum(1)]


def evaluate(ours, public, seed=0, threshold=0.5, learner=TfidfLearner, modes=None):
    """과제 하나씩 빼서 평가. learner() → fit·proba 를 가진 새 학습기. ② 공개 짝만은 한 번만 학습(과제와 무관).
    돌려줌: {mode: {'all': 점수, 'kind:종류': 점수, 과제: 점수}}, 그리고 '모두 무관' 비교 줄"""
    modes = modes or [m for m, _ in MODES]
    groups = sorted({e["group"] for e in ours})
    if len(groups) < 2:
        raise BaselineError("우리 라벨에 과제가 둘 이상 있어야 과제째로 나눔")
    res = {m: {} for m in modes}
    allp = {m: ([], [], [], []) for m in modes}
    pub_model = learner().fit(public, seed=seed) if "public" in modes else None
    for g in groups:
        test = [e for e in ours if e["group"] == g]
        rest = [e for e in ours if e["group"] != g]
        if any(e["group"] == g for e in rest):
            raise BaselineError("과제가 학습과 평가에 함께 들어감")
        sets = {"ours": rest, "both": rest + public}
        y = [e["label"] for e in test]
        for m in modes:
            model = pub_model if m == "public" else learner().fit(sets[m], seed=seed)
            prob = model.proba(test)
            pred = [1 if p >= threshold else 0 for p in prob]
            res[m][g] = {**scores(y, pred), "auc": auc(y, prob)}
            allp[m][0].extend(y)
            allp[m][1].extend(pred)
            allp[m][2].extend(prob)
            allp[m][3].extend(e.get("kind", "other") for e in test)
    for m in modes:
        ys, preds, probs, kinds = allp[m]
        res[m]["all"] = {**scores(ys, preds), "auc": auc(ys, probs)}
        for k in KINDS_OURS:
            idx = [i for i, x in enumerate(kinds) if x == k]
            if idx:
                res[m]["kind:" + k] = {**scores([ys[i] for i in idx], [preds[i] for i in idx]),
                                       "auc": auc([ys[i] for i in idx], [probs[i] for i in idx])}
    y_all = allp[modes[0]][0]
    res["none"] = {"all": {**scores(y_all, [0] * len(y_all)), "auc": None}}
    return res


def learning_curve(ours, public, fracs, seed=0, learner=TfidfLearner):
    """공개 짝 저장소(묶음)를 비율만큼 뽑아(seed 고정, 작은 비율은 큰 비율의 부분집합) ②·③ 순위 AUC.
    돌려줌: [{frac, groups, pairs, public_auc, both_auc}]"""
    gs = sorted({e["group"] for e in public})
    rng = random.Random(seed)
    rng.shuffle(gs)
    out = []
    for f in sorted(fracs):
        if not 0 < f <= 1:
            raise BaselineError("--curve 비율은 0 초과 1 이하")
        keep = set(gs[:max(1, math.ceil(f * len(gs)))])
        sub = [e for e in public if e["group"] in keep]
        r = evaluate(ours, sub, seed=seed, learner=learner, modes=["public", "both"])
        out.append({"frac": f, "groups": len(keep), "pairs": len(sub), "public_auc": r["public"]["all"]["auc"],
                    "both_auc": r["both"]["all"]["auc"]})
    return out


def _f(x):
    return "-" if x is None else f"{x:.3f}"


def table(res, groups):
    lines = ["| 학습 자료 | 정확도 | 정밀도 | 재현율 | 순위 AUC | 맞힌 used / 실제 used | used로 판정 |",
             "|---|---|---|---|---|---|---|"]
    for m, name in MODES + (("none", "(비교) 모두 무관으로 판정"),):
        s = res[m]["all"]
        lines.append(f"| {name} | {_f(s['accuracy'])} | {_f(s['precision'])} | {_f(s['recall'])} | {_f(s['auc'])} | "
                     f"{s['tp']} / {s['tp'] + s['fn']} | {s['tp'] + s['fp']} |")
    lines += ["", "후보 종류별 순위 AUC(우리 라벨 후보를 주소 호스트로 나눔)", "",
              "| 종류 | 쌍 | 실제 used | AUC ① | ② | ③ |", "|---|---|---|---|---|---|"]
    for k in KINDS_OURS:
        s = res["ours"].get("kind:" + k)
        if s:
            lines.append(f"| {k} | {s['n']} | {s['tp'] + s['fn']} | " +
                         " | ".join(_f(res[m].get("kind:" + k, {}).get("auc")) for m, _ in MODES) + " |")
    lines += ["", "과제별 재현율·순위 AUC(①/②/③)", "", "| 과제 | 쌍 | 실제 used | 재현율 ① | ② | ③ | AUC ① | ② | ③ |",
              "|---|---|---|---|---|---|---|---|---|"]
    for g in groups:
        s = res["ours"][g]
        lines.append(f"| {g} | {s['n']} | {s['tp'] + s['fn']} | " +
                     " | ".join(_f(res[m][g]["recall"]) for m, _ in MODES) + " | " +
                     " | ".join(_f(res[m][g]["auc"]) for m, _ in MODES) + " |")
    return "\n".join(lines) + "\n"


def make_learner(name, cache=None):
    """--model 이름 → 학습기 만드는 함수. embed·cos 는 fogmap.embed(작은 문장 임베딩)를 그때 불러옴"""
    if name == "tfidf":
        return TfidfLearner
    if name not in ("embed", "cos"):
        raise BaselineError("--model 은 tfidf · embed · cos")
    from fogmap import embed
    try:
        enc = embed.Cached(embed.E5Small(), cache)
    except embed.EmbedError as e:
        raise BaselineError(str(e)) from e
    return (lambda: EmbedLearner(enc)) if name == "embed" else (lambda: CosLearner(enc))


def file_sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def code_version(cwd=None):
    """판 기록용 코드 판: 지금 커밋 SHA 와 고치고 커밋하지 않은 파일이 있는지. git 이 없으면 unknown"""
    import subprocess
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=cwd, timeout=20).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True,
                               cwd=cwd, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return {"commit": "unknown", "dirty": None}
    return {"commit": sha or "unknown", "dirty": bool(dirty) if sha else None}


def data_version(paths):
    """판 기록용 자료 판: 학습·평가에 쓴 파일마다 sha256(PR #195 검토 2 지적 4 일부: CT 관문 연결은 뒤에)"""
    return {k: file_sha256(v) for k, v in paths.items() if v}


def public_counts(public):
    """판 기록용 공개 짝 수: 저장소(=목적) 수, 짝 수, 종류별 양성·음성, 도메인별 저장소 수"""
    kinds, doms = {}, {}
    for e in public:
        kinds.setdefault(e.get("kind", "package"), [0, 0])[0 if e["label"] == 1 else 1] += 1
    for g, d in {(e["group"], e.get("domain") or "-") for e in public}:
        doms[d] = doms.get(d, 0) + 1
    return {"repos": len({e["group"] for e in public}), "purposes": len({e["purpose"] for e in public}),
            "pairs": len(public), "positive": sum(e["label"] for e in public), "by_kind": kinds, "by_domain": doms}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_baseline", description=__doc__.split("\n")[0])
    ap.add_argument("--labels", required=True)
    ap.add_argument("--hand", required=True)
    ap.add_argument("--public", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--drop-frequent", type=float, help="양성 저장소 비율이 이 값 이상인 이름의 짝을 빼고 잼(예: 0.5)")
    ap.add_argument("--model", default="tfidf", help="tfidf · embed · cos")
    ap.add_argument("--embed-cache", help="임베딩 캐시 파일(npz, incoming/ 아래 권장)")
    ap.add_argument("--with-inferred", action="store_true", help="확정 아닌 공개 짝(인용·키워드, sure 0)도 학습에 씀")
    ap.add_argument("--curve", help="학습 곡선 비율(쉼표로, 예: 0.25,0.5,1)")
    ap.add_argument("--exclude-repos", help="평가 과제 저장소 목록 파일(결정 045). 공개 짝에서 그 저장소와 그 주소를 후보로 든 짝을 뺌")
    ap.add_argument("--version", help="판 번호(예: v2). 결과 머리와 기록에 남김")
    ap.add_argument("--record", help="판 기록 JSON 파일(자료 수·점수·학습 곡선)")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        ours, st = load_ours(_read_jsonl(a.labels), _read_jsonl(a.hand))
        public = load_public(_read_jsonl(a.public), with_inferred=a.with_inferred)
        excl_note = ""
        if a.exclude_repos:
            from fogmap import public_extras, public_pairs
            public, n_pairs, n_repos = public_extras.exclude_pairs(public, public_pairs.load_block(a.exclude_repos))
            excl_note = f"평가 과제 목록으로 뺀 공개 짝 {n_pairs}(저장소 {n_repos}). "
        learner = make_learner(a.model, a.embed_cache)
        drop_note = ""
        freq = set()
        if a.drop_frequent is not None:
            freq = frequent_names(public, a.drop_frequent)
            before = len(public)
            public = [e for e in public if e["candidate"] not in freq]
            drop_note = (f"흔한 이름 뺌(양성 저장소 비율 ≥ {a.drop_frequent}): {', '.join(sorted(freq)) or '없음'} "
                         f"→ 공개 짝 {before} → {len(public)}. ")
        res = evaluate(ours, public, seed=a.seed, learner=learner)
        groups = sorted({e["group"] for e in ours})
        pp_ = sum(e["label"] for e in public)
        ver = f"판 {a.version}, " if a.version else ""
        head = (f"{ver}모델 {a.model}. 우리 라벨 {st['rows']}쌍(손 라벨 {st['hand']}, 끝까지 모름이라 뺀 것 {st['unknown_dropped']}) → "
                f"{st['kept']}쌍, used {sum(e['label'] for e in ours)}. 공개 짝 {len(public)}(양성 {pp_}). "
                f"{excl_note}{drop_note}과제 {len(groups)}개를 하나씩 빼서 평가, seed {a.seed}\n\n")
        bal = ["", "공개 짝 이름별 양성·음성 수(많은 차례 10개)", "", "| 이름 | 양성 | 음성 |", "|---|---|---|"]
        bal += [f"| {c} | {p} | {n} |" for c, p, n in name_balance(public)]
        text = head + table(res, groups) + "\n".join(bal) + "\n"
        curve = None
        if a.curve:
            curve = learning_curve(ours, public, [float(x) for x in a.curve.split(",")], seed=a.seed, learner=learner)
            text += "\n학습 곡선(공개 짝 저장소를 비율만큼, 순위 AUC)\n\n| 비율 | 저장소 | 짝 | ② 공개 짝만 | ③ 둘 다 |\n|---|---|---|---|---|\n"
            text += "".join(f"| {c['frac']} | {c['groups']} | {c['pairs']} | {_f(c['public_auc'])} | {_f(c['both_auc'])} |\n"
                            for c in curve)
        if a.record:
            rec = {"version": a.version, "model": a.model, "seed": a.seed, "drop_frequent": a.drop_frequent,
                   "with_inferred": a.with_inferred, "dropped_names": len(freq), "excluded_eval_repos": bool(a.exclude_repos), "ours": {**st, "used": sum(e["label"] for e in ours)},
                   "public": public_counts(public),
                   "scores": {m: {k: v for k, v in res[m].items() if k == "all" or k.startswith("kind:")} for m in res},
                   "curve": curve,
                   "code": code_version(Path(__file__).resolve().parents[1]),
                   "data": data_version({"labels": a.labels, "hand": a.hand, "public": a.public,
                                         "exclude_repos": a.exclude_repos}),
                   "encoder": getattr(getattr(learner(), "enc", None), "ident", None)}
            Path(a.record).parent.mkdir(parents=True, exist_ok=True)
            Path(a.record).write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        if a.out:
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_text(text, encoding="utf-8", newline="\n")
        print(text, end="")
    except BaselineError as e:
        print(f"멈춤: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
