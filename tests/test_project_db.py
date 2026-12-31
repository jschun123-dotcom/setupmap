"""DB에서 그리는 프로젝트 전체 화면 계약(이슈 #69).

- 예시 묶음(examples/project)을 DB에 넣어 그린 화면의 칸별 숫자 = 같은 기록을 파일로 그린 화면의 숫자
- 화면의 숫자는 모두 DB에서 꺼낸 기록을 fogmap.count로 센 값(fogmap.db.count_run), 조사끼리 더하지 않음
- 칸과 조사의 묶음은 DB의 것(칸 대응 파일 없음). 조사 없는 칸은 "조사 안 함", 둘 이상이면 따로.
  누구는 DB에 있는 대로(맡긴 이 run_by, 기록을 남긴 이 by_who 목록), 고르거나 합치지 않음
- 고른 조사 화면은 DB에서 꺼낸 기록의 fogmap.view 화면. 다른 프로젝트의 조사는 나오지 않음
- 인터넷 없이 열림, 기록 글이 HTML·스크립트를 깨지 않음
달멍 대조는 FOGMAP_DALMEONG_DIR이 있을 때만 돈다.
"""

import json
import os
import re
from pathlib import Path

import pytest

from fogmap import db
from fogmap.count import count_file
from fogmap.project import MapError, build, build_db
from fogmap.record import dump, load
from fogmap.project import main as project_main
from fogmap.view import SameFileError
from fogmap.view import main as view_main
from fogmap.view import render as view_render
from test_project import CELLS, EX, RECORD, cards, cell_html, picks_part, slot_part
from test_view import assert_numbers_match, parse

FILES = {"example-C1": (EX / "C1.jsonl", "C1"), "example-C2-a": (EX / "C2-a.jsonl", "C2"),
         "example-C2-b": (EX / "C2-b.jsonl", "C2")}


def make_db(tmp_path, puts, name="안개.db", projects=("예시 프로젝트",)):
    path = tmp_path / name
    db.init(path)
    con = db.connect(path)
    try:
        for purpose in projects:
            db.new_project(con, purpose, "2026-12-16")
        for f, project, cell in puts:
            db.put(con, f, project, cell)
    finally:
        con.close()
    return path


def example_db(tmp_path):
    return make_db(tmp_path, [(f, 1, cell) for f, cell in FILES.values()])


def draw(tmp_path, dbp, project=1):
    out = tmp_path / f"db-{project}.html"
    assert db.main(["map", str(dbp), "--project", str(project), str(out)]) == 0
    _, records = build_db(str(dbp), project, str(tmp_path / "again.html"))
    return out.read_text(encoding="utf-8"), records


def by_run(page, records):
    """조사 이름 → {count 결과 안 경로: 화면에 보인 글}. 화면 숫자 칸을 기록 차례에서 조사 이름으로 바꿔 모음."""
    out = {}
    for path, _, text in parse(page).nums:
        assert path[0] == "records" and isinstance(path[1], int), path       # 기록 하나의 값만, 합친 값 없음
        out.setdefault(records[path[1]]["run"], {})[json.dumps(path[2:], ensure_ascii=False)] = text
    return out


def test_db_screen_numbers_equal_file_screen(tmp_path):
    page, records = draw(tmp_path, example_db(tmp_path))
    _, frecs = build(str(CELLS), [str(EX)], str(tmp_path / "file.html"))
    fpage = (tmp_path / "file.html").read_text(encoding="utf-8")
    got, want = by_run(page, records), by_run(fpage, frecs)
    assert set(got) == set(FILES) and got == want                          # 칸별(조사별) 숫자 칸과 글이 모두 같음
    assert {r["run"]: r["cell"] for r in records} == {k: v[1] for k, v in FILES.items()}
    # 그 숫자는 파일을 센 값(count_file)과 같다: 화면 숫자 칸마다 직접 맞춰 봄
    assert_numbers_match(page, {"records": {i: count_file(FILES[r["run"]][0]) for i, r in enumerate(records)}})
    # 안개 짙기도 같은 값에서
    assert {records[i]["run"]: op for i, op, _ in cards(page)} == {frecs[i]["run"]: op for i, op, _ in cards(fpage)}


