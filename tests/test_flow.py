"""조사 순서도 화면과 JSON 계약(이슈 #81).

- 칸마다 한 줄, 조사마다 토막(같은 단계가 이어진 사건 묶음)을 기록 순서대로. 단계마다 토막 사건 수의 합 = 그 단계 사건 수
- 단계별 합은 python -m fogmap count --json 값 그대로(화면의 그 숫자 칸 = count 값)
- 표시: 범위안 바꿈, 다시 거름, 다시 모음, 사람이 끼어듦, 사람의 추가 지시, 잘못 버림 발견
- 화면의 숫자는 모두 JSON 값(data-num 경로). 화면 쪽에서 적은 숫자 없음. 인터넷 없이 열림. 기록 글이 화면을 깨지 않음
- DB에서 그린 순서도 = 같은 기록을 파일로 그린 순서도
- 토막을 펼친 목록(이슈 #97): 토막마다 목록 줄 = 그 토막 사건(같은 차례, 화면 목록 줄 수 = 토막 사건 수). 거르기·읽기·판정·
  고르기는 들어옴 → 남음 → 빠짐(남음: 통과, 읽음, 쓸모 있음, 고름). 버린 것마다 이유, 이유가 없으면 '이유 기록 없음'.
  검색어 보기: 검색어마다 낸 후보(그 검색어로 번호 받은 항목)와 남은 것(지금 버림 아님), 검색어 칸이 없으면 '검색어 기록 없음'.
  --tree를 주면 항목 고리 = 나무주소#run=조사&item=번호, 나무 화면은 그 주소로 그 항목을 펼침
예시 묶음은 examples/project, examples/directive(지어낸 기록). 달멍 대조는 FOGMAP_DALMEONG_DIR이 있을 때만.
"""

import copy
import itertools
import json
import os
import re
from collections import Counter
from pathlib import Path

import pytest

from conftest import _events, renumber
from fogmap import db
from fogmap.flow import build, main as flow_main, segments
from fogmap.record import dump, load
from fogmap.view import SameFileError
from test_project import CELLS, EX, count_json
from test_view import parse, shown

ROOT = Path(__file__).resolve().parents[1]
EXD = ROOT / "examples" / "directive"
FILES = {"example-C1": EX / "C1.jsonl", "example-C2-a": EX / "C2-a.jsonl", "example-C2-b": EX / "C2-b.jsonl"}


def make(tmp_path, capsys=None, cells=CELLS, paths=(EX,)):
    out, js = tmp_path / "f.html", tmp_path / "f.json"
    assert flow_main([str(cells), str(out)] + [str(p) for p in paths] + ["--json", str(js)]) == 0
    return out.read_text(encoding="utf-8"), json.loads(js.read_text(encoding="utf-8"))


def runs_of(t):
    return [r for c in t["cells"] for r in c["runs"]]


def resolve(root, path):
    for k in path:
        root = root[k]
    return root


def assert_screen_from_json(page, t):
    p = parse(page)
    assert p.nums
    for path, kind, text in p.nums:
        assert text == shown(resolve(t, path), kind), (path, text)
    return p


KEPT = {"filter": lambda ev: ev["result"] == "pass", "read": lambda ev: ev["result"] == "read",
        "judge": lambda ev: ev["useful"] is True, "pick": lambda ev: ev["result"] == "picked"}


def assert_items_match(r, events, page=None):
    """토막을 펼친 목록 = 그 토막의 사건(같은 차례). 들어옴·남음·빠짐은 기록에서 규칙대로 다시 셈. 화면 목록 줄 수도 같음."""
    from fogmap.flow import _panel
    pos = 0
    for k, s in enumerate(r["segments"]):
        evs = events[pos:pos + s["events"]]
        pos += s["events"]
        assert [e["seq"] for e in s["items"]] == [ev["seq"] for ev in evs]
        assert [(e["item"], e["result"]) for e in s["items"]] == [(ev.get("item"), ev["result"]) for ev in evs]
        if s["step"] in KEPT:
            kept = sum(1 for ev in evs if KEPT[s["step"]](ev))
            assert s["io"] == {"in": len(evs), "kept": kept, "out": len(evs) - kept}
        else:
            assert "io" not in s
        html = _panel(s, ["x", k], {"run": r["run"], "tree": None})
        assert html.count('<li class="e">') == s["events"]
    assert pos == len(events)


