"""후보 건강도: 후보 저장소가 지금도 관리되는지의 공개 근거를 계정 없이 모음(이슈 #241, 결정 043·048).

    python -m fogmap.health record 기록.jsonl [--out 건강도.json]      # 조사 기록의 후보 모두
    python -m fogmap.health addr 주소 [주소 …] [--out 건강도.json]      # 주소를 직접 줌

칸 넷(CELLS)
- last_change  마지막 변경: GitHub 저장소의 pushed_at(어느 가지든 마지막 push)
- archived     보관됨: GitHub 저장소의 archived
- maintained   관리 점검: OpenSSF Scorecard의 Maintained(0~10, 최근 90일 활동)
- score        종합 점수: OpenSSF Scorecard 종합(0~10)

지키는 것
- 근거일 뿐임. 점수로 후보를 빼거나 순서를 매기지 않음(고칠 것이 없는 작은 도구도 점수가 낮음)
- 받지 못한 칸은 0이 아니라 모름(value null)과 이유(reason). 받거나 해 본 시각(at)과 출처 주소(source)를 칸마다 적음.
  요청하지 않은 칸(저장소 아님, 앞에서 한도에 닿음)은 at이 null
- 저장소가 아닌 후보(자료·논문·서비스)와 GitHub 밖 저장소는 요청하지 않고 모름
- 한도(403·429)에 닿으면 다시 두드리지 않고 그곳의 남은 요청을 멈춤. 고른 후보부터 받아서 중요한 것이 먼저 남음
- 요청은 저장소마다 GitHub 1회·Scorecard 1회, 사이마다 PAUSE초. 이름 밝힌 일반 클라이언트(프로젝트·사람 정보 없음)
- deps.dev는 API 주소의 robots.txt가 막아서 쓰지 않음

후보의 주소(candidates). 앞의 것부터, 되는 첫 번째
1. 설치 대상 확인(target)의 source가 GitHub 저장소면 그것(공식 주소로 확인한 것)
2. 후보로 올릴 때 적은 주소가 GitHub 저장소면 그것: 모으기는 source, 되살리기는 note의 "주소 …"(source는 찾은 도구라 쓰지 않음).
   같은 후보에 여러 줄이면 주소가 있는 첫 줄
3. 그 밖의 줄(뒤의 되살리기, 읽음·판정·고름)의 GitHub 저장소 가운데 저장소 이름이 후보 이름에 들어 있는 첫 것.
   방법·형식 후보에 딸린 구현 예나 자료 사본의 저장소를 잘못 붙이지 않으려고 이름이 맞고 저장소 첫 화면일 때만
4. 다 아니면 후보로 올릴 때 적은 주소 그대로(저장소 아님으로 모름)
이유(reason) 글에만 든 주소는 쓰지 않음. 기록의 주소가 다른 후보의 저장소일 때가 있어, 같은 저장소를 가리키는 다른 후보 번호를
shared_with에 적음. 이슈·PR·토론 글 주소는 저장소 안의 글일 뿐이라 저장소로 보지 않음.

끝 코드: 0 만듦(모름이 있어도), 1 기록이 틀려 만들지 않음, 2 파일을 열 수 없음
"""

import argparse
import datetime
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from .mask import urls_in
from .record import load

GH_API = "https://api.github.com/repos/{repo}"
SC_API = "https://api.scorecard.dev/projects/github.com/{repo}"
UA = "candidate-health-check/1.0 (research, unauthenticated)"
PAUSE = 1.0
TIMEOUT = 30
MAX_BYTES = 5_000_000
CELLS = (("last_change", "마지막 변경"), ("archived", "보관됨"), ("maintained", "관리 점검"), ("score", "종합 점수"))
GH_CELLS, SC_CELLS = ("last_change", "archived"), ("maintained", "score")
LATER_STEPS = ("read", "judge", "pick")      # 후보로 올린 뒤의 사건. 저장소 이름이 후보 이름에 있을 때만 주소로 씀
NOT_REPO = "저장소 아님(자료·논문·서비스는 갱신 시각·변경 공지로 확인)"
OTHER_HOST = "GitHub 밖 저장소는 아직 받지 않음"
NO_ADDRESS = "기록에 후보 주소가 없음"
REPO_RE = re.compile(r"^https?://(?:www\.)?github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)(/[^?#]*)?(?:[?#].*)?$", re.I)
RAW_RE = re.compile(r"^https?://raw\.githubusercontent\.com/([^/]+)/([^/]+)/(.+)$", re.I)
TALK_RE = re.compile(r"^/(issues|pull|discussions)/\d+", re.I)      # 저장소 안의 글 하나
OTHER_REPO_RE = re.compile(r"^https?://(?:www\.)?(gitlab\.com|bitbucket\.org|codeberg\.org)/[^/]+/[^/]+", re.I)
# github.com/<이 이름>/… 은 저장소 주소가 아님
NOT_OWNERS = {"about", "apps", "collections", "enterprise", "events", "explore", "features", "login", "marketplace", "orgs",
              "pricing", "search", "security", "settings", "site", "sponsors", "stars", "topics", "trending", "users"}


