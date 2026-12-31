"""올린 학습 자료의 꼴과 점검표 일곱 줄 (M18, 이슈 #582). DB 를 모르는 셈만.

파일의 꼴(칸, 글자, 줄의 칸 수)이 어긋나면 받지 않고 몇 번째 줄인지 알린다. 값이 틀린 것은 받아서 점검표에 올려 화면에서 고치게 한다.
시험 묶음은 여기 없다. 이어진 것의 열쇠(exam_keys.json)에 해시로 대어 볼 뿐이고, 글이 닮은 것은 CI 의 점검이 마지막에 막는다.
"""
import csv
import hashlib
import io
import json
import re
import unicodedata
from collections import Counter
from functools import cache, lru_cache
from pathlib import Path
from urllib.parse import unquote

COLUMNS = {"목적 글": "purpose", "쓴 것": "item_name", "종류": "kind", "공개된 날": "opened_on", "출처": "source", "써도 되는 자료": "allowed"}
WIDEST = {"purpose": 2000, "item_name": 300, "kind": 40, "opened_on": 40, "source": 500, "allowed": 40}
KINDS = ("도구", "방법")
YES = ("예", "네", "yes", "true", "1")
MAX_BYTES = 900_000   # 한 번에 보내는 글. 웹 입구의 한도가 1MB 라 그 아래로
LINES = (("allowed", "허락"), ("personal", "개인 정보"), ("duplicate", "중복"), ("conflict", "라벨 충돌"), ("form", "빈칸과 형식"), ("balance", "균형"), ("exam", "묶음"))
WARN_ONLY = ("balance",)  # 저장을 막지 않는 줄
LOPSIDED, FEW = 0.9, 20   # 한쪽이 이만큼 넘으면 알림. 줄이 적으면 보지 않음
PERSONAL = {
    "이메일": re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+"),
    # 휴대전화(01x), 유선전화의 지역 번호(02, 031~064), 인터넷과 수신자 부담과 개인 번호(070, 080, 050x), 나라 번호를 적은 것
    "전화번호": re.compile(r"(?<![\d.])(?:\+82[-.\s]{0,2}\(?0?\)?[-.\s]?|\(?0)(?:1[016789]|2|3[1-3]|4[1-4]|5[1-5]|6[1-4]|70|80|50\d)[-.\s)]{0,2}\d{3,4}[-.\s]?\d{4}(?!\d)"
                       r"|(?<![\d.])\+\d{1,3}[-.\s]\(?\d{1,4}\)?[-.\s]\d{3,4}[-.\s]\d{3,4}(?!\d)"),
    "열쇠": re.compile(r"\b(?:sk-[\w-]{16,}|gh[pousr]_\w{20,}|glpat-[\w-]{16,}|AKIA[0-9A-Z]{16}|xox[abprs]-[\w-]{10,}|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{5,})|-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
HOST = re.compile(r"^(?:[a-z][a-z+.-]*://)?(?:[^/@\s]*@)?(?:www\.)?([^/:?#\s]+?)\.?(?::\d+)?(?=[/?#]|$)")  # 주소의 앞부분: 프로토콜, 사용자, www, 끝의 점, 포트를 뗀 이름
NAME = re.compile(r"[a-z0-9._-]+")
DASHES = re.compile(r"[\u2010-\u2015\u2212]")
UNREADABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffd\ud800-\udfff]")  # 깨진 글자와 보이지 않는 글자. 줄바꿈과 탭은 됨
URL = re.compile(r"(?<![a-z0-9.-])(?:https?://)?(?:[a-z0-9-]{1,63}\.){1,9}[a-z]{2,63}/[!-~]+", re.IGNORECASE)
AUGMENT = re.compile(r"#augment-(drop[123]|polite|line1)$")  # 증강한 줄의 표시. 출처 주소의 뒤에 붙어, 저장소로 견주는 셈(시험 묶음, 삭제 요청, 나눔의 묶음)은 바탕 줄과 같다
WAYS = {"drop": "한 줄 빼기", "polite": "말투 바꾸기", "line": "한 줄 의도"}
DAY = re.compile(r"\d{4}-(?:0[1-9]|1[0-2])(?:-(?:0[1-9]|[12]\d|3[01]))?")


EARLIER = 2  # 웹에서 저장하기 전의 데이터 판: D1 cf816155, D2 7daac9f5 (화면의 components/dataName.ts 와 같음)


def d_name(version_no: int) -> str:
    """저장한 데이터 판을 사람에게 부르는 이름. 첫 판이 D3 이고 다시 매기지 않는다"""
    return f"D{version_no + EARLIER}"


class FileError(Exception):
    """파일을 받지 않는다. 글은 화면에 그대로 보인다(파일의 내용은 넣지 않는다)."""


# ---------- 파일 읽기 ----------

def parse(name: str, text: str, offset: int = 0) -> list[dict]:
    """올린 글 → 줄들. 쓴 것 칸에 쌍반점으로 여럿을 적으면 한 줄씩으로 나눈다. offset: 큰 파일을 나눠 보냈을 때 앞에 있던 줄 수(줄 번호를 맞춤)."""
    if UNREADABLE.search(text):
        raise FileError("글자를 읽을 수 없습니다. UTF-8로 저장해 주세요(엑셀은 'CSV UTF-8').")
    if len(text.encode()) > MAX_BYTES:
        raise FileError(f"한 번에 {MAX_BYTES // 1000}KB까지 받습니다.")
    lower = name.lower()
    if not lower.endswith((".csv", ".jsonl")):
        raise FileError("CSV나 JSONL 파일만 올릴 수 있습니다.")
    text = text.removeprefix("\ufeff")
    out = []
    for at, raw in (_jsonl if lower.endswith(".jsonl") else _csv)(text, offset):
        row = {COLUMNS[k]: v.strip() for k, v in raw.items()}
        for column in WIDEST:
            if why := cell_problem(column, row[column]):
                raise FileError(f"{at}번째 줄: {why}")
        names = [n.strip() for n in row["item_name"].split(";") if n.strip()] or [""]
        out += [{**row, "item_name": n} for n in names]
    if not out:
        raise FileError("자료 줄이 없습니다.")
    return out


def cell_problem(column: str, value: str) -> str | None:
    """칸 하나에 담을 수 없는 까닭. 올리기와 고치기가 함께 쓴다. JSONL 은 \\u0000 처럼 풀어야 드러나는 글자가 있어 칸마다 본다."""
    if UNREADABLE.search(value):
        return f"'{_label(column)}' 칸에 읽을 수 없는 글자가 있습니다."
    return f"'{_label(column)}' 칸이 {WIDEST[column]}자를 넘습니다." if len(value) > WIDEST[column] else None


def _label(column: str) -> str:
    return next(k for k, v in COLUMNS.items() if v == column)


def _csv(text: str, offset: int):
    got = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        head = [h.strip() for h in next(got, [])]
        _columns(head, 1)  # 나눠 보낸 조각에도 첫 줄은 칸 이름이다
        start = got.line_num + 1
        for cells in got:
            if any(c.strip() for c in cells):
                if len(cells) != len(head):
                    raise FileError(f"{start + offset}번째 줄: 칸이 {len(head)}개여야 하는데 {len(cells)}개입니다.")
                yield start + offset, dict(zip(head, cells, strict=True))
            start = got.line_num + 1
    except csv.Error:
        raise FileError(f"{got.line_num + offset}번째 줄: 따옴표가 맞지 않습니다.") from None


def _jsonl(text: str, offset: int):
    for at, line in enumerate(text.split("\n"), 1 + offset):
        if line.strip():
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):
                raise FileError(f"{at}번째 줄: JSON이 아닙니다.") from None
            if not isinstance(row, dict) or not all(isinstance(v, str) for v in row.values()):
                raise FileError(f"{at}번째 줄: 칸마다 글자 하나인 JSON이어야 합니다.")
            _columns(list(row), at)
            yield at, row


