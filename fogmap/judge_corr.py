"""판정 모델의 피처를 늘려 보고, 피처끼리의 상관을 세기(결정 076). 계획은 판 기록 문서의 '피처 늘리기와 피처끼리의 상관'.

    python -m fogmap.judge_corr prep   --work F --model-dir E5       # F: judge_more 작업 폴더의 world, public, texts, emb 를 옮겨 둔 곳
    python -m fogmap.judge_corr other  --work F --data 자료판 --grown G --repos R1 R2 --papers P/papers.json --hold M/hold.json   # 다른 분야의 기록
    python -m fogmap.judge_corr gap    --work F                      # '다른 분야에서 썼나'가 틀린 답을 뽑는 법 때문에 갈리는지
    python -m fogmap.judge_corr stats  --work F                      # 단계 1: 분포, 타깃과의 관계, 피처끼리의 상관, 겹침
    python -m fogmap.judge_corr fit    --work F --seed 1 --fold 0    # 단계 2: 하나씩 더하고 빼기(안쪽 검증). --ways 로 일부만
    python -m fogmap.judge_corr table  --work F
    python -m fogmap.judge_corr linear --work F --keep 이름,이름      # 단계 3: 방정식 꼴의 모델과 신경망 견주기

- 2024-01 보다 먼저 나온 논문만 씀. 마지막 시험 자리는 이 자료에 없음
- F 는 커밋하지 않는 폴더. 화면과 결과에는 건수와 피처 이름만
"""
import argparse
import math
import random
import time
from collections import Counter
from pathlib import Path

from fogmap import judge_compare as jc
from fogmap import judge_features as jf
from fogmap import judge_mix as jm
from fogmap import judge_more as jr
from fogmap import judge_new as jn
from fogmap import judge_purpose as jq
from fogmap import judge_select as js

NAMES = {  # 피처 → 사람에게 보이는 이름
    "name": "이름이 닮았나", "near20r": "비슷한 연구가 썼나", "fit_task": "하는 일이 맞나", "fit_data": "자료가 맞나",
    "desc": "설명이 닮았나", "popular": "많이 쓰이나", "recent": "요즘도 쓰이나", "overlap": "이름이 글에 있나",
    "best": "가장 닮은 한 곳", "kind_task": "종류: 과제", "kind_method": "종류: 방법", "kind_package": "종류: 도구",
    "elsewhere": "다른 분야에서 썼나"}
NOW = ("near20r", "fit_task", "fit_data")       # 지금 신경망 옆에 붙는 것(name 은 신경망이 글째로 봄)
KIND = ("kind_task", "kind_method", "kind_package")
MORE = ("desc", "popular", "recent", "overlap", "best", KIND, "elsewhere")
RECORD = ("near20r", "popular", "recent", "best")  # 쓴 기록에서 온 것: '모름'이 언제나 같음
ALWAYS = ("overlap", *KIND, "name")              # 모름이 없는 것
SIZE, HIGH, VIF, CLOSE = 5.0, 0.7, 5.0, 0.01     # 칸의 크기, 많이 겹침의 기준 둘, AUC 가 비슷하다고 보는 차이
BINS = 5


# ---------- 자료 ----------

def early(world):
    """2024-01 보다 먼저 나온 논문만(달을 모르는 것은 자료 판과 같이 둠)"""
    p = {i: x for i, x in world["projects"].items() if (x["month"] or "") < jm.CUTOFF}
    return {"projects": p, "keywords": {i: k for i, k in world["keywords"].items() if i in p}}


def about_texts():
    return {jf.about(*k) for k in jf.PUBLIC} - {""}


