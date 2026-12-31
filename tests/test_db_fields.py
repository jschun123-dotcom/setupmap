"""검색어·사람의 추가 지시·설치 대상 확인을 DB에 담고 꺼내는 계약(이슈 #89).

- 지시가 든 예시(examples/directive), 설치 대상 확인이 든 예시(examples/bundle), 검색어가 든 기록이 DB에 들어가고
  빠진 칸이 없음. DB에서 꺼낸 사건 = 파일의 사건(칸 하나까지), DB에서 센 숫자 = 파일에서 센 숫자
- DB에서 그린 출처 나무·순서도 JSON의 조사 갈래 = 같은 기록을 파일에서 그린 것(칸 배정까지)
- 옛 기록(새 칸 없음)은 그대로 들어감. 새 칸이 생기기 전 DDL로 만든 DB에서도 꺼내 그릴 수 있고, 그런 DB에 새 칸이 든
  기록을 넣으면 막히고 아무것도 넣지 않음
- 달멍 대조(검사를 통과하는 여덟 칸 C3~C10, 원본과 고르기 이은 기록)는 FOGMAP_DALMEONG_DIR이 있을 때만
"""

import json
import re
from pathlib import Path

import pytest

from fogmap import db
from fogmap.count import count_file
from fogmap.flow import build as flow_build
from fogmap.record import load
from fogmap.tree import build as tree_build
from test_tree import record_with_query_and_picks

ROOT = Path(__file__).resolve().parents[1]
DIRECTIVE = ROOT / "examples" / "directive" / "C1-again.jsonl"
BUNDLE = [ROOT / "examples" / "bundle" / "record.jsonl", ROOT / "examples" / "bundle" / "record2.jsonl"]
OLD = ROOT / "examples" / "record.jsonl"


def events(f):
    """파일의 사건. 범위안 단계(scope_stage)가 없으면 1로 채움(DB 기본값, 이슈 #63부터 같음. 셈에서도 1과 같은 뜻)."""
    out = [ev for _, ev, _ in load(f) if ev is not None]
    for ev in out:
        if ev.get("step") == "scope":
            ev["plan"].setdefault("scope_stage", 1)
    return out


def make_db(path, puts, ddl=None):
    """puts: [(기록 파일, 칸)]. 모두 프로젝트 1에. ddl을 주면 그 DDL 글로 만듦(옛 DB 흉내)."""
    if ddl is None:
        db.init(path)
    else:
        con = db.connect(path)
        con.executescript(ddl)
        con.executemany("INSERT INTO common_cell (cell_code, name) VALUES (?, ?)", db.CELL_NAMES.items())
        con.close()
    con = db.connect(path)
    try:
        db.new_project(con, "시험 프로젝트", "2026-12-16")
        return [db.put(con, f, 1, cell) for f, cell in puts]
    finally:
        con.close()


def cells_file(tmp_path, puts):
    by = {}
    for f, cell in puts:
        by.setdefault(cell, []).append(events(f)[0]["run"])
    p = tmp_path / "cells.json"
    p.write_text(json.dumps({"title": "시험", "cells": [{"id": c, "name": db.CELL_NAMES[c], "runs": r}
                                                      for c, r in by.items()]}, ensure_ascii=False), encoding="utf-8")
    return p


def run_nodes(t):
    """그림 JSON → {조사 이름: (칸, 조사 갈래 전체)}. 제목·설명·칸 목록(파일은 칸 대응 파일, DB는 공통 칸 열)은 빼고 견줌."""
    return {r["run"]: (c["id"], r) for c in t["cells"] for r in c["runs"]}


def drawn_same(tmp_path, dbp, puts):
    """DB에서 그린 나무·순서도 JSON의 조사 갈래가 파일에서 그린 것과 같은지 보고, 그 조사 수를 돌려줌."""
    cells, files = cells_file(tmp_path, puts), [str(f) for f, _ in puts]
    n = None
    for kind, build in (("tree", tree_build), ("flow", flow_build)):
        dj, fj = tmp_path / f"db-{kind}.json", tmp_path / f"file-{kind}.json"
        assert db.main([kind, str(dbp), "--project", "1", str(tmp_path / f"db-{kind}.html"), "--json", str(dj)]) == 0
        build(str(cells), files, str(tmp_path / f"file-{kind}.html"), str(fj))
        d, f = (run_nodes(json.loads(p.read_text(encoding="utf-8"))) for p in (dj, fj))
        assert d == f, kind
        n = len(d)
    return n


@pytest.fixture
def con(tmp_path):
    path = tmp_path / "안개.db"
    db.init(path)
    c = db.connect(path)
    db.new_project(c, "시험 프로젝트", "2026-12-16")
    yield c
    c.close()


# ---- 넣고 꺼내기 ----

def test_directive_example_round_trip(con):
    r = db.put(con, DIRECTIVE, 1, "C1")
    assert r["lost"] == {}                                                     # 전에는 chk_ev_step에 막혔음
    assert db.events_of(con, r["run"]) == events(DIRECTIVE)                    # value, plan.queries·recheck까지
    assert db.count_run(con, r["run"]) == count_file(DIRECTIVE)
    kinds = dict(con.execute("SELECT kind, value FROM scope_plan_list WHERE kind IN ('query', 'recheck')").fetchall())
    plan = next(ev["plan"] for ev in events(DIRECTIVE) if ev["step"] == "scope")
    assert kinds == {"query": plan["queries"][0], "recheck": plan["recheck"][0]}
    assert [v for (v,) in con.execute("SELECT value FROM run_event WHERE step = 'directive' ORDER BY seq")] == \
        [ev["value"] for ev in events(DIRECTIVE) if ev["step"] == "directive"]


