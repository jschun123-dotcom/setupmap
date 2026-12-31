"""웹에서 저장한 학습 자료를 바탕 자료 판에 합쳐 새 자료 판의 폴더를 만든다 (이슈 #582 단계 2). 표준 라이브러리만 쓴다. CI 의 judge_ci.py 가 부른다.

- 바탕 판의 줄은 바이트 그대로 두고 뒤에 더한다. 시험 묶음과 제외 목록도 바이트째 옮긴다(글을 읽지 않는다)
- 올린 파일에 없는 칸은 여기서 만든다: 라벨, 연구와 그룹과 묶음 번호, 도메인, 안 쓴 것, 후보의 설명, 너무 흔한 것
- 안 쓴 것이 없어도 학습은 조용히 돌고 뒤의 점검도 잡지 못했다(시험 T1). 그래서 합친 뒤 '안 쓴 것이 비었나'를 보고 비었으면 멈춘다
- 증강한 줄(출처 뒤의 #augment-…)은 같은 저장소의 다른 질문이 된다. 그룹과 묶음은 바탕 줄과 같아 나눔이 새지 않고, 쓰인 수에는 세지 않는다
- 같은 자료면 늘 같은 해시가 나온다. 오류 글에는 건수만 적는다(출처와 이름은 적지 않음)
"""
import hashlib
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "judge"))
import prepare_exclude as px  # noqa: E402

KINDS = {"도구": "package", "방법": "method"}
WRONG, FOLDS, DOMAIN = {"package": 2.45, "method": 3.0}, 5, "other"  # 쓴 것 하나에 안 쓴 것 몇. 바탕 판의 비율(시험 T1)
OFTEN, FEW = 0.2, 20  # 올린 출처의 이만큼이 쓴 것은 너무 흔해 가르치지 않고 기록으로만 센다. 출처가 적으면 보지 않음


AUGMENT = re.compile(r"#(augment-(?:drop[123]|polite|line1))$")  # m18_training/rules.py 와 같은 표시


class MergeError(Exception):
    """합치지 못한 까닭"""


def flat(text):
    return " ".join(text.lower().split())


def short(text):
    return px.sha(text.encode())[:8]


def rows_hash(body, base_version, exam_sha):
    """웹이 저장할 때 적은 해시와 같은 셈(m18_training/rules.py 의 data_hash). 오는 길에 바뀌지 않았는지 본다"""
    return px.sha(f"base {base_version}\nexam {exam_sha}\nrows {px.sha(body.encode())}\n".encode())


def picked(rng, pool, n):
    """pool({이름: 쓰인 수})에서 쓰인 수에 비례해 겹치지 않게 n 개까지"""
    left, out = dict(sorted(pool.items())), []
    while left and len(out) < n:
        [one] = rng.choices(list(left), weights=list(left.values()))
        del left[one]
        out.append(one)
    return out