def cmd_prep(a):
    import numpy as np
    d = early(jm.read(a.work / "world.json"))
    w, folds = jn.World(d["projects"], d["keywords"]), set(range(jm.FOLDS))
    out = {}
    for f in sorted(folds):
        qs, few = jn.questions(w, f, folds - {f}, True, f)
        out[f] = {"dev": qs, "train": jn.lines_of(w, folds - {f}, True, f)}
        print("묶음", f, "문제", dict(Counter(q["kind"] for q in qs)), dict(few), "학습 줄", len(out[f]["train"]))
    jm.write(a.work / "early.json", {"world": d, "splits": out, "lines": jn.lines_of(w, folds, True, 0)})
    jf.PUBLIC.update({tuple(k.split("|", 1)): v for k, v in jm.read(a.work / "public.json").items()})
    texts = jm.read(a.work / "texts.json")
    new = sorted(about_texts() - set(texts))
    jm.service()
    from app.encoder import E5Small
    jm.rest()
    got = E5Small(a.model_dir, workers=4).encode(new).astype(np.float32)
    jm.write(a.work / "texts2.json", texts + new)
    np.save(a.work / "emb2.npy", np.vstack([np.load(a.work / "emb.npy"), got]))
    print("논문", len(w.p), "문제", sum(len(v["dev"]) for v in out.values()), "새 설명 글", len(new))


def other_domains(rows, when, papers, repos):
    """우주 아닌 줄 → 나온 달을 아는 연구들 [(달, [[종류, 이름 열쇠]])]. papers, repos: 뺄 논문 번호와 저장소"""
    by = {}
    for r in rows:
        if r["domain"] != "space" and r["label"] == 1:
            b = by.setdefault(jq.paper_key(r["purpose"]), {"repos": set(), "used": set()})
            b["repos"] |= {x.lower() for x in (r["repo"], *(r.get("repos") or ()))}
            b["used"].add((r["kind"], jc.cand_name(r["candidate"])))
    kept = {k: b for k, b in by.items() if jq.ident(k) not in papers and not b["repos"] & repos}
    out = [(m, sorted(map(list, b["used"]))) for _, b in sorted(kept.items()) if (m := min((when[x] for x in b["repos"] if x in when), default=None))]
    return out, len(by), len(by) - len(kept)


def cmd_other(a):
    rows = jm.load_rows(a)
    held, more = set(jm.read(a.hold)["ids"]), jm.read(a.papers)
    repos = held | {r["repo"].lower() for r in rows if r["domain"] == "space"} | {x for p in more.values() for x in p["repos"]}
    out, n, off = other_domains(rows + jc._read_jsonl(a.grown), jm.months(a.repos), set(jm.read(a.work / "world.json")["projects"]) | set(more), repos)
    jm.write(a.work / "other.json", out)
    print("다른 분야 논문", n, "우주나 시험 자리와 겹쳐 뺌", off, "달을 앎", len(out), "2024-01 앞", sum(m < jm.CUTOFF for m, _ in out))


def add_other(w, work):
    w.other = [jf.Project(f"다른 분야 {i}", f"다른 분야 {i}", "other", m, {tuple(u) for u in used}) for i, (m, used) in enumerate(jm.read(work / "other.json"))]


def load(a):
    import numpy as np
    d = jm.read(a.work / "early.json")
    w = jn.World(d["world"]["projects"], d["world"]["keywords"])
    add_other(w, a.work)
    jf.PUBLIC.update({tuple(k.split("|", 1)): v for k, v in jm.read(a.work / "public.json").items()})
    texts, vecs = jm.read(a.work / "texts2.json"), np.load(a.work / "emb2.npy")
    at = {t: i for i, t in enumerate(texts)}
    jf.VECTORS.update({t: vecs[at[t]] for t in {x["text"] for x in w.p.values()} | about_texts()})
    return np, w, d, vecs, at


def values(np, w, vecs, at, names, items, train):
    """(줄 × 피처) 값. 모름은 nan. 새는 답 검사는 jf.table 이 먼저 돌림"""
    hist = [n for n in names if n != "name"]
    v = np.array(jn.columns(w, hist, items, train), dtype=np.float64).reshape(len(items), len(hist), 2)
    v = np.where(v[..., 1] == 1, np.nan, v[..., 0])
    cos = np.array([float(vecs[at[w.p[r["id"]]["text"]]] @ vecs[at[w.label(r["kind"], r["name"])]]) for r in items])
    return np.column_stack([cos if n == "name" else v[:, hist.index(n)] for n in names])


# ---------- 셈 ----------

def ranks(np, x):
    """같은 값은 평균 순위"""
    _, inv, n = np.unique(x, return_inverse=True, return_counts=True)
    return (np.cumsum(n) - (n - 1) / 2)[inv]


