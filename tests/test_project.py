"""프로젝트 전체 화면 계약(이슈 #46).

- 화면의 숫자는 모두 기록마다 python -m fogmap count --json 의 값(기록끼리 더하거나 다시 세지 않음)
- 기록이 없는 칸("조사 안 함"), 기록 하나인 칸, 둘 이상인 칸(기록마다 따로)이 모두 그려짐
- 안개 짙기는 본 비율에서만(1 - 본 비율, 비율 없음이면 가득)
- 기록을 고르면 띄우는 조사 한 번 화면은 fogmap.view 화면 그대로
- 인터넷 없이 열림, 화면 쪽에서 적은 숫자 없음
예시 묶음은 examples/project(지어낸 기록). 달멍 칸별 기록 대조는 FOGMAP_DALMEONG_DIR이 있을 때만 돈다.
"""

import json
import os
import re
from pathlib import Path

import pytest

from fogmap.__main__ import main as fogmap_main
from fogmap.check import check_file
from fogmap.count import RecordError
from fogmap.project import MapError, build
from fogmap.project import main as project_main
from fogmap.view import render as view_render
from fogmap.record import load
from test_view import assert_numbers_match, parse, resolve, shown

EX = Path(__file__).resolve().parent.parent / "examples" / "project"
CELLS = EX / "cells.json"


def count_json(path, capsys):
    """python -m fogmap count --json 의 출력(화면 코드와 따로 부름)."""
    capsys.readouterr()
    assert fogmap_main(["count", "--json", str(path)]) == 0
    return json.loads(capsys.readouterr().out)


def make(tmp_path, capsys, cells=CELLS, paths=(EX,)):
    out = tmp_path / "p.html"
    assert project_main([str(cells), str(out)] + [str(p) for p in paths]) == 0
    _, records = build(str(cells), [str(p) for p in paths], str(tmp_path / "again.html"))
    page = out.read_text(encoding="utf-8")
    counts = {"records": {i: count_json(r["path"], capsys) for i, r in enumerate(records)}}  # 차례 → count 값
    return page, records, counts


def cards(page):
    """기록 카드마다 (차례, 안개 짙기, 안개 경로)."""
    return [(int(i), float(op), json.loads(path.replace("&quot;", '"')))
            for i, op, path in re.findall(r'<div class="rec" data-run="(\d+)"><div class="fog" style="opacity:([0-9.]+)" data-fog="([^"]+)"', page)]


def cell_html(page, cid):
    """칸 하나의 HTML(다음 칸 앞까지)."""
    parts = re.split(r'(?=<div class="cell)', page.split("</section>")[0])   # 지도 절 안에서만
    return next(p for p in parts if f'<span class="l" data-label>{cid}</span>' in p)


def test_numbers_come_from_count_command(tmp_path, capsys):
    page, records, counts = make(tmp_path, capsys)
    p = assert_numbers_match(page, counts)
    for path, _, _ in p.nums:
        assert path[0] == "records" and isinstance(path[1], int), path      # 기록 하나의 count 값만, 합친 값 없음
    need = {("flow", "candidates"), ("flow", "rescued"), ("flow", "read"), ("flow", "useful"),
            ("three", "seen", "rate"), ("three", "seen", "in_scope"), ("three", "seen", "with_known_unseen", "known_unseen")}
    for i in range(len(records)):
        got = {tuple(x[0][2:]) for x in p.nums if x[0][1] == i}
        assert need <= got, (i, need - got)


def test_no_handwritten_numbers_and_offline(tmp_path, capsys):
    page, _, _ = make(tmp_path, capsys)
    p = parse(page)
    text = "".join(p.free_text)
    assert not re.search(r"[0-9]", text), re.findall(r".{0,20}[0-9].{0,20}", text)
    assert p.refs == [], p.refs
    assert "@import" not in page and "url(" not in page