def assert_matches_records(t, files, capsys):
    for r in runs_of(t):
        f = files[r["run"]]
        events = [ev for _, ev, _ in load(f) if ev]
        assert_items_match(r, events)
        assert r["count"] == count_json(f, capsys)                                   # 단계별 합 = count 그대로
        assert r["step_events"] == dict(Counter(ev["step"] for ev in events))        # 토막 합 = 단계 사건 수
        assert [(s["step"], s["events"]) for s in r["segments"]] == \
            [(k, len(list(g))) for k, g in itertools.groupby(ev["step"] for ev in events)]  # 기록 순서대로
        assert r["segments"][0]["first_seq"] == 1 and r["segments"][-1]["last_seq"] == len(events)
        for f in r["folds"]:                                                         # 접은 묶음 = 그 안 토막의 합
            inside = r["segments"][f["start"]:f["end"] + 1]
            assert f["segments"] == len(inside) >= 4 and {s["step"] for s in inside} <= {"read", "judge"}
            assert f["events"] == dict(Counter(s["step"] for s in inside for _ in range(s["events"])))


def cells_for(tmp_path, runs_by_cell):
    cells = json.loads(CELLS.read_text(encoding="utf-8"))
    for c in cells["cells"]:
        c["runs"] = runs_by_cell.get(c["id"], [])
    f = tmp_path / "cells.json"
    f.write_text(json.dumps(cells, ensure_ascii=False), encoding="utf-8")
    return f


def test_example_flow_matches_count_and_records(tmp_path, capsys):
    page, t = make(tmp_path)
    assert_matches_records(t, FILES, capsys)
    assert_screen_from_json(page, t)


def test_summary_numbers_are_count_paths(tmp_path, capsys):
    page, t = make(tmp_path)
    paths = [path for path, _, _ in parse(page).nums]
    assert any(p[4:] == ["count", "flow", "candidates"] for p in paths)
    assert any(p[4:6] == ["count", "flow"] and p[6] == "stages" for p in paths)
    assert any(p[4:] == ["count", "samples", "wrong_drop"] for p in paths)


def test_one_row_per_cell(tmp_path):
    page, t = make(tmp_path)
    assert [c["id"] for c in t["cells"]] == [f"C{n}" for n in range(1, 11)]
    assert page.count('<div class="cellrow') == 10 and page.count("조사 안 함") == 8
    assert [r["run"] for r in t["cells"][1]["runs"]] == ["example-C2-a", "example-C2-b"]


def test_directive_example_shows_directive_mark(tmp_path, capsys):
    f = EXD / "C1-again.jsonl"
    page, t = make(tmp_path, cells=EXD / "cells.json", paths=[f])
    assert_matches_records(t, {"example-C1-again": f}, capsys)
    first = runs_of(t)[0]["segments"][0]
    assert first["step"] == "directive" and first["events"] == 4 and set(first["marks"]) == {"directive", "human"}
    assert first["results"] == {"add-source": 1, "add-query": 1, "recheck": 1, "drop-source": 1}
    assert "사람의 추가 지시" in page and "볼 곳 더하기" in page
    assert_screen_from_json(page, t)


def test_marks():
    e = copy.deepcopy(_events())
    i = next(n for n, ev in enumerate(e) if ev["step"] == "human")
    e.insert(i, {"seq": 0, "run": "t", "step": "filter", "result": "drop", "item": 1, "stage": 1, "reason": "다시 봄",
                 "by": "rule:test2", "source": "x", "at": e[0]["at"]})
    e.insert(i + 1, {"seq": 0, "run": "t", "step": "scope", "result": "written", "by": "ai:x", "source": "x", "at": e[0]["at"],
                     "reason": "볼 곳 더함", "plan": dict(e[0]["plan"])})
    e.insert(i + 2, {"seq": 0, "run": "t", "step": "collect", "result": "candidate", "item": 6, "name": "f", "from": ["A"],
                     "by": "rule:test", "source": "x", "at": e[0]["at"]})
    segs = segments(renumber(e))
    marks = {m for s in segs for m in s["marks"]}
    assert {"refilter", "scope-change", "recollect", "human"} <= marks
    assert all("scope-change" not in s["marks"] for s in segs[:2])                 # 처음 범위안은 바꿈이 아님
    assert segments(_events())[0]["marks"] == ["human"]                            # 사람이 적은 범위안


def test_alternating_read_judge_is_folded():
    from fogmap.flow import folds
    seg = lambda st, n=1: {"step": st, "events": n}
    segs = [seg("assign", 3)] + [seg("read"), seg("judge")] * 3 + [seg("stop")]
    assert folds(segs) == [{"start": 1, "end": 6, "segments": 6, "events": {"read": 3, "judge": 3}}]
    assert folds([seg("assign"), seg("read", 3), seg("judge", 3), seg("stop")]) == []     # 셋 이하면 그대로


def _ev(step, result, **kw):
    return {"seq": 0, "run": "t", "step": step, "result": result, "by": "ai:x", "source": "https://example.org/x",
            "at": "2026-12-15", **kw}


