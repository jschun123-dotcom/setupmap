"""다른 조사 도구 기록 변환(fogmap.convert)의 계약(이슈 #98).

- 검색 하나 = collect 하나(query), 연 주소 = read, 버린 출처와 이유 = filter drop, 답의 표 = pick. 기록에 없는 단계는 만들지 않음
- 검색 수·서로 다른 연 주소 수가 원본에서 센 수와 같음. 저장소의 실제 실행은 eval/runs/README.md의 표(Claude)와
  로그 줄을 grep으로 센 수(Codex)를 그대로 적음
- 옮긴 기록은 기록 검사를 통과(봐주는 규칙은 E_PICK_UNREAD뿐), 공개하면 안 되는 글이 남지 않음
"""
import copy
import json
import os
import shutil
from collections import Counter
from pathlib import Path

import pytest

from conftest import rows_of
from fogmap import db
from fogmap.check import check_events, check_file
from fogmap.convert import NO_REASON, ConvertError, Out, is_search, key_of, opened_in, searches_in
from fogmap.convert.__main__ import convert, main
from fogmap.convert.answer import read_answer
from fogmap.convert import skills
from fogmap.convert.verdict import Said, verdict
from fogmap.count import count_events
from fogmap.mask import leftovers, strings, urls_in
from fogmap.record import dump

RUNS = Path(__file__).resolve().parents[1] / "eval" / "runs"
ANSWER = """# 답
| 이름 | 종류 | 출처 주소 | 한 줄 이유 |
|---|---|---|---|
| 가 자료 | 데이터 | [설명](https://a.org/x) | 첫째 이유 |
| 나 계산 | 방법·모델 | https://a.org/x | 같은 주소, 다른 것 |
| 다 도구 | 도구(환경) | https://c.org/new | 열지 않은 것 |
| 라 지표 | 평가지표 | 일반 관행 | |

| 비교 항목 | 값 |
|---|---|
| 속도 | 빠름 |

## 후보로만 본 것
| 이름 | 종류 | 출처 주소 | 후보로만 둔 이유 |
|---|---|---|---|
| 마 자료 | 데이터 | https://b.org/y | 너무 큼 |
"""


def folder(tmp_path, **files):
    d = tmp_path / "과제" / "도구"
    d.mkdir(parents=True)
    (d.parent / "purpose.md").write_text("# 제목\n\n> 시험 목적 문장\n", encoding="utf-8")
    for name, text in files.items():
        (d / name.replace("__", ".")).write_text(text, encoding="utf-8")
    return d


def jsonl(rows):
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def of(events, step, result=None):
    return [ev for ev in events if ev["step"] == step and result in (None, ev["result"])]


def problems(events, relaxed=None):
    return [p.code for p in check_events(rows_of(events), None, relaxed)]


# ---- 저장소의 실제 실행 ----

@pytest.mark.parametrize("task, kind, name, searches, opened", [
    ("iss", "claude", "claude-noskill", 10, 8), ("dalmeong", "claude", "claude-noskill", 18, 7),
    ("galaxy", "claude", "claude-noskill", 10, 8), ("rnaseq", "claude", "claude-noskill", 16, 7),
    ("hts", "claude", "claude-noskill", 14, 18),
    ("iss", "codex", "codex", 5, 6), ("dalmeong", "codex", "codex", 25, 29), ("galaxy", "codex", "codex", 5, 2),
])
def test_real_runs_keep_counts(task, kind, name, searches, opened):
    events = convert(kind, str(RUNS / task / name))
    assert (searches_in(events), len(opened_in(events))) == (searches, opened)
    assert len([ev for ev in events if ev["step"] == "collect" and ev.get("query")]) == searches
    assert problems(events) == [] and leftovers(strings(events)) == []
    assert not {"judge", "stop", "human", "sample", "assign", "crosscheck"} & {ev["step"] for ev in events}
    assert events[0]["plan"]["purpose"] in (RUNS / task / "purpose.md").read_text(encoding="utf-8")


def test_real_galaxy_answer_split():
    """은하 Codex 답의 표 줄 수: 고른 표 6·7·7·4줄(종류 칸으로는 데이터 4·방법 9·도구 7·평가지표 2·기타 2), 후보 표 5·5·3줄."""
    events = convert("codex", str(RUNS / "galaxy" / "codex"))
    assert len(of(events, "pick")) == 6 + 7 + 7 + 4
    assert len(of(events, "filter", "drop")) == 5 + 5 + 3
    assert Counter(ev.get("slot") for ev in of(events, "pick")) == {"data": 4, "method": 9, "tool": 7, "metric": 2, None: 2}


# ---- 답 ----

def test_answer_rows():
    rows = read_answer(ANSWER)
    assert [(r["name"], r["slot"], r["urls"], r["decision"]) for r in rows] == [
        ("가 자료", "data", ["https://a.org/x"], "picked"), ("나 계산", "method", ["https://a.org/x"], "picked"),
        ("다 도구", "tool", ["https://c.org/new"], "picked"), ("라 지표", "metric", [], "picked"),
        ("마 자료", "data", ["https://b.org/y"], "excluded")]


def one_row(head, reason, section="## 자료"):
    return read_answer(f"{section}\n| 이름 | 종류 | 출처 | {head} |\n|---|---|---|---|\n| 가 | 데이터 | https://a.org/x | {reason} |\n")


@pytest.mark.parametrize("head, reason, section, decision", [
    ("후보로만 둔 이유", "너무 큼", "## 자료", "excluded"), ("한 줄 이유 (안 고른 이유 포함)", "너무 큼", "## 자료", "excluded"),
    ("후보로 본 이유 및 제외 이유", "너무 큼", "## 자료", "excluded"), ("한 줄 이유(왜 후보에 머물렀나)", "너무 큼", "## 자료", "excluded"),
    ("한 줄 이유(왜 후보에 그쳤나)", "너무 큼", "## 자료", "excluded"),
    ("탈락 이유", "너무 큼", "## 자료", "excluded"),
    ("선정 또는 제외 이유", "너무 큼", "## 자료", "unclear"), ("선정/탈락 이유", "너무 큼", "## 자료", "unclear"),
    ("제외 여부와 이유", "너무 큼", "## 자료", "unclear"), ("고른 이유 또는 안 고른 이유", "너무 큼", "## 자료", "unclear"),
    *[("제외 이유", x, "## 자료", "unclear") for x in ("-", "—", "…", "없음", "해당 없음", "N/A", "?", "**-**")],
    ("선정 이유", "-", "## 자료", "picked"),
    ("후보로만 둔 이유", "", "## 자료", "unclear"), ("후보 이유", "좋음", "## 자료", "unclear"),
    ("한 줄 이유", "좋음", "## 후보로만 본 것", "unclear"),
    ("후보 중 고른 이유", "좋음", "## 자료", "picked"), ("제외하지 않은 이유", "좋음", "## 자료", "picked"),
    ("한 줄 이유", "좋음", "## 후보 E. 거리 추정", "picked"), ("선정 이유", "", "## 자료", "picked"),
])
def test_decision_needs_words_in_answer(head, reason, section, decision):
    """버림은 고르지 않은 까닭이라는 칸 머리와 실제 글이 모두 있을 때만."""
    row, = rows = one_row(head, reason, section)
    assert row["decision"] == decision
    out = Out("r", "t", "2026-12-16", "목적", rows)
    out.put_answer()
    events = out.finish({"searches": 0, "opened": 0})
    assert [len(of(events, s)) for s in ("collect", "pick", "filter")] == {
        "picked": [1, 1, 0], "excluded": [1, 0, 1], "unclear": [1, 0, 0]}[decision]
    assert all(ev["reason"] == (reason if reason != "-" else NO_REASON) for ev in of(events, "pick") if reason)
    assert ("분명하지 않은 것 1개" in events[0]["plan"].get("not_reproduced", "")) == (decision == "unclear")


