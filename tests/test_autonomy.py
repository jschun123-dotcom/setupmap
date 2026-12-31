"""확인 요청 세기와 질문 파일 계약(이슈 #116): 사람이 쓰지 않은 범위안 하나가 확인 요청 하나, 바로 다음 사건으로 나눔."""

import json
from pathlib import Path

import pytest

from fogmap import autonomy as au

ROOT = Path(__file__).resolve().parents[1]
PLAN = {"purpose": "요리 앱", "sources": ["요리법 목록", "논문 DB"], "verify_lists": ["요리 자료 모음"], "stop_rule": "새 후보 0", "unexplored": ["유료 책"]}


def ev(seq, step, result, by="ai:opus-5.5", **kw):
    return {"seq": seq, "run": "r-01", "step": step, "result": result, "by": by, "source": "s", "at": "2026-12-17", **kw}


def scope(seq, by="ai:opus-5.5", **kw):
    return ev(seq, "scope", "written", by, plan=PLAN, **kw)


SKIP = dict(step="human", result="scope-unconfirmed", reason="사람 없음")


def test_each_kind_by_next_event():
    events = [ev(1, "human", "asked", "ai:총괄(지시문)"),
              scope(2), ev(3, **SKIP),                                   # 확인 없이 진행
              ev(4, "collect", "candidate", item=1, name="a"),
              scope(5, reason="볼 곳 더함"), ev(6, "human", "scope-ok", "human:사용자"),   # 사람이 답함
              scope(7, reason="또 더함"), ev(8, "collect", "candidate", item=2, name="b"),   # 확인 기록 없음
              scope(9, "human:사용자"),                                  # 사람이 쓴 범위안은 확인 요청이 아님
              scope(10, reason="빈 자리")]                               # 마지막: 답 기다림
    assert au.count(events) == {"asked": 4, "unconfirmed": 1, "answered": 1, "human_other": 0, "pending": 1, "none": 1}


def test_agent_entry_run_keeps_count_and_is_left_out_of_tally():
    """에이전트 입구 조사(PR #210 검토 2/2 지적 1): 확인 요청 수(count)의 뜻은 그대로(건너뜀은 확인 없이로 셈),
    자율 집계(tally)에서는 조사째로 빠지고 건너뛴 수만 따로. 확인을 다 건너뛴 조사가 '요청 0'으로 보이지 않음."""
    from fogmap.record import AGENT_ENTRY_BY
    events = [scope(1), ev(2, "human", "scope-unconfirmed", AGENT_ENTRY_BY, reason="에이전트 입구"),
              scope(3, reason="볼 곳 더함"), ev(4, "human", "scope-unconfirmed", AGENT_ENTRY_BY, reason="에이전트 입구")]
    assert au.count(events) == {"asked": 2, "unconfirmed": 2, "answered": 0, "human_other": 0, "pending": 0, "none": 0}
    assert au.tally(events) == {"agent_entry_run": True, "skipped": 2}


def test_tally_of_ordinary_run_is_count():
    events = [scope(1), ev(2, **SKIP), scope(3, reason="더함"), ev(4, "human", "scope-ok", "human:사용자")]
    assert au.tally(events) == au.count(events) == {"asked": 2, "unconfirmed": 1, "answered": 1, "human_other": 0,
                                                     "pending": 0, "none": 0}


def test_cli_count_marks_agent_entry_run(tmp_path, capsys):
    from fogmap.record import AGENT_ENTRY_BY
    rec = tmp_path / "r.jsonl"
    rec.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in
                           [scope(1), ev(2, "human", "scope-unconfirmed", AGENT_ENTRY_BY, reason="x")]), encoding="utf-8")
    assert au.main(["count", str(rec)]) == 0
    assert json.loads(capsys.readouterr().out) == {"agent_entry_run": True, "skipped": 1}


def test_skip_written_as_human_is_not_unconfirmed():
    assert au.count([scope(1), ev(2, "human", "scope-unconfirmed", "human:누구", reason="x")]) == \
        {"asked": 1, "unconfirmed": 0, "answered": 0, "human_other": 1, "pending": 0, "none": 0}


@pytest.mark.parametrize("result, kind", [("scope-ok", "answered"), ("scope-fix", "answered"), ("asked", "human_other"), ("question", "human_other")])
def test_only_confirm_or_fix_is_an_answer(result, kind):
    """사람이 범위를 받아들이거나 고친 것만 사람 답. 되묻기만 한 것은 확인을 마친 것이 아님(PR #130 검토 1/2 지적 3)"""
    c = au.count([scope(1), ev(2, "human", result, "human:사용자", quote="이건 뭔가요?")])
    assert c[kind] == 1 and c["asked"] == 1 and sum(c[k] for k in au.KINDS) == 1


def test_ai_instruction_after_scope_is_not_an_answer():
    """총괄·다른 AI의 지시문(human 단계지만 by가 ai:)은 사람 답이 아님"""
    assert au.count([scope(1), ev(2, "human", "scope-ok", "ai:총괄(지시문)")]) == \
        {"asked": 1, "unconfirmed": 0, "answered": 0, "human_other": 0, "pending": 0, "none": 1}


def test_no_scope_no_asks():
    assert au.count([ev(1, "human", "asked", "ai:총괄(지시문)")])["asked"] == 0


