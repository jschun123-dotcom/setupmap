"""새 피처 둘을 넣은 서비스 모델의 자료 판 만들기와, 서비스 코드로 다시 재기(결정 076).

    python -m fogmap.judge_release pack --work N2 --papers P/papers.json --data 자료판 --repos R1 R2 --hold M/hold.json --out incoming/judge-data [--before 2024-01]
        [--others bio=폴더 traffic=폴더 … --used used.jsonl … [--teach]]
    python -m fogmap.judge_release gate --work N2 --papers P/papers.json --data 자료판 --repos R1 R2 --hold M/hold.json --base 앞의 --before 판 --out incoming/judge-data
    python -m fogmap.judge_release fit  --work N2 --seed 1 --fold 0     # service/judge 의 학습과 응답 코드로 같은 문제를 잼
    python -m fogmap.judge_release table --work N2

- pack: 줄마다 paper(논문 제목의 번호), fold(묶음), month(나온 달), kind, about(후보의 공개 설명)을 더함. 후보 쪽 정리된 칸은 학습할 때 서비스 코드가 about 에서 뽑음. 비교 묶음과 제외 목록은 옛 판의 바이트 그대로
- others: 다른 도메인의 폴더(judge_bio 의 ready.json, world.json, public.json, texts.json). 그 연구가 쓴 것을 기록으로만 넣음(only_record: 가르치지 않음). R1 에 씀
  teach: 목적 글을 새로 쓴 연구의 줄은 가르치기도 함(R3 의 다섯 도메인). 기록은 똑같으므로 R1 과의 차이가 가르친 줄 하나로 남음
  used: 연구마다 저장소를 아는 파일들. 저장소를 모르면 제외 목록과 겹치는지 볼 수 없어 그 연구는 뺌
- before: 그 달부터 나온 논문을 뺌. 마지막 시험(2024-01 부터 나온 연구)을 볼 모델의 자료 판에 씀
- gate: 관문의 비교 묶음(결정 077)을 새로 만들어 끼운 자료 판. 학습 줄은 --base 의 바이트 그대로이고, 문제는 그 판에서 뺀 나중 논문들로 만듦
- N2 는 judge_more 의 작업 폴더. 화면에는 건수와 해시만
"""
import argparse
import json
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path

from fogmap import judge_compare as jc
from fogmap import judge_features as jf
from fogmap import judge_hard as jh
from fogmap import judge_mix as jm
from fogmap import judge_more as jr
from fogmap import judge_new as jn
from fogmap import judge_pack as jp
from fogmap import judge_purpose as jq
from fogmap import judge_select as js

def about_of(kind, key):
    """공개 목록의 한 줄 설명. 끝에 붙은 목록 이름은 뗌. 없으면 빈 글"""
    return re.sub(r"\s*\b(pypi|npm)$", "", jf.PUBLIC.get((kind, key), "")).strip()


def with_groups(rows, group):
    """줄마다 그룹(저장소를 함께 쓰는 논문들의 번호)을 적고, 한 그룹은 한 묶음으로. 묶음은 그룹에서 번호가 가장 빠른 논문의 것. 돌려줌: (줄들, 묶음을 옮긴 논문 수)"""
    was, fold = {r["paper"]: r["fold"] for r in rows}, {}
    for i in sorted(was):
        fold.setdefault(group[i], was[i])
    return [{**r, "group": group[r["paper"]], "fold": fold[group[r["paper"]]]} for r in rows], sum(fold[group[i]] != f for i, f in was.items())