# ---- Codex ----

LOG = """OpenAI Codex v9.9.9
--------
(시작)
web search: site:a.org 가 ...
(시작)
web search: https://a.org/x
(시작)
web search: '높이' in https://b.org/y
(시작)
web search: '37'
(시작)
(시작)
web search: site:a.org 가 ...
codex
끝
""".replace("(시작)", "web search: ")


def test_codex(tmp_path):
    d = folder(tmp_path, found__md=ANSWER, run__json=json.dumps({"tool": "Codex CLI 9.9.9 (exec)", "model": "m", "date": "2026-12-16"}))
    (d / "found.md.log").write_text(LOG, encoding="utf-8")
    events = convert("codex", str(d))
    assert [ev["query"] for ev in events if is_search(ev)] == ["site:a.org 가", "site:a.org 가"]      # 같은 검색 두 번도 두 번
    assert [ev["source"] for ev in of(events, "read")] == ["https://a.org/x", "https://b.org/y"]
    assert {ev["by"] for ev in events[1:]} == {"ai:Codex CLI 9.9.9(m)"}
    plan = events[0]["plan"]
    assert plan["purpose"] == "시험 목적 문장" and plan["stop_rule"] == "기록 없음"
    for word in ("내용이 남지 않은 웹 호출 1번", "첫 검색어만 남은 검색 2번", "쪽 안 찾기 1번('37')"):
        assert word in plan["not_reproduced"]
    items = {ev["item"]: ev for ev in of(events, "collect")}
    picks = of(events, "pick")
    assert [(items[p["item"]]["source"], p.get("slot"), p["reason"]) for p in picks] == [
        ("https://a.org/x", "data", "첫째 이유"), ("https://a.org/x", "method", "같은 주소, 다른 것"),
        ("https://c.org/new", "tool", "열지 않은 것"), ("found.md(주소 없음)", "metric", "이유 기록 없음(답의 이유 칸이 비어 있음)")]
    assert len({p["item"] for p in picks}) == 4                       # 같은 주소라도 답의 줄마다 한 항목
    drop, = of(events, "filter")
    assert (items[drop["item"]]["source"], drop["result"], drop["reason"]) == ("https://b.org/y", "drop", "너무 큼")
    relaxed = []
    assert problems(events, relaxed) == [] and [p.code for p in relaxed] == ["E_PICK_UNREAD"] * 4
    assert {ev["result"] for ev in of(events, "read")} == {"open-unknown"}          # 로그에 성공·실패가 없음


def test_codex_without_candidate_table_has_no_filter(tmp_path):
    d = folder(tmp_path, found__md=ANSWER.split("## 후보")[0], run__json='{"date": "2026-12-16"}')
    (d / "found.md.log").write_text(LOG, encoding="utf-8")
    assert of(convert("codex", str(d)), "filter") == []


# ---- Claude ----

T = "2026-12-16T01:00:0{}.5Z"


def step(n, name, i, **inp):
    return {"at": T.format(n), "kind": "도구 호출", "id": i, "name": name, "input": inp}


def done(n, i, ok=True):
    return {"at": T.format(n), "kind": "도구 결과", "id": i, "name": "", "ok": ok, "chars": 1}


def test_claude_steps(tmp_path):
    steps = [step(1, "WebSearch", "s1", query="찾기"), step(2, "WebFetch", "f1", url="https://a.org/x", prompt="p"), done(3, "f1", False),
             step(4, "Agent", "g1", description="d", subagent_type="web-fetch", urls=["https://b.org/y", "https://c.org/new"]),
             step(5, "Agent", "g2", description="d", subagent_type="general-purpose", urls=["https://no.org"])]
    answer = ANSWER + "\n## 검색과 연 곳\n1. 열기 실패: https://b.org/y (인증서 오류)\n"
    events = convert("claude", str(folder(tmp_path, steps__jsonl=jsonl(steps), found__md=answer)), tool="Claude Code 1(m)")
    assert [(ev["source"], ev["result"]) for ev in of(events, "read")] == [
        ("https://a.org/x", "open-failed"), ("https://b.org/y", "open-failed"), ("https://c.org/new", "open-unknown")]
    assert [ev["at"] for ev in events if is_search(ev)] == ["2026-12-16T01:00:01Z"]
    assert problems(events) == []


@pytest.mark.parametrize("line, result", [
    ("12. 연 곳: https://b.org/y", "read"), ("3. 열람: https://b.org/y", "read"),
    ("12. 연 곳: https://b.org/y (끝부분은 읽지 못함)", "open-unknown"), ("3. 열람: https://b.org/y (내용 없음)", "no-text"),
    ("3. 열람: https://b.org/y (PDF 해석 실패)", "no-text"), ("3. 열기 실패: https://b.org/y", "open-failed"),
    ("3. 검색 결과에 https://b.org/y 가 나옴", "open-unknown"), ("", "open-unknown")])
def test_handed_page_result_only_from_answer(tmp_path, line, result):
    steps = [step(1, "Agent", "g1", description="d", subagent_type="web-fetch", urls=["https://b.org/y"])]
    d = folder(tmp_path, steps__jsonl=jsonl(steps), found__md=f"# 답\n## 검색과 연 곳\n{line}\n")
    assert [ev["result"] for ev in of(convert("claude", str(d)), "read")] == [result]


def test_fetch_without_result_is_not_read(tmp_path):
    steps = [step(1, "WebFetch", "f1", url="https://a.org/x", prompt="p"), step(2, "WebFetch", "f2", url="https://b.org/y", prompt="p"),
             done(3, "f2")]
    events = convert("claude", str(folder(tmp_path, steps__jsonl=jsonl(steps))))
    assert [ev["result"] for ev in of(events, "read")] == ["open-unknown", "read"]
    c = count_events(rows_of(events))
    assert (c["flow"]["read"], c["flow"]["read_failed"]) == (1, {"open-unknown": 1})


def use(n, i, name, parent=None, **inp):
    return {"type": "assistant", "timestamp": T.format(n), "parent_tool_use_id": parent,
            "message": {"model": "m-1", "content": [{"type": "tool_use", "id": i, "name": name, "input": inp}]}}


RAW = [{"type": "system", "message": "시작"}, use(1, "s1", "WebSearch", query="실행 기록 검색"),
       use(2, "g1", "Agent", subagent_type="web-fetch", prompt="https://d.org/z https://never.org/q"),
       use(3, "f1", "WebFetch", "g1", url="https://d.org/z", prompt="p")]


