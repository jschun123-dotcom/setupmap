"""상관없는 글을 빼고 문제를 다시 만들어 새 피처를 하나씩 재기(결정 076). 계획은 판 기록 문서의 '상관없는 글 빼기와 새 피처'.

    python -m fogmap.judge_new dates  --work N --purpose W                         # 달을 모르는 논문의 달 채우기
    python -m fogmap.judge_new splits --work N --purpose W --mix M --data 자료판 --repos R1 R2 --out-ids 뺄번호.json --names names.json --public public.json
    python -m fogmap.judge_new embed  --work N --model-dir E
    python -m fogmap.judge_new rules  --work N                                      # 학습 없는 규칙들
    python -m fogmap.judge_new base   --work N --seed 1                             # 피처 없는 모델(고친 문제, 옛 법 문제)
    python -m fogmap.judge_new pick   --work N --feature near --seed 1              # 모양 고르기 재료(씨앗 1, 2)
    python -m fogmap.judge_new fit    --work N --feature near --seed 1              # 고른 모양으로 잼
    python -m fogmap.judge_new table  --work N --feature near

- 문제와 학습 줄: 정답과 틀린 답을 같은 묶음의 프로젝트들이 쓴 것에서 뽑음. 기록은 자기 묶음을 뺀 학습 쪽 프로젝트로만 셈
- 프로젝트 = 논문 하나. 화면에는 건수만
"""
import argparse
import json
import random
import re
import time
import urllib.parse
from collections import Counter
from pathlib import Path

from fogmap import judge_compare as jc
from fogmap import judge_features as jf
from fogmap import judge_hard as jh
from fogmap import judge_mix as jm
from fogmap import judge_pack as jp
from fogmap import judge_purpose as jq
from fogmap import judge_select as js

RATIO, BLANK, OFTEN, PICK_SEEDS = 3, 0.2, 3, (1, 2)
SHAPES = {  # 피처 → 모양 후보: (켤 이름들, 칸의 크기). 앞의 것이 먼저
    "near": [([f"near{k}{r}"], s) for s in (1.0, 5.0) for r in ("", "r") for k in (5, 10, 20)],
    "fields": [([f"fit_{f}" for f in jf.FIELDS], s) for s in (1.0, 5.0)],
    "together": [(["together"], s) for s in (1.0, 5.0)],
}
PARTS = ("all", "seen", "unseen", "often", "seldom")


# ---------- 문제와 학습 줄 ----------

class World:
    """프로젝트들: {번호: {text, month, fold, used: {종류: {이름 열쇠: 보이는 이름}}}}"""

    def __init__(self, projects, keywords):
        self.p, self.other = projects, []  # other: 다른 분야의 연구들(jf.Project). 문제와 학습 줄에는 쓰지 않고 기록으로만 봄
        rows = [{"repo": i, "domain": "space", "candidate": n, "label": 1} for i, x in projects.items() for v in x["used"].values() for n in v]
        self.index = jc.LabelIndex(rows, keywords)

    def ids(self, folds):
        return [i for i in sorted(self.p) if self.p[i]["fold"] in folds]

    def counts(self, ids, kind):
        return Counter(n for i in ids for n in self.p[i]["used"].get(kind, ()))

    def common(self, ids, kind):
        has = [i for i in ids if self.p[i]["used"].get(kind)]
        return {n for n, c in self.counts(has, kind).items() if c / len(has) >= jh.COMMON}

    def wrong(self, rng, i, kind, sources, common, n, only=lambda c: True):
        """안 쓴 것 n 개. sources: 앞에서부터 차례로 뽑는 프로젝트 무리들. only: 뽑아도 되는 이름. 돌려줌: (이름들, 첫 무리에서 뽑은 수)"""
        own, out, first = self.p[i]["used"][kind], [], None

        def skip(c):
            return (not only(c) or c in common or c in out or any(jh.overlaps(c, o) for o in own) or self.index.label(i, c, 0, 1) in ("used", "fit_alt"))
        for ids in sources:
            count = self.counts([x for x in ids if x != i], kind)
            out += jh.draw(rng, count, skip, n - len(out))
            first = len(out) if first is None else first
        return out, first

    def label(self, kind, n):
        return next(x["used"][kind][n] for _, x in sorted(self.p.items()) if n in x["used"].get(kind, ()))


