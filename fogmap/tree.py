"""조사 기록 여러 개(또는 DB의 프로젝트 하나)에서 한 장짜리 출처 나무 화면(시안)과 같은 나무의 JSON을 만든다(이슈 #77).

    python -m fogmap.tree 칸.json 화면.html 기록.jsonl [기록2.jsonl 폴더/ ...] [--json 나무.json]
    python -m fogmap.db tree 안개.db --project 1 화면.html [--json 나무.json]     DB에서 프로젝트 하나

나무: 프로젝트 → 칸 → (칸에 조사가 둘 이상이면 조사) → 볼 곳 → 검색어 → 페이지 → 항목. 처음에는 접혀 있고 눌러 펼침.
- 볼 곳: 항목의 첫 `from`(모으기 사건). 다른 목록에서 새로 되살린 항목은 그 목록(`list`). 볼 곳 갈래는 이름으로 나눔
  (KINDS 차례: 범위안 검증 목록 또는 새로 되살린 항목이 있음 → 이름에 '분야 부품' → 이름에 '검색' 또는 그 볼 곳 항목 중
  하나라도 검색어 있음 → 범위안 seed_sources → 그 밖. 볼 곳 전체로 정하므로 항목 차례와 상관없음)
- 검색어: 모으기 사건의 query(이슈 #77에서 더한 칸). 없으면 이 층이 없고 볼 곳 아래 바로 페이지(옛 기록)
- 페이지: 모으기 사건의 source(후보를 본 쪽). 되살린 항목은 되살림 사건의 source
- 항목마다 한 군데에만 놓임(from이 여럿이면 첫 것, 나머지는 항목 글에 "다른 볼 곳에서도")

항목의 진하기(차례대로 먼저 맞는 것 하나)
1. 고름: 지금 고른 것(fogmap.count의 picks.items, 항목마다 마지막 고름 결정이 picked). 자리와 고른 이유
2. 읽음: 읽음 표시(read result read)가 있고 고르지 않은 것. 마지막 판정과 이유
3. 버림: 읽지 않았고 지금 버림 상태(fogmap.count.dropped_now). 버린 이유는 눌러서
4. 안 읽음: 그 밖(번호 받은 항목 중 읽지 않았고 버림 상태도 아님). 안 읽은 이유(안 읽기로 함·글 못 읽음·열기 실패, 없으면 "이유 기록 없음")
조사마다 넷의 합 = 번호 받은 항목(flow.numbered), 고름 = picks.count, 고름 + 읽음 = flow.read (테스트가 count와 맞춰 봄).

지킬 것
- 숫자는 모두 이 모듈이 만든 나무(= JSON 내보내기)에 있는 값. 화면(HTML·스크립트)은 세지 않고 data-num 경로로 그 값을 보인다.
  조사 칸의 count 값은 fogmap.count 결과 그대로(파일: count_file, DB: db.count_run). 조사끼리 더하지 않는다.
- 바깥 글꼴·스크립트를 불러오지 않는다(인터넷 없이 열림). 기록에서 온 글은 모두 이스케이프한다.
- 연도 기준 보기는 항목이 나온 날짜가 기록에 있을 때만. 지금 기록 형식에는 그 칸이 없어 늘 꺼 둔다(이유를 화면에).
"""

import argparse
import json
import os
import sys

from . import view
from .count import RecordError, count_file, dropped_now
from .project import MapError, _cell_order, _run_info, load_cells, record_files
from .record import load, slots_of
from .view import SameFileError, _e, lab, refuse_same_file

TIERS = ("picked", "read", "unread", "dropped")
TIER_NAMES = {"picked": "고름", "read": "읽었으나 고르지 않음", "unread": "안 읽음", "dropped": "버림"}
KINDS = {"verify": "검증 목록", "part": "분야 부품", "search": "검색", "seed": "일부러 고른 볼 곳", "other": "목록·그 밖"}
NO_DATE = "날짜 기록 없음: 기록 형식에 항목이 나온 날짜 칸이 아직 없음"
UNREAD_WORDS = {"no-text": "열었으나 글 못 읽음", "open-failed": "열기 실패", "open-unknown": "성공 여부 기록 없음"}


def _zero():
    return {t: 0 for t in TIERS}


def _add(n, tier):
    n["tiers"][tier] += 1