# ---- scholar-deep-research ----

def state(**over):
    def paper(n, rnd=1, via="search", **kw):
        return {"title": f"논문 {n}", "url": f"https://p.org/{n}", "doi": None, "source": ["arxiv"], "first_seen_round": rnd,
                "discovered_via": via, "selected": False, "depth": "shallow", "score": n / 10, **kw}
    s = {"created_at": "2026-12-16T01:00:00+00:00", "ranking": {"formula": "f"},
         "queries": [{"source": "arxiv", "query": "첫 검색", "round": 1, "hits": 3, "new": 2, "timestamp": "2026-12-16T01:00:02+00:00"},
                     {"source": "s2_citation_chase", "query": "seeds=1", "round": 2, "hits": 1, "new": 1,
                      "timestamp": "2026-12-16T01:00:05+00:00"}],
         "papers": {"a": paper(1, selected=True, depth="full", evidence={"method": "전문 읽음"}),
                    "b": paper(2, selected=True, evidence={"method": "abstract-only"}), "c": paper(3, via="citation_chase")}}
    return {**s, **over}


def test_scholar(tmp_path):
    d = folder(tmp_path, research_state__json=json.dumps(state(), ensure_ascii=False), run__jsonl=jsonl(RAW), found__md=ANSWER)
    events = convert("scholar", str(d))
    assert [ev["query"] for ev in events if is_search(ev)] == ["실행 기록 검색", "첫 검색", "seeds=1"]          # 시각 차례로 섞임
    papers = {ev["name"]: ev for ev in of(events, "collect") if ev["name"].startswith("논문")}
    assert [papers[f"논문 {n}"]["query"] for n in (1, 2, 3)] == ["첫 검색", "첫 검색", "seeds=1"]
    # 고르지 않은 논문: 점수는 따로 칸에, 버림과 이유는 만들지 않음
    assert [ev["result"] for ev in of(events, "filter") if ev["stage"] == 1] == ["pass", "pass"]
    assert papers["논문 3"]["rank_score"] == 0.3 and "이유(순위 점수만 남음)" in events[0]["plan"]["not_reproduced"]
    assert [ev["reason"] for ev in of(events, "skip")] == ["abstract-only"]                # 원본 글 그대로
    assert opened_in(events) == {"https://p.org/1", "https://d.org/z"}      # 맡겼지만 하위 에이전트가 열지 않은 주소는 뺌
    assert events[1]["by"] == "ai:scholar-deep-research(m-1)" and problems(events) == []


def reduced(raw):
    """RAW 꼴의 원본을 줄인 기록(steps.jsonl) 꼴로."""
    out = []
    for d in raw[1:]:
        b = d["message"]["content"][0]
        inp = {**b["input"], "urls": urls_in(b["input"]["prompt"])} if b["name"] == "Agent" else b["input"]
        out.append({"at": d["timestamp"], "kind": "도구 호출", "id": b["id"], "name": b["name"], "input": inp,
                    **({"parent": d["parent_tool_use_id"]} if d["parent_tool_use_id"] else {})})
    return out


def test_reduced_log_gives_same_record(tmp_path):
    """저장소에 두는 줄인 기록으로 옮겨도 원본 실행 기록으로 옮긴 것과 같음. 도구 이름과 모델은 run.json에서."""
    s = json.dumps(state(), ensure_ascii=False)
    info = json.dumps({"tool": "scholar-deep-research (설명)", "model": "m-1", "effort": "medium"})
    a = convert("scholar", str(folder(tmp_path / "a", research_state__json=s, run__jsonl=jsonl(RAW), found__md=ANSWER, run__json=info)))
    b = convert("scholar", str(folder(tmp_path / "b", research_state__json=s, steps__jsonl=jsonl(reduced(RAW)), found__md=ANSWER, run__json=info)))
    assert a == b and a[1]["by"] == "ai:scholar-deep-research(m-1 medium)"
    assert (searches_in(b), opened_in(b)) == (3, {"https://p.org/1", "https://d.org/z"})


def test_scholar_counts_come_from_lists(tmp_path):
    """검색은 queries 길이, 연 주소는 주소 합집합: 시각이 빠진 검색, 다른 곳의 timestamp, 같은 주소의 전문 논문 둘도 옮겨짐."""
    s = state(history=[{"timestamp": "2026-12-16T01:00:00+00:00"}] * 3)
    del s["queries"][0]["timestamp"]
    s["papers"]["b"].update(url="https://p.org/1", depth="full")
    s["papers"]["c"].update(url=None, doi="10.1/x", depth="full")
    raw = RAW + [use(4, "f2", "WebFetch", url="https://p.org/1", prompt="p")]
    events = convert("scholar", str(folder(tmp_path, research_state__json=json.dumps(s, ensure_ascii=False), run__jsonl=jsonl(raw))))
    assert searches_in(events) == 3 and opened_in(events) == {"https://p.org/1", "https://doi.org/10.1/x", "https://d.org/z"}


def test_scholar_stopped_before_selection_has_no_drop(tmp_path):
    """순위만 매기고 끝난 실행(달멍 실제 실행)은 버린 것이 없음."""
    s = state()
    for p in s["papers"].values():
        p.update(selected=False, depth="shallow", evidence=None)
    events = convert("scholar", str(folder(tmp_path, research_state__json=json.dumps(s, ensure_ascii=False))))
    assert of(events, "filter") == [] and "고르기 단계 전에 끝남" in events[0]["plan"]["not_reproduced"]


# ---- deep-research(standardhuman) ----

QUERY_LOG = """query_id,datetime_utc,tool,query_text,filters/domains,top_results_urls,notes
Q1,2026-12-16T01:00:02Z,WebSearch,첫 검색,,https://a.org/x; https://b.org/y,
Q2,2026-12-16 01:00:04,WebSearch,둘째 검색,,,결과 없음
"""
CATALOG = """source_id,title,url,quality_grade (A-E),accessed_date
S1,가 문서,https://a.org/x,A,2026-12-16
S2,나 문서,https://b.org/y,D,
"""
LEDGER = """claim_id,claim_text,evidence_quote,source_id
C1,하루 두 번 갱신,"twice, daily",S1
"""


def test_deep_research(tmp_path):
    d = folder(tmp_path)
    home = d / "RESEARCH" / "주제"
    home.mkdir(parents=True)
    for name, text in (("02_query_log.csv", QUERY_LOG), ("03_source_catalog.csv", CATALOG), ("04_evidence_ledger.csv", LEDGER)):
        (home / name).write_text(text, encoding="utf-8")
    events = convert("deep-research", str(d))
    assert [ev["query"] for ev in events if is_search(ev)] == ["첫 검색", "둘째 검색"]
    found = [(ev["name"], ev["query"]) for ev in of(events, "collect") if not is_search(ev)]
    assert found == [("가 문서", "첫 검색"), ("나 문서", "첫 검색")]
    assert [ev["source"] for ev in of(events, "read")] == ["https://a.org/x"]          # 본 날짜가 있는 것만
    first = next(ev for ev in of(events, "collect") if ev["name"] == "가 문서")
    assert (first["note"], first["quote"]) == ("등급 A · 근거로 댄 주장: 하루 두 번 갱신", "twice, daily")
    assert of(events, "judge") == []                                                     # 쓸모 판정은 원본에 없음
    assert of(events, "filter") == [] and problems(events) == []


