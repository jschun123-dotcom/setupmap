"""채점표 계약(결정 026, 이슈 #107): 점수 파일 형식, 도메인 → 프로젝트 → 도구(판마다) 표, 수는 점수 파일과 실행 기록 그대로."""

import copy
import json
import re
from pathlib import Path

import pytest

from fogmap import autonomy as au, kept, scoreboard as sb

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "research" / "기존서비스_비교_2026-12-16.md"
# 총괄이 이슈 #107에 준 예시 그대로
EXAMPLE = {
    "task": "iss", "task_name": "우주정거장 3D 추적", "domain": "우주", "project_kind": "양", "made_by": "AI 전 사람 작업", "first_public": "2022",
    "split": "다듬기용", "leaked_runs_note": None, "run": "skill-v3", "tool": "우리 스킬", "version": "v3",
    "answer_total": {"all": 11, "general": None, "domain": None}, "hit_strict": {"all": 3, "general": None, "domain": None},
    "hit_loose": {"all": 3, "general": None, "domain": None}, "scorer": "총괄", "scored_at": "2026-12-16",
    "basis": "한 벌(고른 것) 기준. 지시가 한 벌을 따로 묻지 않은 과제(우주정거장·달멍)는 답 전체"}


def n(total, general=None, domain=None):
    return {"all": total, "general": general, "domain": domain}


def score(**kw):
    return {**copy.deepcopy(EXAMPLE), **kw}


def put(folder, *scores):
    for s in scores:
        p = folder / s["task"] / f"{s['run']}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    return str(folder)


def made(tmp_path, *scores):
    b, loaded, _ = sb.build(put(tmp_path / "scores", *scores), str(ROOT / "eval" / "compare"), [str(ROOT)])
    return b, sb.markdown(b, loaded), sb.page(b, loaded)


def row(md, word):
    line = next(x for x in md.splitlines() if x.startswith("| ") and word in x.split(" | ")[0])
    return [c.strip().split("<br>") for c in line.strip("| ").split(" | ")]


def test_example_of_lead_is_read(tmp_path):
    b, md, html = made(tmp_path, EXAMPLE)
    assert b["columns"] == ["우리 스킬 v3"]
    card, cell = row(md, "우주정거장")
    assert card == ["우주", "우주정거장 3D 추적", "종류 양 · 정답 11", "만든 방법 AI 전 사람 작업", "처음 공개 2022 · 다듬기용", "새었나 –"]
    assert cell == ["3/11 (27%)", "범용 – · 고유 –", "느슨 3/11", "과정 –", "검색 – · 연 곳 – · 시간 –", "토큰 –",
                    "확인 요청 –", "확인 없이 놓침 –"]        # skill-v3 폴더가 없어 과정·확인 요청은 없음
    for x in card + cell:
        assert f"<p>{x}</p>" in html


@pytest.mark.parametrize("change, word", [
    ({"hit_strict": n(12)}, "정답 수보다 많음"), ({"hit_loose": n(2)}, "느슨하게"), ({"hit_strict": n(3, 1, 1)}, "범용과 고유"), ({"hit_strict": n(3, 3)}, "범용과 고유"),
    ({"hit_strict": n(None)}, "정수"), ({"hit_strict": n(True)}, "정수"), ({"hit_strict": n("3")}, "정수"), ({"hit_strict": 3}, "세 칸"), ({"answer_total": n(0)}, "정답 수가 0"),
    ({"made_by": "모름"}, "made_by"), ({"split": "dev"}, "split"), ({"split": "dev(다듬기용)"}, "split"), ({"split": "다듬기용(정답 이름)"}, "split"), ({"made_by": "미확인(정답 이름)"}, "made_by"),
    ({"hit_strict": n(3, 2, 1), "hit_loose": n(4, 1, 3)}, "느슨하게.*범용"), ({"hit_strict": n(3, 1, 2), "hit_loose": n(4, 3, 1)}, "느슨하게.*고유"),
    ({"version": None}, "판"), ({"version": "3"}, "판"), ({"version": "v3 "}, "판"), ({"version": "v3(정답 이름)"}, "판"), ({"scored_at": "어제"}, "scored_at"), ({"scorer": ""}, "scorer"), ({"tool": None}, "tool"),
    ({"missed": ["정답 이름"]}, "모르는 것"), ({"run": "다른이름"}, None)])
