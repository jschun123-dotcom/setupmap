"""과제 하나를 여러 조사 도구가 어떻게 조사했는지 한 장에서 견주는 화면(시안)과 같은 내용의 JSON(이슈 #98).

    python -m fogmap.compare 견줌.json 화면.html [--base 폴더 ...] [--records 폴더] [--json 견줌결과.json]

견줌.json: {"title", "tools": [{"name", "kind", "path", "tool"?, "at"?, "usage"?, "group"?}]}
- group: 과제 여럿을 묶은 표(fogmap.kept)에서 같은 줄에 둘 이름(없으면 name)
- kind가 record면 path는 조사 기록(.jsonl) 또는 그 목록(우리 조사 스킬. 옮기지 않고 그대로 읽음), usage는 사용량 기록(usage.log)
- 그 밖(codex, claude, scholar, deep-research, recursive-research)은 path가 실행 폴더. fogmap.convert로 옮김
- 경로는 --base 폴더들(없으면 지금 폴더)에서 차례로 찾음. 없으면 그 도구는 "실행 기록 없음"으로 보임(아직 안 돈 실행)

보이는 것
- 도구별 남긴 것 표: 검색어·후보·버린 이유·읽은 것·고른 이유가 기록에 있나(없으면 "기록 없음")와 그 수
- 도구마다 조사 순서도(fogmap.flow)와 출처 나무(fogmap.tree) 화면 그대로. 위의 단추로 오감

지킬 것: 숫자는 모두 이 모듈의 JSON 값(화면은 세지 않음), 바깥 자원 없음, 기록에서 온 글은 이스케이프.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter

from . import flow, tree, view
from .check import check_events, file_written_at
from .convert import ANSWER_STAGE, FROM_ANSWER, FROM_OPENED, NO_REASON, ConvertError, is_search, opened_in, queries_in, searches_in
from .convert.__main__ import KINDS, convert
from .convert.verdict import CONFLICT
from .count import count_events
from .record import dump, load
from .view import SameFileError, _e, lab, num, refuse_overwrite

KEPT = {"queries": "검색어", "candidates": "후보", "drop_reasons": "버린 이유", "read": "읽은 것", "pick_reasons": "고른 이유",
        "not_picked": "고르지 않은 이유"}
NUMBERS = {"searches": "검색 수", "opened": "서로 다른 연 주소", "opened_ok": "그중 성공이 기록된 주소", "queries": "서로 다른 검색어", "candidates": "모은 후보", "no_fate": "그중 읽은·고른·버린 기록이 없는 것",
           "dropped": "조사 중에 버린 것", "drop_reasons": "그중 이유가 있는 것", "reason_kinds": "서로 다른 버린 이유", "read": "읽은 항목(성공이 기록됨)",
           "opened_unknown": "성공 여부가 기록에 없는 연 주소",
           "conflicts": "원본 글과 실행 기록이 어긋난 연 주소",
           "picked": "고른 것", "pick_reasons": "그중 이유가 있는 것", "picked_unread": "읽은 기록 없이 고른 것",
           "not_picked": "따져 보고 고르지 않은 것(이유 있음)", "undecided": "모은 후보 중 고름·버림·이유가 하나도 없는 것"}
NONE = "기록 없음"
FATE = ("read", "skip", "pick", "judge")      # 후보가 어떻게 됐는지 남긴 단계(버림은 filter drop)


class CompareError(Exception):
    pass


def left(runs, native, usage=None):
    """도구 하나가 남긴 것의 수. runs: [(사건 목록, count 결과)]. 기록에 없어 셀 수 없는 것은 None."""
    out = Counter()
    queries, opened, opened_ok, reasons, sure, unsure, clash = set(), set(), set(), set(), set(), set(), set()
    for events, c in runs:
        read = {ev["item"] for ev in events if ev["step"] == "read" and ev["result"] == "read"}
        queries |= queries_in(events)
        opened |= {u for u in opened_in(events) if native is False or u.startswith(("http://", "https://"))}
        for ev in events:
            if ev["step"] == "read":
                (unsure if ev["result"] == "open-unknown" else sure).add(ev["source"])
                if ev["result"] == "read" and ev["source"] in opened:
                    opened_ok.add(ev["source"])
                if str(ev.get("note", "")).startswith(CONFLICT):
                    clash.add(ev["source"])
        synth = (FROM_OPENED, FROM_ANSWER)          # 변환 부품이 연 주소·답에서 만든 항목은 도구가 남긴 후보가 아님
        mine = {ev["item"] for ev in events if ev["step"] == "collect" and not is_search(ev) and (native or not set(ev["from"]) <= set(synth))}
        out["candidates"] += len(mine)
        out["no_fate"] += len(mine - {ev["item"] for ev in events if ev["step"] in FATE or (ev["step"] == "filter" and ev["result"] == "drop")})
        last = {(ev["item"], ev["stage"]): ev for ev in events if ev["step"] == "filter"}
        drops = [ev for ev in last.values() if ev["result"] == "drop" and (native or ev["stage"] != ANSWER_STAGE)]
        picked = {p["item"] for p in c["picks"]["items"]}
        passed_over = _passed_over(events, last.values(), native) - picked
        out["not_picked"] += len(passed_over)
        out["undecided"] += len(mine - picked - passed_over - {ev["item"] for ev in drops})
        why = [ev["reason"] for ev in drops if ev.get("reason") and ev["reason"] != NO_REASON]
        out["dropped"] += len(drops)
        out["drop_reasons"] += len(why)
        reasons |= set(why)
        out["read"] += len(read)
        out["picked"] += c["picks"]["count"]
        out["pick_reasons"] += sum(1 for p in c["picks"]["items"] if p["reason"] and p["reason"] != NO_REASON)
        out["picked_unread"] += sum(1 for p in c["picks"]["items"] if p["item"] not in read)
    n = {k: out[k] for k in NUMBERS}
    n.update(queries=len(queries), reason_kinds=len(reasons), opened=len(opened), opened_ok=len(opened_ok), opened_unknown=len(unsure - sure), conflicts=len(clash),
             searches=None if native else sum(searches_in(ev) for ev, _ in runs))
    if usage:
        n.update(usage)
    return {"numbers": n, "kept": {k: bool(n[k]) for k in KEPT}}


def _passed_over(events, filters, native):
    """따져 본 뒤 고르지 않았고 그 까닭이 글로 있는 항목: 답에서 후보로만 둔 것(옮긴 기록), 읽고 쓸모없다고 판정했거나
    골랐다가 뺀 것(우리 기록). 안 읽기로 한 것(skip)은 읽지 않은 까닭이라 여기 들지 않음."""
    if not native:
        return {ev["item"] for ev in filters if ev["result"] == "drop" and ev["stage"] == ANSWER_STAGE}
    last = {(ev["step"], ev["item"]): ev for ev in events if ev["step"] in ("judge", "pick")}
    return {i for (_, i), ev in last.items() if ev.get("reason") and (ev.get("useful") is False or ev["result"] == "unpicked")}


def read_usage(path):
    """우리 조사 스킬의 사용량 기록(usage.log: 시각 탭 종류 탭 결과 탭 글)에서 검색 수와 서로 다른 연 주소 수."""
    searches, opened = 0, set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            cols = line.rstrip("\n").split("\t")
            if len(cols) >= 4 and re.match(r"search", cols[1]):
                searches += 1
            elif len(cols) >= 4 and re.match(r"open", cols[1]):
                opened.add(cols[3])
    return {"searches": searches, "opened": len(opened)}


def find(path, bases):
    return next((p for p in (os.path.join(b, path) for b in bases) if os.path.exists(p)), None)


def inputs_of(spec, bases):
    """견줌 파일이 가리키는 입력 가운데 실제로 있는 것."""
    paths = [p for t in spec["tools"] for p in (t["path"] if isinstance(t["path"], list) else [t["path"]]) + [t.get("usage")] if p]
    return [f for f in (find(p, bases) for p in paths) if f]


def load_tool(t, bases):
    """견줌.json의 도구 하나 → (화면 재료, 사건 목록들). 실행 기록이 없으면 missing."""
    for k in ("name", "kind", "path"):
        if not t.get(k):
            raise CompareError(f"견줌 파일의 도구에 '{k}'가 없음: {t}")
    if t["kind"] != "record" and t["kind"] not in KINDS:
        raise CompareError(f"모르는 종류 {t['kind']!r}({t['name']}). 쓸 수 있는 것: record, {', '.join(KINDS)}")
    native = t["kind"] == "record"
    paths = t["path"] if isinstance(t["path"], list) else [t["path"]]
    found = [find(p, bases) for p in paths]
    node = {"name": t["name"], "group": t.get("group") or t["name"], "kind": t["kind"], "native": native, "missing": [p for p, f in zip(paths, found) if f is None]}
    if node["missing"]:
        return node, []
    if native:
        loaded = [(load(f), file_written_at(f)) for f in found]
        broken = [f for f, (rows, _) in zip(found, loaded) if any(ev is None for _, ev, _ in rows)]
        if broken:
            raise CompareError(f"읽을 수 없는 줄이 있는 기록: {broken[0]}")
    else:
        loaded = [([(n, ev, None) for n, ev in enumerate(convert(t["kind"], f, t.get("run"), t.get("tool"), t.get("at")), 1)], None)
                  for f in found]
    runs, problems, relaxed = [], Counter(), []
    for rows, written in loaded:
        problems.update(p.code for p in check_events(rows, written, relaxed))
        runs.append(([ev for _, ev, _ in rows], count_events(rows, require_clean=False)))
    usage = find(t["usage"], bases) if t.get("usage") else None
    node.update(left(runs, native, read_usage(usage) if usage else None), problems=dict(problems),
                relaxed=dict(Counter(p.code for p in relaxed)),
                not_reproduced=[ev["plan"]["not_reproduced"] for events, _ in runs for ev in events
                                if ev["step"] == "scope" and ev["plan"].get("not_reproduced")])
    names = [events[0]["run"] for events, _ in runs]
    if len(set(names)) < len(names):
        raise CompareError(f"{t['name']}: 조사 이름이 겹치는 기록이 있음")
    parts = [{"run": n, "cell": n, "events": ev, "count": c} for n, (ev, c) in zip(names, runs)]
    cells = [{"id": n, "name": ""} for n in names]
    node["flow"] = flow.flow(t["name"], None, cells, parts, "기록 파일")
    node["tree"] = tree.tree(t["name"], None, cells, parts, "기록 파일")
    return node, [ev for ev, _ in runs]


def compare(spec, bases=(".",)):
    """(견줌 결과, 옮긴 기록들의 사건 목록)."""
    tools, records = [], []
    if not spec.get("tools"):
        raise CompareError("견줌 파일에 tools가 없음")
    for t in spec["tools"]:
        node, events = load_tool(t, bases)
        if node["name"] in [x["name"] for x in tools]:
            raise CompareError(f"도구 이름이 겹침: {node['name']}")
        tools.append(node)
        if not node["native"]:
            records += events
    return {"title": spec.get("title") or "도구별 나란히 보기", "kept": KEPT, "numbers": NUMBERS, "tools": tools}, records


# ---- HTML ----

def _codes(title, codes, path):
    return "".join(f'<div class="cd">{title} {lab(k)} {num(path + [k], v)}</div>' for k, v in codes.items())


def _table(r):
    head = "".join(f"<th>{lab(t['name'])}</th>" for t in r["tools"])

    def row(name, cell, cls=""):
        return f'<tr class="{cls}"><th>{_e(name)}</th>' + "".join(
            "<td class=\"none\">실행 기록 없음</td>" if t["missing"] else cell(i, t) for i, t in enumerate(r["tools"])) + "</tr>"

    def kept(k):
        def cell(i, t):
            word = "있음" if t["kept"][k] else "연 시도만 있음" if k == "read" and t["numbers"]["opened_unknown"] else NONE
            return f'<td class="{"yes" if t["kept"][k] else "no"}" data-kept="{k}">{word}</td>'
        return cell

    def number(k):
        return lambda i, t: (f'<td>{num(["tools", i, "numbers", k], t["numbers"][k])}</td>' if t["numbers"][k] is not None
                             else f'<td class="no">{NONE}</td>')

    def check(i, t):
        ok = "" if t["problems"] else "<div>문제 없음</div>"
        return f'<td>{ok}{_codes("문제", t["problems"], ["tools", i, "problems"])}{_codes("봐줌", t["relaxed"], ["tools", i, "relaxed"])}</td>'

    rows = [row(v, kept(k), "kept") for k, v in KEPT.items()] + [row(v, number(k)) for k, v in NUMBERS.items()]
    rows.append(row("기록 검사", check))
    rows.append(row("기록에 남지 않은 것", lambda i, t: f'<td>{"<br>".join(lab(x) for x in t["not_reproduced"]) or "-"}</td>'))
    return f'<div class="wide"><table class="cmp"><thead><tr><th></th>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def render(r):
    shown = [(i, t) for i, t in enumerate(r["tools"]) if not t["missing"]]
    frames = {str(i): {"flow": flow.render(t["flow"]), "tree": tree.render(t["tree"])} for i, t in shown}
    data = json.dumps(frames, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    tabs = "".join(f'<button type="button" data-tool="{i}">{lab(t["name"])}</button>' for i, t in shown)
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>안개지도 도구별 나란히 보기(시안)</title><style>{CSS}</style></head>
<body><main>
<h1>{lab(r["title"])}</h1>
<p class="note">같은 과제를 도구마다 어떻게 조사했나. 다른 도구의 실행 기록을 조사 기록 형식으로 옮겨 같은 화면으로 봄. 기록에 없는 단계는 만들지 않음.</p>
<h2>도구별 남긴 것</h2>
{_table(r)}
<p class="note">"조사 중에 버린 것"은 모으고 거르다가 이유를 적고 뺀 것, "따져 보고 고르지 않은 것"은 답에서 후보로만 두었거나 읽고 쓸모없다고 판정한 것. "모은 후보"는 검색에서 나와 기록에 남은 것만(연 주소와 답에서 되짚은 것은 뺌). "이름이 검색: 으로 시작하는 항목"은 검색 한 번을 적은 줄이고 후보가 아님. "봐줌"은 다른 도구의 기록이라 문제로 세지 않은 규칙(E_PICK_UNREAD: 읽은 기록이 없는 것을 답에 실음).</p>
<h2>순서도와 출처 나무</h2>
<div class="bar2"><div role="group" aria-label="도구">{tabs}</div>
<div role="group" aria-label="화면"><button type="button" data-view="flow">조사 순서도</button><button type="button" data-view="tree">출처 나무</button></div></div>
<iframe id="frame" title="고른 도구의 화면"></iframe>
</main>
<script type="application/json" id="frames">{data}</script>
<script>{JS}</script>
</body></html>
"""