REAL_LOG = """n,type,query_or_url,result
1,search,"실행 기록 검색",찾음
2,search,"파일에만 있는 검색",못 찾음
F1,fetch,https://d.org/z,성공
F2,fetch,https://e.org/1,성공
F3,fetch,https://e.org/2,실패 (ECONNREFUSED)
F4,fetch,https://e.org/3,일부만
B1,bash,헤더 확인 시도,거절됨
"""
REAL_CATALOG = """id,name,url,grade,opened,notes
S1,가 문서,https://a.org/x ; https://a.org/x2,B,yes,공식
S2,나 문서,https://b.org/y,C,no (검색 요약),
"""
REAL_LEDGER = """claim_id,type,claim,sources,confidence
E1,C1,두 시간마다 갱신,S1 (+검색),높음
E2,C1,번호 없는 주장,b.org (opened),중간
E3,C1,다른 번호,S12,중간
"""


@pytest.mark.parametrize("with_log", [False, True])
def test_deep_research_real_columns(tmp_path, with_log):
    """실제 실행의 칸 이름(지시문과 다름). 연 줄은 검색이 아님."""
    d = folder(tmp_path, **({"run__jsonl": jsonl(RAW)} if with_log else {}))
    for name, text in (("02_query_log.csv", REAL_LOG), ("03_source_catalog.csv", REAL_CATALOG), ("04_evidence_ledger.csv", REAL_LEDGER)):
        (d / name).write_text(text, encoding="utf-8")
    events = convert("deep-research", str(d), at="2026-12-16")
    assert sorted(ev["query"] for ev in events if is_search(ev)) == ["실행 기록 검색", "파일에만 있는 검색"]
    got = {ev["source"]: ev["result"] for ev in of(events, "read")}
    assert len(got) == len(of(events, "read"))                        # 두 기록에 다 있는 주소를 두 번 적지 않음
    want = {"https://e.org/1": "read", "https://e.org/2": "open-failed", "https://e.org/3": "open-unknown"}
    # RAW의 호출에는 결과가 없어 파일에 적힌 판정(성공)을 씀. 주소가 둘인 줄의 yes는 어느 주소인지 몰라 읽음으로 안 옮김
    assert got == {**want, "https://d.org/z": "read"}
    assert [ev["reason"] for ev in of(events, "skip")] == ["no (검색 요약)"]
    first = next(ev for ev in of(events, "collect") if ev["name"] == "가 문서")
    assert first["note"] == "등급 B · 근거로 댄 주장: 두 시간마다 갱신"
    assert "검색도 열기도 아닌 줄 1개(bash: 헤더 확인 시도)" in events[0]["plan"]["not_reproduced"]
    assert "이어지지 않는 주장 2개" in events[0]["plan"]["not_reproduced"]


def test_unknown_query_column_stops(tmp_path):
    """검색어 칸을 못 찾으면 '기록 없음'으로 채워 세지 않고 멈춤."""
    d = folder(tmp_path)
    (d / "02_query_log.csv").write_text("n,what\n1,검색\n", encoding="utf-8")
    with pytest.raises(ConvertError, match="query 칸을 못 찾음"):
        convert("deep-research", str(d), at="2026-12-16")


@pytest.mark.parametrize("in_csv, in_log, searches", [(2, 1, 2), (1, 2, 2), (2, 2, 2), (3, 0, 3)])
def test_repeated_query_is_matched_one_to_one(tmp_path, in_csv, in_log, searches):
    """같은 검색어는 스킬 파일과 실행 기록을 하나씩 짝짓고 남은 횟수를 잃지 않음."""
    d = folder(tmp_path, run__jsonl=jsonl([use(n + 1, f"s{n}", "WebSearch", query="같은 검색") for n in range(in_log)] or RAW[:1]))
    rows = "".join(f"Q{n},2026-12-16T01:00:0{n}Z,WebSearch,같은 검색,,,\n" for n in range(in_csv))
    (d / "02_query_log.csv").write_text(QUERY_LOG.splitlines()[0] + "\n" + rows, encoding="utf-8")
    events = convert("deep-research", str(d))
    assert [ev["query"] for ev in events if is_search(ev)] == ["같은 검색"] * searches


# ---- recursive-research ----

TIER = """# Fuentes Tier 1

### 1. Guía oficial
- **URL**: https://a.org/x
- **Autor**: W3C
- **Justificación**: documentación oficial

### 2. Segunda
- URL: https://b.org/y
- Justificación: revisada
"""
REJECTED = """# Rechazadas
| Título | URL | Razón |
|---|---|---|
| Blog | https://spam.org/1 | sin autor |
"""


def test_read_sources_shapes():
    def read_sources(text):
        return [{k: r[k] for k in ("url", "title", "why")} for r in skills.read_sources(text)]

    assert read_sources(TIER) == [{"url": "https://a.org/x", "title": "Guía oficial", "why": "documentación oficial"},
                                  {"url": "https://b.org/y", "title": "Segunda", "why": "revisada"}]
    assert read_sources(REJECTED) == [{"url": "https://spam.org/1", "title": "Blog", "why": "sin autor"}]
    korean = "| 출처 | URL | 이유 |\n|---|---|---|\n| 블로그 | https://spam.org/1 | 홍보 글 |\n| 해커톤 쪽 | (여러 곳) | 지시로 제외 |\n"
    assert read_sources(korean) == [{"url": "https://spam.org/1", "title": "블로그", "why": "홍보 글"},
                                    {"url": None, "title": "해커톤 쪽", "why": "지시로 제외"}]
    bullets = "- [Uno](https://a.org/1) — Tier 1\n- **Título**: Dos\n  - **URL**: https://a.org/2\n  - **Motivo**: viejo\n"
    assert [(r["url"], r["why"]) for r in read_sources(bullets)] == [("https://a.org/1", None), ("https://a.org/2", "viejo")]


@pytest.mark.parametrize("with_log", [False, True])
def test_recursive_research(tmp_path, with_log):
    d = folder(tmp_path, **({"run__jsonl": jsonl(RAW)} if with_log else {}))
    home = d / "memoria" / "investigaciones" / "tema"
    home.mkdir(parents=True)
    for name, text in (("hilos.md", "# Hilos\n## Seleccionados\n- Órbitas\n- Mapas\n"), ("fuentes-tier-1.md", TIER), ("fuentes-rechazadas.md", REJECTED)):
        (home / name).write_text(text, encoding="utf-8")
    events = convert("recursive-research", str(d), at="2026-12-16")
    assert events[0]["plan"]["sources"] == ["갈래: Órbitas", "갈래: Mapas"]
    drop, = of(events, "filter", "drop")
    assert drop["reason"] == "sin autor"
    # 출처 파일에 실린 것만으로는 읽었다고 하지 않음
    assert opened_in(events) == ({"https://d.org/z"} if with_log else set())
    assert "열었다는 기록이 없는 것 2개" in events[0]["plan"]["not_reproduced"]
    assert searches_in(events) == int(with_log) and problems(events) == []