def test_order_is_by_seq_not_by_line(tmp_path):
    p = tmp_path / "r.jsonl"
    p.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in [ev(2, **SKIP), scope(1)]) + "\n\n", encoding="utf-8")
    assert au.count(au.read_events(p))["unconfirmed"] == 1


def test_broken_line_stops(tmp_path):
    p = tmp_path / "r.jsonl"
    p.write_text('{"seq":1}\n{깨짐\n', encoding="utf-8")
    with pytest.raises(au.AutonomyError, match=":2:"):
        au.read_events(p)


@pytest.mark.parametrize("run", ["iss/fogmap-v4", "galaxy/fogmap-v4", "moonquake/fogmap-v4"])
def test_kept_runs_asked_once_without_confirmation(run):
    """넷째 판 평가 실행: 범위안 한 번, 사람이 없어 확인 없이 진행(기록의 scope 수와 scope-unconfirmed 수에서 셈)"""
    events = au.read_events(ROOT / "eval" / "runs" / run / "record.jsonl")
    scopes = sum(1 for e in events if e["step"] == "scope" and not e["by"].startswith("human:"))
    skips = sum(1 for e in events if e["step"] == "human" and e["result"] == "scope-unconfirmed")
    assert au.count(events) == {"asked": scopes, "unconfirmed": skips, "answered": 0, "human_other": 0, "pending": 0, "none": scopes - skips}


def test_questions_show_waiting_plan(tmp_path):
    events = [ev(1, "human", "asked", "ai:총괄(지시문)"), scope(2, note="전체 판단: 웹 앱")]
    text, template = au.questions(events)
    for word in ("r-01", "사건 2", "요리 앱", "요리법 목록, 논문 DB", "요리 자료 모음", "새 후보 0", "유료 책", "전체 판단: 웹 앱", "scope-ok", "scope-fix"):
        assert word in text
    assert template == {"run": "r-01", "seq": 2, "result": "", "by": "human:", "say": ""}
    p = tmp_path / "r.jsonl"
    p.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events), encoding="utf-8")
    assert au.main(["questions", str(p), "--out", str(tmp_path / "q.md"), "--answers", str(tmp_path / "a.json")]) == 0
    assert (tmp_path / "q.md").read_text(encoding="utf-8") == text
    assert json.loads((tmp_path / "a.json").read_text(encoding="utf-8")) == template


def test_questions_again_keeps_filled_answers(tmp_path, capsys):
    """같은 --answers 경로로 다시 돌려도 사람이 채운 답 파일은 그대로(PR #130 검토 2/2 지적 1). 질문 파일은 다시 냄."""
    p, q, a = tmp_path / "r.jsonl", tmp_path / "q.md", tmp_path / "a.json"
    p.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in [scope(1)]), encoding="utf-8")
    args = ["questions", str(p), "--out", str(q), "--answers", str(a)]
    assert au.main(args) == 0
    filled = json.dumps({"run": "r-01", "seq": 1, "result": "scope-fix", "by": "human:사용자", "say": "논문 DB 빼고 요리 블로그"},
                        ensure_ascii=False).encode("utf-8")
    a.write_bytes(filled)
    q.unlink()
    assert au.main(args) == 0
    assert a.read_bytes() == filled and q.is_file()
    assert "그대로 둠" in capsys.readouterr().out


def test_questions_same_file_spelled_differently_keeps_answers(tmp_path, monkeypatch, capsys):
    """--out과 --answers가 표기만 다른 같은 파일이면 쓰기 전에 거부, 사람이 채운 답은 그대로(PR #130 검토 3/2 지적 1)."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "r.jsonl").write_text(json.dumps(scope(1), ensure_ascii=False), encoding="utf-8")
    filled = json.dumps({"run": "r-01", "seq": 1, "result": "scope-ok", "by": "human:사용자", "say": ""}, ensure_ascii=False).encode("utf-8")
    (tmp_path / "answers.json").write_bytes(filled)
    for out in ("./answers.json", "answers.json", str(tmp_path / "answers.json")):
        assert au.main(["questions", "r.jsonl", "--out", out, "--answers", "answers.json"]) == 1
        assert (tmp_path / "answers.json").read_bytes() == filled
    assert "같은 파일" in capsys.readouterr().err


@pytest.mark.parametrize("events", [[scope(1), ev(2, **SKIP)], [scope(1, "human:사용자")], []])
def test_no_waiting_no_questions(events):
    with pytest.raises(au.AutonomyError, match="기다리는"):
        au.questions(events)


WAIT = [scope(1), ev(2, "collect", "candidate", item=1, name="a"), scope(3, reason="더함")]


@pytest.mark.parametrize("change, word", [
    ({}, None), ({"result": "scope-fix", "say": "논문 DB 빼기"}, None),
    ({"seq": 1}, "다름"), ({"run": "x"}, "다름"), ({"result": "ok"}, "result"), ({"by": "ai:opus"}, "human:"), ({"by": "human: "}, "human:"),
    ({"result": "scope-fix"}, "say"), ({"extra": 1}, "칸"),
])
def test_answer_file_must_match_waiting(change, word):
    answer = {"run": "r-01", "seq": 3, "result": "scope-ok", "by": "human:사용자", "say": "", **change}
    if word is None:
        au.check_answer(answer, WAIT)
    else:
        with pytest.raises(au.AutonomyError, match=word):
            au.check_answer(answer, WAIT)