def questions(w, fold, train, own_fold, seed):
    """재는 묶음의 문제들. own_fold: 틀린 답을 같은 묶음에서(고친 법), 아니면 학습 쪽에서(옛 법)"""
    rng, out, few = random.Random(seed), [], Counter()
    held, rest = w.ids({fold}), w.ids(train)
    for kind in jh.KINDS:
        common = w.common(rest, kind)
        for i in held:
            good = sorted(set(w.p[i]["used"].get(kind, ())) - common)
            if len(good) < jh.MIN_USED:
                continue
            good = rng.sample(good, min(jh.OWN_MAX, len(good)))
            need = jh.POOL - len(good)
            bad, first = w.wrong(rng, i, kind, [held, rest] if own_fold else [rest], common, need)
            if len(bad) < need:
                few["못 채운 문제"] += 1
                continue
            few["학습 쪽에서 채운 틀린 답"] += need - first
            c = [(n, 1) for n in good] + [(n, 0) for n in bad]
            rng.shuffle(c)
            out.append({"id": i, "kind": kind, "names": [n for n, _ in c], "y": [y for _, y in c]})
    return out, few


def lines_of(w, train, own_fold, seed):
    """학습 줄: [{id, kind, name, y}]"""
    rng, out, ids = random.Random(seed), [], w.ids(train)
    for kind in jh.KINDS:
        common = w.common(ids, kind)
        for i in ids:
            good = sorted(set(w.p[i]["used"].get(kind, ())) - common)
            if good:
                mine = w.ids({w.p[i]["fold"]})
                bad, _ = w.wrong(rng, i, kind, [mine, ids] if own_fold else [ids], common, RATIO * len(good))
                out += [{"id": i, "kind": kind, "name": n, "y": y} for ns, y in ((good, 1), (bad, 0)) for n in ns]
    return out


# ---------- 피처 칸 ----------

def history(w, ids):
    return jf.History([jf.Project(jf.group_of(x["text"]), x["text"], "space", x["month"], {(k, n) for k, v in x["used"].items() for n in v})
                       for x in (w.p[i] for i in ids)] + w.other)


def ask_rows(w, items):
    return [{"purpose": w.p[r["id"]]["text"], "candidate": r["name"], "kind": r["kind"], "domain": "space", "month": w.p[r["id"]]["month"],
             "chosen": r.get("chosen", ())} for r in items]


def columns(w, names, items, train):
    """줄마다 피처 칸. 줄이 든 묶음을 뺀 학습 쪽 프로젝트만 기록으로 씀(그래서 모두 '재는 줄'로 검사함)"""
    out = [None] * len(items)
    for f in sorted({w.p[r["id"]]["fold"] for r in items}):
        at = [j for j, r in enumerate(items) if w.p[r["id"]]["fold"] == f]
        for j, v in zip(at, jf.table(names, ask_rows(w, [items[j] for j in at]), history(w, w.ids(set(train) - {f})), True)):
            out[j] = v
    return out


def blanked(cols, share, seed):
    """가르칠 때 칸을 가끔 '기록 없음'으로 비움"""
    rng = random.Random(seed)
    return [[v for j in range(0, len(c), 2) for v in ((0.0, 1.0) if rng.random() < share else c[j:j + 2])] for c in cols]


def with_chosen(w, items, seed):
    """학습 줄의 절반에 이미 고른 것 둘을 붙임(그 프로젝트가 쓴 같은 종류에서, 묻는 후보는 빼고)"""
    rng, out = random.Random(seed), []
    for r in items:
        pool = sorted(set(w.p[r["id"]]["used"][r["kind"]]) - {r["name"]})
        out.append(dict(r, chosen=tuple(rng.sample(pool, min(2, len(pool)))) if rng.random() < 0.5 else ()))
    return out


def two_chosen(qs, seed):
    """보충 문제: 정답이 넷 이상인 문제에서 둘을 이미 고른 것으로"""
    out = []
    for q in qs:
        good = [n for n, y in zip(q["names"], q["y"]) if y]
        if len(good) >= 4:
            out.append(dict(q, chosen=tuple(random.Random(f"{seed}{q['id']}{q['kind']}").sample(good, 2))))
    return out


def flat(qs):
    """문제 → 후보마다 한 줄. 이미 고른 것 자신은 고른 것 목록에서 뺀 채 셈(점수를 매기지 않는 자리)"""
    return [{"id": q["id"], "kind": q["kind"], "name": n, "chosen": tuple(c for c in q.get("chosen", ()) if c != n)} for q in qs for n in q["names"]]


