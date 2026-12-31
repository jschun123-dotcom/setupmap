"""과적합과 누수 점검. train.py 다음, 게이트(evaluate.py) 앞에 돎(결정: 사람 2026-12-23).

    python check.py --data <자료 폴더>/<hash8> --encoder <폴더> --out <train.py 가 쓴 폴더>

- 나오는 것: reports/checks.json · learning_curve.csv · learning_curve.png. FOGMAP_MLFLOW_URI 가 있으면 학습 기록(run)에도 남김
- 끝 코드: 0 통과(경고는 있을 수 있음) · 1 누수 검사나 학습과 서빙의 대조(결정 123)가 하나라도 걸림 · 2 재지 못함. 0 이 아니면 model.json 과 card.json 을 지워 이미지가 만들어지지 않음
- 과적합은 멈추지 않음. 학습 곡선의 모양을 숫자로 바꿔 규칙으로 판정하고(정상, 과적합, 과소적합, 데이터 부족, 판정 못 함) 로그, checks.json,
  MLflow 태그 curve_verdict 와 overfit_warning 에 남김. 사람이나 언어 모델이 그림을 보는 단계는 없음
- 화면과 파일에는 수와 논문 번호(해시)만. 저장소 이름과 글은 적지 않음
- 문턱은 checks.yaml, 근거는 ../deploy/judge_checks.md
"""
import argparse
import csv
import json
import math
import os
import random
import re
import sys
import time
import traceback
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
K, POOL, MIN_USED = 3, 20, 2
T95 = {3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571, 7: 2.447, 8: 2.365, 9: 2.306, 10: 2.262}  # 값의 수 → 95% 구간(t 분포)
NEAR_MONTHS = 9          # validation 문제의 틀린 답을 뽑는 때: 앞뒤 이만큼. 모두 18개월로 test 의 폭(2024-01~2025-06)과 같음
TOLD_GAP = 0.03          # 경고: validation 문제에서 '기록에 없음'의 비율이 정답과 틀린 답에서 이만큼 넘게 다름
SAMPLED = 60             # ③ 기록을 바꿔 보는 물음의 수. ⑥ 서빙에게 다시 물어보는 물음의 수
SAME_TREES, SAME_OTHERS = 1e-9, 1e-4  # ⑥ 점수의 어긋남. 나무는 모델 파일에 줄이지 않고 적어 끝자리만, 나머지 분류기는 계수를 float32 로 줄여 적어 조금 더
SAME_VALUES = 1e-4       # ⑥ 피처 값(평균 0, 표준편차 1 로 맞춘 칸)의 어긋남
NOT_FINITE = "NaN 이나 무한대"  # ⑥ 어긋남을 셀 수 없을 때 값의 자리에 적는 글. 늘 탈락
OK, FAILED, HELD = 0, 1, 2


class CheckError(Exception):
    """재지 못함(끝 코드 2)"""


# ---------- train 에서 문제 만들기 ----------

def unrecorded(pairs):
    """물음의 때와 묶음에서 '기록에 없음'인가를 답하는 함수. taught_values 가 보는 것과 같음: 자기 묶음이 아니고 먼저 나온 연구만"""
    from app.model import month_number, name_key
    first = {}  # (종류, 이름) → 묶음마다 처음 쓰인 달
    for r in pairs:
        if r["label4"] == "used" and r["month"]:
            at = first.setdefault((r["kind"], name_key(r["candidate"])), {})
            at[r["fold"]] = min(month_number(r["month"]), at.get(r["fold"], math.inf))
    return lambda kind, name, fold, now: not any(f != fold and m < now for f, m in first.get((kind, name), {}).items())


