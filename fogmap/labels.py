"""판정 모델 라벨 자료(이슈 #136, 결정 004·026): 조사 기록에서 (목적, 후보) 쌍을 뽑고 정답 목록으로 라벨을 붙임.

    python -m fogmap.labels pairs [--runs eval/runs] [--scores eval/scores] [--split-of 과제=다듬기용 ...] [--folds K] --out eval/labels/pairs.jsonl
    python -m fogmap.labels label eval/labels/pairs.jsonl --answers 과제=정답파일.json ... [--name-key 칸 ...] --out eval/labels/labels.jsonl [--summary 요약.md]
    python -m fogmap.labels summary eval/labels/labels.jsonl

쌍 뽑기(pairs)
- 조사 기록 <runs>/<과제>/<실행>/record.jsonl 이 있는 실행만. 답 글만 있는 실행(다른 도구)은 후보 줄이 없어 뺌
- 나눔: 점수 파일 <scores>/<과제>/*.json 의 split, 없으면 purpose.md 의 "나눔 제안: …" 또는 "쓰임: …" 줄. 정확히 "다듬기용"인 과제만.
  달멍(dalmeong)은 나눔과 상관없이 뺌(결정 026). 나눔을 모르는 과제는 빼고 알림. --split-of 로 나눔을 모르는 과제에만 값을 줄 수 있음(저장소 값과 다르면 멈춤)
- 한 줄 = 한 실행의 한 후보(PAIR_FIELDS). 후보는 collect·rescue 사건으로 들어온 item. 판정 칸: dropped(filter drop 또는 sample right-drop),
  read(read 사건 결과 read), useful(judge의 useful, 없으면 null), picked(pick picked → true, unpicked → false, 없으면 null), skipped(skip 사건)
- 과제째 나눔 꼬리표: group = 과제(GroupKFold용), fold = 뽑힌 과제를 이름 순으로 놓은 차례 % K (기본 K = 과제 수, 과제 하나씩 빼기)

라벨 붙이기(label) — 맞춤은 채점 방법(docs/research/기존서비스_비교_2026-12-16.md '방법' 절)을 기계로 옮긴 것
- 정답 파일: JSON. 항목 목록이 맨 위 목록이거나 items·answers·entries 칸에 있음. 항목은 객체
- 엄격 낱말: 항목의 이름 칸(NAME_KEYS + --name-key) 값. 여러 이름(묶은 항목)은 하나라도 맞으면 맞음.
  주소 꼴(http…)은 후보 주소가 그 주소와 같거나 그 아래면 맞음(스킴·호스트만 대소문자 무시, 경로·쿼리는 구분. github.com·gitlab.com의 소유자/이름은 무시), 그 밖은 후보 이름·주소에 낱말 단위로(대소문자 무시) 들어 있으면 맞음
- 느슨 낱말: 엄격 낱말(주소 아님)을 쪼갠 조각 가운데 영문·숫자 4자 이상 또는 한글 2자 이상, 흔한 낱말(STOP) 아님. 그리고 항목의 LOOSE_KEYS 값
- 라벨: 엄격 맞춤이 하나라도 → used, 느슨 맞춤만 → unknown(사람이 볼 것), 맞춤 없음 → unrelated
- 출력은 쌍 줄 + label, match(strict·loose·none), answer_index(맞은 정답 항목의 차례 번호, 이름은 싣지 않음)
- 이름 칸을 못 찾는 항목이 있으면 그 항목의 칸 이름만 보이고 멈춤(값은 보이지 않음)

요약(summary): 과제별·실행별 쌍 수와 라벨 수, used 비율. 정답 항목 이름은 없음.
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

TUNING = "다듬기용"
EXCLUDED = {"dalmeong": "달멍(결정 026, 스킬 고치기에 안 씀)"}
LABELS = ("used", "unrelated", "unknown")
PAIR_FIELDS = ("task", "group", "fold", "split", "purpose", "run_dir", "run", "tool", "model", "date",
               "item", "name", "source", "origin", "dropped", "read", "useful", "picked", "skipped")
LABEL_FIELDS = ("label", "match", "answer_index")
NAME_KEYS = ("name", "names", "alias", "aliases", "words", "url", "urls", "homepage", "이름")
LOOSE_KEYS = ("loose", "loose_words", "느슨")
LIST_KEYS = ("items", "answers", "entries")
STOP = {"data", "dataset", "datasets", "model", "models", "python", "learning", "deep", "machine", "open", "source",
        "library", "tool", "tools", "with", "from", "the", "and", "for", "api", "web", "code", "github", "paper",
        "데이터", "모델", "도구", "방법", "학습", "자료", "분석", "지표"}
WORD_EDGE = r"0-9A-Za-z가-힣"
URL_RE = re.compile(r"https?://\S+", re.I)


class LabelError(Exception):
    pass


# ---------- 쌍 뽑기 ----------

def _split_from_scores(task_dir):
    vals = set()
    for f in sorted(task_dir.glob("*.json")):
        s = json.loads(f.read_text(encoding="utf-8")).get("split")
        if s is not None:
            vals.add(s)
    if len(vals) > 1:
        raise LabelError(f"{task_dir}: 점수 파일끼리 나눔이 다름 {sorted(vals)}")
    return vals.pop() if vals else None


def _split_from_purpose(text):
    m = re.search(r"나눔 제안:\s*([^\s,]+)", text) or re.search(r"쓰임:\s*(\S+?)\s*과제", text)
    return m.group(1) if m else None


def _purpose_sentence(path):
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(">"):
            return line.lstrip(">").strip()
    raise LabelError(f"{path}: 목적 문장 줄(> …)이 없음")


def task_split(task, runs, scores, split_of):
    """(나눔, 어디서 읽었나). 모르면 (None, None)"""
    found = _split_from_scores(scores / task) if (scores / task).is_dir() else None
    where = "점수 파일" if found else None
    purpose = runs / task / "purpose.md"
    if found is None and purpose.exists():
        found = _split_from_purpose(purpose.read_text(encoding="utf-8"))
        where = "purpose.md" if found else None
    if task in split_of:
        if found is not None and found != split_of[task]:
            raise LabelError(f"{task}: --split-of {split_of[task]} 이 저장소의 나눔({where}: {found})과 다름")
        if found is None:
            return split_of[task], "--split-of"
    return found, where


def _is_url(w):
    """주소 꼴(http…)인지. 스킴 대소문자 무시(HTTPS:// 도 주소)"""
    return str(w or "").lower().startswith("http")


def _url_in(text):
    m = URL_RE.search(text or "")
    return m.group(0).rstrip(").,") if m else None


def record_items(path):
    """record.jsonl → {item: 판정 칸}. 후보는 collect·rescue 로 들어온 것만"""
    items, run = {}, None
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for e in events:
        run = run or e.get("run")
        if e.get("step") in ("collect", "rescue") and e.get("item") is not None and e["item"] not in items:
            src = e.get("source") if _is_url(e.get("source")) else _url_in(e.get("note"))
            items[e["item"]] = {"name": e.get("name"), "source": src, "origin": e["step"], "dropped": False,
                                "read": False, "useful": None, "picked": None, "skipped": False}
    for e in events:
        it = items.get(e.get("item"))
        if it is None:
            continue
        step, res = e.get("step"), e.get("result")
        if (step == "filter" and res == "drop") or (step == "sample" and res == "right-drop"):
            it["dropped"] = True
        elif step == "read" and res == "read":
            it["read"] = True
        elif step == "judge" and isinstance(e.get("useful"), bool):
            it["useful"] = e["useful"]
        elif step == "pick" and res in ("picked", "unpicked"):
            it["picked"] = it["picked"] or res == "picked"
        elif step == "skip":
            it["skipped"] = True
    return run, items


def extract(runs, scores, split_of=None, folds=None):
    """(쌍 줄 목록, 뺀 과제 {과제: 까닭})"""
    split_of = split_of or {}
    runs, scores = Path(runs), Path(scores)
    for t in split_of:
        if not (runs / t).is_dir():
            raise LabelError(f"--split-of: 과제 폴더가 없음 {runs / t}")
    kept, skipped = [], {}
    for task_dir in sorted(p for p in runs.iterdir() if p.is_dir()):
        task = task_dir.name
        records = sorted(task_dir.glob("*/record.jsonl"))
        if task in EXCLUDED:
            skipped[task] = EXCLUDED[task]
            continue
        split, where = task_split(task, runs, scores, split_of)
        if split != TUNING:
            skipped[task] = f"나눔 {split}({where})" if split else "나눔 모름"
            continue
        if not records:
            skipped[task] = "조사 기록(record.jsonl)이 있는 실행 없음"
            continue
        kept.append((task, split, _purpose_sentence(task_dir / "purpose.md"), records))
    k = folds or len(kept)
    if k < 1 or (kept and k > len(kept)):
        raise LabelError(f"--folds {k}: 1 이상, 뽑힌 과제 수({len(kept)}) 이하")
    rows = []
    for i, (task, split, purpose, records) in enumerate(kept):
        for rec in records:
            meta_path = rec.parent / "run.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
            run, items = record_items(rec)
            for item in sorted(items):
                rows.append({"task": task, "group": task, "fold": i % k, "split": split, "purpose": purpose,
                             "run_dir": rec.parent.name, "run": run, "tool": meta.get("tool"), "model": meta.get("model"),
                             "date": meta.get("date"), "item": item, **items[item]})
    return rows, skipped


# ---------- 라벨 ----------

def _values(v):
    if isinstance(v, str):
        return [v] if v.strip() else []
    if isinstance(v, list):
        return [x for x in v if isinstance(x, str) and x.strip()]
    return []


def load_answers(path, name_keys=()):
    """정답 파일 → [{"strict": [...], "loose": [...]}] (차례 = answer_index)"""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        lists = [data[k] for k in LIST_KEYS if isinstance(data.get(k), list)]
        if not lists:
            raise LabelError(f"{path}: 항목 목록을 못 찾음(맨 위 칸: {sorted(data)}; 찾는 칸 {list(LIST_KEYS)})")
        data = lists[0]
    return load_answers_from(data, name_keys, path)


def load_answers_from(data, name_keys=(), path="정답 목록"):
    """항목 목록 → [{"strict": [...], "loose": [...]}] (차례 = answer_index)"""
    if not isinstance(data, list):
        raise LabelError(f"{path}: 항목 목록이 아님")
    keys = tuple(NAME_KEYS) + tuple(name_keys)
    out = []
    for i, it in enumerate(data):
        if not isinstance(it, dict):
            raise LabelError(f"{path}: {i}번 항목이 객체가 아님")
        strict = [w.strip() for k in keys for w in _values(it.get(k))]
        if not strict:
            raise LabelError(f"{path}: {i}번 항목에 이름 칸이 없음(이 항목의 칸: {sorted(it)}). --name-key 로 이름 칸을 주세요")
        loose = [w.strip() for k in LOOSE_KEYS for w in _values(it.get(k))]
        for w in strict:
            if not _is_url(w):
                loose += [p for p in re.split(rf"[^{WORD_EDGE}]+", w) if _loose_ok(p)]
        out.append({"strict": strict, "loose": sorted(set(loose))})
    return out


def _loose_ok(piece):
    if piece.lower() in STOP:
        return False
    if re.fullmatch(r"[0-9A-Za-z]+", piece):
        return len(piece) >= 4
    return len(re.sub(r"[^가-힣]", "", piece)) >= 2


REPO_HOSTS = ("github.com", "gitlab.com")  # 저장소 주소의 소유자/이름은 대소문자를 가리지 않는 곳


def _norm_url(u):
    """스킴·호스트만 소문자, 경로·쿼리는 그대로. 단 REPO_HOSTS의 소유자/이름 두 마디는 소문자."""
    u = re.sub(r"^https?://(www\.)?", "", u.strip(), flags=re.I).split("#")[0].rstrip("/")
    host, sep, rest = u.partition("/")
    host = host.lower()
    if host in REPO_HOSTS and rest:
        parts = re.split(r"([/?])", rest)
        for i in range(0, min(len(parts), 3), 2):  # 소유자(0), 이름(2) — 구분자가 "/"일 때만 이어 감
            if i and parts[i - 1] != "/":
                break
            parts[i] = parts[i].lower()
        rest = "".join(parts)
    return host + sep + rest


def _has_word(word, text):
    return bool(text) and re.search(rf"(?<![{WORD_EDGE}]){re.escape(word.lower())}(?![{WORD_EDGE}])", text.lower()) is not None


def _match_url(answer_url, source):
    if not source:
        return False
    a, s = _norm_url(answer_url), _norm_url(source)
    return s == a or s.startswith(a + "/") or s.startswith(a + "?")


def match(row, answer):
    text = f"{row.get('name') or ''} {row.get('source') or ''}"
    for w in answer["strict"]:
        if (_match_url(w, row.get("source")) if _is_url(w) else _has_word(w, text)):
            return "strict"
    if any(_has_word(w, row.get("name") or "") for w in answer["loose"]):
        return "loose"
    return "none"


def label_rows(rows, answers_by_task):
    missing = sorted({r["task"] for r in rows} - set(answers_by_task))
    if missing:
        raise LabelError(f"정답 파일이 없는 과제: {missing} (--answers 과제=경로)")
    out = []
    for r in rows:
        found = {"strict": [], "loose": []}
        for i, a in enumerate(answers_by_task[r["task"]]):
            m = match(r, a)
            if m != "none":
                found[m].append(i)
        if found["strict"]:
            lab = ("used", "strict", found["strict"])
        elif found["loose"]:
            lab = ("unknown", "loose", found["loose"])
        else:
            lab = ("unrelated", "none", [])
        out.append({**r, **dict(zip(LABEL_FIELDS, lab))})
    return out


def summary(rows):
    by_task, by_run = defaultdict(Counter), defaultdict(Counter)
    for r in rows:
        by_task[r["task"]][r["label"]] += 1
        by_run[(r["task"], r["run_dir"])][r["label"]] += 1
    head = "| {} | 쌍 | used | unrelated | unknown | used 비율 |\n|---|---|---|---|---|---|"

    def line(name, c):
        n = sum(c.values())
        return f"| {name} | {n} | {c['used']} | {c['unrelated']} | {c['unknown']} | {c['used'] / n:.0%} |" if n else f"| {name} | 0 | 0 | 0 | 0 | – |"
    total = sum(by_task.values(), Counter())
    parts = ["# 라벨 요약(정답 항목 이름 없음)", "", head.format("과제"), *(line(t, by_task[t]) for t in sorted(by_task)),
             line("합계", total), "", head.format("과제 / 실행"), *(line(f"{t} / {d}", by_run[(t, d)]) for t, d in sorted(by_run))]
    return "\n".join(parts) + "\n"


# ---------- 명령 ----------

def _pairs_arg(values, what):
    out = {}
    for v in values or []:
        if "=" not in v:
            raise LabelError(f"{what} 는 과제=값 꼴: {v}")
        k, val = v.split("=", 1)
        if k in out:
            raise LabelError(f"{what}: 과제가 두 번 {k}")
        out[k] = val
    return out


def _write_jsonl(path, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _read_jsonl(path, fields):
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    for i, r in enumerate(rows, 1):
        if tuple(r) != fields:
            raise LabelError(f"{path} {i}번 줄: 칸이 계약과 다름(있어야 할 칸 {list(fields)})")
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.labels", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pairs", help="조사 기록에서 (목적, 후보) 쌍 뽑기")
    p.add_argument("--runs", default="eval/runs")
    p.add_argument("--scores", default="eval/scores")
    p.add_argument("--split-of", action="append", help="나눔을 모르는 과제에 나눔 주기(과제=다듬기용)")
    p.add_argument("--folds", type=int, help="과제째 나눔 수 K(기본: 과제 수)")
    p.add_argument("--out", required=True)
    q = sub.add_parser("label", help="정답 목록으로 라벨 붙이기")
    q.add_argument("pairs")
    q.add_argument("--answers", action="append", required=True, help="과제=정답 파일 경로")
    q.add_argument("--name-key", action="append", default=[], help="정답 항목의 이름 칸을 더함")
    q.add_argument("--out", required=True)
    q.add_argument("--summary", help="요약 마크다운 파일")
    s = sub.add_parser("summary", help="라벨 파일 요약")
    s.add_argument("labels")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "pairs":
            rows, skipped = extract(a.runs, a.scores, _pairs_arg(a.split_of, "--split-of"), a.folds)
            _write_jsonl(a.out, rows)
            tasks = Counter(r["task"] for r in rows)
            print(f"쌍 {len(rows)}개 → {a.out}. 과제: " + ", ".join(f"{t} {n}" for t, n in sorted(tasks.items())))
            for t, why in skipped.items():
                print(f"뺀 과제: {t} ({why})")
        elif a.cmd == "label":
            answers = {t: load_answers(p, a.name_key) for t, p in _pairs_arg(a.answers, "--answers").items()}
            rows = label_rows(_read_jsonl(a.pairs, PAIR_FIELDS), answers)
            _write_jsonl(a.out, rows)
            text = summary(rows)
            if a.summary:
                Path(a.summary).write_text(text, encoding="utf-8", newline="\n")
            print(f"라벨 {len(rows)}줄 → {a.out}\n\n{text}", end="")
        else:
            print(summary(_read_jsonl(a.labels, PAIR_FIELDS + LABEL_FIELDS)), end="")
    except LabelError as e:
        print(f"멈춤: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
