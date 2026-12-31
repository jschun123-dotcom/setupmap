"""조사 기록 여러 개를 칸(공통 칸)마다 모아 한 장짜리 프로젝트 전체 화면을 만든다.

    python -m fogmap.project 칸.json 화면.html 기록.jsonl [기록2.jsonl 폴더/ ...]
    python -m fogmap.db map 안개.db --project 1 화면.html          DB에서 프로젝트 하나를 골라 그리기(이슈 #69)

DB에서 그릴 때(collect_db)는 칸 대응 파일이 없다. 칸은 DB의 공통 칸(common_cell) 전부, 조사는 그 프로젝트의
research_run이 묶인 칸에 들어간다. 숫자는 DB에서 꺼낸 기록(fogmap.db.events_of)을 fogmap.count로 센 값(fogmap.db.count_run).
조사 카드의 누구는 DB에 있는 대로 둘 다 보인다: 맡긴 이(research_run.run_by)와 기록을 남긴 이(사건 by_who 목록).
어느 쪽으로 셀지는 정하지 않았으므로(SD_03 research_run 주석) 여기서 고르거나 합치지 않는다.

칸 대응 파일(JSON): {"title": "화면 제목", "note": "설명(선택)",
                    "cells": [{"id": "C1", "name": "목적과 결과", "runs": ["조사 이름(run)", ...]}, ...]}
기록은 그 안의 run 이름으로 칸에 들어간다. runs는 비어 있지 않은 글의 목록(없으면 빈 목록), 칸 id는 칸마다 달라야 한다.
runs에 적었으나 들어온 기록에 없는 조사 이름은 화면의 그 칸과 명령 출력에 알린다. 폴더를 주면 그 폴더 바로 아래의 .jsonl을 모두 읽는다.

보이는 것
- 위쪽 지도: 칸마다 기록별 본 비율(분모 글과 함께), 모은 후보·되살림·읽음·쓸모, 알지만 안 본 것, 멈춘 이유.
  덜 본 기록일수록 안개가 짙음(안개 짙기 = 1 - 본 비율, 비율이 없으면 가득). 기록이 없는 칸은 "조사 안 함".
- 같은 칸에 기록이 둘 이상이면 기록마다 따로(run 이름과 범위안을 적은 이) 보이고, 합쳐서 한 비율로 만들지 않는다.
- 기록을 고르면 그 조사 한 번 화면(fogmap.view가 그리는 것)을 아래 틀 안에 띄운다.
- 고른 것 한 벌: 프로젝트 전체에서 지금 고른 것(항목마다 마지막 결정이 고름인 것)을 자리별(데이터·방법·도구·평가지표·
  자리 안 적음)로 모은 절. 자리별 수는 조사마다 따로(count 결과 pick_slots), 조사끼리 더하지 않는다. 뺀 것은 따로.

지킬 것
- 숫자는 모두 기록마다 fogmap.count.count_file 결과(= python -m fogmap count --json)에서 가져온다. 여기서 세거나
  기록끼리 더하지 않는다. 숫자 칸 경로는 ["records", 기록 차례, ...count 결과 안 경로].
- 바깥 자원을 불러오지 않는다(인터넷 없이 열림). 조사 한 번 화면은 HTML 안 JSON에 글로 넣고 고를 때만 띄운다.
"""

import argparse
import json
import os
import sqlite3
import sys

from . import view
from .count import RecordError, count_file
from .record import ALL_SLOTS, OLD_SLOTS, load
from .view import SameFileError, _e, lab, num, refuse_same_file


class MapError(Exception):
    pass