# ---------- 배우고 재기 ----------

def learn(np, w, vecs, at, items, qs, seed, extra=None, size=1.0):
    kinds = {}

    def name(kind, n):
        return kinds.setdefault((kind, n), w.label(kind, n))
    train = [{"purpose": w.p[r["id"]]["text"], "candidate": name(r["kind"], r["name"]), "label": r["y"], "space": True} for r in items]
    dev = [{"purpose": w.p[q["id"]]["text"], "names": [name(q["kind"], n) for n in q["names"]]} for q in qs]
    return jm.learn(np, vecs, at, train, dev, seed, extra=extra, size=size)


def score(w, qs, scores, train, seed):
    """문제마다 갈래별 놓친 비율. 이미 고른 것은 후보에서 뺌"""
    count = {k: w.counts(w.ids(train), k) for k in jh.KINDS}
    out = []
    for q, s in zip(qs, scores):
        keep = [j for j, n in enumerate(q["names"]) if n not in q.get("chosen", ())]
        c = [count[q["kind"]][q["names"][j]] for j in keep]
        good = {a for a, j in enumerate(keep) if q["y"][j]}
        parts = {"all": good, "seen": {a for a in good if c[a]}, "unseen": {a for a in good if not c[a]},
                 "often": {a for a in good if c[a] >= OFTEN}, "seldom": {a for a in good if 0 < c[a] < OFTEN}}
        part = [s[j] for j in keep]
        out.append({"seed": seed, "fold": w.p[q["id"]]["fold"], "group": q["id"], "kind": q["kind"],
                    **{f"{k}|{p}": js.misses(part, g, k) for k in jm.KS for p, g in parts.items()}})
    return out


# ---------- 명령 ----------

def cmd_dates(a):
    """arXiv 번호가 없는 논문의 나온 달. arXiv 를 제목으로, 없으면 OpenAlex 의 나온 날"""
    papers, out = jm.read(a.purpose / "papers.json"), {}
    for k, p in papers.items():
        m = jm.month_of({"arxiv_id": p["arxiv"]})
        if m:
            out[k] = m
        elif p["arxiv"]:  # 옛 번호 astro-ph/0701001
            y = re.search(r"/(\d{2})(\d{2})", p["arxiv"])
            out[k] = f"{'19' if int(y[1]) > 90 else '20'}{y[1]}-{y[2]}"
    left = [k for k in papers if k not in out]
    ns = "{http://www.w3.org/2005/Atom}"
    for i in range(0, len(left), 5):
        q = " OR ".join(f'ti:"{jq.title_key(papers[k]["title"])}"' for k in left[i:i + 5])
        for e in jq.ET.fromstring(jq.get(jq.ARXIV + urllib.parse.urlencode({"search_query": q, "max_results": 25}))).findall(ns + "entry"):
            for k in left[i:i + 5]:
                if jq.alike(e.findtext(ns + "title", ""), papers[k]["title"]) >= 0.8:
                    out[k] = e.findtext(ns + "published", "")[:7]
        time.sleep(jq.GAP)
    n = len(out)
    a.work.mkdir(parents=True, exist_ok=True)
    for k in [k for k in left if k not in out][:45]:
        q = urllib.parse.urlencode({"filter": "title.search:" + jq.title_key(papers[k]["title"]), "per-page": 5, "select": "title,publication_date"})
        try:
            got = json.loads(jq.get(jq.OPENALEX + q))["results"]
        except OSError:
            break  # 하루 몫이 끝남
        days = [r["publication_date"][:7] for r in got if jq.alike(r["title"], papers[k]["title"]) >= 0.8 and r["publication_date"]]
        if days:
            out[k] = min(days)
        time.sleep(1)
    jm.write(a.work / "dates.json", out)
    print("논문", len(papers), "번호로 안 달", len(papers) - len(left), "arXiv 제목으로", n - (len(papers) - len(left)), "OpenAlex", len(out) - n, "모름", len(papers) - len(out))