def _columns(got: list[str], at: int) -> None:
    gone, more = [c for c in COLUMNS if c not in got], [c for c in got if c not in COLUMNS]
    if gone or more or len(got) != len(set(got)):
        said = ([f"없는 칸 {', '.join(gone)}"] if gone else []) + ([f"모르는 칸 {len(more)}개"] if more else []) or ["같은 칸이 두 번 나옴"]
        raise FileError(f"{at}번째 줄: 칸이 정한 것과 다릅니다({'. '.join(said)}).")


# ---------- 이어진 것의 열쇠 ----------

@lru_cache(4096)
def flat(text: str) -> str:
    return " ".join(text.lower().split())


def key(kind: str, text: str) -> str:
    """이름을 되돌릴 수 없게 해시로만. 만드는 쪽(scripts/training_keys.py)도 이 함수를 쓴다."""
    return hashlib.sha256(f"{kind}:{text}".encode()).hexdigest()[:16]


@lru_cache(4096)  # 같은 목적 글과 출처가 줄마다 되풀이된다
def plain(text: str) -> str:
    """겉모습만 다른 글을 같게: 퍼센트 꼴을 풀고(여러 번 겹쳐 적은 것도), 전각을 반각으로, 갖가지 가로줄을 - 로."""
    for _ in range(5):
        if (told := unquote(text)) == text:
            break
        text = told
    return DASHES.sub("-", unicodedata.normalize("NFKC", text))