def test_wrong_score_file_is_refused(tmp_path, change, word):
    s = score(**change)
    p = tmp_path / "iss" / "skill-v3.json"
    p.parent.mkdir()
    p.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(sb.ScoreError, match=word or "파일 자리"):
        sb.load_scores(str(tmp_path))


def test_note_is_optional_and_shown(tmp_path):
    _, md, html = made(tmp_path, score(note="이 PC 저장소 안 세션"))
    assert "- 덧붙임: 이 PC 저장소 안 세션: iss/skill-v3" in md and "이 PC 저장소 안 세션" in html
    made(tmp_path, score(split="다듬기용(결정 026부터 스킬 고치기에 안 씀)"))
    with pytest.raises(sb.ScoreError, match="note"):
        sb.load_scores(put(tmp_path / "x", score(note=3)))


@pytest.mark.parametrize("field", ["note", "basis", "leaked_runs_note"])
def test_free_text_is_refused_without_repeating_it(tmp_path, field):
    """설명 칸의 자유 글(정답 항목 이름일 수 있음)은 문서·화면은 물론 오류 글에도 나오지 않음. 허용 문구 뒤에 붙여도 거부."""
    for text in ("비밀정답이름", sb.NOTES[field][0] + " 비밀정답이름"):
        with pytest.raises(sb.ScoreError, match=field) as e:
            sb.load_scores(put(tmp_path, score(**{field: text})))
        assert "비밀정답이름" not in str(e.value)


def test_missing_field_is_refused(tmp_path):
    s = score()
    del s["split"]
    with pytest.raises(sb.ScoreError, match="빠진 것 .*split"):
        sb.load_scores(put(tmp_path, s))


def test_same_task_must_have_same_card(tmp_path):
    with pytest.raises(sb.ScoreError, match="과제 정보가 다름.*answer_total"):
        sb.load_scores(put(tmp_path, score(), score(run="codex", tool="Codex", version=None, answer_total=n(12))))


def test_rows_columns_and_totals(tmp_path):
    """도메인마다 묶고, 우리 것은 판 차례로 앞에(v10이 v2 뒤), 채점 안 한 칸은 "–", 합계는 채점된 과제만."""
    bio = {"task": "rnaseq", "task_name": "RNA", "domain": "생명과학", "answer_total": n(20)}
    b, md, html = made(tmp_path, score(), score(run="a", tool="Codex", version=None, hit_strict=n(2), hit_loose=None), score(run="b", version="v10", hit_strict=n(1)),
                       score(run="c", version="v2", hit_strict=n(0)), score(**bio, run="a", tool="Codex", version=None, hit_strict=n(8), hit_loose=n(9)))
    assert b["columns"] == ["우리 스킬 v2", "우리 스킬 v3", "우리 스킬 v10", "Codex"]
    assert [d["name"] for d in b["domains"]] == ["생명과학", "우주"]
    assert row(md, "RNA")[1:4] == [["–"]] * 3 and row(md, "RNA")[4][0] == "8/20 (40%)"
    assert row(md, "우주정거장")[4][2] == "느슨 –" and row(md, "우주정거장")[1][0] == "0/11 (0%)"
    assert row(md, "우주 합계")[2] == ["3/11 (27%)", "과제 1개"]
    assert row(md, "생명과학 합계")[1:] == [["–"], ["–"], ["–"], ["8/20 (40%)", "과제 1개"]]
    assert row(md, "전체 합계")[4] == ["10/31 (32%)", "과제 2개"]


