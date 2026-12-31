"""관문: 떠 있는 후보 이미지의 /rank 로 동결 비교 묶음을 돌려 gate.yaml 의 ①~⑦을 판정함.

    FOGMAP_JUDGE_TOKEN=... python evaluate.py --url http://후보:8000 --devset <자료 판>/devset.jsonl --pairs <자료 판>/pairs.jsonl --card card.json \\
        --kind baseline --memory-bytes N --image-bytes N --out eval_report.json \
        [--champion 현행_판의_eval_report.json 또는 --champion-model 현행_판의_모델_판] [--champion-ranks 현행_판의_순서.json]
    FOGMAP_JUDGE_TOKEN=... python evaluate.py ranks --url http://현행_판:8000 --devset <자료 판>/devset.jsonl --out 현행_판의_순서.json

- 끝 코드(contracts/judge-api.md): 0 모두 통과 · 1 하나라도 어김 · 2 못 잼. 어긴 칸이 있으면 못 잰 칸이 있어도 1(data-model.md 4-1)
- 메모리(후보 컨테이너의 최고 사용량)와 이미지 크기는 부르는 쪽이 재서 줌. p95 는 여기서 /predict 를 하나씩 불러 잼
- 단위는 1GB = 10억 바이트, 1MB = 100만 바이트(1GiB 보다 엄격한 쪽)
- 보고서의 칸 이름은 judge_gate_result 의 열과 같고 cells 는 cells_json. 저장소 이름은 어디에도 적지 않음
- 열 이름은 옛것 그대로라 miss10* 에는 놓침@k(k 는 gate.yaml, 보고서의 k 칸), random_* 와 cells 의 random 에는 단순 규칙이 들어감(결정 065)
- 보조 지표(extras)는 재서 남기기만 하고 판정에 쓰지 않음
- 점수와 실제 비율의 견줌(calibration)도 재서 남기기만 함(#504). 못 재도 빈 칸(null)일 뿐 판정, 끝 코드, reasons 는 그대로
- 이겨야 할 기준(baseline)은 gate.yaml 의 simple_rule 이 고름. 둘(무작위, k-NN 규칙) 다 재서 보고서의 baselines 에 남기고 고른 것으로만 판정함
- 부분별 하락(결정 098, 101)은 문제마다의 짝이 있어야 해서, 현행 판의 이미지도 같은 문제를 풀게 함(ranks). 순서 파일은 잴 때만 쓰고 산출물에 남기지 않음
- 현행 판의 보고서가 지워졌으면(#626) 그 순서로 현행 판의 값을 같은 셈으로 다시 냄(--champion-model). 순서를 매긴 모델이 그 판의 것일 때만
- 처음 보는 분야(⑦)는 학습 단계에서 unseen.py 가 두 판에게 풀게 한 것(--unseen)을 받아 차이와 구간만 여기서 냄
- k-NN 규칙은 모델이 배운 것과 같은 자료 판의 쓴 기록을 봄(결정 077). 글을 벡터로 바꾸는 app/ 이 있어야 해서 후보 이미지 안에서 돌림
"""
import argparse
import hashlib
import json
import math
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from change_kind import KINDS, TRAIN_KINDS, release_order

PASS, FAIL, NOT_MEASURED, NOT_APPLICABLE = "pass", "fail", "not_measured", "not_applicable"
WARN = "warn"  # 부분 하나의 결과에만 씀. 칸(cells)에는 들어가지 않음
BASELINES = ("random", "used_by_similar_10")
RULES = {"simple": "paired_diff_ci_below_zero", "champion": "not_higher_or_ci_overlap", "domain_champion": "not_higher_or_ci_overlap",
         "slice_champion": "paired_diff_ci_not_below_zero", "unseen_domain": "paired_diff_ci_above_margin"}
EXTRAS = ["hit", "precision", "f1", "accuracy", "roc_auc"]
CELL_NAMES = {"random": "단순 규칙과의 비교", "recall": "최소 점수", "champion": "현행 판과의 비교", "domain_values": "도메인마다의 값", "domain_champion": "도메인마다 현행 판과의 비교",
              "slices": "부분마다 현행 판과의 비교", "unseen": "처음 보는 분야에서 현행 판과의 비교", "p95": "응답 시간", "rank200": "후보 200개를 한 번에 물은 응답 시간",
              "memory": "메모리", "image": "이미지 크기", "train_seconds": "학습 시간", "leak": "시험 자료 새어 듦"}  # 까닭(reasons)에 쓰는 말. 운영 화면에 그대로 보임
STATE_WORDS = {FAIL: "기준에 못 미침", NOT_MEASURED: "재지 못함"}
EPS = 1e-9
CALIBRATION_BINS = 10  # 점수를 폭이 같은 열 칸으로 나눔
BINS = 20  # 확신도를 나눈 칸. 드리프트 관제의 분포 곡선(#675). 서비스의 m05_judging/drift.py 와 같은 칸
SURE, NOT_SURE = (0.2, 0.8), (0.4, 0.6)  # 서비스의 판정 경계(m05_judging 의 verdict 와 UNSURE). 같은지는 backend/tests/integration/test_drift.py 가 봄
WARM_CALLS, TIMED_CALLS = 10, 200
BATCH, BATCH_WARM, BATCH_CALLS = 200, 3, 60  # 한 번에 묻는 후보 수(app/main.py 의 MAX_CANDIDATES), 버리는 부름, 재는 부름
SIMILAR = 10  # 단순 규칙이 보는 비슷한 연구의 수