def bare_url(url: str) -> str:
    """견줄 꼴의 주소: 소문자 '이름/길'. 프로토콜, 사용자, www, 포트, 물음표 뒤, 겹친 빗금과 끝의 빗금을 떼고, 브라우저처럼 .. 을 따라간다."""
    text = plain(url).strip().lower().replace("\\", "/")
    m = HOST.match(text)
    if m is None:
        return text
    path: list[str] = []
    for x in re.split(r"[?#]", text[m.end():])[0].split("/"):
        if x == "..":
            del path[-1:]
        elif x and x != ".":
            path.append(x)
    return "/".join([m[1], *path])


@lru_cache(4096)
def repo_of(source: str) -> str | None:
    """github 주소 → '만든이/이름'. 시험 묶음, 중복, 삭제 요청의 열쇠가 모두 이 꼴에서 나온다. 저장소의 이름이 될 수 없는 글자가 있으면 None."""
    host, *path = bare_url(source).split("/")
    if host != "github.com" or len(path) < 2:
        return None
    owner, name = path[0], re.sub(r"(?:\.git)+$", "", path[1].rstrip(").,;:"))
    ok = all(NAME.fullmatch(x) and x.strip(".") for x in (owner, name))
    return f"{owner}/{name}" if ok else None


class Keys:
    def __init__(self, told: dict):
        self.base, self.exam_sha, self.before = told["base_version"], told["exam_sha"], told["before"]
        self.repos, self.owners, self.urls = (frozenset(told["exam"][k]) for k in ("repos", "owners", "urls"))
        self.had_repos, self.had_goals = frozenset(told["base"]["repos"]), frozenset(told["base"]["purposes"])

    def exam_repo(self, url: str) -> bool:
        repo, parts = repo_of(url), bare_url(url).split("/")
        return bool(repo and key("repo", repo) in self.repos) or any(key("url", "/".join(parts[:n])) in self.urls for n in range(1, len(parts) + 1))

    def exam_owner(self, repo: str) -> bool:
        return key("owner", repo.split("/")[0]) in self.owners


@cache
def keys() -> Keys:
    return Keys(json.loads((Path(__file__).parent / "exam_keys.json").read_text(encoding="utf-8")))


# ---------- 증강 ----------

def variant(source: str) -> str:
    """증강한 줄이면 어떻게 만들었나(drop1, polite, line1). 본래 줄이면 빈 글"""
    m = AUGMENT.search(source)
    return m[1] if m else ""


def augmented(purpose: str, repo: str, way: str) -> tuple[str, str] | None:
    """목적 글 하나 → (표시, 뜻은 같고 조금 다른 글). 만들 수 없으면 None. 같은 글이면 늘 같은 것이 나온다. 바깥에 묻지 않는다"""
    lines = [x.strip() for x in purpose.splitlines() if x.strip()]
    if way == "drop":
        if len(lines) != 3:
            return None
        gone = int(key("drop", repo), 16) % 3
        return f"drop{gone + 1}", "\n".join(x for n, x in enumerate(lines) if n != gone)
    if way == "line":  # 사용자가 실제로 적는 한 줄짜리 의도와 가깝게, 첫 줄(상황)만
        return ("line1", lines[0]) if len(lines) == 3 else None
    told = "\n".join(POLITE.sub(_polite, x) for x in lines)
    return None if told == "\n".join(lines) else ("polite", told)


def made_from(base: dict, r: dict) -> bool:
    """증강이라고 적힌 줄이 바탕 줄에 그 방법을 다시 적용한 것과 같나. 표시만 붙인 다른 글을 가려낸다"""
    how = variant(r["source"])
    got = augmented(base["purpose"], repo_of(r["source"]) or "", {"polite": "polite", "line1": "line"}.get(how, "drop"))
    return got == (how, "\n".join(x.strip() for x in r["purpose"].splitlines() if x.strip())) and base["opened_on"] == r["opened_on"]


