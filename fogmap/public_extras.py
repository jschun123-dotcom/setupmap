"""공개 짝에 의존성 밖 '쓴 것' 붙이기와 짝 만들기 2판(이슈 #159, PR #165 세 길, 결정 032·035·041).
모은 자료는 incoming/ 아래에만 둠(커밋 안 함). 원문(초록·README·코드)은 저장하지 않고 이름·주소·ID만.

    python -X utf8 -m fogmap.public_extras arxiv  <고른 저장소 파일> --out incoming/.../repos_arxiv.jsonl
    python -X utf8 -m fogmap.public_extras archive <고른 저장소 파일들> --out incoming/.../archive.jsonl [--rows 600]
    python -X utf8 -m fogmap.public_extras refs   <고른 저장소 파일들> --out incoming/.../refs.jsonl [--keep 300]
    python -X utf8 -m fogmap.public_extras pairs  --repos <파일들> --deps <파일들> [--archive F] [--refs F] \
        [--style three] --out incoming/.../pairs_v2.jsonl

arxiv: arXiv 번호가 없는 고른 줄(#141 때 고른 300곳)에 링크 표의 paper_arxiv_id 를 붙임. 고를 때와 같은 낱말로 링크 표를 다시 받아
  (저장소, 논문 주소)가 같은 줄에서 찾음

archive(① 보관본 논문 표): papers-with-abstracts 를 고른 줄의 낱말로 제목 필터해 받고, 논문 주소가 같은 줄의 과제(tasks)·방법(methods)
  이름만 붙임. 방법은 부품 묶음(COMPONENT_COLLECTIONS: 합성곱·활성 함수 등)과 광고 이름(SPAM_RE)을 거름. 이어지는 비율이 낮음(실측은 이슈 댓글)

refs(③ OpenAlex): arXiv 번호로 단건 조회(무료) → 참고문헌 ID·키워드, 참고문헌 제목은 목록 조회(50개씩, 1회 1크레딧). 인증 없음.
  남은 크레딧(응답 머리 X-RateLimit-Remaining)이 --keep 아래면 멈춤(같은 IP의 다른 일 몫을 남김). 이어 하기: 이미 적힌 저장소는 건너뜀

pairs(2판 짝): 후보에 종류(kind)·출처(src)·확정 여부(sure)를 붙임
- package: 의존성 파일 이름(sure 1), 의존성 파일이 없을 때 연구 실행 코드의 import 이름(sure 1, 용도 run 만)
  후보 글 = 이름 + 등록처 주소 꼴(파이썬 파일 → pypi.org/project/이름, package.json → npmjs.com/package/이름).
  주소는 이름으로 만든 꼴이고 읽은 것이 아님. 우리 라벨 후보(이름 + 주소)와 글 꼴을 맞추려고
- task·method: 보관본 논문 표(사람이 넣은 칸, sure 1). 후보 글 = 이름 + paperswithcode.com/task|method/이름꼴
- paper: OpenAlex 참고문헌(인용 관계일 뿐이라 sure 0, [추론] 짝). keyword: OpenAlex 키워드(무엇에 관한 글인가, sure 0)
- 음성: 같은 종류의 다른 저장소 후보 가운데 이 저장소에 없는 것을 양성 수만큼(--seed 고정). 종류만 보고 맞히지 못하게
- 목적 말투(--style): title = 1판 그대로(우리 말 낱말 + 논문 제목), three = 결정 041 받는 방식의 세 줄
  (어떤 상황인가 / 무엇을 하고 싶은가 / 어떻게 되면 좋은가). 과제 이름은 후보이므로 목적에 넣지 않음
"""

import argparse
import json
import random
import re
import sys
import time
import urllib.parse
from pathlib import Path

from fogmap import public_pairs as pp

