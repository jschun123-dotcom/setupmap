"""판정 모델·LLM·둘 함께·국산 모델 견주기와 학습 자료 네 라벨 (#216, 결정 047).

같은 다듬기 묶음(공개 짝 2판에서 떼어 둔 저장소)의 같은 후보를 여러 방식이 읽을 순서로 매기고,
상위 k 안에서 '실제로 씀' 후보를 놓친 비율과 들인 비용(시간·토큰·돈)을 견준다.
평가 과제가 정해지기 전(결정 045)이라 정답 목록·eval/labels 는 쓰지 않는다.

  python -m fogmap.judge_compare run --pairs P --repos R1 R2 --dir D [--exclude-repos F] [--kor-scores S]
"""
import argparse
import json
import random
import re
import subprocess
import sys
import time
from pathlib import Path

LABELS4 = ("used", "fit_alt", "unfit", "unknown")
LABEL_KO = {"used": "실제로 씀", "fit_alt": "조건에 맞는 대안", "unfit": "조건에 안 맞음", "unknown": "모름"}
URL_RE = re.compile(r"https?://\S+")
METHOD_KO = {"random": "무작위 순서(참고)", "judge": "판정 모델 2판", "judge4": "판정 모델, 네 라벨로 학습",
             "llm": "LLM 판정", "combo_judge": "둘 함께(판정 모델 2판 → LLM)",
             "combo_judge4": "둘 함께(네 라벨 판정 모델 → LLM)", "kor": "국산 공개 작은 모델"}


class CompareError(Exception):
    pass


