"""출처 나무 화면과 JSON 계약(이슈 #77).

- 나무: 칸 → 볼 곳 → 검색어 → 페이지 → 항목. 검색어가 없는 옛 기록은 볼 곳 아래 바로 페이지
- 항목의 진하기 넷(고름·읽음·안 읽음·버림)은 조사마다 fogmap.count와 맞음:
  고름 = picks.count, 고름 + 읽음 = flow.read, 버림 = 읽지 않은 지금 버림 항목(count.dropped_now), 넷의 합 = flow.numbered
- 화면의 숫자는 모두 JSON 나무의 값(data-num 경로). 화면 쪽에서 적은 숫자 없음. 인터넷 없이 열림. 기록 글이 화면을 깨지 않음
- 연도 기준 보기는 날짜 칸이 없으니 꺼져 있고 이유가 보임
- DB에서 그린 나무의 진하기 수 = 같은 기록을 파일로 그린 나무의 수
- 항목 500개에서도 만들어짐
예시 묶음은 examples/project(지어낸 기록). 달멍 대조는 FOGMAP_DALMEONG_DIR이 있을 때만.
"""

import copy
import json
import os
import re
from pathlib import Path

import pytest

from conftest import _events
from fogmap import db
from fogmap.count import count_file, dropped_now
from fogmap.record import dump, load
from fogmap.tree import build, build_db, main as tree_main
from fogmap.view import SameFileError
from test_project import CELLS, EX, count_json
from test_view import parse, shown

AT = "2026-12-15"


def make(tmp_path, capsys, cells=CELLS, paths=(EX,)):
    out, js = tmp_path / "t.html", tmp_path / "t.json"
    assert tree_main([str(cells), str(out)] + [str(p) for p in paths] + ["--json", str(js)]) == 0
    return out.read_text(encoding="utf-8"), json.loads(js.read_text(encoding="utf-8"))


def runs_of(t):
    return [(c["id"], r) for c in t["cells"] for r in c["runs"]]


def walk_items(node):
    for s in node["sources"]:
        for q in s["queries"]:
            for p in q["pages"]:
                yield from p["items"]


def cells_for(tmp_path, runs_by_cell):
    cells = json.loads(CELLS.read_text(encoding="utf-8"))
    for c in cells["cells"]:
        c["runs"] = runs_by_cell.get(c["id"], [])
    f = tmp_path / "cells.json"
    f.write_text(json.dumps(cells, ensure_ascii=False), encoding="utf-8")
    return f


def assert_matches_count(t, files_by_run, capsys):
    """조사마다 진하기 수가 python -m fogmap count --json 값과 맞음."""
    seen = 0
    for _, r in runs_of(t):
        f = files_by_run[r["run"]]
        c = count_json(f, capsys)
        events = [ev for _, ev, _ in load(f) if ev]
        read = {ev["item"] for ev in events if ev["step"] == "read" and ev["result"] == "read"}
        dropped = {i for i, _, _ in dropped_now(events)} - read
        tiers = r["tiers"]
        assert tiers["picked"] == c["picks"]["count"]
        assert tiers["picked"] + tiers["read"] == c["flow"]["read"]
        assert tiers["dropped"] == len(dropped)
        assert sum(tiers.values()) == c["flow"]["numbered"] == r["items_total"]
        assert r["count"] == {"numbered": c["flow"]["numbered"], "read": c["flow"]["read"],
                              "picks": c["picks"]["count"], "candidates": c["flow"]["candidates"]}
        assert [it["tier"] for it in walk_items(r)].count("picked") == tiers["picked"]
        seen += 1
    return seen


def resolve(root, path):
    """나무 안 값. 목록은 번호로, 사전은 열쇠로."""
    v = root
    for k in path:
        v = v[k]
    return v


def assert_screen_from_tree(page, t):
    p = parse(page)
    assert p.nums, "숫자 칸이 하나도 없음"
    for path, kind, text in p.nums:
        assert text == shown(resolve(t, path), kind), (path, text)


def record_with_query_and_picks(tmp_path, name="q.jsonl"):
    """conftest 기록에 검색어(항목 1·2, 같은 검색어)와 고름(항목 1, 자리 data)을 더함."""
    ev = copy.deepcopy(_events())
    for e in ev:
        if e["step"] == "collect" and e["item"] in (1, 2):
            e["query"] = "우주 사진 공개 자료"
    ev.insert(len(ev) - 1, {"seq": 0, "run": "t", "step": "pick", "result": "picked", "item": 1, "slot": "data",
                            "reason": "바로 씀", "by": "ai:model-x(1)", "source": "https://example.org/list", "at": AT})
    for n, e in enumerate(ev, 1):
        e["seq"] = n
    f = tmp_path / name
    dump(ev, f)
    return f


