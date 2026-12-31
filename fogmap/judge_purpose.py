"""목적 글 다시 쓰기(결정 076): 논문 요약을 받아 사람 말로 다시 쓴 글로 바꾸고, 정답 이름이 남았는지 검사하고, 기준 점수를 다시 냄.

    python -m fogmap.judge_purpose fetch   --data 자료판 --repos R1 R2 --work W   # 요약 받기(arXiv 먼저, 못 찾으면 OpenAlex)
    python -m fogmap.judge_purpose batches --work W                                # 번호·제목·요약만 든 묶음. 정답과 저장소는 넣지 않음
    python -m fogmap.judge_purpose check   --work W --data 자료판                  # 꼴 검사, 남은 정답 이름 찾기
    python -m fogmap.judge_purpose base    --work W --mix M --seed 1               # 같은 문제, 새 글로 배우고 잼(M: judge_mix 의 작업 폴더)
    python -m fogmap.judge_purpose table   --work W --mix M

- 쓰는 지시문은 judge_purpose_guide.md. 쓴 글은 W/written/*.json {번호: "줄\\n줄\\n줄"}
- W 는 커밋하지 않는 폴더. 화면에는 건수와 해시만
"""
import argparse
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from fogmap import judge_compare as jc
from fogmap import judge_mix as jm
from fogmap import judge_pack as jp

ARXIV, OPENALEX = "https://export.arxiv.org/api/query?", "https://api.openalex.org/works?"
GAP = 3.5          # arXiv 는 3초에 한 번, 한 줄로만
OPENALEX_MAX = 50  # 열쇠 없이 쓰는 하루 몫이 적음(같은 인터넷 주소끼리 함께 씀)
BATCH = 40
AGENT = {"User-Agent": "research-script/1.0"}


def paper_key(purpose):
    key = jp.paper_title(purpose)
    if not key:
        raise SystemExit("제목이 없는 목적 글이 있음")
    return key


def ident(key):
    return hashlib.sha256(key.encode()).hexdigest()[:8]


def title_key(title):
    return " ".join(re.findall(r"\w+", (title or "").lower()))


def alike(a, b):
    """두 제목의 낱말이 겹치는 정도(0~1)"""
    a, b = set(title_key(a).split()), set(title_key(b).split())
    return len(a & b) / max(len(a | b), 1)


# ---------- 요약 받기 ----------

def get(url):
    for wait in (10, 30, None):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as r:
                return r.read()
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)


def arxiv_entries(xml):
    """[(번호(판 뺌), 제목, 요약)]"""
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = []
    for e in ET.fromstring(xml).findall("a:entry", ns):
        text = {k: " ".join((e.findtext(f"a:{k}", "", ns)).split()) for k in ("id", "title", "summary")}
        out.append((re.sub(r"v\d+$", "", text["id"].split("/abs/")[-1]), text["title"], text["summary"]))
    return out


def plain_abstract(index):
    """OpenAlex 의 {낱말: [자리]} → 글"""
    at = sorted((i, w) for w, places in (index or {}).items() for i in places)
    return " ".join(w for _, w in at)


def cmd_fetch(a):
    rows, meta = jm.load_rows(a), {}
    for p in a.repos:
        for r in jc._read_jsonl(p):
            meta.setdefault(r["repo"].lower(), r)
    a.work.mkdir(parents=True, exist_ok=True)
    out = a.work / "papers.json"
    papers = jm.read(out) if out.exists() else {}
    for r in rows:
        if r["domain"] == "space":
            m, key = meta[r["repo"].lower()], paper_key(r["purpose"])
            num = re.search(r"(?<!\d)\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7}", f"{m.get('arxiv_id') or ''} {m.get('paper_url') or ''}")
            papers.setdefault(ident(key), {"key": key, "title": m["title"].strip(), "arxiv": num[0] if num else None, "abstract": None, "src": None})
    left = [p for p in papers.values() if p["arxiv"] and not p["abstract"]]
    for i in range(0, len(left), 80):
        part = {p["arxiv"]: p for p in left[i:i + 80]}
        for num, _, text in arxiv_entries(get(ARXIV + urllib.parse.urlencode({"id_list": ",".join(part), "max_results": 100}))):
            if num in part and text:
                part[num].update(abstract=text, src="arxiv")
        time.sleep(GAP)
    left = [p for p in papers.values() if not p["abstract"]]
    for i in range(0, len(left), 5):
        q = " OR ".join(f'ti:"{title_key(p["title"])}"' for p in left[i:i + 5])
        for _, title, text in arxiv_entries(get(ARXIV + urllib.parse.urlencode({"search_query": q, "max_results": 25}))):
            for p in left[i:i + 5]:
                if text and alike(title, p["title"]) >= 0.8:
                    p.update(abstract=text, src="arxiv 제목")
        time.sleep(GAP)
    jm.write(out, papers)
    for p in [p for p in papers.values() if not p["abstract"]][:OPENALEX_MAX]:
        q = urllib.parse.urlencode({"filter": "title.search:" + title_key(p["title"]), "per-page": 5, "select": "title,abstract_inverted_index"})
        for w in json.loads(get(OPENALEX + q))["results"]:
            if alike(w["title"], p["title"]) >= 0.8 and w["abstract_inverted_index"] and not p["abstract"]:
                p.update(abstract=plain_abstract(w["abstract_inverted_index"]), src="openalex")
        time.sleep(1)
    jm.write(out, papers)
    print("논문", len(papers), dict(Counter(p["src"] or "못 찾음" for p in papers.values())), "sha256", hashlib.sha256(out.read_bytes()).hexdigest())