class HealthError(ValueError):
    pass


# ---------- 주소 ----------

def repo_of(url):
    """GitHub 저장소 주소면 ('소유자/이름', 저장소 안쪽을 가리키나), 아니면 None."""
    url = RAW_RE.sub(r"https://github.com/\1/\2/blob/\3", url or "")
    m = REPO_RE.match(url)
    if not m or m.group(1).lower() in NOT_OWNERS or TALK_RE.match(m.group(3) or ""):
        return None
    name = m.group(2)
    if name.lower().endswith(".git"):
        name = name[:-4]
    if name in ("", ".", ".."):
        return None
    return f"{m.group(1)}/{name}", bool((m.group(3) or "").strip("/"))


def _plain(text):
    return re.sub(r"[\W_]+", "", (text or "").lower())


def _named_after(url, name):
    """저장소 첫 화면 주소이고 저장소 이름이 후보 이름에 들어 있나(기호·대소문자 무시, 세 글자부터)"""
    r = repo_of(url)
    key = _plain(r[0].split("/")[1]) if r and not r[1] else ""
    return len(key) >= 3 and key in _plain(name)


def _address(name, first, later, target):
    """머리말 '후보의 주소'의 차례. (사건 이름, 주소)"""
    for step, url in target + first[:1]:
        if repo_of(url):
            return step, url
    for step, url in first[1:] + later:
        if _named_after(url, name):
            return step, url
    return first[0] if first else (None, None)


def candidates(events):
    """조사 기록의 후보마다 {item, name, address, from_step, picked}. 번호 순서."""
    out = {}
    for ev in events:
        i, step = ev.get("item"), ev.get("step")
        if step not in ("collect", "rescue", "target") + LATER_STEPS or not isinstance(i, int) or isinstance(i, bool):
            continue
        c = out.setdefault(i, {"name": None, "picked": False, "first": [], "later": [], "target": []})
        text = ev.get("note") if step == "rescue" else ev.get("source")
        urls = [(step, u) for u in urls_in(text if isinstance(text, str) else "")]
        c["first" if step in ("collect", "rescue") else "target" if step == "target" else "later"] += urls
        if step in ("collect", "rescue") and not c["name"]:
            c["name"] = ev.get("name")
        if step == "pick":
            c["picked"] = ev.get("result") == "picked"
    rows = []
    for i in sorted(out):
        c = out[i]
        step, url = _address(c["name"], c["first"], c["later"], c["target"])
        rows.append({"item": i, "name": c["name"], "address": url, "from_step": step, "picked": c["picked"]})
    return rows


# ---------- 받기 ----------