# ---- 예시 묶음 ----

def test_counts_match_count_command(tmp_path, capsys):
    _, t = make(tmp_path, capsys)
    files = {"example-C1": EX / "C1.jsonl", "example-C2-a": EX / "C2-a.jsonl", "example-C2-b": EX / "C2-b.jsonl"}
    assert assert_matches_count(t, files, capsys) == 3


def test_screen_numbers_are_tree_values(tmp_path, capsys):
    page, t = make(tmp_path, capsys)
    assert_screen_from_tree(page, t)


def test_no_handwritten_numbers_and_offline(tmp_path, capsys):
    page, _ = make(tmp_path, capsys)
    p = parse(page)
    text = "".join(p.free_text)
    assert not re.search(r"[0-9]", text), re.findall(r".{0,20}[0-9].{0,20}", text)
    assert [r for r in p.refs if r[1] == "src" or r[1] == "link"] == []          # 불러오는 바깥 자원 없음
    assert all(r[2].startswith(("http://", "https://")) and r[0] == "a" for r in p.refs if r[1] == "href")  # 기록 속 페이지 연결만
    assert "@import" not in page and "url(" not in page


def test_empty_and_many_run_cells(tmp_path, capsys):
    page, t = make(tmp_path, capsys)
    c = {x["id"]: x for x in t["cells"]}
    assert c["C3"]["runs"] == [] and "조사 안 함" in page
    assert [r["run"] for r in c["C2"]["runs"]] == ["example-C2-a", "example-C2-b"]   # 둘이면 따로, 합친 값 없음
    assert '<span class="lv">조사</span>' in page


def test_year_view_is_off_with_reason(tmp_path, capsys):
    page, t = make(tmp_path, capsys)
    assert t["year_view"]["enabled"] is False and "날짜 기록 없음" in t["year_view"]["reason"]
    assert re.search(r'<button type="button" data-mode="year" disabled', page)


# ---- 검색어 층과 진하기 ----

def test_query_layer_and_tiers(tmp_path, capsys):
    f = record_with_query_and_picks(tmp_path)
    page, t = make(tmp_path, capsys, cells_for(tmp_path, {"C1": ["t"]}), [f])
    assert assert_matches_count(t, {"t": f}, capsys) == 1
    r = runs_of(t)[0][1]
    a = next(s for s in r["sources"] if s["name"] == "A")
    assert [q["query"] for q in a["queries"]] == ["우주 사진 공개 자료"]           # 항목 1·2는 한 검색어 아래
    assert a["kind"] == "search"                                                  # 검색어가 있으면 검색 갈래
    items = {it["item"]: it for it in walk_items(r)}
    assert items[1]["tier"] == "picked" and items[1]["slot_name"] == "데이터" and items[1]["why"] == "바로 씀"
    assert items[3]["tier"] == "read" and items[4]["tier"] == "dropped" and items[4]["why"] == "주제 밖"
    assert items[5]["kind"] == "verify" and items[5]["source"] == "W"             # 다른 목록에서 새로 들어온 항목
    assert '<span class="lv">검색어</span>' in page
    assert re.search(r'class="it t-picked"[^>]*>.*?바로 씀', page)
    assert_screen_from_tree(page, t)


@pytest.mark.parametrize("with_query", [1, 2])
def test_source_kind_does_not_depend_on_item_order(tmp_path, capsys, with_query):
    """같은 볼 곳(분류 B)에 검색어 있는 항목과 없는 항목이 섞이면, 어느 항목이 먼저 와도 갈래는 검색(검토 1/2 지적 1)."""
    ev = copy.deepcopy(_events())
    b_items = [e for e in ev if e["step"] == "collect" and e["from"] == ["B"]]          # 항목 3·4(같은 볼 곳)
    b_items[with_query - 1]["query"] = "분류 B 검색어"
    f = tmp_path / f"order{with_query}.jsonl"
    dump(ev, f)
    _, t = make(tmp_path, capsys, cells_for(tmp_path, {"C1": ["t"]}), [f])
    b = next(s for s in runs_of(t)[0][1]["sources"] if s["name"] == "B")
    assert b["kind"] == "search"
    assert {it["kind"] for it in walk_items(runs_of(t)[0][1]) if it["source"] == "B"} == {"search"}


def test_old_record_has_no_query_layer(tmp_path, capsys):
    page, t = make(tmp_path, capsys)
    for _, r in runs_of(t):
        for s in r["sources"]:
            assert [q["query"] for q in s["queries"]] == [None]
    assert '<span class="lv">검색어</span>' not in page and '<span class="lv">페이지</span>' in page