def pack_rows(w, lines, ids, repo_of, domain="space"):
    """학습 줄과, 가르치지는 않지만 쓴 기록으로 세는 줄(너무 흔한 것)"""
    def row(i, kind, key, y, **more):
        p, name = w.p[i], w.label(kind, key)
        return {"repo": repo_of.get(i) or f"paper/{i}", "paper": i, "group": i, "fold": p["fold"], "month": p["month"], "purpose": p["text"], "candidate": name,
                "kind": kind, "label": y, "label4": "used" if y else "unknown", "sure": 1, "domain": domain, "about": about_of(kind, key), **more}
    out = [row(r["id"], r["kind"], r["name"], r["y"]) for r in lines]
    taught = {(r["id"], r["kind"], r["name"]) for r in lines if r["y"]}
    out += [row(i, k, n, 1, only_record=True) for i in ids for k, v in sorted(w.p[i]["used"].items()) for n in sorted(v) if (i, k, n) not in taught]
    return out


def world_of(a):
    d = jm.read(a.work / "world.json")
    jf.PUBLIC.update({tuple(k.split("|", 1)): v for k, v in jm.read(a.work / "public.json").items()})
    return jn.World(d["projects"], d["keywords"])


def repos_of(a):
    """논문 번호 → 저장소들"""
    repos = {}
    for r in jm.load_rows(a):
        if r["domain"] == "space":
            repos.setdefault(jq.ident(jq.paper_key(r["purpose"])), set()).add(r["repo"])
    for i, p in jm.read(a.papers).items():
        repos.setdefault(i, set()).update(p["repos"])
    return repos


class Field:
    """다른 도메인 하나: 연구들(w), 목적 글을 새로 쓴 연구(told), 후보의 공개 설명(public)"""

    def __init__(self, name, folder):
        d, shown = jm.read(folder / "ready.json")["projects"], jm.read(folder / "world.json")["projects"]
        self.name, self.told = name, set(jm.read(folder / "texts.json"))
        self.public = {tuple(k.split("|", 1)): v for k, v in jm.read(folder / "public.json").items() if v}
        self.w = jn.World({i: {**x, "used": shown.get(i, x)["used"]} for i, x in d.items()}, {})


def repos_known(paths, rows=()):
    """논문 번호 → 저장소들. used.jsonl(title_key, repos)과 옛 꼴의 줄(제목이 든 purpose, repo)을 모두 읽음"""
    out = {}
    for r in [*rows, *(r for p in paths for r in jc._read_jsonl(p))]:
        key = r.get("title_key") or jp.paper_title(r["purpose"])
        if key:
            out.setdefault(jq.ident(key), set()).update(x.lower() for x in (r.get("repo"), *(r.get("repos") or ())) if x)
    return {i: v for i, v in out.items() if v}


def other_rows(fields, taken, repos, before, teach, blocked):
    """다른 도메인의 줄. taken: 이미 든 연구, blocked(번호): 제외 목록이나 시험과 겹치나. 돌려줌: (줄들, 도메인마다 센 것)"""
    out, counts, taken, folds = [], {}, set(taken), set(range(jm.FOLDS))
    for f in fields:
        n, keep = Counter(), {}
        for i, x in sorted(f.w.p.items()):
            why = ("이미 든 연구" if i in taken else "달을 모름" if not x["month"] else "나중 연구" if before and x["month"] >= before
                   else "저장소를 모름" if i not in repos else "제외 목록이나 시험과 이어짐" if blocked(i) else None)
            n[why or "씀"] += 1
            if not why:
                keep[i] = x
        taken |= set(keep)
        w, home = jn.World(keep, {}), dict(jf.PUBLIC)
        lines = [r for r in jn.lines_of(w, folds, True, 0) if r["id"] in f.told] if teach and keep else []
        try:
            jf.PUBLIC.clear()
            jf.PUBLIC.update({**f.public, **{k: v for k, v in home.items() if v}})  # 같은 후보의 설명은 한 가지로: 우주 것이 있으면 그것
            out += pack_rows(w, lines, w.ids(folds), {i: min(v) for i, v in repos.items()}, f.name)
        finally:
            jf.PUBLIC.clear()
            jf.PUBLIC.update(home)
        counts[f.name] = n
    return out, counts