def questions(rows, y, pairs, seed=0):
    """가르치는 연구마다 종류별로 하나, 후보 20개. 돌려줌: [(줄 20개, 타깃 20개)]. test 는 보지 않음.
    틀린 답은 test 를 만든 규칙(fogmap/judge_release.py 의 gate_questions)처럼 뽑음:
    - 같은 때: 같은 도메인에서 앞뒤 NEAR_MONTHS 달 안에 나온 다른 연구가 쓴 것에서, 쓰인 수에 비례해(같은 묶음 먼저. 모자라면 다른 묶음, 그다음 더 앞의 연구)
    - 같은 비율: '기록에 없음'의 비율이 정답과 같게
    모든 때에서 뽑으면 틀린 답이 이미 널리 쓰인 것으로 채워져, 기록에 없거나 드물게 쓰였다는 것만으로 정답이 드러남(R4 의 validation 이 그래서 부풀었음).
    달을 모르거나 20개를 못 채우는 연구는 문제를 내지 않음"""
    from app.model import month_number, name_key
    rng, used, own, label, new = random.Random(seed), {}, {}, {}, unrecorded(pairs)
    for r in pairs:
        if r["label4"] == "used":
            own.setdefault((r["paper"], r["kind"]), set()).add(name_key(r["candidate"]))
    for r, t in zip(rows, y, strict=True):
        if t and r["month"]:
            used.setdefault((r["paper"], r["kind"]), {})[name_key(r["candidate"])] = r
            label.setdefault((r["kind"], name_key(r["candidate"])), r["candidate"])
    count = {}  # (도메인, 종류) → (묶음, 달) → 이름마다 쓴 연구의 수
    for (_, kind), names in used.items():
        for n, r in names.items():
            count.setdefault((r.get("domain"), kind), {}).setdefault((r["fold"], month_number(r["month"])), Counter())[n] += 1

    def total(groups, keep):
        out = Counter()
        for at, c in groups.items():
            if keep(*at):
                out.update(c)
        return out
    out, pools = [], {}
    for (paper, kind), names in sorted(used.items()):
        if len(names) < MIN_USED:
            continue
        ask = next(iter(names.values()))
        fold, now, groups = ask["fold"], month_number(ask["month"]), count[ask.get("domain"), kind]
        key = ask.get("domain"), kind, fold, now
        if key not in pools:
            pools[key] = [total(groups, lambda f, m: f == fold and abs(m - now) <= NEAR_MONTHS),  # noqa: B023
                          total(groups, lambda f, m: abs(m - now) <= NEAR_MONTHS), total(groups, lambda f, m: m <= now)]  # noqa: B023
        good, bad = rng.sample(sorted(names), min(len(names), POOL // 2)), []
        need = POOL - len(good)
        gone = round(need * sum(new(kind, n, fold, now) for n in good) / len(good))
        for size, wanted in ((gone, True), (need - gone, False)):
            picked = []
            for pool in pools[key]:
                left = {n: c for n, c in sorted(pool.items()) if n not in own[paper, kind] and n not in picked and new(kind, n, fold, now) is wanted}
                while left and len(picked) < size:
                    n = rng.choices(list(left), weights=list(left.values()))[0]
                    picked.append(n)
                    del left[n]
            bad += picked
        if len(bad) == need:
            c = [(n, 1) for n in good] + [(n, 0) for n in bad]
            rng.shuffle(c)
            out.append(([{**ask, "candidate": label[kind, n]} for n, _ in c], [t for _, t in c]))
    return out


def told_by_record(asked, pairs):
    """validation 문제에서 '기록에 없음'의 비율이 정답과 틀린 답에서 다른가. 다르면 피처가 좋아서가 아니라 문제가 답을 드러내서 점수가 오름.
    문제마다 두 비율의 차이를 내어 평균. 적어 두기만 하고 멈추지 않음"""
    from app.model import month_number, name_key
    new, sides = unrecorded(pairs), {1: [], 0: []}
    for q, y in asked:
        gone = [new(r["kind"], name_key(r["candidate"]), r["fold"], month_number(r["month"]) if r["month"] else 0) for r in q]
        for t in sides:
            sides[t].append(mean([g for g, a in zip(gone, y, strict=True) if a == t]))
    right, wrong = mean(sides[1]), mean(sides[0])
    return {"name": "validation_told_by_record", "state": "warn" if abs(right - wrong) > TOLD_GAP else "pass", "value": right - wrong, "limit": TOLD_GAP,
            "right_answers": right, "wrong_answers": wrong, "questions": len(asked)}


def recall(scores, targets):
    """문제마다 recall@3. scores: 문제 × 20"""
    out = []
    for s, y in zip(scores, targets, strict=True):
        top = sorted(range(len(s)), key=lambda i: (-s[i], i))[:K]
        out.append(sum(y[i] for i in top) / min(K, sum(y)))
    return out


def chance(targets):
    """무작위로 늘어놓았을 때의 recall@3"""
    return sum(K * sum(y) / len(y) / min(K, sum(y)) for y in targets) / len(targets)


def mean(v):
    return sum(v) / len(v)


def interval(v):
    """(평균, 95% 구간의 아래끝, 위끝)"""
    m = mean(v)
    half = T95[len(v)] * math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1) / len(v))
    return m, m - half, m + half


def read_limits(path):
    import yaml
    c = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    curve = c.get("curve") if isinstance(c, dict) else None
    good = (isinstance(curve, dict) and set(c) == {"same_purpose_cosine", "missing_gap", "shuffled_over_blind", "shuffles", "curve"}
            and set(curve) == {"fractions", "seeds", "gap", "rise", "low"} and c["shuffles"] in T95 and curve["seeds"] in T95
            and all(type(x) in (int, float) and 0 < x <= 1 for x in (c["same_purpose_cosine"], c["missing_gap"], c["shuffled_over_blind"],
                                                                     curve["gap"], curve["rise"], curve["low"], *curve["fractions"]))
            and len(curve["fractions"]) >= 2 and curve["fractions"] == sorted(set(curve["fractions"])) and curve["fractions"][-1] == 1)
    if not good:
        raise CheckError("checks.yaml 의 칸이나 값이 정한 것과 다름")
    return c


class Bench:
    """가르치는 줄과 문제의 피처 값을, 묶음 하나를 뺀 채로 셈"""

    def __init__(self, pairs, encoder, cfg):
        import numpy as np
        import train
        self.np, self.train, self.pairs, self.encoder, self.cfg = np, train, pairs, encoder, cfg
        got = train.learned(pairs)
        self.rows, self.y = [r for r, _ in got], np.array([t for _, t in got])
        self.fold = np.array([r["fold"] for r in self.rows])
        self.paper, self.asks = np.array([r["paper"] for r in self.rows]), np.array(train.asks_of(self.rows))
        self.folds = sorted(set(self.fold.tolist()))
        self.asked = questions(self.rows, self.y, pairs)
        self.asked_fold = np.array([q[0]["fold"] for q, _ in self.asked])
        self.tested = [f for f in self.folds if (self.asked_fold == f).any()]  # 문제가 없는 묶음(정답이 모자란 연구뿐)은 가르치기만 하고 풀 것은 없음
        if len(self.tested) < 2:
            raise CheckError("train 에서 validation 문제를 만들지 못함")
        self.kept = {}

    def tables(self, pairs, hidden):
        """(가르치는 줄의 값, 문제의 값). 학습이 쓰는 함수 그대로"""
        f = self.cfg["features"]
        record, folds = self.train.make_record(pairs, self.encoder, f)
        flat = [r for q, _ in self.asked for r in q]
        return tuple(self.train.taught_values(rows, record, folds, self.encoder, f, hidden) for rows in (self.rows, flat))

    def held_out(self, f):
        if f not in self.kept:
            self.kept[f] = self.tables(self.pairs, f)
        return self.kept[f]

    def score(self, v, y, mine, vq, at, seed):
        """v 와 y 의 mine 줄로 배운 모델이 at 자리의 문제를 푼 recall@3 들"""
        from app import model
        at = self.np.flatnonzero(at)
        if not len(at):
            return []
        cfg = {**self.cfg, "seed": seed}
        params, mu, sd, _ = self.train.fit_table(v[mine], y[mine], cfg, self.asks[mine])
        x = (model.columns(cfg["features"], vq.reshape(len(self.asked), POOL, -1)[at].reshape(len(at) * POOL, -1)) - mu) / sd
        return recall(model.SCORES[cfg["learner"]](x, params).reshape(len(at), POOL), [self.asked[i][1] for i in at])