def test_general_and_domain_are_shown_when_split(tmp_path):
    _, md, _ = made(tmp_path, score(answer_total=n(11, 4, 7), hit_strict=n(3, 2, 1)))
    assert row(md, "우주정거장")[1][1] == "범용 2/4 · 고유 1/7"
    _, md, _ = made(tmp_path / "none", score(answer_total=n(7, 0, 7), hit_strict=n(1, 0, 1)))
    assert row(md, "우주정거장")[1][1] == "범용 – · 고유 1/7"           # 정답이 0개면 비율이 없음
    _, md, _ = made(tmp_path / "zero", score(answer_total=n(11, 4, 7), hit_strict=n(1, 0, 1)))
    assert row(md, "우주정거장")[1][1] == "범용 0/4 · 고유 1/7"         # 정답이 있는데 못 맞힌 것은 그대로


def test_repeated_runs_stay_apart(tmp_path):
    """같은 판을 두 번 돌린 것은 한 칸에 실행마다, 합계는 내지 않음."""
    _, md, _ = made(tmp_path, score(), score(run="skill-v3-2", hit_strict=n(2)))
    cell = row(md, "우주정거장")[1]
    assert [x for x in cell if x.startswith(("실행", "3/", "2/"))] == ["실행 skill-v3", "3/11 (27%)", "실행 skill-v3-2", "2/11 (18%)"]
    assert row(md, "우주 합계")[1] == ["–"]


def test_ai_helped_tasks_stay_out_of_totals(tmp_path):
    """AI 도움 있음 과제(Q41, 이슈 #226)는 합계 뒤 '<도메인> · AI 도움 있음' 줄로 따로, 도메인·전체 합계에 섞지 않음."""
    e3 = {"task": "e3", "task_name": "최근 과제", "made_by": sb.AI_HELPED, "split": "시험용", "answer_total": n(11)}
    bio = {"task": "rnaseq", "task_name": "RNA", "domain": "생명과학", "answer_total": n(20)}
    b, md, html = made(tmp_path, score(), score(**e3, run="x", hit_strict=n(2), hit_loose=n(5)), score(**bio, run="y", hit_strict=n(8), hit_loose=None))
    assert [d["name"] for d in b["domains"]] == ["생명과학", "우주"] and [d["name"] for d in b["ai_helped"]] == ["우주 · AI 도움 있음"]
    assert row(md, "우주 합계")[1] == ["3/11 (27%)", "과제 1개"]                     # 3/11만(2/11을 더하면 5/22)
    assert row(md, "전체 합계")[1] == ["11/31 (35%)", "과제 2개"]
    card, cell = row(md, "AI 도움 있음")
    assert card[:4] == ["우주 · AI 도움 있음", "최근 과제", "종류 양 · 정답 11", "만든 방법 AI 도움 있음"] and cell[:3] == ["2/11 (18%)", "범용 – · 고유 –", "느슨 5/11"]
    lines = [x.split(" | ")[0] for x in md.splitlines() if x.startswith("| ")]
    assert lines.index("| 우주 · AI 도움 있음<br>최근 과제<br>종류 양 · 정답 11<br>만든 방법 AI 도움 있음<br>처음 공개 2022 · 시험용<br>새었나 –") > lines.index("| 전체 합계")
    assert not any("AI 도움 있음" in x and "합계" in x for x in lines)
    assert '<tr class="task ai"><td><p>우주 · AI 도움 있음</p>' in html
    b, md, _ = made(tmp_path / "only", score(**e3, run="x", hit_strict=n(2)))      # AI 도움 과제만 있으면 합계 줄 없음
    assert b["domains"] == [] and not any(x.startswith("| ") and "합계" in x for x in md.splitlines()) and row(md, "AI 도움 있음")[1][0] == "2/11 (18%)"


def test_leaked_runs_are_named(tmp_path):
    note = sb.NOTES["leaked_runs_note"][0]
    _, md, _ = made(tmp_path, score(leaked_runs_note=note), score(run="b", version="v1", leaked_runs_note=note), score(run="c", tool="Codex", version=None))
    assert row(md, "우주정거장")[0][-1] == f"새었나 우리 스킬 v1, 우리 스킬 v3: {note}"