def test_marks_inside_one_segment():
    """같은 토막 안에서 범위안을 잇달아 바꾸거나 같은 항목을 같은 단계에서 다시 거름(검토 1/2 지적 3)."""
    segs = segments(renumber([_ev("scope", "written", plan={}), _ev("scope", "written", plan={}, reason="바꿈"),
                              _ev("filter", "pass", item=1, stage=1), _ev("filter", "drop", item=1, stage=1, reason="다시")]))
    assert [s["marks"] for s in segs] == [["scope-change"], ["refilter"]]
    assert segments(renumber([_ev("scope", "written", plan={}), _ev("filter", "pass", item=1, stage=1),
                              _ev("filter", "pass", item=2, stage=1)]))[1]["marks"] == []


def test_failed_open_is_not_counted_as_opened():
    """열기 실패(open-failed)는 주소를 연 사건에 안 셈(검토 1/2 지적 4)."""
    segs = segments(renumber([_ev("read", "read", item=1), _ev("read", "open-failed", item=2),
                              _ev("read", "no-text", item=3), _ev("read", "read", item=4, source="파일")]))
    assert segs[0]["opened"] == 2


def test_who_added_what_is_shown(tmp_path):
    """사람이 더한 값과 더한 이, 범위안을 바꾼 이(사람·AI)를 보임(검토 1/2 지적 5)."""
    f = EXD / "C1-again.jsonl"
    page, t = make(tmp_path, cells=EXD / "cells.json", paths=[f])
    first = runs_of(t)[0]["segments"][0]
    assert [(v["kind"], v["value"], v["who"]) for v in first["values"]] == [
        ("add-source", "분류 C", "사람"), ("add-query", "예시 검색어", "사람"),
        ("recheck", "example-C1#2", "사람"), ("drop-source", "분류 B", "사람")]
    for v in ("분류 C", "예시 검색어", "example-C1#2", "분류 B", "human:tester"):
        assert f'<span class="l" data-label>{v}</span>' in page
    e = copy.deepcopy(_events())
    e.insert(3, {"seq": 0, "run": "t", "step": "scope", "result": "written", "by": "ai:x", "source": "x", "at": e[0]["at"],
                 "reason": "볼 곳 더함", "plan": dict(e[0]["plan"])})
    e.insert(4, {"seq": 0, "run": "t", "step": "human", "result": "scope-unconfirmed", "by": "ai:x", "source": "x",
                 "at": e[0]["at"], "reason": "사람 없음"})
    g = tmp_path / "ai.jsonl"
    dump(renumber(e), g)
    page, t = make(tmp_path, cells=cells_for(tmp_path, {"C1": ["t"]}), paths=[g])
    r = runs_of(t)[0]
    assert [(c["who"], c["by"]) for c in r["scope_changes"]] == [("AI", "ai:x")]
    assert [w["who"] for s in r["segments"] if s["step"] == "scope" for w in s["writers"]] == ["사람", "AI"]
    assert '바꾼 이 <span class="w w-AI">AI <span class="l" data-label>ai:x</span>' in page


def test_directive_value_cannot_break_page(tmp_path):
    ev = [x for _, x, _ in load(EXD / "C1-again.jsonl")]
    bad = "</div><script>alert(1)</script>"
    ev[0]["value"] = bad
    ev[4]["plan"]["sources"] = [bad if x == "분류 C" else x for x in ev[4]["plan"]["sources"]]
    f = tmp_path / "bad.jsonl"
    dump(ev, f)
    page, _ = make(tmp_path, cells=EXD / "cells.json", paths=[f])
    assert "<script>" not in page and "&lt;/div&gt;&lt;script&gt;" in page


def test_wrong_drop_mark():
    e = copy.deepcopy(_events())
    s = next(ev for ev in e if ev["step"] == "sample")
    s["result"] = "wrong-drop"
    assert any("wrong-drop" in seg["marks"] for seg in segments(e))


def test_no_handwritten_numbers_and_offline(tmp_path):
    page, _ = make(tmp_path)
    p = parse(page)
    text = "".join(p.free_text)
    assert not re.search(r"[0-9]", text), re.findall(r".{0,20}[0-9].{0,20}", text)
    assert [r for r in p.refs if r[1] in ("src", "link")] == []                  # 불러오는 바깥 자원 없음
    sources = {ev["source"] for f in FILES.values() for _, ev, _ in load(f) if ev}
    for tag, _, href in p.refs:                                                    # 고리는 기록 속 출처 주소, 이 화면 안 자리뿐
        assert tag == "a" and (href in sources and href.startswith("https://") or href.startswith("#o-")), href
    assert "@import" not in page and "url(" not in page and "<script" not in page