# ---------- ① 과적합 ----------

def overfitting(b, limit):
    """논문 단위 GroupKFold. 묶음은 자료 판의 fold(같은 논문은 늘 같은 묶음)"""
    fit, held = [], []
    for f in b.tested:
        v, vq = b.held_out(f)
        mine = b.fold != f
        fit.append(mean(b.score(v, b.y, mine, vq, b.asked_fold != f, b.cfg["seed"])))
        held += b.score(v, b.y, mine, vq, b.asked_fold == f, b.cfg["seed"])
    gap = mean(fit) - mean(held)
    return {"name": "overfit", "state": "warn" if gap > limit else "pass", "value": gap, "limit": limit,
            "train_recall": mean(fit), "validation_recall": mean(held), "questions": len(b.asked)}


def learning_curve(b, fractions, seeds):
    """[{fraction, seed, papers, train_recall, validation_recall}]. 가르치는 논문만 줄이고, 비슷한 연구를 찾는 기록은 그대로 둠"""
    out = []
    for share in fractions:
        for seed in range(seeds):
            fit, held, size = [], [], []
            for f in b.tested:
                v, vq = b.held_out(f)
                papers = sorted(set(b.paper[b.fold != f].tolist()))
                random.Random(f"curve{seed}{f}").shuffle(papers)
                some = set(papers[:max(2, round(share * len(papers)))])
                mine = b.np.array([p in some for p in b.paper])
                asked = b.np.array([q[0]["paper"] in some for q, _ in b.asked])
                if asked.any():
                    fit += b.score(v, b.y, mine, vq, asked, seed)
                held += b.score(v, b.y, mine, vq, b.asked_fold == f, seed)
                size.append(len(some))
            out.append({"fraction": share, "seed": seed, "papers": round(mean(size)), "train_recall": mean(fit) if fit else math.nan, "validation_recall": mean(held)})
    return out


def verdict_of(rows, floor, lim):
    """학습 곡선의 모양 → 판정. rows: learning_curve 의 줄들, floor: 무작위의 recall@3, lim: checks.yaml 의 curve.
    숫자마다 씨앗들의 95% 구간을 내고, 구간이 문턱에 걸치면 가르지 않음. 돌려줌: {verdict, 숫자들}"""
    sizes, at = sorted({r["fraction"] for r in rows}), {(r["fraction"], r["seed"]): r for r in rows}
    seeds = sorted({r["seed"] for r in rows})

    def line(key, size):
        return [at[size, s][key] for s in seeds]
    held = {z: line("validation_recall", z) for z in sizes}
    end, before = held[sizes[-1]], held[sizes[-2]]
    top = max(sizes[:-1], key=lambda z: mean(held[z]))  # 끝 말고 가장 높던 자리
    gap = interval([t - v for t, v in zip(line("train_recall", sizes[-1]), end, strict=True)])
    rise = interval([a - b for a, b in zip(end, before, strict=True)])
    turn = interval([a - b for a, b in zip(end, held[top], strict=True)])
    high_train, high = interval([t - floor for t in line("train_recall", sizes[-1])]), interval([v - floor for v in end])
    down, up = turn[2] < -lim["rise"], rise[1] > lim["rise"]
    flat = not down and rise[2] < lim["rise"]
    wide, close = gap[1] > lim["gap"], gap[2] <= lim["gap"]
    low, tall = max(high[2], high_train[2]) < lim["low"], min(high[1], high_train[1]) > lim["low"]
    verdict = ("데이터 부족" if up else "과적합" if wide and (flat or down) else "과소적합" if close and flat and low else
               "정상" if close and flat and tall else "판정 못 함")
    return {"verdict": verdict, "gap": gap, "rise_last_step": rise, "from_best": turn, "best_fraction": top, "validation_over_random": high, "train_over_random": high_train}


def draw_curve(rows, floor, path):
    """이미지에 한글 글꼴이 없어 그림의 글은 영어"""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    sizes, seeds = sorted({r["fraction"] for r in rows}), len({r["seed"] for r in rows})
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=130)
    for key, label, color in (("train_recall", "train", "#b45309"), ("validation_recall", "validation (unseen papers)", "#1d4ed8")):
        by = {s: [100 * r[key] for r in rows if r["fraction"] == s] for s in sizes}
        x = [mean([r["papers"] for r in rows if r["fraction"] == s]) for s in sizes]
        ax.fill_between(x, [min(v) for v in by.values()], [max(v) for v in by.values()], color=color, alpha=0.18, linewidth=0)
        ax.plot(x, [mean(v) for v in by.values()], "o-", color=color, label=label)
    ax.axhline(100 * floor, color="#6b7280", linestyle="--", linewidth=1, label="random")
    ax.set(xlabel="training papers", ylabel="recall@3 (%)", title=f"Learning curve (band: {seeds} seeds)", ylim=(0, 100))
    ax.grid(alpha=0.25)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