def shared_with(repos, exclude, dev, held):
    """번호 → 제외 목록, 비교 묶음의 논문, 시험 자리와 겹치나"""
    block = jp.block_of({i for e in exclude["sources"].values() for i in e["ids"]})
    papers = {e.get("paper") or jq.ident(jp.paper_title(e["purpose"])) for e in dev if e.get("paper") or jp.paper_title(e["purpose"])}
    return lambda i: i in papers or any(r.lower() in held or jp.pp.is_blocked(f"https://github.com/{r}", block) for r in repos.get(i, ()))


def stop_if_shared(ids, repos, exclude, dev, held):
    """제외 목록(옛 비교 묶음까지), 옛 비교 묶음의 논문, 새 시험 자리와 겹치면 멈춤. 저장소는 그 논문의 것을 모두 봄"""
    block = jp.block_of({i for e in exclude["sources"].values() for i in e["ids"]})
    papers = {jq.ident(t) for e in dev if (t := jp.paper_title(e["purpose"]))}
    bad = [i for i in ids if i in papers or any(r.lower() in held or jp.pp.is_blocked(f"https://github.com/{r}", block) for r in repos.get(i, ()))]
    if bad:
        raise SystemExit(f"제외 목록, 비교 묶음, 새 시험 자리와 겹치는 논문 {len(bad)}편")


def gate_questions(w, late, rest, seed=0, known=None):
    """관문의 문제: 나중 논문(late)마다 종류별로 하나, 후보 20개. 틀린 답은 나중 논문들이 쓴 것에서(모자라면 앞 논문 것).
    문제마다 틀린 답의 '기록 없음' 비율을 정답과 같게 뽑아, 기록이 있는지 없는지만으로는 맞힐 수 없음.
    known: {종류: 기록에 있는 이름들}. 없으면 앞 논문(rest)이 쓴 것. 돌려줌: (문제들, 못 채운 수)"""
    rng, out, few = random.Random(seed), [], 0
    for kind in jh.KINDS:
        common, have = w.common(rest, kind), known[kind] if known else set(w.counts([i for i in rest if w.p[i]["month"]], kind))
        for i in late:
            good = sorted(set(w.p[i]["used"].get(kind, ())) - common)
            if len(good) < jh.MIN_USED:
                continue
            good = rng.sample(good, min(jh.OWN_MAX, len(good)))
            need, bad = jh.POOL - len(good), []
            new = round(need * sum(n not in have for n in good) / len(good))
            for n, only in ((new, lambda c: c not in have), (need - new, lambda c: c in have)):  # noqa: B023
                bad += w.wrong(rng, i, kind, [late, rest], common, n, only)[0]
            if len(bad) < need:
                few += 1
                continue
            c = [(n, 1) for n in good] + [(n, 0) for n in bad]
            rng.shuffle(c)
            out.append({"id": i, "kind": kind, "names": [n for n, _ in c], "y": [y for _, y in c]})
    return out, few


def unlinked(late, papers, repos):
    """가르치는 논문(papers)과 저장소로 이어지지 않은 나중 논문만. 저장소는 논문마다 모두 보고, 다른 논문을 거쳐 이어진 것까지 뺌"""
    group = jm.groups_of({*late, *papers, *repos}, repos)
    taught = {group[i] for i in papers}
    return [i for i in late if group[i] not in taught]


def exam_lines(qs, w, repos, group):
    """관문 문제의 줄. group: 저장소를 하나라도 함께 쓰는 논문들의 번호. 대표 저장소(repo)가 달라도 이어진 논문은 관문이 한 표본으로 셈"""
    return [{"repo": min(repos.get(q["id"]) or {f"paper/{q['id']}"}), "paper": q["id"], "group": group[q["id"]], "month": w.p[q["id"]]["month"], "domain": "space",
             "purpose": w.p[q["id"]]["text"], "candidates": [{"id": f"c{j}", "text": w.label(q["kind"], n), "kind": q["kind"], "label4": "used" if y else "unknown"}
                                                             for j, (n, y) in enumerate(zip(q["names"], q["y"]), 1)]} for q in qs]


