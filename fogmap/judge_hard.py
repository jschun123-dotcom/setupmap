"""어려운 비교 묶음(2판) 만들기(이슈 #279, 결정 065): 같은 종류끼리만 섞은 후보 20개.

    python -m fogmap.judge_hard pack --base 자료판 --repos R1 R2 --out incoming/judge-data [--matched [--clean]]   # 새 자료 판(폴더 이름은 해시)

후보 글은 주소를 뗀 이름(서비스가 보내는 것과 같게).
--matched: 학습 짝까지 같은 종류끼리 짝지은 것(matched_rows)으로 바꾼 판. 비교 묶음은 같음. 서비스 학습 코드는 그대로 씀
--clean: 짝짓기 전에 광고 글과 뜻 없는 이름을 거름(judge_grow.keep_name). 비교 묶음은 거르지 않음

만드는 법(만들기 전에 이슈 #279 댓글에 적음)
- 한 문제 = 저장소 하나의 목적 + 같은 종류(과제·방법·패키지) 후보 pool 개. 저장소 하나는 한 문제에만, 같은 목적·같은 논문도 한 번만
- 정답: 그 저장소가 실제로 쓴 것(확정 짝) min_used 개 이상(own_max 개까지)
- 틀린 답: 같은 분야 학습 쪽 저장소가 쓴 같은 종류를, 쓴 저장소 수에 비례해 뽑음(많이 쓰인 것 먼저라는 규칙이 통하지 않게)
  그 저장소가 쓴 것 · 정답과 이름이 겹치는 것 · '조건에 맞는 대안'은 뺌
- 같은 분야·종류 저장소의 common 이상이 쓴 이름은 정답에서도 틀린 답에서도 뺌
"""
import argparse
import json
import random
import re
import sys
from collections import Counter
from functools import lru_cache
from itertools import accumulate
from pathlib import Path

from fogmap import judge_compare as jc
from fogmap import judge_pack as jp

KINDS = ("package", "method", "task")  # 적은 종류부터 저장소를 고름
FINAL = {("package", "space"): 25, ("method", "space"): 12, ("method", "bio"): 12, ("task", "space"): 25, ("task", "bio"): 25}
INNER = {("package", "space"): 12, ("method", "space"): 5, ("method", "bio"): 5, ("task", "space"): 15, ("task", "bio"): 15}
POOL, MIN_USED, OWN_MAX, COMMON = 20, 2, 10, 0.2


@lru_cache(maxsize=None)
def words(name):
    return frozenset(re.findall(r"\w+", name.lower()))


def overlaps(a, b):
    """한쪽이 다른 쪽 낱말을 모두 품음"""
    a, b = words(a), words(b)
    return a <= b or b <= a


class Usage:
    """확정 짝에서 (종류, 분야)마다 누가 무엇을 썼나"""

    def __init__(self, rows, common=COMMON):
        self.used, self.text, self.dom, self.purpose = {}, {}, {}, {}
        for r in rows:
            self.dom[r["repo"]], self.purpose[r["repo"]] = r["domain"], r["purpose"]
            if r["label"] == 1 and r.get("sure", 1) == 1 and r["kind"] in KINDS:
                n = jc.cand_name(r["candidate"])
                self.used.setdefault((r["kind"], r["domain"]), {}).setdefault(r["repo"], set()).add(n)
                self.text.setdefault((r["kind"], n), r["candidate"])
        self.count, self.common = {}, {}
        for key, by in self.used.items():
            c = Counter(n for names in by.values() for n in names)
            self.count[key] = c
            self.common[key] = {n for n, v in c.items() if v / len(by) >= common}


def draw(rng, count, skip, n):
    """count(이름 → 쓴 저장소 수)에 비례해 서로 다른 이름 n 개까지. skip(이름)이 참이면 뺌"""
    left = {k: v for k, v in sorted(count.items()) if not skip(k)}
    out = []
    while left and len(out) < n:
        k = rng.choices(list(left), weights=list(left.values()))[0]
        out.append(k)
        del left[k]
    return out


def draw_quick(rng, names, cum, skip, n):
    """draw 와 같은 확률로 뽑되, 뽑고 나서 뺄 것인지 봄(이름이 많을 때 빠름). 난수를 쓰는 순서가 달라 결과는 draw 와 다름"""
    out, seen = [], set()
    for _ in range(2000 * n):
        if len(out) == n or len(seen) == len(names):
            break
        k = rng.choices(names, cum_weights=cum)[0]
        if k not in seen:
            seen.add(k)
            if not skip(k):
                out.append(k)
    return out