def corr(np, a, b):
    a, b = a - a.mean(), b - b.mean()
    d = math.sqrt(float(a @ a) * float(b @ b))
    return float(a @ b) / d if d > 1e-12 else math.nan


def spearman(np, a, b, group=None):
    """둘 다 아는 줄에서만. group 이 있으면 문제 안의 순위로(문제끼리의 차이를 지움)"""
    ok = ~(np.isnan(a) | np.isnan(b))
    if ok.sum() < 3:
        return math.nan
    a, b = a[ok], b[ok]
    if group is None:
        return corr(np, ranks(np, a), ranks(np, b))
    g, ra, rb = group[ok], np.zeros(len(a)), np.zeros(len(a))
    for idx in np.split(np.argsort(g, kind="stable"), np.cumsum(np.unique(g, return_counts=True)[1])[:-1]):
        for r, x in ((ra, a), (rb, b)):
            t = ranks(np, x[idx])
            r[idx] = (t - t.mean()) / len(idx)
    return corr(np, ra, rb)


def auc_rows(np, x, y, group, paper):
    """문제마다 (논문, AUC): 아는 정답과 아는 틀린 답의 짝에서 정답이 높은 비율(같으면 반)"""
    out = []
    ok = ~np.isnan(x)
    for g in np.unique(group):
        i = np.flatnonzero((group == g) & ok)
        p, n = x[i][y[i] == 1], x[i][y[i] == 0]
        if len(p) and len(n):
            d = p[:, None] - n[None, :]
            out.append((paper[i[0]], float((d > 0).mean() + (d == 0).mean() / 2)))
    return out


def told_by_rest(np, v, names, j):
    """나머지 피처로 j 를 맞히는 정도 R². 나머지의 모름은 평균으로 채우고 모름 표시를 함께 넣음"""
    ok = ~np.isnan(v[:, j])
    rest = [k for k in range(len(names)) if k != j and not (names[j] in KIND and names[k] in KIND)]
    x = v[ok][:, rest]
    miss = np.isnan(x)
    x = np.where(miss, np.nanmean(x, axis=0), x)
    x = np.column_stack([np.ones(len(x)), x, miss])
    y = v[ok, j]
    left = y - x @ np.linalg.lstsq(x, y, rcond=None)[0]
    whole = float(((y - y.mean()) ** 2).sum())
    return 1 - float(left @ left) / whole if whole > 1e-12 else 0.0  # 늘 같은 값이면 겹칠 것도 없음


def bins(np, x, y):
    """값의 구간마다 (아래, 위, 줄 수, 정답의 비율). 값이 몇 가지뿐이면 값마다"""
    ok = ~np.isnan(x)
    x, y = x[ok], y[ok]
    if len(np.unique(x)) <= BINS:
        parts = [x == u for u in np.unique(x)]
    else:
        at = np.searchsorted(np.unique(np.quantile(x, np.arange(1, BINS) / BINS)), x, side="right")
        parts = [at == k for k in np.unique(at)]
    return [(float(x[p].min()), float(x[p].max()), int(p.sum()), float(y[p].mean())) for p in parts]


def heavy_pairs(names, pooled, inside):
    """많이 겹치는 짝: 두 상관 가운데 하나라도 크기가 HIGH 이상. 종류 칸끼리는 뺌"""
    return [(a, b) for i, a in enumerate(names) for j, b in enumerate(names[:i])
            if not (a in KIND and b in KIND) and any(abs(m[i][j]) >= HIGH for m in (pooled, inside))]


def settle(pairs, auc):
    """겹치는 짝마다 하나만 남김 → 뺄 것 {피처: 남긴 짝}. 지금 쓰는 것은 빼지 않음"""
    now, out = {"name", *NOW}, {}
    for a, b in sorted(pairs, key=lambda p: -max(abs(auc[n] - 0.5) for n in p)):
        if a in out or b in out or (a in now and b in now):
            continue
        far = {n: abs(auc[n] - 0.5) for n in (a, b)}
        if a in now or b in now:
            lose = b if a in now else a
        else:
            lose = min((a, b), key=lambda n: (far[n], n))
        out[lose] = b if lose == a else a
    return out