def _read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _write_jsonl(path, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def bare_name(text):
    """주소를 뗀 이름(대소문자 그대로). service/judge/app/model.py 의 같은 이름 함수와 같은 값(시험이 견줌)"""
    return " ".join(URL_RE.sub(" ", text).split()) or text


def cand_name(text):
    """후보 글에서 주소를 떼고 소문자로: 같은 후보를 세는 열쇠"""
    return " ".join(URL_RE.sub(" ", text or "").lower().split())


# ---------- 학습 자료 네 라벨 ----------

class LabelIndex:
    """짝 전체에서 '누가 실제로 썼나'를 모아 두고 네 라벨을 매김. 규칙([추론], 이슈 #216 반문 7):
    - used(실제로 씀): 그 저장소의 sure=1 양성(의존성·import·보관본 과제·방법)
    - unfit(조건에 안 맞음): 안 쓴 후보인데, 쓰인 곳이 다른 분야 저장소뿐
    - fit_alt(조건에 맞는 대안): 안 쓴 후보인데, 같은 찾기 낱말(주제) 다른 저장소 min_alt 곳 이상이 실제로 씀. 흔한 이름은 뺌
    - unknown(모름): 나머지(추론 짝인 참고문헌·키워드 양성 포함)"""

    def __init__(self, rows, repo_keyword, frequent_frac=0.03, min_alt=2):
        self.kw = {k.lower(): v for k, v in repo_keyword.items()}
        self.frequent_frac, self.min_alt = frequent_frac, min_alt
        self.used_by, self.dom = {}, {}
        repos = set()
        for r in rows:
            repo = r["repo"].lower()
            repos.add(repo)
            if r.get("domain"):
                self.dom[repo] = r["domain"]
            if r["label"] == 1 and r.get("sure", 1) == 1:
                self.used_by.setdefault(cand_name(r["candidate"]), set()).add(repo)
        n = max(len(repos), 1)
        self.frequent = {c for c, s in self.used_by.items() if len(s) / n >= frequent_frac}

    def own_used(self, repo):
        repo = repo.lower()
        return {c for c, s in self.used_by.items() if repo in s}

    def label(self, repo, candidate, label, sure):
        repo, name = repo.lower(), cand_name(candidate)
        users = self.used_by.get(name, set())
        if repo in users:
            return "used"
        if label == 1:
            return "used" if sure == 1 else "unknown"
        if users:
            mine = self.dom.get(repo)
            if mine and all(self.dom.get(u) and self.dom.get(u) != mine for u in users):
                return "unfit"
            kw = self.kw.get(repo)
            if kw and name not in self.frequent and sum(1 for u in users if self.kw.get(u) == kw) >= self.min_alt:
                return "fit_alt"
        return "unknown"


def repo_keywords(paths):
    out = {}
    for p in paths:
        for r in _read_jsonl(p):
            if r.get("repo") and r.get("keyword"):
                out.setdefault(r["repo"], r["keyword"])
    return out


def add_labels4(rows, index):
    out = []
    for r in rows:
        r = dict(r)
        r["label4"] = index.label(r["repo"], r["candidate"], r["label"], r.get("sure", 1))
        out.append(r)
    return out


def label_counts(rows):
    c = {k: 0 for k in LABELS4}
    for r in rows:
        c[r["label4"]] += 1
    return c


# ---------- 다듬기 묶음 ----------

def make_devset(rows, repo_keyword, per_domain, pool=20, own_max=12, seed=0, block=None, min_used=2,
                frequent_frac=0.03, min_alt=2):
    """다듬기 저장소를 떼고 후보 묶음을 만듦. 돌려줌: (dev, train, info)
    dev: 저장소마다 {repo, domain, purpose, candidates:[{id,text,kind,label4}]} — 후보 순서는 seed 로 섞은 넣는 순서.
    후보 수는 저장소마다 정확히 pool: 자기 후보는 min(own_max, pool)까지, 나머지는 다른 저장소가 쓴 후보로 채우고
    채우지 못하면 오류 (PR #220 검토 3 지적 1: 같은 후보 묶음 조건)
    train: dev 저장소·같은 목적 문장·block(평가 과제 저장소)에 걸린 짝을 뺀 나머지.
    라벨: block 을 뺀 짝으로 매기고, train 의 네 라벨은 train 짝만으로 다시 매김(다듬기 저장소의 쓰임이 새지 않게)"""
    from fogmap import public_extras as px
    rng = random.Random(seed)
    info = {"blocked_pairs": 0, "blocked_repos": 0}
    if block:
        rows, info["blocked_pairs"], info["blocked_repos"] = px.exclude_pairs(rows, block)
    index = LabelIndex(rows, repo_keyword, frequent_frac, min_alt)
    by_repo = {}
    for r in rows:
        by_repo.setdefault(r["repo"], []).append(r)
    dev_repos = []
    for dom in sorted(per_domain):
        ok = sorted(repo for repo, rs in by_repo.items() if rs[0].get("domain") == dom
                    and sum(1 for x in rs if x["label"] == 1 and x.get("sure", 1) == 1) >= min_used)
        if len(ok) < per_domain[dom]:
            raise CompareError(f"{dom} 분야 다듬기 저장소가 모자람(필요 {per_domain[dom]}, 있음 {len(ok)})")
        dev_repos += rng.sample(ok, per_domain[dom])
    dev_set = set(dev_repos)
    dev_purposes = {by_repo[r][0]["purpose"] for r in dev_repos}
    distract = {}
    for r in rows:
        if r["repo"] not in dev_set and r["label"] == 1:
            distract.setdefault(cand_name(r["candidate"]), (r["candidate"], r.get("kind", "package")))
    distract_keys = sorted(distract)
    dev = []
    for repo in dev_repos:
        rs = by_repo[repo]
        sure = [x for x in rs if x["label"] == 1 and x.get("sure", 1) == 1]
        rest = [x for x in rs if not (x["label"] == 1 and x.get("sure", 1) == 1)]
        rng.shuffle(sure)
        rng.shuffle(rest)
        own_cap = min(own_max, pool)
        own, names = [], set()
        for x in sure[: own_cap // 2] + rest + sure[own_cap // 2:]:
            n = cand_name(x["candidate"])
            if n in names or len(own) >= own_cap:
                continue
            names.add(n)
            own.append((x["candidate"], x.get("kind", "package"), index.label(repo, x["candidate"], x["label"], x.get("sure", 1))))
        names |= index.own_used(repo)
        tries = 0
        while len(own) < pool and tries < pool * 50:
            tries += 1
            n = rng.choice(distract_keys)
            if n in names:
                continue
            names.add(n)
            text, kind = distract[n]
            own.append((text, kind, index.label(repo, text, 0, 1)))
        if len(own) != pool:
            raise CompareError(f"{repo}: 후보를 {pool}개로 채우지 못함({len(own)}개, 다른 저장소 후보가 모자람)")
        rng.shuffle(own)
        cands = [{"id": f"c{i}", "text": t, "kind": k, "label4": l} for i, (t, k, l) in enumerate(own, 1)]
        dev.append({"repo": repo, "domain": rs[0].get("domain"), "purpose": rs[0]["purpose"], "candidates": cands})
    train = [r for r in rows if r["repo"] not in dev_set and r["purpose"] not in dev_purposes]
    info.update({"dev_repos": len(dev), "train_pairs": len(train),
                 "train_repos": len({r["repo"] for r in train}),
                 "dropped_same_purpose": sum(1 for r in rows if r["repo"] not in dev_set and r["purpose"] in dev_purposes)})
    return dev, add_labels4(train, LabelIndex(train, repo_keyword, frequent_frac, min_alt)), info


# ---------- 잴 것 ----------

def good_ids(entry):
    return {c["id"] for c in entry["candidates"] if c["label4"] == "used"}


def miss_rate(order, good, k):
    """상위 k 에서 놓친 '실제로 씀' 비율 = 1 − (상위 k 안의 좋은 후보 수 / min(k, 좋은 후보 수)). 좋은 후보가 없으면 None"""
    if not good:
        return None
    hits = len(set(order[:k]) & set(good))
    return 1 - hits / min(k, len(good))


def unfit_share(order, entry, k):
    lab = {c["id"]: c["label4"] for c in entry["candidates"]}
    top = order[:k]
    return sum(1 for i in top if lab.get(i) == "unfit") / len(top) if top else None


def check_order(order, entry):
    ids = [c["id"] for c in entry["candidates"]]
    if sorted(order) != sorted(ids):
        raise CompareError(f"{entry['repo']}: 순서가 후보 전체를 한 번씩 담지 않음")


# ---------- 방식들 ----------

def rank_random(dev, seed=0):
    out = []
    for e in dev:
        rng = random.Random(f"{seed}:{e['repo']}")
        order = [c["id"] for c in e["candidates"]]
        rng.shuffle(order)
        out.append({"repo": e["repo"], "order": order, "seconds": 0.0})
    return out


def train_examples(train, four=False):
    """판정 모델 학습 줄. four=False 는 2판 그대로(추론 짝 양성 포함).
    four=True 는 학습 정답을 네 라벨에서: '실제로 씀'은 양성(원래 음성 줄이어도), 모름인 추론 짝 양성은 뺌,
    '조건에 맞는 대안'은 뺌('안 씀 ≠ 쓸모없음'), 나머지는 음성 (PR #220 검토 1 지적 2)"""
    out = []
    for r in train:
        label = r["label"]
        if four:
            lab4 = r.get("label4")
            if lab4 == "used":
                label = 1
            elif r["label"] == 1 or lab4 == "fit_alt":
                continue
            else:
                label = 0
        out.append({"group": "public:" + r["repo"], "purpose": r["purpose"], "candidate": r["candidate"],
                    "label": label, "kind": r.get("kind", "package")})
    return out


def rank_by_scores(dev, score_of, clock=time.perf_counter):
    """score_of(entry) → {id: 점수}. 점수가 같으면 넣은 순서대로"""
    out = []
    for e in dev:
        t0 = clock()
        s = score_of(e)
        sec = clock() - t0
        ids = [c["id"] for c in e["candidates"]]
        order = sorted(ids, key=lambda i: (-s[i], ids.index(i)))
        out.append({"repo": e["repo"], "order": order, "seconds": round(sec, 4)})
    return out


def judge_scorer(learner):
    def score(e):
        ex = [{"purpose": e["purpose"], "candidate": c["text"]} for c in e["candidates"]]
        return dict(zip([c["id"] for c in e["candidates"]], learner.proba(ex)))
    return score


LLM_SYSTEM = "너는 연구 코드를 만들려는 사람을 돕는다. 답은 JSON 한 줄만 낸다."


def llm_prompt(purpose, texts):
    lines = "\n".join(f"[{i}] {t}" for i, t in enumerate(texts, 1))
    return (f"목적:\n{purpose}\n\n후보:\n{lines}\n\n"
            "이 목적을 이루려는 사람이 실제로 쓸 가능성이 높은 후보부터 순서대로, 모든 번호를 한 번씩 적어라.\n"
            '{"order": [번호, ...]} 만 출력.')


def parse_order(text, n):
    """LLM 답 → 1..n 번호 순서. 빠진 번호는 넣은 순서대로 뒤에 붙임. 돌려줌: (순서, 채운 수)"""
    got = []
    m = re.search(r"\{.*\}", text or "", re.S)
    nums = []
    if m:
        try:
            v = json.loads(m.group(0)).get("order", [])
            nums = v if isinstance(v, list) else []
        except (json.JSONDecodeError, AttributeError):
            nums = re.findall(r"\d+", m.group(0))
    for x in nums:
        try:
            x = int(x)
        except (TypeError, ValueError):
            continue
        if 1 <= x <= n and x not in got:
            got.append(x)
    filled = [x for x in range(1, n + 1) if x not in got]
    return got + filled, len(filled)


def claude_call(model="haiku", workdir=None, timeout=300):
    """claude -p 한 번 부르는 함수. 도구·설정 파일·MCP 를 끄고 빈 폴더에서. 돌려줌: (답 글, 비용 메타)"""
    cmd = ["claude", "-p", "--model", model, "--output-format", "json", "--tools", "", "--system-prompt", LLM_SYSTEM,
           "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence"]

    def call(prompt):
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", cwd=workdir, timeout=timeout)
        try:
            j = json.loads(p.stdout)
        except json.JSONDecodeError as e:
            raise CompareError(f"claude 답을 못 읽음(종료 코드 {p.returncode})") from e
        if j.get("is_error"):
            raise CompareError(f"claude 오류: {str(j.get('result'))[:200]}")
        u = j.get("usage") or {}
        tin = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        return j.get("result", ""), {"tokens_in": tin, "tokens_out": int(u.get("output_tokens") or 0),
                                     "usd": float(j.get("total_cost_usd") or 0), "model": ",".join(j.get("modelUsage") or {})}
    return call


def entry_prompt(entry, ids=None, prompt_fn=None):
    """한 저장소에 실제로 보낼 요청문. ids 를 주면 그 후보만(둘 함께). 저장소 이름은 넣지 않음"""
    by_id = {c["id"]: c for c in entry["candidates"]}
    ids = ids or [c["id"] for c in entry["candidates"]]
    return (prompt_fn or llm_prompt)(entry["purpose"], [by_id[i]["text"] for i in ids])


def llm_rank_entry(entry, call, ids=None, clock=time.perf_counter, prompt_fn=None):
    """한 저장소를 LLM 으로 순서 매김. ids 를 주면 그 후보만(둘 함께)"""
    ids = ids or [c["id"] for c in entry["candidates"]]
    t0 = clock()
    text, meta = call(entry_prompt(entry, ids, prompt_fn))
    sec = clock() - t0
    nums, filled = parse_order(text, len(ids))
    return [ids[x - 1] for x in nums], dict(meta, seconds=round(sec, 3), filled=filled, asked=len(ids))


def entry_key(entry):
    """다듬기 저장소 한 곳의 입력 열쇠: 목적 + 후보(번호·글, 넣는 순서). fogmap/kor_judge.py 의 같은 이름 함수와 같은 값"""
    import hashlib
    body = json.dumps([entry["purpose"], [[c["id"], c["text"]] for c in entry["candidates"]]], ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def run_key(entry, setting="", first_order=None, top=None, prompt=""):
    """이어 하기 열쇠: 입력 열쇠 + 설정(모델·제외 목록 등) + 둘 함께의 첫 단계 순서·상위 수 (PR #220 검토 1 지적 1)
    + 실제로 보낼 요청문 (검토 2 지적 3: 요청문을 바꾸면 다시 부름)"""
    import hashlib
    body = json.dumps([entry_key(entry), setting, first_order, top, prompt], ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def rank_llm(dev, call, out_path=None, first=None, top=10, setting="", prompt_fn=None):
    """LLM 판정(first 없음) 또는 둘 함께(first = 판정 모델 순서들, 상위 top 만 LLM).
    out_path 가 있으면 한 줄씩 덧붙이고 이어 함. 이어 쓸 때는 열쇠(run_key)가 같은 줄만 다시 쓰고, 다르면 다시 부름.
    둘 함께는 LLM 시간(llm_seconds)과 첫 단계 시간(first_seconds)을 따로 두고, seconds 는 이번 첫 단계 시간으로 다시 합함
    (PR #220 검토 3 지적 2: 이어 쓸 때 옛 첫 단계 시간이 섞이지 않게). llm_seconds 가 없는 옛 둘 함께 줄은 다시 부름.
    끝나면 파일을 이번 묶음의 줄만으로 다시 씀"""
    done = {}
    if out_path and Path(out_path).exists():
        done = {r["repo"]: r for r in _read_jsonl(out_path)}
    first_by = {r["repo"]: r for r in (first or [])}
    out = []
    for e in dev:
        f = first_by.get(e["repo"]) if first is not None else None
        if first is not None and f is None:
            raise CompareError(f"{e['repo']}: 첫 단계 순서가 없음")
        head = f["order"][:top] if f is not None else None
        key = run_key(e, setting, f["order"] if f else None, top if f else None, entry_prompt(e, head, prompt_fn))
        old = done.get(e["repo"])
        if old is not None and old.get("key") == key and (f is None or "llm_seconds" in old):
            if f is not None:
                first_sec = f.get("seconds", 0) or 0
                old = dict(old, first_seconds=first_sec, seconds=round(old["llm_seconds"] + first_sec, 3))
            out.append(old)
            continue
        if f is not None:
            part, meta = llm_rank_entry(e, call, head, prompt_fn=prompt_fn)
            order = part + f["order"][top:]
            first_sec = f.get("seconds", 0) or 0
            meta.update(llm_seconds=meta["seconds"], first_seconds=first_sec,
                        seconds=round(meta["seconds"] + first_sec, 3))
        else:
            order, meta = llm_rank_entry(e, call, prompt_fn=prompt_fn)
        row = dict({"repo": e["repo"], "order": order, "key": key}, **meta)
        out.append(row)
        if out_path:
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    if out_path:
        _write_jsonl(out_path, out)
    return out


def orders_from_scores(dev, score_rows):
    """국산 모델 점수 파일(저장소마다 {repo, key, scores:{id: 점수}, seconds, tokens_in}) → 순서들.
    열쇠(entry_key)와 후보 번호가 이 묶음과 같은지 대조하고, 다르면 거부 (PR #220 검토 1 지적 1)"""
    by = {r["repo"]: r for r in score_rows}
    miss = [e["repo"] for e in dev if e["repo"] not in by]
    if miss:
        raise CompareError(f"점수 파일에 없는 저장소 {len(miss)}곳")
    for e in dev:
        r = by[e["repo"]]
        if r.get("key") != entry_key(e):
            raise CompareError(f"{e['repo']}: 점수 파일의 입력 열쇠가 이 다듬기 묶음과 다름(다른 묶음으로 낸 점수)")
        if set(r.get("scores") or {}) != {c["id"] for c in e["candidates"]}:
            raise CompareError(f"{e['repo']}: 점수 파일의 후보 번호가 이 묶음과 다름")
    out = rank_by_scores(dev, lambda e: by[e["repo"]]["scores"])
    for o in out:
        r = by[o["repo"]]
        o.update(seconds=r.get("seconds", 0), tokens_in=r.get("tokens_in", 0), tokens_out=0, usd=0.0)
    return out


# ---------- 표 ----------

def summarize(dev, orders, ks=(5, 10)):
    """방식 하나의 순서들 → 평균 놓침 비율(k마다), 상위 5 안 '조건에 안 맞음' 비율, 비용 합"""
    by = {o["repo"]: o for o in orders}
    res = {"repos": 0, "miss": {k: [] for k in ks}, "miss_kind": {}, "unfit5": [], "seconds": 0.0,
           "tokens_in": 0, "tokens_out": 0, "usd": 0.0, "filled": 0}
    per_repo = {}
    for e in dev:
        o = by.get(e["repo"])
        if o is None:
            raise CompareError(f"{e['repo']} 순서가 없음")
        check_order(o["order"], e)
        res["repos"] += 1
        g = good_ids(e)
        for k in ks:
            m = miss_rate(o["order"], g, k)
            if m is not None:
                res["miss"][k].append(m)
                if k == ks[-1]:
                    per_repo[e["repo"]] = m
        kinds = {c["id"]: c["kind"] for c in e["candidates"]}
        for kind in sorted({kinds[i] for i in g}):
            m = miss_rate(o["order"], {i for i in g if kinds[i] == kind}, ks[-1])
            res["miss_kind"].setdefault(kind, []).append(m)
        res["unfit5"].append(unfit_share(o["order"], e, 5))
        for key in ("seconds", "tokens_in", "tokens_out", "usd", "filled"):
            res[key] += o.get(key, 0) or 0
    mean = lambda xs: sum(xs) / len(xs) if xs else None  # noqa: E731
    return {"repos": res["repos"], "miss": {k: mean(v) for k, v in res["miss"].items()},
            "miss_kind": {k: mean(v) for k, v in sorted(res["miss_kind"].items())},
            "unfit5": mean([x for x in res["unfit5"] if x is not None]),
            "seconds": round(res["seconds"], 2), "tokens_in": res["tokens_in"], "tokens_out": res["tokens_out"],
            "usd": round(res["usd"], 5), "filled": res["filled"],
            "per_repo": per_repo, "ci": bootstrap_ci(list(per_repo.values()))}


BOOT_N, BOOT_SEED = 1000, 0


def bootstrap_ci(values, n=BOOT_N, seed=BOOT_SEED):
    """저장소별 값의 평균에 대한 붓스트랩 95% 구간(복원 추출 n번, 정렬한 평균의 2.5%·97.5% 자리). 값이 없으면 None
    (PR #220 검토 1 지적 3: 문서의 구간을 이 함수와 기록 JSON 의 저장소별 값으로 다시 낼 수 있게)"""
    if not values:
        return None
    rng = random.Random(seed)
    means = sorted(sum(rng.choice(values) for _ in values) / len(values) for _ in range(n))
    return [means[int(0.025 * n)], means[int(0.975 * n) - 1]]


def paired_diff(sa, sb, n=BOOT_N, seed=BOOT_SEED):
    """두 방식의 저장소별 값 차이(a − b) 평균과 짝지은 붓스트랩 95% 구간"""
    common = sorted(set(sa["per_repo"]) & set(sb["per_repo"]))
    d = [sa["per_repo"][r] - sb["per_repo"][r] for r in common]
    return {"repos": len(d), "mean": sum(d) / len(d) if d else None, "ci": bootstrap_ci(d, n, seed)}


def _p(x):
    return "-" if x is None else f"{x:.3f}"


def table(summaries, ks=(5, 10)):
    """summaries: [(방식, summarize 결과)] → 마크다운 표 둘(놓침, 종류별 놓침)"""
    head = ["방식", "저장소"] + [f"놓침@{k}" for k in ks] + ["상위5 안 맞음", "시간(초)", "토큰 입력", "토큰 출력", "돈(USD)", "채운 번호"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for name, s in summaries:
        lines.append("| " + " | ".join([METHOD_KO.get(name, name), str(s["repos"])] + [_p(s["miss"][k]) for k in ks]
                                       + [_p(s["unfit5"]), f"{s['seconds']:.1f}", str(s["tokens_in"]), str(s["tokens_out"]),
                                          f"{s['usd']:.4f}", str(s["filled"])]) + " |")
    lines += ["", f"놓침@{ks[-1]} 붓스트랩 95% 구간(저장소별 값, {BOOT_N}번, seed {BOOT_SEED})", ""]
    for name, s in summaries:
        ci = s.get("ci")
        lines.append(f"- {METHOD_KO.get(name, name)}: " + ("-" if not ci else f"{_p(ci[0])}~{_p(ci[1])}"))
    ref = dict(summaries).get("llm")
    if ref:
        lines += ["", f"LLM 판정과의 차이(놓침@{ks[-1]}, 이 방식 − LLM, 짝지은 붓스트랩 95% 구간)", ""]
        for name, s in summaries:
            if name != "llm":
                d = paired_diff(s, ref)
                lines.append(f"- {METHOD_KO.get(name, name)}: {_p(d['mean'])} ("
                             + ("-" if not d["ci"] else f"{_p(d['ci'][0])}~{_p(d['ci'][1])}") + ")")
    kinds = sorted({k for _, s in summaries for k in s["miss_kind"]})
    lines += ["", f"종류별 놓침@{ks[-1]}(그 종류의 '실제로 씀'만 셈)", "",
              "| 방식 | " + " | ".join(kinds) + " |", "|---|" + "---|" * len(kinds)]
    for name, s in summaries:
        lines.append("| " + METHOD_KO.get(name, name) + " | " + " | ".join(_p(s["miss_kind"].get(k)) for k in kinds) + " |")
    return "\n".join(lines) + "\n"


# ---------- 실행 ----------

def _per_domain(text):
    out = {}
    for part in text.split(","):
        k, _, v = part.partition("=")
        if not v.strip().isdigit():
            raise CompareError("--per-domain 은 space=30,bio=10 꼴")
        out[k.strip()] = int(v)
    return out


def _load_block(path):
    from fogmap import public_pairs as pp
    return pp.load_block(path) if path else None


def _train_judge(train, four, cache):
    from fogmap import embed
    from fogmap import judge_baseline as jb
    enc = embed.Cached(embed.E5Small(), cache)
    t0 = time.perf_counter()
    learner = jb.EmbedLearner(enc).fit(train_examples(train, four=four))
    fit_sec = time.perf_counter() - t0
    learner.enc = embed.E5Small()  # 다듬기 묶음은 캐시 없이 셈: 시간 칸이 실제 비용이 되게
    return learner, round(fit_sec, 1)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_compare", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="다듬기 묶음 → 방식마다 순서 → 표(국산 모델은 --kor-scores 로 받은 점수)")
    r.add_argument("--pairs", required=True)
    r.add_argument("--repos", nargs="+", required=True, help="찾기 낱말이 든 저장소 파일(repos.jsonl 들)")
    r.add_argument("--dir", required=True, help="출력 폴더(incoming/ 안)")
    r.add_argument("--exclude-repos", help="평가 과제 저장소 목록 파일(학습·다듬기에서 뺌)")
    r.add_argument("--per-domain", default="space=30,bio=10")
    r.add_argument("--pool", type=int, default=20)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--methods", default="random,judge,judge4,llm,combo_judge,combo_judge4",
                   help="combo_<판정 모델 방식> 은 그 판정 모델 상위 --top 개만 LLM 이 다시 매김(그 판정 모델 뒤에 둠)")
    r.add_argument("--llm-model", default="haiku")
    r.add_argument("--top", type=int, default=10, help="둘 함께에서 LLM 에 넘기는 판정 모델 상위 수")
    r.add_argument("--embed-cache")
    r.add_argument("--kor-scores", help="서버에서 낸 국산 모델 점수 파일")
    r.add_argument("--version", default="v2-compare")
    a = ap.parse_args(argv)
    try:
        d = Path(a.dir)
        rows = _read_jsonl(a.pairs)
        kw = repo_keywords(a.repos)
        dev, train, info = make_devset(rows, kw, _per_domain(a.per_domain), pool=a.pool, seed=a.seed,
                                       block=_load_block(a.exclude_repos))
        _write_jsonl(d / "devset.jsonl", dev)
        all4 = label_counts(add_labels4(rows, LabelIndex(rows, kw)))
        print(f"다듬기 {info['dev_repos']}곳, 학습 짝 {info['train_pairs']}, 평가 과제로 뺀 짝 {info['blocked_pairs']}", file=sys.stderr)
        results, extra = [], {}
        methods = [m for m in a.methods.split(",") if m]
        judge_orders = {}
        from fogmap import judge_baseline as jb
        setting = json.dumps({"llm_model": a.llm_model, "system": LLM_SYSTEM, "seed": a.seed, "pool": a.pool,
                              "exclude": jb.file_sha256(a.exclude_repos) if a.exclude_repos else None})
        for m in methods:
            path = d / f"order_{m}.jsonl"
            if m == "random":
                orders = rank_random(dev, a.seed)
            elif m in ("judge", "judge4"):
                learner, fit_sec = _train_judge(train, m == "judge4", a.embed_cache)
                extra[m + "_fit_seconds"] = fit_sec
                orders = rank_by_scores(dev, judge_scorer(learner))
                judge_orders[m] = orders
            elif m == "llm":
                (d / "llm_work").mkdir(parents=True, exist_ok=True)
                orders = rank_llm(dev, claude_call(a.llm_model, d / "llm_work"), path, setting=setting)
            elif m.startswith("combo_"):
                first = judge_orders.get(m.removeprefix("combo_"))
                if first is None:
                    raise CompareError(f"{m} 는 {m.removeprefix('combo_')} 뒤에")
                (d / "llm_work").mkdir(parents=True, exist_ok=True)
                orders = rank_llm(dev, claude_call(a.llm_model, d / "llm_work"), path, first=first, top=a.top,
                                  setting=setting)
            else:
                raise CompareError(f"모르는 방식: {m}")
            if m != "llm" and not m.startswith("combo_"):
                _write_jsonl(path, orders)
            results.append((m, summarize(dev, orders)))
        if a.kor_scores:
            results.append(("kor", summarize(dev, orders_from_scores(dev, _read_jsonl(a.kor_scores)))))
        md = table(results)
        md += ("\n학습 자료 네 라벨(짝 2판 전체): " + ", ".join(f"{LABEL_KO[k]} {v}" for k, v in all4.items()) + "\n")
        (d / "score.md").write_text(md, encoding="utf-8")
        from fogmap import judge_baseline as jb
        rec = {"version": a.version, "issue": 216, "code": jb.code_version(),
               "data": dict(jb.data_version({"pairs": a.pairs, "devset": str(d / "devset.jsonl"),
                                             "exclude_repos": a.exclude_repos, "kor_scores": a.kor_scores}),
                            # 네 라벨과 학습 정답을 바꾸는 찾기 낱말 파일 전부 (PR #220 검토 3 지적 3)
                            repos=[{"path": p, "sha256": jb.file_sha256(p)} for p in a.repos]),
               "settings": {"per_domain": a.per_domain, "pool": a.pool, "seed": a.seed, "llm_model": a.llm_model,
                            "top": a.top, "frequent_frac": 0.03, "min_alt": 2,
                            "bootstrap": {"n": BOOT_N, "seed": BOOT_SEED, "on": "놓침@10 저장소별 값(results.*.per_repo)"}},
               "devset": info, "labels4_all": all4, "results": dict(results), **extra}
        (d / "record.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        print(md)
    except CompareError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