POLITE = re.compile(r"([가-힣])다(?=[.!?]?\s*$|[.!?]\s)")


def _polite(m: re.Match) -> str:
    """'한다'를 '합니다'로. 이미 존댓말(…니다)이면 그대로"""
    stem = m[1]
    if stem == "니":
        return m[0] if m.start() and _final(m.string[m.start() - 1]) == 17 else "닙니다"  # 받침 ㅂ 뒤면 존댓말, 아니면 '아니다'
    if stem == "는" and m.start():  # '읽는다'의 '는'은 어미
        return "습니다"
    final = _final(stem)
    if final in (0, 4) and not m.string[m.end():].lstrip().startswith((".", "!", "?")):  # '바다'처럼 이름으로 끝난 줄일 수 있음
        return m[0]
    if final in (0, 4):  # 받침이 없거나 ㄴ: 크다 → 큽니다, 한다 → 합니다
        return chr(ord(stem) - final + 17) + "니다"
    return stem + "습니다"


def _final(letter: str) -> int:
    """받침의 번호(없음 0, ㄴ 4, ㅂ 17). 한글이 아니면 -1"""
    at = ord(letter) - 0xAC00
    return at % 28 if 0 <= at < 11172 else -1


# ---------- 점검표 ----------

def _says(purpose: str, name: str) -> bool:
    """목적 글에 쓴 것의 이름이 낱말째로 적혀 있나. 한 글자 이름은 보지 않는다."""
    n, text = (re.sub(r"[-_\s]+", " ", t.lower()).strip() for t in (name, purpose))
    return len(n) > 1 and re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", text) is not None


@lru_cache(4096)
def _personal(text: str) -> frozenset[str]:
    return frozenset(n for n, like in PERSONAL.items() if like.search(plain(text)))


def personal(r: dict) -> list[str]:
    hit = frozenset().union(*(_personal(r[c]) for c in ("purpose", "item_name", "source")))
    return [n for n in PERSONAL if n in hit]


@lru_cache(4096)
def _urls(text: str) -> tuple[str, ...]:
    return tuple(URL.findall(plain(text)))


def form_of(r: dict) -> str | None:
    """빈칸과 형식에서 처음 걸리는 까닭."""
    if any(UNREADABLE.search(r[c]) for c in COLUMNS.values()):
        return "읽을 수 없는 글자"
    if gone := [label for label, c in COLUMNS.items() if not r[c]]:
        return "빈칸: " + ", ".join(gone)
    if r["kind"] not in KINDS:
        return "종류는 도구나 방법"
    if not DAY.fullmatch(r["opened_on"]):
        return "공개된 날은 2023-05나 2023-05-01 꼴"
    if len([x for x in r["purpose"].splitlines() if x.strip()]) != {"drop": 2, "line": 1}.get(variant(r["source"])[:4], 3):
        return "목적 글은 세 줄(상황, 하고 싶은 것, 바라는 결과)"
    if not repo_of(r["source"]):
        return "출처는 GitHub 저장소 주소"
    if _says(r["purpose"], r["item_name"]):
        return "목적 글에 쓴 것의 이름이 적힘"
    return None


def marks(r: dict) -> tuple[str, str]:
    """지워 달라는 요청을 견주는 열쇠: (출처, 목적 글). 하나만 같아도 같은 자료로 본다. 빈칸은 열쇠가 없다(빈칸끼리 같다고 보지 않게)."""
    source, goal = repo_of(r["source"]) or flat(r["source"]), flat(r["purpose"])
    return key("source", source) if source else "", key("goal", goal) if goal else ""


class Erased:
    """거두지 않은 삭제 요청들."""

    def __init__(self, pairs=()):
        self.sources, self.goals = frozenset(s for s, _ in pairs if s), frozenset(g for _, g in pairs if g)

    def hits(self, r: dict) -> bool:
        source, goal = marks(r)
        return source in self.sources or goal in self.goals


EXAM = "시험 묶음과 이어진 저장소"


def in_exam(r: dict, k: Keys) -> bool:
    return k.exam_repo(r["source"]) or any(k.exam_repo(u) for c in ("purpose", "item_name") for u in _urls(r[c]))