@pytest.mark.parametrize("path, usage", [
    (["eval/runs/iss/codex", "eval/runs/iss/deep-research"], None), (["eval/runs/iss/codex", "eval/runs/galaxy/codex"], None), ("eval/runs/galaxy/codex", None),
    (["eval/runs/iss/codex", "incoming/x"], None), ("eval/runs/iss/codex", "eval/runs/iss/deep-research/usage.log"), ("eval/runs/iss/../galaxy/codex", None)])
def test_mixed_runs_are_refused(tmp_path, path, usage):
    """견줌 파일의 도구 하나가 실행 여럿이나 다른 과제를 가리키면, 채점한 실행이 어느 쪽이든 멈춤."""
    tool = {"name": "섞임", "kind": "codex", "path": path, **({"usage": usage} if usage else {})}
    (tmp_path / "iss.json").write_text(json.dumps({"tools": [tool]}), encoding="utf-8")
    for run in ("codex", "deep-research"):
        with pytest.raises(sb.ScoreError, match="실행 하나를 가리키지 않음"):
            sb.process([score(run=run, tool="Codex", version=None)], str(tmp_path), [str(ROOT)])


def test_process_is_what_compare_and_kept_say(tmp_path):
    """여섯 칸·검색·연 곳은 fogmap.compare의 수, 시간은 run.json. 달멍 첫째 판처럼 기록이 여럿인 실행도 폴더 이름으로 찾음."""
    runs = [("iss", "deep-research"), ("iss", "codex"), ("dalmeong", "skill-picked"), ("galaxy", "skill")]
    scores = [score(task=t, run=r, tool=r, version=None) for t, r in runs]
    found = sb.process(scores, str(ROOT / "eval" / "compare"), [str(ROOT)])
    for t, r in runs:
        spec = json.loads((ROOT / "eval" / "compare" / f"{t}.json").read_text(encoding="utf-8"))
        tool = next(x for x in spec["tools"] if r in str(x["path"]).replace("'", "/").split("/"))
        numbers = kept.collect([{"tools": [tool]}], [str(ROOT)])[tool.get("group") or tool["name"]][0]
        assert (found[t, r]["searches"], found[t, r]["opened"]) == (numbers["searches"], numbers["opened"])
        assert found[t, r]["six"] == kept.process(numbers)
    six = found["iss", "deep-research"]["six"]
    assert {k for k, w in six["words"].items() if w != "있음"} == {"버린 것과 이유", "고르지 않은 것과 이유"}
    assert found["iss", "deep-research"] == {"six": {"words": six["words"], "have": 4, "of": 6}, "searches": 19, "opened": 12, "minutes": 5,
                                             "tokens": {"new": 657772, "cached": 815437}, "asks": None}       # 도구별 남긴 것 표: 버린 이유·고르지 않은 이유 없음
    assert found["iss", "codex"]["six"]["have"] == 2 and found["iss", "codex"]["minutes"] is None               # 검색어·고른 이유만. 연 곳은 시도만 있음


def run_folder(base, run, info, **files):
    d = base / "eval" / "runs" / "iss" / run
    d.mkdir(parents=True)
    for name, text in {"run.json": json.dumps(info), **files}.items():
        (d / name).write_text(text, encoding="utf-8")


def test_tokens(tmp_path):
    """새로 읽고 쓴 것 = 모든 모델의 입력 + 캐시에 쓴 것 + 출력, 캐시에서 다시 읽은 것은 따로. Codex는 로그의 수. 없으면 "–"(0이 아님)."""
    big = {"input": 1, "cache_write": 20, "cache_read": 5000000, "output": 300}
    run_folder(tmp_path, "claude", {"log": "steps.jsonl", "tokens": {"큰 모델": big, "작은 모델": {"input": 4000, "cache_write": 0, "cache_read": 7, "output": 50000}}})
    run_folder(tmp_path, "codex", {"log": "a.log"}, **{"a.log": "tokens used in all: 5\ntokens used\n1,234,567\n답: tokens used: 99\n12\n"})
    run_folder(tmp_path, "no-line", {"log": "a.log"}, **{"a.log": "답만 있음\n"})
    run_folder(tmp_path, "no-log", {"log": "a.log"})
    run_folder(tmp_path, "null", {"log": None, "tokens": None})
    want = {"claude": "토큰 54,321 (캐시 다시 읽음 5,000,007)", "codex": "토큰 1,234,567 (캐시 다시 읽음 –)", "no-line": "토큰 –", "no-log": "토큰 –", "null": "토큰 –", "no-folder": "토큰 –"}
    scores = [score(run=r, tool=r, version=None) for r in want]
    b, loaded, _ = sb.build(put(tmp_path / "scores", *scores), str(tmp_path / "없음"), [str(tmp_path)])
    md, html = sb.markdown(b, loaded), sb.page(b, loaded)
    assert dict(zip(b["columns"], (next(x for x in c if x.startswith("토큰")) for c in row(md, "우주정거장")[1:]))) == want
    assert all(f"<p>{x}</p>" in html for x in want.values())