HF_ABSTRACTS = "pwc-archive/papers-with-abstracts"
OA_WORK = "https://api.openalex.org/works/doi:10.48550/arXiv.{arxiv}?select=id,referenced_works,keywords"
OA_LIST = "https://api.openalex.org/works?filter=openalex_id:{ids}&select=id,display_name,doi&per_page=50"

COMPONENT_COLLECTIONS = {
    "convolutions", "regularization", "activation functions", "feedforward networks", "pooling operations", "normalization",
    "skip connections", "output functions", "position embeddings", "attention modules", "attention mechanisms",
    "subword segmentation", "stochastic optimization", "learning rate schedules", "initialization", "loss functions",
    "skip connection blocks", "image model blocks", "word embeddings", "attention patterns", "parameter norm penalties",
    "image data augmentation", "optimization", "miscellaneous components",
}
SPAM_RE = re.compile(r"\d{3}\D{0,3}\d{3}\D{0,3}\d{4}|customer|service number|helpline|wallet|support number|toll.?free", re.I)
DOMAIN_KO = {"space": "우주", "bio": "생명과학·유전자", "webviz": "웹 시각화"}
PY_FILES = ("requirements", "pyproject.toml", "setup.py", "setup.cfg", "environment.y")
KINDS = ("package", "task", "method", "paper", "keyword")


class ExtrasError(Exception):
    pass


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


# ---------- arXiv 번호 ----------

def fill_arxiv(repos, rows_by_kw):
    """arxiv_id 가 없는 줄에 링크 표 줄((저장소, 논문 주소)가 같음)의 paper_arxiv_id 를 붙임. 돌려줌: (새 줄들, 붙인 수)"""
    index = {}
    for rows in rows_by_kw.values():
        for r in rows:
            k = pp.repo_key(r.get("repo_url"))
            if k and r.get("paper_arxiv_id"):
                index.setdefault((k, r.get("paper_url")), r["paper_arxiv_id"])
    out, n = [], 0
    for r in repos:
        r = dict(r)
        if not r.get("arxiv_id"):
            a = index.get((r["repo"], r.get("paper_url")))
            r["arxiv_id"] = a
            n += bool(a)
        out.append(r)
    return out, n


# ---------- ① 보관본 논문 표 ----------

def clean_methods(methods):
    """방법 칸 → 이름 목록. 부품 묶음·광고 이름·빈 이름 뺌, 겹침 없음"""
    out = []
    for m in methods or []:
        if not isinstance(m, dict):
            continue
        name = (m.get("name") or "").strip()
        coll = ((m.get("main_collection") or {}).get("name") or "").strip().lower()
        if not name or len(name) < 3 or coll in COMPONENT_COLLECTIONS or SPAM_RE.search(name):
            continue
        if name not in out:
            out.append(name)
    return out


def join_archive(repos, paper_rows):
    """고른 줄과 논문 표 줄을 논문 주소로 이음. 돌려줌: [{repo, tasks, methods}] (과제·방법이 하나라도 있는 저장소만)"""
    by_url = {}
    for p in paper_rows:
        if p.get("paper_url"):
            by_url.setdefault(p["paper_url"], p)
    out, seen = [], set()
    for r in repos:
        if r["repo"] in seen:
            continue
        seen.add(r["repo"])
        p = by_url.get(r.get("paper_url"))
        if not p:
            continue
        tasks = []
        for t in p.get("tasks") or []:
            t = t.strip() if isinstance(t, str) else ""
            if t and not SPAM_RE.search(t) and t not in tasks:
                tasks.append(t)
        methods = clean_methods(p.get("methods"))
        if tasks or methods:
            out.append({"repo": r["repo"], "tasks": tasks, "methods": methods})
    return out