# ---------- ② 누수: 자료 ----------

def overlapping(data, gate):
    import prepare_exclude
    import yaml
    got = prepare_exclude.check(data, yaml.safe_load(Path(gate).read_text(encoding="utf-8"))["devset_sha256"])
    if got.leak_overlap is None:
        raise CheckError("; ".join(got.reasons))
    return {"name": "same_study", "state": "fail" if got.leak_overlap else "pass", "value": got.leak_overlap, "limit": 0, "found": got.reasons}


def split_groups(pairs, dev):
    """저장소를 함께 쓰는 논문(그룹)이 두 묶음에, 또는 train 과 test 에 걸치나. 저장소가 두 그룹에 걸쳐도 잘못 묶은 것이라 셈"""
    where, homes = {}, {}
    for r in pairs:
        where.setdefault(r["group"], set()).add(r["fold"])
        homes.setdefault(r["repo"].lower(), set()).add(r["group"])
    for e in dev:
        where.setdefault(e["group"], set()).add("test")
        homes.setdefault(e["repo"].lower(), set()).add(e["group"])
    bad = sorted({g for g, w in where.items() if len(w) > 1} | {g for v in homes.values() if len(v) > 1 for g in v})
    return {"name": "group_split", "state": "fail" if bad else "pass", "value": len(bad), "limit": 0, "found": bad}


def own_group(b, record, studies, dev):
    """문제를 낸 논문의 그룹이 k-NN 참조에 들어가나. 물음마다 자기 그룹의 연구만 고쳐(모두 그 후보를 썼고 목적도 같다고) 값이 달라지는지 봄.
    baseline 규칙도 같은 자료를 보므로 test 의 그룹이 참조에 하나라도 있으면 걸림"""
    from app import model
    f, by, bad, asks = b.cfg["features"], {}, set(), 0
    at = {}
    for j, s in enumerate(studies):
        at.setdefault(s[4], []).append(j)
    for r in b.rows:
        by.setdefault((r["paper"], r["kind"]), []).append(r)
    groups = {}
    for (paper, kind), rows in sorted(by.items()):
        groups.setdefault(rows[0]["group"], {}).setdefault(paper, (kind, rows))
    # 논문이 여럿인 그룹은 모두, 나머지는 뽑아서
    many = [g for g, p in groups.items() if len(p) > 1 or len(at.get(g, ())) > 1]
    rest = sorted(set(groups) - set(many))
    folds = [s[1] for s in studies]
    for g in many + random.Random(0).sample(rest, min(SAMPLED, len(rest))):
        for kind, rows in groups[g].values():
            asks += 1
            used, vectors = list(record.used), record.vectors.copy()
            for j in at.get(g, ()):
                used[j] = frozenset({(kind, model.name_key(rows[0]["candidate"]))})
                vectors[j] = b.encoder.encode([rows[0]["purpose"]])[0]
            other = model.Record(used, vectors, record.months, record.tags, record.about, record.domains)
            one, two = (b.train.taught_values(rows, r, folds, b.encoder, f) for r in (record, other))
            if not b.np.array_equal(one, two, equal_nan=True):
                bad.add(g)
    bad |= {e["group"] for e in dev if e["group"] in at}
    return {"name": "own_group_in_reference", "state": "fail" if bad else "pass", "value": len(bad), "limit": 0, "asked": asks, "found": sorted(bad)}


def twins(pairs, dev, encoder, limit):
    """train 과 test 에 걸친, 사실상 같은 목적 글"""
    import numpy as np
    one, two = ({r["purpose"]: r["paper"] for r in rows} for rows in (pairs, dev))
    a, b = list(one), list(two)
    c = encoder.encode(b) @ encoder.encode(a).T
    found = [{"train_paper": one[a[j]], "test_paper": two[b[i]], "cosine": round(float(c[i, j]), 4)} for i, j in np.argwhere(c >= limit)]
    return {"name": "same_purpose", "state": "fail" if found else "pass", "value": float(c.max()), "limit": limit, "found": sorted(found, key=lambda f: -f["cosine"])}


def same_purpose_again(pairs):
    """그룹이 다른데 목적 글이 같은 논문들. k-NN 참조는 자기 그룹만 가리므로, 같은 글의 다른 논문이 있으면 그 정답을 그대로 봄.
    참조(train.py)에서 가리는 대신 자료에 있으면 멈춤: 자료를 고칠 일이고, 모델의 셈은 그대로 둠"""
    by = {}
    for r in pairs:
        by.setdefault(" ".join(r["purpose"].split()), {})[r["paper"]] = r["group"]
    bad = sorted(i for papers in by.values() if len(set(papers.values())) > 1 for i in papers)
    return {"name": "same_purpose_in_reference", "state": "fail" if bad else "pass", "value": len(bad), "limit": 0, "found": bad}


def in_order(pairs, dev, record):
    """배운 연구와, 모델 안의 k-NN 참조가 모두 test 의 첫 달보다 먼저 나왔나"""
    last, seen, first = max(r["month"] or "" for r in pairs), max(record.months), min(e["month"] for e in dev)
    return {"name": "time_order", "state": "pass" if max(last, seen) < first else "fail", "value": max(last, seen), "limit": first}


def says(purpose, name):
    """목적 글에 이름이 낱말째로 들어 있나. 이음표와 띄어쓰기는 같게 봄"""
    from app.model import name_key
    n, text = (re.sub(r"[-_\s]+", " ", t).strip() for t in (name_key(name), purpose.lower()))
    return len(n) > 1 and re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", text) is not None


def told(dev):
    found = [e["paper"] for e in dev if any(c["label4"] == "used" and says(e["purpose"], c["text"]) for c in e["candidates"])]
    return {"name": "answer_in_purpose", "state": "fail" if found else "pass", "value": len(found), "limit": 0, "found": sorted(found)}