def cmd_batches(a):
    """해시 차례로 나눔. 새 시험 자리인지는 적지 않음"""
    papers, d = jm.read(a.work / "papers.json"), a.work / "batches"
    d.mkdir(exist_ok=True)
    ids = sorted(papers)
    for i in range(0, len(ids), BATCH):
        text = "\n\n".join(f"[{k}] {papers[k]['title']}\n{papers[k]['abstract'] or '(요약 없음)'}" for k in ids[i:i + BATCH])
        (d / f"{i // BATCH:02d}.txt").write_text(text + "\n", encoding="utf-8")
    print("묶음", len(range(0, len(ids), BATCH)), "글", len(ids))


# ---------- 검사 ----------

def written(work):
    out = {}
    for f in sorted((work / "written").glob("*.json")):
        got = jm.read(f)
        if twice := set(got) & set(out):
            raise SystemExit(f"두 번 쓴 번호 {len(twice)}건")
        out |= got
    return out


BANNED = re.compile(r"논문|연구|재현|「|」|어떤 상황인가|무엇을 하고 싶은가")


def shape_faults(text):
    lines = text.split("\n")
    out = [] if len(lines) == 3 and all(x.strip() for x in lines) else ["세 줄이 아님"]
    out += [] if 80 <= len(text) <= 220 else ["길이"]
    return out + (["쓰지 않는 말"] if BANNED.search(text) else [])


def initials(name):
    """세 낱말 이상 이름의 머리글자(대문자)"""
    w = re.findall(r"[A-Za-z][A-Za-z0-9]*", name)
    return "".join(x[0] for x in w).upper() if len(w) >= 3 else None


def forms(name, aliases):
    """이름이 글에 나올 수 있는 꼴: 이름 그대로, 괄호 안 줄임말, 머리글자, 따로 적은 줄임말과 한글 표기"""
    bare = jc.bare_name(name)
    got = {bare, re.sub(r"\s*\(.*?\)", "", bare), *re.findall(r"\(([^)]+)\)", bare), *aliases.get(jc.cand_name(name), [])}
    return {g for g in got if g} | ({initials(bare)} - {None})


def appears(form, text):
    """영문·숫자 꼴은 앞뒤에 영문·숫자가 붙지 않아야 하고(대소문자 무시, 세 글자 이하는 대문자까지 같아야 함), 한글 꼴은 글에 들기만 하면"""
    if re.search(r"[가-힣]", form):
        return form in text
    flags = 0 if len(form) <= 3 else re.I
    return bool(re.search(r"(?<![A-Za-z0-9])" + re.escape(form) + r"(?![A-Za-z0-9])", text, flags))


def left_names(text, names, aliases):
    """글에 남은 이름들. names: [이름]"""
    return [n for n in names if any(appears(f, text) for f in forms(n, aliases))]


def answers(rows):
    """{글 번호: {종류: 이름들}}. 확정 정답만"""
    out = {}
    for r in rows:
        if r["domain"] == "space" and r["label"] == 1:
            out.setdefault(ident(paper_key(r["purpose"])), {}).setdefault(r["kind"], set()).add(jc.bare_name(r["candidate"]))
    return out


def load_aliases(work):
    p = work / "aliases.json"
    return jm.read(p) if p.exists() else {}


def cmd_check(a):
    papers, new, own, al = jm.read(a.work / "papers.json"), written(a.work), answers(jm.load_rows(a)), load_aliases(a.work)
    print("쓴 글", len(new), "남은 글", len(set(papers) - set(new)), "모르는 번호", len(set(new) - set(papers)), "같은 글", len(new) - len(set(new.values())))
    bad = {k: f for k, t in new.items() if (f := shape_faults(t))}
    print("꼴이 틀린 글", len(bad), dict(Counter(x for f in bad.values() for x in f)))
    hit, found = Counter(), []
    for k, t in new.items():
        for kind, names in own.get(k, {}).items():
            for n in left_names(t, sorted(names), al):
                hit[kind] += 1
                found.append({"id": k, "kind": kind, "name": n})
    jm.write(a.work / "found.json", found)
    jm.write(a.work / "bad.json", bad)
    print("글에 남은 정답 이름", dict(hit), "글 수", len({f["id"] for f in found}))


# ---------- 기준 점수 다시 ----------

