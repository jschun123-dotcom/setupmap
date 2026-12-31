"""판정 모델 자료 판(묶음) 만들기·검사 (#239, service/specs/001-fogmap-web-service research.md R-19·R-20, data-model.md 7절).

자료 판 폴더 `<incoming 아래>/<hash8>/`:
  pairs.jsonl       학습 짝(비교 묶음·제외 목록과 겹치는 줄을 뺀 것, 네 라벨 label4 붙임)
  devset.jsonl      동결 비교 묶음(#216 다듬기 묶음과 같은 꼴)
  exclude_ids.json  학습 제외 목록: 출처 다섯마다 상태·건수·sha256·ids (정답은 없음)
  MANIFEST.json     파일마다 sha256·건수, 라벨 분포, 중복 제거 수, 넣은 자료의 sha256. data_hash 의 앞 8자가 폴더 이름

  python -m fogmap.judge_pack build --pairs P --repos R1 R2 --devset D --eval-repos 주소목록 --out incoming/judge-data
  python -m fogmap.judge_pack check incoming/judge-data/<hash8> [--devset-sha 해시]
  python -m fogmap.judge_pack rank incoming/judge-data/<hash8> [--embed-cache C]      # 놓침@10 다시 재기
  python -m fogmap.judge_pack answer-ids --answers 정답파일... --out 목록.txt           # 정답 목록을 볼 수 있는 총괄만

- 같은 입력이면 어느 컴퓨터에서든 같은 바이트: 줄바꿈은 LF, 만든 시각·경로는 적지 않음
- ids: GitHub 저장소는 `소유자/이름`(소문자, 짝의 repo 칸과 바로 견줄 수 있음), 그 밖 주소는 `https://…`
- 상태: ready(목록 있음) · confirmed_empty(없다고 사람이 확인, 확인자 기록) · missing(준비 안 됨, 또는 주소를 못 찾은 줄이 있음)
- 끝 코드(contracts/judge-api.md 와 같음): 0 통과 · 1 학습 줄이 제외 목록·비교 묶음과 겹치거나 비교 묶음이 다른 제외 목록과 겹침 · 2 제외 목록 미준비, 해시 불일치, 실행 오류
- 화면에는 건수와 해시만 냄(결정 032: 저장소 이름은 옮기지 않음)
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

from fogmap import judge_compare as jc
from fogmap import public_extras as px
from fogmap import public_pairs as pp

SOURCES = ("final_test", "devset", "hand_labels", "eval_repos", "human_eval")
FILES = ("pairs.jsonl", "devset.jsonl", "exclude_ids.json")
TITLE_RE = re.compile(r"논문 「(.+?)」|\(논문: (.+)\)")
OK, LEAK, HELD = 0, 1, 2


class PackError(Exception):
    pass


# ---------- 바이트와 해시 ----------

def _sha(data):
    return hashlib.sha256(data).hexdigest()


def rows_bytes(rows):
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows).encode("utf-8")


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode("utf-8")


def ids_sha(ids):
    return _sha("".join(i + "\n" for i in sorted(ids)).encode("utf-8"))


def data_hash(file_shas):
    """자료 판 해시: 파일 이름과 sha256 을 이름 순으로 이은 글의 sha256"""
    return _sha("".join(f"{n} {file_shas[n]}\n" for n in sorted(file_shas)).encode("utf-8"))


# ---------- 제외 목록 ----------

def to_id(url):
    """주소나 '소유자/이름' → 제외 목록 id. 빈 글이면 None"""
    u = (url or "").strip()
    if not u:
        return None
    k = pp.repo_key(u)
    if k:
        return k
    if "://" not in u and re.fullmatch(r"[\w.-]+/[\w.-]+", u):
        return u.lower()
    full = "https://" + pp.norm_url(u)  # 스킴 없이 적힌 github.com/소유자/이름 도 저장소로
    return pp.repo_key(full) or full


def read_ids(path):
    """한 줄에 주소 하나(pp.load_block 과 같은 꼴: 첫 낱말, # 줄·빈 줄 무시) → id 모음"""
    lines = [s.split()[0] for s in Path(path).read_text(encoding="utf-8").splitlines()
             if s.strip() and not s.strip().startswith("#")]
    return {to_id(x) for x in lines}


def block_of(ids):
    """id 모음 → pp.is_blocked 가 읽는 (저장소 키, 그 밖 주소)"""
    return {i for i in ids if "://" not in i}, {pp.norm_url(i) for i in ids if "://" in i}


def _address(text):
    """글이 주소 하나거나 '소유자/이름'이면 id, 아니면 None"""
    t = (text or "").strip()
    return to_id(t) if re.fullmatch(r"https?://\S+|[\w.-]+/[\w.-]+", t) else None


def hand_label_ids(label_rows, hand_rows, record_of=lambda task, run_dir: []):
    """손 라벨을 붙인 후보의 주소. 돌려줌: (id 모음, 주소 없음이 기록된 수, 주소를 못 찾은 수)
    라벨 줄에 주소가 없으면 조사 기록(record_of → 사건들)의 후보 사건에서 찾음: 출처 칸 속 주소, 또는 메모의 '주소 없음'.
    손 라벨이 가리키는 쌍이 없으면 멈춤"""
    src = {(r["task"], r["run_dir"], r["item"]): r.get("source") for r in label_rows}
    out, no_address, unresolved = set(), 0, 0
    for h in hand_rows:
        k = (h["task"], h["run_dir"], h["item"])
        if k not in src:
            raise PackError("손 라벨이 가리키는 쌍이 라벨 파일에 없음")
        found = {_address(src[k])} - {None}
        if not found:
            events = [e for e in record_of(k[0], k[1]) if e.get("item") == k[2] and e.get("step") in ("collect", "rescue")]
            found = {to_id(u) for e in events for u in re.findall(r"https?://[^\s)>,;]+", e.get("source") or "")}
            if not found and any("주소 없음" in (e.get("note") or "") for e in events):
                no_address += 1
                continue
        out |= found
        unresolved += not found
    return out, no_address, unresolved


def source_entry(ids=None, confirmed_by=None, no_address=0, unresolved=0):
    """출처 한 칸. ids None = 준비 안 됨. 빈 목록은 확인자가 있을 때만 confirmed_empty, 없으면 missing.
    주소를 못 찾은 것(unresolved)이 하나라도 있으면 목록이 있어도 missing. no_address 는 원래 주소가 없다고 기록된 수"""
    ids = sorted(ids or ())
    if (ids or unresolved) and confirmed_by:
        raise PackError("목록이 있는 출처를 '없음'으로 확인할 수 없음")
    e = {"count": len(ids), "repos": sum("://" not in i for i in ids), "sha256": ids_sha(ids), "ids": ids,
         "no_address": no_address, "unresolved": unresolved}
    e["status"] = status_of(ids, unresolved, confirmed_by)
    if confirmed_by:
        e["confirmed_by"] = confirmed_by
    return e


def status_of(ids, unresolved, confirmed_by):
    if unresolved:
        return "missing"
    return "ready" if ids else ("confirmed_empty" if confirmed_by else "missing")


def answer_ids(data):
    """정답 파일에서 평가 과제의 저장소·원문 주소만: block_urls 와, block_urls 가 있는 객체(과제)의 source.
    정답 항목의 주소는 block_urls 에 든 것 말고는 모으지 않음"""
    out = set()

    def strings(v):
        return [v] if isinstance(v, str) else [x for x in v if isinstance(x, str)] if isinstance(v, list) else []

    def walk(x):
        if isinstance(x, dict):
            if "block_urls" in x:
                out.update(to_id(u.split()[0]) for u in strings(x["block_urls"]) if u.strip())
                out.update(to_id(u) for s in strings(x.get("source")) for u in re.findall(r"https?://[^\s)>,;]+", s))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(data)
    return out - {None}


# ---------- 겹침 ----------

def paper_title(purpose):
    """목적 문장 속 논문 제목(견주기용으로 소문자 낱말만). 없으면 None"""
    m = TITLE_RE.search(purpose or "")
    if not m:
        return None
    return " ".join(re.findall(r"\w+", (m.group(1) or m.group(2)).lower())) or None


ADDR_RE = re.compile(r"(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}/[!-~]+", re.I)


def addresses(text):
    """글 속 주소. 스킴 없는 주소와, 한글·괄호·따옴표가 바로 붙은 주소도 떼어 냄"""
    found = px.URL_RE.findall(text or "") + [re.split(r"[()<>\"'\]]", u)[0] for u in ADDR_RE.findall(text or "")]
    return {(u if "://" in u else "https://" + u).rstrip(").,;:") for u in found}


def leak_reason(row, block, dev_block, dev_repos, dev_purposes, dev_titles):
    """학습 짝 한 줄이 겹치는 까닭(없으면 None)"""
    repo = row["repo"].lower()
    if repo in dev_repos:
        return "devset_repo"
    if pp.is_blocked(f"https://github.com/{repo}", block):
        return "excluded_repo"
    for part in ("candidate", "purpose"):
        urls = addresses(row[part])
        if any(pp.is_blocked(u, block) for u in urls):
            return f"excluded_{part}"
        if any(pp.is_blocked(u, dev_block) for u in urls):
            return "devset_candidate" if part == "candidate" else "devset_purpose"
    if row["purpose"] in dev_purposes:
        return "devset_purpose"
    if paper_title(row["purpose"]) in dev_titles:
        return "devset_paper"
    return None


def split_leaks(rows, exclude, dev):
    """(겹치지 않는 줄, {까닭: 줄 수}, {까닭: 저장소 수})"""
    ids = {i for s, e in exclude["sources"].items() if s != "devset" for i in e["ids"]}
    block = block_of(ids)
    dev_repos = {e["repo"].lower() for e in dev} | set(exclude["sources"]["devset"]["ids"])
    purposes = {e["purpose"] for e in dev}
    titles = {paper_title(p) for p in purposes} - {None}
    keep, n, repos = [], {}, {}
    for r in rows:
        why = leak_reason(r, block, (dev_repos, set()), dev_repos, purposes, titles)
        if why is None:
            keep.append(r)
        else:
            n[why] = n.get(why, 0) + 1
            repos.setdefault(why, set()).add(r["repo"].lower())
    return keep, n, {k: len(v) for k, v in repos.items()}


def devset_hits(exclude, dev):
    """비교 묶음 저장소가 다른 출처의 제외 목록에도 든 수: {출처: 저장소 수}. 겹치면 비교 묶음으로 방식을 고를 때 그 평가가 샘"""
    out = {}
    for s, e in exclude["sources"].items():
        block = block_of(e["ids"])
        n = 0 if s == "devset" else sum(pp.is_blocked(f"https://github.com/{x['repo']}", block) for x in dev)
        if n:
            out[s] = n
    return out


# ---------- 만들기 ----------

def label_clash(rows):
    """두 정답 칸(label, label4)이 어긋난 줄 번호(1부터). 확정 짝은 label 1 과 '실제로 씀'이 꼭 같아야 하고,
    근거가 약한 양성(sure 0)은 '모름'이 맞지만 label 0 인데 '실제로 씀'이면 언제나 어긋난 것"""
    return [i for i, r in enumerate(rows, 1)
            if (r["label4"] == "used") != (r["label"] == 1) and (r["label"] == 0 or r.get("sure", 1) == 1)]


def build(rows, repo_keyword, dev, sources, inputs=None):
    """돌려줌: ({파일 이름: 바이트}, MANIFEST). sources: {출처: source_entry}(devset 은 여기서 채움), inputs: {이름: sha256}"""
    unknown = set(sources) - set(SOURCES)
    if unknown or "devset" in sources:
        raise PackError("모르는 출처이거나, devset 은 비교 묶음에서 저절로 채워짐")
    if not dev:
        raise PackError("비교 묶음이 비었음")
    dev_ids = {e["repo"].lower() for e in dev}
    exclude = {"sources": {s: sources.get(s) or source_entry() for s in SOURCES}}
    exclude["sources"]["devset"] = source_entry(dev_ids)
    hits = devset_hits(exclude, dev)
    if hits:
        raise PackError("비교 묶음 저장소가 다른 제외 목록에도 있음: " + ", ".join(f"{k} {v}" for k, v in hits.items()))
    seen, uniq = set(), []
    for r in rows:
        k = (r["repo"].lower(), r["candidate"], r["label"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    train, dropped, dropped_repos = split_leaks(uniq, exclude, dev)
    if not train:
        raise PackError("학습 짝이 남지 않음")
    # 네 라벨은 남은 학습 짝만으로 매김: 뺀 저장소의 쓰임이 라벨로 새지 않게
    train = jc.add_labels4(train, jc.LabelIndex(train, repo_keyword))
    if clash := label_clash(train):
        raise PackError(f"두 정답 칸(label, label4)이 어긋난 학습 줄 {len(clash)}건, 첫 줄 {clash[0]}")
    files = {"pairs.jsonl": rows_bytes(train), "devset.jsonl": rows_bytes(dev), "exclude_ids.json": json_bytes(exclude)}
    shas = {n: _sha(b) for n, b in files.items()}
    dev_labels = {k: 0 for k in jc.LABELS4}
    for e in dev:
        for c in e["candidates"]:
            dev_labels[c["label4"]] += 1
    manifest = {
        "data_hash": data_hash(shas),
        "files": {"pairs.jsonl": {"sha256": shas["pairs.jsonl"], "count": len(train), "repos": len({r["repo"] for r in train}),
                                  "labels4": jc.label_counts(train)},
                  "devset.jsonl": {"sha256": shas["devset.jsonl"], "count": len(dev),
                                   "candidates": sum(len(e["candidates"]) for e in dev), "labels4": dev_labels},
                  "exclude_ids.json": {"sha256": shas["exclude_ids.json"],
                                       "count": sum(e["count"] for e in exclude["sources"].values()),
                                       "sources": {s: {k: e[k] for k in ("status", "count", "repos", "sha256", "no_address", "unresolved")}
                                                   for s, e in exclude["sources"].items()}}},
        "input_pairs": len(rows), "duplicates_removed": len(rows) - len(uniq),
        "dropped_pairs": dropped, "dropped_repos": dropped_repos, "inputs": inputs or {}}
    return files, manifest


def check_out(path):
    """출력은 git 저장소 바로 아래 incoming/ 안만(커밋하지 않는 폴더)"""
    p = Path(path).resolve()
    if not any(a.name == "incoming" and (a.parent / ".git").exists() for a in p.parents):
        raise PackError("출력은 저장소의 incoming/ 아래만(모은 자료는 커밋하지 않음)")
    return p


def write_pack(files, manifest, out):
    """out/<hash8>/ 에 씀. 판 폴더는 고치지 않음: 이미 있으면 바이트가 같은지만 봄"""
    d = Path(out) / manifest["data_hash"][:8]
    every = dict(files, **{"MANIFEST.json": json_bytes(manifest)})
    if d.exists():
        if any(not (d / n).is_file() or (d / n).read_bytes() != b for n, b in every.items()):
            raise PackError(f"{d.name} 폴더가 이미 있고 내용이 다름(판 폴더는 고치지 않음)")
        return d, False
    tmp = Path(out) / f".{d.name}.tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    for n, b in every.items():
        (tmp / n).write_bytes(b)
    tmp.rename(d)
    return d, True


# ---------- 검사 ----------

def load_pack(folder):
    """돌려줌: (MANIFEST, 학습 짝, 비교 묶음, 제외 목록). 파일이 없거나 해시·건수가 다르면 PackError"""
    d = Path(folder)
    try:
        raw = {n: (d / n).read_bytes() for n in FILES}
        man = json.loads((d / "MANIFEST.json").read_text(encoding="utf-8"))
        shas = {n: _sha(b) for n, b in raw.items()}
        for n in FILES:
            if man["files"][n]["sha256"] != shas[n]:
                raise PackError(f"{n} 의 sha256 이 MANIFEST 와 다름")
        if man["data_hash"] != data_hash(shas) or d.resolve().name != man["data_hash"][:8]:
            raise PackError("자료 판 해시나 폴더 이름이 파일과 다름")
        pairs, dev = ([json.loads(x) for x in raw[n].decode("utf-8").splitlines()] for n in FILES[:2])
        exclude = json.loads(raw["exclude_ids.json"])
        if set(exclude["sources"]) != set(SOURCES):
            raise PackError("제외 목록 출처가 다섯이 아님")
        for s, e in exclude["sources"].items():
            if e["count"] != len(e["ids"]) or e["sha256"] != ids_sha(e["ids"]) \
                    or e["status"] != status_of(e["ids"], e["unresolved"], e.get("confirmed_by")):
                raise PackError(f"제외 목록 {s} 의 상태·건수·sha256 이 목록과 맞지 않음")
        if exclude["sources"]["devset"]["ids"] != sorted({e["repo"].lower() for e in dev}):
            raise PackError("제외 목록 devset 이 비교 묶음의 저장소와 다름")
        if man["files"]["pairs.jsonl"]["count"] != len(pairs) or man["files"]["devset.jsonl"]["count"] != len(dev):
            raise PackError("건수가 MANIFEST 와 다름")
        if not pairs or not dev:
            raise PackError("학습 짝이나 비교 묶음이 비었음")
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise PackError(f"자료 판을 못 읽음({type(e).__name__})") from e
    return man, pairs, dev, exclude


def check(folder, devset_sha=None):
    """돌려줌: (끝 코드, 까닭 목록). 겹침이 미준비보다 먼저(어긴 칸이 있으면 탈락, data-model.md 4-1절)"""
    try:
        man, pairs, dev, exclude = load_pack(folder)
    except PackError as e:
        return HELD, [str(e)]
    if devset_sha and man["files"]["devset.jsonl"]["sha256"] != devset_sha:
        return HELD, ["비교 묶음 sha256 이 고정한 값과 다름"]
    hits = devset_hits(exclude, dev)
    if hits:
        return LEAK, ["비교 묶음 저장소가 다른 제외 목록에도 있음: " + ", ".join(f"{k} {v}" for k, v in sorted(hits.items()))]
    _, n, _ = split_leaks(pairs, exclude, dev)
    if n:
        return LEAK, [f"학습 줄 겹침 {sum(n.values())}건: " + ", ".join(f"{k} {v}" for k, v in sorted(n.items()))]
    miss = [s for s in SOURCES if exclude["sources"][s]["status"] == "missing"]
    if miss:
        return HELD, ["제외 목록 준비 안 됨: " + ", ".join(miss)]
    return OK, []


# ---------- 실행 ----------

def _confirm(items):
    out = {}
    for x in items or []:
        s, _, who = x.partition("=")
        if s not in ("final_test", "human_eval") or not who.strip():
            raise PackError("--confirm-empty 는 final_test=확인자 또는 human_eval=확인자")
        out[s] = who.strip()
    return out


def _build_cmd(a):
    from fogmap import judge_baseline as jb
    out = check_out(a.out)
    confirm = _confirm(a.confirm_empty)
    used_records = {}

    def record_of(task, run_dir):
        p = Path(a.runs) / task / run_dir / "record.jsonl"
        if p.is_file():
            used_records[f"{task}/{run_dir}"] = jb.file_sha256(p)
            return jc._read_jsonl(p)
        return []
    hand, no_address, unresolved = hand_label_ids(jc._read_jsonl(a.labels), jc._read_jsonl(a.hand), record_of)
    sources = {"eval_repos": source_entry(read_ids(a.eval_repos)),
               "hand_labels": source_entry(hand, no_address=no_address, unresolved=unresolved)}
    for s, path in (("final_test", a.final_test_ids), ("human_eval", a.human_eval_ids)):
        sources[s] = source_entry(read_ids(path) if path else None, confirm.get(s))
    inputs = {"pairs": a.pairs, "devset": a.devset, "eval_repos": a.eval_repos, "labels": a.labels, "hand_labels": a.hand,
              "final_test_ids": a.final_test_ids, "human_eval_ids": a.human_eval_ids}
    shas = {k: jb.file_sha256(v) for k, v in inputs.items() if v}
    shas["repos"] = [jb.file_sha256(p) for p in a.repos]
    shas["hand_records"] = used_records
    files, man = build(jc._read_jsonl(a.pairs), jc.repo_keywords(a.repos), jc._read_jsonl(a.devset), sources, shas)
    if a.devset_sha and man["files"]["devset.jsonl"]["sha256"] != a.devset_sha:
        raise PackError("비교 묶음 sha256 이 고정한 값과 다름")
    d, new = write_pack(files, man, out)
    print(("만듦: " if new else "이미 있고 같음: ") + d.name)
    print(json.dumps({k: v for k, v in man.items() if k != "inputs"}, ensure_ascii=False, indent=1))
    return OK


def _rank_cmd(a):
    code, why = check(a.folder)
    if code == LEAK:
        print("겹침이 있어 재지 않음: " + "; ".join(why), file=sys.stderr)
        return code
    man, pairs, dev, _ = load_pack(a.folder)  # 깨진 판이면 여기서 멈춤. 제외 목록 미준비는 비교용이라 잼
    learner, sec = jc._train_judge(pairs, True, a.embed_cache)
    res = {"judge4": jc.summarize(dev, jc.rank_by_scores(dev, jc.judge_scorer(learner))),
           "random": jc.summarize(dev, jc.rank_random(dev))}
    print(f"자료 판 {man['data_hash'][:8]}, 학습 짝 {len(pairs)}, 학습 {sec}초")
    for m, s in res.items():
        print(f"{jc.METHOD_KO[m]}: 놓침@5 {s['miss'][5]:.3f} · 놓침@10 {s['miss'][10]:.3f} · 95% 구간 {s['ci'][0]:.3f}~{s['ci'][1]:.3f}")
    return OK


def _answer_ids_cmd(a):
    out, ids = check_out(a.out), set()
    for i, p in enumerate(a.answers, 1):
        got = answer_ids(json.loads(Path(p).read_text(encoding="utf-8")))
        if not got:
            raise PackError(f"{i}번째 정답 파일에서 block_urls 를 못 찾음")
        ids |= got
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes("".join(i + "\n" for i in sorted(ids)).encode("utf-8"))
    print(f"정답 파일 {len(a.answers)}개 → 주소 {len(ids)}(저장소 {len(block_of(ids)[0])}), sha256 {ids_sha(ids)}")
    return OK


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_pack", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="자료 판 만들기")
    b.add_argument("--pairs", required=True)
    b.add_argument("--repos", nargs="+", required=True, help="찾기 낱말이 든 저장소 파일들")
    b.add_argument("--devset", required=True, help="비교 묶음(judge_compare 가 만든 devset.jsonl)")
    b.add_argument("--devset-sha", help="동결한 비교 묶음 sha256(다르면 멈춤)")
    b.add_argument("--eval-repos", required=True, help="평가 과제 주소 목록")
    b.add_argument("--labels", default="eval/labels/labels.jsonl")
    b.add_argument("--hand", default="eval/labels/hand_labels.jsonl")
    b.add_argument("--runs", default="eval/runs", help="조사 기록 폴더(손 라벨 줄에 주소가 없을 때 찾는 곳)")
    b.add_argument("--final-test-ids", help="answer-ids 가 만든 목록. 없으면 missing")
    b.add_argument("--human-eval-ids", help="평가 표시가 붙은 사람 답의 주소 목록. 없으면 missing")
    b.add_argument("--confirm-empty", action="append", metavar="출처=확인자", help="사람이 없다고 확인한 출처")
    b.add_argument("--out", required=True)
    c = sub.add_parser("check", help="해시·건수·겹침·제외 목록 상태 검사")
    c.add_argument("folder")
    c.add_argument("--devset-sha")
    r = sub.add_parser("rank", help="이 판으로 학습해 비교 묶음 놓침을 잼(#216 네 라벨 방식)")
    r.add_argument("folder")
    r.add_argument("--embed-cache")
    f = sub.add_parser("answer-ids", help="정답 파일에서 과제 주소만 모음(총괄만 실행)")
    f.add_argument("--answers", nargs="+", required=True)
    f.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            code, why = check(a.folder, a.devset_sha)
            print({OK: "통과", LEAK: "탈락", HELD: "보류"}[code] + ("" if not why else ": " + "; ".join(why)))
            return code
        return {"build": _build_cmd, "rank": _rank_cmd, "answer-ids": _answer_ids_cmd}[a.cmd](a)
    except (PackError, jc.CompareError, OSError, ValueError, KeyError) as e:
        msg = str(e) if isinstance(e, (PackError, jc.CompareError)) else type(e).__name__
        print(f"멈춤: {msg}", file=sys.stderr)
        return HELD


if __name__ == "__main__":
    sys.exit(main())