def cmd_stats(a):
    np, w, d, vecs, at = load(a)
    names, items, folds = list(NAMES), d["lines"], set(range(jm.FOLDS))
    v = values(np, w, vecs, at, names, items, folds)
    y = np.array([r["y"] for r in items])
    paper = np.array([r["id"] for r in items])
    group = np.unique([f"{r['id']}|{r['kind']}" for r in items], return_inverse=True)[1]
    known = ~np.isnan(v[:, names.index("near20r")])
    out = {"names": names, "lines": len(items), "right": int(y.sum()), "groups": int(group.max()) + 1, "papers": len(set(paper)), "one": {}}
    print("학습 줄", len(items), "정답", int(y.sum()), "문제", out["groups"], "논문", out["papers"])
    for j, n in enumerate(names):
        x = v[:, j]
        ok = ~np.isnan(x)
        rows = auc_rows(np, x, y, group, paper)
        r2 = told_by_rest(np, v, names, j)
        out["one"][n] = {
            "quart": [float(q) for q in np.quantile(x[ok], (0, .25, .5, .75, 1))], "miss": float(1 - ok.mean()),
            "miss_right": float(1 - ok[y == 1].mean()), "miss_wrong": float(1 - ok[y == 0].mean()), "bins": bins(np, x, y),
            "rho": spearman(np, x, y.astype(float)), "auc": sum(r for _, r in rows) / len(rows), "auc_ci": js.cluster_ci(rows), "auc_n": len(rows),
            "r2": r2, "vif": 1 / max(1 - r2, 1e-9)}
        for what, keep in (("auc_new", ~known), ("auc_old", known)):  # 쓴 기록이 없는 후보끼리, 있는 후보끼리
            part = auc_rows(np, np.where(keep, x, np.nan), y, group, paper)
            out["one"][n][what] = [sum(r for _, r in part) / len(part), *js.cluster_ci(part), len(part)] if part else None
    for what, g in (("pooled", None), ("inside", group)):
        out[what] = [[1.0 if i == j else spearman(np, v[:, i], v[:, j], g) for j in range(len(names))] for i in range(len(names))]
    marks = {"record": "쓴 기록", "desc": "설명", "fit_task": "하는 일", "fit_data": "자료"}
    m = {k: np.isnan(v[:, names.index("near20r" if k == "record" else k)]).astype(float) for k in marks}
    out["marks"] = {"names": list(marks.values()), "corr": [[corr(np, x, z) for z in m.values()] for x in m.values()]}
    assert all((np.isnan(v[:, names.index(n)]) == ~known).all() for n in RECORD)  # 쓴 기록에서 온 것은 모름이 같음
    pairs = heavy_pairs(names, out["pooled"], out["inside"])
    out["heavy"], out["high_vif"] = pairs, [n for n in names if out["one"][n]["vif"] >= VIF]
    out["dropped"] = settle(pairs, {n: out["one"][n]["auc"] for n in names})
    out["flat"] = [n for n in names if out["one"][n]["quart"][0] == out["one"][n]["quart"][-1]]  # 늘 같은 값: 잴 것이 없음
    jm.write(a.work / "stats.json", out)
    for n in names:
        o = out["one"][n]
        print(f"{NAMES[n]:12} 모름 {100*o['miss']:.0f}% (정답 {100*o['miss_right']:.0f}, 틀린 답 {100*o['miss_wrong']:.0f}) 사분위 {[round(q, 3) for q in o['quart']]} "
              f"타깃 상관 {o['rho']:+.2f} AUC {o['auc']:.3f} ({o['auc_ci'][0]:.3f}~{o['auc_ci'][1]:.3f}) VIF {o['vif']:.1f}")
        print("     구간의 1 비율", [f"{100*b[3]:.0f}%({b[2]})" for b in o["bins"]], "기록 없는 후보 AUC", o["auc_new"] and [round(z, 3) for z in o["auc_new"]])
    for what in ("pooled", "inside"):
        print(what)
        for i, n in enumerate(names):
            print(f"{NAMES[n]:12}", " ".join(f"{z:+.2f}" for z in out[what][i][:i]))
    print("모름끼리", out["marks"])
    print("많이 겹치는 짝", [(NAMES[p], NAMES[q]) for p, q in pairs], "VIF 큼", out["high_vif"], "정리로 뺌", out["dropped"], "늘 같은 값", out["flat"])