def test_empty_one_and_many_record_cells(tmp_path, capsys):
    page, records, counts = make(tmp_path, capsys)
    by_cell = {}
    for i, r in enumerate(records):
        by_cell.setdefault(r["cell"], []).append(i)
    assert {k: len(v) for k, v in by_cell.items()} == {"C1": 1, "C2": 2}
    # 기록 없는 칸 여덟 개는 조사 안 함, 안개 가득
    for cid in [f"C{n}" for n in range(3, 11)]:
        h = cell_html(page, cid)
        assert "조사 안 함" in h and 'opacity:1.0' in h and "data-num" not in h
    # 둘인 칸: 기록마다 run 이름·적은 이가 따로, 비율도 따로(예시: 3/4와 1/4)
    h = cell_html(page, "C2")
    assert "example-C2-a" in h and "example-C2-b" in h and "human:tester" in h and "human:other" in h
    assert "합친 비율 없음" in h
    rates = [counts["records"][i]["three"]["seen"]["rate"] for i in by_cell["C2"]]
    assert sorted(rates) == [0.25, 0.75]
    for i in by_cell["C2"]:
        assert f'data-num="[&quot;records&quot;, {i}, &quot;three&quot;, &quot;seen&quot;, &quot;rate&quot;]"' in h
    assert "조사 안 함" not in cell_html(page, "C1")


def test_fog_follows_seen_rate_only(tmp_path, capsys):
    page, records, counts = make(tmp_path, capsys)
    got = cards(page)
    assert len(got) == len(records)
    for i, op, path in got:
        rate = resolve(counts, path)
        assert path == ["records", i, "three", "seen", "rate"]
        assert op == (1.0 if rate is None else round(1 - rate, 3))
    ops = {records[i]["run"]: op for i, op, _ in got}
    assert ops["example-C2-a"] < ops["example-C2-b"]                     # 덜 본 기록이 더 흐림


def test_picked_screen_is_the_single_run_view(tmp_path, capsys):
    page, records, counts = make(tmp_path, capsys)
    data = json.loads(re.search(r'<script type="application/json" id="pages">(.*?)</script>', page, re.S).group(1))
    assert [d["run"] for d in data] == [r["run"] for r in records]
    for d, r, c in zip(data, records, counts["records"].values()):
        events = [ev for _, ev, _ in load(r["path"]) if ev is not None]
        assert d["page"] == view_render(events, r["count"])             # 있던 조사 한 번 화면 그대로
        assert_numbers_match(d["page"], c)                                # 그 숫자도 count --json 값


def test_record_without_cell_is_listed_apart(tmp_path, capsys):
    cells = json.loads(CELLS.read_text(encoding="utf-8"))
    cells["cells"][1]["runs"] = ["example-C2-a"]                         # C2-b를 대응에서 뺌
    f = tmp_path / "cells.json"
    f.write_text(json.dumps(cells, ensure_ascii=False), encoding="utf-8")
    page, records, counts = make(tmp_path, capsys, cells=f)
    assert [r["run"] for r in records if r["cell"] is None] == ["example-C2-b"]
    rest = page.split("칸에 넣지 못한 기록")[1]
    assert "example-C2-b" in rest
    assert_numbers_match(page, counts)