def test_record_text_cannot_break_page(tmp_path):
    ev = [x for _, x, _ in load(EX / "C1.jsonl")]
    bad = "</style><script>alert(1)</script>"
    for x in ev:
        if x["step"] == "filter" and x.get("reason"):
            x["reason"] = bad
        if x["step"] == "stop":
            x["reason"] = bad
    f = tmp_path / "bad.jsonl"
    dump(ev, f)
    page, _ = make(tmp_path, cells=cells_for(tmp_path, {"C1": ["example-C1"]}), paths=[f])
    assert "<script>" not in page and "&lt;/style&gt;&lt;script&gt;" in page


def test_json_path_same_as_input_is_refused(tmp_path):
    with pytest.raises(SameFileError):
        build(str(CELLS), [str(EX)], str(tmp_path / "f.html"), str(EX / "C1.jsonl"))


def test_db_flow_equals_file_flow(tmp_path):
    from test_project_db import example_db
    dbp = example_db(tmp_path)
    out, js = tmp_path / "db.html", tmp_path / "db.json"
    assert db.main(["flow", str(dbp), "--project", "1", str(out), "--json", str(js)]) == 0
    dt = json.loads(js.read_text(encoding="utf-8"))
    _, ft = make(tmp_path)
    strip = lambda t: {r["run"]: (r["segments"], r["step_events"], r["count"]) for r in runs_of(t)}
    assert strip(dt) == strip(ft)
    assert_screen_from_json(out.read_text(encoding="utf-8"), dt)


DAL = os.environ.get("FOGMAP_DALMEONG_DIR")


@pytest.mark.skipif(not DAL, reason="FOGMAP_DALMEONG_DIR(달멍 칸별 기록 폴더)가 없음")
def test_dalmeong_flow_matches_count(tmp_path, capsys):
    """검사를 통과하는 여덟 칸(C3~C10). C1·C2는 옛 규칙 기록이라 들이지 않음(test_project와 같음)."""
    files = {f"dalmeong-C{n}": Path(DAL) / f"C{n}.jsonl" for n in range(3, 11)}
    page, t = make(tmp_path, cells=cells_for(tmp_path, {f"C{n}": [f"dalmeong-C{n}"] for n in range(3, 11)}),
                   paths=list(files.values()))
    assert_matches_records(t, files, capsys)
    assert_screen_from_json(page, t)


def test_every_step_has_a_flow_label():
    """순서도 단계 이름표가 기록 형식의 단계를 모두 덮음(최신 main의 target 단계가 빠졌던 것을 막음)."""
    from fogmap.flow import STEP_LABELS
    from fogmap.record import STEP_RULES
    assert set(STEP_RULES) <= set(STEP_LABELS)


# ---- 토막을 펼친 목록·검색어 보기·출처 나무로 가기(이슈 #97) ----

def _li_count(page):
    return page.count('<li class="e">')


def test_page_lists_every_event_once(tmp_path, capsys):
    page, t = make(tmp_path)
    assert _li_count(page) == sum(s["events"] for r in runs_of(t) for s in r["segments"])
    assert page.count('<details class="sg') == sum(len(r["segments"]) for r in runs_of(t))


def test_dropped_items_show_reason_or_no_reason(tmp_path, capsys):
    """버린 것마다 이유. 이유 없는 버림은 실제 입구가 막으므로(test_missing_required_reason_…) 그리는 함수만 따로 봄:
    사건을 바로 넣어도 빈칸이 아니라 '이유 기록 없음'(다른 도구 기록을 옮겨 그릴 때의 바탕)."""
    from fogmap.count import count_file
    from fogmap.flow import flow, render
    events = [ev for _, ev, _ in load(EX / "C1.jsonl") if ev]
    drops = [ev for ev in events if ev["step"] == "filter" and ev["result"] == "drop"]
    assert drops
    page = render(flow("t", None, [{"id": "C1"}], [{"run": "example-C1", "cell": "C1", "events": events,
                                                   "count": count_file(EX / "C1.jsonl")}], "기록 파일"))
    for ev in drops:
        assert f'<span class="l" data-label>{ev["reason"]}</span>' in page
    no = copy.deepcopy(events)
    for ev in no:
        if ev["step"] == "filter" and ev["result"] == "drop":
            del ev["reason"]
    page = render(flow("t", None, [{"id": "C1"}], [{"run": "example-C1", "cell": "C1", "events": no,
                                                   "count": count_file(EX / "C1.jsonl")}], "기록 파일"))
    out = page.split('<ol class="ls out">')
    assert sum(part.split("</ol>")[0].count("이유 기록 없음") for part in out[1:]) >= len(drops)