def items_of(events, c):
    """조사 하나의 항목 목록(번호 차례). c는 그 기록의 fogmap.count 결과."""
    plan = {}
    for ev in events:
        if ev.get("step") == "scope":
            plan = ev["plan"]
    verify, seeds = set(plan.get("verify_lists") or []), set(plan.get("seed_sources") or [])
    info, read, judge, unread_why, last_drop = {}, set(), {}, {}, {}
    for ev in events:
        step, i = ev.get("step"), ev.get("item")
        if step == "collect":
            frm = ev.get("from") or [ev["source"]]
            info[i] = {"name": ev["name"], "from": list(frm), "query": ev.get("query"), "page": ev["source"], "rescued_new": False}
        elif step == "rescue" and i not in info:
            info[i] = {"name": ev.get("name") or "", "from": [ev.get("list") or "다른 목록"], "query": None,
                       "page": ev["source"], "rescued_new": True}
        elif step == "read":
            if ev["result"] == "read":
                read.add(i)
            else:
                unread_why[i] = UNREAD_WORDS[ev["result"]] + (f" ({ev['note']})" if ev.get("note") else "")
        elif step == "skip":
            unread_why[i] = ev["reason"]
        elif step == "judge":
            judge[i] = (ev["result"], ev.get("reason"))
        elif step == "filter" and ev["result"] == "drop":
            last_drop[(i, ev["stage"])] = ev.get("reason")
    picks = {x["item"]: x["reason"] for x in c["picks"]["items"]}
    slot, names = {x["item"]: x["slot"] for x in c["pick_slots"]["by_item"]}, slots_of(events)
    dropped = {}
    for i, st, why in dropped_now(events):
        dropped.setdefault(i, (st, why))
    # 갈래는 볼 곳 전체로 정함(항목 차례에 따라 바뀌지 않게, 검토 1/2 지적 1): 그 볼 곳의 항목 가운데 하나라도
    # 다른 목록에서 새로 들어왔으면 검증 목록, 하나라도 검색어가 있으면 검색
    has_query, has_new = set(), set()
    for x in info.values():
        if x["query"]:
            has_query.add(x["from"][0])
        if x["rescued_new"]:
            has_new.add(x["from"][0])

    def kind_of(src):
        if src in has_new or src in verify:
            return "verify"
        if "분야 부품" in src:
            return "part"
        if "검색" in src or src in has_query:
            return "search"
        return "seed" if src in seeds else "other"

    out = []
    for i in sorted(info):
        x = info[i]
        src = x["from"][0]
        kind = kind_of(src)
        it = {"item": i, "name": x["name"], "source": src, "kind": kind, "also_from": x["from"][1:],
              "query": x["query"], "page": x["page"]}
        if i in picks:
            it.update(tier="picked", slot=slot.get(i), slot_name=names.get(slot.get(i), "자리 안 적음"), why=picks[i])
        elif i in read:
            res, why = judge.get(i, ("판정 없음", None))
            it.update(tier="read", judged=res, why=why or "")
        elif i in dropped:
            st, why = dropped[i]
            it.update(tier="dropped", stage=st, why=why or "")
        else:
            it.update(tier="unread", why=unread_why.get(i, "이유 기록 없음"))
        out.append(it)
    return out


def run_node(run, events, c):
    """조사 하나 → 볼 곳 → 검색어 → 페이지 → 항목 나무와 그 조사의 count 값."""
    items = items_of(events, c)
    node = {"run": run, "tiers": _zero(), "items_total": len(items),
            "count": {"numbered": c["flow"]["numbered"], "read": c["flow"]["read"], "picks": c["picks"]["count"],
                      "candidates": c["flow"]["candidates"]},
            "sources": [], "lineage": view.lineage(events)}
    srcs = {}
    for it in items:
        s = srcs.get(it["source"])
        if s is None:
            s = srcs[it["source"]] = {"name": it["source"], "kind": it["kind"], "kind_name": KINDS[it["kind"]],
                                      "tiers": _zero(), "queries": [], "_q": {}}
            node["sources"].append(s)
        q = s["_q"].get(it["query"])
        if q is None:
            q = s["_q"][it["query"]] = {"query": it["query"], "tiers": _zero(), "pages": [], "_p": {}}
            s["queries"].append(q)
        p = q["_p"].get(it["page"])
        if p is None:
            p = q["_p"][it["page"]] = {"page": it["page"], "tiers": _zero(), "items": []}
            q["pages"].append(p)
        p["items"].append(it)
        for n in (node, s, q, p):
            _add(n, it["tier"])
    for s in node["sources"]:
        del s["_q"]
        for q in s["queries"]:
            del q["_p"]
    return node