def test_tokens_of_kept_runs():
    """보관한 실행의 토큰: 원본 끝 결과 줄에서 손으로 더한 수. Codex는 로그에 적힌 수. 대화 기록으로 보관한 것은 총량이 없어 None."""
    runs = {"fogmap-v3": {"new": 1206727, "cached": 5517891}, "codex": {"new": 33647, "cached": None}, "claude-noskill": None, "C-skill-space": None}
    found = sb.process([score(run=r, tool=r, version=None) for r in runs], str(ROOT / "eval" / "compare"), [str(ROOT)])
    assert {r: found["iss", r]["tokens"] for r in runs} == runs


# ---- 자율 칸(이슈 #116) ----

def test_asks_come_from_record_of_run():
    """확인 요청 수는 실행 폴더의 record.jsonl을 fogmap.autonomy로 센 것 그대로. 조사 기록이 없는 실행은 None."""
    found = sb.process([score(run=r, tool=r, version=None) for r in ("fogmap-v4", "B-skill", "codex")], str(ROOT / "eval" / "compare"), [str(ROOT)])
    for r in ("fogmap-v4", "B-skill"):
        assert found["iss", r]["asks"] == au.count(au.read_events(ROOT / "eval" / "runs" / "iss" / r / "record.jsonl"))
    assert found["iss", "codex"]["asks"] is None
    assert sb.ask_line(found["iss", "fogmap-v4"]["asks"]) == "확인 요청 1 (확인 없이 1 · 사람 답 0)"
    assert sb.ask_line(found["iss", "B-skill"]["asks"]) == "확인 요청 1 (확인 없이 0 · 사람 답 0 · 기록 없음 1)"
    assert sb.ask_line({"asked": 3, "unconfirmed": 0, "answered": 2, "human_other": 0, "pending": 1, "none": 0}) == "확인 요청 3 (확인 없이 0 · 사람 답 2 · 답 기다림 1)"
    assert sb.ask_line({"asked": 2, "unconfirmed": 0, "answered": 1, "human_other": 1, "pending": 0, "none": 0}) == "확인 요청 2 (확인 없이 0 · 사람 답 1 · 사람 되물음 등 1)"


@pytest.mark.parametrize("missed, ok", [(0, True), (8, True), (9, False), (-1, False), (True, False), ("1", False), (None, True)])
def test_missed_unconfirmed_is_at_most_missed(tmp_path, missed, ok):
    """확인 없이 놓친 수 ≤ 놓친 수(정답 11 - 엄격하게 맞힌 3 = 8)"""
    folder = put(tmp_path, score(missed_unconfirmed=missed))
    if ok:
        _, md, _ = made(tmp_path / "m", score(missed_unconfirmed=missed))
        assert row(md, "우주정거장")[1][-1] == f"확인 없이 놓침 {'–' if missed is None else missed}"
    else:
        with pytest.raises(sb.ScoreError, match="missed_unconfirmed"):
            sb.load_scores(folder)


HELP = {"run": "skill-v3-help", "condition": "사람 도움", "baseline_run": "skill-v3"}