def _drop_reason(step, result):
    """예시 기록에서 (step, result) 사건의 이유를 지운 사건 목록과 지운 수."""
    e, n = copy.deepcopy(_events()), 0
    k = next(i for i, ev in enumerate(e) if ev["step"] == "human")
    e[k:k] = [_ev("scope", "written", plan=dict(e[0]["plan"], stop_rule="새 기준"), reason="바꿈"),
              _ev("human", "scope-unconfirmed", reason="사람 없음"), _ev("skip", "skipped", item=2, reason="예산 끝"),
              _ev("pick", "picked", item=1, reason="고름"), _ev("pick", "unpicked", item=1, reason="뺌")]
    for ev in e[1:]:
        if (ev["step"], ev["result"]) == (step, result):
            n += ev.pop("reason", None) is not None
    assert n
    return renumber(e)


@pytest.mark.parametrize("step,result", [("filter", "drop"), ("rescue", "rescued"), ("stop", "stopped"), ("pick", "picked"),
                                         ("pick", "unpicked"), ("skip", "skipped"), ("human", "scope-unconfirmed"), ("scope", "written")])
def test_missing_required_reason_is_refused_at_both_entries(tmp_path, capsys, step, result):
    """실제 입구(검토 1/2 지적 4): 이유가 꼭 있어야 하는 사건에 이유가 없으면 파일은 화면을 만들지 않고, DB는 넣지 않음."""
    from test_project_db import make_db
    f, out = tmp_path / "x.jsonl", tmp_path / "f.html"
    dump(_drop_reason(step, result), f)
    assert flow_main([str(cells_for(tmp_path, {"C1": ["t"]})), str(out), str(f)]) == 1
    assert "E_NO_REASON" in capsys.readouterr().out and not out.exists()
    with pytest.raises(db.DbError, match="E_NO_REASON"):
        make_db(tmp_path, [(f, 1, "C1")])
    assert db.main(["flow", str(tmp_path / "안개.db"), "--project", "1", str(out)]) == 0       # 넣지 않았으므로 조사 없음
    assert "조사 안 함" in out.read_text(encoding="utf-8") and '<li class="e">' not in out.read_text(encoding="utf-8")


def test_optional_missing_reason_is_shown_at_both_entries(tmp_path):
    """이유가 없어도 받는 사건(판정, 표본, 사람 확인, 추가 지시)은 파일·DB 화면 모두 그 줄에 '이유 기록 없음'."""
    from test_project_db import make_db
    e = copy.deepcopy(_events())                       # 판정·표본·사람 확인에 이유 칸이 없는 기록
    k = next(n for n, ev in enumerate(e) if ev["step"] == "human")
    e[k:k] = [_ev("directive", "add-query", value="새 검색어", by="human:t"),
              _ev("scope", "written", plan=dict(e[0]["plan"], queries=["새 검색어"]), reason="지시 받음", by="human:t")]
    optional = ("judge", "sample", "human", "directive")
    assert not any("reason" in ev for ev in e if ev["step"] in optional)
    f, out, dout = tmp_path / "x.jsonl", tmp_path / "f.html", tmp_path / "d.html"
    dump(renumber(e), f)
    assert flow_main([str(cells_for(tmp_path, {"C1": ["t"]})), str(out), str(f)]) == 0
    assert db.main(["flow", str(make_db(tmp_path, [(f, 1, "C1")])), "--project", "1", str(dout)]) == 0
    for page in (out.read_text(encoding="utf-8"), dout.read_text(encoding="utf-8")):
        lines = [x.split("</li>\n")[0] for x in page.split('<li class="e">')[1:]]
        assert len(lines) == len(e)
        for ev, line in zip([ev for s in segments(e) for ev in _shown_order(s)], lines):
            if ev["step"] in optional:
                assert '이유 <span class="nr">이유 기록 없음</span>' in line, ev


def _shown_order(s):
    """토막 목록이 화면에 나오는 차례(남은 것 먼저, 빠진 것 뒤)."""
    rows = [{"step": s["step"], "result": i["result"], "useful": i["extra"].get("useful")} for i in s["items"]]
    keep = KEPT.get(s["step"], lambda ev: True)
    return [x for x in rows if keep(x)] + [x for x in rows if not keep(x)]


def test_scope_stage_null_is_refused_and_absent_is_one(tmp_path, capsys):
    """범위 단계: 칸이 없으면 1(파일·DB 같은 그림), null로 적으면 파일·DB 모두 안 받음(1로 바꿔 보이지 않음)."""
    from test_project_db import make_db
    e = _events()
    absent = {k: v for k, v in e[0]["plan"].items() if k != "scope_stage"}
    f, out, js, djs = (tmp_path / n for n in ("x.jsonl", "f.html", "f.json", "d.json"))
    cells = str(cells_for(tmp_path, {"C1": ["t"]}))
    e[0]["plan"] = absent
    dump(e, f)
    assert flow_main([cells, str(out), str(f), "--json", str(js)]) == 0
    assert db.main(["flow", str(make_db(tmp_path, [(f, 1, "C1")])), "--project", "1", str(tmp_path / "d.html"), "--json", str(djs)]) == 0
    a, b = [runs_of(json.loads(x.read_text(encoding="utf-8")))[0]["segments"] for x in (js, djs)]
    assert a == b and [c["after"] for c in a[0]["items"][0]["changes"] if c["key"] == "scope_stage"] == [1]
    e[0]["plan"] = dict(absent, scope_stage=None)
    dump(e, f)
    out.unlink()
    capsys.readouterr()
    assert flow_main([cells, str(out), str(f)]) == 1
    assert "scope_stage" in capsys.readouterr().out and not out.exists()
    with pytest.raises(db.DbError, match="scope_stage"):
        make_db(tmp_path, [(f, 1, "C1")], name="null.db")