# ---------- ③ 누수: 피처 ----------

def tables_of(predictor, dev):
    """게이트가 후보에게 보내는 것과 같은 꼴로 물어 모델에 들어가는 칸을 셈"""
    from evaluate import candidates_of
    out = []
    for e in dev:
        c = candidates_of(e)
        out.append(predictor.table(e["purpose"], [x["name"] for x in c], [x["kind"] for x in c]))
    return out


def flipped(predictor, dev, seen):
    """test 의 타깃을 모두 뒤집어도 피처가 한 칸도 바뀌지 않아야 함"""
    other = [{**e, "candidates": [{**c, "label4": "unknown" if c["label4"] == "used" else "used"} for c in e["candidates"]]} for e in dev]
    changed = sum(int((a != b).sum()) for a, b in zip(seen, tables_of(predictor, other), strict=True))
    return {"name": "features_ignore_answers", "state": "fail" if changed else "pass", "value": changed, "limit": 0}


def tampered(b, record, folds):
    """물음마다, 보면 안 되는 연구(자기 묶음, 같은 달이나 나중)가 모두 그 후보를 썼고 목적도 똑같다고 바꿔도 값이 같아야 함"""
    from app import model
    f, by = b.cfg["features"], {}
    for r in b.rows:
        by.setdefault((r["purpose"], r["kind"]), []).append(r)
    asks, bad = random.Random(0).sample(sorted(by), min(SAMPLED, len(by))), 0
    for key in asks:
        rows = by[key]
        now = model.month_number(rows[0]["month"]) if rows[0]["month"] else 0
        off = [j for j, g in enumerate(folds) if g == rows[0]["fold"] or record.when[j] >= now]
        used, vectors = list(record.used), record.vectors.copy()
        for j in off:
            used[j] = frozenset({(key[1], model.name_key(rows[0]["candidate"]))})
        vectors[off] = b.encoder.encode([key[0]])[0]
        other = model.Record(used, vectors, record.months, record.tags, record.about, record.domains)
        one, two = (b.train.taught_values(rows, r, folds, b.encoder, f) for r in (record, other))
        bad += not b.np.array_equal(one, two, equal_nan=True)
    return {"name": "features_ignore_self_and_future", "state": "fail" if bad else "pass", "value": bad, "limit": 0, "asked": len(asks)}


def missing(b, v, predictor, dev, seen, limit):
    """타깃 1 과 0 의 결측 비율. 크게 다르면 '기록이 있나'만 보고도 답을 맞힐 수 있다는 뜻이라 경고.
    문제(연구와 종류)마다 두 비율의 차이를 내어 평균함: 합쳐 세면 정답이 많은 문제에 결측이 많을 때 새지 않아도 벌어져 보임"""
    from app import model
    np, f, out = b.np, b.cfg["features"], {}
    own = model.owners(f)
    flags = [i for i, g in enumerate(own) if g != "name" and (i == 0 or own[i - 1] != g)]
    names = [f[at[0]] for g, at in model.groups_of(f) if g != "name"]
    asks = {}
    for i, r in enumerate(b.rows):
        asks.setdefault((r["paper"], r["kind"]), []).append(i)

    def gap(pairs):
        """[(결측인가, 타깃)] → 문제 안 차이의 평균"""
        got = [float(gone[y].mean() - gone[~y].mean()) for gone, y in pairs if y.any() and not y.all()]
        return sum(got) / len(got) if got else 0.0
    raw = [x[:, flags] * predictor.sd[flags] + predictor.mu[flags] > 0.5 for x in seen]
    y_test, y_train = [np.array([c["label4"] == "used" for c in e["candidates"]]) for e in dev], b.y == 1
    for j, n in enumerate(names):
        gone = np.isnan(v[:, f.index(n)])
        out[n] = {"train": gap((gone[i], y_train[i]) for i in asks.values()), "test": gap((x[:, j], y) for x, y in zip(raw, y_test))}
    worst = max((abs(g) for d in out.values() for g in d.values()), default=0.0)
    return {"name": "missing_by_answer", "state": "warn" if worst > limit else "pass", "value": worst, "limit": limit, "gaps": out}


# ---------- ④ 누수: 전처리 ----------

def scaling(b, v, predictor, seen):
    """평균과 표준편차가 가르친 줄에서만 셈한 것과 같고, 결측은 늘 0 과 표시 1 로 채웠나"""
    from app import model
    np, f = b.np, b.cfg["features"]
    x = model.columns(f, b.train.blanked(v, f, b.cfg["blank"], b.cfg["seed"]))
    mu, sd = x.mean(0), x.std(0)
    sd = np.where(sd < 1e-3, 1.0, sd)
    off = float(max(np.abs(predictor.mu - mu).max(), np.abs(predictor.sd / sd - 1).max()))
    raw, filled, own = np.vstack(seen) * predictor.sd + predictor.mu, 0, model.owners(f)
    for g in dict.fromkeys(own):
        at = [i for i, o in enumerate(own) if o == g]
        if g != "name":
            gone = raw[:, at[0]] > 0.5
            filled += int((np.abs(raw[gone][:, at[1:]]) > 1e-6).sum())
    return {"name": "scaling_from_train_only", "state": "fail" if off > 1e-5 or filled else "pass", "value": off, "limit": 1e-5, "wrongly_filled": filled}


# ---------- ⑤ 라벨 섞기 ----------

