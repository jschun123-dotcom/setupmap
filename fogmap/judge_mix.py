"""분야를 섞을지 재기(결정 076): 우주 문제에서 우주만 배운 것과 생명과학을 섞은 것을 견줌. 재는 계획은 판 기록 문서에 먼저 적음.

    python -m fogmap.judge_mix hold   --data 자료판 --repos R1 R2 --work W        # 가장 최근 프로젝트를 새 시험 자리로 떼어 둠(이름 목록만, 문제는 만들지 않음)
    python -m fogmap.judge_mix splits --data 자료판 --repos R1 R2 --work W        # 떼어 둔 것을 뺀 나머지로 다섯 묶음
    python -m fogmap.judge_mix embed  --work W --model-dir M                       # 글 → 벡터
    python -m fogmap.judge_mix pick   --work W --seed 1                            # 라)의 무게 고르기 재료(견주는 문제는 쓰지 않음)
    python -m fogmap.judge_mix fit    --work W --seed 1                            # 씨앗 하나로 방식 다섯을 배우고 잼
    python -m fogmap.judge_mix table  --work W
    python -m fogmap.judge_mix try    --work W --seed 1 --features 이름,이름        # 같은 문제에서 피처를 켠 것과 끈 것(우주만으로 배움)
    python -m fogmap.judge_mix table  --work W --features 이름,이름

방식
- space: 우주 줄만  - mix: 지금처럼 섞음  - mix_same: 섞되 프로젝트째로 뽑아 줄 수를 space 와 같게
- mix_heavy: 섞되 우주 줄에 무게(WEIGHTS 가운데 고름)  - space_long: space 를 mix 와 같은 걸음 수만큼(보충, 판단에 쓰지 않음)

- devset(떼어 둔 옛 시험)은 읽지 않음. W 는 커밋하지 않는 폴더. 화면과 결과에는 저장소 이름을 남기지 않음
"""
import argparse
import hashlib
import json
import math
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path

from fogmap import judge_compare as jc
from fogmap import judge_features as jf
from fogmap import judge_hard as jh
from fogmap import judge_pack as jp
from fogmap import judge_select as js

CUTOFF = "2024-01"             # 이 달부터 나온 프로젝트는 새 시험 자리
FOLDS, SEEDS = 5, (1, 2, 3, 4, 5)
WEIGHTS = (2.0, 4.0, 8.0)      # 우주 줄의 무게 후보(1 은 mix, 끝없이 크면 space)
WAYS = ("space", "mix", "mix_same", "mix_heavy", "space_long")
KS = (3, 5)
PARTS = ("all", "seen", "unseen", "named", "unnamed")
PAIRS = (("mix", "space"), ("mix_heavy", "space"), ("mix_same", "space"), ("mix", "mix_same"), ("mix_heavy", "mix"), ("space_long", "space"))
CFG = {"hidden": 64, "epochs": 30, "batch": 256, "learning_rate": 0.001, "l2": 1 / 256}  # 글의 숫자를 넣던 때의 신경망. 지금 서비스의 설정과는 다름(결정 081)
NETS = 3
FLOOR_MB = 900                 # 여유 메모리가 이보다 적으면 쉼


# ---------- 나누기 ----------

def month_of(row):
    """저장소 줄(repos 파일) → 논문이 나온 달 'YYYY-MM'. arXiv 번호가 없으면 None"""
    m = re.search(r"(?<!\d)(\d{2})(0[1-9]|1[0-2])\.\d{4,5}", f"{row.get('arxiv_id') or ''} {row.get('paper_url') or ''}")
    return f"20{m[1]}-{m[2]}" if m else None


def months(paths):
    out = {}
    for p in paths:
        for r in jc._read_jsonl(p):
            if m := month_of(r):
                out.setdefault(r["repo"].lower(), m)
    return out


def hold_out(rows, when, cutoff=CUTOFF):
    """돌려줌: (뗀 저장소, 그 가운데 우주 문제가 될 수 있는 {종류: 수}). 달을 모르는 저장소는 떼지 않음"""
    held = {r["repo"] for r in rows if when.get(r["repo"].lower(), "") >= cutoff}
    u = jh.Usage(rows)
    can = {k: sum(r in held and len(n - u.common[k, "space"]) >= jh.MIN_USED for r, n in u.used.get((k, "space"), {}).items())
           for k in jh.KINDS}
    return held, can