# ---- 끝 검사 ----

def test_rejected_bullets_without_address(tmp_path):
    """주소 없이 "이름 — 이유"로만 적은 버린 출처(은하 실제 실행의 꼴)도 이유와 함께 남음."""
    d = folder(tmp_path)
    (d / "hilos.md").write_text("| Candidato | Cob |\n|---|---|\n| H1 Datos | 5 |\n| Otro | 2 |\n\n- ¿Qué ignoro?\n- H1 abierto · H2 abierto\n",
                                encoding="utf-8")
    (d / "fuentes-rechazadas.md").write_text("# Rechazadas\n\n- medium.com (resumen) — blog sin autoría; rechazo\n- otro.com — -\n", encoding="utf-8")
    events = convert("recursive-research", str(d), at="2026-12-16")
    assert [ev["reason"] for ev in of(events, "filter", "drop")] == ["blog sin autoría; rechazo"]
    assert events[0]["plan"]["sources"] == ["갈래: H1 Datos"]                   # 물음이나 상태 줄은 갈래가 아님
    assert "이유가 없는 것: otro.com" in events[0]["plan"]["not_reproduced"]


def test_heading_says_not_opened(tmp_path):
    """출처 파일 머리의 '열지 않음'은 그 파일의 줄에 모두 적용되고, 줄에 따로 적힌 판정이 먼저."""
    d = folder(tmp_path)
    (d / "hilos.md").write_text("- 하나\n", encoding="utf-8")
    (d / "fuentes-tier-3.md").write_text("# Fuentes Tier 3 (검색 결과 요약으로만 봄, 열지 않음)\n\n| 제목 | URL | 비고 |\n|---|---|---|\n"
                                         "| 포럼 | https://a.org/1 | 포럼 답변 |\n| 문서 | https://a.org/2 | 열었으나 PDF 본문 판독 불가 |\n", encoding="utf-8")
    events = convert("recursive-research", str(d), at="2026-12-16")
    assert {ev["source"]: ev["result"] for ev in of(events, "read")} == {"https://a.org/2": "no-text"}
    assert ["열지 않음" in ev["reason"] for ev in of(events, "skip")] == [True]


def test_rejected_reasons_survive_in_any_language(tmp_path):
    """원본에 글로 있는 버린 이유는 잃지 않고, 이유가 빈 것은 버림을 만들지 않음."""
    d = folder(tmp_path)
    (d / "hilos.md").write_text("- 하나\n", encoding="utf-8")
    (d / "fuentes-rechazadas.md").write_text("| 출처 | URL | 이유 |\n|---|---|---|\n| 블로그 | https://spam.org/1 | 홍보 글 |\n"
                                             "| 해커톤 쪽 | (여러 곳) | 지시로 제외 |\n| 빈 것 | https://spam.org/2 | - |\n", encoding="utf-8")
    events = convert("recursive-research", str(d), at="2026-12-16")
    assert [ev["reason"] for ev in of(events, "filter", "drop")] == ["홍보 글", "지시로 제외"]
    assert "이유가 없는 것: https://spam.org/2" in events[0]["plan"]["not_reproduced"]


@pytest.mark.parametrize("text, want", [
    ("ok", "read"), ("성공 (앞부분만 원문 확인)", "read"), ("301 -> https://x.org ok", "read"), ("yes (abstract)", "read"), ("— 열림", "read"),
    ("failed (PDF text not extractable)", "no-text"), ("failed (JS only; title only)", "no-text"), ("opened but empty (JS)", "no-text"),
    ("loaded but JS shell only (no content)", "no-text"), ("열렸으나 본문 판독 불가", "no-text"), ("(바이너리, 읽지 못함)", "no-text"),
    ("FAILED 403", "open-failed"), ("(403)", "open-failed"), ("실패 (ECONNREFUSED :443)", "open-failed"), ("no(실패)", "open-failed"),
    ("no", "not-opened"), ("no (search snippet)", "not-opened"), ("via S6 only (paper not opened)", "not-opened"), ("동료심사(스니펫만)", "not-opened"),
    ("Peer-reviewed; sólo resultado de búsqueda", "not-opened"), ("Preprint; sólo búsqueda", "not-opened"), ("열지 않음", "not-opened"),
    ("", None), ("302 리다이렉트", None), ("끝 약 6천 자는 읽지 못함", None), ("두 번에 나눔", None)])
def test_verdict_words(text, want):
    """실제 실행에서 나온 판정 글(deep-research 검색 기록·출처 목록, 답의 '연 곳')."""
    assert verdict(text) == want


@pytest.mark.parametrize("text, want", [
    ("열리지 않음", "open-failed"), ("안 열림", "open-failed"), ("열 수 없음", "open-failed"), ("열지 못함", "open-failed"),
    ("접속 불가", "open-failed"), ("성공하지 못함", "open-failed"), ("성공 못 함", "open-failed"), ("not ok", "open-failed"),
    ("couldn't open", "open-failed"), ("could not be opened", "open-failed"), ("unsuccessful", "open-failed"),
    ("못 읽음", "no-text"), ("못읽음", "no-text"), ("읽을 수 없음", "no-text"), ("읽히지 않음", "no-text"), ("열림, 본문 못 읽음", "no-text"),
    ("읽지 않음", "not-opened"), ("안 읽음", "not-opened"), ("읽음 아님", "not-opened"), ("opened but not read", "not-opened"),
    ("never opened", "not-opened"), ("unopened", "not-opened"),
    ("읽음 여부 미확인", "unsure"), ("성공 여부 모름", "unsure"), ("열렸는지 확인 못 함", "unsure"), ("미확인", "unsure"), ("열림 (미확인)", "unsure"),
    ("성공?", "unsure"), ("ok?", "unsure"), ("실패 여부 불명", "unsure"), ("not confirmed", "unsure"), ("unknown", "unsure"),
    ("no success", "open-failed"), ("성공이 아니었음", "unsure"),
    ("실패 없음, 성공", "read"), ("오류 없이 열림", "read"), ("ok, no errors", "read"), ("성공, 못 찾은 값 있음", "read"),
    ("열렸으나 다른 논문이라 쓰지 않음", "read"), ("성공 (라이선스 미확인)", "read"), ("성공", "read"), ("읽음", "read"), ("opened", "read")])
def test_negated_and_unsure_words_are_not_success(text, want):
    """부정·미확인은 성공이 아님. 성공 낱말은 부정이 붙지 않았을 때만 성공."""
    assert verdict(text) == want