def record_files(paths):
    """파일과 폴더(바로 아래 .jsonl) → 파일 목록(폴더 안은 이름 순, 같은 파일은 한 번)."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            found = sorted(os.path.join(p, f) for f in os.listdir(p) if f.endswith(".jsonl"))
        elif os.path.isfile(p):
            found = [p]
        else:
            raise MapError(f"기록 파일·폴더를 찾지 못함: {p}")
        out += [f for f in found if os.path.abspath(f) not in {os.path.abspath(x) for x in out}]
    return out


def load_cells(path):
    try:
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError) as e:
        raise MapError(f"칸 대응 파일을 읽지 못함: {path} ({e})") from e
    cells = m.get("cells") if isinstance(m, dict) else None
    if not isinstance(cells, list) or not cells:
        raise MapError("칸 대응 파일에 cells 목록이 없음")
    owner, ids = {}, set()
    for c in cells:
        if not isinstance(c, dict) or not isinstance(c.get("id"), str) or not c["id"]:
            raise MapError(f"칸마다 id(글)가 있어야 함: {c!r}")
        if c["id"] in ids:
            raise MapError(f"칸 id {c['id']!r}가 두 번 나옴(칸마다 다른 id)")
        ids.add(c["id"])
        runs = c.get("runs", [])
        if not isinstance(runs, list) or not all(isinstance(r, str) and r.strip() for r in runs):
            raise MapError(f"칸 {c['id']}의 runs는 조사 이름(비어 있지 않은 글) 목록이어야 함: {runs!r}")
        for r in runs:
            if r in owner:
                raise MapError(f"조사 이름 {r!r}이 두 칸({owner[r]}, {c['id']})에 들어 있음")
            owner[r] = c["id"]
    return m


def missing_runs(m, records):
    """칸 대응의 runs에 적었으나 들어온 기록에 그 조사 이름이 없는 것 {칸 id: [조사 이름]} (칸 차례대로)."""
    got = {r["run"] for r in records}
    out = {}
    for c in m["cells"]:
        miss = [r for r in c.get("runs", []) if r not in got]
        if miss:
            out[c["id"]] = miss
    return out


def _run_info(events):
    """run 이름과 범위안을 적은 이(마지막 범위안, 없으면 첫 사건의 by)."""
    scopes = [ev for ev in events if ev.get("step") == "scope"]
    head = scopes[-1] if scopes else (events[0] if events else {})
    return head.get("run"), head.get("by")


def collect(cells_path, paths):
    """칸 대응과 기록 → (대응, 기록 목록). 기록마다 file, run, by, cell, count, page."""
    m = load_cells(cells_path)
    owner = {r: c["id"] for c in m["cells"] for r in c.get("runs") or []}
    records = []
    for f in record_files(paths):
        rows = load(f)
        events = [ev for _, ev, _ in rows if ev is not None]
        try:
            c = count_file(f)
        except RecordError as e:
            raise RecordError(f"{f}: {e}") from e
        run, by = _run_info(events)
        records.append({"file": os.path.basename(f), "path": f, "run": run, "by": by,
                        "cell": owner.get(run), "count": c, "page": view.render(events, c)})
    return m, records


def _cell_order(code):
    """공통 칸 차례(C1, C2, …, C10). 번호가 아닌 칸 이름은 뒤에 글 순으로."""
    tail = code[1:]
    return (0, int(tail), code) if code[:1] == "C" and tail.isdigit() else (1, 0, code)


def collect_db(db_path, project_id):
    """DB와 프로젝트 번호 → (칸 목록, 기록 목록). 기록마다 run, run_by, writers, cell, count, page(file·path는 None)."""
    from . import db
    if not os.path.isfile(db_path):
        raise MapError(f"DB 파일이 없음: {db_path}")
    con = db.connect(db_path)
    try:
        p = con.execute("SELECT purpose FROM project WHERE project_id = ?", (project_id,)).fetchone()
        if p is None:
            raise MapError(f"DB에 프로젝트 {project_id}가 없음")
        cells = sorted(({"id": code, "name": name} for code, name in
                        con.execute("SELECT cell_code, name FROM common_cell")), key=lambda c: _cell_order(c["id"]))
        runs = con.execute("SELECT run_id, cell_code, run_by FROM research_run WHERE project_id = ? "
                           "ORDER BY started_at, run_id", (project_id,)).fetchall()
        records = []
        for run, cell, run_by in sorted(runs, key=lambda r: _cell_order(r[1])):     # 칸 차례, 칸 안은 시작 순
            events = db.events_of(con, run)
            c = db.count_run(con, run)
            records.append({"file": None, "path": None, "run": run, "by": None, "run_by": run_by,
                            "writers": sorted({ev["by"] for ev in events if ev.get("by")}),
                            "cell": cell, "count": c, "page": view.render(events, c)})
    except sqlite3.DatabaseError as e:
        raise MapError(f"DB를 읽지 못함: {db_path} ({e})") from e
    finally:
        con.close()
    m = {"title": p[0], "note": f"DB {os.path.basename(db_path)}의 프로젝트 {project_id}. 칸과 조사의 묶음은 DB에 든 그대로",
         "cells": cells, "from_db": True}
    return m, records


def _who(r):
    """카드 머리의 누구. 파일이면 범위안 적은 이와 파일, DB면 맡긴 이와 기록을 남긴 이(DB에 있는 대로)."""
    head = f'조사 이름 {lab(r["run"] or "(이름 없음)")}'
    if "writers" in r:
        writers = ", ".join(lab(w) for w in r["writers"]) or "(기록 없음)"
        return f'{head} · 맡긴 이 {lab(r["run_by"] or "(기록 없음)")} · 기록을 남긴 이 {writers}'
    return f'{head} · 범위안 적은 이 {lab(r["by"] or "(기록 없음)")} · 파일 {lab(r["file"])}'


def _fog(rate):
    """안개 짙기: 본 비율에서만 정함(1 - 본 비율). 비율이 없으면(분모 0) 가득."""
    return 1.0 if rate is None else round(1 - rate, 3)


def _card(i, r):
    c = r["count"]
    f, s = c["flow"], c["three"]["seen"]
    p = ["records", i]
    w = s["with_known_unseen"]
    known = "".join(f'<li>{lab(k)}에만 있음 {num(p + ["three", "seen", "known_unseen", k], v)}</li>'
                    for k, v in s["known_unseen"].items())
    stops = " / ".join(lab(x) for x in c["stops"]) if c["stops"] else "멈춤 기록 없음"
    return (
        f'<div class="rec" data-run="{i}">'
        f'<div class="fog" style="opacity:{_fog(s["rate"])}" data-fog="{_e(json.dumps(p + ["three", "seen", "rate"]))}"></div>'
        f'<div class="in"><div class="who">{_who(r)}</div>'
        f'<div class="big">{num(p + ["three", "seen", "rate"], s["rate"], "pct")}</div>'
        f'<p>읽음 {num(p + ["three", "seen", "read"], s["read"])} / 범위 안 후보 {num(p + ["three", "seen", "in_scope"], s["in_scope"])}</p>'
        f'<p class="note">분모: {lab(s["in_scope_means"])}</p>'
        f'<p>모아 온 후보 {num(p + ["flow", "candidates"], f["candidates"])}'
        f' · 되살림 {num(p + ["flow", "rescued"], f["rescued"])}'
        f' (그중 다른 목록에서 새로 들어옴 {num(p + ["flow", "rescued_new"], f["rescued_new"])}, 모아 온 후보 수에는 들지 않음)'
        f' · 읽음 {num(p + ["flow", "read"], f["read"])} · 쓸모 {num(p + ["flow", "useful"], f["useful"])}</p>'
        f'<p>알지만 안 본 것 {num(p + ["three", "seen", "with_known_unseen", "known_unseen"], w["known_unseen"])}'
        f' (다른 목록과 맞춰 봤을 때 우리 후보에 없고 되살리지도 않은 줄)</p>'
        + (f'<ul class="why">{known}</ul>' if known else "")
        + f'<p class="note">멈춘 이유: {stops}</p>'
        f'<button type="button" data-open="{i}">이 조사 화면 보기</button></div></div>')


def _cell(cell, recs, missing=()):
    head = f'<h3>{lab(cell["id"])} {lab(cell.get("name", ""))}</h3>'
    if missing:
        head += ('<p class="note warn">runs에 적었으나 들어온 기록이 없는 조사 이름: '
                 + ", ".join(lab(r) for r in missing) + "</p>")
    if not recs:
        return (f'<div class="cell none">{head}<div class="rec"><div class="fog" style="opacity:1.0"></div>'
                '<div class="in"><p class="none-t">조사 안 함</p><p class="note">이 칸에 들어온 기록 없음</p></div></div></div>')
    many = '<p class="note">기록이 둘 이상: 기록마다 따로 셈(합친 비율 없음)</p>' if len(recs) > 1 else ""
    return f'<div class="cell">{head}{many}{"".join(_card(i, r) for i, r in recs)}</div>'


def _where(r):
    """고른 것 절에서 그 기록이 어디 것인지(칸·조사 이름)."""
    cell = f"칸 {lab(r['cell'])}" if r["cell"] else "칸 대응 없음"
    return f'{cell} · 조사 이름 {lab(r["run"] or "(이름 없음)")}'


def _picks(records):
    """고른 것 한 벌: 자리마다 그 자리에 고른 것이 있는 기록을 차례대로. 수와 항목은 모두 그 기록의 count 결과에서."""
    used = {k for r in records for k in r["count"]["pick_slots"]["by_slot"]}      # 자리가 넷, 열둘, 열넷, 열여덟이던 때의 기록이 섞일 수 있음
    names = {k: name for k, name in ALL_SLOTS.items() if k in used} if used - set(OLD_SLOTS) else OLD_SLOTS
    slots = [(k, name, ["by_slot", k]) for k, name in names.items()] + [(None, "자리 안 적음", ["no_slot"])]
    out = []
    for key, name, sub in slots:
        out.append(f"<h3>{name}</h3>")
        rows = []
        for i, r in enumerate(records):
            ps, why = r["count"]["pick_slots"], {x["item"]: x for x in r["count"]["picks"]["items"]}
            mine = [x for x in ps["by_item"] if x["slot"] == key]
            if not mine:
                continue
            items = "".join(
                f'<li><span class="pick-item">{lab(why[x["item"]]["name"] or x["item"])}</span>: '
                f'{lab(why[x["item"]]["reason"] or "(이유 없음)")} · 고른 이 {lab(x["by"] or "(기록 없음)")}</li>'
                for x in mine)
            rows.append(f'<div class="picks" data-slot="{_e(key or "")}" data-run="{i}"><p>{_where(r)}: '
                        f'{num(["records", i, "pick_slots"] + sub, _at(ps, sub))}개</p><ul class="why">{items}</ul></div>')
        out.append("".join(rows) or '<p class="note">이 자리에 고른 것 없음</p>')
    out.append("<h3>뺀 것</h3>")
    gone = [f'<p class="unpicked" data-run="{i}">{_where(r)}: '
            f'{num(["records", i, "pick_slots", "unpicked"], r["count"]["pick_slots"]["unpicked"])}개</p>'
            for i, r in enumerate(records) if r["count"]["pick_slots"]["unpicked"]]
    out.append("".join(gone) or '<p class="note">뺀 것 없음</p>')
    return "".join(out)


def _at(d, path):
    for k in path:
        d = d[k]
    return d


CSS = view.CSS + """
.map{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px}
.cell{background:#fff;border-radius:8px;padding:8px 12px;box-shadow:0 1px 2px #0001}
.cell h3{margin:4px 0 8px}
.rec{position:relative;border:1px solid #ddd;border-radius:8px;margin:8px 0;overflow:hidden}
.rec .fog{position:absolute;inset:0;background:#c8ccd2;pointer-events:none}
.rec .in{position:relative;padding:8px 12px} .rec p{margin:3px 0;font-size:.9rem}
.who{font-size:.82rem;color:#444} .none-t{font-size:1.2rem;color:#555}
.rec.on{outline:3px solid #2456a6} .warn{color:#a33}
.picks{border-left:3px solid #3f8f5f;padding-left:8px;margin:6px 0} .picks p,.unpicked{margin:3px 0}
button{margin-top:6px;padding:4px 10px;border:1px solid #2456a6;background:#fff;color:#2456a6;border-radius:5px;cursor:pointer}
#frame{width:100%;height:85vh;border:1px solid #ccc;border-radius:8px;background:#fff}
"""

JS = r"""
const P = JSON.parse(document.getElementById('pages').textContent);
const frame = document.getElementById('frame'), title = document.getElementById('runtitle');
function open(i) {
  const r = P[i]; if (!r) return;
  title.textContent = (r.cell ? '칸 ' + r.cell + ' · ' : '칸 대응 없음 · ') + '조사 이름 ' + (r.run || '(이름 없음)') + (r.file ? ' · 파일 ' + r.file : '');
  frame.srcdoc = r.page; frame.hidden = false;
  document.querySelectorAll('.rec.on').forEach(e => e.classList.remove('on'));
  document.querySelectorAll('.rec[data-run="' + i + '"]').forEach(e => e.classList.add('on'));
  title.scrollIntoView({block: 'start'});
}
document.addEventListener('click', e => { const b = e.target.closest('button[data-open]'); if (b) open(Number(b.dataset.open)); });
"""


def render(m, records):
    by_cell = {}
    for i, r in enumerate(records):
        by_cell.setdefault(r["cell"], []).append((i, r))
    missing = missing_runs(m, records)
    cells = "".join(_cell(c, by_cell.get(c["id"], []), missing.get(c["id"], ())) for c in m["cells"])
    loose = by_cell.get(None, [])
    rest = ("<section><h2>칸에 넣지 못한 기록</h2><p class=\"note\">칸 대응 파일의 runs에 이 조사 이름이 없음</p>"
            f'<div class="map"><div class="cell">{"".join(_card(i, r) for i, r in loose)}</div></div></section>') if loose else ""
    pages = [{"file": r["file"], "run": r["run"], "cell": r["cell"], "page": r["page"]} for r in records]
    data = json.dumps(pages, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    title = m.get("title") or "프로젝트 전체 지도"
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>안개지도 프로젝트 전체 화면(시안)</title><style>{CSS}</style></head>
<body><main>
<h1>{lab(title)}</h1>
{f'<p class="note">{lab(m["note"])}</p>' if m.get("note") else ""}
<p class="note">숫자는 모두 {"DB에서 꺼낸 " if m.get("from_db") else ""}기록마다 따로 센 값(fogmap.count). 칸 안에서도 기록끼리 더하지 않음. 덜 본 기록일수록 안개가 짙음(본 비율에서만 정함).</p>
<section><h2>칸마다 얼마나 봤나</h2><div class="map">{cells}</div></section>
{rest}
<section><h2>고른 것 한 벌</h2><p class="note">프로젝트 전체에서 지금 고른 것(항목마다 마지막 결정이 고름인 것)을 자리별로 모음. 수는 조사마다 따로 센 값(fogmap.count), 조사끼리 더하지 않음. 고른 뒤 뺀 것은 맨 아래 따로.</p>
{_picks(records)}</section>
<section><h2>고른 조사 화면</h2><p class="note" id="runtitle">위에서 "이 조사 화면 보기"를 누르면 그 조사 한 번의 화면(흐름, 세 숫자, 통과율 낮은 출처, 계보)이 여기 보임</p>
<iframe id="frame" title="고른 조사 화면" sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox" hidden></iframe></section>
</main>
<script type="application/json" id="pages">{data}</script>
<script>{JS}</script>
</body></html>
"""


def build(cells_path, paths, out):
    refuse_same_file(out, [cells_path] + record_files(paths))
    m, records = collect(cells_path, paths)
    _write(render(m, records), out)
    return m, records


def build_db(db_path, project_id, out):
    """DB에서 프로젝트 하나를 골라 전체 화면을 만든다(python -m fogmap.db map)."""
    refuse_same_file(out, [db_path])
    m, records = collect_db(db_path, project_id)
    _write(render(m, records), out)
    return m, records


def _write(page, out):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.project", description="조사 기록 여러 개 → 프로젝트 전체 화면 한 장")
    ap.add_argument("cells", help="칸 대응 파일(JSON)")
    ap.add_argument("out", help="만들 HTML(커밋하지 않는 곳, 예 incoming/ 아래)")
    ap.add_argument("paths", nargs="+", help="조사 기록(.jsonl) 또는 그것이 든 폴더")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        m, records = build(a.cells, a.paths, a.out)
    except (RecordError, MapError, SameFileError) as e:
        print(e)
        return 1
    for cid, runs in missing_runs(m, records).items():
        print(f"runs에 적었으나 들어온 기록이 없는 조사 이름: 칸 {cid} " + ", ".join(runs))
    loose = [r["run"] for r in records if r["cell"] is None]
    if loose:
        print("칸 대응이 없는 기록: " + ", ".join(str(x) for x in loose))
    print(f"화면 → {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