def fold_of(group, folds=FOLDS):
    return int(hashlib.sha256(group.encode()).hexdigest(), 16) % folds


def groups_of(ids, repos):
    """{논문 번호: 그룹}. 저장소 하나라도 함께 쓰면 한 그룹(이어진 것의 이어진 것까지). 그룹의 이름은 그 가운데 가장 빠른 논문 번호"""
    head, owner = {i: i for i in ids}, {}

    def top(i):
        while head[i] != i:
            i = head[i]
        return i
    for i in sorted(head):
        for r in sorted(repos.get(i, ())):
            one, two = sorted((top(i), top(owner.setdefault(r.lower(), i))))
            head[two] = one
    return {i: top(i) for i in head}


def one_fold(projects, repos):
    """한 그룹의 논문을 한 묶음으로 옮김. 같은 코드에서 나온 논문이 train 과 validation 에 갈리지 않게.
    projects: {번호: {fold, …}}, repos: {번호: 저장소들}. 묶음 번호는 그룹에서 앞 자료의 것(new 가 없는 것), 그다음 번호가 빠른 것을 따름. 돌려줌: 옮긴 논문 수"""
    groups, moved = {}, 0
    for i, g in groups_of(projects, repos).items():
        groups.setdefault(g, []).append(i)
    for ids in groups.values():
        fold = projects[min(ids, key=lambda i: (bool(projects[i].get("new")), i))]["fold"]
        for i in ids:
            moved += projects[i]["fold"] != fold
            projects[i]["fold"] = fold
    return moved


def make_fold(rows, kw, skip, seed):
    """skip: 재는 묶음 번호들. 돌려줌: (문제들, 학습 줄). 문제는 우주만, 프로젝트와 종류마다 하나, 같은 목적은 종류마다 한 번.
    틀린 답은 학습 쪽 우주 프로젝트가 쓴 같은 종류에서 쓴 수에 비례해 뽑음(judge_hard 와 같은 법)"""
    rng, u, index = random.Random(seed), jh.Usage(rows), jc.LabelIndex(rows, kw)
    held = sorted(r for r, p in u.purpose.items() if u.dom[r] == "space" and fold_of(jf.group_of(p)) in skip)
    stub = [{"repo": r, "purpose": u.purpose[r]} for r in held]
    train, _, _ = jp.split_leaks(rows, {"sources": {"devset": {"ids": [r.lower() for r in held]}}}, stub)
    tu, dev, done, few = jh.Usage(train), [], set(), 0
    rng.shuffle(held)
    for kind in jh.KINDS:
        key = (kind, "space")
        for repo in held:
            own = u.used.get(key, {}).get(repo, set())
            good, mark = sorted(own - u.common.get(key, set())), (kind, jf.group_of(u.purpose[repo]))
            if len(good) < jh.MIN_USED or mark in done:
                continue
            good = rng.sample(good, min(jh.OWN_MAX, len(good)))
            bad = jh.draw(rng, tu.count.get(key, {}), lambda n: n in u.common[key] or any(jh.overlaps(n, o) for o in own)  # noqa: B023
                          or index.label(repo, u.text[kind, n], 0, 1) in ("used", "fit_alt"), jh.POOL - len(good))  # noqa: B023
            if len(good) + len(bad) != jh.POOL:
                few += 1
                continue
            done.add(mark)
            c = [(u.text[kind, n], 1) for n in good] + [(u.text[kind, n], 0) for n in bad]
            rng.shuffle(c)
            dev.append({"group": jf.group_of(u.purpose[repo]), "kind": kind, "purpose": u.purpose[repo], "names": [t for t, _ in c], "y": [y for _, y in c]})
    dom = {r["repo"]: r["domain"] for r in train}
    lines = [{"repo": r["group"][len("public:"):], "space": dom[r["group"][len("public:"):]] == "space",
              "domain": dom[r["group"][len("public:"):]], "kind": r["kind"], "purpose": r["purpose"], "candidate": r["candidate"], "label": r["label"]}
             for r in jh.matched_rows(train, kw, seed, quick=True)]
    return dev, lines, few