def tree(title, note, cells, runs, made_from):
    """cells: [{"id", "name"}], runs: [{"run", "cell", "events", "count"}] (칸 차례·시작 순)."""
    out = {"title": title, "note": note, "made_from": made_from, "tiers": TIER_NAMES, "kinds": KINDS,
           "year_view": {"enabled": False, "reason": NO_DATE}, "cells": []}
    by_cell = {}
    for r in runs:
        by_cell.setdefault(r["cell"], []).append(run_node(r["run"], r["events"], r["count"]))
    for c in cells:
        out["cells"].append({"id": c["id"], "name": c.get("name", ""), "runs": by_cell.pop(c["id"], [])})
    if by_cell:
        out["cells"].append({"id": None, "name": "칸 대응 없음", "runs": [n for v in by_cell.values() for n in v]})
    return out


# ---- 모으기 ----

def collect_files(cells_path, paths):
    m = load_cells(cells_path)
    owner = {r: c["id"] for c in m["cells"] for r in c.get("runs") or []}
    runs = []
    for f in record_files(paths):
        events = [ev for _, ev, _ in load(f) if ev is not None]
        try:
            c = count_file(f)
        except RecordError as e:
            raise RecordError(f"{f}: {e}") from e
        run, _ = _run_info(events)
        runs.append({"run": run, "cell": owner.get(run), "events": events, "count": c})
    return tree(m.get("title") or "출처 나무", m.get("note"), m["cells"], runs, "기록 파일")


def collect_db(db_path, project_id):
    from . import db
    import sqlite3
    if not os.path.isfile(db_path):
        raise MapError(f"DB 파일이 없음: {db_path}")
    con = db.connect(db_path)
    try:
        p = con.execute("SELECT purpose FROM project WHERE project_id = ?", (project_id,)).fetchone()
        if p is None:
            raise MapError(f"DB에 프로젝트 {project_id}가 없음")
        cells = sorted(({"id": code, "name": name} for code, name in con.execute("SELECT cell_code, name FROM common_cell")),
                       key=lambda c: _cell_order(c["id"]))
        rows = con.execute("SELECT run_id, cell_code FROM research_run WHERE project_id = ? ORDER BY started_at, run_id",
                           (project_id,)).fetchall()
        runs = [{"run": run, "cell": cell, "events": db.events_of(con, run), "count": db.count_run(con, run)}
                for run, cell in sorted(rows, key=lambda r: _cell_order(r[1]))]
    except sqlite3.DatabaseError as e:
        raise MapError(f"DB를 읽지 못함: {db_path} ({e})") from e
    finally:
        con.close()
    return tree(p[0], f"DB {os.path.basename(db_path)}의 프로젝트 {project_id}. DB에는 검색어 칸 자리가 없어 검색어 층이 없음",
                cells, runs, "DB")


# ---- HTML ----

def num(path, v):
    return view.num(path, v)


def _counts(path, t):
    """진하기별 수 네 개(나무 안 값 그대로)."""
    return "".join(f'<span class="c c-{k}" title="{_e(TIER_NAMES[k])}">{num(path + ["tiers", k], t[k])}</span>' for k in TIERS)


def _attrs(t):
    return " ".join(f'data-{k}="{1 if t[k] else 0}"' for k in TIERS)


def _item(it, path, ri, run):
    tier = it["tier"]
    head = (f'<a href="#" class="nm" data-run="{ri}" data-runname="{_e(run)}" data-item="{_e(it["item"])}">{lab(it["name"] or "(이름 없음)")}</a>'
            f' <span class="no">{lab("#" + str(it["item"]))}</span> <span class="tg">{_e(TIER_NAMES[tier])}</span>')
    if tier == "picked":
        body = f' <span class="why">{lab(it["slot_name"])} 자리 · {lab(it["why"])}</span>'
    elif tier == "read":
        body = f' <span class="why">판정 {lab(it["judged"])}{" · " + lab(it["why"]) if it["why"] else ""}</span>'
    elif tier == "dropped":
        body = (f' <details class="dw"><summary>버린 이유</summary>거르기 {lab(it["stage"])}단계 · {lab(it["why"] or "(이유 없음)")}'
                f'</details>')
    else:
        body = f' <span class="why">· {lab(it["why"])}</span>'
    also = (f' <span class="also">다른 볼 곳에서도: {", ".join(lab(x) for x in it["also_from"])}</span>' if it["also_from"] else "")
    return f'<div class="it t-{tier}" data-tier="{tier}">{head}{body}{also}</div>'