def cmd_splits(a):
    rows, texts, dates, off = jm.load_rows(a), jq.written(a.purpose), jm.read(a.work / "dates.json"), set(jm.read(a.out_ids))
    held, kw = set(jm.read(a.mix / "hold.json")["ids"]), jc.repo_keywords(a.repos)
    rows = [r for r in rows if r["domain"] == "space"]
    rows, _, _ = jp.split_leaks(rows, {"sources": {"devset": {"ids": sorted(held)}}}, [r for r in rows if r["repo"].lower() in held])
    projects, keywords, repos = {}, {}, {}
    for r in rows:
        key = jq.paper_key(r["purpose"])
        i = jq.ident(key)
        repos.setdefault(i, set()).add(r["repo"].lower())
        if i in off or r["label"] != 1:
            continue
        x = projects.setdefault(i, {"text": texts[i], "month": dates.get(i), "fold": jm.fold_of(key), "used": {}})
        x["used"].setdefault(r["kind"], {}).setdefault(jc.cand_name(r["candidate"]), jc.bare_name(r["candidate"]))
        keywords.setdefault(i, kw.get(r["repo"]))
    moved = jm.one_fold(projects, repos)
    for i, x in projects.items():
        x["repos"] = sorted(repos[i])
    w = World(projects, {k: v for k, v in keywords.items() if v})
    out, n, n_old = {"new": {}, "old": {}, "inner": {}}, Counter(), Counter()
    folds = set(range(jm.FOLDS))
    for f in range(jm.FOLDS):
        for way, own, c in (("new", True, n), ("old", False, n_old)):
            qs, few = questions(w, f, folds - {f}, own, f)
            c.update(few)
            out[way][f] = {"dev": qs, "train": lines_of(w, folds - {f}, own, f)}
        for g in range(f + 1, jm.FOLDS):
            out["inner"][f"{f}-{g}"] = lines_of(w, folds - {f, g}, True, 100 + 10 * f + g)
    urls = {(x["kind"], x["key"]): x.get("url") or "" for x in jm.read(a.names)}
    public = {tuple(k.split("|", 1)): v for k, v in jm.read(a.public).items()}
    about = {f"{k}|{c}": f"{public.get((k, c), '')} {'npm' if 'npmjs' in urls.get((k, c), '') else 'pypi' if 'pypi' in urls.get((k, c), '') else ''}".strip()
             for x in projects.values() for k, v in x["used"].items() for c in v}
    for name, obj in (("world", {"projects": projects, "keywords": w.index.kw}), ("splits", out), ("public", about)):
        jm.write(a.work / f"{name}.json", obj)
    print("프로젝트(논문)", len(projects), "저장소가 이어져 묶음을 옮긴 것", moved, "달을 모름", sum(not x["month"] for x in projects.values()),
          "2024-01 뒤로 밝혀진 것", sum((x["month"] or "") >= jm.CUTOFF for x in projects.values()), "설명 있는 이름", sum(bool(v) for v in about.values()), "/", len(about))
    for way, c in (("new", n), ("old", n_old)):
        qs = [q for v in out[way].values() for q in v["dev"]]
        lines = [len(v["train"]) for v in out[way].values()]
        print(way, "문제", len(qs), dict(Counter(q["kind"] for q in qs)), "정답", sum(sum(q["y"]) for q in qs), "학습 줄", min(lines), "~", max(lines), dict(c))
        for what, items in (("문제", None), ("학습 줄", "train")):  # '기록 없음' 이 정답을 드러내는지
            t = Counter()
            for f, v in out[way].items():
                its = v["train"] if items else [dict(r, y=y) for r, y in zip(flat(v["dev"]), (y for q in v["dev"] for y in q["y"]))]
                for r, c2 in zip(its, columns(w, ["near10"], its, folds - {f})):
                    t[r["y"], c2[1] == 1.0] += 1
            print("  ", what, "기록 없음 비율: 정답 %.1f%%, 틀린 답 %.1f%%" % tuple(100 * t[y, True] / (t[y, True] + t[y, False]) for y in (1, 0)))


def load(a, vectors=True):
    import numpy as np
    d, sp = jm.read(a.work / "world.json"), jm.read(a.work / "splits.json")
    w = World(d["projects"], d["keywords"])
    jf.PUBLIC.update({tuple(k.split("|", 1)): v for k, v in jm.read(a.work / "public.json").items()})
    if not vectors:
        return np, w, sp
    texts, vecs = jm.read(a.work / "texts.json"), np.load(a.work / "emb.npy")
    at = {t: i for i, t in enumerate(texts)}
    jf.VECTORS.update({x["text"]: vecs[at[x["text"]]] for x in w.p.values()})
    return np, w, sp, vecs, at


