"""쓰던 AI 안에서 부르는 도구 열이 하는 일(결정 069, 이슈 #295). 이 PC 에서 돌고, 파일은 작업 폴더에만 쓴다.

    <작업 폴더>/fogmap-runs/<조사 이름>/record.jsonl   조사 기록(순서와 검사는 fogmap.steps)
                                     /map.html        안개지도 한 장
                                     /found.md        고른 것과 고르지 않은 까닭
                                     /slides.html     같은 기록을 슬라이드 몇 장으로(fogmap/slides.py). 브라우저가 있으면 slides.pdf 도
                                     /fix/            셋업의 첫 예제와 기대 결과를 떼어 둔 것, 고친 횟수(fogmap/fixing.py)
                         /my-tools.json               쓰던 도구. 사람이 맞다고 한 것만. 조사 기록에 넣지 않아 링크로도 나가지 않는다
    <작업 폴더>/fogmap-setup/                          셋업 묶음(이름을 바꿀 수 있음)

바깥으로 나가는 것은 셋뿐이다.
- order·share: 우리 서버로. 무엇을 보낼지 먼저 보이고, 사람이 고른 답이 있을 때만 보낸다. 보낸 일은 기록에 남긴다
- setup: 꾸러미와 이미지의 공식 등록소에 그 판이 있는지, 판들이 함께 풀리는지. 꾸러미 이름만 나간다
서버가 없거나 닿지 않으면 읽을 순서만 이 PC 에서 목적과 낱말이 겹치는 차례로 대신하고 나머지는 그대로 된다.
"""

import hashlib
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from . import alike, bundle, bundle_example, fixing, link, mask, mytools, places, resolve, slides, steps, view
from .count import count_events, report
from .names_only import cleaned
from .record import ALL_SLOTS, closed_slots, ordered_by, recalled, slots_of

RUNS, SETUP = "fogmap-runs", "fogmap-setup"
MINE = "my-tools.json"
# 의도의 칸과 정도. 이름과 뜻은 웹의 첫 화면(NewCase.tsx, m02_cases/clarify.py FIELDS, level.py TEXT)과 같다. 같은지는 tests/test_one_way_in.py 가 본다
INTENT = {"situation": "어떤 상황인가", "want": "무엇을 하고 싶은가", "outcome": "어떻게 되면 좋은가", "who_where": "누가, 어디서", "scope_when": "어디까지, 언제", "have": "이미 가진 것", "cannot": "쓸 수 없는 것"}
LEVELS = {"light": "가볍게 체험이나 발표용", "service": "실제로 쓸 서비스", "expert": "전문가나 연구 수준"}
SERVER = "https://setupmap.example.com"
NAME_RE = re.compile(r"^[0-9A-Za-z가-힣][0-9A-Za-z가-힣_-]{0,39}$")
TIMEOUT = 15
EDIT_FOUND = "이 글은 지도를 만들 때마다 새로 써지니, 고친 것은 셋업의 GUIDE.md 나 다른 파일에 둡니다."
RANK_MAX = 200       # 서버가 한 번에 받는 후보 수(judge-api.md)
# 자리 → 판정 모델이 받는 후보 종류. 여기 없는 자리(인프라의 아래 항목 넷도)는 방법. 웹의 KIND_OF(worker/research_loop.py)와 같아야 같은 순서가 나온다
KIND_OF = {"data": "dataset", "tool": "package", "model": "model", "skill": "package", "infra": "package"}
KIND_NAMES = {"dataset": "데이터", "package": "도구", "model": "사전학습 모델", "method": "방법"}


class Answer(str):
    """글에 칸을 붙인 답. 글로만 쓰던 곳은 그대로 글이다."""

    def __new__(cls, text, fields):
        made = super().__new__(cls, text)
        made.fields = fields
        return made


class ToolError(Exception):
    """AI 와 사람에게 그대로 보이는 말."""


# ---------- 바깥에 묻기 ----------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                                  # 토큰과 구상 글이 다른 주소로 따라가지 않게