def shuffled(b, times, limit, start=0):
    """라벨을 섞어 기록부터 다시 만들고 다시 배운 모델 둘을 씨앗마다 짝지어 견줌. 씨앗마다 다른 묶음을 validation 으로 씀.
    - 섞음: validation 이 아닌 논문의 타깃만 논문 안에서 섞음
    - 견줄 모델: 같은 섞기에 validation 논문의 타깃까지 섞어, 진짜 정답을 어디서도 읽지 않음
    푸는 문제와 채점은 둘 다 진짜 정답으로. 둘의 차이는 validation 의 정답이 자료에 있었나뿐이라, 새지 않으면 거의 0.
    무작위(16.7% 둘레)와 견주지 않는 까닭: 정답이 드문 값에 몰려 있어 아무것도 배우지 못한 모델도 17~23% 가 나옴(sd-web3 가 잰 것)"""
    at, got, blind, floors = {id(r): i for i, r in enumerate(b.rows)}, [], [], []
    papers = {p: b.np.flatnonzero(b.paper == p) for p in sorted(set(b.paper.tolist()))}

    def score(y, f, seed):
        pairs = [r if (i := at.get(id(r))) is None else {**r, "label": int(y[i]), "label4": "used" if y[i] else "unknown"} for r in b.pairs]
        v, vq = b.tables(pairs, None)  # 가리는 일은 학습 코드에 맡김: 거기서 새면 여기서 드러남
        mine = b.fold != f
        return mean(b.score(v, y, mine, vq, b.asked_fold == f, seed))
    for seed in range(start, start + times):
        f, rng = b.tested[seed % len(b.tested)], b.np.random.default_rng(seed)
        every = b.y.copy()
        for i in papers.values():
            every[i] = rng.permutation(every[i])
        got.append(score(b.np.where(b.fold == f, b.y, every), f, seed))
        blind.append(score(every, f, seed))
        floors.append(chance([b.asked[i][1] for i in b.np.flatnonzero(b.asked_fold == f)]))
    m, lo, hi = interval([g - c for g, c in zip(got, blind, strict=True)])
    return {"name": "shuffled_labels", "state": "fail" if lo > limit else "pass", "value": lo, "limit": limit, "mean": m, "interval": [lo, hi],
            "recall": mean(got), "blind_recall": mean(blind), "random": mean(floors), "each": got, "each_blind": blind}


# ---------- ⑥ 학습과 서빙의 대조(결정 123) ----------

def apart(want, got):
    """두 묶음의 가장 큰 어긋남. 한쪽이라도 NaN 이나 무한대가 있으면 None: 빼면 NaN 이 되고, max 는 NaN 을 조용히 버려 '같다'가 됨"""
    import numpy as np
    return float(np.abs(want - got).max()) if np.isfinite(want).all() and np.isfinite(got).all() else None


def compared(name, off, limit, **more):
    return {"name": name, "state": "pass" if off is not None and off <= limit else "fail", "value": NOT_FINITE if off is None else off, "limit": limit, **more}


def trained_scores(b, v):
    """같은 설정과 씨앗으로 다시 가르쳐(늘 같은 모델) 학습기 자신이 내는 확신도의 점수. 서빙의 점수 함수(app/model.py 의 SCORES)는 부르지 않음.
    LightGBM: 라이브러리의 예측에, 학습이 정답으로 정하는 보정값(곱하기와 더하기. train.py 의 fit_lgbm 과 같은 셈)을 씌움. 견줄 점수는 보지 않음"""
    import numpy as np
    from app import model
    cfg, trees = b.cfg, []
    if cfg["learner"] == "lgbm":
        import lightgbm
        real = lightgbm.train
        lightgbm.train = lambda *a, **k: trees.append(real(*a, **k)) or trees[-1]  # 학습 코드는 나무를 돌려주지 않아 지나갈 때 받아 둠
        try:
            b.train.fit_table(v, b.y, cfg, b.asks)
        finally:
            lightgbm.train = real
        s = trees[0].predict(b.train.blanked(v, cfg["features"], cfg["blank"], cfg["seed"]))
        line = b.train.fit_logreg(((s - s.mean()) / s.std())[:, None], b.y, {"l2": 1.0})[0]
        size = float(f"{line['w'][0] / s.std():.6g}")
        return size * trees[0].predict(v) + float(f"{line['b'] - size * s.mean():.6g}")
    p, mu, sd, _ = b.train.fit_table(v, b.y, cfg, b.asks)
    x = (model.columns(cfg["features"], v) - mu) / sd
    if cfg["learner"] in ("logreg", "lda"):
        return x @ p["w"] + p["b"]
    if cfg["learner"] == "mlp":
        return np.mean([np.maximum(x @ n["w1"] + n["b1"], 0) @ n["w2"] + n["b2"] for n in p["nets"]], axis=0)
    raise CheckError(f"학습기 자신의 점수를 셈하는 법이 없는 분류기: {cfg['learner']}")


def same_scores(b, v, predictor):
    """parity: 학습기가 낸 답과, 이미지에 들어갈 모델 파일을 서빙 코드로 읽은 답이 모든 학습 줄에서 같은가. 배율이나 절편만 달라도 다른 것"""
    from app import model
    got = predictor.scores((model.columns(predictor.features, v) - predictor.mu) / predictor.sd)
    return compared("serving_scores_as_trained", apart(trained_scores(b, v), got), SAME_TREES if b.cfg["learner"] == "lgbm" else SAME_OTHERS, rows=len(v))