@pytest.mark.parametrize("ok, result", [(None, "open-unknown"), (True, "open-unknown"), (False, "open-failed")])
def test_unsure_never_becomes_read(tmp_path, ok, result):
    """원본이 '읽음 여부 미확인'이라고 하면 실행 기록이 오류 없이 끝났어도 읽음으로 올리지 않음."""
    url = "https://a.org/x"
    d = folder(tmp_path, **({} if ok is None else {"run__jsonl": jsonl(raw_call(1, url, not ok))}))
    (d / "02_query_log.csv").write_text(f"no,kind,query_or_url,result\n1,open,{url},읽음 여부 미확인\n", encoding="utf-8")
    event, = of(convert("deep-research", str(d), at="2026-12-16"), "read")
    assert event["result"] == result and "읽음 여부 미확인" in event["note"]


@pytest.mark.parametrize("text, want", [
    ("포럼 답변", None), ("동료 심사 논문, TLE 오차 증가율", None), ("SGP4 오류 분석, 404개 위성", None), ("2차 요약; 1차 정책으로 대체 확인", None),
    ("열었으나 PDF 본문 판독 불가", "no-text"), ("공개 오픈소스 트래커; 열지 않음", "not-opened"), ("HTTP 403", "open-failed")])
def test_verdict_in_prose_is_only_about_opening(text, want):
    """설명 글에서는 주제 이야기의 '오류'·숫자를 실패로 읽지 않음."""
    assert verdict(text, prose=True) == want


@pytest.mark.parametrize("docs, want", [
    ([["read"], ["no-text"]], "no-text"), ([["no-text"], ["read"]], "no-text"), ([["read"], ["not-opened"]], "not-opened"),
    ([["open-failed", "read"]], "read"), ([[None], ["read"]], "read"), ([[None]], None)])
def test_documents_that_disagree(docs, want):
    """문서끼리 다르면 실패·열지 않음이 이김(차례와 상관없이). 한 문서 안에서 실패 뒤 다시 연 것은 읽음."""
    said = Said(key_of)
    for n, doc in enumerate(docs):
        said.add_document(f"문서{n}", [("https://a.org/x", w, "글") for w in doc])
    assert (said.get("https://a.org/x") or [None])[0] == want


def test_paired_documents_that_disagree_per_call():
    said = Said(key_of)
    said.add_document("가", [("https://a.org/x", w, "글") for w in ("read", "read")], calls=True)
    said.add_document("나", [("https://a.org/x", w, "글") for w in ("no-text", "read")], calls=True)
    assert [v[0] for v in said.per_call("https://a.org/x", [None, None])] == ["no-text", "read"]


def raw_call(i, url, error=False):
    return [use(i, f"f{i}", "WebFetch", url=url, prompt="p"),
            {"type": "user", "timestamp": T.format(i), "message": {"content": [{"type": "tool_result", "tool_use_id": f"f{i}", "is_error": error}]}}]


REPEAT_LOG = "no,kind,query_or_url,result\n"


@pytest.mark.parametrize("rows, oks, want", [
    (["failed 403", "ok"], None, ["open-failed", "read"]),                      # 검토 3/3의 예: 처음 실패는 실패로 남음
    (["ok", "failed 403"], None, ["read", "open-failed"]),
    (["failed 403", "", "ok"], None, ["open-failed", "open-unknown", "read"]),
    (["failed (PDF text not extractable)", "ok"], [True, True], ["no-text", "read"]),      # 실행 기록은 둘 다 오류 없음
    (["failed 403", "ok"], [False, True], ["open-failed", "read"]),
    (["failed 403", "ok"], [True, True, True], ["open-unknown", "open-unknown", "read"]),  # 수가 달라 어느 번이 실패인지 모름
    (["ok"], [False, True], ["open-failed", "read"]), (["failed 403"], [True, True], ["open-failed", "open-failed"]),
])
def test_repeated_opens_are_judged_one_by_one(tmp_path, rows, oks, want):
    """같은 주소를 여러 번 연 것은 호출마다 따로 판정: 뒤의 성공이 앞의 실패를 덮지 않음."""
    url = "https://a.org/x"
    log = [x for i, ok in enumerate(oks or [], 1) for x in raw_call(i, url, not ok)]
    d = folder(tmp_path, **({"run__jsonl": jsonl(log)} if oks else {}))
    (d / "02_query_log.csv").write_text(REPEAT_LOG + "".join(f"{n},open,{url},{r}\n" for n, r in enumerate(rows)), encoding="utf-8")
    events = convert("deep-research", str(d), at="2026-12-16")
    assert [ev["result"] for ev in of(events, "read")] == want and len(opened_in(events)) == 1


def test_repeated_handed_pages_are_judged_one_by_one(tmp_path):
    """하위 에이전트에게 두 번 맡긴 주소: 답의 두 줄을 차례대로 짝지음."""
    steps = [step(n, "Agent", f"g{n}", description="d", subagent_type="web-fetch", urls=["https://b.org/y"]) for n in (1, 2)]
    answer = "# 답\n## 검색과 연 곳\n1. 열기 실패: https://b.org/y (인증서 오류)\n2. 연 곳: https://b.org/y\n"
    events = convert("claude", str(folder(tmp_path, steps__jsonl=jsonl(steps), found__md=answer)))
    assert [ev["result"] for ev in of(events, "read")] == ["open-failed", "read"]


def test_written_failure_beats_clean_tool_result(tmp_path):
    """도구가 오류 없이 끝났어도 원본에 실패·열지 않음이 적혀 있으면 그 판정을 따르고 어긋남을 적음."""
    log = [x for i, (u, e) in enumerate([("https://a.org/pdf", False), ("https://a.org/no", False), ("https://a.org/ok", False),
                                         ("https://a.org/err", True), ("https://a.org/twice", True), ("https://a.org/twice", False),
                                         ("https://hop.org/x", False)], 1) for x in raw_call(i, u, e)]
    d = folder(tmp_path, run__jsonl=jsonl(log), found__md="# 답\n## 검색과 연 곳\n- https://doi.org/1 → hop.org — 내용 없음\n")
    (d / "02_query_log.csv").write_text("no,kind,query_or_url,result\n1,open,https://a.org/pdf,failed (PDF text not extractable)\n"
                                        "2,open,https://a.org/ok,ok\n3,open,https://a.org/err,ok\n4,open,https://a.org/twice,ok\n", encoding="utf-8")
    (d / "03_source_catalog.csv").write_text("id,source,url,grade,opened\nS1,안 연 것,https://a.org/no,B,no (search snippet)\n"
                                             "S2,둘,https://a.org/ok,A,yes\n", encoding="utf-8")
    events = convert("deep-research", str(d))
    got = [(ev["source"], ev["result"], str(ev.get("note", "")).startswith("어긋남: ")) for ev in of(events, "read")]
    assert got == [("https://a.org/pdf", "no-text", True), ("https://a.org/no", "open-unknown", True), ("https://a.org/ok", "read", False),
                   ("https://a.org/err", "open-failed", True), ("https://a.org/twice", "open-failed", False),
                   ("https://a.org/twice", "read", False), ("https://hop.org/x", "no-text", True)]
    assert "not extractable" in of(events, "read")[0]["note"]
    # 실행 기록에서 먼저 모은 주소에도 출처 목록의 이름·등급이 붙고, 목록에 있던 것임이 남음
    first = next(ev for ev in of(events, "collect") if ev["source"] == "https://a.org/ok")
    assert (first["name"], first["note"], first["from"][1]) == ("둘", "등급 A", "출처 목록")


