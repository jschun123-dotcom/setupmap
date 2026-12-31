"""도구별 나란히 보기(fogmap.compare)의 계약(이슈 #98).

- 도구별 남긴 것 표: 기록에 없으면 "기록 없음". 화면 숫자는 모두 JSON 값
- 조사 중에 버린 것과 따져 보고 고르지 않은 것을 나눠 셈(이슈 #101)
- 우리 조사 기록은 옮기지 않고 그대로, 실행이 아직 없는 도구는 빼지 않고 "실행 기록 없음"
- 도구마다 조사 순서도와 출처 나무가 한 장에 들어 있음, 바깥 자원 없음
"""
import html
import json
import re
from pathlib import Path

import pytest

from fogmap.compare import CompareError, build, compare, left, main, read_usage, render
from fogmap.convert.__main__ import main as convert_main
from fogmap.record import dump
from test_convert import state

ROOT = Path(__file__).resolve().parents[1]
ISS = {"title": "우주정거장", "tools": [
    {"name": "Claude", "kind": "claude", "path": "eval/runs/iss/claude-noskill"},
    {"name": "Codex", "kind": "codex", "path": "eval/runs/iss/codex"},
    {"name": "우리", "kind": "record", "path": "eval/runs/iss/B-skill/record.jsonl"},
    {"name": "아직", "kind": "scholar", "path": "incoming/없음"}]}


def test_kept_table():
    r, records = compare(ISS, [str(ROOT)])
    kept = {t["name"]: t.get("kept") for t in r["tools"]}
    base = {"queries": True, "candidates": False, "drop_reasons": False, "read": True, "pick_reasons": True, "not_picked": False}
    assert kept["Claude"] == base and kept["Codex"] == {**base, "read": False}      # Codex는 열기 성공 여부를 남기지 않음
    assert kept["우리"] == {"queries": False, "candidates": True, "drop_reasons": True, "read": True, "pick_reasons": False, "not_picked": True}
    assert kept["아직"] is None and r["tools"][3]["missing"] == ["incoming/없음"]
    n = r["tools"][1]["numbers"]
    assert (n["searches"], n["opened"], n["picked"], n["picked_unread"]) == (5, 6, 31, 31)
    assert (n["read"], n["opened_unknown"]) == (0, 6)
    assert "연 시도만 있음</td>" in render(r)
    n = r["tools"][0]["numbers"]                                   # 답에 "연 곳: 주소" 5, "요약본으로 읽음" 1, 일부를 못 읽었다는 줄 1, 실패 1
    assert (n["opened"], n["read"], n["opened_unknown"], n["conflicts"]) == (8, 6, 1, 0)
    assert r["tools"][2]["numbers"]["searches"] is None          # 우리 기록에는 검색 횟수가 없음
    assert len(records) == 2                                      # 옮긴 것만


def test_answer_candidates_are_apart_from_dropped():
    """은하 Codex: 답의 후보 표 5·5·3줄은 조사 중에 버린 것이 아니라 고르지 않은 것."""
    r, _ = compare({"tools": [{"name": "c", "kind": "codex", "path": "eval/runs/galaxy/codex"}]}, [str(ROOT)])
    n = r["tools"][0]["numbers"]
    assert (n["dropped"], n["drop_reasons"], n["not_picked"]) == (0, 0, 5 + 5 + 3)


@pytest.mark.parametrize("task, searches, queries", [("iss", 35, 32), ("dalmeong", 41, 39), ("galaxy", 21, 12)])
def test_citation_chase_is_not_a_query(task, searches, queries):
    """보관한 scholar 실행: 우주정거장과 은하에 인용 따라가기가 한 번씩."""
    r, _ = compare({"tools": [{"name": "s", "kind": "scholar", "path": f"eval/runs/{task}/scholar-deep-research"}]}, [str(ROOT)])
    n = r["tools"][0]["numbers"]
    assert (n["searches"], n["queries"]) == (searches, queries)


