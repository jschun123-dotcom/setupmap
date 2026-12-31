"""새 우주 논문과 도구 목록을 더 모으기(결정 076). 계획은 판 기록 문서의 '문제와 자료 늘리기'.

    python -m fogmap.judge_more gather --work P --data 자료판 --grown G --repos R1 R2      # 겹치는 것을 뺀 새 논문 고르기, 요약과 달 받기
    python -m fogmap.judge_more deps   --work P --world N/world.json --data 자료판 --until 07:30 # 도구 이름 읽기(인증 없이 시간당 55회, 이어 하기 됨)
    python -m fogmap.judge_more check  --work P                                               # 새 글에 정답 이름이 남았나(P/aliases.json 을 함께 봄)
    python -m fogmap.judge_more world  --work P --world N/world.json --out N2                 # 앞 논문과 합치기
    python -m fogmap.judge_more splits --work N2 --world N/splits.json --names names.json --public public.json
    python -m fogmap.judge_new  embed  --work N2 --model-dir E5
    python -m fogmap.judge_more fit    --work N2 --seed 1 [--fold 0]                           # 기준, ①, ②, ①+② 를 고정한 모양으로
    python -m fogmap.judge_more table  --work N2

- P 는 커밋하지 않는 폴더. papers.json 은 judge_purpose 와 같은 꼴이라 batches 와 check 를 그대로 씀. 화면에는 건수만
"""
import argparse
import json
import re
import time
import urllib.parse
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from fogmap import judge_compare as jc
from fogmap import judge_grow as jg
from fogmap import judge_hard as jh
from fogmap import judge_mix as jm
from fogmap import judge_new as jn
from fogmap import judge_pack as jp
from fogmap import judge_purpose as jq
from fogmap import judge_select as js
from fogmap import public_extras as px
from fogmap import public_pairs as pp

NO_CODE, SATELLITE = 560, 0.2  # 코드 없는 논문의 수와 그 가운데 위성 논문의 몫
PER_HOUR = 55
NEAR, FIELDS = (["near20r"], 5.0), (["fit_task", "fit_data", "fit_lang"], 5.0)  # 앞 208문제에서 고른 모양. 새로 고르지 않음
WAYS = {"base": [], "near": [NEAR], "fields": [FIELDS], "near+fields": [NEAR, FIELDS],
        "mark": [NEAR]}  # 확인용: ①의 값은 지우고 '기록 없음' 표시만 남김
SAME = {"sklearn": ("scikit-learn", "scikit-learn")}  # 옛 이름으로 적힌 같은 도구


def papers_of(grown):
    """늘린 자료의 우주 줄 → {번호: 논문}"""
    out = {}
    for g in grown:
        if g["domain"] == "space":
            key = jq.paper_key(g["purpose"])
            p = out.setdefault(jq.ident(key), {"key": key, "title": re.search(r"「(.+?)」", g["purpose"])[1], "arxiv": None, "abstract": None, "src": None,
                                               "month": None, "linked": bool(g["linked"]), "repos": sorted(r.lower() for r in g.get("repos") or []),
                                               "keyword": g["keyword"], "used": {}})
            p["used"].setdefault(g["kind"], {})[jc.cand_name(g["candidate"])] = jc.bare_name(g["candidate"])
    return out


def fresh(papers, keys, repos):
    """앞 자료나 제외 목록과 같은 논문·같은 저장소를 뺀 것"""
    return {i: p for i, p in papers.items() if p["key"] not in keys and not set(p["repos"]) & repos}


def choose(papers, n=NO_CODE, share=SATELLITE):
    """코드 있는 것은 모두, 코드 없는 것은 문제가 될 수 있는 것에서 해시 차례로 n 편(위성은 share 까지)"""
    out, sat, left = {i: p for i, p in papers.items() if p["linked"]}, 0, n
    for i in sorted(papers):
        p = papers[i]
        if left and not p["linked"] and any(len(v) >= 2 for v in p["used"].values()):
            if p["keyword"] == "satellite":
                if sat >= int(n * share):
                    continue
                sat += 1
            out[i] = p
            left -= 1
    return out