def test_db_screen_numbers_come_from_db_count(tmp_path):
    dbp = example_db(tmp_path)
    page, records = draw(tmp_path, dbp)
    con = db.connect(dbp)
    try:
        counts = {"records": {i: db.count_run(con, r["run"]) for i, r in enumerate(records)}}
    finally:
        con.close()
    assert_numbers_match(page, counts)


def test_cells_come_from_db(tmp_path):
    page, records = draw(tmp_path, example_db(tmp_path))
    for cid in [f"C{n}" for n in range(3, 11)]:                              # 조사 없는 칸 여덟은 조사 안 함
        h = cell_html(page, cid)
        assert "조사 안 함" in h and "opacity:1.0" in h and "data-num" not in h
    order = re.findall(r'<div class="cell[^"]*"><h3><span class="l" data-label>(C\d+)</span>', page)
    assert order == [f"C{n}" for n in range(1, 11)]                          # DB 공통 칸 열 개, 칸 차례대로
    h = cell_html(page, "C2")
    assert "example-C2-a" in h and "example-C2-b" in h and "합친 비율 없음" in h
    # 누구: 맡긴 이(run_by = 판 1을 적은 이)와 기록을 남긴 이 목록을 DB에 있는 대로
    who = dict(re.findall(r'조사 이름 <span class="l" data-label>([^<]+)</span> · 맡긴 이 <span class="l" data-label>([^<]+)</span>', page))
    assert who == {"example-C1": "human:tester", "example-C2-a": "human:tester", "example-C2-b": "human:other"}
    for r in records:
        evs = [ev for _, ev, _ in load(FILES[r["run"]][0]) if ev is not None]
        assert r["writers"] == sorted({ev["by"] for ev in evs})
    assert "칸에 넣지 못한 기록" not in page and "파일 " not in page.split("<h2>고른 조사 화면</h2>")[0]


def test_picked_screen_is_the_single_run_view(tmp_path):
    dbp = example_db(tmp_path)
    page, records = draw(tmp_path, dbp)
    data = json.loads(re.search(r'<script type="application/json" id="pages">(.*?)</script>', page, re.S).group(1))
    con = db.connect(dbp)
    try:
        for d, r in zip(data, records, strict=True):
            assert d["page"] == view_render(db.events_of(con, r["run"]), db.count_run(con, r["run"]))
            evs = [ev for _, ev, _ in load(FILES[r["run"]][0]) if ev is not None]
            assert d["page"] == view_render(evs, count_file(FILES[r["run"]][0]))     # 파일로 그린 조사 화면과도 같음
    finally:
        con.close()


def test_only_the_chosen_project(tmp_path):
    dbp = make_db(tmp_path, [(EX / "C1.jsonl", 1, "C1"), (EX / "C2-a.jsonl", 2, "C3")], projects=("가", "나"))
    page1, rec1 = draw(tmp_path, dbp, 1)
    page2, rec2 = draw(tmp_path, dbp, 2)
    assert [r["run"] for r in rec1] == ["example-C1"] and [r["run"] for r in rec2] == ["example-C2-a"]
    assert "example-C2-a" not in page1 and "example-C1" not in page2
    assert "조사 안 함" in cell_html(page2, "C1") and "example-C2-a" in cell_html(page2, "C3")
    assert "<h1><span class=\"l\" data-label>나</span></h1>" in page2      # 제목은 프로젝트 목적


def test_project_without_runs_and_bad_inputs(tmp_path, capsys):
    dbp = make_db(tmp_path, [])
    page, records = draw(tmp_path, dbp)
    assert records == [] and page.count("조사 안 함") == 10 and "data-num" not in page
    capsys.readouterr()
    assert db.main(["map", str(dbp), "--project", "9", str(tmp_path / "x.html")]) == 1
    assert "프로젝트 9가 없음" in capsys.readouterr().err
    with pytest.raises(MapError, match="DB 파일이 없음"):
        build_db(str(tmp_path / "없음.db"), 1, str(tmp_path / "x.html"))
    assert db.main(["map", str(tmp_path / "없음.db"), "--project", "1", str(tmp_path / "x.html")]) == 2