def same_size(lines, n, seed):
    """프로젝트째로 뽑아 n 줄. 마지막 프로젝트만 잘라 줄 수를 맞춤"""
    by = {}
    for r in lines:
        by.setdefault(r["repo"], []).append(r)
    names = sorted(by)
    random.Random(seed).shuffle(names)
    return [r for g in names for r in by[g]][:n]


# ---------- 배우기 ----------

def free_mb():
    if sys.platform != "win32":
        return math.inf
    import ctypes

    class Mem(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in "abcdefg"]
    m = Mem()
    m.size = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.b / 2 ** 20


def rest(floor=FLOOR_MB):
    while free_mb() < floor:
        print("여유 메모리가 적어 쉼", round(free_mb()), "MB", flush=True)
        time.sleep(10)


def service():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service/judge"))
    import train
    from app import model
    return train, model


def fit_weighted(np, forward, x, y, w, cfg, stretch=None):
    """service/judge/train.py 의 fit 에 줄마다의 무게 w 만 더한 것. 무게가 모두 1 이면 같은 숫자(시험이 견줌).
    그 파일을 고치면 서비스 모델을 다시 학습하게 되므로 여기에 따로 둠"""
    y, w = np.asarray(y, dtype=np.float32), np.asarray(w, dtype=np.float64)
    w = w / w.mean()
    pos, neg = float((w * y).sum()), float((w * (1 - y)).sum())
    mu, sd = x.mean(0), x.std(0) + 1e-6
    if stretch:  # (끝에서 몇 칸, 몇 배): 더한 피처가 다른 칸 사이에 묻히지 않게
        sd[-stretch[0]:] /= stretch[1]
    x = ((x - mu) / sd).astype(np.float32)
    cw = (w * np.where(y == 1, len(y) / (2 * pos), len(y) / (2 * neg))).astype(np.float32)
    rng, n_in, n_mid = np.random.default_rng(cfg["seed"]), x.shape[1], cfg["hidden"]

    def start(a, b, size):
        r = math.sqrt(6 / (a + b))
        return rng.uniform(-r, r, size).astype(np.float32)
    p = {"w1": start(n_in, n_mid, (n_in, n_mid)), "b1": start(n_in, n_mid, n_mid), "w2": start(n_mid, 1, n_mid),
         "b2": start(n_mid, 1, ())}
    m, v = ({k: np.zeros_like(a) for k, a in p.items()} for _ in range(2))
    t, size = 0, cfg["batch"]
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
    return p, mu, sd


def learn(np, vecs, at, lines, dev, seed, heavy=1.0, epochs=CFG["epochs"], extra=None, size=1.0):
    """신경망 셋의 평균 점수. extra: (학습 줄, 재는 줄)의 더하는 피처 칸, size: 그 칸의 크기. 돌려줌: 문제마다 점수들"""
    rest()
    _, model = service()
    test = [{"purpose": e["purpose"], "candidate": c} for e in dev for c in e["names"]]
    x, xt = js.features(np, vecs, at, lines), js.features(np, vecs, at, test)
    if extra:
        x, xt = (np.hstack([m, np.asarray(e, dtype=m.dtype)]) for m, e in zip((x, xt), extra))
    y, w, z = [r["label"] for r in lines], [heavy if r["space"] else 1.0 for r in lines], 0
    for i in range(NETS):
        p, mu, sd = fit_weighted(np, model.forward, x, y, w, {**CFG, "epochs": epochs, "seed": seed + 100 * i},
                                 (len(extra[0][0]), size) if extra and size != 1 else None)
        z = z + model.forward(((xt - mu) / sd).astype(np.float32), p)[1] / NETS
    return np.asarray(z).reshape(len(dev), -1).tolist()


def score(e, scores, known):
    """문제 하나 → {'k|갈래': 놓친 비율}. 갈래에 정답이 없으면 그 칸은 None. known: 우주 학습 줄에 나온 이름"""
    names = [jc.cand_name(n) for n in e["names"]]
    good = {i for i, y in enumerate(e["y"]) if y}
    seen, named = {i for i in good if names[i] in known}, {i for i in good if names[i] in e["purpose"].lower()}
    parts = {"all": good, "seen": seen, "unseen": good - seen, "named": named, "unnamed": good - named}
    return {f"{k}|{p}": js.misses(scores, g, k) for k in KS for p, g in parts.items()}


def known_names(lines):
    return {jc.cand_name(r["candidate"]) for r in lines if r["space"]}