# ---- 조사 스킬의 실제 실행(eval/runs에 보관한 것, 이슈 #101) ----


def results(events):
    return {ev["source"]: ev["result"] for ev in of(events, "read")}


@pytest.mark.parametrize("skill, task, kind, searches, opened, not_read", [
    ("deep-research", "galaxy", "deep-research", 11, 13, {
        "https://www.kaggle.com/competitions/galaxy-zoo-the-galaxy-challenge/overview/evaluation": "no-text",
        "https://arxiv.org/pdf/2102.08414": "no-text", "https://arxiv.org/pdf/1503.07077": "no-text"}),
    ("deep-research", "dalmeong", "deep-research", 24, 19, {
        "https://api.nasa.gov/": "no-text", "https://services.swpc.noaa.gov/products/": "open-failed"}),
    ("deep-research", "iss", "deep-research", 19, 12, {"http://api.open-notify.org/": "open-failed"}),
    ("recursive-research", "iss", "recursive-research", 18, 16, {
        "http://open-notify.org/Open-Notify-API/ISS-Location-Now/": "open-failed",
        "https://www.aiaahouston.org/Horizons/ISSpredictionAccuracyR1.pdf": "no-text"}),
    ("scholar-deep-research", "dalmeong", "scholar", 41, 19, {
        "https://esahubble.org/copyright/": "open-failed", "https://doi.org/10.1016/j.chb.2021.107008": "no-text",
        "https://linkinghub.elsevier.com/retrieve/pii/S0747563221003319": "no-text",
        "https://www.tandfonline.com/doi/full/10.1080/0144929X.2026.2651109": "open-failed"}),
])
def test_real_skill_runs(skill, task, kind, searches, opened, not_read):
    """검색·연 주소 수는 실행 기록에서 grep으로 센 수, 못 읽은 주소는 스킬 파일과 답을 눈으로 읽어 적은 것."""
    events = convert(kind, str(RUNS / task / skill))
    assert (searches_in(events), len(opened_in(events))) == (searches, opened) and problems(events) == []
    assert {u: r for u, r in results(events).items() if r != "read"} == not_read


@pytest.mark.parametrize("task, searches, opened, rejected, threads", [("iss", 18, 16, 5, 5), ("dalmeong", 28, 12, 6, 6), ("galaxy", 14, 21, 6, 5)])
def test_real_recursive_runs(task, searches, opened, rejected, threads):
    """버린 출처 파일의 줄 수와 갈래 수(H1…)는 원본 파일을 눈으로 센 것."""
    events = convert("recursive-research", str(RUNS / task / "recursive-research"))
    assert (searches_in(events), len(opened_in(events))) == (searches, opened) and problems(events) == []
    assert len([ev for ev in of(events, "filter", "drop") if ev["stage"] == 1]) == rejected
    assert len(events[0]["plan"]["sources"]) == threads


def test_real_catalog_is_attached_to_pages_opened_first():
    """우주정거장 deep-research: 출처 목록 24줄이 모두 후보로 남고, 먼저 연 12개에도 등급이 붙음."""
    events = convert("deep-research", str(RUNS / "iss" / "deep-research"))
    listed = [ev for ev in of(events, "collect") if "출처 목록" in ev["from"]]
    assert len(listed) == 24 and all(ev["note"].startswith("등급 ") for ev in listed)
    assert len([ev for ev in listed if ev["source"] in opened_in(events)]) == 12


def test_real_unopened_sources_without_log(tmp_path):
    """우주정거장 recursive-research의 출처 파일만으로 옮기면: 열지 않았다고 적힌 것은 읽음이 아님."""
    shutil.copytree(RUNS / "iss" / "recursive-research" / "memoria", tmp_path / "iss" / "memoria")
    events = convert("recursive-research", str(tmp_path / "iss"), at="2026-12-16")
    assert results(events) == {"https://www.aiaahouston.org/Horizons/ISSpredictionAccuracyR1.pdf": "no-text"}
    assert len(of(events, "skip")) == 5 + 2                  # 3등급 파일 머리 "열지 않음" 6개 중 PDF를 뺀 5, 2등급의 "열지 않음" 2
    assert len(of(events, "filter", "drop")) == 5


def test_private_text_is_masked(tmp_path):
    d = folder(tmp_path, found__md=ANSWER.replace("첫째 이유", "/Users/alice/x 에 둠, a@b.com"), run__json='{"date": "2026-12-16"}')
    (d / "found.md.log").write_text(LOG, encoding="utf-8")
    text = json.dumps(convert("codex", str(d)), ensure_ascii=False)
    assert "alice" not in text and "a@b.com" not in text and "(가림" in text


def test_urls_that_merge_when_masked_stop(tmp_path):
    """주소 안의 계정 정보도 가리고, 가려서 두 주소가 하나가 되면(셈이 달라짐) 멈춤."""
    d = folder(tmp_path, run__json='{"date": "2026-12-16"}')
    (d / "found.md.log").write_text("web search: https://a.org/?email=a@b.com\n", encoding="utf-8")
    assert opened_in(convert("codex", str(d))) == {"https://a.org/?email=(가림)"}
    (d / "found.md.log").write_text("web search: https://a.org/?email=a@b.com\nweb search: https://a.org/?email=c@d.com\n", encoding="utf-8")
    with pytest.raises(ConvertError, match="셈이 다름"):
        convert("codex", str(d))


def test_unmaskable_secret_is_not_in_error(tmp_path, capsys):
    d = folder(tmp_path, run__json='{"date": "2026-12-16"}')
    (d / "found.md.log").write_text("web search: https://a.org/r?next=https%253A%252F%252Fb.org%252F%253Ftoken%253DTOPSECRET9\n", encoding="utf-8")
    assert main(["codex", str(d), str(tmp_path / "o.jsonl")]) == 1
    shown = "".join(capsys.readouterr())
    assert "TOPSECRET9" not in shown and "사건 2의 'source' 칸" in shown and not (tmp_path / "o.jsonl").exists()


def test_system_text_stops_conversion(tmp_path, capsys):
    d = folder(tmp_path, found__md=ANSWER.replace("첫째 이유", "system-reminder 글"), run__json='{"date": "2026-12-16"}')
    (d / "found.md.log").write_text(LOG, encoding="utf-8")
    out = tmp_path / "out.jsonl"
    assert main(["codex", str(d), str(out)]) == 1
    assert not out.exists() and "공개하면 안 되는 글" in capsys.readouterr().err


def test_count_mismatch_stops():
    out = Out("r", "t", "2026-12-16", "목적")
    out.search("하나")
    with pytest.raises(ConvertError, match="셈이 다름"):
        out.finish({"searches": 2, "opened": 0})


def test_written_file_passes_check(tmp_path):
    out = tmp_path / "out.jsonl"
    assert main(["codex", str(RUNS / "iss" / "codex"), str(out)]) == 0
    assert check_file(out) == []


# ---- 완화 표시 ----

def converted_events():
    out = Out("r", "t", "2026-12-16", "목적", read_answer(ANSWER))
    out.put_answer()
    return out.finish({"searches": 0, "opened": 0})