def http_get(url):
    """(상태 코드, 머리말 dict(소문자), 본문 bytes). 연결이 안 되면 OSError."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        with e:
            return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, e.read(MAX_BYTES + 1)


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _known(value, source, at, **more):
    return {"value": value, "reason": None, "source": source, "at": at, **more}


def _unknown(reason, source=None, at=None):
    return {"value": None, "reason": reason, "source": source, "at": at}


def _is_limit(status, headers, body):
    if status == 429:
        return True
    return status == 403 and (headers.get("x-ratelimit-remaining") == "0" or "retry-after" in headers
                              or b"rate limit" in body.lower())


class Fetcher:
    """한 곳(GitHub 또는 Scorecard)에서 받기. 한도에 닿으면 stopped가 되어 더 요청하지 않음."""

    def __init__(self, label, get, clock, sleep):
        self.label, self.get, self.clock, self.sleep = label, get, clock, sleep
        self.stopped, self.asked = False, 0

    def fetch(self, url):
        """(본문 dict 또는 None, 모름 이유, 요청한 시각 또는 None)"""
        if self.stopped:
            return None, f"{self.label} 한도에 닿아 요청하지 않음", None
        if self.asked:
            self.sleep(PAUSE)
        self.asked += 1
        at = self.clock()
        try:
            status, headers, body = self.get(url)
        except (OSError, http.client.HTTPException) as e:
            return None, f"{self.label} 연결 안 됨({type(e).__name__})", at
        if headers.get("x-ratelimit-remaining") == "0":
            self.stopped = True                         # 이번 응답은 쓰고 다음부터 멈춤
        if _is_limit(status, headers, body):
            self.stopped = True
            return None, f"{self.label} 한도 초과({status})", at
        if status == 404:
            return None, f"{self.label}에 없음(404)", at
        if status != 200:
            return None, f"{self.label} 응답 {status}", at
        try:
            data = json.loads(body) if len(body) <= MAX_BYTES else None
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return None, f"{self.label} 응답 형식이 다름", at
        return data, None, at


def _date(v):
    try:
        return datetime.datetime.fromisoformat(v).date().isoformat()
    except (TypeError, ValueError):
        return None


def _points(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 10 else None


def github_cells(repo, fetcher):
    """(칸 둘, 지금 저장소 이름 또는 None)"""
    url = GH_API.format(repo=repo)
    data, why, at = fetcher.fetch(url)
    if data is None:
        return {k: _unknown(why, url, at) for k in GH_CELLS}, None
    bad = "GitHub 응답에 값이 없거나 형식이 다름"
    day, arch = _date(data.get("pushed_at")), data.get("archived")
    full = data.get("full_name")
    return {"last_change": _known(day, url, at) if day else _unknown(bad, url, at),
            "archived": _known(arch, url, at) if isinstance(arch, bool) else _unknown(bad, url, at),
            }, full if isinstance(full, str) and repo_of(f"https://github.com/{full}") else None


def scorecard_cells(repo, fetcher):
    url = SC_API.format(repo=repo)
    data, why, at = fetcher.fetch(url)
    if data is None:
        return {k: _unknown(why, url, at) for k in SC_CELLS}
    day = _date(data.get("date"))                       # 점수를 잰 날(받은 시각과 다름)
    checks = data.get("checks")
    m = next((c for c in checks if isinstance(c, dict) and c.get("name") == "Maintained"), {}) if isinstance(checks, list) else {}
    note = m.get("reason") if isinstance(m.get("reason"), str) else None
    out = {}
    for key, raw, more in (("maintained", m.get("score"), {"note": note}), ("score", data.get("score"), {})):
        v = _points(raw)
        if v is None:                                   # -1은 점수가 아니라 '재지 못함'
            out[key] = _unknown("Scorecard가 재지 못함(-1)" if raw == -1 else "Scorecard 응답에 값이 없거나 형식이 다름", url, at)
        else:
            out[key] = _known(v, url, at, measured=day, **more)
    return out


def collect(cands, get=http_get, clock=now, sleep=time.sleep):
    """후보마다 칸 넷을 채움. 받은 순서와 상관없이 cands 차례로 돌려줌. 값에 따라 후보를 빼지 않음."""
    gh, sc = Fetcher("GitHub", get, clock, sleep), Fetcher("Scorecard", get, clock, sleep)
    users, got = {}, {}
    for c in cands:
        r = repo_of(c["address"])
        if r:
            users.setdefault(r[0].lower(), []).append(c["item"])
    for c in sorted(cands, key=lambda c: not c.get("picked")):       # 고른 것부터(안정 정렬)
        r = repo_of(c["address"])
        if r and r[0].lower() not in got:
            cells, moved = github_cells(r[0], gh)
            cells.update(scorecard_cells(moved or r[0], sc))
            got[r[0].lower()] = (cells, moved)
    out = []
    for c in cands:
        r = repo_of(c["address"])
        row = {**c, "repo": None, "moved_to": None, "inside_repo": False, "shared_with": []}
        if r:
            key = r[0].lower()
            cells, moved = got[key]
            row.update(repo=r[0], inside_repo=r[1], shared_with=[i for i in users[key] if i != c["item"]],
                       moved_to=moved if moved and moved.lower() != key else None)
        else:
            why = NO_ADDRESS if not c["address"] else OTHER_HOST if OTHER_REPO_RE.match(c["address"]) else NOT_REPO
            cells = {k: _unknown(why) for k, _ in CELLS}
        row["cells"] = {k: dict(cells[k]) for k, _ in CELLS}
        out.append(row)
    return out


# ---------- 출력 ----------

def summary(rows):
    """후보 수 = 다 받음 + 일부만 받음 + 모름(한 칸도 못 받음)"""
    n = [sum(c["value"] is not None for c in r["cells"].values()) for r in rows]
    return {"candidates": len(rows), "repos": len({r["repo"].lower() for r in rows if r["repo"]}),
            "full": n.count(len(CELLS)), "partial": sum(0 < x < len(CELLS) for x in n), "unknown": n.count(0),
            "unknown_by_cell": {k: sum(r["cells"][k]["value"] is None for r in rows) for k, _ in CELLS}}


def summary_line(s):
    return (f"후보 {s['candidates']}개(저장소 {s['repos']}곳): 다 받음 {s['full']}, 일부만 받음 {s['partial']}, 모름 {s['unknown']}")


def _show(key, cell):
    v = cell["value"]
    if v is None:
        return f"모름({cell['reason']})"
    if key == "archived":
        return "예" if v else "아니오"
    if key == "last_change":
        return v
    return f"{v:g}/10({cell['measured'] or '날짜 모름'} 잼)"


def evidence(row):
    """기준표 '지금도 관리되나' 칸에 붙이는 근거 한 줄(쌍 파일의 alive_a·alive_b). 저장소 이름은 넣지 않음."""
    ats = [c["at"] for c in row["cells"].values() if c["at"]]
    if not ats:
        return f"공개 기록 모름: {row['cells']['last_change']['reason']}"
    parts = [f"{name} {_show(k, row['cells'][k])}" for k, name in CELLS]
    if row["inside_repo"]:
        parts.append("저장소 안 일부를 가리키는 후보라 저장소 전체의 기록")
    if row["shared_with"]:
        parts.append("다른 후보와 주소가 같아 이 후보의 저장소인지 확인 필요")
    return ", ".join(parts) + f". 받은 때 {max(ats)[:10]}"


def _md(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def table(rows):
    lines = ["| 번호 | 후보 | 저장소 | " + " | ".join(n for _, n in CELLS) + " | 덧붙임 |", "|" + "---|" * (len(CELLS) + 4)]
    for r in rows:
        notes = []
        if r["moved_to"]:
            notes.append(f"{r['moved_to']}로 옮겨짐")
        if r["shared_with"]:
            notes.append(f"{', '.join(map(str, r['shared_with']))}번과 같은 저장소(주소가 이 후보의 것인지 확인)")
        if r["inside_repo"]:
            notes.append("저장소 전체의 값")
        lines.append("| " + " | ".join(_md(x) for x in (
            r["item"], r["name"] or "이름 없음", r["repo"] or "없음", *(_show(k, r["cells"][k]) for k, _ in CELLS),
            "; ".join(notes) or "없음")) + " |")
    return "\n".join(lines) + "\n"


def main(argv=None, get=http_get, sleep=time.sleep):
    ap = argparse.ArgumentParser(prog="python -m fogmap.health", description="후보 건강도 근거 모으기(이슈 #241)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("record", help="조사 기록의 후보")
    p.add_argument("path")
    p.add_argument("--out", help="JSON 파일. 표는 늘 화면에")
    p = sub.add_parser("addr", help="주소를 직접 줌")
    p.add_argument("address", nargs="+")
    p.add_argument("--out", help="JSON 파일. 표는 늘 화면에")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        if a.cmd == "record":
            events = load(a.path)
            bad = [no for no, ev, _ in events if ev is None]
            if bad:
                raise HealthError(f"{a.path} {bad[0]}줄을 읽을 수 없음")
            cands = candidates([ev for _, ev, _ in events])
            if not cands:
                raise HealthError(f"{a.path}에 후보가 없음")
        else:
            cands = [{"item": i, "name": u, "address": u, "from_step": None, "picked": False}
                     for i, u in enumerate(a.address, 1)]
        if a.out:                                       # 다 받은 뒤에 못 쓰는 일이 없게 먼저 확인
            os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
            open(a.out, "a", encoding="utf-8").close()
        rows = collect(cands, get, sleep=sleep)
        for r in rows:
            r["evidence"] = evidence(r)
        s = summary(rows)
        if a.out:
            with open(a.out, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"summary": s, "candidates": rows}, ensure_ascii=False, indent=1) + "\n")
    except HealthError as e:
        print(f"만들지 않음: {e}", file=sys.stderr)
        return 1
    except UnicodeDecodeError:
        print(f"만들지 않음: {a.path}이 UTF-8 글이 아님", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"파일을 열 수 없음: {e.filename} ({e.strerror})", file=sys.stderr)
        return 2
    sys.stdout.write(table(rows))
    print(summary_line(s))
    return 0


if __name__ == "__main__":
    sys.exit(main())