def _page(p, path, ri, run):
    href = p["page"]
    link = (f'<a class="pg" href="{_e(href)}" rel="noopener noreferrer" target="_blank">{lab(href)}</a>'
            if href.startswith(("http://", "https://")) else lab(href))
    items = "".join(_item(it, path, ri, run) for it in p["items"])
    return f'<details class="n pg" {_attrs(p["tiers"])}><summary><span class="lv">페이지</span> {link} {_counts(path, p["tiers"])}</summary>{items}</details>'


def _source(s, path, ri, run):
    parts = []
    for qi, q in enumerate(s["queries"]):
        qp = path + ["queries", qi]
        pages = "".join(_page(p, qp + ["pages", pi], ri, run) for pi, p in enumerate(q["pages"]))
        if q["query"] is None:
            parts.append(pages)          # 검색어 기록 없음: 볼 곳 아래 바로 페이지
        else:
            parts.append(f'<details class="n q" {_attrs(q["tiers"])}><summary><span class="lv">검색어</span> {lab(q["query"])} '
                         f'{_counts(qp, q["tiers"])}</summary>{pages}</details>')
    return (f'<details class="n src k-{s["kind"]}" {_attrs(s["tiers"])}><summary><span class="lv">볼 곳</span> '
            f'<span class="kd">{_e(s["kind_name"])}</span> {lab(s["name"])} {_counts(path, s["tiers"])}</summary>{"".join(parts)}</details>')


def _run(r, path, ri, many):
    srcs = "".join(_source(s, path + ["sources", si], ri, r["run"]) for si, s in enumerate(r["sources"]))
    cnt = (f'<p class="note">count: 번호 받은 항목 {num(path + ["count", "numbered"], r["count"]["numbered"])}'
           f' · 읽음 {num(path + ["count", "read"], r["count"]["read"])} · 고름 {num(path + ["count", "picks"], r["count"]["picks"])}</p>')
    if not many:
        return cnt + srcs
    return (f'<details class="n run" {_attrs(r["tiers"])}><summary><span class="lv">조사</span> {lab(r["run"])} '
            f'{_counts(path, r["tiers"])}</summary>{cnt}{srcs}</details>')