def test_human_help_is_own_column_with_difference(tmp_path):
    b, md, html = made(tmp_path, score(condition="사람 없이"), score(**HELP, hit_strict=n(5), hit_loose=n(6), missed_unconfirmed=0),
                       score(run="codex", tool="Codex", version=None))
    assert b["columns"] == ["우리 스킬 v3", "우리 스킬 v3 사람 도움", "Codex"]
    alone, helped, codex = row(md, "우주정거장")[1:]
    assert helped[0] == "5/11 (45%)" and helped[-2:] == ["확인 없이 놓침 0", "사람 없이와 차이 +2 (skill-v3 3/11)"]
    assert not any(x.startswith("사람 없이와") for x in alone + codex)
    assert row(md, "우주 합계")[2] == ["5/11 (45%)", "과제 1개"]
    assert "<p>사람 없이와 차이 +2 (skill-v3 3/11)</p>" in html
    _, md, _ = made(tmp_path / "down", score(), score(**HELP, hit_strict=n(1)))
    assert row(md, "우주정거장")[2][-1] == "사람 없이와 차이 -2 (skill-v3 3/11)"


@pytest.mark.parametrize("scores, word", [
    ([{"condition": "사람"}], "condition"), ([{"condition": "사람 도움"}], "baseline_run"), ([{"baseline_run": "x"}], "baseline_run"),
    ([{}, {**HELP, "baseline_run": "없는것"}], "baseline_run"), ([{}, {**HELP, "baseline_run": "../x"}], "실행 이름"),
    ([{}, {**HELP, "version": "v4"}], "같은 도구·판"), ([{"run": "b", "tool": "Codex", "version": None}, {**HELP, "baseline_run": "b"}], "같은 도구·판"),
    ([{**HELP, "run": "h1", "baseline_run": "h2"}, {**HELP, "run": "h2", "baseline_run": "h1"}], "사람 없이 점수가 아님")])
def test_wrong_human_help_is_refused(tmp_path, scores, word):
    with pytest.raises(sb.ScoreError, match=word):
        sb.load_scores(put(tmp_path, *(score(**x) for x in scores)))


# ---- 결정 028 ----

def space(task, run, tool, version, hit, total, **kw):
    return score(task=task, task_name=task.upper(), run=run, tool=tool, version=version, hit_strict=n(hit), hit_loose=None, answer_total=n(total), **kw)


def test_gate_028_on_kept_scores():
    """지금 점수 파일: 넷째 판, 우주정거장·은하·달 지진 평균 (3/11 + 6/18 + 5/13) / 3 = 33%. 우주정거장은 다른 도구 최고 4(A-claude)에 못 미침."""
    g = sb.gate_028(sb.load_scores(str(ROOT / "eval" / "scores")))
    assert g["verdict"] == "못 넘음" and g["version"] == "v4"
    assert g["mean"] == pytest.approx((3 / 11 + 6 / 18 + 5 / 13) / 3)
    assert g["short"] == ["우주정거장 3D 추적 3 < 4(A-claude)"]
    assert "평균 33%" in g["line"] and "다른 도구 최고 이상 2/3" in g["line"] and "12월 21일" in g["line"]
    assert f"**{g['line']}**" in (ROOT / "docs" / "research" / "채점표.md").read_text(encoding="utf-8")


def test_gate_028_rules(tmp_path):
    base = [space("a", "o", "Codex", None, 4, 10), space("b", "o", "Codex", None, 2, 10)]
    # 평균이 딱 40%이고 과제마다 다른 도구 이상이면 통과
    g = sb.gate_028(base + [space("a", "m", sb.OURS, "v2", 4, 10), space("b", "m", sb.OURS, "v2", 4, 10)])
    assert g["verdict"] == "통과" and "12월 21일" not in g["line"]
    # 평균은 과제마다 비율의 평균(합의 비율이 아님): 1/2와 3/18 → 33%
    g = sb.gate_028([space("a", "o", "Codex", None, 0, 2), space("b", "o", "Codex", None, 0, 18), space("a", "m", sb.OURS, "v2", 1, 2), space("b", "m", sb.OURS, "v2", 3, 18)])
    assert g["mean"] == pytest.approx((1 / 2 + 3 / 18) / 2) and g["verdict"] == "못 넘음"
    # 39%면 못 넘음
    assert sb.gate_028(base + [space("a", "m", sb.OURS, "v2", 4, 10), space("b", "m", sb.OURS, "v2", 38, 100)])["verdict"] == "못 넘음"