def test_bad_inputs_are_refused(tmp_path, capsys):
    cells = json.loads(CELLS.read_text(encoding="utf-8"))
    cells["cells"][2]["runs"] = ["example-C1"]                           # 같은 조사가 두 칸에
    f = tmp_path / "cells.json"
    f.write_text(json.dumps(cells, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(MapError):
        build(str(f), [str(EX)], str(tmp_path / "x.html"))
    with pytest.raises(MapError):
        build(str(CELLS), [str(tmp_path / "없음.jsonl")], str(tmp_path / "x.html"))
    dirty = tmp_path / "d.jsonl"
    rows = [json.loads(x) for x in (EX / "C1.jsonl").read_text(encoding="utf-8").splitlines()]
    rows[1]["by"] = ""
    dirty.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n", encoding="utf-8")
    with pytest.raises(RecordError):
        build(str(CELLS), [str(dirty)], str(tmp_path / "x.html"))
    assert project_main([str(CELLS), str(tmp_path / "x.html"), str(dirty)]) == 1


NODE_STUB = r"""
const fs = require('fs');
const page = fs.readFileSync(process.argv[1], 'utf8');
const data = page.split('<script type="application/json" id="pages">')[1].split('</script>')[0];
const js = page.split('<script>')[1].split('</script>')[0];
const els = {pages: {textContent: data}, frame: {hidden: true, srcdoc: ''}, runtitle: {textContent: '', scrollIntoView() {}}};
let click;
const doc = {getElementById: id => els[id], querySelectorAll: () => [], addEventListener: (_, f) => { click = f; }};
new Function('document', js)(doc);
click({target: {closest: () => ({dataset: {open: process.argv[2]}})}});
process.stdout.write(JSON.stringify({srcdoc: els.frame.srcdoc, hidden: els.frame.hidden, title: els.runtitle.textContent}));
"""


def test_button_opens_that_run(tmp_path, capsys):
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("node가 없어 화면 고르기를 돌려 보지 못함")
    page, records, _ = make(tmp_path, capsys)
    f = tmp_path / "page.html"
    f.write_text(page, encoding="utf-8")
    i = next(k for k, r in enumerate(records) if r["run"] == "example-C2-b")
    out = subprocess.run([node, "-e", NODE_STUB, str(f), str(i)], capture_output=True, text=True, encoding="utf-8", check=True)
    got = json.loads(out.stdout)
    assert got["hidden"] is False and "example-C2-b" in got["title"] and "칸 C2" in got["title"]
    events = [ev for _, ev, _ in load(records[i]["path"]) if ev is not None]
    assert got["srcdoc"] == view_render(events, records[i]["count"])


DAL = os.environ.get("FOGMAP_DALMEONG_DIR")


# 바꾼 범위안 뒤 확인 없이 모은 옛 기록(이슈 #65 규칙이 생기기 전). 기록은 고치지 않고 이 오류 하나만 기대값으로 둠
DAL_OLD = {"C1": ["E_SCOPE_CHANGE_UNCONFIRMED"], "C2": ["E_SCOPE_CHANGE_UNCONFIRMED"]}


def _dal_files():
    files = [Path(DAL) / f"C{n}.jsonl" for n in range(1, 11)]
    missing = [f.name for f in files if not f.is_file()]
    assert not missing, f"FOGMAP_DALMEONG_DIR={DAL}에 달멍 기록이 빠짐: {missing}"     # 직접 준 폴더는 열 개 다 있어야 함
    return files


@pytest.mark.skipif(not DAL, reason="FOGMAP_DALMEONG_DIR(달멍 칸별 기록 폴더)가 없음")
def test_dalmeong_check_codes():
    """C1·C2는 E_SCOPE_CHANGE_UNCONFIRMED 하나만, 나머지는 문제 없음(다른 문제가 나오면 실패, 이슈 #65 총괄 판단)."""
    got = {f.stem: [p.code for p in check_file(str(f))] for f in _dal_files()}
    assert got == {f"C{n}": DAL_OLD.get(f"C{n}", []) for n in range(1, 11)}


@pytest.mark.skipif(not DAL, reason="FOGMAP_DALMEONG_DIR(달멍 칸별 기록 폴더)가 없음")
def test_dalmeong_ten_cells_match_count(tmp_path, capsys):
    """검사를 통과하는 칸(C1·C2 빼고 여덟)의 화면 숫자가 count와 같음. C1·C2는 들이지 않아 '조사 안 함'."""
    cells = json.loads(CELLS.read_text(encoding="utf-8"))
    for c in cells["cells"]:
        c["runs"] = [] if c["id"] in DAL_OLD else ["dalmeong-" + c["id"]]
    f = tmp_path / "cells.json"
    f.write_text(json.dumps(cells, ensure_ascii=False), encoding="utf-8")
    files = [p for p in _dal_files() if p.stem not in DAL_OLD]
    page, records, counts = make(tmp_path, capsys, cells=f, paths=files)
    assert [r["cell"] for r in records] == [f"C{n}" for n in range(3, 11)]
    assert_numbers_match(page, counts)
    s = counts["records"][0]["three"]["seen"]
    assert (s["read"], s["in_scope"], shown(s["rate"], "pct")) == (11, 22, "50.0%")      # 요약.md C3 줄
    assert [cid for cid in (f"C{n}" for n in range(1, 11)) if "조사 안 함" in cell_html(page, cid)] == ["C1", "C2"]


def _cells_file(tmp_path, change):
    cells = json.loads(CELLS.read_text(encoding="utf-8"))
    change(cells)
    f = tmp_path / "cells.json"
    f.write_text(json.dumps(cells, ensure_ascii=False), encoding="utf-8")
    return f


def test_duplicate_cell_id_is_refused(tmp_path, capsys):
    """검토 1/2 지적 2: 두 칸에 같은 id면 칸마다 두 칸의 기록이 다 보이던 것. 거부하고 명령은 1로 끝남."""
    def dup(cells):
        cells["cells"][2]["id"] = "C1"
    f = _cells_file(tmp_path, dup)
    with pytest.raises(MapError, match="두 번"):
        build(str(f), [str(EX)], str(tmp_path / "x.html"))
    assert project_main([str(f), str(tmp_path / "x.html"), str(EX)]) == 1


@pytest.mark.parametrize("runs", [1, "example-C1", [{}], [""], ["  "], [1], None, {"a": 1}],
                         ids=["숫자", "글 하나", "객체 목록", "빈 글", "공백 글", "숫자 목록", "null", "객체"])
def test_bad_runs_shape_is_refused(tmp_path, capsys, runs):
    """검토 1/2 지적 3: runs가 조사 이름 글 목록이 아니면 TypeError로 죽지 않고 MapError, 명령은 1."""
    def bad(cells):
        cells["cells"][3]["runs"] = runs
    f = _cells_file(tmp_path, bad)
    with pytest.raises(MapError, match="runs"):
        build(str(f), [str(EX)], str(tmp_path / "x.html"))
    assert project_main([str(f), str(tmp_path / "x.html"), str(EX)]) == 1


def test_listed_but_missing_run_is_reported(tmp_path, capsys):
    """검토 1/2 지적 3: runs에 적었으나 들어오지 않은 조사 이름은 화면의 그 칸과 명령 출력에 알림."""
    def add(cells):
        cells["cells"][0]["runs"].append("없는-조사-a")      # 기록이 있는 칸 C1
        cells["cells"][2]["runs"] = ["없는-조사-b"]          # 기록이 없는 칸 C3
    f = _cells_file(tmp_path, add)
    out = tmp_path / "p.html"
    capsys.readouterr()
    assert project_main([str(f), str(out), str(EX)]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert "runs에 적었으나 들어온 기록이 없는 조사 이름: 칸 C1 없는-조사-a" in printed
    assert "runs에 적었으나 들어온 기록이 없는 조사 이름: 칸 C3 없는-조사-b" in printed
    page = out.read_text(encoding="utf-8")
    note = '들어온 기록이 없는 조사 이름: <span class="l" data-label>{}</span>'
    assert note.format("없는-조사-a") in cell_html(page, "C1") and "example-C1" in cell_html(page, "C1")
    h = cell_html(page, "C3")
    assert note.format("없는-조사-b") in h and "조사 안 함" in h
    assert "없는-조사" not in cell_html(page, "C2")


def test_no_missing_notice_when_all_runs_came_in(tmp_path, capsys):
    page, _, _ = make(tmp_path, capsys)
    assert "들어온 기록이 없는 조사 이름" not in page


SPECIAL = '</script><script>alert(1)</script><!-- & "따옴표" \'홑\' </SCRIPT >'


class Tags:
    """HTML 구조: 태그 이름 차례와 script 안 글."""
    def __init__(self, page):
        from html.parser import HTMLParser
        self.tags, self.scripts = [], []
        outer = self

        class P(HTMLParser):
            def handle_starttag(self, tag, attrs):
                outer.tags.append(tag)
                if tag == "script":
                    outer.scripts.append([dict(attrs), ""])

            def handle_data(self, data):
                if self.lasttag == "script" and outer.scripts:
                    outer.scripts[-1][1] += data
        P().feed(page)


def test_tag_closing_text_stays_inside(tmp_path, capsys):
    """검토 1/2 지적 4: 기록의 글(조사 이름·후보 이름·버림 이유)에 태그 닫는 글자와 특수문자가 있어도
    화면 구조가 그대로이고(script 둘, 끼어든 태그 없음), 고를 때 띄우는 조사 화면은 원문 그대로 되살아남."""
    rows = [json.loads(x) for x in (EX / "C1.jsonl").read_text(encoding="utf-8").splitlines()]
    run = "특수" + SPECIAL
    for ev in rows:
        ev["run"] = run
        if ev["step"] == "collect":
            ev["name"] = SPECIAL
        if ev.get("reason"):
            ev["reason"] = SPECIAL
    rec = tmp_path / "special.jsonl"
    rec.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n", encoding="utf-8")
    def put(cells):
        cells["cells"][0]["runs"] = [run]
        cells["cells"][1]["runs"] = []
    f = _cells_file(tmp_path, put)
    page, records, counts = make(tmp_path, capsys, cells=f, paths=[rec])
    t = Tags(page)
    assert [a.get("id") for a, _ in t.scripts] == ["pages", None]          # script는 자료와 화면 코드 둘뿐
    assert "alert(1)" not in t.scripts[1][1]
    assert t.tags.count("script") == 2 and all("alert(1)" not in body for _, body in t.scripts[1:])
    data = json.loads(t.scripts[0][1])                                        # 자료 script 안 글 = 온전한 JSON
    assert data[0]["run"] == run                                              # 조사 이름 원문 그대로
    events = [ev for _, ev, _ in load(str(rec)) if ev is not None]
    assert data[0]["page"] == view_render(events, records[0]["count"])        # 조사 화면 원문 그대로
    assert SPECIAL.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")[:20] in data[0]["page"]
    assert_numbers_match(page, counts)


@pytest.mark.parametrize("text", ["{", "", "[]", '{"cells": []}', '{"cells": "C1"}', "null"],
                         ids=["깨진 JSON", "빈 파일", "목록", "빈 cells", "cells가 글", "null"])
def test_broken_cells_file_is_refused(tmp_path, capsys, text):
    """검토 1/2 지적 4: 깨진 칸 대응 파일은 MapError, 명령은 1."""
    f = tmp_path / "cells.json"
    f.write_text(text, encoding="utf-8")
    with pytest.raises(MapError):
        build(str(f), [str(EX)], str(tmp_path / "x.html"))
    assert project_main([str(f), str(tmp_path / "x.html"), str(EX)]) == 1


# --- 이슈 #69: 고른 것 한 벌(프로젝트 전체의 지금 고른 것을 자리별로, 뺀 것은 따로)

RECORD = EX.parent / "record.jsonl"     # 고름 넷: 1 data(AI) · 3 method(AI) → 3 뺌(사람) · 5 method(사람)


def picks_part(page):
    return page.split("<h2>고른 것 한 벌</h2>")[1].split("</section>")[0]


def slot_part(page, name):
    """고른 것 절에서 자리 하나(머리말 name부터 다음 머리말 앞까지)."""
    return picks_part(page).split(f"<h3>{name}</h3>")[1].split("<h3>")[0]


def test_picks_by_slot_from_count(tmp_path, capsys):
    f = _cells_file(tmp_path, lambda cells: cells["cells"][4]["runs"].append("example"))     # C5
    page, records, counts = make(tmp_path, capsys, cells=f, paths=(EX, RECORD))
    assert_numbers_match(page, counts)
    i = next(n for n, r in enumerate(records) if r["run"] == "example")
    ps = counts["records"][i]["pick_slots"]
    # 기대값(마지막 결정을 따름): 데이터 1(항목 1), 방법 1(항목 5, 항목 3은 뺌), 도구·평가지표·자리 안 적음 0, 뺀 것 1
    assert (ps["by_slot"], ps["no_slot"], ps["unpicked"]) == ({"data": 1, "method": 1, "tool": 0, "metric": 0}, 0, 1)
    nums = {tuple(path[2:]): text for path, _, text in parse(picks_part(page)).nums}
    assert nums == {("pick_slots", "by_slot", "data"): "1", ("pick_slots", "by_slot", "method"): "1",
                    ("pick_slots", "unpicked"): "1"}
    assert all(path[:2] == ["records", i] for path, _, _ in parse(picks_part(page)).nums)
    data, method = slot_part(page, "데이터"), slot_part(page, "방법·모델")
    assert "목적에 맞는 자료가 바로 받아짐" in data and "ai:model-x(1)" in data and "C5" in data
    assert "판정 B, 사람이 고름" in method and "human:tester" in method
    assert "같은 일에 쓴 사례가 있음" not in picks_part(page)                 # 뺀 항목 3은 지금 고른 것에 없음
    for name in ("도구", "평가지표", "자리 안 적음"):
        assert "이 자리에 고른 것 없음" in slot_part(page, name)


def test_no_picks_says_so(tmp_path, capsys):
    page, _, _ = make(tmp_path, capsys)                                     # 예시 묶음에는 고름이 없음
    part = picks_part(page)
    assert part.count("이 자리에 고른 것 없음") == 5 and "뺀 것 없음" in part and "data-num" not in part