def swap(split, new):
    """judge_mix 의 묶음에서 우주 줄만 남기고 목적 글만 새 글로. 후보와 나눈 자리는 그대로"""
    def text(p):
        return new[ident(paper_key(p))]
    return {"train": [dict(r, purpose=text(r["purpose"])) for r in split["train"] if r["space"]],
            "dev": [dict(e, purpose=text(e["purpose"])) for e in split["dev"]]}


def cmd_base(a):
    import numpy as np
    outer, new, npy, t0 = jm.read(a.mix / "splits.json")["outer"], written(a.work), a.work / "emb.npy", time.perf_counter()
    outer = {f: swap(sp, new) for f, sp in outer.items()}
    texts = sorted({t for sp in outer.values() for r in sp["train"] for t in (r["purpose"], r["candidate"])}
                   | {t for sp in outer.values() for e in sp["dev"] for t in (e["purpose"], *e["names"])})
    if a.embed:
        jm.service()
        from app.encoder import E5Small
        jm.rest(jm.FLOOR_MB + 300)
        np.save(npy, E5Small(a.model_dir, workers=4).encode(texts).astype(np.float32))
        jm.write(a.work / "texts.json", texts)
        return print("글", len(texts), round(time.perf_counter() - t0), "초")
    if jm.read(a.work / "texts.json") != texts:
        raise SystemExit("글이 바뀜. base --embed 를 다시")
    vecs, at, out = np.load(npy), {t: i for i, t in enumerate(texts)}, []
    for f, sp in outer.items():
        out += jm.answer_rows(f, sp["dev"], jm.learn(np, vecs, at, sp["train"], sp["dev"], a.seed), jm.known_names(sp["train"]), a.seed)
    jm.write(a.work / f"base.{a.seed}.json", out)
    print("씨앗", a.seed, "끝", round(time.perf_counter() - t0), "초")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_purpose", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["fetch", "batches", "check", "base", "table"])
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--data")
    ap.add_argument("--repos", nargs="+")
    ap.add_argument("--mix", type=Path)
    ap.add_argument("--model-dir")
    ap.add_argument("--embed", action="store_true")
    ap.add_argument("--seed", type=int, choices=jm.SEEDS)
    a = ap.parse_args(argv)
    {"fetch": cmd_fetch, "batches": cmd_batches, "check": cmd_check, "base": cmd_base, "table": cmd_table}[a.cmd](a)
    return 0


def parts_of(outer, texts_of, aliases):
    """문제의 정답을 갈래로 셈: 이름이 그대로 적힘(옛 셈), 줄임말·한글 표기까지 본 것(종류별)"""
    c = Counter()
    for sp in outer.values():
        for e in sp["dev"]:
            t = texts_of(e["purpose"])
            for n, y in zip(e["names"], e["y"]):
                if y:
                    c["정답"] += 1
                    c["그대로 적힘"] += jc.cand_name(n) in t.lower()
                    c[f"다른 꼴까지 {e['kind']}"] += bool(left_names(t, [n], aliases))
    return dict(c)


def rule_rows(outer, texts_of, seed=0):
    """단순 규칙(이름 낱말이 목적에 있나)의 줄"""
    from fogmap import judge_select as js
    out = []
    for f, sp in outer.items():
        dev = [dict(e, purpose=texts_of(e["purpose"])) for e in sp["dev"]]
        known = jm.known_names(sp["train"])
        out += jm.answer_rows(f, dev, [[js.word_overlap(n, e["purpose"]) for n in e["names"]] for e in dev], known, seed)
    return out


def cmd_table(a):
    from fogmap import judge_select as js
    outer, new, al = jm.read(a.mix / "splits.json")["outer"], written(a.work), load_aliases(a.work)
    ways = {"옛 글": lambda p: p, "새 글": lambda p: new[ident(paper_key(p))]}
    for w, f in ways.items():
        print(w, parts_of(outer, f, al))
    rows = {"모델, 옛 글": [r for s in jm.SEEDS for r in jm.read(a.mix / f"fit.{s}.json")["space"]],
            "모델, 새 글": [r for s in jm.SEEDS for r in jm.read(a.work / f"base.{s}.json")],
            **{f"단순 규칙, {w}": rule_rows(outer, f) for w, f in ways.items()}}
    cols = [f"{k}|{p}" for p in jm.PARTS for k in jm.KS]
    print("\n| 무엇 | " + " | ".join(cols).replace("|a", " a").replace("|s", " s").replace("|u", " u").replace("|n", " n") + " |\n|" + "---|" * (1 + len(cols)))
    for name, rs in rows.items():
        print(f"| {name} | " + " | ".join(js.pct([(r["group"], None if r[c] is None else 1 - r[c]) for r in rs]) for c in cols) + " |")
    for name, rs in rows.items():
        print(name, {k: round(100 * js.mean([1 - r["3|all"] for r in rs if r["kind"] == k]), 1) for k in ("task", "package", "method")})


if __name__ == "__main__":
    sys.exit(main())