def first_uses(w):
    """(종류, 이름) → [(달, 묶음, 논문)] 이른 차례"""
    out = {}
    for i, p in w.p.items():
        for k, v in p["used"].items():
            for n in v:
                if p["month"]:
                    out.setdefault((k, n), []).append((p["month"], p["fold"], i))
    return {k: sorted(v) for k, v in out.items()}


def cmd_gap(a):
    """우주에서 쓴 기록이 없는 후보에서 '다른 분야에서 썼나'의 비율. 이름이 나온 때를 맞춰서도 셈"""
    np, w, d, vecs, at = load(a)
    items = d["lines"]
    v = values(np, w, vecs, at, ["near20r", "elsewhere"], items, set(range(jm.FOLDS)))
    y, new, val, when = np.array([r["y"] for r in items]), np.isnan(v[:, 0]), v[:, 1], first_uses(w)
    group = np.unique([f"{r['id']}|{r['kind']}" for r in items], return_inverse=True)[1]
    paper = np.array([r["id"] for r in items])
    born = []  # 문제의 연구보다 먼저 우주의 다른 연구가 썼나(묶음을 가리지 않고)
    for r in items:
        month = w.p[r["id"]]["month"]
        born.append(bool(month) and any(m < month and i != r["id"] for m, _, i in when.get((r["kind"], r["name"]), ())))
    born, known = np.array(born), ~np.isnan(val)
    print("모름", f"{100 * (~known).mean():.1f}%", "우주 기록 없는 줄", int(new.sum()))
    for what, keep in (("모든 후보", known), ("우주 기록 있음", known & ~new), ("우주 기록 없음", known & new), ("  그중 때를 맞춘 것", known & new & born),
                       ("  그중 앞선 우주 연구가 없던 이름", known & new & ~born)):
        rows = auc_rows(np, np.where(keep, val, np.nan), y, group, paper)
        cell = [(int((keep & (y == k)).sum()), 100 * val[keep & (y == k)].mean() if (keep & (y == k)).any() else math.nan) for k in (1, 0)]
        ci = js.cluster_ci(rows) if rows else (math.nan, math.nan)
        print(f"{what}: 있음 정답 {cell[0][1]:.1f}% ({cell[0][0]}줄), 틀린 답 {cell[1][1]:.1f}% ({cell[1][0]}줄), "
              f"AUC {sum(r for _, r in rows) / max(len(rows), 1):.3f} ({ci[0]:.3f}~{ci[1]:.3f}) 문제 {len(rows)}")


# ---------- 단계 2 ----------

def flat_names(feats):
    return [n for f in feats for n in (f if isinstance(f, tuple) else (f,))]


def label(f):
    return "kind" if f == KIND else f


def ways(left):
    """왜 재나 → 켜는 피처들. left: 정리하고 남은 더할 피처"""
    full = [*NOW, *left]
    out = {"now": list(NOW), **{"+" + label(f): [*NOW, f] for f in left}, "full": full}
    fit = ("fit_task", "fit_data")
    out["-near20r"] = [f for f in full if f != "near20r"]
    out["-fit"] = [f for f in full if f not in fit]
    return out | {"-" + label(f): [g for g in full if g != f] for f in left}


def design(np, v, names, feats, blank=0.0, seed=0):
    """켠 피처의 값 칸과 모름 표시 칸. 쓴 기록에서 온 것은 표시 하나를 함께 쓰고 함께 비움(가르칠 때만)"""
    rng, cols = random.Random(seed), []
    groups = {}
    for f in flat_names(feats):
        groups.setdefault("record" if f in RECORD else f, []).append(f)
    for g, fs in groups.items():
        x = v[:, [names.index(f) for f in fs]].copy()
        if fs[0] not in ALWAYS:
            if blank:
                x[[rng.random() < blank for _ in range(len(x))]] = np.nan
            cols.append(np.isnan(x[:, :1]).astype(float))
        cols.append(np.where(np.isnan(x), 0.0, x))
    return np.hstack(cols)


def left_of(work):
    d = jm.read(work / "stats.json")
    return [f for f in MORE if f == KIND or f not in {*d["dropped"], *d["flat"]}]