@pytest.mark.parametrize("f", BUNDLE, ids=lambda p: p.name)
def test_bundle_example_round_trip(con, f):
    r = db.put(con, f, 1, "C6")
    assert r["lost"] == {}
    assert db.events_of(con, r["run"]) == events(f)
    assert db.count_run(con, r["run"]) == count_file(f)
    want = [(ev["item"], ev["target"]) for ev in events(f) if ev["step"] == "target"]
    assert want and con.execute("SELECT item_no, target FROM run_event WHERE step = 'target' ORDER BY seq").fetchall() == want


def test_query_round_trip(con, tmp_path):
    f = record_with_query_and_picks(tmp_path)
    want = events(f)
    assert {ev.get("query") for ev in want if ev["step"] == "collect"} - {None}      # 검색어가 든 기록
    assert any("query" not in ev for ev in want if ev["step"] == "collect")          # 검색어 없는 후보도 섞임
    r = db.put(con, f, 1, "C1")
    assert r["lost"] == {}
    assert db.events_of(con, r["run"]) == want
    assert db.count_run(con, r["run"]) == count_file(f)


def test_old_record_goes_in_unchanged(con):
    r = db.put(con, OLD, 1, "C1")
    assert r["lost"] == {} and db.events_of(con, r["run"]) == events(OLD)
    assert con.execute("SELECT COUNT(*) FROM run_event WHERE query IS NOT NULL OR value IS NOT NULL "
                       "OR target IS NOT NULL").fetchone()[0] == 0


def test_empty_query_and_recheck_lists_mean_none(con, tmp_path):
    """범위안의 빈 queries·recheck는 칸 없음과 같은 뜻(지시를 받았나 보는 directive_taken이 같게 봄): 잃는 칸으로 알리지 않음."""
    rows = events(OLD)
    rows[0]["plan"].update(queries=[], recheck=[])
    f = tmp_path / "empty.jsonl"
    f.write_text("".join(json.dumps(ev, ensure_ascii=False) + "\n" for ev in rows), encoding="utf-8")
    r = db.put(con, f, 1, "C1")
    assert r["lost"] == {}
    assert db.count_run(con, r["run"]) == count_file(f)


# ---- DB에서 그린 것 = 파일에서 그린 것 ----

def test_db_drawings_equal_file_drawings(tmp_path):
    q = record_with_query_and_picks(tmp_path)
    puts = [(DIRECTIVE, "C1"), (q, "C2"), (BUNDLE[0], "C6"), (BUNDLE[1], "C7"), (OLD, "C3")]
    make_db(tmp_path / "안개.db", puts)
    assert drawn_same(tmp_path, tmp_path / "안개.db", puts) == 5


# ---- 새 칸이 생기기 전 DB ----

def old_ddl():
    """이슈 #89 전의 run_event(query·value·target 칸과 그 규칙 없음, 지시·설치 대상 단계 없음)·목록 종류."""
    ddl = db.DDL.read_text(encoding="utf-8")
    ddl, n1 = re.subn(r",\n  -- 검색어는 모으기 사건에만.*?(?=\n\);)", "", ddl, count=1, flags=re.S)
    ddl, n2 = re.subn(r"\n  (query|value|target) +VARCHAR\(\d+\),[^\n]*", "", ddl)
    ddl, n3 = re.subn(r",'directive','target'\)", ")", ddl)
    ddl, n4 = re.subn(r",\n\s*'query', 'recheck'\)\)", "))", ddl)
    assert (n1, n2, n3, n4) == (1, 3, 1, 1)
    return ddl


def test_old_db_still_readable_and_refuses_new_fields(tmp_path):
    dbp = tmp_path / "옛.db"
    make_db(dbp, [(OLD, "C1")], ddl=old_ddl())
    con = db.connect(dbp)
    try:
        assert not {"query", "value", "target"} & {r[1] for r in con.execute("PRAGMA table_info(run_event)")}
        assert db.events_of(con, "example") == events(OLD)
        assert db.count_run(con, "example") == count_file(OLD)
        for f in (DIRECTIVE, BUNDLE[0]):
            with pytest.raises(db.DbError, match="넣지 않음"):
                db.put(con, f, 1, "C2")
        assert [x["run"] for x in db.runs(con)] == ["example"]                  # 막힌 기록은 아무것도 남지 않음
    finally:
        con.close()
    assert drawn_same(tmp_path, dbp, [(OLD, "C1")]) == 1


# ---- 달멍 ----

from test_project_db import DAL, DAL_PICKED   # noqa: E402  원본 폴더와 고르기 이은 기록 폴더(있을 때만)


@pytest.mark.parametrize("which", ["원본", "고르기 이은 기록"])
def test_dalmeong_db_drawings_equal_file_drawings(tmp_path, which):
    """검사를 통과하는 여덟 칸(C3~C10, test_project_db와 같음). 새 칸이 없는 옛 기록이 그대로 들어가고 그림이 같음."""
    src = DAL if which == "원본" else DAL_PICKED
    if not src:
        pytest.skip(f"달멍 {which} 폴더가 없음(FOGMAP_DALMEONG_DIR, FOGMAP_DALMEONG_PICKED_DIR)")
    puts = [(Path(src) / f"C{n}.jsonl", f"C{n}") for n in range(3, 11)]
    went = make_db(tmp_path / "달멍.db", puts)
    assert all(r["lost"] == {} for r in went)
    assert drawn_same(tmp_path, tmp_path / "달멍.db", puts) == 8