def test_picks_from_db(tmp_path):
    dbp = make_db(tmp_path, [(RECORD, 1, "C5")] + [(f, 1, cell) for f, cell in FILES.values()])
    page, records = draw(tmp_path, dbp)
    i = next(n for n, r in enumerate(records) if r["run"] == "example")
    nums = {tuple(path): text for path, _, text in parse(picks_part(page)).nums}
    # 기대값은 기록의 마지막 결정에서: 데이터 1(항목 1), 방법 1(항목 5, 항목 3은 뺌), 뺀 것 1
    assert nums == {("records", i, "pick_slots", "by_slot", "data"): "1",
                    ("records", i, "pick_slots", "by_slot", "method"): "1", ("records", i, "pick_slots", "unpicked"): "1"}
    assert "목적에 맞는 자료가 바로 받아짐" in slot_part(page, "데이터")
    assert "판정 B, 사람이 고름" in slot_part(page, "방법·모델") and "같은 일에 쓴 사례가 있음" not in picks_part(page)
    # DB의 고른 것 뷰(v_pick_current, 마지막 결정)와 count가 고른 것이 같은 항목·자리
    con = db.connect(dbp)
    try:
        view_rows = sorted(con.execute("SELECT item_no, slot FROM v_pick_current WHERE run_id = 'example'").fetchall())
    finally:
        con.close()
    assert view_rows == [(x["item"], x["slot"]) for x in records[i]["count"]["pick_slots"]["by_item"]] == [(1, "data"), (5, "method")]


def test_offline_no_handwritten_numbers_and_escaped(tmp_path):
    rows = [ev for _, ev, _ in load(RECORD) if ev is not None]
    bad = '</script><script>alert(1)</script><b>'
    for ev in rows:
        ev["run"] = "x" + bad
        if ev["step"] == "pick":
            ev["reason"] = bad
        if ev["step"] == "scope":
            ev["by"] = "human:" + bad
    f = tmp_path / "bad.jsonl"
    dump(rows, f)
    page, records = draw(tmp_path, make_db(tmp_path, [(f, 1, "C4")]))
    p = parse(page)
    assert p.refs == [] and "@import" not in page and "url(" not in page
    assert not re.search(r"[0-9]", "".join(p.free_text)), re.findall(r".{0,20}[0-9].{0,20}", "".join(p.free_text))
    assert "<script>alert" not in page and page.count("<script") == 2
    data = json.loads(re.search(r'<script type="application/json" id="pages">(.*?)</script>', page, re.S).group(1))
    assert data[0]["run"] == "x" + bad                                      # 글은 그대로 남음(깨지지만 않음)


DAL = os.environ.get("FOGMAP_DALMEONG_DIR")
# 고르기 단계를 이은 기록: FOGMAP_DALMEONG_PICKED_DIR, 없으면 원본 폴더 옆 dalmeong-picked(있을 때만)
DAL_PICKED = os.environ.get("FOGMAP_DALMEONG_PICKED_DIR") or (
    str(Path(DAL).parent / "dalmeong-picked") if DAL and (Path(DAL).parent / "dalmeong-picked").is_dir() else None)

# 기대값(검토 1/2 지적 3): 두 묶음 모두 C3~C10 여덟이 들어가고, C1·C2는 기록 검사 E_SCOPE_CHANGE_UNCONFIRMED 하나로 막힘
# (바꾼 범위안 뒤 확인 없이 모은 옛 기록, 이슈 #65에서 고치지 않기로 함. test_project.DAL_OLD와 같은 뜻)
DAL_WENT = [f"C{n}" for n in range(3, 11)]
DAL_REFUSED = {"C1": "E_SCOPE_CHANGE_UNCONFIRMED", "C2": "E_SCOPE_CHANGE_UNCONFIRMED"}