def test_queries_view(tmp_path, capsys):
    """검색어마다 낸 후보와 남은 것. 남은 것 = 그 검색어 후보 가운데 지금 버림 아님(count.dropped_now)."""
    from fogmap.count import dropped_now
    events = [x for _, x, _ in load(EX / "C1.jsonl")]
    qs = {}
    for ev in events:
        if ev["step"] == "collect":
            ev["query"] = "검색어 가" if ev["item"] % 2 else "검색어 나"
            qs.setdefault(ev["query"], []).append(ev["item"])
    f = tmp_path / "q.jsonl"
    dump(events, f)
    page, t = make(tmp_path, cells=cells_for(tmp_path, {"C1": ["example-C1"]}), paths=[f])
    q = runs_of(t)[0]["queries"]
    dropped = {i for i, _, _ in dropped_now(events)}
    assert q["recorded"] is True
    assert {r["query"]: (r["candidates"], r["left"]) for r in q["rows"]} == \
        {k: (len(v), len([i for i in v if i not in dropped])) for k, v in qs.items()}
    assert "검색어 가" in page and "검색어 기록 없음: " not in page
    assert_screen_from_json(page, t)
    page, t = make(tmp_path)                                                       # 예시 기록에는 검색어 칸이 없음
    assert all(not r["queries"]["recorded"] for r in runs_of(t)) and "검색어 기록 없음: " in page


def test_tree_links(tmp_path, capsys):
    """--tree를 주면 항목마다 나무의 그 항목 주소로. 나무 화면은 그 주소의 조사·항목을 찾아 펼침."""
    from fogmap.tree import main as tree_main
    out, tr = tmp_path / "f.html", tmp_path / "t.html"
    assert flow_main([str(CELLS), str(out), str(EX), "--tree", "t.html"]) == 0
    assert tree_main([str(CELLS), str(tr), str(EX)]) == 0
    page, tree = out.read_text(encoding="utf-8"), tr.read_text(encoding="utf-8")
    links = set(re.findall(r'<a class="in" href="([^"]+)"', page))
    assert "t.html#run=example-C1&amp;item=1" in links
    for href in links:
        m = re.fullmatch(r"t\.html#run=([^&]+)&amp;item=(\d+)", href)
        assert m, href
        assert f'data-runname="{m.group(1)}" data-item="{m.group(2)}"' in tree
    assert "hashchange" in tree
    page, _ = make(tmp_path)
    assert '<a class="in"' not in page and '<span class="in">' in page


BAD_TREES = ["javascript:alert(1)", "JavaScript:alert(1)", "java\nscript:alert(1)", " javascript:alert(1)", "\x01javascript:alert(1)",
             "data:text/html,x", "file:///C:/x.html", "https://example.org/t.html", "//example.org/t.html", "\\\\example.org\\t.html",
             "/\\example.org", "/t.html", "C:\\t.html", "t.html#run=x", ""]


@pytest.mark.parametrize("tree", BAD_TREES)
def test_tree_must_be_relative(tmp_path, capsys, tree):
    """--tree는 상대 주소만(검토 1/2 지적 1). 파일·DB 두 입구 모두 거부하고 화면을 만들지 않음."""
    from test_project_db import example_db
    out = tmp_path / "f.html"
    assert flow_main([str(CELLS), str(out), str(EX), f"--tree={tree}"]) == 1
    assert "상대 주소" in capsys.readouterr().out and not out.exists()
    assert db.main(["flow", str(example_db(tmp_path)), "--project", "1", str(out), f"--tree={tree}"]) == 1
    assert "상대 주소" in capsys.readouterr().err and not out.exists()


@pytest.mark.parametrize("tree", ["t.html", "./t.html", "../나무/t 1.html", "a/b:c.html", "t.html?v=1"])
def test_relative_tree_is_accepted(tmp_path, tree):
    out = tmp_path / "f.html"
    assert flow_main([str(CELLS), str(out), str(EX), "--tree", tree]) == 0
    assert f'href="{tree}#run=example-C1&amp;item=1"' in out.read_text(encoding="utf-8")