def added_pairs(rows, base, seed=0):
    """웹의 줄 → 학습 쌍의 줄. 안 쓴 것은 함께 올린 다른 출처가 쓴 것에서 먼저 뽑고, 모자라면 바탕 판의 연구가 쓴 것에서 채운다"""
    about, wide, spelled, known = {}, set(), {}, {k: Counter() for k in WRONG}
    for r in base:
        key = r["kind"], flat(r["candidate"])
        if r.get("about"):
            about.setdefault(key, r["about"])
        if r.get("only_record"):
            wide.add(key)
        elif r["label4"] == "used" and r["kind"] in known:
            known[r["kind"]][key[1]] += 1
            spelled.setdefault(key, r["candidate"])
    by, goal, split = {}, {}, set()
    for r in rows:
        repo = px.repo_key(r["source"])
        if repo is None or r["kind"] not in KINDS:
            raise MergeError("출처나 종류의 꼴이 정한 것과 다른 줄이 있음")
        made = m[1] if (m := AUGMENT.search(r["source"])) else ""
        if goal.setdefault((repo, made), flat(r["purpose"])) != flat(r["purpose"]):
            split.add(repo)
        by.setdefault((repo, made), {}).setdefault((KINDS[r["kind"]], flat(r["item_name"])), r)
    if split:  # 한 출처는 목적 글 하나. 하나로 합치면 다른 목적의 도구가 정답이 된다. 웹의 점검(rules.py 의 conflict)도 저장을 막는다
        raise MergeError(f"목적 글이 둘 이상인 출처 {len(split)}개")
    if {repo for repo, _ in by} & {r["repo"].lower() for r in base}:
        raise MergeError("바탕 판에 이미 든 출처가 있음")
    own = {}  # 저장소가 쓴 것 모두. 증강한 줄 몇을 빼도 바탕 줄이 쓴 것이 안 쓴 것으로 나오지 않게
    for (repo, _), mine in by.items():
        own.setdefault(repo, set()).update(mine)
    real = [mine for (_, made), mine in by.items() if not made]
    count = Counter(k for mine in real for k in mine)
    often = wide | {k for k, n in count.items() if len(real) >= FEW and n > OFTEN * len(real)}
    for mine in by.values():
        for key, r in mine.items():
            spelled.setdefault(key, r["item_name"])
    rng, out = random.Random(seed), []
    for (repo, made), mine in sorted(by.items()):
        first, group = mine[min(mine)], short("group:" + repo)
        same = {"paper": short("upload:" + repo + ("#" + made if made else "")), "repo": repo, "group": group, "fold": int(group, 16) % FOLDS, "domain": DOMAIN,
                "month": min(r["opened_on"] for r in mine.values())[:7], "purpose": first["purpose"], "sure": 1, **({"augment": made} if made else {})}

        def line(key, **more):
            return {**same, "kind": key[0], "candidate": spelled[key], "about": about.get(key, ""), **more}
        out += [line(key, label=1, label4="used", **({"only_record": True} if key in often else {})) for key in sorted(mine)]
        for kind, times in WRONG.items():
            want = round(times * sum(k[0] == kind and k not in often for k in mine))
            peers = {k[1]: n for k, n in count.items() if k[0] == kind and k not in own[repo] and k not in often}
            names = picked(rng, peers, want)
            if len(names) < want:
                rest = {n: c for n, c in known[kind].items() if (kind, n) not in own[repo] and (kind, n) not in often and n not in peers}
                names += picked(rng, rest, want - len(names))
            out += [line((kind, n), label=0, label4="unknown") for n in names]
    return out


def without_wrong(pairs):
    """가르치는 '쓴 것'은 있는데 '안 쓴 것'이 하나도 없는 질문(연구와 종류)의 수"""
    seen = {}
    for r in pairs:
        if not r.get("only_record"):
            seen.setdefault((r["paper"], r["kind"]), set()).add(r["label"])
    return sum(v == {1} for v in seen.values())


def merge(folder, body, out):
    """바탕 판의 폴더와 웹의 줄 → (새 판의 폴더, MANIFEST). 줄이 없으면(더한 것을 모두 뺀 판) 바탕 판과 같은 판이 된다"""
    folder, out = Path(folder), Path(out)
    man = json.loads((folder / "MANIFEST.json").read_text(encoding="utf-8"))
    raw = (folder / "pairs.jsonl").read_bytes()
    base, rows = [json.loads(x) for x in raw.decode("utf-8").splitlines()], [json.loads(x) for x in body.splitlines()]
    new = added_pairs(rows, base)
    if n := without_wrong(new):
        raise MergeError(f"안 쓴 것이 빈 질문 {n}개")
    if {r["paper"] for r in new} & {r["paper"] for r in base} or {r["group"] for r in new} & {r.get("group") for r in base}:
        raise MergeError("더한 줄의 번호가 바탕 판의 번호와 겹침")
    if new:
        raw = raw if raw.endswith(b"\n") else raw + b"\n"
        raw += "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in new).encode()
        shas = {n: man["files"][n]["sha256"] for n in px.FILES} | {"pairs.jsonl": hashlib.sha256(raw).hexdigest()}
        man = {**man, "data_hash": px.data_hash(shas), "from": man["data_hash"], "base_rows": len(base),  # 앞의 이만큼이 바탕에서 온 줄. 실제로 이은 것을 셈
               "files": {**man["files"], "pairs.jsonl": {"sha256": shas["pairs.jsonl"], "count": len(base) + len(new)}}}
    made = out / man["data_hash"][:8]
    made.mkdir(parents=True)
    (made / "pairs.jsonl").write_bytes(raw)
    for name in px.FILES:
        if name != "pairs.jsonl":
            (made / name).write_bytes((folder / name).read_bytes())
    (made / "MANIFEST.json").write_text(json.dumps(man, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return made, man