@pytest.mark.parametrize("which", ["원본", "고르기 이은 기록"])
def test_dalmeong_db_screen_matches_count(tmp_path, which):
    """달멍 열 칸을 DB에 넣어 봄: 들어가는 칸·막히는 칸과 막힌 이유가 기대값 그대로, 들어간 칸의 화면 숫자 = 그 파일을 센 값,
    막힌 칸은 조사 안 함."""
    src = DAL if which == "원본" else DAL_PICKED
    if not src:
        pytest.skip(f"달멍 {which} 폴더가 없음(FOGMAP_DALMEONG_DIR, FOGMAP_DALMEONG_PICKED_DIR)")
    files = {f"C{n}": Path(src) / f"C{n}.jsonl" for n in range(1, 11)}
    missing = [f.name for f in files.values() if not f.is_file()]
    assert not missing, f"{src}에 달멍 기록이 빠짐: {missing}"
    path = tmp_path / "달멍.db"
    db.init(path)
    con = db.connect(path)
    went, refused = {}, {}
    try:
        db.new_project(con, "달멍", "2026-12-16")
        for cid, f in files.items():
            try:
                went[cid] = db.put(con, f, 1, cid)
            except db.DbError as e:
                refused[cid] = str(e)
    finally:
        con.close()
    assert list(went) == DAL_WENT, refused
    assert set(refused) == set(DAL_REFUSED)
    for cid, code in DAL_REFUSED.items():
        assert refused[cid].startswith(f"기록 검사 문제 1개라 넣지 않음. 먼저 고칠 것: {code} "), refused[cid]
    assert all(r["lost"] == {} for r in went.values())                    # DB에 자리 없어 빠진 칸 없음
    page, records = draw(tmp_path, path)
    assert [(r["cell"], r["run"]) for r in records] == [(cid, went[cid]["run"]) for cid in DAL_WENT]
    assert_numbers_match(page, {"records": {i: count_file(files[r["cell"]]) for i, r in enumerate(records)}})
    assert [cid for cid in files if "조사 안 함" in cell_html(page, cid)] == list(DAL_REFUSED)


# --- 검토 1/2 지적 1: 만들 화면 파일이 입력 파일(DB·기록·칸 대응)과 같으면 쓰기 전에 거부, 입력은 그대로

def _same_spellings(p):
    """같은 파일을 가리키는 다른 표기 둘(그대로, 가운데 '.'를 끼운 것)."""
    return [str(p), str(p.parent / "." / p.name)]


def test_map_refuses_db_as_output(tmp_path, capsys):
    dbp = example_db(tmp_path)
    before = dbp.read_bytes()
    for out in _same_spellings(dbp):
        capsys.readouterr()
        assert db.main(["map", str(dbp), "--project", "1", out]) == 1
        assert "입력 파일과 같음" in capsys.readouterr().err
        with pytest.raises(SameFileError):
            build_db(str(dbp), 1, out)
    assert dbp.read_bytes() == before
    draw(tmp_path, dbp)                                                      # DB는 그대로 쓸 수 있음


def test_view_refuses_record_as_output(tmp_path, capsys):
    rec = tmp_path / "r.jsonl"
    rec.write_bytes(RECORD.read_bytes())
    for out in _same_spellings(rec):
        assert view_main([str(rec), out]) == 1
    assert rec.read_bytes() == RECORD.read_bytes()
    assert view_main([str(rec), str(tmp_path / "v.html")]) == 0              # 다른 파일이면 있던 대로


def test_project_refuses_input_as_output(tmp_path, capsys):
    ex = tmp_path / "ex"
    ex.mkdir()
    for f in EX.iterdir():
        (ex / f.name).write_bytes(f.read_bytes())
    cells, rec = ex / "cells.json", ex / "C1.jsonl"
    for victim, paths in ((cells, [ex]), (rec, [ex]), (rec, [rec, ex / "C2-b.jsonl"])):   # 칸 대응, 폴더 안 기록, 준 기록
        before = victim.read_bytes()
        for out in _same_spellings(victim):
            assert project_main([str(cells), out] + [str(p) for p in paths]) == 1
            with pytest.raises(SameFileError):
                build(str(cells), [str(p) for p in paths], out)
        assert victim.read_bytes() == before
    assert project_main([str(cells), str(tmp_path / "p.html"), str(ex)]) == 0   # 다른 파일이면 있던 대로


# --- 검토 1/2 지적 2: 같은 칸에 고른 것이 있는 조사 둘. 같은 항목 번호를 둘 다 고르고, 뺀 항목은 서로 다름