def archive_stats(repos, paper_rows, joined_rows):
    """보관본 붙이기 집계. 이어진 저장소는 고유 저장소 수로 셈(같은 논문에 저장소가 여럿이어도 각각, PR #195 검토 1 지적 5)"""
    urls = {p.get("paper_url") for p in paper_rows if p.get("paper_url")}
    uniq = {r["repo"]: r for r in repos}
    linked = {k for k, r in uniq.items() if r.get("paper_url") in urls}
    return {"repos": len(uniq), "paper_rows": len(paper_rows), "linked_repos": len(linked),
            "linked_papers": len({uniq[k].get("paper_url") for k in linked}),
            "repos_with_tasks_or_methods": len({x["repo"] for x in joined_rows}),
            "tasks": sum(len(x["tasks"]) for x in joined_rows), "methods": sum(len(x["methods"]) for x in joined_rows)}


def abstracts_rows(keyword, limit, get_json):
    """논문 표를 제목 낱말로 받음(초록은 버리고 주소·과제·방법만 남김)"""
    where = f"\"title\" ILIKE '%{keyword}%'"
    rows, off = [], 0
    while off < limit:
        q = urllib.parse.urlencode({"dataset": HF_ABSTRACTS, "config": "default", "split": "train", "where": where,
                                    "offset": off, "length": min(100, limit - off)})
        j = get_json(f"{pp.HF_FILTER}?{q}")
        if j.get("error"):
            raise ExtrasError(f"논문 표 필터 실패({keyword}): {j['error']}")
        got = [x["row"] for x in j.get("rows", [])]
        rows.extend({"paper_url": g.get("paper_url"), "tasks": g.get("tasks"),
                     "methods": [{"name": m.get("name"), "main_collection": {"name": (m.get("main_collection") or {}).get("name")}}
                                 for m in (g.get("methods") or []) if isinstance(m, dict)]} for g in got)
        if len(got) < min(100, limit - off):
            break
        off += len(got)
    return rows


# ---------- ③ OpenAlex ----------

class Budget(Exception):
    pass


def oa_lookup(arxiv, get, keep, max_refs=100):
    """arXiv 번호 하나 → {work, keywords, refs:[{id, title, doi}]}. get(url) → (코드, 본문, 머리 dict).
    찾지 못하면(404) None. 남은 크레딧이 keep 아래면 Budget"""
    code, body, head = get(OA_WORK.format(arxiv=urllib.parse.quote(arxiv)))
    _check_budget(code, head, keep)
    if code == 404:
        return None
    if code != 200:
        raise ExtrasError(f"OpenAlex 단건 조회 실패({code})")
    w = json.loads(body)
    ids = [x.rsplit("/", 1)[-1] for x in (w.get("referenced_works") or [])][:max_refs]
    kws = [k.get("display_name") for k in (w.get("keywords") or []) if isinstance(k, dict) and k.get("display_name")]
    refs = []
    for i in range(0, len(ids), 50):
        code, body, head = get(OA_LIST.format(ids="|".join(ids[i:i + 50])))
        _check_budget(code, head, keep)
        if code != 200:
            raise ExtrasError(f"OpenAlex 목록 조회 실패({code})")
        for x in json.loads(body).get("results", []):
            if x.get("display_name"):
                refs.append({"id": x["id"].rsplit("/", 1)[-1], "title": x["display_name"], "doi": x.get("doi")})
    return {"work": (w.get("id") or "").rsplit("/", 1)[-1], "keywords": kws, "refs": refs}


def _check_budget(code, head, keep):
    if code == 429:
        raise Budget("OpenAlex 429")
    rem = (head or {}).get("x-ratelimit-remaining")
    if rem is not None and str(rem).lstrip("-").isdigit() and int(rem) < keep:
        raise Budget(f"남은 크레딧 {rem} < {keep}")


# ---------- 짝 2판 ----------