def test_native_not_picked_and_undecided():
    """우리 기록: 읽고 쓸모없다고 판정한 것(나중 판정이 이김)과 골랐다가 뺀 것은 고르지 않은 것. 안 읽기로 한 것과 쓸모 있으나 고르지 않은 것은 이유 없이 남은 것."""
    def ev(step, result, item, **kw):
        return {"step": step, "result": result, "item": item, "source": f"https://a.org/{item}", **kw}
    events = [ev("collect", "candidate", i, name=str(i), **{"from": ["목록"]}) for i in range(1, 8)]
    events += [ev("filter", "drop", 1, stage=2, reason="주제 밖")] + [ev("filter", "pass", i, stage=1) for i in range(2, 8)]
    events += [ev("skip", "skipped", 2, reason="예산 끝")] + [ev("read", "read", i) for i in (3, 4, 5, 6)] + [ev("read", "open-failed", 7)]
    events += [ev("judge", "쓸모 없음", i, useful=False, reason="너무 큼") for i in (3, 4)] + [ev("judge", "쓸모 있음", i, useful=True, reason="맞음") for i in (4, 5, 6)]
    events += [ev("pick", "picked", i, reason="씀") for i in (5, 6)] + [ev("pick", "unpicked", 6, reason="대안이 나음")]
    count = {"picks": {"count": 1, "items": [{"item": 5, "reason": "씀"}]}}
    n = left([(events, count)], True)["numbers"]
    assert (n["dropped"], n["not_picked"], n["picked"], n["undecided"]) == (1, 2, 1, 3)       # 버림 1, 고르지 않음 3·6, 고름 5, 남음 2·4·7
    assert (n["opened"], n["opened_ok"]) == (5, 4)


def test_unselected_papers_are_not_counted_as_dropped(tmp_path):
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "research_state.json").write_text(json.dumps(state(), ensure_ascii=False), encoding="utf-8")
    r, _ = compare({"tools": [{"name": "a", "kind": "scholar", "path": "s"}]}, [str(tmp_path)])
    n, kept = r["tools"][0]["numbers"], r["tools"][0]["kept"]
    assert (n["searches"], n["queries"]) == (2, 1)                # 인용 따라가기(seeds=1)는 검색으로 세지만 검색어가 아님
    assert (n["candidates"], n["dropped"], n["drop_reasons"], n["no_fate"], n["undecided"]) == (3, 0, 0, 1, 3) and not kept["drop_reasons"]


def test_page_numbers_come_from_json():
    r, _ = compare(ISS, [str(ROOT)])
    page = render(r)
    top = page[:page.index('<script type="application/json"')]
    nums = re.findall(r'data-num="([^"]*)"[^>]*>([^<]*)<', top)
    assert len(nums) > 30
    for path, shown in nums:
        v = r
        for k in json.loads(html.unescape(path)):
            v = v[k]
        assert str(v) == shown
    assert top.count("실행 기록 없음") == len(re.findall(r"<tr", top)) - 1        # 빈 도구도 줄마다 드러남
    assert "기록 없음</td>" in top


def test_page_holds_flow_and_tree_of_every_tool():
    r, _ = compare(ISS, [str(ROOT)])
    page = render(r)
    frames = json.loads(re.search(r'id="frames">(.*?)</script>', page, re.S).group(1))
    assert sorted(frames) == ["0", "1", "2"]
    assert all("조사 순서도" in f["flow"] and "출처 나무" in f["tree"] for f in frames.values())
    assert not re.search(r'<(?:script|link|img|iframe)[^>]+(?:src|href)=', page)


def test_names_are_escaped(tmp_path):
    spec = {"tools": [{**ISS["tools"][1], "name": "</script><b>x"}]}
    page = render(compare(spec, [str(ROOT)])[0])
    assert "</script><b>x" not in page


def test_native_record_with_problem_is_shown_not_hidden(tmp_path, events):
    del events[3]["by"]
    dump(events, tmp_path / "r.jsonl")
    r, _ = compare({"tools": [{"name": "a", "kind": "record", "path": "r.jsonl"}]}, [str(tmp_path)])
    assert r["tools"][0]["problems"] == {"E_BY": 1}


def test_usage_log(tmp_path):
    p = tmp_path / "usage.log"
    p.write_text("t\tsearch\tok\ta\nt\tsearch-confirm\tok\ta\nt\topen\tok\thttps://a\nt\topen-deep\tok\thttps://a\n", encoding="utf-8")
    assert read_usage(p) == {"searches": 2, "opened": 1}


@pytest.mark.parametrize("spec", [{}, {"tools": [{"name": "a", "kind": "모름", "path": "x"}]}, {"tools": [{"name": "a", "kind": "codex"}]},
                                  {"tools": [ISS["tools"][1], ISS["tools"][1]]}])
def test_bad_spec(spec):
    with pytest.raises(CompareError):
        compare(spec, [str(ROOT)])