def cmd_embed(a):
    np, w, _ = load(a, vectors=False)
    jm.service()
    from app.encoder import E5Small
    texts = sorted({x["text"] for x in w.p.values()} | {t for x in w.p.values() for v in x["used"].values() for t in v.values()})
    jm.rest(jm.FLOOR_MB + 300)
    np.save(a.work / "emb.npy", E5Small(a.model_dir, workers=4).encode(texts).astype(np.float32))
    jm.write(a.work / "texts.json", texts)
    print("글", len(texts))


RULES = ("random", "overlap", "popular", "near10", "cos")


def rule_scores(np, w, rule, qs, train, vecs, at):
    if rule == "near10":
        v = [(-1.0 if c[1] else c[0]) for c in columns(w, ["near10"], flat(qs), train)]
        return [v[i:i + jh.POOL] for i in range(0, len(v), jh.POOL)]
    count, out = {k: w.counts(w.ids(train), k) for k in jh.KINDS}, []
    for q in qs:
        text, rng = w.p[q["id"]]["text"], random.Random(q["id"] + q["kind"])
        out.append([{"random": lambda n: rng.random(), "overlap": lambda n: js.word_overlap(n, text), "popular": lambda n: count[q["kind"]][n],  # noqa: B023
                     "cos": lambda n: float(vecs[at[text]] @ vecs[at[w.label(q["kind"], n)]])}[rule](n) for n in q["names"]])  # noqa: B023
    return out


def cmd_rules(a):
    np, w, sp, vecs, at = load(a)
    folds, out = set(range(jm.FOLDS)), {}
    for way in ("new", "old"):
        for r in RULES:
            out[f"{way}.{r}"] = [x for f, v in sp[way].items()
                                 for x in score(w, v["dev"], rule_scores(np, w, r, v["dev"], folds - {int(f)}, vecs, at), folds - {int(f)}, 0)]
    jm.write(a.work / "rules.json", out)
    print("규칙", len(out))


def cmd_base(a):
    np, w, sp, vecs, at = load(a)
    folds, out, t0 = set(range(jm.FOLDS)), {"new": [], "old": [], "two": []}, time.perf_counter()
    for f in sp["new"]:
        tr = folds - {int(f)}
        for way in ("new", "old"):
            qs, items = sp[way][f]["dev"], sp[way][f]["train"]
            sc = learn(np, w, vecs, at, items, qs, a.seed)
            out[way] += score(w, qs, sc, tr, a.seed)
            if way == "new":  # 보충 문제는 후보와 점수가 같고 고른 둘만 뺌
                by = {(q["id"], q["kind"]): s for q, s in zip(qs, sc)}
                two = two_chosen(qs, f)
                out["two"] += score(w, two, [by[q["id"], q["kind"]] for q in two], tr, a.seed)
    jm.write(a.work / f"base.{a.seed}.json", out)
    print("씨앗", a.seed, round(time.perf_counter() - t0), "초")


def run(np, w, vecs, at, items, qs, train, shapes, seed, chosen):
    """피처를 켠 모델. shapes: [(이름들, 크기)] 를 모두 함께 붙임(크기는 첫 것). 돌려줌: 점수"""
    names, size = [n for ns, _ in shapes for n in ns], shapes[0][1]
    given = with_chosen(w, items, seed) if chosen else items
    x = blanked(columns(w, names, given, train), BLANK, seed)
    return learn(np, w, vecs, at, items, qs, seed, (x, columns(w, names, flat(qs), train)), size)


def cmd_pick(a):
    np, w, sp, vecs, at = load(a)
    folds, res, t0 = set(range(jm.FOLDS)), {str(i): {} for i in range(len(SHAPES[a.feature]))}, time.perf_counter()
    for pair, items in sp["inner"].items():
        two = [int(g) for g in pair.split("-")]
        qs = [q for g in two for q in sp["new"][str(g)]["dev"]]
        for i, shape in enumerate(SHAPES[a.feature]):
            sc = run(np, w, vecs, at, items, qs, folds - set(two), [shape], a.seed, a.feature == "together")
            by = {}
            for r in score(w, qs, sc, folds - set(two), a.seed):
                by.setdefault(str(r["fold"]), []).append([r[f"{k}|all"] for k in jm.KS])
            res[str(i)][pair] = by
    jm.write(a.work / f"pick.{a.feature}.{a.seed}.json", res)
    print(a.feature, "씨앗", a.seed, round(time.perf_counter() - t0), "초")