def three_line_purpose(repo_row):
    """결정 041 세 줄 꼴. 과제 이름은 넣지 않음(후보라서)"""
    dom = DOMAIN_KO.get(repo_row.get("domain") or "space", "우주")
    base = repo_row.get("purpose") or ""
    words = base.split(" 관련 연구 코드를 만들고 싶다.")[0].strip() if " 관련 연구" in base else ""
    title = (repo_row.get("title") or "").strip()
    return (f"어떤 상황인가: {dom} 분야에서 {words or dom} 연구를 하고 있다.\n"
            f"무엇을 하고 싶은가: {words or dom} 연구 코드를 만들어 돌리고 싶다.\n"
            f"어떻게 되면 좋은가: 논문 「{title}」의 결과를 내 컴퓨터에서 다시 낼 수 있으면 좋겠다.")


def _package_text(name, files):
    if files and all(f == "package.json" for f in files):
        return f"{name} https://www.npmjs.com/package/{name}"
    if files and any(f.startswith(PY_FILES) for f in files):
        return f"{name} https://pypi.org/project/{name}"
    return name


def candidates_for(repo, dep_row, archive_row, refs_row):
    """저장소 하나의 양성 후보: [{candidate, kind, src, sure}] (같은 글은 하나만)"""
    out, seen = [], set()

    def add(text, kind, src, sure):
        key = text.lower()
        if key not in seen:
            seen.add(key)
            out.append({"candidate": text, "kind": kind, "src": src, "sure": sure})

    if dep_row:
        if dep_row.get("status") == "ok":
            for n in dep_row.get("deps", []):
                if n not in pp.COMMON:
                    add(_package_text(n, dep_row.get("files")), "package", "dep-file", 1)
        for imp in dep_row.get("imports", []) or []:
            if imp.get("use") == "run":
                py = imp["file"].lower().endswith((".py", ".ipynb"))
                for n in imp.get("names", []):
                    if n not in pp.COMMON:
                        add(f"{n} https://pypi.org/project/{n}" if py else n, "package", "import", 1)
    if archive_row:
        for t in archive_row.get("tasks", []):
            add(f"{t} https://paperswithcode.com/task/{slug(t)}", "task", "archive", 1)
        for m in archive_row.get("methods", []):
            add(f"{m} https://paperswithcode.com/method/{slug(m)}", "method", "archive", 1)
    if refs_row:
        for r in refs_row.get("refs", []):
            doi = r.get("doi") or f"https://openalex.org/{r['id']}"
            add(f"{r['title']} {doi}", "paper", "openalex-ref", 0)
        for k in refs_row.get("keywords", []):
            add(k, "keyword", "openalex-keyword", 0)
    return out


def make_pairs_v2(repos, deps, archive=(), refs=(), seed=0, style="three", max_refs=None):
    """max_refs: 저장소마다 참고문헌 후보를 이만큼만(seed 로 뽑음). 참고문헌 짝이 짝 대부분을 차지해 메모리가 모자랄 때"""
    if style not in ("title", "three"):
        raise ExtrasError("--style 는 title 또는 three")
    if max_refs is not None and max_refs < 0:
        raise ExtrasError("--max-refs 는 0 이상")
    # 고르기 규칙이 뒤에 엄격해졌을 때(우주 맥락) 앞서 고른 줄도 같은 규칙으로 거름. 낱말·제목이 없는 줄은 그대로 둠
    rows = {r["repo"]: r for r in repos
            if not (r.get("keyword") in pp.NEEDS_CONTEXT and not pp.title_ok(r["keyword"], r.get("title")))}
    dmap = {d["repo"]: d for d in deps}
    amap = {a["repo"]: a for a in archive}
    pick = random.Random(seed + 1)
    full = {r["repo"]: r for r in refs}
    rmap = {}
    for r in refs:
        r = dict(r)
        if max_refs is not None and len(r.get("refs", [])) > max_refs:
            r["refs"] = sorted(pick.sample(r["refs"], max_refs), key=lambda x: x["id"])
        rmap[r["repo"]] = r
    have = {}
    for repo in sorted(rows):
        c = candidates_for(repo, dmap.get(repo), amap.get(repo), rmap.get(repo))
        if c:
            have[repo] = c
    pools = {k: sorted({c["candidate"] for cs in have.values() for c in cs if c["kind"] == k}) for k in KINDS}
    rng = random.Random(seed)
    out = []
    for repo, cs in have.items():
        r = rows[repo]
        purpose = three_line_purpose(r) if style == "three" else r["purpose"]
        base = {"repo": repo, "group": repo, "domain": r.get("domain", "space"), "purpose": purpose}
        # 음성 제외는 줄이기 전 참고문헌 전체로(줄여서 버린 실제 참고문헌이 '안 씀'으로 뽑히지 않게, PR #195 검토 1)
        mine = {c["candidate"].lower() for c in candidates_for(repo, dmap.get(repo), amap.get(repo), full.get(repo))}
        for c in cs:
            out.append({**base, **c, "label": 1})
        for k in KINDS:
            n = sum(1 for c in cs if c["kind"] == k)
            others = [x for x in pools[k] if x.lower() not in mine]
            src = {"package": "dep-file", "task": "archive", "method": "archive", "paper": "openalex-ref",
                   "keyword": "openalex-keyword"}[k]
            sure = 0 if k in ("paper", "keyword") else 1
            for x in rng.sample(others, min(n, len(others))):
                out.append({**base, "candidate": x, "kind": k, "src": src, "sure": sure, "label": 0})
    return out


