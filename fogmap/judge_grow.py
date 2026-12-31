"""판정 모델 학습 자료 늘리기(이슈 #279, 결정 032·035): 보관본 표를 통째로 훑어 정한 낱말·분야의 논문과 과제·방법 이름을 모음.

    python -m fogmap.judge_grow tables --out W/papers.jsonl                    # 논문 표·링크 표에서 필요한 칸만 읽음(로그인 없음)
    python -m fogmap.judge_grow rows --papers W/papers.jsonl --deps D1 D2 --repos R1 R2 --exclude exclude_ids.json --out W/grown.jsonl

- 앞서는 낱말마다 줄 수 상한이 있어 고른 저장소의 약 3분의 1만 논문 표와 이어졌음. 여기서는 표 전체에서 이음
- 읽는 칸: 주소·제목·과제·방법(논문 표), 저장소 주소(링크 표). 초록은 받지 않음
- 논문 하나가 학습 묶음 하나. 코드가 공개된 논문(linked)과 아닌 논문을 나눠 표시함. 의존성은 이미 읽어 둔 파일(deps)에서만
- 이름 거르기(keep_name): 광고 글, 물음표·긴 글, 무엇인지 알 수 없는 흔한 말(NOISE). 학습 쪽에만 씀
- 뺄 저장소·논문은 제외 목록(exclude_ids.json)의 모든 출처. 비교 묶음과 겹치는 것은 묶음을 만들 때마다 judge_pack.split_leaks 로 또 뺌
- 자료는 커밋하지 않는 폴더에만. 화면에는 건수만
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from fogmap import judge_compare as jc
from fogmap import judge_pack as jp
from fogmap import public_extras as px
from fogmap import public_pairs as pp

TABLES = "https://huggingface.co/api/datasets/{}/parquet/default/train"
# 이름만으로는 무엇인지 알 수 없는 말. 보관본에서 언어 모델 시험 이름이나 자동 표시로 섞여 들어온 것
NOISE = frozenset("""2k 4k 8k all american arc articles attribute aware base blocking cola descriptive diagnostic diversity fail focus form
hoc informativeness ingenuity library management marketing model navigate object position prediction relation retrieval sensitivity sentence
set specificity speed survey tag test travel triplet tum valid all-in-one art avg benchmark blog business classic code data de-en
decision design deep english ethics fact friction general human law link local math misconceptions news novel open play policy
prescriptive quality reading rolling self social sound space spoken text the time tool unity video vision word world""".split())


def keep_name(name):
    """학습에 쓸 만한 이름인가"""
    n = " ".join(name.split())
    return bool(3 <= len(n) <= 60 and re.search(r"[A-Za-z]{2}", n) and not px.SPAM_RE.search(n) and not re.search(r"[?®$→⟷]|\|\||\[\[", n)
                and n.lower() not in NOISE)


def topic(title):
    """제목 → (낱말, 분야, 우리 말 뜻). 앞에 적힌 낱말이 먼저. 정한 분야가 아니면 None"""
    for kw, _, gloss, domain in pp.KEYWORDS:
        if domain in ("space", "bio") and pp.title_ok(kw, title):
            return kw, domain, gloss
    return None


def paper_rows(papers, deps, repos_of, blocked):
    """논문 줄 + 읽어 둔 의존성 → 양성 짝(judge_pack 의 짝 꼴). 음성은 judge_hard.matched_rows 가 뽑음"""
    dmap = {d["repo"]: d for d in deps}
    out, seen, n = [], set(), Counter()
    for p in papers:
        title = " ".join((p["title"] or "").split())
        t, key = topic(title), jp.paper_title(f"논문 「{title}」")
        if not t or not key or key in seen:
            continue
        repos = sorted({r for r in repos_of.get(p["paper_url"], ())} | set(p.get("repos") or ()))
        if blocked(p, repos):
            n["뺀 논문"] += 1
            continue
        seen.add(key)
        kw, domain, gloss = t
        purpose = px.three_line_purpose({"domain": domain, "title": title, "purpose": pp.make_purpose(title, gloss)})
        cands = []
        for r in repos:
            cands += [c for c in px.candidates_for(r, dmap.get(r), None, None)]
        cands += px.candidates_for("", None, {"tasks": p["tasks"], "methods": px.clean_methods(p["methods"])}, None)
        got = {}
        for c in cands:
            name = jc.bare_name(c["candidate"])
            if keep_name(name):
                got.setdefault((c["kind"], name.lower()), c)
            else:
                n["거른 이름"] += 1
        if got:
            # 저장소가 있으면 그 이름을 묶음 이름으로(비교 묶음의 저장소와 겹치는지 볼 수 있게)
            repo = repos[0] if repos else "paper/" + str(p["paper_url"]).rstrip("/").rsplit("/", 1)[-1].lower()
            out += [{"repo": repo, "group": repo, "domain": domain, "purpose": purpose, "keyword": kw, "linked": bool(repos),
                     "repos": repos, "label": 1, "label4": "used", **c} for c in got.values()]
            n["논문" + ("(코드 있음)" if repos else "(코드 없음)")] += 1
    return out, n


def read_tables(out):
    """두 표에서 필요한 칸만. 제목이 정한 분야인 논문만 남김"""
    import fsspec
    import pyarrow.parquet as pq
    import requests

    def table(name, cols):
        for url in requests.get(TABLES.format(name), headers={"User-Agent": pp.UA}, timeout=60).json():
            with fsspec.open(url, "rb", block_size=1 << 22) as f:
                pf = pq.ParquetFile(f)
                for i in range(pf.num_row_groups):
                    yield from pf.read_row_group(i, columns=cols).to_pylist()
    links = {}
    for r in table(pp.HF_DATASET, ["paper_url", "repo_url"]):
        k = pp.repo_key(r["repo_url"])
        if k:
            links.setdefault(r["paper_url"], set()).add(k)
    n = 0
    with open(out, "w", encoding="utf-8") as f:
        for r in table(px.HF_ABSTRACTS, ["paper_url", "title", "arxiv_id", "tasks", "methods"]):
            n += 1
            if topic(r["title"] or ""):
                ms = [{"name": m.get("name"), "main_collection": {"name": (m.get("main_collection") or {}).get("name")}}
                      for m in r["methods"] or [] if isinstance(m, dict)]
                f.write(json.dumps({**r, "tasks": list(r["tasks"] or []), "methods": ms, "repos": sorted(links.get(r["paper_url"], ()))},
                                   ensure_ascii=False) + "\n")
    print("논문 표", n, "저장소가 이어진 논문", len(links))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_grow", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["tables", "rows"])
    ap.add_argument("--papers")
    ap.add_argument("--deps", nargs="+", default=[])
    ap.add_argument("--repos", nargs="+", default=[])
    ap.add_argument("--exclude")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "tables":
        read_tables(a.out)
        return 0
    papers = jc._read_jsonl(a.papers)
    repos_of = {}
    for path in a.repos:  # 앞서 고른 저장소와 논문의 이음도 씀
        for r in jc._read_jsonl(path):
            if r.get("paper_url"):
                repos_of.setdefault(r["paper_url"], set()).add(r["repo"].lower())
    ids = {i for e in json.loads(Path(a.exclude).read_text(encoding="utf-8"))["sources"].values() for i in e["ids"]}
    block = jp.block_of(ids)

    def blocked(p, repos):
        urls = [f"https://github.com/{r}" for r in repos] + [p["paper_url"] or ""]
        if p.get("arxiv_id"):
            urls += [f"https://arxiv.org/{k}/{p['arxiv_id']}" for k in ("abs", "pdf")]
        return any(pp.is_blocked(u, block) for u in urls)
    rows, n = paper_rows(papers, [d for f in a.deps for d in jc._read_jsonl(f)], repos_of, blocked)
    with open(a.out, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    print(dict(n), "정답 줄", len(rows), dict(Counter((r["kind"], r["domain"], r["linked"]) for r in rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