def same_values(b, v, predictor, folds):
    """skew: 학습 때 센 피처 값과 서빙이 세는 값이 같은가. 학습은 못 볼 연구(자기 묶음, 같은 달이나 나중)를 가리고 셈.
    여기서는 그 연구를 아예 뺀 기록을 서빙에게 주고 서빙이 답할 때와 같은 길(Predictor.table)로 셈"""
    from app import model
    by, whole, seen, offs = {}, predictor.record, 0, []
    if len(whole.used) != len(folds):
        raise CheckError("모델 파일의 쓴 기록이 학습 자료의 것과 다름")
    for i, r in enumerate(b.rows):
        if r["month"]:
            by.setdefault((r["purpose"], r["fold"], r["month"]), []).append(i)
    want, asks = (model.columns(predictor.features, v) - predictor.mu) / predictor.sd, []
    for key in sorted(by):  # 볼 연구가 하나도 없는 맨 처음 연구는 물을 수 없음(기록이 비면 서빙의 기록을 만들지 못함)
        left = [j for j, f in enumerate(folds) if f != key[1] and whole.when[j] < model.month_number(key[2])]
        if left:
            asks.append((key, left))
    if not asks:
        raise CheckError("학습과 서빙의 피처 값을 견줄 물음이 없음")
    asks = random.Random(0).sample(asks, min(SAMPLED, len(asks)))
    try:
        for key, left in asks:
            at = by[key]
            predictor.record = model.Record([whole.used[j] for j in left], whole.vectors[left], [whole.months[j] for j in left],
                                            whole.tags, whole.about, [whole.domains[j] for j in left])
            predictor.record.now = model.month_number(key[2])
            got = predictor.table(key[0], [b.rows[i]["candidate"] for i in at], [b.rows[i]["kind"] for i in at])
            offs.append(apart(want[at], got))
            seen += len(at)
    finally:
        predictor.record = whole
    return compared("serving_features_as_trained", None if None in offs else max(offs), SAME_VALUES, asked=len(asks), rows=seen)


# ---------- 모으기 ----------

WHAT = {"overfit": "과적합: train과 validation의 차이", "same_study": "train과 test의 같은 논문, 저장소, 글", "group_split": "저장소를 함께 쓰는 논문이 갈림", "own_group_in_reference": "비슷한 연구 참조에 든 자기 그룹", "same_purpose": "train과 test의 사실상 같은 목적 글", "same_purpose_in_reference": "그룹이 다른데 목적 글이 같은 논문",
        "time_order": "배운 연구가 test보다 먼저 나옴", "answer_in_purpose": "목적 글에 적힌 정답 이름", "features_ignore_answers": "정답을 보고 만든 피처",
        "features_ignore_self_and_future": "자신이나 나중 연구를 본 피처", "missing_by_answer": "정답에 따라 다른 결측 비율",
        "scaling_from_train_only": "test에서 온 평균, 표준편차, 채운 값", "shuffled_labels": "라벨을 섞어도 맞히나",
        "validation_told_by_record": "validation 문제에서 '기록에 없음'이 정답을 드러냄",
        "serving_scores_as_trained": "학습한 모델과 서빙하는 모델의 점수가 다름(parity)", "serving_features_as_trained": "학습과 서빙의 피처 값이 다름(skew)"}
VERDICTS = ("정상", "과적합", "과소적합", "데이터 부족", "판정 못 함")


