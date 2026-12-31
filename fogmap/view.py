"""조사 기록 하나를 읽어 한 장짜리 HTML 화면(시안)을 만든다.

    python -m fogmap.view 기록.jsonl 화면.html

차례는 처음 보는 사람에게 필요한 순서(이슈 #295): 무엇을 부탁했나 → 어디까지 봤나(켜지는 칸의 판, 이슈 #593) → 고른 것과 까닭(무엇 대신인지) → 바로 할 일 → 본 곳과 못 본 곳
→ 버린 것과 까닭 → 숫자(본 비율, 걸러진 흐름, 세 숫자와 넷째 숫자, 통과율이 낮은 출처, 표본·사람 개입·멈춤) → 항목의 계보.

지킬 것
- 화면의 숫자는 모두 fogmap.count.count_events 결과(칸의 수는 with_cells)에서 가져온다(설계 4절 지킬 것 1). 여기서 사건을 다시 세지 않는다.
  더하기·나누기도 하지 않는다(머리 숫자 두 안 모두 count 결과의 값). 숫자는 data-num 칸에 넣고 어느 값인지 경로를 적어
  테스트가 세는 코드의 값과 맞춰 본다. 기록에서 온 글(이유·출처·조건 이름)은 data-label 칸에 넣는다.
- 바깥 글꼴·스크립트·그림을 불러오지 않는다(인터넷 없이 열림).
- 계보는 항목별 사건을 HTML 안 JSON으로 넣고, 고를 때만 그린다(사건 수만 개여도 열리게).
"""

import argparse
import html
import json
import os
import re
import sys

from . import kinds
from .count import MISSED_NOTE, RecordError, count_events, item_states, with_cells
from .mask import SHOWN_URL, no_login, no_stray, public_url, split_tail
from .names_only import cleaned, whole
from .record import ALL_SLOTS, closed_slots, load, ordered_by, recalled, slots_of

STEP_NAMES = {
    "scope": "범위안", "collect": "모으기", "filter": "거르기", "sample": "버린 쪽 표본 다시 보기",
    "crosscheck": "다른 목록과 맞춰 보기", "rescue": "되살리기", "assign": "읽기 맡김", "read": "읽음 표시",
    "judge": "판정", "human": "사람 개입", "pick": "사람이 고름", "stop": "멈춤", "skip": "안 읽기로 함",
    "directive": "사람의 추가 지시",
    "target": "설치 대상 확인", "order": "읽을 차례",
}
RESULT_NAMES = {
    "candidate": "후보", "pass": "통과", "drop": "버림", "right-drop": "맞게 버림", "wrong-drop": "잘못 버림",
    "found": "우리 후보에 있음", "missing": "우리 후보에 없음", "rescued": "되살림", "assigned": "맡김",
    "read": "읽음", "picked": "고름", "unpicked": "고름 뺌", "stopped": "멈춤", "skipped": "안 읽음", "no-text": "열었으나 글 못 읽음",
    "open-failed": "열기 실패", "open-unknown": "성공 여부 기록 없음", "scope-unconfirmed": "사람 확인 없이 진행",
    "add-source": "볼 곳 더하기", "add-query": "검색어 더하기", "recheck": "이 항목 다시 보기", "drop-source": "이 볼 곳 빼기",
    "confirmed": "확인함", "judge-model": "판정 모델이 정함", "by-words": "판정 모델 없이 정함",
}
# 고른 이(by 앞머리)별 말. 사람(human:)은 있던 이름표 STEP_NAMES["pick"]·'사람이 고른 것'을 그대로 쓰고,
# AI·규칙이 고른 것의 말을 더함(이슈 #59 검토 1/2 지적 3)
PICK_WHO = {"human": "사람이", "ai": "AI가", "rule": "규칙이"}
PICK_NAMES = {"ai": "AI가 고름", "rule": "규칙이 고름"}
# 계보에 따로 보일 칸(공통 칸 밖)
EXTRA_FIELDS = ("name", "stage", "from", "query", "list", "entry", "entry_id", "subsets", "editions", "worker", "order",
                "useful", "quote", "note", "scale", "target", "value", "from_memory")


FROM_MEMORY = "모델 기억"
FROM_MEMORY_MEANS = "찾기 전에 AI가 이미 알던 이름. 넓게 찾아 나온 것이 아니라 이름을 넣어 확인한 것"


class SameFileError(Exception):
    """만들 화면 파일이 읽을 입력 파일과 같은 파일(쓰면 입력이 지워짐)."""


def refuse_same_file(out, inputs):
    """만들 화면 파일(out)이 입력 파일 가운데 하나와 같은 파일이면 쓰기 전에 거부한다(이슈 #69 검토 1/2 지적 1).
    같은 파일인지는 운영체제로 봄(os.path.samefile: 대소문자·다른 경로 표기·링크도 같은 파일로). out이 아직 없으면 통과."""
    if not os.path.exists(out):
        return
    for f in inputs:
        if os.path.exists(f) and os.path.samefile(out, f):
            raise SameFileError(f"만들 화면 파일이 입력 파일과 같음: {out}. 입력을 덮어쓰지 않도록 다른 파일 이름을 줄 것")


def path_key(path):
    """같은 자리인지 보는 열쇠(아직 없는 파일도): 링크를 풀고, 대소문자를 가리지 않는 파일 체계를 생각해 소문자로."""
    return os.path.normcase(os.path.realpath(path)).casefold()


def refuse_overwrite(outs, inputs):
    """쓰기 전에 만들 파일들(outs)이 입력 파일과 같거나, 입력 폴더 안이거나, 서로 같은 자리면 거부한다(이슈 #98 검토 1/2)."""
    refuse = [(path_key(f), os.path.isdir(f), f) for f in inputs]
    seen = {}
    for out in outs:
        refuse_same_file(out, [f for f in inputs if os.path.isfile(f)])
        k = path_key(out)
        for key, is_dir, f in refuse:
            if k == key or (is_dir and k.startswith(key.rstrip(os.sep) + os.sep)):
                raise SameFileError(f"만들 파일이 입력과 같거나 입력 폴더 안임: {out} (입력 {f}). 다른 자리를 줄 것")
        if k in seen:
            raise SameFileError(f"만들 파일 둘이 같은 자리임: {seen[k]}, {out}. 아무것도 쓰지 않음")
        seen[k] = out


# ---- 주소 가리기 ----
# 지도는 남에게 주는 파일이라 글을 적는 자리(lab, num, _link, lineage)마다 주소의 로그인 정보와 열쇠를 뺀다. 기록과 도구의 답은 그대로 둔다.
# 가림의 규칙은 mask.public_url 이고, AI 가 받는 글도 그것을 쓰므로 지도에서만 다른 것은 여기에 둔다.

CUT = "(주소 일부 가림)"
# 이름이 열쇠와 닮았으나 흔히 쪽을 가리키는 칸(예 ?code=005930). 값이 짧고 단순할 때만 남긴다. 긴 값은 로그인에 쓰는 한 번짜리 열쇠일 수 있다
PLAIN = re.compile(r"(?i)(?<=[?&])(code|user)=(?=[\w.-]{1,16}(?:[&#]|[)\].,;:]*$))")