def cmd_fit(a):
    np, w, d, vecs, at = load(a)
    names, folds, t0 = list(NAMES), set(range(jm.FOLDS)), time.perf_counter()
    f, sp = a.fold, d["splits"][str(a.fold)]
    tr, every = folds - {f}, ways(left_of(a.work))
    hold = a.work / f"cols.{f}.npz"
    if hold.exists():
        z = np.load(hold)
        v, vt = z["v"], z["vt"]
    else:
        v, vt = (values(np, w, vecs, at, names, r, tr) for r in (sp["train"], jn.flat(sp["dev"])))
        np.savez(hold, v=v, vt=vt)
    for k in a.ways.split(",") if a.ways else every:
        out = a.work / f"way.{k}.{a.seed}.{f}.json"
        if out.exists():
            continue
        x, xt = design(np, v, names, every[k], jn.BLANK, a.seed), design(np, vt, names, every[k])
        sc = jn.learn(np, w, vecs, at, sp["train"], sp["dev"], a.seed, (x.tolist(), xt.tolist()), SIZE)
        jm.write(out, {"rows": jn.score(w, sp["dev"], sc, tr, a.seed), "scores": sc})
    print("씨앗", a.seed, "묶음", f, round(time.perf_counter() - t0), "초")


def rows_of(work, way):
    return [r for p in sorted(work.glob(f"way.{way}.*.json")) for r in jm.read(p)["rows"]]


def decide(np_rows, base, left):
    """미리 적은 규칙: @3 이 뚜렷이 낫고 @5 가 뚜렷이 나쁘지 않은 것만 → [(차이, 피처)] 큰 것부터"""
    out = []
    for f in left:
        d3, d5 = (jr.diffs(np_rows["+" + label(f)], base, f"{k}|all") for k in jm.KS)
        if js.cluster_ci(d3)[1] < 0 and not js.cluster_ci(d5)[0] > 0:
            out.append((-sum(x for _, x in d3) / len(d3), label(f)))
    return sorted(out, reverse=True)


def cmd_table(a):
    p, left = jm.read(a.work / "early.json")["world"]["projects"], left_of(a.work)
    got = {k: rows_of(a.work, k) for k in ways(left)}
    if len({len(r) for r in got.values()}) > 1 or not got["now"]:
        raise SystemExit(f"빠진 조각이 있음 { {k: len(r) for k, r in got.items()} }")
    print("줄", len(got["now"]), "씨앗", len({r["seed"] for r in got["now"]}))
    cuts = {"모두": lambda r: True, "코드 있는 연구": lambda r: jr.source(p[r["group"]]) != "코드 없는 논문",
            "코드 없는 논문": lambda r: jr.source(p[r["group"]]) == "코드 없는 논문", **{k: lambda r, k=k: r["kind"] == k for k in jn.jh.KINDS}}
    for name, keep in cuts.items():
        part = {k: [r for r in v if keep(r)] for k, v in got.items()}
        print(f"\n[{name}] 지금 셋 " + " / ".join(js.pct([(r["group"], 1 - r[f"{k}|all"]) for r in part["now"]]) for k in jm.KS))
        for k in part:
            if k == "now":
                continue
            base = "full" if k.startswith("-") else "now"
            for what in (("all", "unseen") if name == "모두" else ("all",)):
                print(f"  {k:10} {what:6} ({base}와)", *jr.compare(part[k], part[base], what))
    print("\n더하는 규칙에 걸린 것", decide(got, got["now"], left))


# ---------- 단계 3 ----------

def logistic(np, x, y, l2=1.0, steps=50):
    """계급 가중 로지스틱 회귀(뉴턴). x 는 평균 0, 표준편차 1. 돌려줌: (무게, 절편)"""
    x1 = np.column_stack([x, np.ones(len(x))])
    c = np.where(y == 1, len(y) / (2 * y.sum()), len(y) / (2 * (1 - y).sum()))
    b, reg = np.zeros(x1.shape[1]), np.r_[np.full(x.shape[1], l2), 1e-9]
    for _ in range(steps):
        q = 1 / (1 + np.exp(-x1 @ b))
        step = np.linalg.solve((x1 * (c * q * (1 - q))[:, None]).T @ x1 + np.diag(reg), x1.T @ (c * (q - y)) + reg * b)
        b -= step
        if abs(step).max() < 1e-8:
            break
    return b[:-1], float(b[-1])