class MeasureError(Exception):
    """재지 못함(끝 코드 2)"""


# ---------- 셈 (../fogmap/judge_compare.py 의 miss_rate·bootstrap_ci, judge_new.py 의 near10, judge_select.py 의 extras) ----------

def miss_rate(order, good, k):
    """상위 k 에서 놓친 '실제로 씀' 비율. 좋은 후보가 없으면 None"""
    return 1 - len(set(order[:k]) & good) / min(k, len(good)) if good else None


def bootstrap_ci(values, n, seed, interval):
    rng = random.Random(seed)
    means = sorted(sum(rng.choice(values) for _ in values) / len(values) for _ in range(n))
    tail = (1 - interval) / 2
    return means[round(tail * n)], means[round((1 - tail) * n) - 1]


def studies_of(pairs):
    """학습 짝 → 연구마다 {paper, month, purpose, used: {(종류, 이름 열쇠)}}. 모델이 싣는 쓴 기록(train.py 의 make_record)과 같은 연구들"""
    from app.model import name_key
    out = {}
    for r in pairs:
        if r["label4"] == "used" and r["month"]:
            s = out.setdefault(r["paper"], {"paper": r["paper"], "group": r.get("group", r["paper"]), "month": r["month"], "purpose": r["purpose"], "used": set()})
            s["used"].add((r["kind"], name_key(r["candidate"])))
    return sorted(out.values(), key=lambda s: s["purpose"])


def simple_order(entry, vector, studies, vectors):
    """단순 규칙(used_by_similar_10): 목적 글이 가장 비슷한 연구 열 곳이 많이 쓴 것부터. 어느 연구도 쓴 적 없는 것은 맨 뒤, 같으면 넣은 순서.
    문제를 낸 연구 자신과 그 그룹(저장소를 함께 쓰는 논문들), 그보다 먼저 나오지 않은 연구는 보지 않음. vectors: 연구마다 목적 글의 벡터(길이 1)"""
    from app.model import name_key
    close, seen = vectors @ vector, [i for i, s in enumerate(studies) if s["paper"] != entry["paper"] and s["group"] != entry.get("group", entry["paper"]) and s["month"] < entry["month"]]
    near, share = {}, []
    for c in entry["candidates"]:
        kind, key = c["kind"], (c["kind"], name_key(c["text"]))
        if kind not in near:
            near[kind] = sorted((i for i in seen if any(k == kind for k, _ in studies[i]["used"])), key=lambda i: -close[i])
        top = near[kind][:SIMILAR]
        known = any(key in studies[i]["used"] for i in near[kind])
        share.append(sum(key in studies[i]["used"] for i in top) / len(top) if known else -1.0)
    return sorted(range(len(share)), key=lambda i: (-share[i], i))


def simple_orders(dev, pairs, encoder):
    studies = studies_of(pairs)
    vectors, asked = encoder.encode([s["purpose"] for s in studies]), encoder.encode([e["purpose"] for e in dev])
    return [simple_order(e, v, studies, vectors) for e, v in zip(dev, asked, strict=True)]


def random_misses(dev, k):
    """무작위로 늘어놓았을 때 놓칠 비율의 기댓값. 뽑지 않고 셈: 위 k개에 드는 쓴 것의 평균은 k × 쓴 수 / 후보 수. misses 와 같은 꼴"""
    out = []
    for e, good in zip(dev, goods(dev), strict=True):
        if good:
            n = len(e["candidates"])
            out.append((e["group"], e["domain"], 1 - min(k, n) * len(good) / n / min(k, len(good))))
    return out


def extras(order, good, k):
    """보조 지표: 위 k 개를 '쓴다'로 보았을 때의 precision·F1·accuracy 와, 쓴 것이 안 쓴 것보다 위에 온 비율(roc_auc), 위 k 개에 쓴 것이 하나라도 있는가(hit)"""
    hit, n = len(set(order[:k]) & good), len(order)
    at = {c: i for i, c in enumerate(order)}
    pairs = [at[g] < at[b] for g in good for b in order if b not in good]
    return {"hit": float(hit > 0), "precision": hit / k, "f1": 2 * hit / (k + len(good)), "accuracy": 1 - (k + len(good) - 2 * hit) / n,
            "roc_auc": sum(pairs) / len(pairs) if pairs else None}


def by_group(rows):
    """[(그룹, 분야, 놓침)] → 그룹마다 문제들의 평균 하나(처음 나온 차례). 저장소를 함께 쓰는 논문들은 서로 독립이 아니라 한 표본으로 셈"""
    got = {}
    for group, _, miss in rows:
        got.setdefault(group, []).append(miss)
    return [sum(v) / len(v) for v in got.values()]


def summary(rows, boot):
    """[(그룹, 분야, 놓침)] → {miss10, lo, hi, groups}"""
    v = by_group(rows)
    lo, hi = bootstrap_ci(v, boot["n"], boot["seed"], boot["interval"])
    return {"miss10": sum(v) / len(v), "lo": lo, "hi": hi, "groups": len(v)}