# ---------- 셈 ----------

def pick_weight(res, fold):
    """res: {무게: {'a-b': {묶음: [@3 놓침, @5 놓침]들}}}. 재는 묶음 fold 를 배우지도 재지도 않은 결과로만 고름.
    @3 평균, 같으면 @5, 그래도 같으면 작은 무게"""
    def key(w):
        got = [v for pair, by in res[w].items() if str(fold) in pair.split("-") for g, vs in by.items() if g != str(fold) for v in vs]
        return tuple(round(sum(v[i] for v in got) / len(got), 9) for i in (0, 1)) + (float(w),)
    return min(res, key=key)


def ask(rows, way, base, col):
    """짝지은 차이 [(덩어리, 놓침 차이)]. rows: {방식: {(씨앗, 묶음, 문제): 줄}}"""
    return [(r["group"], r[col] - rows[base][k][col]) for k, r in rows[way].items() if r[col] is not None]


# ---------- 명령 ----------

def load_rows(a):
    """학습 짝만 읽음. judge_pack.load_pack 은 떼어 둔 옛 시험까지 읽으므로 쓰지 않음"""
    man, raw = read(Path(a.data) / "MANIFEST.json"), (Path(a.data) / "pairs.jsonl").read_bytes()
    if hashlib.sha256(raw).hexdigest() != man["files"]["pairs.jsonl"]["sha256"]:
        raise SystemExit("pairs.jsonl 의 sha256 이 MANIFEST 와 다름")
    rows = [json.loads(x) for x in raw.decode("utf-8").splitlines()]
    print("자료 판", man["data_hash"][:8], len(rows), "줄, 두 정답 칸이 어긋난 줄", len(jp.label_clash(rows)))
    return rows


def cmd_hold(a):
    rows, when = load_rows(a), months(a.repos)
    held, can = hold_out(rows, when)
    dom = {r["repo"]: r["domain"] for r in rows}
    ids = sorted(r.lower() for r in held)
    a.work.mkdir(parents=True, exist_ok=True)
    write(a.work / "hold.json", {"cutoff": CUTOFF, "ids": ids, "sha256": jp.ids_sha(ids)})
    print("뗀 자리:", CUTOFF, "부터", dict(Counter(dom[r] for r in held)), "우주 문제가 될 수 있는 수", can, "sha256", jp.ids_sha(ids))
    print("달을 모르는 것:", dict(Counter(d for r, d in dom.items() if r.lower() not in when)))


def cmd_splits(a):
    rows, held = load_rows(a), set(read(a.work / "hold.json")["ids"])
    stub, kw = [r for r in rows if r["repo"].lower() in held], jc.repo_keywords(a.repos)
    when = months(a.repos)
    rows, dropped, _ = jp.split_leaks(rows, {"sources": {"devset": {"ids": sorted(held)}}}, stub)  # 같은 목적·같은 논문의 줄도 뺌
    print("뗀 줄", dropped, "남은 줄", len(rows))
    out = {str(f): dict(zip(("dev", "train", "few"), make_fold(rows, kw, {f}, f))) for f in range(FOLDS)}
    inner = {}
    for f in range(FOLDS):
        for g in range(f + 1, FOLDS):
            _, lines, _ = make_fold(rows, kw, {f, g}, 100 + 10 * f + g)
            inner[f"{f}-{g}"] = lines  # 재는 문제는 out 의 것을 씀
    write(a.work / "months.json", {jf.group_of(r["purpose"]): m for r in rows if (m := when.get(r["repo"].lower()))})
    write(a.work / "splits.json", {"outer": out, "inner": inner})
    texts = {t for sp in out.values() for r in sp["train"] for t in (r["purpose"], r["candidate"])}
    texts |= {t for ls in inner.values() for r in ls for t in (r["purpose"], r["candidate"])}
    texts |= {t for sp in out.values() for e in sp["dev"] for t in (e["purpose"], *e["names"])}
    write(a.work / "texts.json", sorted(texts))
    for f, sp in out.items():
        n = sum(r["space"] for r in sp["train"])
        print(f, "문제", dict(Counter(e["kind"] for e in sp["dev"])), "못 채움", sp["few"], "학습 줄 우주", n, "섞음", len(sp["train"]))
    dev = [(e, known_names(sp["train"]), {jc.cand_name(r["candidate"]) for r in sp["train"]}) for sp in out.values() for e in sp["dev"]]
    c = Counter()
    for e, known, every in dev:
        for name, y in zip(e["names"], e["y"]):
            if y:
                n = jc.cand_name(name)
                c.update(["정답", "본 후보" if n in known else "처음 보는 후보", "이름이 적힘" if n in e["purpose"].lower() else "안 적힘"])
                c["처음 보는 것 중 생명과학에는 있음"] += n not in known and n in every
    print("문제", len(dev), "덩어리", len({e["group"] for e, _, _ in dev}), dict(c), "글", len(texts))