def test_not_picked_reason_is_not_judge_reason(tmp_path):
    """판정 이유와 고르지 않은 이유를 따로(검토 1/2 지적 2). 안 고른 근거가 기록에 없으면 '이유 기록 없음', 고름을 뺀 이유는
    그 뒤 다시 판정해도 남음. 항목 1: 쓸모 있음, 고른 적 없음 / 3: 고름 → 뺌 → 다시 판정 / 5: 고름."""
    e = [ev for ev in copy.deepcopy(_events()) if not (ev["step"] == "judge" and ev["item"] != 1)]
    next(ev for ev in e if ev["step"] == "judge")["reason"] = "판정이유하나"
    k = next(n for n, ev in enumerate(e) if ev["step"] == "human")
    e[k:k] = [_ev("judge", "B", item=3, useful=True, reason="판정이유둘"), _ev("pick", "picked", item=3, reason="고른이유"),
              _ev("pick", "unpicked", item=3, reason="뺀이유"), _ev("judge", "A", item=3, useful=True, reason="다시판정이유"),
              _ev("pick", "picked", item=5, reason="고른이유")]
    f = tmp_path / "n.jsonl"
    dump(renumber(e), f)
    page, t = make(tmp_path, cells=cells_for(tmp_path, {"C1": ["t"]}), paths=[f])
    assert runs_of(t)[0]["not_picked"] == [
        {"item": 1, "name": "a", "judge": {"useful": True, "result": "A", "reason": "판정이유하나"}, "not_picked": None},
        {"item": 3, "name": "c", "judge": {"useful": True, "result": "A", "reason": "다시판정이유"},
         "not_picked": {"kind": "unpicked", "reason": "뺀이유"}}]
    box = page.split("읽었으나 고르지 않은 것과 이유</summary>")[1].split("</details>")[0]
    one, three = [re.sub(r"<[^>]+>", "", x) for x in box.split("<li>")[1:]]
    assert "판정 이유 판정이유하나" in one and "고르지 않은 이유 이유 기록 없음" in one
    assert "판정 이유 다시판정이유" in three and "고르지 않은 이유 고름 뺌, 뺀이유" in three


def test_scope_change_shows_before_after(tmp_path):
    e = copy.deepcopy(_events())
    plan = dict(e[0]["plan"], sources=e[0]["plan"]["sources"] + ["새 볼 곳"])
    e.insert(3, {"seq": 0, "run": "t", "step": "scope", "result": "written", "by": "ai:x", "source": "x", "at": e[0]["at"],
                 "reason": "볼 곳 더함", "plan": plan})
    segs = segments(renumber(e))
    second = [it for s in segs if s["step"] == "scope" for it in s["items"]][1]
    assert second["first"] is False
    assert [(c["key"], c["before"], c["after"]) for c in second["changes"]] == \
        [("sources", e[0]["plan"]["sources"], plan["sources"])]