def render(t):
    cells, pages = [], []
    ri = 0
    for ci, c in enumerate(t["cells"]):
        cp = ["cells", ci]
        if not c["runs"]:
            cells.append(f'<div class="n none"><span class="lv">칸</span> {lab(c["id"] or "")} {lab(c["name"])} · 조사 안 함</div>')
            continue
        body = []
        for k, r in enumerate(c["runs"]):
            body.append(_run(r, cp + ["runs", k], ri, len(c["runs"]) > 1))
            pages.append(r["lineage"])
            ri += 1
        run_counts = "".join(f'<span class="rc">{lab(r["run"])} {_counts(cp + ["runs", k], r["tiers"])}</span>'
                             for k, r in enumerate(c["runs"]))
        tiers_any = {k: any(r["tiers"][k] for r in c["runs"]) for k in TIERS}    # 그 진하기가 있나(보기 바꿀 때 숨길지), 세지 않음
        cells.append(f'<details class="n cell" {_attrs(tiers_any)}><summary><span class="lv">칸</span> {lab(c["id"] or "")} '
                     f'{lab(c["name"])} {run_counts}</summary>{"".join(body)}</details>')
    data = json.dumps(pages, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    legend = "".join(f'<span class="lg t-{k}">{_e(TIER_NAMES[k])}</span>' for k in TIERS)
    yv = t["year_view"]
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>안개지도 출처 나무(시안)</title><style>{CSS}</style></head>
<body><main>
<h1>{lab(t["title"])}</h1>
{f'<p class="note">{lab(t["note"])}</p>' if t.get("note") else ""}
<p class="note">모든 항목이 어디서 왔는지 칸 → 볼 곳 → 검색어 → 페이지 → 항목 차례로 따라 내려가 봄. 눌러서 펼침. 숫자는 기록에서 센 값(같은 나무를 JSON으로도 내보냄). 칸 안 조사끼리 더하지 않음.</p>
<section class="tools"><div class="legend">진하기: {legend} <span class="note">수는 차례대로 고름 · 읽음 · 안 읽음 · 버림</span></div>
<div class="modes" role="group" aria-label="보는 방식">
<button type="button" data-mode="all" class="on">칸 기준</button>
<button type="button" data-mode="picked">고른 것만</button>
<button type="button" data-mode="unread">안 읽은 것만</button>
<button type="button" data-mode="year" disabled title="{_e(yv["reason"])}">연도 기준</button>
<span class="note">{"" if yv["enabled"] else lab(yv["reason"])}</span></div></section>
<section class="tree">{"".join(cells)}</section>
<section class="lin"><h2 id="itemtitle">항목을 누르면 그 항목의 계보(사건을 순서대로, 누가·언제·출처)가 여기 보임</h2><ol id="ev"></ol></section>
</main>
<script type="application/json" id="lineage">{data}</script>
<script>{JS}</script>
</body></html>
"""


CSS = view.CSS + """
main{max-width:1200px}
section.tools{position:sticky;top:0;z-index:2}
.legend .lg{display:inline-block;margin:0 6px;padding:1px 8px;border-radius:4px;border-left:4px solid #ccc}
.modes{margin-top:6px} .modes button{margin-right:6px;padding:4px 10px;border:1px solid #2456a6;background:#fff;color:#2456a6;border-radius:5px;cursor:pointer}
.modes button.on{background:#2456a6;color:#fff} .modes button:disabled{border-color:#bbb;color:#999;cursor:not-allowed}
details.n{margin:2px 0 2px 14px} details.cell{margin-left:0;background:#fff;border-radius:6px;padding:4px 8px;margin:6px 0;box-shadow:0 1px 2px #0001}
details.n>summary{cursor:pointer;padding:2px 0} .none{color:#888;margin:6px 0;padding:4px 8px}
.lv{display:inline-block;min-width:3.2em;font-size:.75rem;color:#666} .kd{font-size:.75rem;padding:0 5px;border-radius:3px;background:#e8e6f2;color:#4a3d7a}
.k-part .kd{background:#e3efe6;color:#2d5f3c} .k-search .kd{background:#e6eef8;color:#2456a6} .k-verify .kd{background:#f6ece2;color:#8a4a1c}
.c{display:inline-block;min-width:2.2em;text-align:right;font-size:.8rem;margin-left:4px;padding:0 3px;border-radius:3px}
.c-picked{background:#1f6b3d;color:#fff} .c-read{background:#cfe3d6} .c-unread{background:#eee;color:#777} .c-dropped{background:#f3e2d8;color:#8a5a3c}
.rc{margin-left:10px;font-size:.85rem}
.it{margin:1px 0 1px 18px;padding:2px 6px;border-left:4px solid #ccc;font-size:.9rem}
.t-picked{font-weight:700;border-color:#1f6b3d;background:#eef6f0;color:#111}
.t-read{border-color:#7fb08f;color:#333} .t-unread{color:#999;border-color:#e2e2e2} .t-dropped{color:#aaa;border-color:#ecd6c8}
.it .tg{font-size:.72rem;font-weight:400;color:#666} .it .no{font-size:.75rem;color:#888;font-weight:400}
.it .why{font-weight:400} .it .also{font-size:.78rem;color:#888;font-weight:400}
.it a.nm{color:inherit} details.dw{display:inline} details.dw summary{display:inline;cursor:pointer;color:#a77}
a.pg{color:#2456a6;word-break:break-all}
body.m-picked .it:not(.t-picked),body.m-picked details.n[data-picked="0"],body.m-picked .none{display:none}
body.m-unread .it:not(.t-unread),body.m-unread details.n[data-unread="0"],body.m-unread .none{display:none}
section.lin{position:sticky;bottom:0;max-height:40vh;overflow:auto}
.it.hit{outline:2px solid #c9774a;outline-offset:1px}
"""

JS = r"""
const P = JSON.parse(document.getElementById('lineage').textContent);
const ev = document.getElementById('ev'), title = document.getElementById('itemtitle');
function el(tag, text, cls) { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; }
function show(ri, id) {
  const D = P[ri]; const S = D.S; const str = k => k < 0 ? '' : S[k];
  const it = D.items.find(x => String(x[0]) === String(id)); ev.replaceChildren();
  if (!it) { title.textContent = '그 번호의 항목이 기록에 없음'; return; }
  title.textContent = '항목 ' + it[0] + ' · ' + (it[1] || '(이름 없음)') + ' 의 계보';
  for (const k of it[2]) {
    const [seq, at, step, result, by, source, reason, extra] = D.E[k];
    const st = str(step), rs = str(result), li = el('li', undefined, rs);
    const who = str(by).split(':')[0];
    let head = (st === 'pick' && D.picks[who] || D.steps[st] || st) + (extra.stage !== undefined ? ' ' + extra.stage + '단계' : '') + ' · ' + (D.results[rs] || rs);
    li.append(el('div', head));
    if (reason >= 0) li.append(el('div', '왜: ' + str(reason)));
    li.append(el('div', '누가: ' + str(by) + ' · 언제: ' + str(at) + ' · 기록 순서: ' + seq + ' · 출처: ' + str(source), 'meta'));
    const more = Object.entries(extra).filter(([k]) => k !== 'stage').map(([k, v]) => k + ': ' + (Array.isArray(v) ? v.join(', ') : v));
    if (more.length) li.append(el('div', more.join(' · '), 'meta'));
    ev.append(li);
  }
}
// 다른 화면(조사 순서도, fogmap.flow --tree)에서 온 주소 #run=조사이름&item=번호: 그 항목까지 펼치고 계보를 보임(이슈 #97)
function fromHash() {
  const h = new URLSearchParams(location.hash.slice(1)), run = h.get('run'), item = h.get('item');
  if (!run || !item) return;
  const a = Array.from(document.querySelectorAll('a.nm')).find(x => x.dataset.runname === run && x.dataset.item === item);
  document.querySelectorAll('.it.hit').forEach(x => x.classList.remove('hit'));
  if (!a) { title.textContent = '이 나무에 그 항목이 없음: ' + run + ' #' + item; ev.replaceChildren(); return; }
  for (let d = a.closest('details'); d; d = d.parentElement.closest('details')) d.open = true;
  a.closest('.it').classList.add('hit');
  a.scrollIntoView({block: 'center'});
  show(Number(a.dataset.run), item);
}
window.addEventListener('hashchange', fromHash);
fromHash();
document.addEventListener('click', e => {
  const a = e.target.closest('a.nm');
  if (a) { e.preventDefault(); show(Number(a.dataset.run), a.dataset.item); return; }
  const b = e.target.closest('button[data-mode]');
  if (b && !b.disabled) {
    document.querySelectorAll('button[data-mode]').forEach(x => x.classList.toggle('on', x === b));
    document.body.className = b.dataset.mode === 'all' ? '' : 'm-' + b.dataset.mode;
    if (b.dataset.mode !== 'all') document.querySelectorAll('details.n[data-' + b.dataset.mode + '="1"]').forEach(d => d.open = true);
  }
});
"""


def write(t, out, json_out=None):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(t))
    if json_out:
        os.makedirs(os.path.dirname(os.path.abspath(json_out)), exist_ok=True)
        with open(json_out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(t, f, ensure_ascii=False, indent=1)


def build(cells_path, paths, out, json_out=None):
    refuse_same_file(out, [cells_path] + record_files(paths))
    if json_out:
        refuse_same_file(json_out, [cells_path, out] + record_files(paths))
    t = collect_files(cells_path, paths)
    write(t, out, json_out)
    return t


def build_db(db_path, project_id, out, json_out=None):
    refuse_same_file(out, [db_path])
    if json_out:
        refuse_same_file(json_out, [db_path, out])
    t = collect_db(db_path, project_id)
    write(t, out, json_out)
    return t


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.tree", description="조사 기록 여러 개 → 출처 나무 화면 한 장(+ JSON)")
    ap.add_argument("cells", help="칸 대응 파일(JSON, fogmap.project와 같은 꼴)")
    ap.add_argument("out", help="만들 HTML(커밋하지 않는 곳, 예 incoming/ 아래)")
    ap.add_argument("paths", nargs="+", help="조사 기록(.jsonl) 또는 그것이 든 폴더")
    ap.add_argument("--json", dest="json_out", help="같은 나무를 JSON 하나로도 내보냄(AI용)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        build(a.cells, a.paths, a.out, a.json_out)
    except (RecordError, MapError, SameFileError) as e:
        print(e)
        return 1
    print(f"화면 → {a.out}" + (f" / JSON → {a.json_out}" if a.json_out else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