def ask_web(method, url, body=None, token=None):
    """(상태 코드, JSON). 닿지 않으면 (0, None). 시험이 바꿔 끼우는 자리."""
    head = {"Accept": "application/json", "User-Agent": "fogmap"}
    if token:
        head["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        data, head["Content-Type"] = json.dumps(body, ensure_ascii=False).encode("utf-8"), "application/json"
    try:
        with urllib.request.build_opener(_NoRedirect).open(
                urllib.request.Request(url, data, head, method=method), timeout=TIMEOUT) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None
    except (OSError, ValueError):
        return 0, None


class Toolbox:
    def __init__(self, folder=None, env=None, web=ask_web, by=None, gpu=mytools.graphics, uv=resolve.run_uv, uv_all=None, npm=None, node=None, python=mytools.python_here,
                 pdf=slides.print_pdf):
        env = os.environ if env is None else env
        self.folder = os.path.abspath(folder or env.get("CLAUDE_PROJECT_DIR") or os.getcwd())
        self.server = (env.get("FOGMAP_SERVER") or SERVER).rstrip("/")
        self.web, self.by, self.env, self.gpu, self.uv, self.python, self.pdf = web, by or "ai:모름", env, gpu, uv, python, pdf
        self.uv_all = uv_all or (resolve.run_uv_everywhere if uv is resolve.run_uv else uv)      # 시험이 uv 를 바꿔 끼우면 이것도 진짜를 부르지 않는다
        real = uv is resolve.run_uv
        self.prints = {}      # npm 등록소가 말한 {(이름, 판): 지문}. 잠금 파일의 것과 맞댄다
        self.npm, self.node = npm or (resolve.run_npm if real else lambda *a: None), node or (resolve.node_here if real else lambda: None)

    # ---- 자리 ----
    def _runs(self):
        root = os.path.join(self.folder, RUNS)
        found = [n for n in (os.listdir(root) if os.path.isdir(root) else [])
                 if NAME_RE.match(n) and os.path.isfile(os.path.join(root, n, "record.jsonl"))]
        return sorted(found, key=lambda n: os.path.getmtime(os.path.join(root, n, "record.jsonl")))

    def _run(self, run):
        """조사 이름과 기록 파일. 이름이 없으면 마지막에 쓴 것."""
        have = self._runs()
        run = run or (have[-1] if have else None)
        if run not in have:
            raise ToolError("그 이름의 조사가 없음. " + (f"있는 것: {', '.join(have)}" if have else "fogmap_start 로 시작"))
        return run, os.path.join(self.folder, RUNS, run, "record.jsonl")

    def _finished(self, run, what):
        run, path = self._run(run)
        events = cleaned(steps.read_events(path))      # 값을 지우고 적기 전(0.7.7까지)의 기록도 만드는 것과 보내는 것에는 값이 없게. 기록 파일은 고치지 않는다
        if left := steps.missing(events):
            raise ToolError(f"아직 {what} 만들 수 없음. 남은 일:\n" + "\n".join(f"- {t}" for t in left) + "\n\n" + steps.guide(events))
        return run, path, events

    def _ordered(self, path, result, why=None):
        """읽을 차례를 무엇이 정했나를 기록에 남긴다. 바로 앞에 적은 것과 같으면 또 적지 않는다."""
        last = next((e for e in reversed(steps.read_events(path)) if e.get("step") == "order"), {})
        if (last.get("result"), last.get("reason")) != (result, why):
            steps.append(path, {"step": "order", "result": result, "by": "rule:fogmap_order", "source": f"{self.server}/api/v1/agent/rank" if result == "judge-model" else "이 PC",
                                **({"reason": why} if why else {})}, tool=True)

    # ---- 쓰던 도구 ----
    def _home(self):
        """기록 폴더. 처음 만들 때 저장소에 딸려 올라가지 않게 막아 둔다. 올리려면 .gitignore 를 지우면 됨."""
        root = os.path.join(self.folder, RUNS)
        os.makedirs(root, exist_ok=True)
        ignore = os.path.join(root, ".gitignore")
        if not os.path.exists(ignore):
            with open(ignore, "w", encoding="utf-8") as f:
                f.write("*\n")
        return root

    def _mine(self):
        """사람이 맞다고 한 도구. 없거나 읽을 수 없으면 None."""
        try:
            with open(os.path.join(self.folder, RUNS, MINE), encoding="utf-8") as f:
                got = json.load(f)
            return got if isinstance(got.get("found"), dict) and isinstance(got["found"].get("tools"), dict) else None
        except (OSError, ValueError, AttributeError):
            return None

    def _mine_line(self):
        if not (mine := self._mine()):
            return ""
        return ("\n\n쓰던 도구(사람이 맞다고 함. 후보를 견줄 때 여기에 맞는지 본다. 기록에는 옮겨 적지 않는다):\n" + mytools.told(mine["found"])
                + (f"\n- 사람이 고친 말: {mine['fix']}" if mine.get("fix") else ""))

    def tools(self, approved=None, answer=None, fix=None):
        """처음 부르면 알아낸 것을 보이기만 한다. 사람이 맞다고 한 말이 있어야 남긴다."""
        found = mytools.look(self.folder, self.env, self.gpu)
        code = _mark("my-tools", found)
        if approved != code or not (answer or "").strip():
            return ("작업 폴더에서 이렇게 알아봤다. 이 PC 안에서만 읽었고 어디에도 보내지 않음. 사람에게 그대로 보이고 맞는지 묻는다.\n\n" + mytools.told(found)
                    + f"\n\n- 맞다고 하면: approved 에 {code}, answer 에 사람이 한 말을 그대로 넣어 다시 부른다\n"
                    "- 틀린 곳을 말해 주면: 그 말을 fix 에 그대로 함께 넣는다\n- 답이 없거나 물을 사람이 없으면: 그냥 넘어간다. 안 적어도 조사된다")
        kept = {"found": found, "answer": cleaned(answer.strip()), "fix": cleaned((fix or "").strip()) or None, "at": datetime.now().isoformat(timespec="seconds")}
        path = os.path.join(self._home(), MINE)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(kept, f, ensure_ascii=False, indent=1)
        return f"남김: {path}\n후보를 견주고 셋업을 묶을 때 여기에 맞춘다. 지우려면 이 파일을 지우면 된다."

    def _fit(self, made):
        """셋업에 넣은 꾸러미가 쓰던 것과 어긋나는 곳. 막지는 않는다."""
        if not (mine := self._mine()):
            return []
        found, out = mine["found"], []
        have = {mytools.key(n): v for n, v in found["tools"].items() if v}
        kinds = {"pypi": {"Python"}, "npm": {"JavaScript", "TypeScript"}}
        for p in (c["package"] for c in made if c.get("package")):
            now = have.get(mytools.key(p["name"]))
            if p["registry"] == "pypi" and now and now != p["version"]:
                out.append(f"{p['name']}: 쓰던 가상환경에는 {now}, 셋업에는 {p['version']}")
            if found.get("languages") and not kinds[p["registry"]] & set(found["languages"]):
                out.append(f"{p['name']}: 쓰던 언어({', '.join(found['languages'])})의 꾸러미가 아님")
        return out

    # ---- 도구 ----
    def start(self, purpose, name=None, asked_by="human:사용자", intent=None, level=None):
        if not isinstance(purpose, str) or not purpose.strip():
            raise ToolError("만들고 싶은 것을 한 줄 이상 적어야 함")
        intent = {} if intent is None else intent      # 빈 목록이나 0 을 빈 칸으로 받으면 잘못 넣은 의도가 조용히 사라진다
        if not isinstance(intent, dict) or set(intent) - set(INTENT) or not all(isinstance(v, str) for v in intent.values()):
            raise ToolError("intent 에는 사람이 말한 칸만 글로 적음: " + ", ".join(f"{k}({v})" for k, v in INTENT.items()))
        if level is not None and not (isinstance(level, str) and level in LEVELS):
            raise ToolError("level 은 " + ", ".join(f"{k}({v})" for k, v in LEVELS.items()) + " 가운데 하나. 사람이 고르지 않았으면 비움")
        said = [purpose.strip(), *(f"{INTENT[k]}: {intent[k].strip()}" for k in INTENT if intent.get(k, "").strip()), *([f"정도: {LEVELS[level]}"] if level else [])]
        name = name or datetime.now().strftime("r-%m%d-%H%M%S")
        if not NAME_RE.match(name):
            raise ToolError("조사 이름은 글자·숫자·-·_ 로 40자까지")
        home = os.path.join(self.folder, RUNS, name)
        path = os.path.join(home, "record.jsonl")
        if os.path.exists(path):
            raise ToolError(f"조사 {name} 이 이미 있음. 이어서 하려면 fogmap_next")
        self._home()
        os.makedirs(home, exist_ok=True)
        first = {"step": "human", "result": "asked", "by": asked_by, "source": "대화", "quote": " / ".join(said)}
        made, _ = steps.append(path, first, name, self.by)
        return (f"조사 이름: {name}\n기록: {path}\n이 PC 에만 있고 어디에도 보내지 않음.\n\n"
                + ("" if self._mine() else "이 폴더에서 쓰던 도구를 알아보려면 fogmap_tools. 안 해도 조사된다.\n")
                + "볼 곳을 모르면 fogmap_places 를 먼저 부른다.\n\n" + steps.guide(made) + self._mine_line())

    def places(self, words=""):
        found = places.find(words)
        keys = {name: key for key, name in ALL_SLOTS.items()}
        lines = [f"- [{keys[slot]} {slot}] {name} {url} - {look} ({field})" for slot, name, url, look, field in found]
        return ("미리 열어 확인해 둔 볼 곳 " + str(len(found)) + "곳. 출발점일 뿐이니 이 목적에 맞는 것만 고르고, 없는 분야는 직접 찾아 더한다.\n"
                + "\n".join(lines))

    def next(self, run=None):
        run, path = self._run(run)
        return f"조사 이름: {run}\n\n" + steps.guide(steps.read_events(path)) + self._mine_line()

    def add(self, events, run=None, by=None):
        run, path = self._run(run)
        if isinstance(events, str):                  # 목록을 글로 감싸 보내는 AI 가 있다
            try:
                events = json.loads(events)
            except ValueError:
                raise ToolError("events 를 JSON 으로 읽을 수 없음") from None
        made, added = steps.append(path, events, run, by or self.by, kept=(kept := self._kept_kind(run, path)))
        # 끝까지 묻지 않았으면 멈출 때 적는다. 지도를 만드는 일은 기록을 고치지 않는다. 앞 판에서 물은 기록은 답을 받았는지 알 수 없어 적지 않는다
        if any(e["step"] == "stop" for e in added) and ordered_by(made) is None and not any(e.get("result") == "send-purpose" for e in made):
            self._ordered(path, "by-words", "읽을 차례를 판정 모델에게 묻지 않음")
        told = steps.kind_changed(events, made)
        if kept and any(e["step"] == "scope" and kept[2] in e.get("reason", "") for e in added):
            told = f"알림: 같은 말로 시작한 앞 조사 {kept[2]}에서 고쳐 준 종류를 이어 적음. 다시 묻지 않는다."
        told = "\n".join(filter(None, [told, steps.values_erased(events, added), steps.notes_to_fix(made, added)]))
        numbers = [f"{e['item']}={e['name']}" for e in added if e["step"] in ("collect", "rescue") and e.get("name")]
        same = steps.where(made).phase == steps.where(made[:-len(added)]).phase
        return (f"넣음 {len(added)}개." + (" 붙인 번호: " + ", ".join(numbers) if numbers else "") + (f"\n{told}" if told else "") + "\n\n"
                + (steps.where_line(made) if same else steps.guide(made)))

    def _kept_kind(self, run, path):
        """첫 범위안을 적기 전이면, 같은 말로 시작한 앞 조사(가장 나중 것)에서 고친 종류. (종류, 사람의 답 사건, 조사 이름)."""
        events = steps.read_events(path)
        if any(e.get("step") == "scope" for e in events):
            return None
        asked = [e.get("quote") for e in events[:1]]
        for name in reversed(self._runs()):
            try:
                old = [] if name == run else steps.read_events(os.path.join(self.folder, RUNS, name, "record.jsonl"))
            except steps.Refused:      # 깨진 앞 기록이 새 조사를 막지 않게
                old = []
            if old and asked == [old[0].get("quote")] and asked[0]:
                return (*fixed, name) if (fixed := steps.fixed_kind(old)) else None
        return None

    def order(self, run=None, purpose=None, approved=None, answer=None):
        """읽을 순서. approved 는 미리보기가 준 번호, answer 는 사람이 한 말."""
        run, path = self._run(run)
        events = cleaned(steps.read_events(path))
        facts = steps._Facts(events)
        names = {e["item"]: e["name"] for e in events if e.get("step") in ("collect", "rescue") and e.get("name")}
        # 후보를 모을 때 적은 자리에서 종류를 정한다. 자리를 적지 않은 것은 비워 둔다(지어 보내면 엉뚱한 기록을 봄)
        kinds = {e["item"]: KIND_OF.get(e["slot"], "method") for e in events if e.get("step") in ("collect", "rescue") and e.get("slot") in ALL_SLOTS}
        waiting = sorted(facts.inside - facts.seen)[:RANK_MAX]
        if not waiting:
            raise ToolError("읽을 차례를 정할 항목이 없음. " + steps.where_line(events))
        said = cleaned(purpose) or facts.plan.get("purpose") or ""
        # 줄을 살려 보냄: 판정 모델은 세 줄(상황, 하고 싶은 것, 바라는 결과)일 때만 바라는 결과를 따로 읽는다. 사람에게는 한 줄로 보인다
        body = {"purpose": "\n".join(" ".join(line.split()) for line in said.splitlines() if line.strip()),
                "candidates": [{"name": names[i], **({"kind": kinds[i]} if i in kinds else {})} for i in waiting]}
        note = next((e["note"] for e in events if e.get("step") == "scope" and e.get("note")), "")
        plain = self._by_words(f"{body['purpose']} {note}", names, self._by_place(events, waiting))
        choice = link.choice(self.env)
        if choice == "off":
            self._ordered(path, "by-words", "판정 모델을 쓰지 않게 꺼 둠")
            return self._told(plain, names, "판정 모델 없이 목적과 낱말이 겹치는 것부터 세움(쓰지 않게 꺼 둠. 아무것도 보내지 않음). 이대로 읽어도 된다.")
        url = f"{self.server}/api/v1/agent/rank"
        code = _mark(url, body)
        sending = f"읽을 순서를 물으려고 목적 글과 후보 이름, 종류 {len(waiting)}개를 {url} 로 보냄"
        if choice == "on":                           # 부른 쪽이 미리 허락해 둔 것. 사람이 이번에 한 말로 적지 않는다
            steps.append(path, {"step": "human", "result": "send-purpose", "by": "rule:FOGMAP_JUDGE", "source": "환경 변수", "note": f"미리 허락해 둠. {sending}"}, run)
        elif approved != code or not (answer or "").strip():
            return ("아직 아무것도 보내지 않음. 판정 모델에게 읽을 순서를 물으려면 아래가 서버로 나간다. 사람에게 그대로 보이고 고르게 한다. 로그인이나 등록은 필요 없고 서버는 이 글을 적어 두지 않는다.\n\n"
                    f"보내는 곳: {url}\n목적 글: {' '.join(said.split())}\n후보 이름(종류) {len(waiting)}개: "
                    + ", ".join(names[i] + (f"({KIND_NAMES[kinds[i]]})" if i in kinds else "") for i in waiting)
                    + f"\n\n- 보낸다고 하면: approved 에 {code}, answer 에 사람이 한 말을 그대로 넣어 다시 부른다(purpose 를 바꿔 보내려면 처음부터 다시)\n"
                    "- 보내지 않는다고 하거나 물을 사람이 없으면: 아래 차례로 읽는다\n\n" + self._told(plain, names, "보내지 않을 때의 차례(목적과 낱말이 겹치는 것부터)"))
        else:
            self._consent(path, run, "send-purpose", answer, sending)
        token, why = link.token(self.env, self.web, self.server)
        status, got = self.web("POST", url, body, token) if token else (None, None)
        try:
            order = [o["index"] for o in got["order"]]
            if sorted(order) != list(range(len(waiting))):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            why = why or {0: "닿지 않음", 401: "토큰이 폐기됐거나 틀림", 429: "오늘 물을 수 있는 수를 다 씀"}.get(status, f"답 {status}")
            self._ordered(path, "by-words", f"서버에서 차례를 받지 못함({why})")
            return self._told(plain, names, f"서버에서 순서를 받지 못해({why}) 목적과 낱말이 겹치는 것부터 세움. 이대로 읽어도 된다.")
        self._ordered(path, "judge-model")
        return self._told([waiting[i] for i in order], names, "판정 모델이 정한 읽을 차례. 고르라는 뜻은 아니고 먼저 읽을 것부터다.")

    def map(self, run=None):
        run, path, events = self._finished(run, "지도를")
        home = os.path.dirname(path)
        page, found = os.path.join(home, "map.html"), os.path.join(home, "found.md")
        counts = view.build(path, page, made := self._setup_of(run, SETUP))
        with open(found, "w", encoding="utf-8", newline="\n") as f:
            f.write(found_text(events, counts))
        deck = slides.write(events, home, counts, made and made["bundle"], pdf=self.pdf)
        return Answer("\n".join(alike.lines(events, edit=EDIT_FOUND)) + (f"\n{got[1]}. 사람에게 그대로 알린다." if (got := ordered_by(events)) else "") + f"\n안개지도: {page}\n고른 것 정리: {found}\n{deck}\n브라우저로 열면 되고 인터넷이 없어도 보인다.\n\n기록에서 센 숫자(손으로 고치지 않는다):\n"
                + report(counts), alike.fields(events))

    def _setup_of(self, run, folder):
        """이 조사로 만든 셋업(지도의 '바로 할 일'에 보인다). 없거나 다른 조사의 것이면 None."""
        try:
            with open(os.path.join(self.folder, folder, "bundle.json"), encoding="utf-8") as f:
                made = json.load(f)
            return {"folder": folder.replace(os.sep, "/"), "bundle": made} if made.get("run") == run else None
        except (OSError, ValueError, AttributeError):
            return None

    def setup(self, components, run=None, folder=None, name=None, example=None, no_example=None):
        run, path, events = self._finished(run, "셋업을")
        out = os.path.abspath(os.path.join(self.folder, folder or SETUP))
        if os.path.commonpath([out, self.folder]) != self.folder or out == self.folder:
            raise ToolError("셋업은 작업 폴더 안의 새 폴더에만 만듦")
        try:
            fixing.place(self.folder, out)       # 바깥의 빈 폴더로 이어진 링크이면 셋업이 통째로 바깥에 써진다
        except fixing.FixError as e:
            raise ToolError(str(e)) from None
        if os.path.isdir(out) and os.listdir(out):
            raise ToolError(f"{out} 에 이미 파일이 있음. folder 에 다른 이름을 줄 것")
        if not isinstance(components, list) or not components or not all(isinstance(c, dict) for c in components):
            raise ToolError("components 는 고른 항목마다 객체 하나씩 든 목록이어야 함")
        picks = {e["item"]: e for e in events if e.get("step") == "pick"}
        picks = {i: e for i, e in picks.items() if e["result"] == "picked"}
        names = {e["item"]: e["name"] for e in events if e.get("name") and e.get("step") in ("collect", "rescue")}
        made, targets, needs = [], [], {}
        for c in components:
            if c.get("item") not in picks:
                raise ToolError(f"{c.get('item')!r} 은 고른 항목이 아님. 고른 것: " + ", ".join(f"{i}({names[i]})" for i in sorted(picks)))
            part, target = self._component(c, picks[c["item"]], names[c["item"]], events, needs)
            made.append(part)
            if target and not any(e.get("step") == "target" and all(e.get(k) == target[k] for k in ("item", "target", "source")) for e in events):
                targets.append(target)
        if any(c.get("package") for c in made) and not example and not (no_example or "").strip():
            raise ToolError("꾸러미가 든 셋업에는 깐 뒤 바로 돌려 볼 첫 작업 예제(example: title, explain, code, expect)를 함께 넣을 것. "
                            "뜻 있는 예제를 쓸 수 없으면 no_example 에 까닭을 한 줄 적는다")
        fits, command, locked, version, box = self._together(made)
        npm_fits, npm_lock = self._npm_together(made)
        fits = ". ".join(x for x in (fits, npm_fits) if x) or None
        defn = {"format": 10, "bundle": name or f"{run} 셋업", "version": 1, "project": run, "run": run, "components": made}
        full = steps.submit(events, targets, run, self.by)[0] if targets else events
        rows = [(n, e, None) for n, e in enumerate(full, 1)]
        if fits:
            defn["resolved"] = fits
        if command and command != "python":
            defn["python"] = command
        if locked:
            defn["locked"] = [{"name": n, "version": v, **({"marker": m[0]} if m and m[0] else {})} for n, v, *m in locked]
            if len(locked[0]) == 3:      # 조건 칸이 있으면 모든 운영체제에서 맞게 푼 것
                defn["everywhere"] = True
        if box:
            defn["container_python"] = box
        if npm_fits:
            defn["container_node"] = self.node() or resolve.NODE
        if npm_lock:
            defn["npm_lock"] = npm_lock
        if version:
            defn["python_version"] = version
        if (no_example or "").strip() and not example:
            defn["no_example"] = steps._one_line(no_example.strip())
        with tempfile.TemporaryDirectory() as base:      # 예제 코드는 검사가 읽을 동안만 둔다
            if example:
                defn["example"] = self._example(example, made, needs, base)
                try:
                    fixing.check_again(self.folder, os.path.dirname(path), os.path.relpath(out, self.folder), defn["example"].get("expect"), example["code"],
                                       defn["example"]["files"][0].endswith(".mjs"))
                except fixing.FixError as e:
                    raise ToolError(str(e)) from None
            try:
                files, warnings = bundle.make_files(defn, rows, "record.jsonl", base=base)
            except bundle.BundleError as e:
                raise ToolError("셋업을 만들지 않음:\n" + "\n".join(f"- {p}" for p in e.args[0])) from None
        if targets:
            steps.append(path, targets, run, self.by)
        for file, text in files.items():
            where = os.path.join(out, *file.split("/"))
            os.makedirs(os.path.dirname(where), exist_ok=True)
            with open(where, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        if example:
            where = os.path.relpath(out, self.folder)
            fixing.seal(self.folder, os.path.dirname(path), where, defn["example"], files["files/example/" + defn["example"]["files"][0]], made, needs)
        page = os.path.join(os.path.dirname(path), "map.html")
        now = self._setup_of(run, os.path.relpath(out, self.folder))
        deck = slides.write(full, os.path.dirname(path), view.build(path, page, now), now and now["bundle"], pdf=self.pdf)
        warnings = [*([fits] if fits else []), *warnings, *self._fit(made)]
        rest = [f"{i}({names[i]})" for i in sorted(set(picks) - {c["item"] for c in components})]
        return Answer("\n".join(alike.lines(events, edit="고칠 것은 셋업의 GUIDE.md 에서 바로 고칩니다.")) + f"\n셋업: {out}\n먼저 볼 것: {os.path.join(out, 'GUIDE.md')} (맨 위에 이미 있는 비슷한 프로젝트와 다른 점, 까는 법, 처음 해 볼 것, 필요한 키, 고른 이유)\n지도에도 바로 할 일을 적음: {page}\n{deck}\n남에게 보일 때는 셋업 안의 slides.html(만들려는 것과 사람이 한 말은 뺌)\n"
                "아직 깔거나 띄우지 않았다. 사람이 좋다고 하면 안내대로 깔고 불러와 본다."
                + (" 예제도 여기서는 돌리지 않았다. 깐 뒤 GUIDE.md 의 줄로 돌리고, 나온 글과 끝 코드를 fogmap_fix 에 넣어 맞는지 가린다." if example else "")
                + (f"\n묶음에 넣지 않은 고른 것: {', '.join(rest)} (방법·지표처럼 깔지 않는 것이면 그대로 두고 found.md 를 본다)" if rest else "")
                + ("\n알아 둘 것:\n" + "\n".join(f"- {w}" for w in warnings) if warnings else ""), alike.fields(events))

    def fix(self, run=None, folder=None, output=None, exit_code=None, cause=None, change=None, code=None, uses=None, stop=None):
        """첫 예제를 돌린 결과를 가리고, 안 돌면 고칠 것을 받는다. 돌리거나 깔지는 않는다(fogmap/fixing.py)."""
        run, path = self._run(run)
        out = os.path.abspath(os.path.join(self.folder, folder or SETUP))
        if os.path.commonpath([out, self.folder]) != self.folder or out == self.folder:
            raise ToolError("작업 폴더 안의 셋업만 고칠 수 있음")
        asked = [output is not None or exit_code is not None, any(x is not None for x in (cause, change, code, uses)), stop is not None]
        if sum(asked) != 1:
            raise ToolError("한 번에 하나만 넣을 것: 돌린 결과(output, exit_code), 고칠 것(cause, change, code), 멈추는 까닭(stop)")
        try:
            loop = fixing.Loop(self.folder, os.path.dirname(path), os.path.relpath(out, self.folder), self._fixed_code)
            if asked[0]:
                return loop.ran(output or "", exit_code)
            if asked[1]:
                return loop.change(cause, change, code, uses)
            if not stop.strip():
                raise ToolError("stop 에 고칠 수 없는 까닭을 적을 것")
            return loop.stop(stop)
        except fixing.FixError as e:
            raise ToolError(str(e)) from None

    def _fixed_code(self, code, uses, state):
        """고친 코드를 셋업을 만들 때와 같은 규칙으로 본다. 기대 결과는 떼어 둔 것을 쓴다."""
        made = [{"package": p} for p in state["packages"]]
        with tempfile.TemporaryDirectory() as base:
            given = {"title": state["title"], "explain": state["explain"], "code": code, "expect": state["expect"], "uses": uses if uses is not None else state["uses"],
                     "language": "python" if state["file"].endswith(".py") else "node"}
            row = self._example(given, made, state["needs"], base)
            if wrong := bundle_example._check_practice("example", row, {"components": made}, base):
                raise ToolError("고친 코드를 쓰지 않음:\n" + "\n".join(f"- {w}" for w in wrong))
        return row.get("uses") or {}

    def share(self, run=None, approved=None, answer=None):
        run, path, events = self._finished(run, "링크를")
        url = f"{self.server}/api/v1/agent/maps"
        if not (token := link.login(self.env)):
            raise ToolError("올리지 않음: 링크는 로그인한 사람만 만들 수 있음(웹의 [에이전트 토큰]을 환경 변수 FOGMAP_AGENT_TOKEN 에 넣음). 지도는 이 PC 의 map.html 로 볼 수 있음")
        body = {"events": events}
        code = _mark(url, body)
        if approved != code or not (answer or "").strip():
            quotes = [e["quote"] for e in events if e.get("quote") and e.get("step") == "human"]
            return ("아직 아무것도 올리지 않음. 올리면 아래가 서버에 남고, 링크를 아는 사람은 누구나 로그인 없이 본다. 사람에게 그대로 보이고 고르게 한다.\n\n"
                    f"올리는 곳: {url}\n들어가는 것: 조사 기록 {len(events)}줄(목적, 사람이 한 말, 후보와 이유, 연 주소)\n목적: "
                    f"{steps._Facts(events).plan.get('purpose')}\n사람이 한 말:\n" + "\n".join(f"- {q}" for q in quotes)
                    + f"\n\n올린다고 하면: approved 에 {code}, answer 에 사람이 한 말을 그대로 넣어 다시 부른다. 아니면 올리지 않는다.")
        status, got = self.web("POST", url, body, token)
        if status != 201 or not isinstance(got, dict) or not got.get("path"):
            raise ToolError(f"올리지 못함({'서버에 닿지 않음' if status == 0 else f'답 {status}'}). 지도는 이 PC 의 map.html 로 볼 수 있음")
        # 올린 뒤에 남긴다. 올리기 전에 남기면 올라간 기록에 이 말이 섞인다
        self._consent(path, run, "send-map", answer, f"지도를 {url} 에 올림. 지울 번호 {got.get('map_id')}")
        return (f"링크: {self.server}{got['path']}\n링크를 아는 사람은 누구나 봄. {got.get('expires_at')} 에 저절로 지워짐.\n"
                f"먼저 지우려면 DELETE {url}/{got.get('map_id')}")

    # ---- 돕는 것 ----
    def _consent(self, path, run, result, answer, note):
        steps.append(path, {"step": "human", "result": result, "by": "human:사용자", "source": "대화", "quote": answer.strip(), "note": note}, run)

    @staticmethod
    def _by_place(events, waiting):
        """찾은 차례. 볼 곳마다 하나씩 돌아가며 뽑아 먼저 본 곳에 쏠리지 않게 한다."""
        groups = {}
        for e in events:
            if e.get("step") in ("collect", "rescue") and e.get("item") in waiting:
                groups.setdefault((e.get("from") or [e.get("list")])[0], []).append(e["item"])
        out, queues = [], [list(dict.fromkeys(g)) for g in groups.values()]
        while any(queues):
            out += [q.pop(0) for q in queues if q]
        return list(dict.fromkeys(out))

    @staticmethod
    def _by_words(purpose, names, order):
        """목적과 이름의 낱말이 겹치는 것부터. 여러 후보에 흔한 낱말은 가볍게 본다. 겹침이 같으면 받은 차례 그대로."""
        def parts(text):
            words = re.findall(r"[a-z0-9]+|[가-힣]+", text.lower())
            return {p for w in words for p in ([w] if w.isascii() else [w[i:i + 2] for i in range(max(1, len(w) - 1))])}
        mine = {i: parts(names[i]) & parts(purpose) for i in order}
        common = {}
        for found in mine.values():
            for p in found:
                common[p] = common.get(p, 0) + 1
        return sorted(order, key=lambda i: -sum(1 / common[p] for p in mine[i]))

    @staticmethod
    def _told(order, names, head):
        return head + "\n" + "\n".join(f"{n}. {i}번 {names[i]}" for n, i in enumerate(order, 1))

    @staticmethod
    def _example(given, made, needs, base):
        """AI 가 쓴 첫 작업 예제를 묶음의 예제 칸으로. 코드는 base 에 쓰고, 검사는 묶음이 한다(fogmap/bundle_example.py 연습 예제)."""
        if not isinstance(given, dict) or not isinstance(given.get("code"), str) or not given["code"].strip():
            raise ToolError("example 은 title, explain, code, expect 가 든 객체여야 함")
        if unknown := set(given) - {"title", "explain", "code", "expect", "uses", "language"}:
            raise ToolError(f"example: 모르는 칸 {', '.join(sorted(unknown))}. 쓸 수 있는 것: title, explain, code, expect, uses, language")
        have = {c["package"]["name"]: c["package"]["registry"] for c in made if c.get("package")}
        registry = {"python": "pypi", "node": "npm"}.get(given.get("language"), "pypi" if "pypi" in have.values() or not have else "npm")
        mine = [n for n, r in have.items() if r == registry]
        uses, same = given.get("uses") or {}, bundle_example._same
        if not isinstance(uses, dict) or not all(isinstance(v, str) for v in uses.values()):
            raise ToolError('example: uses 는 {"코드에서 부르는 이름": "꾸러미 이름"} 꼴이어야 함')
        try:
            names = bundle_example.outside(given["code"], registry)
        except (SyntaxError, ValueError) as e:
            raise ToolError(f"example: 코드를 파이썬으로 읽을 수 없음({getattr(e, 'lineno', None) or '?'}줄)") from None
        along = sorted({n for m in mine for n in needs.get(m, [])})
        # 셋업의 꾸러미가 함께 까는 것(astropy 의 numpy)은 등록소의 답으로 알아본다
        uses = uses | {n: d for n in names - set(uses) if not any(same(n, m) for m in mine) for d in along if same(n, d)}
        if lost := sorted({v for v in uses.values() if not any(same(v, x) for x in mine + along)}):
            raise ToolError(f"example: 셋업의 꾸러미도 그것과 바로 함께 깔리는 것도 아님: {', '.join(lost)}. 셋업의 꾸러미: {', '.join(mine) or '없음'}")
        called = [m for m in mine if any(same(uses.get(n, n), m) for n in names)]
        ending, program = bundle_example.LANG[registry]
        os.makedirs(os.path.join(base, "example"))
        with open(os.path.join(base, "example", "example" + ending), "w", encoding="utf-8", newline="\n") as f:
            f.write(given["code"].replace("\r\n", "\n").rstrip() + "\n")
        return {**{k: steps._one_line(given[k]) for k in ("title", "explain", "expect") if k in given}, "dir": "example",
                "files": ["example" + ending], "packages": called or mine, **({"uses": uses} if uses else {}),
                "command": [program, "files/example/example" + ending], "seconds": bundle_example.PRACTICE_SECONDS}

    def _together(self, made):
        """(판들이 함께 풀리는지 본 한 줄, 이 PC 의 파이썬 명령, 딸려 오는 것까지의 판, 풀어 본 파이썬 판, 이미지의 파이썬 판). 모르는 것은 None, 안 풀리면 셋업을 막는다."""
        packs = [c["package"] for c in made if c.get("package")]
        python = [(p["name"], p["version"]) for p in packs if p["registry"] == "pypi"]
        said, command, locked, version, box = [], None, None, None, None
        if python:
            asked = re.match(r"\d+\.\d+", str(((self._mine() or {}).get("found") or {}).get("python") or ""))
            here, command = self.python(self.folder, self.env)     # 안내가 부르는 것
            version = asked[0] if asked else here
            got = resolve.together(python, version, self.uv, mine=version is not None and version == here)
            if got.state == "clash":
                raise ToolError(f"셋업을 만들지 않음. {got.told}. 판을 바꿔 다시 부를 것. 이미 연 페이지의 설명이 바꾼 판에도 맞는지 본다")
            said.append(got.told)
            box = got.better or version or f"{sys.version_info[0]}.{sys.version_info[1]}"      # 판을 모르면 풀어 본 판(이 도구가 도는 것)
            locked = (resolve.everywhere(python, box, self.uv_all) or got.pins or None) if got.state == "ok" else None
            if got.state == "ok" and here and version != here:
                said.append(f"이 PC 에서 {command} 을 치면 {here} 판이 돌아 위에서 본 판과 다름. {resolve.use_python(version)}")
            if command is None:
                said.append("이 PC 에서 python 도 python3 도 돌려 보지 못함. 안내의 첫 줄이 멈추면 파이썬부터 깔 것")
            elif command != "python" and version is None:
                said.append(f"이 PC 에서 python 은 없거나 돌지 않아 안내의 첫 줄에 {command} 를 씀")
            version = got.better or version      # 여기서는 맞는 설치 파일이 없어 다른 판을 권했으면, 가상환경도 그 판으로 만들게 한다
        return ". ".join(said) or None, command, locked, version, box

    def _npm_together(self, made):
        """(npm 꾸러미가 함께 풀리는지 본 한 줄, 잠금 파일). 꾸러미가 없으면 None, 부딪치면 셋업을 막는다."""
        packs = [(c["package"]["name"], c["package"]["version"]) for c in made if c.get("package") and c["package"]["registry"] == "npm"]
        if not packs:
            return None, None
        got = resolve.npm_together(packs, self.npm, self.prints)
        if got.state == "clash":
            raise ToolError(f"셋업을 만들지 않음. {got.told}. 판을 바꿔 다시 부를 것. 이미 연 페이지의 설명이 바꾼 판에도 맞는지 본다")
        return got.told, got.lock

    def _component(self, c, pick, name, events, needs):
        """(묶음 구성, 설치 대상 확인 사건 또는 None). needs 에 꾸러미마다 함께 깔리는 것을 적는다."""
        item, who = c["item"], f"{c['item']}번({name})"
        if unknown := set(c) - {"item", "package", "run", "use", "grade", "form", "keys", "parts"}:
            raise ToolError(f"{who}: 모르는 칸 {', '.join(sorted(unknown))}. 쓸 수 있는 것: item, package, run, use, grade, form, keys, parts")
        part = {"name": name, "kind": "tool", "pick": {"seq": pick["seq"], "item": item},
                "source": {"url": self._own_url(item, events), "grade": c.get("grade", "unverified")}}
        if c.get("use"):
            part["use"] = steps._one_line(c["use"])
        if c.get("keys") is not None:
            part["keys"] = steps._one_line(c["keys"])
        today = datetime.now().date().isoformat()
        if c.get("parts") is not None:
            if not isinstance(c["parts"], list) or not all(isinstance(p, dict) and isinstance(p.get("run"), dict) for p in c["parts"]):
                raise ToolError(f"{who}: parts 는 name, why, run 이 든 객체의 목록이어야 함")
            if c["parts"]:
                part["parts"] = [{**steps._one_line({k: v for k, v in p.items() if k != "run"}), "run": self._container(f"{who}의 딸린 부품", p["run"], today)[0]}
                                 for p in c["parts"]]
        if isinstance(c.get("package"), dict):
            p = c["package"]
            registry, pkg, version = (str(p.get(k) or "").strip() for k in ("registry", "name", "version"))
            made = {"pypi": f"https://pypi.org/pypi/{pkg}/{version}/json",
                    "npm": f"https://registry.npmjs.org/{pkg}/{version}"}.get(registry)
            if not made or not pkg or not version:
                raise ToolError(f"{who}: package 에는 registry(pypi 또는 npm), name, version(정확한 판)이 있어야 함")
            info = self._exists(who, f"{pkg} {version}", made)
            needs[pkg] = _goes_along(registry, info)
            if registry == "npm" and isinstance(info, dict) and isinstance(info.get("dist"), dict):
                self.prints[pkg, version] = info["dist"].get("integrity")
            # MCP 서버라고 적은 꾸러미만 그 종류를 남긴다(연결 설정을 만드는 데 쓴다)
            part |= {"form": "mcp_server" if c.get("form") == "mcp_server" else "library", "package": {"registry": registry, "name": pkg, "version": version, "origin": {"url": made, "seen": today}}}
            return part, {"step": "target", "item": item, "target": pkg, "source": made}
        if isinstance(c.get("run"), dict):
            run, path, origin = self._container(who, c["run"], today)
            part |= {"form": c.get("form", "app"), "run": run}
            return part, {"step": "target", "item": item, "target": path, "source": origin}
        part["form"] = c.get("form", "data_script")
        return part, None

    @staticmethod
    def _container(who, given, today):
        """(묶음의 run 칸, 이미지 경로, 확인한 주소)."""
        r = dict(given)
        image, origin = str(r.get("image") or ""), r.pop("origin_url", None)
        path = re.sub(r"(@sha256:[0-9a-f]{64})$|:[^:/@]+$", "", image)
        if not origin:
            raise ToolError(f"{who}: run 에 origin_url(이미지를 확인한 공식 주소)이 있어야 함. 예: https://hub.docker.com/_/{path or '이름'}")
        return {**r, "origin": {"url": origin, "seen": today}}, path, origin

    def _exists(self, who, what, url):
        status, got = self.web("GET", url)
        if status == 404:
            raise ToolError(f"{who}: 등록소에 {what} 이 없음({url}). 이름과 판을 다시 확인할 것")
        if status != 200:
            raise ToolError(f"{who}: 등록소에서 {what} 을 확인하지 못함({url}). 확인하지 않은 것은 셋업에 넣지 않음")
        return got

    @staticmethod
    def _own_url(item, events):
        own = steps.own_url(item, events)
        if own is None:
            raise ToolError(f"{item}번은 다른 항목과 같은 주소만 있어 무엇인지 가릴 수 없음. 그 항목만의 공식 페이지를 열어 read 를 더하고, "
                            "stop 을 다시 넣은 뒤 부를 것")
        return own


def _goes_along(registry, got):
    """등록소의 답에서 그 판과 바로 함께 깔리는 꾸러미 이름. 골라서 까는 것(extra)은 뺀다."""
    got = got if isinstance(got, dict) else {}
    if registry == "npm":
        return list(got["dependencies"]) if isinstance(got.get("dependencies"), dict) else []
    info = got.get("info") if isinstance(got.get("info"), dict) else {}
    lines = [x for x in info.get("requires_dist") or [] if isinstance(x, str) and "extra ==" not in x]
    return [m[0] for x in lines if (m := re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", x))]


def _mark(url, body):
    """보여 준 것과 보내는 것이 같은지 보는 번호."""
    return hashlib.sha256(json.dumps([url, body], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:8]


def found_text(events, counts):
    """고른 것과 고르지 않은 까닭. 기록에 있는 것만 옮긴다."""
    names, urls, judged, last = {}, {}, {}, {}
    for e in events:
        step, item = e["step"], e.get("item")
        if step in ("collect", "rescue") and e.get("name"):
            names[item] = e["name"]
            urls.setdefault(item, e["source"])
        elif step == "read":
            urls[item] = e["source"]
        elif step == "judge":
            judged[item] = e
        elif step == "pick":
            last[item] = e
    facts = steps._Facts(events)
    out = [f"# {facts.plan.get('purpose')}", "", *alike.lines(events, edit=EDIT_FOUND)]
    out += [f"{e['note']}" for e in events if e["step"] == "scope" and e.get("note")][:1] + [""]
    out += [got[1], ""] if (got := ordered_by(events)) else []
    known, closed = recalled(events), closed_slots(events)
    for key, slot in slots_of(events).items():
        out += [f"## {slot}", ""]
        rows = [f"- **{names[i]}** ({i}번) {e['reason']} <{urls[i]}>" + (f"\n  {view.FROM_MEMORY}: {view.FROM_MEMORY_MEANS}" if i in known else "") + (f"\n  원문: “{e['quote']}” <{e['source']}>" if e.get("quote") else
                                                                       f"\n  {steps.NO_QUOTE}" if steps.NO_QUOTE in str(e.get("note", "")) else "")
                for i, e in sorted(last.items()) if e["result"] == "picked" and e.get("slot") == key]
        out += (rows or [f"- 고른 것 없음. {closed[key]}" if key in closed else "- 고른 것 없음"]) + [""]
    if facts.stop and facts.stop.get("note"):
        out += [f"멈추며 남긴 말: {facts.stop['note']}", ""]
    out += ["## 고르지 않은 것과 까닭", ""]
    out += [f"- {names[i]} ({i}번) {e['reason']}" for i, e in sorted(last.items()) if e["result"] == "unpicked"]
    out += [f"- {names[i]} ({i}번) 쓸모 없음: {e.get('reason')}" for i, e in sorted(judged.items()) if not e.get("useful") and i not in last]
    out += ["", "## 어디까지 봤나", "", "```", report(counts), "```", ""]
    return mask.public_urls("\n".join(out))