CSS = view.CSS + """
main{max-width:1500px}
.wide{overflow-x:auto;background:#fff;border-radius:8px;padding:8px 12px;box-shadow:0 1px 2px #0001}
table.cmp th,table.cmp td{vertical-align:top;width:auto;min-width:110px} table.cmp td:last-child{width:auto}
table.cmp tbody th{font-weight:400;color:#555;white-space:nowrap} tr.kept td{font-weight:700}
td.yes{color:#1f6b3d} td.no,td.none{color:#a33;font-weight:400} .cd{font-size:.8rem}
.bar2{position:sticky;top:0;background:#f6f5f2;padding:8px 0;z-index:1}
.bar2 button{margin:0 6px 6px 0;padding:5px 12px;border:1px solid #2456a6;background:#fff;color:#2456a6;border-radius:5px;cursor:pointer;font:inherit}
.bar2 button.on{background:#2456a6;color:#fff}
iframe{width:100%;height:80vh;border:1px solid #ccc;border-radius:8px;background:#fff}
"""

JS = r"""
const F = JSON.parse(document.getElementById('frames').textContent), frame = document.getElementById('frame');
let tool = Object.keys(F)[0], view = 'flow';
function show() {
  document.querySelectorAll('button[data-tool]').forEach(b => b.classList.toggle('on', b.dataset.tool === tool));
  document.querySelectorAll('button[data-view]').forEach(b => b.classList.toggle('on', b.dataset.view === view));
  if (tool !== undefined) frame.srcdoc = F[tool][view];
}
document.addEventListener('click', e => {
  const b = e.target.closest('.bar2 button');
  if (!b) return;
  if (b.dataset.tool) tool = b.dataset.tool; else view = b.dataset.view;
  show();
});
show();
"""