def by_domain(rows, names, boot):
    return {d: summary([r for r in rows if r[1] == d], boot) for d in names if any(r[1] == d for r in rows)}


def slices(dev, mine, base, rules, boot):
    """부분마다 {questions, groups, recall, lo, hi}. base(현행 판의 놓침)가 있으면 champion_recall 과 짝지은 차이 diff(새 판 - 현행 판의 recall)도.
    mine, base: misses 가 낸 줄. 도메인과 종류는 같은 문제를 두 가지로 나눠 본 것"""
    asked = [(e, good) for e, good in zip(dev, goods(dev), strict=True) if good]
    kinds = [{c.get("kind") for c in e["candidates"]} for e, _ in asked]
    if any(len(k) != 1 for k in kinds):
        raise MeasureError("한 문제에 종류가 둘 이상이라 종류마다 나눌 수 없음")
    kinds, out = [min(k, key=str) for k in kinds], {}
    for part, names, of in (("domain", rules["domains"], [r[1] for r in mine]), ("kind", rules["kinds"], kinds)):
        for name in names:
            at = [i for i, x in enumerate(of) if x == name]
            if not at:
                continue
            new = by_group([mine[i] for i in at])
            lo, hi = bootstrap_ci([1 - x for x in new], boot["n"], boot["seed"], boot["interval"])
            got = {"questions": len(at), "groups": len(new), "recall": 1 - sum(new) / len(new), "lo": lo, "hi": hi}
            if base is not None:
                old = by_group([base[i] for i in at])
                diff = [a - b for a, b in zip(old, new, strict=True)]
                lo, hi = bootstrap_ci(diff, boot["n"], boot["seed"], rules["slice_interval"])
                got.update(champion_recall=1 - sum(old) / len(old), diff={"mean": sum(diff) / len(diff), "lo": lo, "hi": hi})
            out.setdefault(part, {})[name] = got
    return out


def unseen_domains(got, boot):
    """unseen.py 가 남긴 두 판의 recall → {questions, groups, recall, champion_recall, diff}. domains 와 kinds 에 도메인마다, 종류마다 같은 꼴.
    kinds 의 tools_and_methods 는 도구와 방법을 모은 것(서비스가 실제로 묻는 쪽). 종류의 값은 적기만 하고 합격을 정하지 않음"""
    names, kinds, groups, (new, old) = got["domain"], got["kind"], got["group"], (got[side]["recall"] for side in ("candidate", "champion"))
    if not names or not len(names) == len(kinds) == len(groups) == len(new) == len(old) or any(number(x) is None or not 0 <= x <= 1 for x in (*new, *old)):
        raise MeasureError("처음 보는 분야의 값이 문제와 맞지 않음")

    def of(at):
        mine, base = (by_group([(groups[i], names[i], v[i]) for i in at]) for v in (new, old))
        diff = [a - b for a, b in zip(mine, base, strict=True)]
        lo, hi = bootstrap_ci(diff, boot["n"], boot["seed"], boot["interval"])
        return {"questions": len(at), "groups": len(diff), "recall": sum(mine) / len(mine), "champion_recall": sum(base) / len(base),
                "diff": {"mean": sum(diff) / len(diff), "lo": lo, "hi": hi}}
    return {**of(range(len(names))), "domains": {d: of([i for i, n in enumerate(names) if n == d]) for d in sorted(set(names))},
            "kinds": {**{k: of([i for i, n in enumerate(kinds) if n == k]) for k in sorted(set(kinds))},
                      **({"tools_and_methods": of(at)} if (at := [i for i, n in enumerate(kinds) if n in ("package", "method")]) else {})}}


# ---------- 읽기 ----------

def least_for(value, release):
    """최소 점수. 릴리스마다 적혀 있으면({R1: 0.4, R4: 0.5}) 지금 릴리스와 같거나 앞선 것 가운데 가장 뒤의 값"""
    if not isinstance(value, dict):
        return value
    number = {k: int(m[1]) for k in value if (m := re.fullmatch(r"R(\d+)", str(k)))}
    now = release_order(release)
    if len(number) != len(value) or not now:
        raise MeasureError("최소 점수를 정할 릴리스 이름(judge/RELEASE)이나 gate.yaml 의 칸이 잘못됨")
    past = [k for k, n in number.items() if n <= now[0]]
    if not past:
        raise MeasureError(f"gate.yaml 에 {release} 의 최소 점수가 없음")
    return value[max(past, key=number.get)]


def release_name():
    """이 폴더의 RELEASE. 없으면 빈 글"""
    path = Path(__file__).with_name("RELEASE")
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""