def cmd_gather(a):
    a.work.mkdir(parents=True, exist_ok=True)
    old = jm.load_rows(a)
    ids = {i for s in jm.read(Path(a.data) / "exclude_ids.json")["sources"].values() for i in s["ids"]}
    keys, repos = {jp.paper_title(r["purpose"]) for r in old}, {r["repo"].lower() for r in old} | ids
    for f in a.repos:
        keys |= {jq.title_key(r["title"]) for r in jc._read_jsonl(f) if r["repo"].lower() in ids}
    every = papers_of(jc._read_jsonl(a.grown))
    got = choose(fresh(every, keys, repos))
    print("우주 논문", len(every), "겹치지 않는 것", len(fresh(every, keys, repos)), "고른 것: 코드 있음", sum(p["linked"] for p in got.values()),
          "코드 없음", sum(not p["linked"] for p in got.values()), "위성", sum(p["keyword"] == "satellite" and not p["linked"] for p in got.values()))
    ns, order = "{http://www.w3.org/2005/Atom}", sorted(got)
    for i in range(0, len(order), 5):
        part = [got[k] for k in order[i:i + 5]]
        q = " OR ".join(f'ti:"{jq.title_key(p["title"])}"' for p in part)
        for e in jq.ET.fromstring(jq.get(jq.ARXIV + urllib.parse.urlencode({"search_query": q, "max_results": 25}))).findall(ns + "entry"):
            for p in part:
                if jq.alike(e.findtext(ns + "title", ""), p["title"]) >= 0.8:
                    p.update(abstract=" ".join(e.findtext(ns + "summary", "").split()), month=e.findtext(ns + "published", "")[:7], src="arxiv")
        time.sleep(jq.GAP)
    kept = {k: p for k, p in got.items() if p["abstract"]}
    jm.write(a.work / "papers.json", kept)
    print("요약을 받은 것: 코드 있음", sum(p["linked"] for p in kept.values()), "코드 없음", sum(not p["linked"] for p in kept.values()),
          "2024-01 부터", sum(p["month"] >= jm.CUTOFF for p in kept.values()))


# ---------- 도구 이름 ----------

def reading_order(papers, world, repo_of):
    """[(논문 번호, 저장소)]: 도구 기록이 없는 앞 논문 먼저(글이 이미 있어 바로 문제가 됨), 그다음 새 논문"""
    new = [(i, p["repos"][0]) for i, p in sorted(papers.items()) if p["repos"] and "package" not in p["used"]]
    old = [(i, repo_of[i]) for i, x in sorted(world.items()) if "package" not in x["used"] and i in repo_of]
    return old + new


def tool_names(row):
    """읽은 줄 → {이름 열쇠: 이름}. 앞 자료와 같은 거르기(흔한 도구, 뜻 없는 이름)"""
    got = [jc.bare_name(c["candidate"]) for c in px.candidates_for(row["repo"], row, None, None) if c["kind"] == "package" and c["sure"] == 1]
    return {jc.cand_name(n): n for n in got if jg.keep_name(n)}


