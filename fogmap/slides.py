"""조사 기록 하나를 슬라이드 몇 장으로(결정 097, 이슈 #448). 고른 것과 까닭을 글보다 빨리 이해하게 한다.

    python -m fogmap.slides 기록.jsonl 슬라이드.html [--pdf 슬라이드.pdf] [--setup 셋업폴더] [--browser 실행파일] [--level light|service|expert]

장의 차례: 만들려는 것 → 이미 있는 비슷한 프로젝트 → 자리 한눈에 → 고른 것과 이유 → 비워 둔 자리 → 버린 대안 → 본 범위(켜지는 칸의 판, 안개 지도) → 셋업을 받아 돌리는 법

지킬 것(tests/test_slides.py 가 만든 HTML 을 다시 읽어 본다)
- 화면의 글은 모두 어디서 왔는지 표시가 있다. 표시 없는 글, 다른 곳의 글을 섞은 글은 두지 않는다
    data-from, data-field   조사 기록의 그 줄(seq), 그 칸에 있는 글 그대로. 길면 앞 문장까지만 옮기고 '줄임'을 붙인다
    data-num                세는 코드(fogmap.count)의 값. 여기서 세지 않는다
    data-key                세는 코드가 붙인 이름
    data-setup              셋업의 안내 글이나 묶음 정의에 있는 글
    data-term               낱말 사전(fogmap/terms.py)의 풀이
    data-state, data-at     기록의 상태를 말하는 정해진 문장('고른 것 없음' 등)과 어디의 상태인지(항목 번호, 줄, 자리). 참인지 기록에서 다시 따질 수 있어야 한다
    data-fixed              제목, 칸 이름, 안내 문구. 이 조사에 대한 사실을 말하지 않고 숫자도 적지 않는다. 쓸 수 있는 것은 시험의 허용 목록(LABELS)뿐이다
- 기록, 센 값, 셋업의 글은 쓰기 전에 통째로 clean 을 지난다. 비밀값, 이메일, 사용자 폴더 이름은 화면에도 링크에도 속성에도 남지 않는다
- 새로 요약하거나 고쳐 쓰지 않는다. 언어 모델을 부르지 않는다
- 바깥 글꼴, 스크립트, 그림을 불러오지 않는다. PDF 는 이 PC 에 있는 크롬 계열 브라우저의 인쇄로 만들고, 없으면 만들지 않는다
"""

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import alike, mask, terms
from .bundle import ASSIGN_RE, REF_RE
from .count import RecordError, count_events, with_cells
from .names_only import cleaned, whole
from .record import ALL_SLOTS, load, slots_of
from .view import DARK, INSTEAD_RE, ROWS, SameFileError, WEB_RE, board_rows, cell_state, num, refuse_overwrite

FIRST = re.compile(r"^\d+번 대신[^.]*\.\s")     # 버린 까닭의 첫 문장. 이것만 옮기면 무엇이 갈랐는지가 빠진다
SENTENCE = re.compile(r"(?<=[.!?])\s+")
ENCODED = re.compile(r"[^\s/]*%[0-9A-Fa-f]{2}[^\s/]*")     # %로 바꿔 적은 글자가 든 낱말
PDF_SECONDS = 40
BROWSERS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "chrome", "msedge")
BROWSER_FILES = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium",
                 "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                 r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe", r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")


def by_hand(page):
    return f"브라우저로 {os.path.basename(page)} 을 열고 인쇄에서 'PDF로 저장'을 고르면 된다"


# ---------- 출처가 붙은 글 조각 ----------

def _e(x):
    return html.escape(str(x), quote=True)


def fixed(text, tag="span", cls=""):
    return f'<{tag}{f" class={chr(34)}{cls}{chr(34)}" if cls else ""} data-fixed>{_e(text)}</{tag}>'


def state(text, at=None, tag="span", cls=""):
    """기록의 상태를 말하는 정해진 문장. at 은 항목 번호, 기록의 줄, 자리 가운데 그 말이 가리키는 것."""
    where = "" if at is None else f' data-at="{_e(at)}"'
    return f'<{tag}{f" class={chr(34)}{cls}{chr(34)}" if cls else ""} data-state{where}>{_e(text)}</{tag}>'