def cmd_gate(a):
    w, out, repos = world_of(a), jp.check_out(a.out), repos_of(a)
    _, _, dev, exclude = jp.load_pack(Path(a.data))
    man, pairs, _, _ = jp.load_pack(Path(a.base))
    rest, late = sorted({r["paper"] for r in pairs} & set(w.p)), sorted(i for i, p in w.p.items() if (p["month"] or "") >= man["before"])
    for r in pairs:
        if not r["repo"].startswith("paper/"):
            repos.setdefault(r["paper"], set()).add(r["repo"])
    late = unlinked(late, {r["paper"] for r in pairs}, repos)
    stop_if_shared(late, repos, exclude, dev, set(jm.read(a.hold)["ids"]))
    qs, few = gate_questions(w, late, rest)
    rows = exam_lines(qs, w, repos, jm.groups_of({*late, *repos}, repos))
    exclude["sources"]["devset"] = jp.source_entry({r["repo"].lower() for r in rows})
    files = {"pairs.jsonl": (Path(a.base) / "pairs.jsonl").read_bytes(), "devset.jsonl": jp.rows_bytes(rows), "exclude_ids.json": jp.json_bytes(exclude)}
    shas = {n: jp._sha(b) for n, b in files.items()}
    lists = exclude["sources"].items()
    new = {"data_hash": jp.data_hash(shas), "before": man["before"], "from": man["data_hash"], "files": {
        "pairs.jsonl": man["files"]["pairs.jsonl"],
        "devset.jsonl": {"sha256": shas["devset.jsonl"], "count": len(rows), "papers": len({q["id"] for q in qs}), "kinds": dict(Counter(q["kind"] for q in qs)),
                         "labels4": dict(Counter(c["label4"] for r in rows for c in r["candidates"]))},
        "exclude_ids.json": {"sha256": shas["exclude_ids.json"], "count": sum(e["count"] for _, e in lists), "sources": {
            s: {k: e[k] for k in ("status", "count", "repos", "sha256", "no_address", "unresolved")} for s, e in lists}}}}
    d, made = jp.write_pack(files, new, out)
    print("만듦" if made else "이미 있고 같음", d.name, "비교 묶음", shas["devset.jsonl"], json.dumps(new["files"]["devset.jsonl"], ensure_ascii=False), "못 채운 문제", few)


def domains_of(rows):
    """도메인마다 연구, 가르치는 줄, 기록으로만 보는 줄, 설명이 있는 줄의 수"""
    out = {}
    for r in rows:
        d = out.setdefault(r["domain"], {"papers": set(), "taught": 0, "only_record": 0, "about": 0})
        d["papers"].add(r["paper"])
        d["only_record" if r.get("only_record") else "taught"] += 1
        d["about"] += bool(r["about"])
    return {k: {**d, "papers": len(d["papers"])} for k, d in out.items()}