def cmd_deps(a):
    pp.UA = jq.AGENT["User-Agent"]  # 바깥에 프로젝트 이름을 보내지 않음
    end = datetime.combine(datetime.now().date(), datetime.strptime(a.until, "%H:%M").time())
    end += timedelta(days=end < datetime.now())
    repo_of = {}
    for r in jm.load_rows(a):
        if r["domain"] == "space":
            repo_of.setdefault(jq.ident(jq.paper_key(r["purpose"])), r["repo"])
    out, order = a.work / "deps.jsonl", reading_order(jm.read(a.work / "papers.json"), jm.read(a.world)["projects"], repo_of)
    done = {json.loads(x)["id"] for x in out.open(encoding="utf-8")} if out.exists() else set()
    pacer, n = pp.Pacer(PER_HOUR), Counter()
    print("읽을 곳", len(order), "이미 읽음", len(done), "끝낼 때", end, flush=True)
    for i, repo in order:
        if i in done:
            continue
        if datetime.now() > end:
            break
        try:
            row = pp.fetch_repo(repo, pp._http_get, pacer)
        except pp.RateLimited:
            n["한도"] += 1
            if n["한도"] > 5:
                break
            time.sleep(3600)
            continue
        names = tool_names(row)
        n[row["status"]] += 1
        n["도구 둘 이상"] += len(names) >= 2
        with out.open("a", encoding="utf-8", newline="\n") as f:  # 이름만. 원문도 저장소 이름도 남기지 않음
            f.write(json.dumps({"id": i, "status": row["status"], "names": names}, ensure_ascii=False) + "\n")
        if sum(n.values()) % 20 < 2:
            print(datetime.now().strftime("%H:%M"), dict(n), "요청", pacer.count, flush=True)
    print("끝", dict(n), "요청", pacer.count)


# ---------- 합치기 ----------

def merged(world, papers, texts, off, deps):
    """앞 논문 + 새 논문. 새 논문에는 new 와 linked 표시. 도구 이름은 비어 있던 칸에만 넣음"""
    out = {i: {**x, "used": {k: dict(v) for k, v in x["used"].items()}} for i, x in world["projects"].items()}
    kw = dict(world["keywords"])
    for i, p in papers.items():
        if i not in off:
            out[i] = {"text": texts[i], "month": p["month"], "fold": jm.fold_of(p["key"]), "new": True, "linked": p["linked"], "repos": sorted(p.get("repos") or ()),
                      "used": {k: dict(v) for k, v in p["used"].items()}}
            kw[i] = p["keyword"]
    jm.one_fold(out, {i: x.get("repos") or () for i, x in out.items()})
    for d in deps:
        if d["id"] in out and d["names"]:
            out[d["id"]]["used"].setdefault("package", dict(SAME.get(k, (k, v)) for k, v in d["names"].items()))
    return {"projects": out, "keywords": {k: v for k, v in kw.items() if v}}


def cmd_world(a):
    deps = [json.loads(x) for x in (a.work / "deps.jsonl").open(encoding="utf-8")]
    old = jm.read(a.world)
    w = merged(old, jm.read(a.work / "papers.json"), jq.written(a.work), set(jm.read(a.work / "off.json")), deps)
    a.out.mkdir(parents=True, exist_ok=True)
    jm.write(a.out / "world.json", w)
    p = w["projects"]
    print("앞 논문", len(old["projects"]), "새 논문", sum(bool(x.get("new")) for x in p.values()), "코드 있음", sum(bool(x.get("linked")) for x in p.values()),
          "도구를 쓴 기록", sum("package" in x["used"] for x in old["projects"].values()), "→", sum("package" in x["used"] for x in p.values()))


def cmd_check(a):
    papers, texts, al, off = jm.read(a.work / "papers.json"), jq.written(a.work), jq.load_aliases(a.work), set(jm.read(a.work / "off.json"))
    tools = {d["id"]: d["names"] for d in map(json.loads, (a.work / "deps.jsonl").open(encoding="utf-8"))}
    print("글", len(texts), "글 없는 논문", len(set(papers) - set(texts)), "꼴이 틀린 글", sum(bool(jq.shape_faults(t)) for t in texts.values()),
          "같은 글", len(texts) - len(set(texts.values())))
    found = [{"id": i, "kind": k, "name": n} for i, p in papers.items() if i not in off
             for k, v in {**p["used"], "package": {**tools.get(i, {}), **p["used"].get("package", {})}}.items() for n in jq.left_names(texts[i], sorted(v.values()), al)]
    jm.write(a.work / "found.json", found)
    print("글에 남은 정답 이름", dict(Counter(f["kind"] for f in found)), "글", len({f["id"] for f in found}))