def rivals(rows: list[dict]) -> dict[int, int]:
    """라벨 충돌에 걸린 줄 → 그 줄과 부딪친 앞의 줄. 두 줄을 함께 보이려고"""
    goal_of, kind_of, out = {}, {}, {}
    for r in rows:
        home = repo_of(r["source"]) or flat(r["source"]), variant(r["source"])
        goal, first = goal_of.setdefault(home, (flat(r["purpose"]), r["row_no"]))
        kind, same = kind_of.setdefault((*home, flat(r["item_name"])), (r["kind"], r["row_no"]))
        if goal != flat(r["purpose"]):
            out[r["row_no"]] = first
        elif kind != r["kind"]:
            out[r["row_no"]] = same
    return out


def check(rows: list[dict], k: Keys, erased: Erased) -> dict[str, list[tuple[int, str]]]:
    """빼지 않은 줄들 → {점검: [(줄 번호, 까닭)]}. 줄 번호 0 은 파일 전체에 대한 말(균형)."""
    found: dict[str, list[tuple[int, str]]] = {name: [] for name, _ in LINES}
    seen, goal_of, repo_of_goal, kind_of = {}, {}, {}, {}
    plain_rows: dict[tuple, dict] = {}
    for r in rows:
        if not variant(r["source"]):
            plain_rows.setdefault((repo_of(r["source"]), r["kind"], flat(r["item_name"])), r)
    for r in rows:
        no, repo, goal = r["row_no"], repo_of(r["source"]), flat(r["purpose"])
        home, made = repo or flat(r["source"]), variant(r["source"])
        if erased.hits(r):
            found["allowed"].append((no, "지워 달라는 요청이 있던 자료"))
        elif flat(r["allowed"]) not in YES:
            found["allowed"].append((no, "써도 된다는 표시가 없음"))
        kinds = personal(r)
        if kinds:
            found["personal"].append((no, ", ".join(kinds) + " 꼴"))
        if why := form_of(r):
            found["form"].append((no, why))
        elif made and (base := plain_rows.get((repo, r["kind"], flat(r["item_name"])))) is None:
            found["form"].append((no, "바탕 줄이 없는 증강 줄"))
        elif made and not made_from(base, r):
            found["form"].append((no, "바탕 줄에서 만든 것과 다른 증강 줄(빼고 다시 증강)"))
        same = home, made, r["kind"], flat(r["item_name"])
        if same in seen:
            found["duplicate"].append((no, "앞에 같은 줄이 있음"))
        elif repo and key("repo", repo) in k.had_repos:
            found["duplicate"].append((no, "바탕 판에 이미 든 출처"))
        elif goal and (repo_of_goal.setdefault(goal, home) != home or key("goal", goal) in k.had_goals):
            found["duplicate"].append((no, "다른 출처와 목적 글이 똑같음"))
        seen.setdefault(same, no)
        if goal_of.setdefault((home, made), goal) != goal:
            found["conflict"].append((no, "같은 출처인데 목적 글이 다름"))
        elif kind_of.setdefault((home, made, flat(r["item_name"])), r["kind"]) != r["kind"]:
            found["conflict"].append((no, "같은 쓴 것인데 종류가 다름"))
        if in_exam(r, k):
            found["exam"].append((no, EXAM))
        elif repo and k.exam_owner(repo):
            found["exam"].append((no, "시험 묶음과 만든 이가 같음"))
        elif DAY.fullmatch(r["opened_on"]) and r["opened_on"][:7] >= k.before:
            found["exam"].append((no, f"시험 문제의 때와 겹침({k.before}부터)"))
    if len(rows) >= FEW:
        kind, n = Counter(r["kind"] for r in rows).most_common(1)[0]
        if n > LOPSIDED * len(rows):
            found["balance"].append((0, f"{kind}에 쏠림({n}/{len(rows)})"))
    return found


# ---------- 저장할 꼴 ----------

def canonical(rows: list[dict]) -> str:
    """같은 줄들이면 순서와 상관없이 같은 글. 이 글이 판의 내용이고 해시의 바탕이다."""
    picked = sorted(json.dumps({c: r[c] for c in COLUMNS.values()}, ensure_ascii=False, sort_keys=True) for r in rows)
    return "".join(line + "\n" for line in picked)


def data_hash(body: str, k: Keys) -> str:
    """바탕 판 + 시험 묶음의 지문 + 웹에서 더한 줄. 합친 뒤의 최종 해시는 CI 가 따로 적는다."""
    rows = hashlib.sha256(body.encode()).hexdigest()
    return hashlib.sha256(f"base {k.base}\nexam {k.exam_sha}\nrows {rows}\n".encode()).hexdigest()