def cmd_pack(a):
    w, out, old = world_of(a), jp.check_out(a.out), Path(a.data)
    if a.before:
        w.p = {i: p for i, p in w.p.items() if (p["month"] or "") < a.before}
        w = jn.World(w.p, {k: v for k, v in w.index.kw.items() if k in w.p})
    repos = repos_of(a)
    man, _, dev, exclude = jp.load_pack(old)
    stop_if_shared(w.p, repos, exclude, dev, set(jm.read(a.hold)["ids"]))
    folds = set(range(jm.FOLDS))
    rows = pack_rows(w, jn.lines_of(w, folds, True, 0), w.ids(folds), {i: min(v) for i, v in repos.items() if v})
    if a.others:
        fields = [Field(*(f(x) for f, x in zip((str, Path), o.split("=", 1)))) for o in a.others]
        known = repos_known(a.used or [], [r for r in jm.load_rows(a) if r.get("domain") != "space"])
        more, counts = other_rows(fields, w.p, known, a.before, a.teach, shared_with(known, exclude, dev, set(jm.read(a.hold)["ids"])))
        rows += more
        for name, n in counts.items():
            print(name, dict(n))
        repos = {**repos, **{i: known[i] for i in {r["paper"] for r in more}}}
    rows, moved = with_groups(rows, jm.groups_of({r["paper"] for r in rows}, repos))
    print("저장소가 이어져 묶음을 옮긴 논문", moved)
    files = {"pairs.jsonl": jp.rows_bytes(rows), **{n: (old / n).read_bytes() for n in ("devset.jsonl", "exclude_ids.json")}}
    shas = {n: jp._sha(b) for n, b in files.items()}
    new = {"data_hash": jp.data_hash(shas), "files": {
        "pairs.jsonl": {"sha256": shas["pairs.jsonl"], "count": len(rows), "papers": len({r["paper"] for r in rows}), "domains": domains_of(rows), "only_record": sum(bool(r.get("only_record")) for r in rows),
                        "labels4": dict(Counter(r["label4"] for r in rows))},
        **{n: man["files"][n] for n in ("devset.jsonl", "exclude_ids.json")}}, "from": man["data_hash"], "before": a.before}
    d, made = jp.write_pack(files, new, out)
    print("만듦" if made else "이미 있고 같음", d.name, json.dumps(new["files"]["pairs.jsonl"], ensure_ascii=False))


class Kept:
    """이미 바꿔 둔 벡터를 돌려주는 임베딩. 서비스의 것과 같은 모델로 만든 값"""
    ident = "kept"

    def __init__(self, vecs, at):
        self.vecs, self.at = vecs, at

    def encode(self, texts):
        return self.vecs[[self.at[t] for t in texts]]


def cmd_fit(a):
    np, w, sp, vecs, at = jn.load(a)
    train, model = jm.service()
    cfg, enc, folds = train.read_config(Path(train.HERE) / "model_config.yaml"), Kept(vecs, at), set(range(jm.FOLDS))
    v, tr, t0 = sp["new"][str(a.fold)], folds - {a.fold}, time.perf_counter()
    jm.rest()
    data, _ = train.teach(pack_rows(w, v["train"], w.ids(tr), {}), enc, {**cfg, "seed": a.seed})
    p = model.Predictor(data, enc)
    got = [p.confidence(w.p[q["id"]]["text"], [w.label(q["kind"], n) for n in q["names"]], [q["kind"]] * len(q["names"])) for q in v["dev"]]
    jm.write(a.work / f"served.{a.seed}.{a.fold}.json", jn.score(w, v["dev"], got, tr, a.seed))
    print("씨앗", a.seed, "묶음", a.fold, round(time.perf_counter() - t0), "초")


def cmd_table(a):
    old = set(jm.read(a.work / "asked.json"))

    def new(rows):
        return [r for r in rows if f"{r['group']}|{r['kind']}" not in old]
    mine = new([r for f in sorted(a.work.glob("served.*.json")) for r in jm.read(f)])
    lab = [jm.read(f) for f in sorted(a.work.glob("more.*.json"))]
    print("서비스 코드", " / ".join(js.pct([(r["group"], 1 - r[f"{k}|all"]) for r in mine]) for k in jm.KS))
    for name in ("base", "near+fields"):
        rows = new([r for e in lab for r in e[name]])
        print(name, "과 견줌", *jr.compare(mine, rows))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_release", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["pack", "gate", "fit", "table"])
    for x in ("work", "papers", "hold"):
        ap.add_argument("--" + x, type=Path)
    for x in ("data", "out", "before", "base"):
        ap.add_argument("--" + x)
    for x in ("repos", "others", "used"):
        ap.add_argument("--" + x, nargs="+")
    ap.add_argument("--teach", action="store_true")
    ap.add_argument("--seed", type=int, choices=jm.SEEDS)
    ap.add_argument("--fold", type=int, choices=range(jm.FOLDS))
    a = ap.parse_args(argv)
    {"pack": cmd_pack, "gate": cmd_gate, "fit": cmd_fit, "table": cmd_table}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