# ---------- 문제, 재기, 표 ----------

def cmd_splits(a):
    d, seen, folds = jm.read(a.work / "world.json"), jm.read(a.world)["new"], set(range(jm.FOLDS))
    w, n, out = jn.World(d["projects"], d["keywords"]), Counter(), {}
    for f in sorted(folds):
        qs, few = jn.questions(w, f, folds - {f}, True, f)
        n.update(few)
        out[f] = {"dev": qs, "train": jn.lines_of(w, folds - {f}, True, f)}
    urls = {(x["kind"], x["key"]): x.get("url") or "" for x in jm.read(a.names)}
    public = {tuple(k.split("|", 1)): v for k, v in jm.read(a.public).items()}
    lang = {k: "npm" if "npmjs" in u else "pypi" if "pypi" in u else "" for k, u in urls.items()}
    about = {f"{k}|{c}": f"{public.get((k, c), '')} {lang.get((k, c), '')}".strip() for x in w.p.values() for k, v in x["used"].items() for c in v}
    jm.write(a.work / "splits.json", {"new": out})
    jm.write(a.work / "public.json", about)
    jm.write(a.work / "asked.json", sorted(f"{q['id']}|{q['kind']}" for v in seen.values() for q in v["dev"]))
    old = set(jm.read(a.work / "asked.json"))
    qs = [q for v in out.values() for q in v["dev"]]
    new = [q for q in qs if f"{q['id']}|{q['kind']}" not in old]
    print("프로젝트", len(w.p), "문제", len(qs), "앞에서 잰 것과 같은 것", len(qs) - len(new), "/", len(old), "새 문제", len(new), "논문", len({q["id"] for q in new}))
    print("새 문제: 종류", dict(Counter(q["kind"] for q in new)), dict(Counter(source(w.p[q["id"]]) for q in new)), "정답", sum(sum(q["y"]) for q in new), dict(n))
    print("학습 줄", [len(v["train"]) for v in out.values()], "설명 있는 이름", sum(bool(v) for v in about.values()), "/", len(about))
    for what, own in (("문제", True), ("학습 줄", False)):  # '기록 없음' 이 정답을 드러내는지
        t = Counter()
        for f, v in out.items():
            its = [dict(r, y=y) for r, y in zip(jn.flat(v["dev"]), (y for q in v["dev"] for y in q["y"]))] if own else v["train"]
            for r, c in zip(its, jn.columns(w, ["near10"], its, folds - {f})):
                t[r["y"], c[1] == 1.0] += 1
        print("  ", what, "기록 없음: 정답 %.1f%%, 틀린 답 %.1f%%" % tuple(100 * t[y, True] / (t[y, True] + t[y, False]) for y in (1, 0)))


def source(p):
    return "코드 없는 논문" if p.get("new") and not p["linked"] else "새 프로젝트" if p.get("new") else "앞 프로젝트"


def cmd_fit(a):
    np, w, sp, vecs, at = jn.load(a)
    folds, out, t0 = set(range(jm.FOLDS)), {k: [] for k in WAYS}, time.perf_counter()
    for f, v in ((f, v) for f, v in sp["new"].items() if a.fold is None or int(f) == a.fold):
        tr = folds - {int(f)}
        for k, shapes in WAYS.items():
            if k == "mark":
                x, xt = ([[0.0, c[1]] for c in jn.columns(w, NEAR[0], r, tr)] for r in (v["train"], jn.flat(v["dev"])))
                sc = jn.learn(np, w, vecs, at, v["train"], v["dev"], a.seed, (jn.blanked(x, jn.BLANK, a.seed), xt), NEAR[1])
                out[k] += jn.score(w, v["dev"], sc, tr, a.seed)
                continue
            sc = (jn.run(np, w, vecs, at, v["train"], v["dev"], tr, shapes, a.seed, False) if shapes
                  else jn.learn(np, w, vecs, at, v["train"], v["dev"], a.seed))
            out[k] += jn.score(w, v["dev"], sc, tr, a.seed)
    jm.write(a.work / f"more.{a.seed}.{'all' if a.fold is None else a.fold}.json", out)
    print("씨앗", a.seed, "묶음", a.fold, round(time.perf_counter() - t0), "초")