# ---------- 평가 과제 저장소 빼기 (결정 045) ----------

URL_RE = re.compile(r"https?://\S+")


def exclude_pairs(pairs, block):
    """평가 과제 저장소 목록(pp.load_block 꼴)에 든 저장소의 짝과, 후보 글 속 주소가 목록에 든 짝을 뺌.
    돌려줌: (남은 짝, 뺀 짝 수, 뺀 저장소 수). 주소는 돌려주지 않음(문서·로그에 옮기지 않으려고)"""
    keep, n, repos = [], 0, set()
    for p in pairs:
        repo = (p.get("repo") or p.get("group") or "").removeprefix("public:")
        hit = bool(repo) and pp.is_blocked(f"https://github.com/{repo}", block)
        hit = hit or any(pp.is_blocked(u.rstrip(").,;"), block) for u in URL_RE.findall(p.get("candidate") or ""))
        if hit:
            n += 1
            if repo and pp.is_blocked(f"https://github.com/{repo}", block):
                repos.add(repo.lower())
        else:
            keep.append(p)
    return keep, n, len(repos)


# ---------- 실행 ----------

def _oa_get(url, timeout=60):
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": pp.UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace"), {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        return e.code, "", {k.lower(): v for k, v in (e.headers or {}).items()}
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, "", {}


def _read_many(paths):
    out = []
    for p in paths:
        out += pp.read_jsonl(p)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.public_extras", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("arxiv", help="arXiv 번호가 없는 고른 줄에 번호 붙이기")
    s.add_argument("repos")
    s.add_argument("--rows", type=int, default=300)
    s.add_argument("--out", required=True)
    s = sub.add_parser("archive", help="보관본 논문 표의 과제·방법 붙이기")
    s.add_argument("repos", nargs="+")
    s.add_argument("--rows", type=int, default=600)
    s.add_argument("--out", required=True)
    s = sub.add_parser("refs", help="OpenAlex 참고문헌·키워드 붙이기(이어 하기)")
    s.add_argument("repos", nargs="+")
    s.add_argument("--keep", type=int, default=300, help="남은 크레딧이 이 아래면 멈춤")
    s.add_argument("--gap", type=float, default=1.0, help="요청 사이 쉬는 초")
    s.add_argument("--out", required=True)
    s = sub.add_parser("pairs", help="짝 2판 만들기")
    s.add_argument("--repos", nargs="+", required=True)
    s.add_argument("--deps", nargs="+", required=True)
    s.add_argument("--archive")
    s.add_argument("--refs")
    s.add_argument("--style", default="three")
    s.add_argument("--max-refs", type=int, help="저장소마다 참고문헌 후보 수 상한(seed 로 뽑음)")
    s.add_argument("--exclude-repos", help="평가 과제 저장소 목록 파일(한 줄에 주소 하나). 그 저장소 짝과 후보에 그 주소가 든 짝을 뺌")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        a.out = str(pp.check_out(a.out))
        if a.cmd == "arxiv":
            repos = pp.read_jsonl(a.repos)
            kws = {r.get("keyword") for r in repos if not r.get("arxiv_id")}
            rows = {}
            for kw in sorted(k for k in kws if k):
                rows[kw] = pp.hf_rows(kw, a.rows, pp._get_json)
                time.sleep(1)
            out, n = fill_arxiv(repos, rows)
            pp.write_jsonl(a.out, out)
            print(f"arXiv 번호 붙임 {n} / 없던 줄 {sum(1 for r in repos if not r.get('arxiv_id'))} → {a.out}")
        elif a.cmd == "archive":
            repos = _read_many(a.repos)
            papers = []
            for kw in sorted({r.get("keyword") for r in repos if r.get("keyword")}):
                papers += abstracts_rows(kw, a.rows, pp._get_json)
                time.sleep(1)
            out = join_archive(repos, papers)
            pp.write_jsonl(a.out, out)
            st = archive_stats(repos, papers, out)
            stats_path = a.out + ".stats.json"
            Path(stats_path).write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
            print(f"고른 저장소 {st['repos']} / 논문 표와 이어진 저장소 {st['linked_repos']}(논문 {st['linked_papers']}) / "
                  f"과제·방법이 있는 저장소 {st['repos_with_tasks_or_methods']} (과제 {st['tasks']}, 방법 {st['methods']}) "
                  f"→ {a.out}, 집계 {stats_path}")
        elif a.cmd == "refs":
            repos = [r for r in _read_many(a.repos) if r.get("arxiv_id")]
            done = {d["repo"] for d in pp.read_jsonl(a.out)} if Path(a.out).exists() else set()
            todo = [r for r in repos if r["repo"] not in done]
            print(f"조회할 저장소 {len(todo)}(이미 {len(done)}, arXiv 번호 있는 저장소 {len(repos)})", flush=True)

            def get(url):
                time.sleep(a.gap)
                return _oa_get(url)
            for i, r in enumerate(todo, 1):
                try:
                    res = oa_lookup(r["arxiv_id"], get, a.keep)
                except Budget as e:
                    print(f"멈춤({e}). 내일 같은 명령으로 이어 하기", flush=True)
                    return 3
                row = {"repo": r["repo"], **(res or {"work": None, "keywords": [], "refs": []})}
                pp.write_jsonl(a.out, [row], mode="a")
                print(f"{i}/{len(todo)} 참고문헌 {len(row['refs'])} 키워드 {len(row['keywords'])}", flush=True)
        else:
            pairs = make_pairs_v2(_read_many(a.repos), _read_many(a.deps),
                                  pp.read_jsonl(a.archive) if a.archive else [], pp.read_jsonl(a.refs) if a.refs else [],
                                  a.seed, a.style, a.max_refs)
            note = ""
            if a.exclude_repos:
                pairs, n_pairs, n_repos = exclude_pairs(pairs, pp.load_block(a.exclude_repos))
                note = f"평가 과제 목록으로 뺀 짝 {n_pairs}(저장소 {n_repos}), "
            pp.write_jsonl(a.out, pairs)
            print(note, end="")
            by = {}
            for p in pairs:
                by.setdefault(p["kind"], [0, 0])[0 if p["label"] else 1] += 1
            print(f"짝 {len(pairs)}, 저장소 {len({p['repo'] for p in pairs})}, 종류별(양성/음성) " +
                  ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in sorted(by.items())) + f" → {a.out}")
    except (ExtrasError, pp.PairsError) as e:
        print(f"멈춤: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