def test_gate_028_targets_and_version(tmp_path):
    ours = [space("a", "m", sb.OURS, "v2", 5, 10), space("b", "m", sb.OURS, "v2", 5, 10)]
    base = [space("a", "o", "Codex", None, 1, 10), space("b", "o", "Codex", None, 1, 10)]
    # 달멍처럼 Claude로 만든 과제, AI 도움 있음 과제, 시험용, 다른 도메인, 사람 도움 실행은 판정에 넣지 않음
    extra = [space("c", "m", sb.OURS, "v2", 0, 10, made_by="Claude로 만듦"), space("c", "o", "Codex", None, 9, 10, made_by="Claude로 만듦"),
             space("d", "o", "Codex", None, 9, 10, split="시험용"), space("e", "o", "Codex", None, 9, 10, domain="생명과학"),
             space("a", "h", sb.OURS, "v2", 0, 10, condition="사람 도움", baseline_run="m"), space("a", "hc", "Codex", None, 10, 10, condition="사람 도움", baseline_run="o"),
             space("f", "o", "Codex", None, 9, 10, made_by=sb.AI_HELPED)]          # AI 도움 있음 과제도 넣지 않음(Q41)
    assert sb.gate_028(ours + base + extra)["verdict"] == "통과"
    # 대상 과제를 모두 채점한 마지막 판(v10이 v9 뒤, 한 과제만 채점한 v11은 건너뜀)
    later = [space("a", "n", sb.OURS, "v10", 1, 10), space("b", "n", sb.OURS, "v10", 1, 10), space("a", "n2", sb.OURS, "v11", 9, 10)]
    g = sb.gate_028(ours + base + later + [space("a", "x", sb.OURS, "v9", 9, 10), space("b", "x", sb.OURS, "v9", 9, 10)])
    assert g["version"] == "v10" and g["verdict"] == "못 넘음"


@pytest.mark.parametrize("scores, word", [
    ([], "모두 채점한 우리 판이 없음"), ([space("a", "o", "Codex", None, 1, 10)], "모두 채점한 우리 판이 없음"),
    ([space("a", "m", sb.OURS, "v2", 5, 10)], "다른 도구 점수가 없음"),
    ([space("a", "o", "Codex", None, 1, 10), space("a", "m", sb.OURS, "v2", 5, 10), space("a", "m2", sb.OURS, "v2", 5, 10)], "여러 번")])
def test_gate_028_cannot_judge(scores, word):
    g = sb.gate_028(scores)
    assert g["verdict"] == "판정 못 함" and word in g["line"]


def test_texts_are_escaped(tmp_path):
    _, md, html = made(tmp_path, score(task_name="<b>a|b</b>", scorer="<script>x</script>"))
    assert "<script>" not in html + md and "<b>" not in html + md and "a\\|b" in md


def test_command(tmp_path, capsys):
    folder = put(tmp_path / "scores", score(), score(run="codex", tool="Codex", version=None))
    md, html = tmp_path / "o" / "표.md", tmp_path / "o" / "표.html"
    args = ["--scores", folder, "--compare", str(ROOT / "eval" / "compare"), "--base", str(ROOT), "--md", str(md), "--html", str(html)]
    assert sb.main(args) == 0
    out = capsys.readouterr().out
    assert "실행 폴더가 없음: eval/runs/iss/skill-v3" in out and "iss/codex" not in out
    assert "3/11" in md.read_text(encoding="utf-8") and "3/11" in html.read_text(encoding="utf-8")
    before = md.read_bytes()
    put(tmp_path / "scores", score(hit_strict=n(99)))
    assert sb.main(args) == 1 and md.read_bytes() == before and "만들지 않음" in capsys.readouterr().err
    assert sb.main(["--scores", str(tmp_path / "없음"), "--md", str(md)]) == 1 and md.read_bytes() == before