def diffs(rows, base, k):
    """짝지은 차이 [(논문, 놓친 비율의 차이)]. 갈래에 정답이 없는 문제는 뺌"""
    b = {(r["seed"], r["group"], r["kind"]): r[k] for r in base}
    return [(r["group"], r[k] - b[r["seed"], r["group"], r["kind"]]) for r in rows if r[k] is not None]


def compare(rows, base, part="all"):
    d = [diffs(rows, base, f"{k}|{part}") for k in jm.KS]
    if not d[0]:
        return "문제 없음", None
    cis = [js.cluster_ci(x) for x in d]
    n = len(d[0]) // len({r["seed"] for r in rows})
    return f"{n} | " + " / ".join(js.pct([(g, -x) for g, x in v], True) for v in d), js.verdict(*cis)


def cmd_table(a):
    p, old = jm.read(a.work / "world.json")["projects"], set(jm.read(a.work / "asked.json"))
    every = [jm.read(f) for f in sorted(a.work.glob("more.*.json"))]
    rows = {k: [r for e in every for r in e[k]] for k in WAYS}
    count = Counter((r["seed"], r["group"], r["kind"]) for r in rows["base"])
    if max(count.values()) > 1 or len({n for n in Counter(s for s, _, _ in count).values()}) > 1:
        raise SystemExit("겹치거나 빠진 묶음이 있음")
    print("씨앗", len({s for s, _, _ in count}), "문제", len({k[1:] for k in count}))

    def new(r):
        return f"{r['group']}|{r['kind']}" not in old
    cuts = {"새 문제(판단)": new, "앞 문제": lambda r: not new(r)}
    cuts |= {f"새 문제, {s}": lambda r, s=s: new(r) and source(p[r["group"]]) == s for s in ("앞 프로젝트", "새 프로젝트", "코드 없는 논문")}
    cuts["새 문제, 코드 있는 프로젝트"] = lambda r: new(r) and source(p[r["group"]]) != "코드 없는 논문"
    cuts |= {f"새 문제, {k}": lambda r, k=k: new(r) and r["kind"] == k for k in jh.KINDS}
    for name, keep in cuts.items():
        got = {k: [r for r in v if keep(r)] for k, v in rows.items()}
        if not got["base"]:
            continue
        print(f"\n[{name}] 기준 " + " / ".join(js.pct([(r["group"], 1 - r[f"{k}|all"]) for r in got["base"]]) for k in jm.KS))
        for k in list(WAYS)[1:]:
            for part in (jn.PARTS if name.startswith(("새 문제(", "앞")) else ("all",)):
                print("  ", k, part, *compare(got[k], got["base"], part))
        if name == "새 문제(판단)":
            for k in ("near", "fields"):
                print("   near+fields 와", k, "견줌", *compare(got["near+fields"], got[k]))
            print("   near 와 mark 견줌", *compare(got["near"], got["mark"]))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_more", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["gather", "deps", "check", "world", "splits", "fit", "table"])
    for x in ("work", "world", "out"):
        ap.add_argument("--" + x, type=Path)
    for x in ("data", "grown", "names", "public"):
        ap.add_argument("--" + x)
    ap.add_argument("--repos", nargs="+")
    ap.add_argument("--until", default="07:30")
    ap.add_argument("--seed", type=int, choices=jm.SEEDS)
    ap.add_argument("--fold", type=int, choices=range(jm.FOLDS), help="fit 을 묶음마다 나눠 동시에 돌릴 때")
    a = ap.parse_args(argv)
    {"gather": cmd_gather, "deps": cmd_deps, "check": cmd_check, "world": cmd_world, "splits": cmd_splits, "fit": cmd_fit, "table": cmd_table}[a.cmd](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
