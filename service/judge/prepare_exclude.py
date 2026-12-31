"""학습 전 자료 판 검사: 해시·건수, 제외 목록 다섯 출처의 상태, 학습 줄과의 겹침(research.md R-20).

    python prepare_exclude.py <자료 폴더>/<hash8> [--gate gate.yaml]

- 자료 판과 제외 목록을 만드는 명령은 자료를 가진 쪽의 `python -m fogmap.judge_pack build`(#239). 여기는 이미지 안에 fogmap 패키지가
  없어도 돌도록 그 형식의 검사만 옮긴 것이고, train.py 가 학습 전에 부름
- 끝 코드(contracts/judge-api.md): 0 통과 · 1 한 건이라도 겹침 · 2 준비 안 됨, 해시·건수 불일치, 실행 오류. 겹침이 미준비보다 먼저
- 화면에는 건수와 해시만 냄(저장소 이름은 옮기지 않음, 결정 032)
"""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

SOURCES = ("final_test", "devset", "hand_labels", "eval_repos", "human_eval")
MAY_BE_EMPTY = ("final_test", "human_eval")  # 사람이 '없음'을 확인할 수 있는 출처. 나머지는 빈 목록일 수 없음
FILES = ("pairs.jsonl", "devset.jsonl", "exclude_ids.json")
REPO_RE = re.compile(r"^https?://(?:www\.)?github\.com/([^/\s]+)/([^/\s#?]+)", re.I)
URL_RE = re.compile(r"https?://\S+")
ADDR_RE = re.compile(r"(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}/[!-~]+", re.I)
TITLE_RE = re.compile(r"논문 「(.+?)」|\(논문: (.+)\)")
OK, LEAK, HELD = 0, 1, 2


class PackError(Exception):
    pass


@dataclass
class Result:
    code: int
    reasons: list = field(default_factory=list)
    leak_overlap: int | None = None  # None = 재지 못함
    data_hash: str | None = None
    devset_sha: str | None = None
    pairs_sha: str | None = None
    pairs: list = field(default_factory=list)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def ids_sha(ids):
    return sha("".join(i + "\n" for i in sorted(ids)).encode())


def data_hash(file_shas):
    return sha("".join(f"{n} {file_shas[n]}\n" for n in sorted(file_shas)).encode())


# ---------- 주소 견주기 ----------

def repo_key(url):
    m = REPO_RE.match(url)
    name = re.sub(r"\.git$", "", m.group(2), flags=re.I) if m else ""
    return f"{m.group(1)}/{name}".lower() if name else None


def norm_url(url):
    """견줄 꼴: 스킴·www 와 물음표·# 뒤를 뗌"""
    return re.sub(r"^(https?://)?(www\.)?", "", re.split(r"[?#]", url.strip().lower())[0]).rstrip("/")


class Block:
    """제외 목록: 저장소는 저장소끼리, 그 밖 주소는 같은 주소이거나 그 아래 주소면 걸림"""

    def __init__(self, ids):
        self.repos = {i for i in ids if "://" not in i}
        self.urls = [norm_url(i) for i in ids if "://" in i]

    def hits(self, url):
        n = norm_url(url)
        return repo_key(url) in self.repos or any(n == u or n.startswith(u + "/") for u in self.urls)

    def hits_repo(self, repo):
        return self.hits(f"https://github.com/{repo}")


def addresses(text):
    """글 속 주소. 스킴 없는 주소와, 한글·괄호·따옴표가 바로 붙은 주소도 떼어 냄"""
    found = URL_RE.findall(text) + [re.split(r"[()<>\"'\]]", u)[0] for u in ADDR_RE.findall(text)]
    return {(u if "://" in u else "https://" + u).rstrip(").,;:") for u in found}


def paper_title(purpose):
    m = TITLE_RE.search(purpose)
    return " ".join(re.findall(r"\w+", (m.group(1) or m.group(2)).lower())) or None if m else None


def paper_id(title):
    """논문 제목 열쇠의 번호. 새 목적 글에는 제목이 없어 학습 줄의 paper 칸과 견줌"""
    return sha(title.encode())[:8]


def leaks(pairs, dev, sources):
    """{까닭: 학습 줄 수}"""
    block = Block({i for s, e in sources.items() if s != "devset" for i in e["ids"]})
    dev_block = Block({e["repo"].lower() for e in dev})
    purposes = {e["purpose"] for e in dev}
    titles = {paper_title(p) for p in purposes} - {None}
    papers = {paper_id(t) for t in titles} | {e["paper"] for e in dev}
    groups = {e["group"] for e in dev if e.get("group")}
    first = min(e["month"] for e in dev)

    def why(r):
        if dev_block.hits_repo(r["repo"]):
            return "비교 묶음 저장소"
        if block.hits_repo(r["repo"]):
            return "제외 목록 저장소"
        for part, name in (("candidate", "후보"), ("purpose", "목적")):
            urls = addresses(r[part])
            if any(map(block.hits, urls)):
                return f"{name} 속 주소가 제외 목록에 있음"
            if any(map(dev_block.hits, urls)):
                return f"{name} 속 주소가 비교 묶음 저장소"
        if r["purpose"] in purposes or paper_title(r["purpose"]) in titles or r.get("paper") in papers:
            return "비교 묶음과 같은 목적·논문"
        if r.get("group") in groups:  # 저장소를 함께 쓰는 논문. 가르치는 줄도, 기록으로만 보는 줄도
            return "비교 묶음과 저장소를 함께 쓰는 논문"
        if (r.get("month") or "") >= first:  # 응답은 물은 때를 몰라 쓴 기록을 모두 봄. 나중 연구를 막는 곳은 여기뿐
            return "비교 묶음보다 먼저 나오지 않은 연구"
        return None
    return Counter(filter(None, map(why, pairs)))