def _record_b(tmp_path):
    """RECORD와 같은 흐름에 고름만 다른 조사 example-b.
    A(RECORD): 1 데이터, 3 방법 → 3 뺌, 5 방법   ⇒ 지금 고른 것 데이터{1}·방법{5}, 뺀 것 1(항목 3)
    B:         1 도구,   3 방법,       5 지표 → 5 뺌 ⇒ 지금 고른 것 도구{1}·방법{3}, 뺀 것 1(항목 5)"""
    rows = [ev for _, ev, _ in load(RECORD) if ev is not None]
    for ev in rows:
        ev["run"] = "example-b"
    picks = [ev for ev in rows if ev["step"] == "pick"]
    assert [(p["item"], p["result"]) for p in picks] == [(1, "picked"), (3, "picked"), (3, "unpicked"), (5, "picked")]
    picks[0].update(slot="tool", reason="B가 도구로 씀")
    picks[1].update(slot="method", reason="B는 3을 씀")
    picks[2].update(item=5, result="picked", slot="metric", reason="B가 지표로 고름", by="ai:model-x(1)")
    picks[3].update(item=5, result="unpicked", reason="B는 5를 뺌", by="human:tester")
    picks[3].pop("slot", None)
    f = tmp_path / "b.jsonl"
    dump(rows, f)
    return f


def test_two_runs_with_picks_in_one_cell(tmp_path):
    dbp = make_db(tmp_path, [(RECORD, 1, "C5"), (_record_b(tmp_path), 1, "C5")])
    page, records = draw(tmp_path, dbp)
    idx = {r["run"]: i for i, r in enumerate(records)}
    a, b = idx["example"], idx["example-b"]
    assert {r["cell"] for r in records} == {"C5"}
    # 조사별 항목·자리·뺀 것(count 결과): 합치지 않고 따로
    got = {r["run"]: ([(x["item"], x["slot"]) for x in r["count"]["pick_slots"]["by_item"]],
                      r["count"]["pick_slots"]["unpicked"]) for r in records}
    assert got == {"example": ([(1, "data"), (5, "method")], 1), "example-b": ([(1, "tool"), (3, "method")], 1)}
    part = picks_part(page)
    # 자리마다 어느 조사 덩어리가 몇 번 나오나(같은 조사가 한 자리에 두 번 나오지 않음)
    blocks = re.findall(r'<div class="picks" data-slot="([^"]*)" data-run="(\d+)">', part)
    assert sorted(blocks) == sorted([("data", str(a)), ("method", str(a)), ("tool", str(b)), ("method", str(b))])
    # 숫자 칸은 경로가 겹치지 않고(같은 경로 두 번 없음), 값은 조사마다 1
    nums = sorted((json.dumps(path), text) for path, _, text in parse(part).nums)
    want = sorted((json.dumps(["records", i, "pick_slots"] + sub), "1") for i, sub in
                  [(a, ["by_slot", "data"]), (a, ["by_slot", "method"]), (a, ["unpicked"]),
                   (b, ["by_slot", "tool"]), (b, ["by_slot", "method"]), (b, ["unpicked"])])
    assert nums == want
    # 항목 이유는 지금 고른 것만, 한 번씩. 뺀 항목(A의 3, B의 5)의 고른 이유는 없음
    for reason, n in (("목적에 맞는 자료가 바로 받아짐", 1), ("판정 B, 사람이 고름", 1), ("B가 도구로 씀", 1),
                      ("B는 3을 씀", 1), ("같은 일에 쓴 사례가 있음", 0), ("B가 지표로 고름", 0)):
        assert part.count(reason) == n, reason
    assert "판정 B, 사람이 고름" in slot_part(page, "방법·모델") and "B는 3을 씀" in slot_part(page, "방법·모델")
    assert "B가 도구로 씀" in slot_part(page, "도구") and "이 자리에 고른 것 없음" in slot_part(page, "평가지표")
    assert sorted(re.findall(r'<p class="unpicked" data-run="(\d+)">', part)) == sorted([str(a), str(b)])
    assert_numbers_match(page, {"records": {i: r["count"] for i, r in enumerate(records)}})