def column_names(feats):
    seen, out = set(), []
    groups = {}
    for f in flat_names(feats):
        groups.setdefault("record" if f in RECORD else f, []).append(f)
    for g, fs in groups.items():
        if fs[0] not in ALWAYS and g not in seen:
            out.append(("쓴 기록" if g == "record" else NAMES[g]) + " 모름")
        out += [NAMES[f] for f in fs]
    return out


def cmd_linear(a):
    np, w, d, vecs, at = load(a)
    names, folds = list(NAMES), set(range(jm.FOLDS))
    keep = [KIND if k == "kind" else k for k in (a.keep or "").split(",") if k]
    feats, way = ["name", *NOW, *keep], a.way or ("+" + a.keep if a.keep else "now")
    lines, weights, agree, top = [], [], [], []
    for f, sp in ((int(k), v) for k, v in d["splits"].items()):
        z = np.load(a.work / f"cols.{f}.npz")
        x, xt = design(np, z["v"], names, feats), design(np, z["vt"], names, feats)
        mu, sd = x.mean(0), x.std(0) + 1e-9
        b, _ = logistic(np, (x - mu) / sd, np.array([r["y"] for r in sp["train"]], dtype=float))
        weights.append(b)
        sc = ((xt - mu) / sd @ b).reshape(len(sp["dev"]), -1)
        for s in jm.SEEDS:  # 신경망은 씨앗마다 다르므로 같은 줄에 맞춰 놓음
            lines += jn.score(w, sp["dev"], sc.tolist(), folds - {f}, s)
            net = np.array(jm.read(a.work / f"way.{way}.{s}.{f}.json")["scores"])
            for q, u, n in zip(sp["dev"], sc, net):
                agree.append((q["id"], corr(np, ranks(np, u), ranks(np, n))))
                top.append((q["id"], len(set(np.argsort(-u, kind="stable")[:3]) & set(np.argsort(-n, kind="stable")[:3])) / 3))
    net = rows_of(a.work, way)
    print("방정식", " / ".join(js.pct([(r["group"], 1 - r[f"{k}|all"]) for r in lines]) for k in jm.KS))
    print("신경망", " / ".join(js.pct([(r["group"], 1 - r[f"{k}|all"]) for r in net]) for k in jm.KS))
    print("신경망 - 방정식", *jr.compare(net, lines), "처음 보는 후보", *jr.compare(net, lines, "unseen"))
    print("문제 안 순위 상관", sum(v for _, v in agree) / len(agree), "위 셋이 겹치는 비율", js.pct(top))
    x = values(np, w, vecs, at, names, d["lines"], folds)
    x = design(np, x, names, feats)
    mu, sd = x.mean(0), x.std(0) + 1e-9
    b, c = logistic(np, (x - mu) / sd, np.array([r["y"] for r in d["lines"]], dtype=float))
    spread = np.array(weights)
    out = {"names": column_names(feats), "weight": b.tolist(), "bias": c, "mu": mu.tolist(), "sd": sd.tolist(),
           "low": spread.min(0).tolist(), "high": spread.max(0).tolist()}
    jm.write(a.work / f"linear.{way}.json", out)
    for n, u, lo, hi in sorted(zip(out["names"], b, spread.min(0), spread.max(0)), key=lambda t: -abs(t[1])):
        print(f"  {n:14} {u:+.2f} (묶음마다 {lo:+.2f}~{hi:+.2f})")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_corr", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["prep", "other", "gap", "stats", "fit", "table", "linear"])
    ap.add_argument("--work", type=Path, required=True)
    for x in ("model-dir", "ways", "keep", "way", "data", "grown"):
        ap.add_argument("--" + x)
    for x in ("papers", "hold"):
        ap.add_argument("--" + x, type=Path)
    ap.add_argument("--repos", nargs="+")
    ap.add_argument("--seed", type=int, choices=jm.SEEDS)
    ap.add_argument("--fold", type=int, choices=range(jm.FOLDS))
    a = ap.parse_args(argv)
    {"prep": cmd_prep, "other": cmd_other, "gap": cmd_gap, "stats": cmd_stats, "fit": cmd_fit, "table": cmd_table, "linear": cmd_linear}[a.cmd](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