def test_relaxed_only_with_mark():
    events = converted_events()
    del events[0]["plan"]["converted_from"]
    assert set(problems(events)) == {"E_PICK_UNREAD"}


def test_unknown_open_only_in_converted_record(events):
    """우리 조사 기록은 성공 여부를 얼버무리지 못함."""
    next(ev for ev in events if ev["step"] == "read")["result"] = "open-unknown"
    assert "E_STEP" in problems(events)


def test_unknown_open_is_refused_by_db(tmp_path):
    path = tmp_path / "r.jsonl"
    dump(convert("codex", str(RUNS / "iss" / "codex")), path)
    db.init(str(tmp_path / "a.db"))
    con = db.connect(str(tmp_path / "a.db"))
    with pytest.raises(db.DbError, match="성공 여부 기록 없음"):
        db.put(con, str(path), 1, "C1")
    con.close()


def test_mark_relaxes_only_pick_unread():
    events = converted_events()
    del events[-1]["reason"]
    assert problems(events) == ["E_NO_REASON"]


@pytest.mark.parametrize("by", ["ai:claude-code(1)", "rule:fogmap.converter", "rule:fogmap.convert2", "rule:fogmap.convert "])
def test_mark_by_others_is_problem_and_not_relaxed(by):
    """우리 조사 기록이 표시를 달아 검사를 피하지 못함. 변환 부품 이름은 글자 그대로 같아야 함."""
    events = copy.deepcopy(converted_events())
    events[0]["by"] = by
    assert Counter(problems(events)) == {"E_CONVERTED_BY": 1, "E_PICK_UNREAD": 4}


def test_events_of_another_author_are_not_relaxed():
    """옮긴 범위안 뒤에 우리 도구가 이어 쓴 사건은 봐주지 않고, 섞인 것 자체도 문제."""
    events = copy.deepcopy(converted_events())
    last = next(ev for ev in reversed(events) if ev["step"] == "pick")
    last["by"] = "ai:claude-code(1)"
    assert Counter(problems(events)) == {"E_CONVERTED_BY": 1, "E_PICK_UNREAD": 1}


def test_mark_on_later_scope_is_problem(events):
    """우리 기록이 뒤의 범위안에 표시를 달아도 완화되지 않음."""
    plan = {**events[0]["plan"], "converted_from": "x"}
    at = {k: events[0][k] for k in ("run", "source", "at")}
    events += [{"seq": len(events) + 1, **at, "by": "rule:fogmap.convert", "step": "scope", "result": "w", "reason": "r", "plan": plan},
               {"seq": len(events) + 2, **at, "by": "ai:x", "step": "pick", "result": "picked", "item": 2, "reason": "r"}]
    assert Counter(problems(events)) == {"E_CONVERTED_BY": 1, "E_PICK_UNREAD": 1}


# ---- 찾기 도구(이슈 #113) ----

SCOUT = [
    {"at": "2026-12-17T01:00:00Z", "where": "가 찾기", "query": "별 사진", "searched": ["별", "별 사진 도구"], "results": [
        {"name": "하나", "url": "https://a.org/x", "score": 0.9, "dropped": None},
        {"name": "둘", "url": "https://b.org/y", "score": 0.0, "dropped": "필수 낱말이 없음"}]},
    {"at": "2026-12-17T01:01:00Z", "where": "가 찾기", "query": "별 지도", "searched": [], "results": [
        {"name": "둘", "url": "https://b.org/y/", "score": 0.1, "dropped": "필수 낱말이 없음"}]},
    {"at": "2026-12-17T01:02:00Z", "where": "가 찾기", "query": "별 표", "searched": None, "results": None},
    {"at": "2026-12-17T01:03:00Z", "open": "https://a.org/x", "ok": True},
    {"at": "2026-12-17T01:03:00Z", "open": "https://c.org/z", "ok": False},
    {"at": "2026-12-17T01:04:00Z", "open": "https://d.org/w", "ok": None},
]


def test_scout_searches_results_and_drops(tmp_path):
    events = convert("scout", str(folder(tmp_path, searches__jsonl=jsonl(SCOUT))), at="2026-12-17")
    assert (searches_in(events), len(opened_in(events))) == (3, 3)
    assert [(e["query"], e.get("note")) for e in events if is_search(e)] == [
        ("별 사진", "도구가 만든 검색어: 별 / 별 사진 도구"), ("별 지도", "도구가 검색어를 만들지 못함"), ("별 표", None)]
    cands = [e for e in of(events, "collect") if not is_search(e)]
    assert [(e["name"], e.get("query"), e.get("rank_score")) for e in cands] == [
        ("하나", "별 사진", 0.9), ("둘", "별 사진", 0.0), ("https://c.org/z", None, None), ("https://d.org/w", None, None)]
    assert [(e["item"], e["reason"]) for e in of(events, "filter", "drop")] == [(cands[1]["item"], "필수 낱말이 없음")]
    assert [e["result"] for e in of(events, "read")] == ["read", "open-failed", "open-unknown"]
    assert "결과 목록 기록 없음인 검색 1번" in events[0]["plan"]["not_reproduced"]
    assert problems(events) == []


def test_scout_low_rank_is_not_a_drop(tmp_path):
    rows = [{**SCOUT[0], "results": [{"name": "하나", "url": "https://a.org/x", "score": 0.0, "dropped": None}]}]
    events = convert("scout", str(folder(tmp_path, searches__jsonl=jsonl(rows))))
    assert of(events, "filter") == [] and of(events, "pick") == []


@pytest.mark.parametrize("text", ["", "\n\n"])
def test_scout_empty_record_fails(tmp_path, text):
    with pytest.raises(ConvertError, match="비어 있음"):
        convert("scout", str(folder(tmp_path, searches__jsonl=text)))


def test_scout_missing_record_fails(tmp_path):
    with pytest.raises(ConvertError, match="searches.jsonl"):
        convert("scout", str(folder(tmp_path, found__md=ANSWER)))


def test_scout_answer_says_unreadable(tmp_path):
    """실행 기록은 오류 없이 끝났어도 답에 읽지 못했다고 적혀 있으면 읽음으로 세지 않음."""
    found = "## 검색과 연 곳\n1. https://a.org/x (읽지 못함)\n"
    events = convert("scout", str(folder(tmp_path, searches__jsonl=jsonl(SCOUT[3:4]), found__md=found)))
    assert [e["result"] for e in of(events, "read")] != ["read"]


def test_scout_result_without_url_is_not_a_candidate(tmp_path):
    rows = [{**SCOUT[0], "results": [{"name": "이름만", "url": None, "score": None, "dropped": "V1 failed"},
                                     {"name": "하나", "url": "https://a.org/x", "score": 0.5, "dropped": None}]}]
    events = convert("scout", str(folder(tmp_path, searches__jsonl=jsonl(rows))))
    assert [e["name"] for e in of(events, "collect") if not is_search(e)] == ["하나"] and of(events, "filter") == []
    assert "주소를 주지 않아 후보로 옮기지 않은 결과 1개" in events[0]["plan"]["not_reproduced"]