def test_record_text_cannot_break_page(tmp_path, capsys):
    ev = [ev for _, ev, _ in load(EX / "C1.jsonl")]
    bad = "</script><script>alert(1)</script>"
    for e in ev:
        if e["step"] == "collect" and e["item"] == 1:
            e["name"], e["query"] = bad, bad
    f = tmp_path / "bad.jsonl"
    dump(ev, f)
    page, t = make(tmp_path, capsys, cells_for(tmp_path, {"C1": [ev[0]["run"]]}), [f])
    assert "<script>alert(1)" not in page
    p = parse(page)
    assert json.loads(p.lineage)[0]["items"][0][1] == bad                         # 계보 JSON 안에서 글 그대로
    assert bad in "".join(x["name"] for x in walk_items(runs_of(t)[0][1]))


def test_json_path_same_as_input_is_refused(tmp_path):
    with pytest.raises(SameFileError):
        build(str(CELLS), [str(EX)], str(tmp_path / "t.html"), str(EX / "C1.jsonl"))


# ---- DB ----

def test_db_tree_equals_file_tree(tmp_path, capsys):
    from test_project_db import example_db
    dbp = example_db(tmp_path)
    out, js = tmp_path / "db.html", tmp_path / "db.json"
    assert db.main(["tree", str(dbp), "--project", "1", str(out), "--json", str(js)]) == 0
    dt = json.loads(js.read_text(encoding="utf-8"))
    _, ft = make(tmp_path, capsys)
    strip = lambda t: {r["run"]: (r["tiers"], r["count"], [(s["name"], s["kind"], s["tiers"]) for s in r["sources"]])
                       for _, r in runs_of(t)}
    assert strip(dt) == strip(ft)
    assert_screen_from_tree(out.read_text(encoding="utf-8"), dt)


# ---- 크기 ----

def test_five_hundred_items(tmp_path, capsys):
    rows = [{"seq": 1, "run": "big", "step": "scope", "result": "written", "by": "human:tester", "source": "대화", "at": AT,
             "plan": {"purpose": "큰 기록", "sources": ["검색"], "verify_lists": [], "stop_rule": "끝", "unexplored": []}}]
    add = lambda **kw: rows.append({"seq": len(rows) + 1, "run": "big", "by": "rule:test", "at": AT, **kw})
    for i in range(1, 501):
        add(step="collect", result="candidate", item=i, name=f"항목 {i}", **{"from": ["검색"]},
            query=f"검색어 {i % 25}", source=f"https://example.org/p{i % 100}")
    for i in range(1, 501):
        add(step="filter", result="pass" if i % 3 else "drop", item=i, stage=1, source="https://example.org",
            **({} if i % 3 else {"reason": "주제 밖"}))
    for i in range(1, 501, 3):
        add(step="assign", result="assigned", item=i, worker="w", source="x")
        add(step="read", result="read", item=i, source="x")
    f = tmp_path / "big.jsonl"
    dump(rows, f)
    page, t = make(tmp_path, capsys, cells_for(tmp_path, {"C1": ["big"]}), [f])
    assert assert_matches_count(t, {"big": f}, capsys) == 1
    assert len(re.findall(r'<div class="it t-\w+" data-tier=', page)) == 500


# ---- 달멍 ----

DAL = os.environ.get("FOGMAP_DALMEONG_DIR")


@pytest.mark.skipif(not DAL, reason="FOGMAP_DALMEONG_DIR(달멍 칸별 기록 폴더)가 없음")
def test_dalmeong_cells_match_count(tmp_path, capsys):
    """검사를 통과하는 여덟 칸(C3~C10)의 진하기 수가 count와 같음(C1·C2는 옛 규칙 기록이라 들이지 않음, test_project와 같음)."""
    files = {f"dalmeong-C{n}": Path(DAL) / f"C{n}.jsonl" for n in range(3, 11)}
    cells = cells_for(tmp_path, {f"C{n}": [f"dalmeong-C{n}"] for n in range(3, 11)})
    page, t = make(tmp_path, capsys, cells, list(files.values()))
    assert assert_matches_count(t, files, capsys) == 8
    assert_screen_from_tree(page, t)


def test_items_carry_run_name_for_links(tmp_path, capsys):
    """다른 화면(조사 순서도 --tree)이 나무주소#run=조사&item=번호로 오면 그 항목을 찾도록, 항목마다 조사 이름과 번호(이슈 #97)."""
    page, t = make(tmp_path, capsys)
    for c in t["cells"]:
        for r in c["runs"]:
            for s in r["sources"]:
                for q in s["queries"]:
                    for p in q["pages"]:
                        for it in p["items"]:
                            assert f'data-runname="{r["run"]}" data-item="{it["item"]}"' in page
    assert "addEventListener('hashchange', fromHash)" in page