def measure(a, encoder, reports):
    import train
    from app import model
    lim, cfg, lines = read_limits(a.limits), train.read_config(a.config), lambda n: [json.loads(x) for x in (Path(a.data) / n).read_text(encoding="utf-8").splitlines()]
    if encoder is None:
        from app.encoder import E5Small
        # 기계의 코어가 아니라 묶인 코어의 수만큼(Makefile 의 CORES). unseen.py 의 cores 와 같지만, 학습 이미지에는 그 파일이 없다
        encoder = E5Small(a.encoder, workers=len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1)
    pairs, dev, encoder, took, checks, t0 = lines("pairs.jsonl"), lines("devset.jsonl"), train.Once(encoder), {}, [], time.perf_counter()

    def add(step, *args):
        t = time.perf_counter()
        got = step(*args)
        checks.append({**got, "what": WHAT[got["name"]], "seconds": round(time.perf_counter() - t, 1)})
        return got
    add(overlapping, a.data, a.gate)
    predictor, _ = model.load(a.out, encoder)
    if predictor.features != cfg["features"] or predictor.learner != cfg["learner"]:
        raise CheckError("모델 파일이 지금 설정으로 배운 것이 아님")
    if not all("group" in r for r in (*pairs, *dev)):
        raise CheckError("자료 판에 그룹(group) 칸이 없음")
    add(split_groups, pairs, dev)
    add(twins, pairs, dev, encoder, lim["same_purpose_cosine"])
    add(same_purpose_again, pairs)
    add(in_order, pairs, dev, predictor.record)
    add(told, dev)
    b = Bench(pairs, encoder, cfg)
    record, folds = train.make_record(pairs, encoder, cfg["features"])
    v, seen = train.taught_values(b.rows, record, folds, encoder, cfg["features"]), tables_of(predictor, dev)
    add(flipped, predictor, dev, seen)
    add(tampered, b, record, folds)
    add(own_group, b, record, train.recorded(pairs), dev)
    add(missing, b, v, predictor, dev, seen, lim["missing_gap"])
    add(scaling, b, v, predictor, seen)
    add(same_scores, b, v, predictor)
    add(same_values, b, v, predictor, folds)
    add(shuffled, b, lim["shuffles"], lim["shuffled_over_blind"])
    add(told_by_record, b.asked, pairs)
    add(overfitting, b, lim["curve"]["gap"])
    t = time.perf_counter()
    curve, floor = learning_curve(b, lim["curve"]["fractions"], lim["curve"]["seeds"]), chance([y for _, y in b.asked])
    shape = {**verdict_of(curve, floor, lim["curve"]), "random": floor}
    with open(reports / "learning_curve.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(curve[0]), lineterminator="\n")
        w.writeheader()
        w.writerows({k: round(x, 4) if isinstance(x, float) else x for k, x in r.items()} for r in curve)
    draw_curve(curve, floor, reports / "learning_curve.png")
    took["learning_curve"] = round(time.perf_counter() - t, 1)
    return checks, {**took, "all": round(time.perf_counter() - t0, 1)}, shape


def tell_mlflow(run_id, report, reports, data_hash=None):
    uri = os.environ.get("FOGMAP_MLFLOW_URI")
    if not uri or not run_id:
        return
    os.environ.setdefault("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "2")
    from mlflow import MlflowClient
    client = MlflowClient(uri)
    for p in sorted(reports.iterdir()):
        client.log_artifact(run_id, str(p), "reports")
    client.set_tag(run_id, "checks", report["result"])
    if data_hash:  # 수업 템플릿 8절. 학습(train.py)은 파라미터로만 남김
        client.set_tag(run_id, "data_hash", data_hash)
    client.set_tag(run_id, "overfit_warning", str("overfit" in report["warnings"]).lower())
    by = {c["name"]: c for c in report["checks"]}
    for key, name, field in (("cv_train_recall_at_3", "overfit", "train_recall"), ("cv_validation_recall_at_3", "overfit", "validation_recall"),
                             ("overfit_gap", "overfit", "value"), ("shuffled_recall_at_3", "shuffled_labels", "recall")):
        if name in by:
            client.log_metric(run_id, key, by[name][field])
    if report["curve"]:
        client.set_tag(run_id, "curve_verdict", report["curve"]["verdict"])
        for key in ("gap", "rise_last_step", "from_best", "validation_over_random"):
            client.log_metric(run_id, f"curve_{key}", report["curve"][key][0])
    if report["exit_code"]:
        client.set_terminated(run_id, "FAILED")


def run(a, encoder=None):
    out = Path(a.out)
    reports = out / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    for p in reports.iterdir():
        p.unlink()
    stage_path = out / "stage.json"
    stage = json.loads(stage_path.read_text(encoding="utf-8")) if stage_path.exists() else {"exit_code": HELD, "reasons": ["학습 기록이 없음"]}
    report = {"result": "held", "exit_code": HELD, "warnings": [], "reasons": [], "checks": [], "seconds": {}, "curve": None}
    if stage["exit_code"]:  # 학습이 떨어졌으면 그 까닭을 그대로 둠
        report["reasons"] = ["학습이 끝나지 않아 점검하지 않음"]
    else:
        try:
            report["checks"], report["seconds"], report["curve"] = measure(a, encoder, reports)
            bad = [c for c in report["checks"] if c["state"] == "fail"]
            report.update(warnings=[c["name"] for c in report["checks"] if c["state"] == "warn"], exit_code=FAILED if bad else OK,
                          result="fail" if bad else "pass", reasons=[f"점검에 걸림: {c['what']} ({c['name']} {c['value']}, 문턱 {c['limit']})" for c in bad])
        except Exception as e:  # 파이썬 기본 끝 코드 1 은 '탈락'이라 오류는 모두 2 로
            report["reasons"] = [str(e) if isinstance(e, CheckError) else f"점검 오류: {type(e).__name__}"]
            last = traceback.extract_tb(e.__traceback__)[-1]
            print(f"오류 자리: {Path(last.filename).name}:{last.lineno}", file=sys.stderr)
    save(reports / "checks.json", report)
    try:
        tell_mlflow(stage.get("mlflow_run_id"), report, reports, stage.get("data_hash"))
    except Exception as e:
        report.update(exit_code=report["exit_code"] or HELD, reasons=[*report["reasons"], f"점검을 학습 기록에 남기지 못함: {type(e).__name__}"])
        report["result"] = "held" if report["exit_code"] == HELD else report["result"]
        save(reports / "checks.json", report)
    if report["exit_code"]:
        for name in ("model.json", "card.json"):  # 이것이 없으면 이미지가 만들어지지 않음
            (out / name).unlink(missing_ok=True)
        if not stage["exit_code"]:
            stage.update(exit_code=report["exit_code"], reasons=[*stage.get("reasons", []), *report["reasons"]])
    save(stage_path, {**stage, "checks": {c["name"]: c["state"] for c in report["checks"]}, "check_warnings": report["warnings"],
                      "curve_verdict": (report["curve"] or {}).get("verdict")})
    for c in report["checks"]:
        print(f"[{ {'pass': '통과', 'warn': '경고', 'fail': '탈락'}[c['state']]}] {c['what']}: {show(c['value'])} (문턱 {show(c['limit'])}), {c['seconds']}초")
    if c := report["curve"]:
        print("학습 곡선 판정:", c["verdict"], *(f"{n} {100 * c[k][0]:+.1f}%p ({100 * c[k][1]:+.1f}~{100 * c[k][2]:+.1f})" for n, k in (
            ("train - validation", "gap"), ("마지막 걸음에서 오른 양", "rise_last_step"), ("무작위보다", "validation_over_random"))), sep=" | ")
    print({OK: "점검 통과", FAILED: "점검 탈락", HELD: "점검하지 못함"}[report["exit_code"]], report["seconds"].get("all", ""), "초")
    for r in report["reasons"]:
        print("-", r)
    return report["exit_code"]


def show(x):
    return f"{x:.4g}" if isinstance(x, float) else x


def save(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def parse(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--encoder", default="/encoder")
    ap.add_argument("--gate", default=str(HERE / "gate.yaml"))
    ap.add_argument("--config", default=str(HERE / "model_config.yaml"))
    ap.add_argument("--limits", default=str(HERE / "checks.yaml"))
    return ap.parse_args(argv)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    from train import with_openmp
    with_openmp()
    sys.exit(run(parse()))