def cmd_embed(a):
    import numpy as np
    service()
    from app.encoder import E5Small
    rest(FLOOR_MB + 300)
    t0, texts = time.perf_counter(), read(a.work / "texts.json")
    v = E5Small(a.model_dir, workers=a.jobs).encode(texts).astype(np.float32)
    np.save(a.work / "emb.npy", v)
    print(v.shape, round(time.perf_counter() - t0, 1), "초")


def load_work(a):
    import numpy as np
    sp = read(a.work / "splits.json")
    return np, np.load(a.work / "emb.npy"), {t: i for i, t in enumerate(read(a.work / "texts.json"))}, sp["outer"], sp["inner"]


def cmd_pick(a):
    np, vecs, at, outer, inner = load_work(a)
    t0, res = time.perf_counter(), {str(w): {} for w in WEIGHTS}
    for pair, lines in inner.items():
        for w in WEIGHTS:
            by = {}
            for g in pair.split("-"):
                by[g] = outer[g]["dev"]
            sc = learn(np, vecs, at, lines, [e for d in by.values() for e in d], a.seed, heavy=w)
            it = iter(sc)
            res[str(w)][pair] = {g: [[js.misses(next_sc, {i for i, y in enumerate(e["y"]) if y}, k) for k in KS]
                                     for e, next_sc in zip(d, it)] for g, d in by.items()}
    write(a.work / f"pick.{a.seed}.json", res)
    print("씨앗", a.seed, "무게 재료 끝", round(time.perf_counter() - t0), "초")


def picked(work):
    """씨앗들을 합쳐 묶음마다 무게 하나"""
    files = sorted(work.glob("pick.*.json"))
    if len(files) != len(SEEDS):
        raise SystemExit(f"무게 재료가 씨앗 {len(SEEDS)}개 모두 있어야 함(지금 {len(files)})")
    every = [read(f) for f in files]
    res = {w: {p: {g: [v for e in every for v in e[w][p][g]] for g in by} for p, by in every[0][w].items()} for w in every[0]}
    return {f: float(pick_weight(res, f)) for f in range(FOLDS)}


def cmd_fit(a):
    np, vecs, at, outer, _ = load_work(a)
    weights, t0, out = picked(a.work), time.perf_counter(), {w: [] for w in WAYS}
    for f, sp in outer.items():
        lines, dev = sp["train"], sp["dev"]
        space, known = [r for r in lines if r["space"]], known_names(lines)
        ways = {"space": (space, {}), "mix": (lines, {}), "mix_same": (same_size(lines, len(space), 1000 * int(f) + a.seed), {}),
                "mix_heavy": (lines, {"heavy": weights[int(f)]}), "space_long": (space, {"epochs": round(CFG["epochs"] * len(lines) / len(space))})}
        for way, (ls, more) in ways.items():
            out[way] += answer_rows(f, dev, learn(np, vecs, at, ls, dev, a.seed, **more), known, a.seed)
    write(a.work / f"fit.{a.seed}.json", out)
    print("씨앗", a.seed, "끝", round(time.perf_counter() - t0), "초")


def extra_of(names, lines, dev, month, seed, blank=0.0, earlier_only=True):
    """켠 피처의 칸: (학습 줄, 재는 줄). 쓴 기록은 학습 줄로만 만들고, 재는 프로젝트가 들어 있거나 답이 새면 멈춤"""
    def dated(r):
        return {**r, "month": month.get(jf.group_of(r["purpose"]))}
    lines = [dated(r) for r in lines]
    test = [dated({"purpose": e["purpose"], "candidate": c, "kind": e["kind"], "domain": "space"}) for e in dev for c in e["names"]]
    h = jf.History.of(lines, earlier_only)
    return jf.table(names, lines, h, False, blank, seed), jf.table(names, test, h, True, seed=seed)