def build(spec_path, out, bases=(".",), records=None, json_out=None):
    try:
        with open(spec_path, encoding="utf-8") as f:
            spec = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise CompareError(f"견줌 파일을 읽지 못함: {spec_path} ({e})") from e
    r, converted = compare(spec, bases)
    # 쓰기 전에 만들 파일을 모두 정하고 입력(견줌 파일, 실행 폴더·기록, 사용량 기록)과, 그리고 서로 부딪히는지 봄
    files = [(events, os.path.join(records, re.sub(r"[^\w.-]", "_", events[0]["run"]) + ".jsonl")) for events in converted] if records else []
    refuse_overwrite([out] + ([json_out] if json_out else []) + [p for _, p in files], [spec_path] + inputs_of(spec, bases))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(r))
    if json_out:
        os.makedirs(os.path.dirname(os.path.abspath(json_out)), exist_ok=True)
        with open(json_out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
    if records:
        os.makedirs(records, exist_ok=True)
        for events, path in files:
            dump(events, path)
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.compare", description="과제 하나의 도구별 조사 과정 나란히 보기")
    ap.add_argument("spec", help="견줌 파일(JSON, 예 eval/compare/iss.json)")
    ap.add_argument("out", help="만들 HTML(커밋하지 않는 곳, 예 incoming/ 아래)")
    ap.add_argument("--base", action="append", help="경로를 찾을 폴더(여러 번, 먼저 준 곳부터)")
    ap.add_argument("--records", help="옮긴 기록(.jsonl)도 이 폴더에 씀")
    ap.add_argument("--json", dest="json_out", help="같은 내용을 JSON 하나로도 내보냄")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        r = build(a.spec, a.out, a.base or ["."], a.records, a.json_out)
    except (CompareError, ConvertError, SameFileError) as e:
        print(e, file=sys.stderr)
        return 1
    for t in r["tools"]:
        n = t.get("numbers")
        print(f"{t['name']}: " + (f"실행 기록 없음({', '.join(t['missing'])})" if t["missing"] else
                                  f"검색 {NONE if n['searches'] is None else n['searches']}, 연 주소 {n['opened']}, 고름 {n['picked']}, "
                                  f"검사 문제 {sum(t['problems'].values())}"))
    print(f"화면 → {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