def test_command_writes_page_json_and_records(tmp_path):
    spec = tmp_path / "s.json"
    spec.write_text(json.dumps(ISS, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "o" / "page.html"
    assert main([str(spec), str(out), "--base", str(ROOT), "--json", str(tmp_path / "o" / "r.json"), "--records", str(tmp_path / "rec")]) == 0
    assert out.exists() and len(json.loads((tmp_path / "o" / "r.json").read_text(encoding="utf-8"))["tools"]) == 4
    assert sorted(p.name for p in (tmp_path / "rec").iterdir()) == ["iss-claude-noskill.jsonl", "iss-codex.jsonl"]


def codex_copy(root, name):
    """실제 Codex 실행 폴더의 사본(원본을 덮지 않나 보려고)."""
    d = root / name / "codex"
    d.mkdir(parents=True)
    for f in (ROOT / "eval" / "runs" / "iss" / "codex").iterdir():
        (d / f.name).write_bytes(f.read_bytes())
    return d


def snapshot(root):
    return {str(p): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("out, extra", [
    ("a/codex/found.md", []), ("a/codex/new.html", []), ("A/CODEX/FOUND.MD", []), ("r.jsonl", []), ("usage.log", []), ("s.json", []),
    ("p.html", ["--json", "a/codex/run.json"]), ("p.html", ["--json", "p.html"]), ("p.html", ["--json", "x/../P.html"]),
    ("p.html", ["--records", "a/codex"]), ("rec/a-codex.jsonl", ["--records", "rec"])])
def test_outputs_never_overwrite_inputs_or_each_other(tmp_path, events, out, extra, capsys):
    codex_copy(tmp_path, "a")
    dump(events, tmp_path / "r.jsonl")
    (tmp_path / "usage.log").write_text("t\tsearch\tok\ta\n", encoding="utf-8")
    (tmp_path / "s.json").write_text(json.dumps({"tools": [{"name": "c", "kind": "codex", "path": "a/codex"},
                                                           {"name": "r", "kind": "record", "path": "r.jsonl", "usage": "usage.log"}]}), encoding="utf-8")
    before = snapshot(tmp_path)
    args = [x if x.startswith("--") else str(tmp_path / x) for x in extra]
    assert main([str(tmp_path / "s.json"), str(tmp_path / out), "--base", str(tmp_path), *args]) == 1
    assert snapshot(tmp_path) == before and "만들" in capsys.readouterr().err


@pytest.mark.parametrize("runs", [("same", "same"), ("가 나", "가_나"), ("Run", "run")])
def test_same_record_file_name_is_refused(tmp_path, runs, capsys):
    """서로 다른 도구의 조사 이름이 같은 파일 이름이 되면 앞 기록을 덮지 않고 멈춤."""
    tools = [{"name": n, "kind": "codex", "path": f"{n}/codex", "run": r} for n, r in zip("ab", runs)]
    codex_copy(tmp_path, "a"), codex_copy(tmp_path, "b")
    (tmp_path / "s.json").write_text(json.dumps({"tools": tools}), encoding="utf-8")
    assert main([str(tmp_path / "s.json"), str(tmp_path / "p.html"), "--base", str(tmp_path), "--records", str(tmp_path / "rec")]) == 1
    assert not (tmp_path / "rec").exists() and not (tmp_path / "p.html").exists()


@pytest.mark.parametrize("out", ["found.md", "run.json", "new.jsonl"])
def test_convert_does_not_write_into_input_folder(tmp_path, out):
    d = codex_copy(tmp_path, "a")
    before = snapshot(tmp_path)
    assert convert_main(["codex", str(d), str(d / out)]) == 1 and snapshot(tmp_path) == before


@pytest.mark.parametrize("task", ["iss", "dalmeong", "galaxy"])
def test_committed_specs(task, tmp_path):
    """저장소의 견줌 파일: 저장소만으로 모두 찾아서 보임(없는 것은 아직 병합 안 된 둘째 판뿐)."""
    r = build(ROOT / "eval" / "compare" / f"{task}.json", tmp_path / "p.html", [str(ROOT)])
    shown = [t["name"] for t in r["tools"] if not t["missing"]]
    assert {t["name"] for t in r["tools"]} - set(shown) <= {"우리 스킬 둘째 판"}
    assert {"Claude(스킬 없음)", "Codex 웹 검색", "scholar-deep-research", "deep-research", "recursive-research"} <= set(shown) and any(n.startswith("우리 스킬 첫째 판") for n in shown)