def shown_url(url):
    """(지도에 적을 주소, 가려진 데가 있나)."""
    url = str(url)
    out = re.sub(r"(?i)(?<=[?&])0(code|user)0=", r"\1=", public_url(PLAIN.sub(r"0\g<1>0=", url)))
    return out, out != url or "(가림" in url or not whole(url)      # 값을 지우고 적은 주소는 본 쪽이 아닌 다른 쪽을 연다


def shown(text):
    """지도에 적을 글. 가려진 주소 뒤에는 그렇다고 적는다. 빈칸이 끼므로 계보의 화면 코드도 그 주소를 링크로 만들지 않는다."""
    def one(m):
        url, tail = split_tail(m[0])
        out, cut = shown_url(url)
        return f"{out} {CUT}{tail}" if cut else m[0]
    text = no_stray(str(text), f" {CUT}")
    return no_login(SHOWN_URL.sub(one, text))


def _shown_all(x):
    if isinstance(x, dict):
        return {shown(k): _shown_all(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_shown_all(v) for v in x]
    return shown(x) if isinstance(x, str) else x


# ---- HTML 조각 ----

def _e(x):
    return html.escape(str(x), quote=True)


def _fmt(v, kind):
    if v is None:
        return "-"
    if kind == "pct":
        return f"{v * 100:.1f}%"
    return f"{v:,}"


def num(path, v, kind="int"):
    """세는 코드에서 온 숫자. path는 count 결과에서 그 값을 찾는 열쇠 목록. 발표 자료(slides)도 부르므로 가렸다는 표시는 붙이지 않는다."""
    return f'<b class="n" data-num="{_e(json.dumps([SHOWN_URL.sub(lambda m: shown_url(m[0])[0], x) if isinstance(x, str) else x for x in path], ensure_ascii=False))}" data-kind="{kind}">{_e(_fmt(v, kind))}</b>'


def lab(text):
    """기록에서 온 글(이유, 출처, 조건 이름, 단계 번호)."""
    return f'<span class="l" data-label>{_e(shown(text))}</span>'


def bar(parts, total):
    """가로 막대. parts는 (값, 칸 이름) 목록. 너비만 값에서 계산(글로 보이는 숫자 아님)."""
    if not total:
        return '<div class="bar"></div>'
    cells = "".join(f'<i class="{cls}" style="width:{100 * v / total:.2f}%"></i>' for v, cls in parts if v)
    return f'<div class="bar">{cells}</div>'


def _flow(c):
    f = c["flow"]
    top = max([f["candidates"]] + [s["reached"] for s in f["stages"].values()]) or 0
    rows = [f'<div class="row"><div class="what">모은 후보</div>{bar([(f["candidates"], "all")], top)}'
            f'<div class="val">{num(["flow", "candidates"], f["candidates"])}</div></div>']
    for st, s in f["stages"].items():
        p = ["flow", "stages", st]
        reasons = "".join(f'<li>{lab(k)} {num(p + ["drop_reasons", k], v)}</li>' for k, v in s["drop_reasons"].items())
        rows.append(
            f'<div class="row"><div class="what">거르기 {lab(st)}단계</div>'
            f'{bar([(s["pass"], "pass"), (s["drop"], "drop")], top)}'
            f'<div class="val">도달 {num(p + ["reached"], s["reached"])} · 통과 {num(p + ["pass"], s["pass"])}'
            f' · 버림 {num(p + ["drop"], s["drop"])}</div></div>'
            + (f'<ul class="why">{reasons}</ul>' if reasons else ""))
    rows.append(
        f'<div class="row"><div class="what">되살림</div>{bar([(f["rescued_from_drop"], "pass"), (f["rescued_new"], "new")], top)}'
        f'<div class="val">{num(["flow", "rescued"], f["rescued"])} (버린 것에서 {num(["flow", "rescued_from_drop"], f["rescued_from_drop"])},'
        f' 다른 목록에서 새로 {num(["flow", "rescued_new"], f["rescued_new"])})</div></div>')
    for key, label, cls in (("assigned", "읽기 맡김", "all"), ("read", "읽음", "pass"), ("judged", "판정", "all"), ("useful", "쓸모 있음", "pass")):
        rows.append(f'<div class="row"><div class="what">{label}</div>{bar([(f[key], cls)], top)}'
                    f'<div class="val">{num(["flow", key], f[key])}</div></div>')
    if f["judge_values"]:
        vals = " · ".join(f'{lab(k)} {num(["flow", "judge_values", k], v)}' for k, v in f["judge_values"].items())
        rows.append(f'<p class="note">판정 값별: {vals}</p>')
    return "".join(rows)


def _head(c):
    s = c["three"]["seen"]
    w, p, q = s["with_known_unseen"], ["three", "seen"], ["three", "seen", "with_known_unseen"]
    known = "".join(f'<li>{lab(k)}에만 있고 번호를 받지 않음 {num(["three", "seen", "known_unseen", k], v)}</li>'
                    for k, v in s["known_unseen"].items())
    return (
        '<div class="cards">'
        f'<div class="card"><h3>정한 범위 안에서</h3><div class="big">{num(p + ["rate"], s["rate"], "pct")}</div>'
        f'<p>읽음 {num(p + ["read"], s["read"])} / 범위 안 후보 {num(p + ["in_scope"], s["in_scope"])}</p>'
        f'<p class="note">분모: {lab(s["in_scope_means"])}</p></div>'
        f'<div class="card"><h3>알지만 안 본 것까지 넣으면</h3><div class="big">{num(q + ["rate"], w["rate"], "pct")}</div>'
        f'<p>읽음 {num(q + ["read"], w["read"])} / (범위 안 후보 {num(p + ["in_scope"], s["in_scope"])}'
        f' + 알지만 안 본 것 {num(q + ["known_unseen"], w["known_unseen"])})'
        f' = {num(q + ["denom"], w["denom"])}</p>'
        f'<p class="note">알지만 안 본 것: 다른 목록과 맞춰 봤을 때 우리 후보에 없다고 나왔고 되살리지도 않은 줄</p>'
        f'<ul class="why">{known}</ul></div>'
        '</div><p class="note">두 값 모두 같은 기록에서 셈.</p>')


def _three(c):
    t, s = c["three"], c["three"]["seen"]
    p = ["three", "seen"]
    out = [f'<h3>① 범위 안에서 본 수</h3><p>{num(p + ["read"], s["read"])} / {num(p + ["in_scope"], s["in_scope"])}'
           f' ({num(p + ["rate"], s["rate"], "pct")})</p><p class="note">분모: {lab(s["in_scope_means"])}</p><ul class="why">']
    out += [f'<li>범위 안이지만 안 읽음: {lab(k)} {num(p + ["not_read", k], v)}</li>' for k, v in s["not_read"].items()]
    if s["undecided"]:
        out.append(f'<li>범위 단계까지 기록이 빠져 미판정(범위 안에 넣지 않음): {num(p + ["undecided"], s["undecided"])}</li>')
    out.append("</ul>")
    if c.get("not_reproduced"):
        out.append(f'<p class="note">이 기록에서 다시 세지 못한 숫자(범위안에 적힌 글): {lab(c["not_reproduced"])}</p>')
    out.append("<h3>② 다른 목록과 겹침</h3>")
    if not t["overlap"]:
        out.append("<p>맞춰 본 기록 없음</p>")
    for k, v in t["overlap"].items():
        q = ["three", "overlap", k]
        out.append(f'<table><tr><th>{lab(k)}</th><th>우리 후보에 있음</th><th>목록 줄</th><th>겹친 비율</th><th></th></tr>'
                   f'<tr><td>목록 전체</td><td>{num(q + ["found"], v["found"])}</td><td>{num(q + ["entries"], v["entries"])}</td>'
                   f'<td>{num(q + ["rate"], v["rate"], "pct")}</td><td>{bar([(v["found"], "pass"), (v["entries"] - v["found"], "drop")], v["entries"])}</td></tr>')
        for n, x in v["subsets"].items():
            r = q + ["subsets", n]
            out.append(f'<tr><td>{lab(n)}</td><td>{num(r + ["found"], x["found"])}</td><td>{num(r + ["entries"], x["entries"])}</td>'
                       f'<td>{num(r + ["rate"], x["rate"], "pct")}</td><td>{bar([(x["found"], "pass"), (x["entries"] - x["found"], "drop")], x["entries"])}</td></tr>')
        out.append("</table>")
    u = t["unexplored"]
    out.append(f'<h3>③ 어느 목록에도 없는 곳(이름만 앎)</h3><p>{num(["three", "unexplored", "count"], u["count"])}곳</p><ul class="why">')
    out += [f"<li>{lab(n)}</li>" for n in u["names"]]
    out.append("</ul>")
    m = c["missed"]
    out.append("<h3>④ 아직 못 찾았을 수(추정)</h3>")
    if m["status"] == "estimated":
        out.append(f'<p>약 {num(["missed", "missing"], m["missing"])} (95% 범위 {num(["missed", "low"], m["low"])}'
                   f'~{num(["missed", "high"], m["high"])})</p><p class="note">{MISSED_NOTE}</p>')
    else:
        out.append(f'<p>추정 불가: {lab(m["why"])}</p>')
    out.append(f'<p class="note">우리가 모은 것 {num(["missed", "route_a"], m["route_a"])} · 다른 도구가 찾은 것 '
               f'{num(["missed", "route_b"], m["route_b"])} · 함께 찾은 것 {num(["missed", "common"], m["common"])}</p>')
    return "".join(out)


def _sources(c):
    lows = [(k, v) for k, v in c["pass_rate_by_source"].items() if v["rate"] is not None and v["rate"] < 0.5]
    rows = []
    for k, v in lows:
        p = ["pass_rate_by_source", k]
        rows.append(f'<tr><td>{lab(k)}{" <em>일부러 고른 출처</em>" if v["seed"] else ""}</td>'
                    f'<td>{num(p + ["pass"], v["pass"])}</td><td>{num(p + ["items"], v["items"])}</td><td>{num(p + ["rate"], v["rate"], "pct")}</td>'
                    f'<td>{bar([(v["pass"], "pass"), (v["items"] - v["pass"], "drop")], v["items"])}</td></tr>')
    head = '<tr><th>출처(분류)</th><th>통과</th><th>그 출처의 후보</th><th>통과율</th><th></th></tr>'
    body = f"<table>{head}{''.join(rows)}</table>" if rows else "<p>통과율이 절반 미만인 출처 없음</p>"
    return ('<p class="note">거르기 첫 단계 통과율이 절반 미만인 출처. 버린 쪽 표본을 먼저 볼 곳(통과율 낮은 순).</p>' + body)


# ---- 처음 보는 사람이 먼저 읽는 네 절 ----

LIST_MAX = 200       # 한 목록에 바로 보이는 수. 나머지는 계보에서 찾는다(항목이 수만 개인 기록도 열리게)
WEB_RE = re.compile(r"^https?://\S+$")
INSTEAD_RE = re.compile(r"(?<!\d)(\d+)번(?!째)")


def _link(url, text):
    """기록에서 온 주소. http(s)만 누를 수 있게 하고 나머지는 글로 둔다. 한 칸이라도 가려진 주소는 다른 쪽을 열 수 있어 글로 두고 그렇다고 적는다."""
    if not WEB_RE.match(str(url or "")):
        return lab(text)
    if shown_url(url)[1]:
        return f'{lab(text)} <span class="no">{CUT}</span>'
    return f'<a href="{_e(url)}" target="_blank" rel="noopener noreferrer">{lab(text)}</a>'


def _trace(item):
    return f' <a class="trace" href="#" data-item="{_e(item)}">계보</a>'


def _items(rows):
    """목록. 길면 앞의 것만 보이고 나머지를 찾는 곳을 알린다."""
    more = "<li>더 있음. 맨 아래 '항목의 계보'에서 이름으로 찾기</li>" if len(rows) > LIST_MAX else ""
    return '<ul class="list">' + "".join(f"<li>{r}</li>" for r in rows[:LIST_MAX]) + more + "</ul>"


class _Story:
    """항목마다 이름, 주소, 마지막 읽음·판정·고름. 숫자는 세지 않는다."""

    def __init__(self, events):
        self.events, self.names, self.urls, self.slot = events, {}, {}, {}
        self.read, self.judged, self.last = {}, {}, {}
        self.recalled = recalled(events)
        for e in events:
            step, item = e.get("step"), e.get("item")
            if e.get("slot") and (step in ("collect", "rescue") or step == "pick" and e["result"] == "picked"):
                self.slot[item] = e["slot"]          # count 의 cells 와 같은 규칙
            if step in ("collect", "rescue"):
                if e.get("name"):
                    self.names[item] = e["name"]
                self.urls.setdefault(item, e.get("source"))
            elif step in ("read", "skip"):
                self.read[item] = e
                if e["result"] == "read":
                    self.urls[item] = e.get("source")
            elif step in ("judge", "pick"):
                (self.judged if step == "judge" else self.last)[item] = e
        self.picked = {i: e for i, e in self.last.items() if e["result"] == "picked"}
        self.dropped = {i: next(r for res, r in st.values() if res == "drop") for i, st in item_states(events).items() if any(res == "drop" for res, _ in st.values())}
        self.instead = {}            # 고른 것 -> 그것 대신 쓰지 않은 것들. 까닭에 적힌 번호로 잇는다
        for i, e in self.last.items():
            if e["result"] == "unpicked":
                named = [int(n) for n in INSTEAD_RE.findall(str(e.get("reason", "")))]
                if at := next((n for n in named if n in self.picked and n != i), None):
                    self.instead.setdefault(at, []).append(i)

    def name(self, item):
        """번호와 이름. 까닭의 글이 다른 항목을 번호로 부르므로 번호를 함께 보인다."""
        return f'<span class="no" data-label>{_e(item)}번</span> ' + _link(self.urls.get(item), self.names.get(item) or "이름 없음")


def _asked(events):
    """1. 무엇을 부탁했나."""
    out = [f'<blockquote>{lab(e["quote"])}</blockquote>' for e in events if e.get("step") == "human" and e.get("result") == "asked" and e.get("quote")]
    scopes = [e for e in events if e.get("step") == "scope"]
    if not scopes:
        return "".join(out) + "<p>범위안 기록 없음</p>"
    out.append(f'<p><b class="k">한 줄로</b> {lab(scopes[-1]["plan"].get("purpose", ""))}</p>')
    if note := next((e["note"] for e in scopes if e.get("note")), ""):
        out.append(f'<p><b class="k">이렇게 이해함</b> {lab(note)}</p>')
    for e in events:
        if e.get("step") == "human" and e.get("result") in ("scope-ok", "scope-fix") and e.get("quote"):
            head = "이대로 하자고 한 말" if e["result"] == "scope-ok" else "고쳐 달라고 한 말"
            out.append(f'<p><b class="k">{head}</b> {lab(e["quote"])}</p>')
        elif e.get("step") == "human" and e.get("result") == "scope-unconfirmed":
            out.append(f'<p><b class="k">확인받지 않고 진행</b> {lab(e.get("reason", ""))}</p>')
    return "".join(out)


def _chosen(c, s):
    """2. 고른 것과 까닭, 무엇 대신인지."""
    if not s.picked:
        return "<p>고른 것 없음</p>"
    # 고른 이가 한 가지면 머리말에(모두 사람이면 있던 말 '사람이 고른 것' 그대로), 섞였으면 항목마다 적음
    who = {i: PICK_WHO.get(str(e.get("by") or "").split(":")[0], "") for i, e in s.picked.items()}
    one = next(iter(who.values())) if len(set(who.values())) == 1 else ""
    out = [f'<p class="note">{one + " " if one else ""}고른 것 {num(["picks", "count"], c["picks"]["count"])}. 이름을 누르면 본 페이지, 계보를 누르면 그 항목에 있었던 일.</p>']
    groups = [(name, [i for i in s.picked if s.picked[i].get("slot") == key]) for key, name in slots_of(s.events).items()]
    groups.append(("자리를 적지 않은 것", [i for i in s.picked if s.picked[i].get("slot") not in ALL_SLOTS]))
    for title, items in groups:
        if not items:
            continue
        out.append(f"<h3>{title}</h3>")
        for i in sorted(items, key=lambda i: not str(s.picked[i].get("reason", "")).startswith("첫째")):
            e = s.picked[i]
            mark = "" if one or not who[i] else f" ({who[i]} 고름)"
            out.append(f'<div class="pick"><h4>{s.name(i)}{mark}{_trace(i)}</h4><p>{lab(e.get("reason", ""))}</p>')
            if i in s.recalled:
                out.append(f'<p class="note"><b class="k">{FROM_MEMORY}</b> {FROM_MEMORY_MEANS}</p>')
            if e.get("quote"):
                out.append(f'<p class="quote"><b class="k">원문</b> “{lab(e["quote"])}” {_link(e.get("source"), "읽은 곳")}</p>')
            if e.get("note"):
                out.append(f'<p class="note">{lab(e["note"])}</p>')
            if others := s.instead.get(i):
                out.append('<p class="note">이것 대신 쓰지 않은 것</p>' + _items([f'{s.name(o)}: {lab(s.last[o].get("reason", ""))}{_trace(o)}' for o in others]))
            out.append("</div>")
    if closed := closed_slots(s.events):
        out.append("<h3>고른 것이 없는 자리와 까닭</h3>" + _items([f"{ALL_SLOTS[k]}: {lab(why)}" for k, why in closed.items()]))
    if note := next((e.get("note") for e in reversed(s.events) if e.get("step") == "stop"), None):
        out.append(f'<p><b class="k">비워 둔 자리와 남긴 말</b> {lab(note)}</p>')
    return "".join(out)


# ---- 켜지는 칸의 판(이슈 #593) ----

# 판의 세 줄. 웹의 판(service/frontend/src/components/map/Board.tsx), 터미널 옆의 판(plugin-map/hooks/map.ts)과 같은 짝이다
ROWS = (("가져다 쓸 것", ("data", "method", "standard", "tool", "model", "skill")),
        ("돌릴 곳과 짜임", ("architecture", "infra", "platform", "outside", "settings", "kept_at")),
        ("알고 시작할 것", ("metric", "concept", "service", "practice", "process", "principle", "license")))
# 칸에 적는 짧은 이름. 웹의 판(islands.ts 의 SHORT)과 같다
SHORT = {"principle": "다른 분야의 원리", "service": "비슷한 서비스", "license": "라이선스·비용", "process": "진행 방법론", "method": "알고리즘·모델",
         "concept": "알아야 할 개념", "standard": "표준·파일 형식", "settings": "설정·비밀값 이름"}


def board_rows(c):
    """이 기록의 자리를 세 줄로 [(줄 이름, [열쇠])]. 자리를 적지 않은 기록이면 빈 목록."""
    have = (c.get("cells") or {}).get("by_slot", {})
    return [(name, here) for name, keys in ROWS if (here := [k for k in keys if k in have])]


DARK = {"thin": "읽은 원문 없음", "unseen": "못 본 곳"}      # 켜지지 않은 칸은 색과 함께 말로도 적는다


def cell_state(c, key):
    """칸의 켜짐: clear 읽음, thin 나왔지만 읽지 않음, unseen 아무것도 없음."""
    here = c["cells"]["by_slot"][key]
    return "clear" if here["read"] else "thin" if here["found"] else "unseen"


def _in_slot(s, key, mine, why):
    """칸을 누르면 나오는 것: 까닭, 후보와 고른 까닭. 고른 것이 먼저, 그다음 읽은 것."""
    out = [f"<p>{lab(why)}</p>"] if why else []
    rows = []
    for i in sorted(mine, key=lambda i: (i not in s.picked, s.read.get(i, {}).get("result") != "read", i))[:LIST_MAX]:
        on = i in s.picked
        said = s.last.get(i) or s.judged.get(i) or {}
        text = said.get("reason") or s.dropped.get(i) or (RESULT_NAMES.get(s.read[i]["result"], "") if i in s.read else "읽지 않음")
        rows.append(f'<li{" class=on" if on else ""}><div class="name"><span>{s.name(i)}</span><span class="tag">{"고름" if on else "고르지 않음"}</span></div>'
                    f'<p>{lab(text)}{_trace(i)}</p></li>')
    more = "<li>더 있음. 맨 아래 '항목의 계보'에서 이름으로 찾기</li>" if len(mine) > LIST_MAX else ""
    out.append(f'<ul class="cands">{"".join(rows)}{more}</ul>' if rows else "<p>나온 후보 없음</p>")
    return (f'<section class="cell-panel" id="slot-{key}" aria-labelledby="slot-{key}-name" hidden><button type="button" class="btn" data-slot="{key}">닫기</button>'
            f'<h3 id="slot-{key}-name" tabindex="-1">{_e(ALL_SLOTS[key])}</h3>{"".join(out)}</section>')


def _board(c, s):
    """찾을 것 하나가 한 칸인 판. 읽으면 켜지고 못 본 곳은 어둡다."""
    rows = board_rows(c)
    if not rows:
        return ""
    closed, cells, mine, out, panels = closed_slots(s.events), c["cells"], {}, [], []
    for i, key in s.slot.items():
        mine.setdefault(key, []).append(i)
    for title, keys in rows:
        out.append(f'<h3>{title}</h3><div class="cells">')
        for key in keys:
            state, word = cell_state(c, key), lab(closed[key].split(":")[0].strip()) if key in closed else ""
            picks = [i for i in s.picked if s.picked[i].get("slot") == key]
            said = [f'원문 {num(["cells", "by_slot", key, "read"], cells["by_slot"][key]["read"])}' if state == "clear" else word or DARK[state]]
            if picks:
                said.append(f'고른 것 {num(["pick_slots", "by_slot", key], c["pick_slots"]["by_slot"][key])}')
            elif state == "clear":
                said.append(word or "고른 것 없음")
            first = min(picks, key=lambda i: not str(s.picked[i].get("reason", "")).startswith("첫째")) if picks else None
            won = f'<span class="won">{lab(str(s.names.get(first) or "이름 없음").split(" — ")[0])}{" 등" if len(picks) > 1 else ""}</span>' if picks else ""
            out.append(f'<button type="button" class="cell is-{state}" data-slot="{key}" aria-expanded="false" aria-controls="slot-{key}">'
                       f'<b>{SHORT.get(key, ALL_SLOTS[key])}</b><em>{" · ".join(f"<span>{x}</span>" for x in said)}</em>{won}</button>')
            panels.append(_in_slot(s, key, mine.get(key, []), closed.get(key)))
        out.append("</div>")
    lost = f'<p class="note">읽은 것 가운데 {num(["cells", "no_slot"], cells["no_slot"])}개는 어느 자리의 것인지 적히지 않아 칸에 넣지 않음</p>' if cells["no_slot"] else ""
    return (f'<section class="board"><h2>어디까지 봤나</h2><p>읽은 칸 {num(["cells", "lit"], cells["lit"])} / {num(["cells", "count"], cells["count"])}'
            f' · 고른 것 {num(["picks", "count"], c["picks"]["count"])}. 칸을 누르면 그 자리의 후보와 고른 까닭.</p>'
            '<ul class="legend" aria-label="칸 읽는 법"><li><i class="mark"></i>고른 것</li><li><i class="is-clear"></i>원문을 읽음</li>'
            '<li><i class="is-thin"></i>나왔지만 읽은 원문 없음</li><li><i class="is-unseen"></i>못 본 곳</li></ul>'
            f'<div class="stand"><div>{"".join(out)}</div><div class="panels">{"".join(panels)}</div></div>{lost}</section>')


def _todo(s, setup):
    """3. 바로 할 일. setup 은 {"folder": 작업 폴더에서 본 자리, "bundle": 그 폴더의 bundle.json}. 링크로 볼 때는 기록만 있어 None."""
    if not s.picked:
        return "<p>고른 것이 없어 할 일도 없음</p>"
    if not setup:
        targets = {(e["item"], e["target"]): e for e in s.events if e.get("step") == "target"}
        if targets:
            return ("<p>깔 것의 이름과 판을 공식 등록소에서 확인함. 셋업 폴더의 GUIDE.md 대로 깔면 됨.</p>"
                    + _items([f'{s.name(i)}: {_link(e.get("source"), t)}' for (i, t), e in targets.items()]))
        return ("<p>셋업을 아직 만들지 않음. 조사를 한 자리에서 “셋업까지 만들어 줘”라고 하면 고른 것을 까는 법과 함께 폴더 하나로 묶음.</p>")
    from .bundle import BOX_UP, beside, boxed, commands_of, venv_python
    from .bundle_example import run_line
    made, folder = setup["bundle"], setup["folder"]
    comps, ex = made.get("components", []), made.get("example")
    steps = [f'작업 폴더의 {lab(folder)} 폴더를 열고 {lab("GUIDE.md")} 읽기']
    if keys := {k["name"]: k for x in comps for k in x.get("keys", [])}.values():      # 두 부품이 같은 키를 쓸 수 있다
        steps.append("키 받기: " + ", ".join(f'{_link(k["url"], k["name"])}' + (f' ({lab(k["note"])})' if k.get("note") else "") for k in keys))
    if commands := commands_of(made, comps):
        steps.append(f'그 폴더에서 깔기<pre>{lab(chr(10).join(commands))}</pre>')
        if (v := venv_python(made)) and any(x.startswith("py -") for x in commands):
            steps[-1] += f'<p>둘째 줄에서 나온 판이 {lab(v)} 이 아니면 깔지 않고 GUIDE.md 를 봄. 맥과 리눅스에서는 첫 줄을 {lab(f"python{v} -m venv .venv")} 로</p>'
    if boxed(made, comps):
        steps[-1] += f'<p>깔지 않고 컨테이너로 한 번에(도커가 있을 때. 아직 지어 보지 않음)</p><pre>{lab(BOX_UP)}</pre>'
        if line := beside(comps):
            steps.append(f'이 PC에 깔았으면 함께 쓰는 컨테이너 띄우기<pre>{lab(line)}</pre>')
    elif any(x.get("run") for x in comps):
        steps.append(f'컨테이너 띄우기<pre>{lab("docker compose up -d")}</pre>')
    if ex and "service" not in ex:
        steps.append(f'첫 작업 예제 돌려 보기: {lab(ex["title"])}<pre>{lab(run_line(ex))}</pre>')
    elif made.get("no_example"):
        steps.append(f'돌려 볼 예제는 없음: {lab(made["no_example"])}')
    if hand := [x for x in comps if not x.get("package") and not x.get("run") and x.get("source", {}).get("url")]:
        steps.append("직접 열거나 받을 것: " + ", ".join(_link(x["source"]["url"], x["name"]) for x in hand))
    return '<ol class="list">' + "".join(f"<li>{x}</li>" for x in steps) + "</ol>"


PATENT_RE = re.compile(r"특허|\bpatents?\b", re.I)
PATENT_PAGE_RE = re.compile(r"^https?://(?:europepmc\.org/article/PAT/|patents\.google\.com/|worldwide\.espacenet\.com/|[a-z.]*kipris\.or\.kr/)", re.I)
EUROPE_PMC_RE = re.compile(r"europe\s?pmc", re.I)
PATENT_NONE = "특허에서 나온 후보가 없음. 이 범위만 본 것이고, 그런 특허가 없다는 뜻이 아님"
PATENT_EUROPE_PMC = "Europe PMC의 특허는 의료·생명 쪽이 많고 2012년까지만 있음"


def patent_note(events):
    """특허를 찾아봤는데 나온 것이 없을 때의 말. 찾아본 흔적이 없거나 나온 것이 있으면 빈 글."""
    asked = [str(x) for e in events if e.get("step") == "scope" for k in ("sources", "excluded_on_purpose", "unexplored") for x in (e.get("plan") or {}).get(k) or []]
    asked += [f"{e.get('query', '')} {' '.join(e.get('from') or [])} {e.get('source', '')}" for e in events if e.get("step") == "collect"]
    asked = [t for t in asked if PATENT_RE.search(t)]
    if not asked or any(PATENT_PAGE_RE.match(str(e.get("source") or "")) for e in events):
        return ""
    return PATENT_NONE + (f". {PATENT_EUROPE_PMC}" if any(EUROPE_PMC_RE.search(t) for t in asked) else "")


def _places(s):
    """4. 본 곳과 못 본 곳. 정한 범위도 여기."""
    out = [_plan(s.events)]
    if note := patent_note(s.events):
        out.append(f'<p class="note"><b class="k">특허</b> {lab(note)}</p>')
    opened = [i for i, e in s.read.items() if e["result"] == "read"]
    if opened:
        out.append("<details><summary>열어 읽은 것 전체</summary>" + _items([s.name(i) + _trace(i) for i in opened]) + "</details>")
    lost = [(i, e) for i, e in s.read.items() if e["result"] not in ("read", "skipped")]
    lost += [(e["item"], e) for e in s.events if e.get("step") == "sample" and e.get("result") == "open-failed"]
    out.append("<h3>열려다 못 본 것</h3>" + (_items([
        f'{_link(e.get("source"), s.names.get(i) or i)}: {RESULT_NAMES.get(e["result"], "")} {lab(e.get("note") or "")}{_trace(i)}' for i, e in lost]) if lost else "<p>없음</p>"))
    if skipped := [(i, e) for i, e in s.read.items() if e["result"] == "skipped"]:
        out.append("<h3>읽지 않기로 한 것</h3>" + _items([f'{s.name(i)}: {lab(e.get("reason", ""))}{_trace(i)}' for i, e in skipped]))
    plan = next((e["plan"] for e in reversed(s.events) if e.get("step") == "scope"), {})
    for title, key in (("이름만 알고 못 본 곳", "unexplored"), ("일부러 보지 않은 곳", "excluded_on_purpose")):
        if plan.get(key):
            out.append(f"<h3>{title}</h3>" + _items([lab(x) for x in plan[key]]))
    return "".join(out)


def _left_out(s):
    """5. 버린 것과 까닭. 무엇 대신인지가 적힌 것은 고른 것 아래에 있다."""
    under = {i for items in s.instead.values() for i in items}
    out = ['<p class="note">다른 것을 골라 쓰지 않은 것은 위의 고른 것 아래에 있음.</p>'] if under else []
    rows = [f'{s.name(i)}: {lab(e.get("reason", ""))}{_trace(i)}' for i, e in s.last.items() if e["result"] == "unpicked" and i not in under]
    if rows:
        out.append("<h3>견주어 보고 고르지 않은 것</h3>" + _items(rows))
    rows = [f'{s.name(i)}: {lab(e.get("reason") or "까닭 기록 없음")}{_trace(i)}' for i, e in s.judged.items() if not e.get("useful") and i not in s.last]
    if rows:
        out.append("<h3>읽어 보니 쓸모가 적은 것</h3>" + _items(rows))
    if s.dropped:
        out.append("<details><summary>제목과 한 줄만 보고 거른 것</summary>" + _items([f"{s.name(i)}: {lab(r)}{_trace(i)}" for i, r in s.dropped.items()]) + "</details>")
    return "".join(out) or "<p>버린 것 없음</p>"


def _rest(c):
    smp = c["samples"]
    out = [f'<p>버린 쪽 표본: 다시 본 수 {num(["samples", "checked"], smp["checked"])}, 잘못 버림 {num(["samples", "wrong_drop"], smp["wrong_drop"])}</p>']
    if c["human"]:
        out.append("<p>사람 개입: " + " · ".join(f'{lab(k)} {num(["human", k], v)}' for k, v in c["human"].items()) + "</p>")
    for ch in c["scope_changes"]:
        out.append(f'<p>범위안 바꿈: {lab(ch["at"])} {lab(ch["reason"])}</p>')
    out.append("<p>멈춤: " + (" / ".join(lab(r) for r in c["stops"]) if c["stops"] else "멈춤 기록 없음") + "</p>")
    return "".join(out)


def _ordered(events):
    """판정 모델을 썼는지 한 줄(이슈 #607). 적기 전의 기록에는 아무것도 보이지 않는다."""
    got = ordered_by(events)
    return f'<p class="note">{lab(got[1])}</p>' if got else ""


def _plan(events):
    scopes = [ev for ev in events if ev.get("step") == "scope"]
    if not scopes:
        return ""
    pl = scopes[-1]["plan"]
    out = [f'<p>조사 이름: {lab(scopes[-1]["run"])} · 적은 날: {lab(scopes[-1]["at"])} · 적은 이: {lab(scopes[-1]["by"])}</p>',
           f'<p>멈춤 기준: {lab(pl.get("stop_rule", ""))}</p>']
    if "project_types" in pl:
        out.append(f'<p>프로젝트의 종류: {lab(kinds.told(pl["project_types"]))} ({lab(kinds.source(events))})</p>')
    if pl.get("verify_lists"):
        out.append("<p>검증 목록: " + ", ".join(lab(x) for x in pl["verify_lists"]) + "</p>")
    out.append("<h3>찾아본 곳</h3>" + _items([lab(x) for x in pl.get("sources", [])]))
    return "".join(out)


def lineage(events):
    """항목별 사건(순서대로). 글은 표 S에 한 번만 넣고 번호로 가리킨다.
    되살린 항목이 다른 목록의 줄(list, entry_id)을 가리키면 그 줄의 맞춰 보기 사건도 함께 넣는다."""
    strings, index = [], {}

    def s(x):
        if x is None:
            return -1
        x = shown(x)
        if x not in index:
            index[x] = len(strings)
            strings.append(x)
        return index[x]

    cross = {}
    for n, ev in enumerate(events):
        if ev.get("step") == "crosscheck":
            cross.setdefault((ev.get("list"), ev.get("entry_id") or ev.get("entry")), []).append(n)
    per_item, names, packed = {}, {}, []
    for n, ev in enumerate(events):
        extra = {k: _shown_all(ev[k]) for k in EXTRA_FIELDS if k in ev}
        packed.append([ev.get("seq"), s(ev.get("at")), s(ev.get("step")), s(ev.get("result")), s(ev.get("by")),
                       s(ev.get("source")), s(ev.get("reason")), extra])
        item = ev.get("item")
        if item is None or ev.get("step") == "crosscheck" and ev.get("result") != "found":
            continue
        lst = per_item.setdefault(item, [])
        if ev.get("step") == "rescue" and ev.get("list"):
            lst.extend(k for k in cross.get((ev["list"], ev.get("entry_id") or ev.get("entry")), []) if k not in lst)
        lst.append(n)
        if ev.get("name") and item not in names:
            names[item] = shown(ev["name"])
    used = sorted({k for v in per_item.values() for k in v})
    remap = {k: i for i, k in enumerate(used)}
    return {"S": strings, "E": [packed[k] for k in used],
            "items": [[i, names.get(i, ""), [remap[k] for k in sorted(ks, key=lambda k: events[k].get("seq", 0))]]
                      for i, ks in sorted(per_item.items())],
            "steps": STEP_NAMES, "results": RESULT_NAMES, "picks": PICK_NAMES}


# 색의 값은 웹의 tokens.css 와 같다(어두운 판이 기본). 인쇄는 흰 종이에 검은 글
CSS = """
:root{color-scheme:dark;--fog:#14191f;--paper:#1e252d;--ink:#f0f4f7;--ink-2:#c3cdd6;--haze:#b0bcc7;--mist:#3a4551;--mist-2:#2b343e;--edge:#8593a1;
--pine:#a9d3ea;--rust:#ffa98a;--violet:#d6bbf7;--focus:#7cc4ff;--lit:#d6e6ef;--on-lit:#14191f;--half:#4a5b6b;--on-half:#fff;--mark:#f3b63f;--on-mark:#14191f}
:root[data-look="light"]{color-scheme:light;--fog:#f4f6f8;--paper:#fff;--ink:#14191f;--ink-2:#3c4853;--haze:#4b5966;--mist:#c6d0d8;--mist-2:#e2e8ed;--edge:#66747f;
--pine:#0f5478;--rust:#a1380d;--violet:#66399b;--focus:#0a62b8;--lit:#1d526f;--on-lit:#fff;--half:#c3d3de;--on-half:#14191f}
*{box-sizing:border-box} [hidden]{display:none!important}
body{font:15px/1.6 "Malgun Gothic","맑은 고딕","Apple SD Gothic Neo","Noto Sans KR","Segoe UI",sans-serif;margin:0;background:var(--fog);color:var(--ink);word-break:keep-all;overflow-wrap:anywhere}
main{max-width:1180px;margin:0 auto;padding:24px}
.top{display:flex;justify-content:space-between;align-items:center;gap:16px}
h1{font-size:28px;margin:0 0 4px} h2{font-size:20px;margin:0 0 8px} h2.part{margin:40px 0 4px}
h3{font-size:16px;margin:18px 0 6px} .note{color:var(--haze);font-size:14px;margin:4px 0}
section{background:var(--paper);border-radius:4px;padding:16px 20px;margin:12px 0}
:focus-visible{outline:3px solid var(--focus);outline-offset:2px}
.btn{font:inherit;font-size:14px;padding:4px 12px;border:1px solid var(--edge);border-radius:4px;background:transparent;color:var(--ink);cursor:pointer}
.board{background:none;padding:12px 0} .board h3{margin:14px 0 4px;font-size:14px;font-weight:400;color:var(--ink-2)}
.legend{display:flex;flex-wrap:wrap;gap:0 16px;list-style:none;margin:8px 0 0;padding:0;font-size:13px;color:var(--ink-2)}
.legend i{display:inline-block;width:14px;height:14px;margin-right:6px;vertical-align:-2px;border:1px solid var(--edge);border-radius:2px} .legend .mark{background:var(--mark);border-color:var(--mark)}
.cells{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:4px}
.cell{font:inherit;line-height:1.35;text-align:left;min-height:100px;padding:10px 12px;display:flex;flex-direction:column;align-items:flex-start;gap:2px;border:1px solid var(--edge);border-radius:3px;cursor:pointer}
.cell em{font-style:normal;font-size:13px} .cell em span{white-space:nowrap} .cell:hover b{text-decoration:underline;text-underline-offset:3px} .cell[aria-expanded="true"]{box-shadow:0 0 0 3px var(--mark)}
.cell .won{margin-top:auto;max-width:100%;padding:1px 6px;border-radius:2px;background:var(--mark);color:var(--on-mark);font-size:13px}
.is-clear{background:var(--lit);border-color:var(--lit)!important;color:var(--on-lit)} .is-thin{background:var(--half);border-color:var(--half)!important;color:var(--on-half)}
.is-unseen{background:transparent;border-style:dashed!important;color:var(--ink-2)}
.stand.open{display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:16px;align-items:start} .stand.open>:first-child{position:sticky;top:12px}
.cell-panel{border-top:4px solid var(--mark);border-radius:0;margin:14px 0 0} .cell-panel .btn{float:right} .cell-panel h3{margin:2px 0 8px;font-size:18px;font-weight:700;color:var(--ink);outline:none}
.cands{list-style:none;margin:12px 0 0;padding:0;clear:both} .cands li{border-top:1px solid var(--mist);padding:10px 0} .cands li.on{border-top:3px solid var(--mark)} .cands p{margin:4px 0 0;font-size:14px}
.cands .name{display:flex;justify-content:space-between;gap:8px;align-items:baseline} .tag{flex:none;font-size:13px;font-weight:700;padding:1px 8px;border-radius:3px;background:var(--mist-2);color:var(--ink-2)}
.on .tag{background:var(--mark);color:var(--on-mark)}
.cards{display:grid;grid-template-columns:1fr 1fr;gap:12px} .card{border:1px solid var(--mist);border-radius:4px;padding:10px 14px}
.card h3{margin-top:0} .big b{font-size:36px}
.row{display:grid;grid-template-columns:150px 1fr 330px;gap:10px;align-items:center;margin:6px 0}
.bar{height:14px;background:var(--mist-2);border-radius:2px;display:flex;overflow:hidden} .bar i{display:block;height:100%}
i.all{background:var(--edge)} i.pass{background:var(--pine)} i.drop{background:var(--rust)} i.new{background:var(--violet)}
.val{font-size:14px} ul.why{margin:2px 0 6px 160px;padding-left:16px;font-size:14px;color:var(--ink-2)}
.card ul.why,section>ul.why{margin-left:0}
table{border-collapse:collapse;width:100%;margin:6px 0;font-size:14px} th,td{border-bottom:1px solid var(--mist);padding:4px 6px;text-align:left}
td:last-child{width:28%} em{color:var(--violet);font-style:normal;font-size:13px;margin-left:6px} .cell em{color:inherit;margin:0}
#q{width:100%;padding:8px;font:inherit;border:1px solid var(--edge);border-radius:4px;background:var(--fog);color:var(--ink)}
#hits{max-height:240px;overflow:auto;margin:6px 0} #hits a,a[data-item]{display:inline-block;margin:2px 8px 2px 0;cursor:pointer}
ol#ev{padding-left:22px} ol#ev li{margin:6px 0;border-left:3px solid var(--mist);padding-left:8px} ol#ev li.drop{border-color:var(--rust)} ol#ev li.pass,ol#ev li.rescued{border-color:var(--pine)}
.meta{color:var(--haze);font-size:14px}
a{color:var(--pine);text-underline-offset:3px} a.trace{font-size:13px;color:var(--haze);margin-left:6px} ul.list,ol.list{margin:4px 0;padding-left:20px} .list li{margin:5px 0}
blockquote{margin:6px 0;padding:8px 14px;border-left:4px solid var(--edge);background:var(--fog);font-size:17px} b.k{color:var(--haze);margin-right:6px}
.pick{border:1px solid var(--mist);border-left:4px solid var(--mark);border-radius:4px;padding:8px 14px;margin:8px 0} .pick h4{margin:0;font-size:16px} .pick p{margin:4px 0}
.no{color:var(--haze);font-size:13px;font-weight:400} .pick .list,.quote{font-size:14px;color:var(--ink-2)} pre{background:var(--fog);border-radius:4px;padding:8px 12px;margin:6px 0;white-space:pre-wrap}
details{margin:10px 0} summary{cursor:pointer}
@media(max-width:960px){.stand.open{display:block} .stand.open>:first-child{position:static}}
@media(max-width:720px){main{padding:12px}.cards,.row{grid-template-columns:1fr}ul.why{margin-left:0}.cells{grid-template-columns:repeat(2,minmax(0,1fr))}.cell{min-height:78px}}
@media print{
:root:root{color-scheme:light;--fog:#fff;--paper:#fff;--ink:#000;--ink-2:#222;--haze:#444;--mist:#bbb;--mist-2:#fff;--edge:#666;--pine:#000;--rust:#000;--violet:#222;--lit:#fff;--on-lit:#000;--half:#fff;--on-half:#000;--mark:#fff;--on-mark:#000}
main{max-width:none;padding:0} section{padding:8px 0} .btn,.panels,.trace,.search{display:none!important} .stand.open{display:block} .stand.open>:first-child{position:static}
.cell{min-height:0;border-color:#666!important;box-shadow:none!important} .cell.is-clear{border:2px solid #000!important} .cell .won{padding:0;font-weight:700} .legend i{border-color:#666!important} .legend .is-clear{border:2px solid #000!important}
.bar{border:1px solid #666;print-color-adjust:exact;-webkit-print-color-adjust:exact} i.all,i.pass{background:#444} i.drop{background:#ccc} i.new{background:#888}
.cell,.pick,.row,tr,.card{break-inside:avoid} h2,h3{break-after:avoid}
}
"""

JS = r"""
const D = JSON.parse(document.getElementById('lineage').textContent);
const S = D.S, byId = new Map(D.items.map(x => [String(x[0]), x]));
const q = document.getElementById('q'), hits = document.getElementById('hits'), ev = document.getElementById('ev'),
      title = document.getElementById('itemtitle');
const str = k => k < 0 ? '' : S[k];
function el(tag, text, cls) { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; }
function show(id) {
  const it = byId.get(String(id)); ev.replaceChildren();
  if (!it) { title.textContent = '그 번호의 항목이 기록에 없음'; return; }
  title.textContent = '항목 ' + it[0] + ' · ' + (it[1] || '(이름 없음)');
  for (const k of it[2]) {
    const [seq, at, step, result, by, source, reason, extra] = D.E[k];
    const li = el('li', undefined, str(result));
    const st = str(step), rs = str(result);
    const who = str(by).split(':')[0];
    let head = (st === 'pick' && D.picks[who] || D.steps[st] || st) + ' · ' + (D.results[rs] || rs);
    if (extra.stage !== undefined) head = (D.steps[st] || st) + ' ' + extra.stage + '단계 · ' + (D.results[rs] || rs);
    li.append(el('div', head));
    if (reason >= 0) li.append(el('div', '왜: ' + str(reason)));
    const meta = el('div', '누가: ' + str(by) + ' · 날짜: ' + str(at) + ' · 기록 순서: ' + seq + ' · 출처: ', 'meta');
    const src = str(source);
    if (/^https?:\/\/\S+$/.test(src)) { const a = el('a', src); a.href = src; a.rel = 'noopener noreferrer'; a.target = '_blank'; meta.append(a); }
    else meta.append(document.createTextNode(src));
    li.append(meta);
    const more = Object.entries(extra).filter(([k]) => k !== 'stage').map(([k, v]) => k + ': ' + (Array.isArray(v) ? v.join(', ') : v));
    if (more.length) li.append(el('div', more.join(' · '), 'meta'));
    ev.append(li);
  }
  title.scrollIntoView({block: 'nearest'});
}
function search() {
  const t = q.value.trim().toLowerCase(); hits.replaceChildren();
  if (!t) return;
  const add = it => { const a = el('a', it[0] + ' ' + it[1]); a.href = '#'; a.dataset.item = it[0]; hits.append(a); };
  const exact = byId.get(t);   // 번호가 정확히 맞는 항목은 이름 검색과 따로 맨 앞에
  if (exact) add(exact);
  let shown = 0;
  for (const it of D.items) {
    if (it === exact || !it[1].toLowerCase().includes(t)) continue;
    add(it);
    if (++shown >= 200) { hits.append(el('span', '… 더 있음. 낱말을 더 적어 주세요', 'meta')); break; }
  }
  if (!exact && !shown) hits.append(el('span', '맞는 항목 없음', 'meta'));
}
q.addEventListener('input', search);
// 칸을 누르면 그 자리의 것이 열리고, 다시 누르거나 닫기를 누르면 닫힌다
function openSlot(key) {
  const cell = document.querySelector('.cell[data-slot="' + key + '"]'), on = cell.getAttribute('aria-expanded') !== 'true';
  for (const c of document.querySelectorAll('.cell')) {
    const mine = on && c === cell;
    c.setAttribute('aria-expanded', mine);
    document.getElementById('slot-' + c.dataset.slot).hidden = !mine;
  }
  document.querySelector('.stand').classList.toggle('open', on);
  if (!on) return cell.focus();
  document.getElementById('slot-' + key + '-name').focus({preventScroll: true});
  document.getElementById('slot-' + key).scrollIntoView({block: 'nearest'});
}
document.addEventListener('click', e => {
  const a = e.target.closest('a[data-item]'), b = e.target.closest('button');
  if (a) { e.preventDefault(); show(a.dataset.item); }
  else if (b && b.dataset.slot) openSlot(b.dataset.slot);
  else if (b && b.id === 'look') {
    const light = document.documentElement.dataset.look !== 'light';
    document.documentElement.dataset.look = light ? 'light' : 'dark';
    b.textContent = light ? '어두운 판으로 보기' : '밝은 판으로 보기';
  }
});
document.addEventListener('keydown', e => {
  const p = e.key === 'Escape' && !e.isComposing && e.target.closest('.cell-panel');
  if (p) openSlot(p.id.slice(5));
});
"""


def render(events, c=None, setup=None):
    """사건 목록 → HTML 글. c를 주지 않으면 count_events로 센다(검사를 통과한 기록만). setup은 _todo."""
    if c is None:
        c = count_events([(n, ev, None) for n, ev in enumerate(events, 1)])
    c = with_cells(c, events)
    s = _Story(events)
    data = json.dumps(lineage(events), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>안개지도</title><style>{CSS}</style></head>
<body><main>
<div class="top"><h1>안개지도</h1><button type="button" class="btn" id="look">밝은 판으로 보기</button></div>
<p class="note">부탁한 일에 무엇을 쓰면 좋은지 찾아 고르고, 어디까지 보고 골랐는지 남긴 것. 위에서부터 읽으면 됨.</p>
<section><h2>무엇을 부탁했나</h2>{_asked(events)}{_ordered(events)}</section>
{_board(c, s)}
<section><h2>고른 것과 까닭</h2>{_chosen(c, s)}</section>
<section><h2>바로 할 일</h2>{_todo(s, setup)}</section>
<section><h2>본 곳과 못 본 곳</h2>{_places(s)}</section>
<section><h2>버린 것과 까닭</h2>{_left_out(s)}</section>
<h2 class="part">숫자로 확인하기</h2>
<p class="note">정말 넓게 봤는지 따져 볼 때 보는 곳. 숫자는 모두 기록 파일에서 센 값(fogmap.count)이고 손으로 적은 숫자 없음.</p>
<section><h2>얼마나 봤나</h2>{_head(c)}</section>
<section><h2>걸러진 흐름</h2>{_flow(c)}</section>
<section><h2>세 숫자와 넷째 숫자(추정)</h2>{_three(c)}</section>
<section><h2>통과율이 낮은 출처</h2>{_sources(c)}</section>
<section><h2>표본·사람 개입·멈춤</h2>{_rest(c)}</section>
<section class="search"><h2>항목의 계보</h2>
<p class="note">항목 이름 일부나 번호를 적고 고르면, 그 항목에 일어난 일을 기록 순서대로 보임(누가·왜·출처·날짜).</p>
<input id="q" type="search" placeholder="이름 일부 또는 번호" autocomplete="off">
<div id="hits"></div><h3 id="itemtitle"></h3><ol id="ev"></ol>
</section>
</main>
<script type="application/json" id="lineage">{data}</script>
<script>{JS}</script>
</body></html>
"""


def build(path, out, setup=None):
    refuse_same_file(out, [path])
    rows = [(no, cleaned(ev), err) for no, ev, err in load(path)]      # 앞 판의 기록에는 비밀값이 남아 있을 수 있다. 세는 숫자의 이름(버린 까닭)에도 나오므로 세기 전에
    c = count_events(rows)
    page = render([ev for _, ev, _ in rows if ev is not None], c, setup)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    return c


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.view", description="조사 기록 → 한 장짜리 HTML 화면(시안)")
    ap.add_argument("path", help="조사 기록(.jsonl)")
    ap.add_argument("out", help="만들 HTML(커밋하지 않는 곳, 예 incoming/ 아래)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    try:
        build(a.path, a.out)
    except (RecordError, SameFileError) as e:
        print(e)
        return 1
    print(f"화면 → {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