def test_human_and_directive_show_before_after(tmp_path):
    """사람 확인·추가 지시마다 앞 값 → 적용 결과(검토 1/2 지적 3), 기록에 없는 값은 '기록 없음'. 파일과 DB가 같음.
    범위안 1(A, B) … 지시(C 더하기, B 빼기) → 범위안 2(A, C) → 사람 확인 → 사람 고침 → 범위안 3(멈춤 기준) → 사람 말(뒤에 범위안 없음)."""
    e = copy.deepcopy(_events())
    p1 = e[0]["plan"]
    p2 = dict(p1, sources=["분류 A", "분류 C"], excluded_on_purpose=["분류 B"])
    p3 = dict(p2, stop_rule="예산 끝")
    k = next(n for n, ev in enumerate(e) if ev["step"] == "human")
    e[k:k] = [_ev("directive", "add-source", value="분류 C", by="human:t"), _ev("directive", "drop-source", value="분류 B", by="human:t"),
              _ev("scope", "written", plan=p2, reason="지시 받음"), _ev("human", "scope-confirmed", by="human:t"),
              _ev("human", "fix-scope", by="human:t", reason="멈춤 기준 바꾸기"), _ev("scope", "written", plan=p3, reason="사람 고침"),
              _ev("human", "scope-confirmed", by="human:t")]
    f = tmp_path / "h.jsonl"
    dump(renumber(e), f)
    s1, s2, s3 = [ev["seq"] for ev in e if ev["step"] == "scope"]
    page, t = make(tmp_path, cells=cells_for(tmp_path, {"C1": ["t"]}), paths=[f])
    r = runs_of(t)[0]
    add, drop = [i["effect"] for s in r["segments"] if s["step"] == "directive" for i in s["items"]]
    sources = {"key": "sources", "name": "볼 곳", "before": ["분류 A", "분류 B"], "after": ["분류 A", "분류 C"]}
    assert add == {"before_seq": s1, "after_seq": s2, "taken": True, "changes": [sources]}
    assert drop == {"before_seq": s1, "after_seq": s2, "taken": True, "changes": [
        sources, {"key": "excluded_on_purpose", "name": "일부러 뺀 볼 곳", "before": None, "after": ["분류 B"]}]}
    confirm, fix, confirm3, also = [i["effect"] for s in r["segments"] if s["step"] == "human" for i in s["items"]]
    stop = {"key": "stop_rule", "name": "멈춤 기준", "before": p1["stop_rule"], "after": "예산 끝"}
    assert confirm == {"before_seq": s2, "after_seq": s3, "changes": [stop],
                       "checked": {"first": False, "changes": drop["changes"]}}
    assert fix == {"before_seq": s2, "after_seq": s3, "changes": [stop], "checked": None}
    assert confirm3 == {"before_seq": s3, "after_seq": None, "changes": [], "checked": {"first": False, "changes": [stop]}}
    assert also == {"before_seq": s3, "after_seq": None, "changes": [], "checked": None}
    text = [re.sub(r"<[^>]+>", "", x) for x in page.split('<li class="e">')]
    assert any("볼 곳 더하기: 분류 C" in x and "볼 곳: 분류 A, 분류 B → 분류 A, 분류 C" in x and "적용됨" in x for x in text)
    assert any("볼 곳 빼기: 분류 B" in x and "일부러 뺀 볼 곳: 기록 없음 → 분류 B" in x for x in text)
    assert any("fix-scope" in x and f"멈춤 기준: {p1['stop_rule']} → 예산 끝" in x for x in text)
    assert any("이것도 있잖아" in x and "뒤에 바뀐 값 기록 없음" in x for x in text)
    assert_screen_from_json(page, t)
    from test_project_db import make_db
    js = tmp_path / "db.json"
    assert db.main(["flow", str(make_db(tmp_path, [(f, 1, "C1")])), "--project", "1", str(tmp_path / "d.html"), "--json", str(js)]) == 0
    assert runs_of(json.loads(js.read_text(encoding="utf-8")))[0]["segments"] == r["segments"]


def test_directive_without_earlier_plan_says_no_record(tmp_path):
    """새 조사 맨 앞의 지시는 앞 범위안이 이 기록에 없음: 앞 값 None, 화면에 '기록 없음'(지어내지 않음)."""
    page, t = make(tmp_path, cells=EXD / "cells.json", paths=[EXD / "C1-again.jsonl"])
    items = runs_of(t)[0]["segments"][0]["items"]
    assert [(i["effect"]["before_seq"], i["effect"]["after_seq"], i["effect"]["taken"]) for i in items] == [(None, 5, True)] * 4
    assert all(c["before"] is None and c["after"] for i in items for c in i["effect"]["changes"])
    first = re.sub(r"<[^>]+>", "", page.split('<li class="e">')[1])
    assert "앞 범위안 기록 없음" in first and "볼 곳: 기록 없음 → 분류 A, 분류 C" in first


def test_many_items_and_bad_text(tmp_path, capsys):
    """항목 500개 기록도 그려지고 펼칠 목록에 모두 있음. 이름·검색어·출처 속 글이 화면을 깨지 않음."""
    from fogmap.record import Builder
    bad = '"><script>alert(1)</script>'
    b = Builder("big")
    b.add("scope", "written", "human:t", "https://example.org/", "2026-12-15",
          plan={"purpose": "p", "sources": ["S"], "verify_lists": [], "stop_rule": "s", "unexplored": []})
    for i in range(1, 501):
        b.add("collect", "candidate", "rule:t", f"https://example.org/{i}?q={bad}", "2026-12-15", item=i, name=f"n{bad}",
              **{"from": ["S"]}, query=f"q{i % 7}{bad}")
    for i in range(1, 501):
        if i % 3:
            b.add("filter", "pass", "rule:t", "https://example.org/", "2026-12-15", item=i, stage=1)
        else:
            b.add("filter", "drop", "rule:t", "https://example.org/", "2026-12-15", item=i, stage=1, reason=bad)
    b.add("stop", "stopped", "rule:t", "https://example.org/", "2026-12-15", reason="끝")
    f = tmp_path / "big.jsonl"
    dump(b.events, f)
    page, t = make(tmp_path, cells=cells_for(tmp_path, {"C1": ["big"]}), paths=[f])
    r = runs_of(t)[0]
    assert_items_match(r, b.events)
    assert _li_count(page) == len(b.events)
    assert r["segments"][2]["io"] == {"in": 500, "kept": 334, "out": 166}
    assert "<script>" not in page and "&lt;script&gt;" in page
    assert_screen_from_json(page, t)