# ---------- 읽기와 검사 ----------

def load_pack(folder):
    d = Path(folder)
    try:
        raw = {n: (d / n).read_bytes() for n in FILES}
        man = json.loads((d / "MANIFEST.json").read_text(encoding="utf-8"))
        shas = {n: sha(b) for n, b in raw.items()}
        if any(man["files"][n]["sha256"] != shas[n] for n in FILES):
            raise PackError("파일 sha256 이 MANIFEST 와 다름")
        if man["data_hash"] != data_hash(shas) or d.resolve().name != man["data_hash"][:8]:
            raise PackError("자료 판 해시나 폴더 이름이 파일과 다름")
        pairs, dev = ([json.loads(x) for x in raw[n].decode("utf-8").splitlines()] for n in FILES[:2])
        if man["files"]["pairs.jsonl"]["count"] != len(pairs) or man["files"]["devset.jsonl"]["count"] != len(dev):
            raise PackError("건수가 MANIFEST 와 다름")
        if not pairs or not dev:
            raise PackError("학습 짝이나 비교 묶음이 비었음")
        if not all(e.get("paper") and e.get("month") for e in dev):
            raise PackError("비교 묶음에 논문 번호나 나온 달이 없는 문제가 있음")
        sources = json.loads(raw["exclude_ids.json"])["sources"]
        if set(sources) != set(SOURCES):
            raise PackError("제외 목록 출처가 다섯이 아님")
        listed = man["files"]["exclude_ids.json"]["sources"]
        for s, e in sources.items():
            if any(listed[s][k] != e[k] for k in ("status", "count", "sha256")):
                raise PackError(f"제외 목록 {s} 의 상태·건수·sha256 이 MANIFEST 와 다름")
            if e["count"] != len(e["ids"]) or e["sha256"] != ids_sha(e["ids"]):
                raise PackError(f"제외 목록 {s} 의 건수·sha256 이 목록과 다름")
        if set(sources["devset"]["ids"]) != {e["repo"].lower() for e in dev}:
            raise PackError("제외 목록 devset 이 비교 묶음의 저장소와 다름")
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise PackError(f"자료 판을 못 읽음({type(e).__name__})") from e
    return man, shas, pairs, dev, sources


def is_ready(name, e):
    if e.get("unresolved"):
        return False
    if e["status"] == "ready":
        return e["count"] > 0
    return e["status"] == "confirmed_empty" and e["count"] == 0 and name in MAY_BE_EMPTY and bool(e.get("confirmed_by"))


def check(folder, devset_sha):
    try:
        man, shas, pairs, dev, sources = load_pack(folder)
    except PackError as e:
        return Result(HELD, [str(e)])
    res = Result(OK, [], None, man["data_hash"], shas["devset.jsonl"], shas["pairs.jsonl"], pairs)
    if res.devset_sha != devset_sha:
        res.code, res.reasons = HELD, ["비교 묶음 sha256 이 gate.yaml 과 다름"]
        return res
    found = leaks(pairs, dev, sources)
    for s, e in sources.items():
        block = Block(e["ids"])
        if s != "devset" and (n := sum(block.hits_repo(x["repo"]) for x in dev)):
            found[f"비교 묶음이 {s} 에도 있음"] = n
    missing = [s for s in SOURCES if not is_ready(s, sources[s])]
    if found:
        res.code, res.leak_overlap = LEAK, sum(found.values())
        res.reasons = [f"겹침: {k} {n}건" for k, n in sorted(found.items())]
    elif missing:  # 목록이 다 없으면 겹침 0 이라고 말할 수 없음
        res.code, res.reasons = HELD, ["제외 목록 준비 안 됨: " + ", ".join(missing)]
    else:
        res.leak_overlap = 0
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder")
    ap.add_argument("--gate", default=str(Path(__file__).with_name("gate.yaml")))
    a = ap.parse_args(argv)
    try:
        import yaml
        r = check(a.folder, yaml.safe_load(Path(a.gate).read_text(encoding="utf-8"))["devset_sha256"])
    except Exception as e:  # 파이썬 기본 끝 코드 1 은 '탈락'이라 오류는 2 로
        print(f"보류: {type(e).__name__}", file=sys.stderr)
        return HELD
    print({OK: "통과", LEAK: "탈락", HELD: "보류"}[r.code] + "".join(f"\n- {x}" for x in r.reasons))
    return r.code


if __name__ == "__main__":
    sys.exit(main())