def clean(x):
    """내보일 것에서 비밀값을 뺀다(목록과 사전은 열쇠까지). 주소는 mask.public_url 대로, 나머지는 셋업의 비밀값 검사가 잡는 꼴을 (가림)으로."""
    if isinstance(x, dict):
        return {clean(k): clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [clean(v) for v in x]
    if not isinstance(x, str):
        return x
    x = mask.mask(mask.public_urls(x))
    for _, rx in [*mask.TOKENS, ("", mask.JWT)]:
        x = rx.sub("(가림)", x)
    x = ENCODED.sub(lambda m: "(가림)" if mask.has_token(m[0]) else m[0], x)
    return ASSIGN_RE.sub(lambda m: "(가림)" if (v := m[2].strip("\"',;")) and not REF_RE.match(v) else m[0], x)


def web(url):
    """누를 수 있는 주소만. 가운데가 가려졌거나 값을 지우고 적은 주소는 본 쪽을 열지 못하므로 링크로 쓰지 않는다."""
    url = alike.screen(url or "")
    return url if WEB_RE.match(url) and "(가림" not in url and whole(url) else ""


def brief(text, limit):
    """앞 문장들만. 문장 가운데서 자르지 않는다. (글, 줄였나)"""
    if len(text) <= limit:
        return text, False
    start = m.end() if (m := FIRST.match(text)) else 0
    ends = [m.start() for m in SENTENCE.finditer(text) if m.start() > start] or [len(text)]
    end = max([n for n in ends if n <= limit], default=ends[0])
    return text[:end], end < len(text)


class Deck:
    """장을 쌓는다. 쓴 줄을 모아 맨 끝의 근거 목록을 만들고, 처음 나온 용어를 그 장의 아래에 푼다."""

    def __init__(self, events, counts, level=None, setup=None, private=False):
        self.events, self.counts, self.level, self.setup, self.private = events, counts, level, setup, private
        self.slides, self.cited, self.known = [], {}, set()
        self.name, self.url, self.read, self.judge, self.last = {}, {}, {}, {}, {}
        for e in events:
            step, item = e.get("step"), e.get("item")
            if step in ("collect", "rescue"):
                if e.get("name"):
                    self.name[item] = e
                self.url.setdefault(item, e.get("source"))
            elif step == "read" and e.get("result") == "read":
                self.read[item], self.url[item] = e, e.get("source")
            elif step in ("judge", "pick"):
                (self.judge if step == "judge" else self.last)[item] = e
        self.picked = {i: e for i, e in self.last.items() if e["result"] == "picked"}

    def rec(self, event, field, text=None, limit=None, cls="", mark=True):
        """기록의 한 칸에 있는 글. field 는 'plan.purpose' 처럼 점으로 잇는다. text 를 주면 그 칸 글의 한 부분이어야 한다."""
        whole = alike.one_line(value(event, field))
        text = whole if text is None else alike.one_line(text)
        if text not in whole:
            raise ValueError(f"기록 {event['seq']}번 줄의 {field} 에 없는 글")
        cut = False
        if limit:
            text, cut = brief(text, limit)
        self.cited.setdefault(event["seq"], {})[field] = event
        return (f'<span data-from="{event["seq"]}" data-field="{_e(field)}"{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}>{_e(text)}</span>'
                + (fixed("(줄임)", cls="cut") if cut else "") + (f'<a class="src" href="#l{event["seq"]}">{event["seq"]}</a>' if mark else ""))

    def item(self, i, cls="name"):
        """항목의 번호와 이름. 누르면 읽은 페이지. 까닭의 글이 다른 항목을 번호로 부르므로 번호를 함께 보인다."""
        if i not in self.name:
            return state("이름이 적혀 있지 않은 항목", i, cls=cls)
        said, url = self.rec(self.name[i], "name", cls=cls), web(self.url.get(i))
        no = f'<span class="no">{self.rec(self.name[i], "item", mark=False)}{fixed("번")}</span> '
        if not url:
            return no + said
        shown, _, mark = said.partition('<a class="src"')
        return no + f'<a class="go" href="{_e(url)}" target="_blank" rel="noopener noreferrer">{shown}</a><a class="src"{mark}'

    def add(self, title, body, lead="", more=False, cls=""):
        """장 하나. 이 장에서 처음 나온 용어를 아래에 푼다."""
        here = terms.found(html.unescape(re.sub(r"<[^>]+>", " ", body))) + [t for own, t in terms.OWN.items() if f"data-fixed>{own}<" in body]
        new = [t for t in dict.fromkeys(here) if t not in self.known]
        self.known |= set(new)
        words = "".join(f'<div><dt data-term="{_e(t)}">{_e(t)}</dt><dd data-term="{_e(t)}">{_e(terms.said(t, self.level))}</dd></div>' for t in new)
        self.slides.append(
            f'<section class="slide {cls}"><header>{fixed(title, "h2")}{fixed("이어짐", cls="more") if more else ""}</header>'
            + (fixed(lead, "p", "lead") if lead else "") + f'<div class="body">{body}</div>'
            + (f'<aside class="terms">{fixed("처음 나온 말 풀이. 조사 기록이 아니라 낱말 사전의 글", "p")}<dl>{words}</dl></aside>' if words else "")
            + "</section>")

    def pages(self, title, rows, size, wrap, lead="", last=""):
        """한 장에 size 줄까지. 넘치면 여러 장에 고르게 나눈다. last 는 마지막 장에만 붙는 글."""
        n = -(-len(rows) // size) or 1
        parts = [rows[len(rows) * k // n:len(rows) * (k + 1) // n] for k in range(n)]
        for n, part in enumerate(parts):
            self.add(title, wrap("".join(part)) + (last if n == len(parts) - 1 else ""), "" if n else lead, more=n > 0)

    # ---------- 장 ----------
    def intent(self):
        scopes = [e for e in self.events if e.get("step") == "scope"]
        if not scopes or self.private:
            return
        scope, out = scopes[-1], []
        out.append(f'<p class="big">{self.rec(scope, "plan.purpose")}</p>')
        for e in self.events:
            if e.get("step") == "human" and e.get("result") == "asked" and e.get("quote"):
                who = "사람이 한 말" if str(e.get("by")).startswith("human:") else "다른 AI가 맡기며 한 말"
                out.append(f'{state(who, e["seq"], "h3")}<blockquote>{self.rec(e, "quote", limit=220)}</blockquote>')
        if (scope.get("plan") or {}).get("useful_rule"):
            out.append(f'{fixed("쓸모를 가른 기준", "h3")}<p>{self.rec(scope, "plan.useful_rule", limit=160)}</p>')
        for e in self.events:
            if e.get("step") == "human" and e.get("result") == "scope-unconfirmed":
                out.append(f'{state("사람의 확인 없이 진행한 까닭", e["seq"], "h3")}<p>{self.rec(e, "reason", limit=120)}</p>')
        self.add("만들려는 것", "".join(out), cls="first")

    def similar(self):
        title, lead = "이미 있는 비슷한 프로젝트와 다른 점", "새로 만들기 전에 먼저 볼 것. 조사가 연 페이지에 적힌 것만 옮김. 다른 점은 AI 초안"
        found, _ = alike.items(self.events)
        rows = []
        for i, r in sorted(((i, r) for i, r in found.items() if r["read"]), key=lambda x: (alike._rank(x[1]), x[0])):
            judge, pick = self.judge.get(i), self.last.get(i)
            fit = (state("쓸모 있음으로 봄" if judge.get("useful") else "쓸모 없음으로 봄", i, cls="tag") + self.rec(judge, "reason", limit=110)
                   if judge and judge.get("reason") else state("읽었으나 판정한 까닭이 없음", i))
            if alike.DIFFERS in r["facts"]:
                note = next(e for e in reversed(self.events) if e.get("step") == "read" and e.get("item") == i and alike.DIFFERS in alike.said(e.get("note")))
                differs = self.rec(note, "note", r["facts"][alike.DIFFERS], limit=90)
            elif i in self.picked:
                differs = state("이번에 고름", i, cls="tag on") + state("다른 점은 아직 적지 않음", i)
            elif pick and pick.get("reason"):
                differs = state("고르지 않은 까닭", i, cls="tag") + self.rec(pick, "reason", limit=80)
            else:
                differs = state("다른 점은 아직 적지 않음", i)
            rows.append(f"<tr><th>{self.item(i)}</th><td>{fit}</td><td>{differs}</td></tr>")
        left = [i for i, r in found.items() if not r["read"]]
        last = f'<p class="note">{state("찾았지만 읽지 않은 것")} {" ".join(self.item(i) for i in left)}</p>' if left else ""
        if not rows:
            none = ("찾았지만 하나도 읽지 못함. 무엇이 같고 다른지는 확인 못 함" if found else
                    "하나도 찾지 못함. 없다는 뜻은 아님" if alike.SLOT in slots_of(self.events) else "이 조사는 비슷한 프로젝트를 따로 적지 않음. 있는지는 확인 못 함")
            return self.add(title, state(none, None, "p", "big") + last)
        head = "".join(fixed(x, "th") for x in ("이름", "의도와 겹치는 정도", "무엇이 다른가"))
        self.pages(title, rows, 4, lambda x: f"<table><thead><tr>{head}</tr></thead><tbody>{x}</tbody></table>", lead, last)

    def closed(self):
        """고른 것 없이 끝맺은 자리 {열쇠: 그 까닭이 적힌 멈춤 사건}. 뒤의 말이 앞의 말을 덮는다."""
        have = {e.get("slot") for e in self.picked.values()}
        said = {k: e for e in self.events if e.get("step") == "stop" for k in e.get("closed") or {}}
        return {k: said[k] for k in ALL_SLOTS if k in said and k not in have}

    def of_slot(self, key):
        return sorted((i for i, e in self.picked.items() if e.get("slot") == key), key=lambda i: (not str(self.picked[i].get("reason")).startswith("첫째"), i))

    def glance(self):
        closed, tiles = self.closed(), []
        names = slots_of(self.events)
        for key in (k for _, keys in ROWS for k in keys if k in names):      # 본 범위의 판과 같은 자리에
            name, mine = names[key], self.of_slot(key)
            if mine:
                said = "".join(f"<li>{self.item(i)}</li>" for i in mine[:3]) + (f'<li>{state("그 밖에 더 있음", key)}</li>' if len(mine) > 3 else "")
                tiles.append(f'<div class="tile on">{fixed(name, "h3")}<ul>{said}</ul></div>')
            elif key in closed:
                word = closed[key]["closed"][key].split(":")[0]
                tiles.append(f'<div class="tile">{fixed(name, "h3")}<p>{self.rec(closed[key], "closed." + key, word)}</p></div>')
            else:
                tiles.append(f'<div class="tile">{fixed(name, "h3")}<p>{state("고른 것 없음", key)}</p></div>')
        self.add("자리마다 고른 것 한눈에", f'<div class="tiles">{"".join(tiles)}</div>', "자리는 이 일을 만드는 데 필요한 것의 종류. 칠한 칸은 고른 것이 있는 자리")

    def chosen(self):
        names = slots_of(self.events)
        order = [(names[k], i) for k in names for i in self.of_slot(k)]
        order += [(ALL_SLOTS.get(e.get("slot"), "자리를 적지 않은 것"), i) for i, e in self.picked.items() if e.get("slot") not in names]
        rows = []
        for slot, i in order:
            e = self.picked[i]
            quote = f'<p class="quote">{fixed("원문", cls="tag")}{self.rec(e, "quote", limit=140)}</p>' if e.get("quote") else ""
            rows.append(f'<li>{fixed(slot, "span", "slot")}<div><h3>{self.item(i)}</h3><p>{self.rec(e, "reason", limit=150)}</p>{quote}</div></li>')
        if not rows:
            return self.add("고른 것과 이유", state("고른 것 없음", None, "p", "big"))
        self.pages("고른 것과 이유", rows, 3 if any(e.get("quote") for e in self.picked.values()) else 5, lambda x: f'<ul class="picks">{x}</ul>', "이름을 누르면 조사가 읽은 페이지")

    def empty(self):
        rows = [f'<li>{fixed(ALL_SLOTS[k], "span", "slot")}<div><p>{self.rec(e, "closed." + k, limit=130)}</p></div></li>' for k, e in self.closed().items()]
        if rows:
            self.pages("비워 둔 자리와 까닭", rows, 7, lambda x: f'<ul class="picks tight">{x}</ul>', "찾아봤지만 고를 것이 없었거나, 이 일에 필요 없다고 본 자리")

    def dropped(self):
        rows = []
        for i, e in sorted(self.last.items()):
            if e["result"] != "unpicked":
                continue
            at = next((int(n) for n in INSTEAD_RE.findall(str(e.get("reason"))) if int(n) in self.picked and int(n) != i), None)
            rows.append(f"<tr><th>{self.item(i)}</th><td>{self.item(at) if at else state('적혀 있지 않음', i)}</td><td>{self.rec(e, 'reason', limit=130)}</td></tr>")
        useless = [i for i, e in self.judge.items() if not e.get("useful") and i not in self.last]
        last = f'<p class="note">{state("읽어 보니 쓸모가 없던 것")} {" ".join(self.item(i) for i in useless[:12])}{" " + state("그 밖에 더 있음") if len(useless) > 12 else ""}</p>' if useless else ""
        if not rows:
            return self.add("버린 대안과 까닭", state("쓸모 있다고 보고도 고르지 않은 것은 없음", None, "p", "big") + last)
        head = "".join(fixed(x, "th") for x in ("버린 것", "대신 고른 것", "까닭"))
        self.pages("버린 대안과 까닭", rows, 5, lambda x: f"<table><thead><tr>{head}</tr></thead><tbody>{x}</tbody></table>", "쓸모는 있지만 이번에는 고르지 않은 것", last)

    def board(self):
        """켜지는 칸의 판(map.html 과 같은 짝, view.ROWS). 읽은 자리는 켜지고 못 본 곳은 비어 있다. 자리를 적지 않은 기록이면 빈 글."""
        c, closed, names, out = self.counts, self.closed(), slots_of(self.events), []
        for title, keys in board_rows(c):
            cells = []
            for key in keys:
                lit = cell_state(c, key)
                mine = self.of_slot(key)
                word = self.rec(closed[key], "closed." + key, closed[key]["closed"][key].split(":")[0].strip(), mark=False) if key in closed else ""
                if lit == "clear":
                    said = f'{fixed("원문")} {num(["cells", "by_slot", key, "read"], c["cells"]["by_slot"][key]["read"])}'
                    word = "" if mine else word or state("고른 것 없음", key)
                else:
                    said, word = word or state(DARK[lit], key), ""
                if mine:
                    word = f'{fixed("고른 것")} {num(["pick_slots", "by_slot", key], c["pick_slots"]["by_slot"][key])}'
                won = ""
                if mine and mine[0] in self.name:
                    e = self.name[mine[0]]
                    won = f'<p class="won">{self.rec(e, "name", alike.one_line(e["name"]).split(" — ")[0], mark=False)}{" " + fixed("등") if len(mine) > 1 else ""}</p>'
                cells.append(f'<div class="cell is-{lit}">{fixed(names[key], "h4")}<p>{said}{fixed(",") + " " + word if word else ""}</p>{won}</div>')
            out.append(f'{fixed(title, "h3")}<div class="cells">{"".join(cells)}</div>')
        if not out:
            return ""
        keys = (("won", "고른 것"), ("is-clear", "원문을 읽음"), ("is-thin", "나왔지만 읽은 원문 없음"), ("is-unseen", "못 본 곳"))
        legend = "".join(f'<span class="key"><i class="{cls}"></i>{fixed(name)}</span>' for cls, name in keys)
        return f'<p class="legend">{legend}</p><div class="board">{"".join(out)}</div>'

    def seen(self):
        """어디까지 봤나. 판 한 장과 수 한 장. 수는 모두 세는 코드의 값이고, 여기서는 막대의 길이만 정한다."""
        c, title = self.counts, "본 범위와 안개 지도"
        lead = "안개 지도는 어디까지 보고 어디를 못 봤는지 보이는 그림. 다 봤다는 뜻이 아님"
        if board := self.board():
            self.add(title, board, lead)
        s, flow, picks = c["three"]["seen"], c["flow"], c["picks"]["count"]
        bars = [("모은 후보", ["flow", "candidates"], flow["candidates"]), ("거르기를 지나 볼 것", ["three", "seen", "in_scope"], s["in_scope"]),
                ("열어서 읽은 것", ["three", "seen", "read"], s["read"]), ("쓸모 있다고 본 것", ["flow", "useful"], flow["useful"]), ("고른 것", ["picks", "count"], picks)]
        top = max(v for _, _, v in bars) or 1
        rows = "".join(f'<li>{fixed(name)}<i style="width:{62 * v / top:.1f}%"></i>{num(path, v)}</li>' for name, path, v in bars)
        said = [f'{fixed("볼 것 가운데 읽은 비율")} {num(["three", "seen", "rate"], s["rate"], "pct")}{fixed(", 다른 목록에만 있던 것까지 넣으면")} '
                f'{num(["three", "seen", "with_known_unseen", "rate"], s["with_known_unseen"]["rate"], "pct")}']
        if unseen := s["with_known_unseen"]["known_unseen"]:
            said.append(f'{fixed("다른 목록에만 있어 안 봄", cls="k")} {num(["three", "seen", "with_known_unseen", "known_unseen"], unseen)}')
        for why, n in s["not_read"].items():
            path = ["three", "seen", "not_read", why]
            said.append(f'{fixed("읽지 못한 까닭", cls="k")} <span data-key="{_e(json.dumps(path, ensure_ascii=False))}">{_e(why)}</span> {num(path, n)}')
        for name, v in c["three"]["overlap"].items():
            at, path = next(e for e in self.events if e.get("step") == "crosscheck" and e.get("list") == name), ["three", "overlap", name]
            said.append(f'{fixed("견준 목록", cls="k")} {self.rec(at, "list")} {fixed("의")} {num(path + ["entries"], v["entries"])}{fixed("개 가운데 우리 후보에도 있던 것")} {num(path + ["found"], v["found"])}')
        if not c["three"]["overlap"]:
            said.append(state("견줄 목록 없음. 얼마나 놓쳤는지 알 수 없음"))
        scope = next((e for e in reversed(self.events) if e.get("step") == "scope"), None)
        if names_only := (scope or {}).get("plan", {}).get("unexplored"):
            said.append(f'{fixed("이름만 알고 보지 않은 곳", cls="k")} ' + ", ".join(self.rec(scope, "plan.unexplored", n, mark=n == names_only[-1]) for n in names_only).replace(", <", f'{fixed(",")} <'))
        self.add(title, f'<ul class="bars">{rows}</ul><ul class="said">{"".join(f"<li>{x}</li>" for x in said)}</ul>', "" if board else lead, more=bool(board))

    def run(self):
        title, lead = "셋업을 받아 돌리는 법", "셋업은 고른 것을 바로 쓸 수 있게 묶은 폴더"
        if not self.setup:
            rows = "".join(f'<li>{self.item(e["item"])} {fixed("깔 이름", cls="k")} {self.rec(e, "target", cls="code")}</li>' for e in self.events if e.get("step") == "target")
            body = state("셋업 폴더는 아직 없음", None, "p", "big") + fixed("조사한 AI에게 셋업까지 만들어 달라고 하면 까는 법과 함께 생김", "p")
            return self.add(title, body + (f'{state("공식 등록소에서 확인한 이름", None, "h3")}<ul class="said">{rows}</ul>' if rows else ""), lead)
        from .bundle import BOX_UP, beside, boxed, commands_of, venv_python
        from .bundle_example import run_line
        comps, ex = self.setup.get("components", []), self.setup.get("example")
        code = lambda lines: "<pre>" + "\n".join(f"<span data-setup>{_e(x)}</span>" for x in lines) + "</pre>"     # noqa: E731
        steps = [fixed("셋업 폴더를 열고 안내 글(GUIDE.md) 읽기")]
        if keys := {k["name"]: k for x in comps for k in x.get("keys", [])}:
            steps.append(fixed("키 받기") + " " + " ".join(f"<span data-setup>{_e(k)}</span>" for k in keys))
        if commands := commands_of(self.setup, comps):
            other = fixed("맥과 리눅스에서는 .venv/bin/python 으로 바꿔 침", "p", "lead") if any("Scripts" in x for x in commands) else ""
            if (v := venv_python(self.setup)) and any(x.startswith("py -") for x in commands):
                other = fixed("둘째 줄의 판이 첫 줄과 다르면 깔지 않고 GUIDE.md 를 봄", "p", "lead") + other + fixed("맥과 리눅스의 첫 줄", "p", "lead") + code([f"python{v} -m venv .venv"])
            steps.append(fixed("그 폴더에서 깔기") + code(commands) + other)
        if boxed(self.setup, comps):
            steps[-1] += fixed("깔지 않고 컨테이너로 한 번에(도커가 있을 때. 아직 지어 보지 않음)", "p", "lead") + code([BOX_UP])
            if line := beside(comps):
                steps.append(fixed("이 PC에 깔았으면 함께 쓰는 컨테이너 띄우기") + code([line]))
        elif any(x.get("run") for x in comps):
            steps.append(fixed("컨테이너 띄우기") + f'<pre>{fixed("docker compose up -d")}</pre>')
        if ex and "service" not in ex:
            steps.append(f'{fixed("첫 작업 예제 돌려 보기")} <span data-setup>{_e(alike.one_line(ex["title"]))}</span>' + code([run_line(ex)]))
        elif self.setup.get("no_example"):
            steps.append(f'{fixed("돌려 볼 예제가 없는 까닭", cls="k")} <span data-setup>{_e(alike.one_line(self.setup["no_example"]))}</span>')
        if hand := [x for x in comps if not x.get("package") and not x.get("run")]:
            steps.append(fixed("직접 열거나 받을 것") + " " + " ".join(f"<span data-setup>{_e(alike.one_line(x['name']))}</span>" for x in hand))
        self.add(title, f'<ol class="steps">{"".join(f"<li>{x}</li>" for x in steps)}</ol>', lead)

    def basis(self):
        """슬라이드에 쓴 줄마다 그 칸의 글 전부. PDF 에도 붙임으로 들어가, PDF 만 받은 사람도 번호를 눌러 근거를 본다."""
        out = []
        for seq, fields in sorted(dict(self.cited).items()):
            event = next(iter(fields.values()))
            url = web(event.get("source"))
            link = f'<a href="{_e(url)}" target="_blank" rel="noopener noreferrer">{fixed("본 곳")}</a>' if url else ""
            out.append(f'<li id="l{seq}"><b data-from="{seq}" data-field="seq">{seq}</b> ' + " ".join(self.rec(event, f, mark=False) for f in fields if f != "item") + f" {link}</li>")
        return (f'<section class="basis">{fixed("근거: 슬라이드에 쓴 조사 기록의 줄", "h2")}'
                f'{fixed("작은 번호는 조사 기록(record.jsonl)의 줄 번호. 번호를 누르면 여기로 옴", "p")}<ul>{"".join(out)}</ul></section>')


def value(event, field):
    """기록의 칸 하나를 글로. 목록이면 빈칸으로 잇는다."""
    got = event
    for key in field.split("."):
        got = got[key]
    return " ".join(map(str, got)) if isinstance(got, list) else str(got)


CSS = """
:root{--fog:#f4f6f8;--paper:#fff;--ink:#14191f;--ink-2:#3c4853;--haze:#4b5966;--mist:#c6d0d8;--mist-2:#e2e8ed;--edge:#66747f;--pine:#0f5478;--pine-2:#dfebf2;--lit:#1d526f;--on-lit:#fff;--half:#c3d3de;--on-half:#14191f;--mark:#f3b63f;--on-mark:#14191f}
*{box-sizing:border-box}
html{scroll-snap-type:y proximity;print-color-adjust:exact;-webkit-print-color-adjust:exact}
body{margin:0;background:var(--fog);color:var(--ink);font:19px/1.5 "Malgun Gothic","맑은 고딕","Apple SD Gothic Neo","Noto Sans KR","Segoe UI",sans-serif;word-break:keep-all;overflow-wrap:anywhere;counter-reset:page}
.slide{position:relative;display:flex;flex-direction:column;width:1280px;max-width:100%;min-height:720px;margin:24px auto;padding:40px 64px 48px;background:var(--paper);scroll-snap-align:center;counter-increment:page}
.slide::after{content:counter(page);position:absolute;right:64px;bottom:18px;color:var(--haze);font-size:14px}
header{display:flex;align-items:baseline;gap:14px;border-bottom:2px solid var(--ink);padding-bottom:10px}
h2{margin:0;font-size:34px;line-height:1.25;letter-spacing:-.02em}
h3{margin:18px 0 4px;font-size:18px;color:var(--ink-2)}
p{margin:0 0 8px}
.more,.lead,.note{color:var(--haze);font-size:17px}
.lead{margin:10px 0 0}
.body{flex:1;padding-top:14px}
.big{font-size:29px;line-height:1.45;font-weight:700;letter-spacing:-.01em}
blockquote{margin:0;padding:12px 18px;background:var(--fog);font-size:20px}
.name{font-weight:700}
a{color:inherit;text-underline-offset:3px;text-decoration-color:var(--mist)}
.src{margin-left:3px;color:var(--haze);font-size:12px;font-weight:400;vertical-align:super;line-height:0;text-decoration:none}
.cut{margin-left:4px;color:var(--haze);font-size:14px}
.tag{display:inline-block;margin-right:7px;padding:0 7px;border:1px solid var(--mist);border-radius:3px;color:var(--ink-2);font-size:14px}
.tag.on{border-color:var(--pine);background:var(--pine-2);color:var(--pine)}
table{width:100%;border-collapse:collapse;font-size:18px}
th,td{padding:9px 14px 9px 0;border-bottom:1px solid var(--mist-2);text-align:left;vertical-align:top}
thead th{color:var(--haze);font-size:15px;font-weight:400}
tbody th{width:24%;font-weight:400}
td:nth-child(2){width:33%}
.note{margin-top:14px}
.note .no{margin-left:8px}
.note .name{font-weight:400}
.tiles{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:4px}
.tile{min-height:96px;padding:7px 11px;border:1px dashed var(--edge);border-radius:3px;color:var(--haze);font-size:14px}
.tile.on{border:1px solid var(--pine);background:var(--pine-2);color:var(--ink)}
.tile h3{margin:0 0 3px;font-size:14px;font-weight:400;color:inherit}
.tile ul{margin:0;padding:0;list-style:none;line-height:1.25}
.picks{margin:0;padding:0;list-style:none}
.picks li{display:grid;grid-template-columns:200px 1fr;gap:20px;padding:12px 0;border-bottom:1px solid var(--mist-2)}
.picks h3{margin:0 0 2px;font-size:22px;color:var(--ink)}
.picks p{margin:0}
.picks.tight li{padding:8px 0;font-size:18px}
.slot{color:var(--pine);font-size:16px;padding-top:4px}
.quote{color:var(--ink-2);font-size:16px}
.legend{margin:0;font-size:15px;color:var(--ink-2)}
.key{display:inline-flex;align-items:center;gap:6px;margin-right:18px}
.key i{width:15px;height:15px;border:1px solid var(--edge);border-radius:2px}
.board h3{margin:10px 0 4px;font-size:15px;font-weight:400}
.cells{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:4px}
.cell{display:flex;flex-direction:column;align-items:flex-start;min-height:108px;padding:7px 11px;border:1px solid var(--edge);border-radius:3px;font-size:14px;line-height:1.3}
.cell h4{margin:0 0 2px;font-size:15px}
.cell p{margin:0}
.cell .won{margin-top:auto;padding:0 6px;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.won{background:var(--mark);color:var(--on-mark);border-radius:2px}
.is-clear{background:var(--lit);border-color:var(--lit);color:var(--on-lit)}
.is-thin{background:var(--half);color:var(--on-half)}
.cell.is-unseen,.key .is-unseen{border-style:dashed;color:var(--ink-2)}
.bars{margin:0;padding:0;list-style:none}
.bars li{display:flex;align-items:center;padding:2px 0}
.bars span{flex:0 0 200px;color:var(--ink-2)}
.bars i{height:24px;margin-right:10px;background:var(--pine);min-width:2px}
.bars .n{font-size:24px}
.said{margin:14px 0 0;padding-left:22px;font-size:17px}
.said li{margin:5px 0}
.k{margin-right:6px;color:var(--haze)}
.no{color:var(--haze);font-size:.8em;font-weight:400}
.steps{margin:0;padding-left:28px;font-size:20px}
.steps li{margin:0 0 14px}
pre{margin:6px 0 0;padding:12px 16px;background:var(--ink);color:#fff;font:17px/1.55 ui-monospace,Consolas,Menlo,monospace;white-space:pre-wrap}
.code{font-family:ui-monospace,Consolas,Menlo,monospace}
.terms{margin-top:16px;padding-top:10px;border-top:1px solid var(--mist);font-size:15px;color:var(--ink-2)}
.terms p{margin:0 0 4px;color:var(--haze);font-size:13px}
.terms dl{display:grid;grid-template-columns:1fr 1fr;gap:3px 32px;margin:0;padding-right:40px}
.terms dl div{display:flex;gap:10px}
.terms dt{flex:0 0 auto;font-weight:700}
.terms dd{margin:0}
.basis{width:1280px;max-width:100%;margin:24px auto;padding:32px 64px;font-size:15px;color:var(--ink-2)}
.basis h2{font-size:22px;color:var(--ink)}
.basis ul{padding:0;list-style:none}
.basis li{padding:6px 0;border-bottom:1px solid var(--mist)}
.basis li:target{background:#fbf0d3}
@media screen and (max-width:900px){.slide,.basis{padding:28px 20px 48px;min-height:0}.terms dl,.picks li{grid-template-columns:1fr}.tiles,.cells{grid-template-columns:1fr 1fr}}
@page{size:1280px 720px;margin:0}
@media print{body{background:none}.slide{width:1280px;margin:0;break-after:page;break-inside:avoid}.basis{page:basis;margin:0;padding:0}.basis li{break-inside:avoid}}
@page basis{size:1280px 720px;margin:44px 64px}
"""


def build(events, counts=None, level=None, setup=None, private=False, kind=None, css=None):
    """슬라이드 HTML. setup 은 bundle.json 의 내용, private 는 남에게 건네는 셋업에 넣을 것(사람이 한 말과 목적을 뺀다). kind 와 css 는 앞 판의 모양(slides_6)이 준다."""
    counts = counts or count_events([(n, e, None) for n, e in enumerate(events, 1)], True)
    events, counts, setup = clean(events), clean(with_cells(counts, events)), clean(setup)
    deck = (kind or Deck)(events, counts, level, setup, private)
    for make in (deck.intent, deck.similar, deck.glance, deck.chosen, deck.empty, deck.dropped, deck.seen, deck.run):
        make()
    return ('<!DOCTYPE html>\n<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
            f"<title>조사 결과 슬라이드</title><style>{css or CSS}</style></head><body>\n" + "\n".join(deck.slides) + "\n" + deck.basis() + "\n</body></html>\n")


# ---------- PDF ----------

def browsers():
    """이 PC 에 있는 크롬 계열 브라우저들. 새로 깔지 않는다."""
    found = [*filter(None, map(shutil.which, BROWSERS)), *(p for p in map(os.path.expandvars, BROWSER_FILES) if os.path.isfile(p))]
    return list({os.path.realpath(p): p for p in found}.values())


def print_pdf(page, out, programs=None):
    """브라우저의 인쇄로 PDF 를 만든다. 못 만들었으면 까닭, 만들었으면 None. 앞에 만든 PDF 는 새 슬라이드와 다르므로 먼저 지운다."""
    if os.path.exists(out):
        os.remove(out)
    programs = browsers() if programs is None else programs
    for program in programs:
        if data := _printed(program, page):
            with open(out, "wb") as f:
                f.write(data)
            return None
    return "이 PC 의 브라우저가 PDF 를 만들지 못함" if programs else "이 PC 에서 크롬 계열 브라우저를 찾지 못함"


def _printed(program, page):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as own:      # 쓰던 브라우저의 로그인과 설정을 건드리지 않는다
        made = os.path.join(own, "slides.pdf")
        try:
            subprocess.run([program, "--headless", "--disable-gpu", "--no-first-run", "--disable-extensions", "--disable-background-networking",
                            f"--user-data-dir={os.path.join(own, 'profile')}", "--no-pdf-header-footer", f"--print-to-pdf={made}", Path(page).resolve().as_uri()],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=PDF_SECONDS)
        except (OSError, subprocess.TimeoutExpired):
            pass                                 # 다 쓰고도 안 꺼지는 때가 있어, 파일로 가린다
        try:
            with open(made, "rb") as f:
                data = f.read()
        except OSError:
            return None
        return data if data.startswith(b"%PDF-") and b"%%EOF" in data[-1024:] else None


def write(events, folder, counts=None, setup=None, level=None, pdf=print_pdf):
    """폴더에 slides.html 과 slides.pdf 를 만들고, 사람에게 보일 줄들을 돌려준다."""
    page, out = os.path.join(folder, "slides.html"), os.path.join(folder, "slides.pdf")
    with open(page, "w", encoding="utf-8", newline="\n") as f:
        f.write(build(events, counts, level, setup))
    why = pdf(page, out)
    return f"슬라이드: {page}\n" + (f"슬라이드 PDF: 만들지 않음. {why}. {by_hand(page)}" if why else f"슬라이드 PDF: {out}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.slides", description="조사 기록을 슬라이드로")
    ap.add_argument("record")
    ap.add_argument("html")
    ap.add_argument("--pdf")
    ap.add_argument("--browser", help="PDF 를 만들 크롬 계열 브라우저의 실행 파일. 비우면 이 PC 에서 찾음")
    ap.add_argument("--setup", help="이 조사로 만든 셋업 폴더")
    ap.add_argument("--level", choices=[k for k in terms.LENGTHS if k], help="낱말 풀이의 길이. 웹의 조사 앞에서 묻는 수준과 같은 말")
    a = ap.parse_args(argv)
    try:
        refuse_overwrite([x for x in (a.html, a.pdf) if x], [a.record])
        rows, setup = [(no, cleaned(ev), err) for no, ev, err in load(a.record)], None
        counts = count_events(rows, True)
        if a.setup:
            with open(os.path.join(a.setup, "bundle.json"), encoding="utf-8") as f:
                setup = json.load(f)
            if setup.get("run") != rows[0][1]["run"]:
                raise SameFileError(f"다른 조사의 셋업임: {setup.get('run')}")
        with open(a.html, "w", encoding="utf-8", newline="\n") as f:
            f.write(build([e for _, e, _ in rows], counts, a.level, setup))
    except (OSError, ValueError, RecordError, SameFileError) as e:
        print(f"만들지 못함: {e}", file=sys.stderr)
        return 2
    print(f"슬라이드: {a.html}")
    if a.pdf:
        if why := print_pdf(a.html, a.pdf, [a.browser] if a.browser else None):
            print(f"PDF 는 만들지 못함: {why}. {by_hand(a.html)}", file=sys.stderr)
            return 1
        print(f"PDF: {a.pdf}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