def read_gate(path, release=None):
    """돌려줌: (이번 릴리스의 최소 점수를 채운 규칙, 파일의 sha256)"""
    import yaml
    raw = Path(path).read_bytes()
    g = yaml.safe_load(raw)
    try:
        if empty := [k for k in ("simple_rule", "min_recall_at_k") if g["rules"][k] is None]:
            raise MeasureError(f"gate.yaml 의 {', '.join(empty)} 이 비어 있음(Q64 의 답을 기다림)")
        g["rules"]["min_recall_at_k"] = least_for(g["rules"]["min_recall_at_k"], release_name() if release is None else release)
        r, b, lim = g["rules"], g["bootstrap"], g["limits"]
        ok = (g["metric"] == "recall_at_k" and type(g["k"]) is int and g["k"] > 0 and g["report_only"] == EXTRAS and b["unit"] == "group" and b["n"] >= 100 and 0 < b["interval"] < 1
              and all(r[k] == v for k, v in RULES.items()) and r["domains"] and 0 < r["min_recall_at_k"] <= 1
              and r["simple_rule"] in BASELINES and r["kinds"] and 0 < r["slice_interval"] < 1 and 0 < r["slice_warn_drop"] < 1 and 0 < r["unseen_margin"] < 1
              and set(r) == {*RULES, "simple_rule", "domains", "kinds", "slice_interval", "slice_warn_drop", "unseen_margin", "min_recall_at_k"}
              and set(lim) == {"p95_ms", "rank200_p95_ms", "memory_gb", "image_gb", "train_seconds"} and all(v > 0 for v in lim.values()))
    except (KeyError, TypeError) as e:
        raise MeasureError("gate.yaml 의 칸이 정한 것과 다름") from e
    if not ok:
        raise MeasureError("gate.yaml 에 모르는 규칙이나 잘못된 값이 있음")
    return g, hashlib.sha256(raw).hexdigest()


def read_devset(path, want_sha):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != want_sha:
        raise MeasureError("비교 묶음 sha256 이 gate.yaml 과 다름")
    return [json.loads(x) for x in raw.decode("utf-8").splitlines()]


def read_pairs(path, card):
    """모델이 배운 그 학습 짝만 받음: 규칙과 모델이 같은 자료를 보아야 견줄 수 있음"""
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != card.get("pairs_sha"):
        raise MeasureError("단순 규칙이 볼 학습 짝이 모델이 배운 것과 다름")
    return [json.loads(x) for x in raw.decode("utf-8").splitlines()]


# ---------- 재기 ----------