def make_bundle(rows, repo_keyword, quotas, seed=0, pool=POOL):
    """돌려줌: (dev, train, info). train 은 dev 저장소·같은 목적·같은 논문을 빼고 네 라벨을 다시 매긴 짝"""
    rng = random.Random(seed)
    u = Usage(rows)
    picked, seen, short = [], set(), {}
    for kind, dom in sorted(quotas, key=lambda k: (KINDS.index(k[0]), k[1])):
        key = (kind, dom)
        ok = sorted(r for r, names in u.used.get(key, {}).items() if len(names - u.common[key]) >= MIN_USED)
        rng.shuffle(ok)
        n = 0
        for repo in ok:
            p = u.purpose[repo]
            marks = {repo.lower(), p, jp.paper_title(p) or p}
            if n < quotas[key] and not marks & seen:
                seen |= marks
                picked.append((repo, key))
                n += 1
        if n < quotas[key]:
            short["·".join(key)] = quotas[key] - n
    stub = [{"repo": r, "purpose": u.purpose[r]} for r, _ in picked]
    exclude = {"sources": {"devset": {"ids": [r.lower() for r, _ in picked]}}}
    train, dropped, _ = jp.split_leaks(rows, exclude, stub)
    tu = Usage(train)
    index = jc.LabelIndex(rows, repo_keyword)
    dev, few = [], 0
    for repo, key in picked:
        kind, dom = key
        own = u.used[key][repo]
        good = sorted(own - u.common[key])
        good = rng.sample(good, min(OWN_MAX, len(good)))
        bad = draw(rng, tu.count.get(key, {}), lambda n: n in u.common[key] or n in own or any(overlaps(n, o) for o in own)  # noqa: B023
                   or index.label(repo, u.text[kind, n], 0, 1) == "fit_alt", pool - len(good))  # noqa: B023
        if len(good) + len(bad) != pool:
            few += 1
            continue
        c = [(u.text[kind, n], "used") for n in good] + [(u.text[kind, n], index.label(repo, u.text[kind, n], 0, 1)) for n in bad]
        rng.shuffle(c)
        dev.append({"repo": repo, "domain": dom, "purpose": u.purpose[repo],
                    "candidates": [{"id": f"c{i}", "text": t, "kind": kind, "label4": lab} for i, (t, lab) in enumerate(c, 1)]})
    if any(jc.LABELS4.index(c["label4"]) == 1 for e in dev for c in e["candidates"]):
        raise jc.CompareError("'조건에 맞는 대안'이 틀린 답으로 들어감")
    train = jc.add_labels4(train, jc.LabelIndex(train, repo_keyword))
    info = {"questions": len(dev), "short": short, "not_filled": few, "dropped_pairs": dropped,
            "by": dict(Counter(f"{e['candidates'][0]['kind']}·{e['domain']}" for e in dev)),
            "used": sum(len(jc.good_ids(e)) for e in dev), "train_pairs": len(train), "train_repos": len({r["repo"] for r in train})}
    return dev, train, info


def matched_rows(train, repo_keyword, seed=0, ratio=3, quick=False):
    """같은 종류끼리 짝지은 학습 줄: 저장소가 쓴 것마다, 같은 분야·같은 종류에서 쓴 수에 비례해 뽑은 안 쓴 것 ratio 개.
    논문·키워드는 쓰지 않음. 비교 묶음의 틀린 답을 뽑는 법과 같음"""
    rng, u, index = random.Random(seed), Usage(train), jc.LabelIndex(train, repo_keyword)
    out = []
    for key in sorted(u.used):
        kind = key[0]
        names = sorted(u.count[key])
        cum = list(accumulate(u.count[key][n] for n in names))
        for repo, own in sorted(u.used[key].items()):
            good = sorted(own - u.common[key])
            if not good:
                continue

            def skip(n):
                return (n in u.common[key] or n in own or any(overlaps(n, o) for o in own)  # noqa: B023
                        or index.label(repo, u.text[kind, n], 0, 1) in ("used", "fit_alt"))  # noqa: B023  used: 다른 종류로 쓴 같은 이름
            bad = draw_quick(rng, names, cum, skip, ratio * len(good)) if quick else draw(rng, u.count[key], skip, ratio * len(good))
            out += [{"group": "public:" + repo, "purpose": u.purpose[repo], "candidate": u.text[kind, n], "label": y, "kind": kind}
                    for names, y in ((good, 1), (bad, 0)) for n in names]
    return out


def strip_urls(rows, dev):
    """학습 줄과 비교 묶음의 후보 글에서 주소를 뗌: 서비스가 보내는 것은 이름뿐(#279). 겹침 검사가 주소를 보므로 검사한 뒤에 부름"""
    return ([dict(r, candidate=jc.bare_name(r["candidate"])) for r in rows],
            [dict(e, candidates=[dict(c, text=jc.bare_name(c["text"])) for c in e["candidates"]]) for e in dev])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_hard", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["pack"])
    ap.add_argument("--base", required=True, help="바탕 자료 판 폴더(학습 짝과 제외 목록을 가져옴)")
    ap.add_argument("--repos", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--matched", action="store_true", help="학습 짝을 같은 종류끼리 짝지은 것으로")
    ap.add_argument("--clean", action="store_true", help="학습 짝에서 광고 글과 뜻 없는 이름을 거름")
    a = ap.parse_args(argv)
    out = jp.check_out(a.out)
    man, rows, _, exclude = jp.load_pack(a.base)
    kw = jc.repo_keywords(a.repos)
    dev, train, info = make_bundle(rows, kw, FINAL, seed=a.seed)
    rows = train  # 겹침은 주소가 붙은 글에서 이미 뺌
    if a.clean:
        from fogmap.judge_grow import keep_name
        rows = train = [r for r in train if keep_name(jc.bare_name(r["candidate"]))]
    if a.matched:
        dom = {r["repo"]: r["domain"] for r in train}
        rows = [{"repo": x["group"][len("public:"):], "group": x["group"][len("public:"):], "domain": dom[x["group"][len("public:"):]],
                 "purpose": x["purpose"], "candidate": x["candidate"], "label": x["label"], "kind": x["kind"], "sure": 1, "src": "matched"}
                for x in matched_rows(train, kw, a.seed, quick=a.clean)]
    rows, dev = strip_urls(rows, dev)
    sources = {s: e for s, e in exclude["sources"].items() if s != "devset"}
    files, new = jp.build(rows, kw, dev, sources, {"base": man["data_hash"], "seed": a.seed, "matched": a.matched, "bare_names": True, **({"clean": True} if a.clean else {})})
    d, made = jp.write_pack(files, new, out)
    print("만듦" if made else "이미 있고 같음", d.name, new["files"]["devset.jsonl"]["sha256"])
    print(json.dumps(info, ensure_ascii=False))
    print("검사:", jp.check(d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