# ---- 문서(기존서비스_비교)의 표와 같은가 ----

NAMES = {"셋째 판": ("우리 스킬", "v3"), "둘째 판": ("우리 스킬", "v2"), "첫째 판": ("우리 스킬", "v1"), "recursive": ("recursive-research", None)}


def doc_table():
    """덧붙임 4의 표: ({과제 이름: (정답 수, {도구: 맞힌 수})}, 합계 {도구: 맞힌 수})"""
    text = DOC.read_text(encoding="utf-8").split("## 덧붙임 4")[1]
    lines = [[c.strip(" *") for c in x.strip("|").split("|")] for x in text.splitlines() if x.startswith("|")][:6]
    heads, out = lines[0][1:], {}
    for cells in lines[2:]:
        name, total = re.match(r"(.+?) \((\d+)\)", cells[0]).groups()
        out[name] = int(total), {h: int(re.match(r"\**(\d+)", c).group(1)) for h, c in zip(heads, cells[1:])}
    return {k: v for k, v in out.items() if k != "합계"}, out["합계"]


def test_totals_equal_document(tmp_path):
    """문서의 과제별 수를 점수 파일로 넣으면 문서의 합계 줄이 그대로 나옴."""
    tasks, (of, want) = doc_table()
    scores = [score(task=f"t{i}", task_name=name, answer_total=n(total), run=f"r{j}", tool=NAMES.get(h, (h, None))[0], version=NAMES.get(h, (h, None))[1],
                    hit_strict=n(hit), hit_loose=None) for i, (name, (total, hits)) in enumerate(tasks.items()) for j, (h, hit) in enumerate(hits.items())]
    b, _, _ = made(tmp_path, *scores)
    got = dict(zip(b["columns"], b["total"]))
    assert len(want) == 7 and {sb.column(NAMES.get(h, (h, None))): {"hit": v, "of": of, "tasks": 3} for h, v in want.items()} == got


RUNS = {"셋째 판": ["fogmap-v3"], "둘째 판": ["skill-v2"], "첫째 판": ["C-skill-space", "skill-picked", "skill"], "deep-research": ["deep-research"],
        "recursive": ["recursive-research"], "스킬 없는 Claude": ["claude-noskill"], "Codex": ["codex"]}


def test_kept_scores_equal_document():
    """저장소의 점수 파일 = 비교 문서 덧붙임 4의 표(엄격한 수, 과제 셋 × 도구 일곱)."""
    scores = {(s["task_name"], s["run"]): s for s in sb.load_scores(str(ROOT / "eval" / "scores"))}
    tasks, _ = doc_table()
    seen = 0
    for name, (total, hits) in tasks.items():
        for head, hit in hits.items():
            s, = [v for (task, run), v in scores.items() if task.startswith(name) and run in RUNS[head]]
            assert (s["hit_strict"]["all"], s["answer_total"]["all"]) == (hit, total), (name, head)
            seen += 1
    assert seen == 21


def test_kept_document_is_current():
    """저장소의 채점표 = 지금 점수 파일과 실행 기록으로 만든 것(과정, 검색, 연 곳, 시간까지). 둘 중 무엇이 바뀌든 명령을 다시 돌려 함께 커밋."""
    b, scores, found = sb.build(str(ROOT / "eval" / "scores"), str(ROOT / "eval" / "compare"), [str(ROOT)])
    assert sum(p["six"] is not None for p in found.values()) > 20
    assert (ROOT / "docs" / "research" / "채점표.md").read_text(encoding="utf-8") == sb.markdown(b, scores)


def test_agent_entry_run_line_is_outside_autonomy_tally():
    """에이전트 입구 조사는 확인 요청 수 대신 '자율 집계 밖'(PR #210 검토 2/2 지적 1)"""
    assert sb.ask_line({"agent_entry_run": True, "skipped": 3}) == "확인 요청 자율 집계 밖 (에이전트 입구 조사, 확인 건너뜀 3)"