def picked(work, feature):
    every = [jm.read(work / f"pick.{feature}.{s}.json") for s in PICK_SEEDS]
    res = {w: {p: {g: [v for e in every for v in e[w][p][g]] for g in by} for p, by in every[0][w].items()} for w in every[0]}
    return {f: int(jm.pick_weight(res, f)) for f in range(jm.FOLDS)}


def cmd_fit(a):
    np, w, sp, vecs, at = load(a)
    feats = a.feature.split("+")
    pick, folds, out, t0 = {f: picked(a.work, f) for f in feats}, set(range(jm.FOLDS)), {"new": [], "two": []}, time.perf_counter()
    for f, v in sp["new"].items():
        tr, qs = folds - {int(f)}, v["dev"]
        two = two_chosen(qs, f) if "together" in feats else []
        sc = run(np, w, vecs, at, v["train"], qs + two, tr, [SHAPES[x][pick[x][int(f)]] for x in feats], a.seed, "together" in feats)
        out["new"] += score(w, qs, sc[:len(qs)], tr, a.seed)
        out["two"] += score(w, two, sc[len(qs):], tr, a.seed)
    jm.write(a.work / f"fit.{a.feature}.{a.seed}.json", out)
    print(a.feature, "씨앗", a.seed, round(time.perf_counter() - t0), "초")


def show(name, rows, base=None):
    def key(r):
        return r["seed"], r["group"], r["kind"]
    cols = [f"{k}|{p}" for p in PARTS for k in jm.KS]
    print(f"| {name} | " + " | ".join(js.pct([(r["group"], None if r[c] is None else 1 - r[c]) for r in rows]) for c in cols) + " |")
    if base:
        b = {key(r): r for r in base}
        for p in PARTS:
            d = [[(r["group"], r[f"{k}|{p}"] - b[key(r)][f"{k}|{p}"]) for r in rows if r[f"{k}|{p}"] is not None] for k in jm.KS]
            print(f"    차이 {p}: 문제 {len(d[0]) // len({r['seed'] for r in rows})}, @3 {js.pct([(g, -x) for g, x in d[0]], True)}, "
                  f"@5 {js.pct([(g, -x) for g, x in d[1]], True)}, {js.verdict(*(js.cluster_ci(v) for v in d))}")


def cmd_table(a):
    def every(stem, part):
        return [r for s in jm.SEEDS for r in jm.read(a.work / f"{stem}.{s}.json")[part]]
    print("| 무엇 | " + " | ".join(f"@{k} {p}" for p in PARTS for k in jm.KS) + " |\n|" + "---|" * 11)
    base = every("base", "new")
    if a.feature:
        for f in a.feature.split("+"):
            print(f, "고른 모양(묶음마다)", [SHAPES[f][i] for i in picked(a.work, f).values()])
        show("피처 없음", base)
        show(a.feature, every(f"fit.{a.feature}", "new"), base)
        if two := every(f"fit.{a.feature}", "two"):
            show("둘을 고른 뒤, 피처 없음", every("base", "two"))
            show("둘을 고른 뒤, " + a.feature, two, every("base", "two"))
        return
    show("모델, 고친 문제", base)
    show("모델, 옛 법 문제", every("base", "old"))
    for k, rows in jm.read(a.work / "rules.json").items():
        show("규칙 " + k, rows)
    for k in jh.KINDS:
        print(k, js.pct([(r["group"], 1 - r["3|all"]) for r in base if r["kind"] == k]))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_new", description=__doc__.split("\n")[0])
    cmds = {"dates": cmd_dates, "splits": cmd_splits, "embed": cmd_embed, "rules": cmd_rules, "base": cmd_base, "pick": cmd_pick, "fit": cmd_fit, "table": cmd_table}
    ap.add_argument("cmd", choices=sorted(cmds))
    ap.add_argument("--work", type=Path, required=True)
    for x in ("purpose", "mix"):
        ap.add_argument("--" + x, type=Path)
    for x in ("data", "out-ids", "names", "public", "model-dir", "feature"):
        ap.add_argument("--" + x)
    ap.add_argument("--repos", nargs="+")
    ap.add_argument("--seed", type=int, choices=jm.SEEDS)
    a = ap.parse_args(argv)
    cmds[a.cmd](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