class Client:
    def __init__(self, url, token):
        self.url, self.token = url.rstrip("/"), token

    def call(self, path, body=None):
        req = urllib.request.Request(self.url + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            raise MeasureError(f"{path} 가 {e.code} 로 답함") from None
        except (OSError, ValueError) as e:
            raise MeasureError(f"{path} 를 부르지 못함({type(e).__name__})") from None


def candidates_of(entry):
    return [{"name": c["text"], "kind": c.get("kind")} for c in entry["candidates"]]


def rank_devset(client, dev, said=None):
    """후보 이미지가 매긴 순서들(후보 자리 번호). said 에 빈 목록을 주면 문제마다 후보 자리 순서대로의 점수도 채움(없거나 0~1 밖이면 None)"""
    out = []
    for i, e in enumerate(dev, 1):
        got = client.call("/rank", {"purpose": e["purpose"], "candidates": candidates_of(e)})
        try:
            order = [o["index"] for o in got["order"]]
        except (KeyError, TypeError):
            order = None
        if order is None or sorted(order) != list(range(len(e["candidates"]))):
            raise MeasureError(f"비교 묶음 {i}번째: /rank 가 후보를 한 번씩 담지 않음")
        out.append(order)
        if said is not None:
            by = {o["index"]: number(o.get("confidence")) for o in got["order"]}
            said.append([by[j] if by[j] is not None and 0 <= by[j] <= 1 else None for j in range(len(by))])
    return out


def goods(dev):
    """문제마다 '실제로 씀' 후보의 자리"""
    out = [{i for i, c in enumerate(e["candidates"]) if c["label4"] == "used"} for e in dev]
    if not any(out):
        raise MeasureError("비교 묶음에 '실제로 씀' 후보가 없음")
    return out


def misses(dev, orders, k):
    """문제마다 (그룹, 분야, 놓침). 좋은 후보가 있는 문제만. 평균과 구간은 by_group 을 거쳐서"""
    return [(e["group"], e["domain"], miss_rate(order, good, k)) for e, order, good in zip(dev, orders, goods(dev), strict=True) if good]


def mean_extras(dev, orders, k):
    rows = [extras(o, g, k) for o, g in zip(orders, goods(dev), strict=True) if g]
    out = {}
    for name in EXTRAS:
        v = [r[name] for r in rows if r[name] is not None]
        out[name] = sum(v) / len(v) if v else None
    return out


def calibration(dev, said):
    """점수가 실제로 쓰인 비율과 맞는가: 폭이 같은 열 칸의 표, ECE(칸마다의 차이를 건수로 가중 평균), Brier(차이의 제곱 평균). 종류마다도.
    묶음의 틀린 답은 정한 비율로 뽑은 것이라 실제 사용에서의 빈도가 아님. 점수가 하나라도 없으면 None"""
    rows = [(c.get("kind"), p, float(c["label4"] == "used")) for e, ps in zip(dev, said, strict=True) for c, p in zip(e["candidates"], ps, strict=True)]
    if not rows or any(p is None for _, p, _ in rows):
        return None

    def of(rows):
        bins = [[] for _ in range(CALIBRATION_BINS)]
        for _, p, t in rows:
            bins[min(int(p * CALIBRATION_BINS + 1e-9), CALIBRATION_BINS - 1)].append((p, t))
        table = [{"n": len(b), "used": int(sum(t for _, t in b)), "said": sum(p for p, _ in b) / len(b) if b else None,
                  "real": sum(t for _, t in b) / len(b) if b else None} for b in bins]
        return {"n": len(rows), "used": sum(b["used"] for b in table), "ece": sum(b["n"] * abs(b["said"] - b["real"]) for b in table if b["n"]) / len(rows),
                "brier": sum((p - t) ** 2 for _, p, t in rows) / len(rows), "bins": table}
    kinds = sorted({k for k, *_ in rows if k is not None})
    return {**of(rows), "kinds": {k: of([r for r in rows if r[0] == k]) for k in kinds}}


def answers(said):
    """서비스가 가르는 그 경계로 센 답의 수. 드리프트 관제가 학습 때의 기준으로 씀(#635). 점수가 하나라도 없으면 None"""
    ps = [p for one in said for p in one]
    if not ps or any(p is None for p in ps):
        return None
    use, irrelevant = sum(p >= SURE[1] for p in ps), sum(p <= SURE[0] for p in ps)
    bins = [0] * BINS
    for p in ps:
        bins[min(int(p * BINS), BINS - 1)] += 1
    return {"use": use, "unclear": len(ps) - use - irrelevant, "irrelevant": irrelevant, "unsure": sum(NOT_SURE[0] < p < NOT_SURE[1] for p in ps), "bins": bins}


def p95_ms(client, dev, calls=TIMED_CALLS):
    pairs = [{"purpose": e["purpose"], "candidate": c} for e in dev for c in candidates_of(e)]
    took = []
    for i in range(WARM_CALLS + calls):
        t0 = time.perf_counter()
        client.call("/predict", pairs[i * 7 % len(pairs)])  # 7칸씩: 앞쪽 저장소 몇 곳만 재지 않게
        took.append((time.perf_counter() - t0) * 1000)
    return top95(took[WARM_CALLS:])


def top95(took):
    return sorted(took)[math.ceil(0.95 * len(took)) - 1]


def rank200_p95_ms(client, dev, pairs):
    """후보 BATCH 개를 한 번에 묻는 /rank 의 p95. 서비스처럼 한 종류의 서로 다른 이름만. 부를 때마다 목적과 후보를 바꿈"""
    names = {}
    for r in pairs:
        names.setdefault(r["kind"], set()).add(r["candidate"])
    pool = {k: sorted(v) for k, v in names.items() if len(v) >= BATCH}
    if not pool:
        raise MeasureError(f"이름이 {BATCH}개를 넘는 종류가 없어 한 번에 묻는 시간을 못 잼")
    rng, took = random.Random(0), []
    for i in range(BATCH_WARM + BATCH_CALLS):
        kind = sorted(pool)[i % len(pool)]
        body = {"purpose": dev[i * 7 % len(dev)]["purpose"], "candidates": [{"name": n, "kind": kind} for n in rng.sample(pool[kind], BATCH)]}
        t0 = time.perf_counter()
        client.call("/rank", body)
        took.append((time.perf_counter() - t0) * 1000)
    return top95(took[BATCH_WARM:])


# ---------- 판정 ----------

def number(x):
    return x if type(x) in (int, float) and math.isfinite(x) else None


def at_most(value, limit):
    return NOT_MEASURED if number(value) is None else PASS if value <= limit + EPS else FAIL


def size_at_most(value, limit):
    """메모리·이미지 크기는 0 이하일 수 없음. 그런 값은 잘못 잰 것이라 못 잰 것으로 봄"""
    return at_most(value if number(value) is not None and value > 0 else None, limit)


def not_worse(mine, base):
    """현행 판보다 높지 않거나 두 구간이 겹치면 통과"""
    vals = [number((d or {}).get(k)) for d, k in ((mine, "miss10"), (mine, "lo"), (base, "miss10"), (base, "hi"))]
    if None in vals:
        return NOT_MEASURED
    miss, lo, base_miss, base_hi = vals
    return PASS if miss <= base_miss + EPS or lo <= base_hi + EPS else FAIL


def named_slices(rules, got):
    """[(이름, 잰 것이나 None)]. gate.yaml 에 적힌 부분 모두"""
    return [(name, ((got or {}).get(part) or {}).get(name)) for part, names in (("domain", rules["domains"]), ("kind", rules["kinds"])) for name in names]


def slice_result(rules, s):
    """부분 하나: 차이의 구간이 통째로 0 아래면 fail, 분명하지 않지만 slice_warn_drop 보다 많이 내려가면 warn"""
    d = (s or {}).get("diff") or {}
    if None in (number(d.get("mean")), number(d.get("hi"))):
        return NOT_MEASURED
    return FAIL if d["hi"] < -EPS else WARN if d["mean"] < -rules["slice_warn_drop"] - EPS else PASS


def slice_state(rules, got):
    """⑥ 하나라도 분명히 내려갔으면 탈락. 하나라도 못 쟀으면 못 잼. 경고는 통과"""
    each = [slice_result(rules, s) for _, s in named_slices(rules, got)]
    return next((s for s in (FAIL, NOT_MEASURED) if s in each), PASS)


def unseen_state(rules, got):
    """⑦ 다섯 도메인을 모은 차이의 구간이 여유 아래로 내려가면 탈락. 재지 못한 도메인이나 종류가 있으면 못 잼"""
    lo = number(((got or {}).get("diff") or {}).get("lo"))
    kinds = {*rules["kinds"], *(["tools_and_methods"] if {"package", "method"} & set(rules["kinds"]) else [])}
    if lo is None or set(got.get("domains") or {}) != set(rules["domains"]) or set(got.get("kinds") or {}) != kinds:
        return NOT_MEASURED
    return PASS if lo >= -rules["unseen_margin"] - EPS else FAIL


def slice_notes(rules, got):
    """(탈락한 부분, 경고할 부분)의 글"""
    out = {FAIL: [], WARN: []}
    for name, s in named_slices(rules, got):
        if (state := slice_result(rules, s)) in out:
            d = s["diff"]
            out[state].append(f"{name} 의 recall 이 현행 판보다 {100 * d['mean']:+.1f}%포인트({100 * rules['slice_interval']:g}% 구간 {100 * d['lo']:+.1f}~{100 * d['hi']:+.1f})")
    return out[FAIL], out[WARN]


def judge(gate, kind, m):
    """잰 값 m → 칸마다 상태. m: mine·champion {miss10,lo,hi}, simple_diff {mean,lo,hi}(모델 − 단순 규칙), domain·champion_domain {분야: 같은 꼴}, 나머지는 숫자"""
    rules, lim, mine, diff = gate["rules"], gate["limits"], m.get("mine"), m.get("simple_diff")
    first = kind == "baseline"
    cells = {"random": NOT_MEASURED, "recall": NOT_MEASURED}
    if mine and diff:
        cells["random"] = PASS if diff["hi"] < -EPS else FAIL
    if mine:  # recall@k = 1 - 놓침@k
        cells["recall"] = PASS if 1 - mine["miss10"] >= rules["min_recall_at_k"] - EPS else FAIL
    cells["champion"] = NOT_APPLICABLE if first else not_worse(mine, m.get("champion"))
    dom, base = m.get("domain") or {}, m.get("champion_domain") or {}
    cells["domain_values"] = PASS if all(d in dom for d in rules["domains"]) else NOT_MEASURED
    each = [not_worse(dom.get(d), base.get(d)) for d in rules["domains"]]
    cells["domain_champion"] = NOT_APPLICABLE if first else next((s for s in (FAIL, NOT_MEASURED) if s in each), PASS)
    cells["slices"] = NOT_APPLICABLE if first else slice_state(rules, m.get("slices"))
    cells["unseen"] = unseen_state(rules, m.get("unseen")) if kind in TRAIN_KINDS and not first else NOT_APPLICABLE
    cells["p95"] = at_most(m.get("p95_ms"), lim["p95_ms"])
    cells["rank200"] = at_most(m.get("rank200_p95_ms"), lim["rank200_p95_ms"])
    cells["memory"] = size_at_most(m.get("memory_mb"), lim["memory_gb"] * 1000)
    cells["image"] = size_at_most(m.get("image_mb"), lim["image_gb"] * 1000)
    cells["train_seconds"] = at_most(m.get("train_seconds"), lim["train_seconds"]) if kind in TRAIN_KINDS else NOT_APPLICABLE
    cells["leak"] = at_most(m.get("leak_overlap"), 0)
    return cells


def verdict(cells):
    if FAIL in cells.values():
        return "failed", 1
    if NOT_MEASURED in cells.values():
        return "held", 2
    return "passed", 0


def base_of(report, devset_sha):
    """현행 판의 eval_report.json → 견줄 값. 다른 비교 묶음으로 잰 값과는 견주지 않음"""
    if report.get("devset_sha") != devset_sha:
        raise MeasureError("현행 판의 값이 다른 비교 묶음으로 잰 것임")
    return ({"miss10": report.get("miss10"), "lo": report.get("miss10_lo"), "hi": report.get("miss10_hi")},
            report.get("domain_json") or {})


def base_orders(ranks, champion, dev, devset_sha):
    """현행 판이 매긴 순서들. 같은 비교 묶음을, 현행 판의 보고서에 적힌 그 모델이 푼 것만 받음"""
    if ranks.get("devset_sha") != devset_sha:
        raise MeasureError("현행 판의 순서가 다른 비교 묶음의 것임")
    if not ranks.get("model_version") or ranks["model_version"] != champion.get("model_version"):
        raise MeasureError("순서를 매긴 판이 현행 판의 보고서와 다른 모델임")
    orders = ranks["orders"]
    if len(orders) != len(dev) or any(sorted(o) != list(range(len(e["candidates"]))) for o, e in zip(orders, dev)):
        raise MeasureError("현행 판의 순서가 비교 묶음과 맞지 않음")
    return orders


def champion_again(ranks, model_version, dev, gate):
    """현행 판의 보고서가 없을 때: 그 판이 방금 매긴 순서에서 견줄 칸만 같은 셈으로 다시 냄. 처음 잴 때와 같은 문제, 같은 모델이라 같은 값이 나옴"""
    rows = misses(dev, base_orders(ranks, {"model_version": model_version}, dev, gate["devset_sha256"]), gate["k"])
    whole = summary(rows, gate["bootstrap"])
    return {"devset_sha": gate["devset_sha256"], "model_version": model_version, "miss10": whole["miss10"], "miss10_lo": whole["lo"], "miss10_hi": whole["hi"],
            "domain_json": by_domain(rows, gate["rules"]["domains"], gate["bootstrap"])}


def run(a, token, calls=TIMED_CALLS, encoder=None):
    if a.kind == "baseline" and (a.champion or a.champion_model):  # 첫 판이라고 하면 ②·③을 건너뛰므로 잘못 부른 것을 막음
        raise MeasureError("첫 판인데 현행 판의 값이 들어옴")
    gate, gate_sha = read_gate(a.gate)
    card = json.loads(Path(a.card).read_text(encoding="utf-8"))
    mb = {k: None if v is None else v / 1e6 for k, v in (("memory_mb", a.memory_bytes), ("image_mb", a.image_bytes))}
    m = {**mb, "leak_overlap": card.get("leak_overlap"),
         "train_seconds": card.get("train_seconds") if a.kind in TRAIN_KINDS else None}
    reasons, health, old = [], {}, {}

    def attempt(step):
        """한 가지를 못 재도 나머지는 재어 남김"""
        try:
            step()
        except MeasureError as e:
            if str(e) not in reasons:
                reasons.append(str(e))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            reasons.append(f"재지 못함: {type(e).__name__}")

    def champion():
        if a.kind != "baseline":
            if a.champion:
                old.update(json.loads(Path(a.champion).read_text(encoding="utf-8")))
            elif a.champion_model and a.champion_ranks:
                old.update(champion_again(json.loads(Path(a.champion_ranks).read_text(encoding="utf-8")), a.champion_model, read_devset(a.devset, gate["devset_sha256"]), gate))
            else:
                raise MeasureError(a.champion_trouble or "현행 판의 값이 없음")
            m["champion"], m["champion_domain"] = base_of(old, gate["devset_sha256"])

    def measure():
        dev = read_devset(a.devset, gate["devset_sha256"])
        boot, k = gate["bootstrap"], gate["k"]
        enc = encoder
        if enc is None:
            from app.encoder import E5Small
            enc = E5Small(a.encoder)
        base = {"random": random_misses(dev, k), "used_by_similar_10": misses(dev, simple_orders(dev, read_pairs(a.pairs, card), enc), k)}
        chosen = gate["rules"]["simple_rule"]
        m["simple"] = summary(base[chosen], boot)
        client = Client(a.url, token)
        health.update(client.call("/health"))
        if health.get("model_version") != card["model_version"]:
            raise MeasureError("떠 있는 후보의 모델 판이 카드와 다름")
        said = []
        orders = rank_devset(client, dev, said)
        m["calibration"], m["answers"] = calibration(dev, said), answers(said)
        got = misses(dev, orders, k)
        m["mine"] = summary(got, boot)
        for name, rows in base.items():
            diff = [a - b for a, b in zip(by_group(got), by_group(rows), strict=True)]
            lo, hi = bootstrap_ci(diff, boot["n"], boot["seed"], boot["interval"])
            m.setdefault("baselines", {})[name] = {**summary(rows, boot), "diff": {"mean": sum(diff) / len(diff), "lo": lo, "hi": hi}}
        m["simple_diff"] = m["baselines"][chosen]["diff"]
        m["extras"] = mean_extras(dev, orders, k)
        m["domain"] = by_domain(got, gate["rules"]["domains"], boot)
        m["slices"] = slices(dev, got, None, gate["rules"], boot)
        m["p95_ms"] = p95_ms(client, dev, calls)
        if a.kind != "baseline":
            attempt(lambda: compare_slices(dev, got, k, boot))
        attempt(lambda: m.update(rank200_p95_ms=rank200_p95_ms(client, dev, read_pairs(a.pairs, card))))

    def unseen():
        if not a.unseen:
            raise MeasureError("처음 보는 분야를 푼 기록이 없음")
        m["unseen"] = unseen_domains(json.loads(Path(a.unseen).read_text(encoding="utf-8")), gate["bootstrap"])

    def compare_slices(dev, got, k, boot):
        if not a.champion_ranks:
            raise MeasureError(a.champion_trouble or "현행 판이 매긴 순서가 없음")
        if not old:  # 까닭은 champion 이 이미 적음
            return
        ranks = json.loads(Path(a.champion_ranks).read_text(encoding="utf-8"))
        m["slices"] = slices(dev, got, misses(dev, base_orders(ranks, old, dev, gate["devset_sha256"]), k), gate["rules"], boot)
    attempt(champion)
    if a.kind in TRAIN_KINDS and a.kind != "baseline":
        attempt(unseen)
    attempt(measure)
    cells = judge(gate, a.kind, m)
    result, code = verdict(cells)
    reasons += [f"{CELL_NAMES[name]}: {STATE_WORDS[state]}" for name, state in cells.items() if state in STATE_WORDS]
    fails, warns = slice_notes(gate["rules"], m.get("slices"))
    for _, s in named_slices(gate["rules"], m.get("slices")):
        if s:
            s["state"] = NOT_APPLICABLE if a.kind == "baseline" else slice_result(gate["rules"], s)
    if cells["unseen"] == FAIL:
        d = m["unseen"]["diff"]
        reasons.append(f"처음 보는 분야의 recall 이 현행 판보다 {100 * d['mean']:+.1f}%포인트({100 * d['lo']:+.1f}~{100 * d['hi']:+.1f}), 여유 {100 * gate['rules']['unseen_margin']:g}%포인트를 넘음")
    reasons += fails + [f"경고: {w}" for w in warns]

    def flat(prefix, d):
        d = d or {}
        return {f"{prefix}miss10": d.get("miss10"), f"{prefix}lo": d.get("lo"), f"{prefix}hi": d.get("hi")}
    mine = m.get("mine") or {}
    report = {"kind": a.kind, "stage_reached": "evaluate", "verdict": result, "exit_code": code, "cells": cells, "reasons": reasons,
              "gate_spec_sha": gate_sha, "devset_sha": gate["devset_sha256"], "data_hash": card.get("data_hash"),
              "version": health.get("version"), "model_version": card.get("model_version"), "model_sha256": card.get("model_sha256"),
              "miss10": mine.get("miss10"), "miss10_lo": mine.get("lo"), "miss10_hi": mine.get("hi"),
              "metric": gate["metric"], "k": gate["k"], "min_recall": gate["rules"]["min_recall_at_k"], "recall": 1 - mine["miss10"] if mine else None,
              "simple_rule": gate["rules"]["simple_rule"], "simple_diff": m.get("simple_diff"), "baselines": m.get("baselines"), "extras": m.get("extras"),
              "calibration": m.get("calibration"), "answers": m.get("answers"),
              **flat("random_", m.get("simple")), **flat("champion_", m.get("champion")), "domain_json": m.get("domain"),
              "slices": m.get("slices"), "slice_interval": gate["rules"]["slice_interval"], "warnings": warns,
              "unseen": m.get("unseen"), "unseen_margin": gate["rules"]["unseen_margin"],
              "p95_ms": m.get("p95_ms"), "rank200_p95_ms": m.get("rank200_p95_ms"), **mb, "train_seconds": m["train_seconds"], "leak_overlap": m["leak_overlap"]}
    return report


def parse(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", required=True)
    ap.add_argument("--devset", required=True)
    ap.add_argument("--pairs", required=True, help="같은 자료 판의 학습 짝. 단순 규칙이 쓴 기록으로 봄")
    ap.add_argument("--encoder", default="/srv/encoder")
    ap.add_argument("--card", required=True)
    ap.add_argument("--kind", required=True, choices=KINDS)
    ap.add_argument("--champion", help="현행 판의 eval_report.json(첫 판이 아니면 필요)")
    ap.add_argument("--champion-model", help="현행 판의 모델 판. 보고서가 지워졌을 때 --champion 대신 주면 --champion-ranks 로 다시 셈")
    ap.add_argument("--champion-trouble", help="현행 판을 재지 못한 까닭과 할 일. 화면에 보임")
    ap.add_argument("--champion-ranks", help="현행 판이 같은 비교 묶음에 매긴 순서(evaluate.py ranks 가 만든 것. 첫 판이 아니면 필요)")
    ap.add_argument("--unseen", help="unseen.py 가 남긴 것(다시 학습한 판만. 첫 판이 아니면 필요)")
    ap.add_argument("--memory-bytes", type=int)
    ap.add_argument("--image-bytes", type=int)
    ap.add_argument("--gate", default=str(Path(__file__).with_name("gate.yaml")))
    ap.add_argument("--out", required=True)
    return ap.parse_args(argv)


def ranks_main(argv):
    """떠 있는 현행 판이 비교 묶음에 매긴 순서를 남김. 후보의 자리 번호만 적고 글은 적지 않음"""
    ap = argparse.ArgumentParser(prog="evaluate.py ranks")
    for x in ("--url", "--devset", "--out"):
        ap.add_argument(x, required=True)
    ap.add_argument("--gate", default=str(Path(__file__).with_name("gate.yaml")))
    a = ap.parse_args(argv)
    try:
        sha = read_gate(a.gate)[0]["devset_sha256"]
        client = Client(a.url, os.environ["FOGMAP_JUDGE_TOKEN"])
        health, said = client.call("/health"), []
        got = {"devset_sha": sha, "model_version": health.get("model_version"), "data_hash": health.get("data_hash"),
               "orders": rank_devset(client, read_devset(a.devset, sha), said), "answers": answers(said)}
    except Exception as e:
        print("현행 판의 순서를 재지 못함:", str(e) if isinstance(e, MeasureError) else type(e).__name__)
        return 2
    Path(a.out).write_text(json.dumps(got), encoding="utf-8")
    return 0


def main(argv=None, encoder=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["ranks"]:
        return ranks_main(argv[1:])
    a = parse(argv)
    try:
        report = run(a, os.environ["FOGMAP_JUDGE_TOKEN"], encoder=encoder)
    except Exception as e:  # 파이썬 기본 끝 코드 1 은 '탈락'이라 오류는 모두 2 로
        why = str(e) if isinstance(e, MeasureError) else type(e).__name__
        report = {"kind": a.kind, "stage_reached": "evaluate", "verdict": "held", "exit_code": 2, "cells": {}, "reasons": [why]}
    Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print({0: "통과", 1: "탈락", 2: "보류"}[report["exit_code"]] + "".join(f"\n- {r}" for r in report["reasons"]))
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