def answer_rows(f, dev, scores, known, seed):
    return [{"seed": seed, "fold": f, "q": q, "group": hashlib.sha256(e["group"].encode()).hexdigest()[:10], "kind": e["kind"], **score(e, s, known)}
            for q, (e, s) in enumerate(zip(dev, scores))]


def cmd_try(a):
    names = jf.names_of(a.features)
    if not names:
        raise SystemExit("--features 에 켤 피처를 적음. 있는 것: " + ", ".join(sorted(jf.FEATURES)))
    np, vecs, at, outer, _ = load_work(a)
    t0, month, out = time.perf_counter(), read(a.work / "months.json"), {"off": [], "on": []}
    for f, sp in outer.items():
        lines, dev = [r for r in sp["train"] if r["space"]], sp["dev"]
        for way, extra in (("off", None), ("on", extra_of(names, lines, dev, month, a.seed, a.blank, not a.any_time))):
            out[way] += answer_rows(f, dev, learn(np, vecs, at, lines, dev, a.seed, extra=extra), known_names(lines), a.seed)
    write(a.work / f"{try_name(a)}.{a.seed}.json", out)
    print("씨앗", a.seed, names, "끝", round(time.perf_counter() - t0), "초")


def try_name(a):
    return "try." + "+".join(jf.names_of(a.features)) + (f".blank{a.blank}" if a.blank else "") + (".anytime" if a.any_time else "")


def cmd_table(a):
    if a.features:
        return show(a.work, try_name(a), ("off", "on"), (("on", "off"),))
    print("고른 무게(묶음마다)", picked(a.work))
    return show(a.work, "fit", WAYS, PAIRS)


def show(work, stem, ways, pairs):
    rows = {w: {} for w in ways}
    for s in SEEDS:
        for w, rs in read(work / f"{stem}.{s}.json").items():
            rows[w] |= {(r["seed"], r["fold"], r["q"]): r for r in rs}
    neg = lambda v: [(g, -x) for g, x in v]  # noqa: E731  놓침 차이 → recall 차이
    print("\n| 방식 | " + " | ".join(f"recall@{k} {p}" for p in PARTS for k in KS) + " |\n|" + "---|" * (1 + len(PARTS) * len(KS)))
    for w in ways:
        cols = [js.pct([(r["group"], None if r[f"{k}|{p}"] is None else 1 - r[f"{k}|{p}"]) for r in rows[w].values()]) for p in PARTS for k in KS]
        print(f"| {w} | " + " | ".join(cols) + " |")
    print("\n| 견줌 | 갈래 | 문제 | recall@3 차이 | recall@5 차이 | 판단 |\n|---|---|---|---|---|---|")
    for w, b in pairs:
        for p in PARTS:
            d = [ask(rows, w, b, f"{k}|{p}") for k in KS]
            print(f"| {w} − {b} | {p} | {len(d[0]) // len(SEEDS)} | {js.pct(neg(d[0]), True)} | {js.pct(neg(d[1]), True)} | {js.verdict(*(js.cluster_ci(v) for v in d))} |")
    print("\n종류별 recall@3")
    for w in ways:
        print(w, {k: round(100 * js.mean([1 - r["3|all"] for r in rows[w].values() if r["kind"] == k]), 1) for k in jh.KINDS})


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def write(p, obj):
    Path(p).write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_mix", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["hold", "splits", "embed", "pick", "fit", "table", "try"])
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--data")
    ap.add_argument("--repos", nargs="+")
    ap.add_argument("--model-dir")
    ap.add_argument("--seed", type=int, choices=SEEDS)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--features", default="", help="켤 피처 이름들(쉼표로). 있는 것은 judge_features.FEATURES")
    ap.add_argument("--blank", type=float, default=0.0, help="가르칠 때 피처를 일부러 '기록 없음'으로 비우는 비율")
    ap.add_argument("--any-time", action="store_true", help="먼저 나온 프로젝트만 보는 규칙을 끔")
    a = ap.parse_args(argv)
    {"hold": cmd_hold, "splits": cmd_splits, "embed": cmd_embed, "pick": cmd_pick, "fit": cmd_fit, "table": cmd_table, "try": cmd_try}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
