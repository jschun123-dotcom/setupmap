"""조사 기록에서 사람 확인을 청한 지점을 세고, 답을 기다리는 지점을 질문 파일로 냄(이슈 #116, 자율 승격).

    python -m fogmap.autonomy count <record.jsonl>
    python -m fogmap.autonomy questions <record.jsonl> [--out questions.md] [--answers answers.json]

--answers 경로에 답 파일이 이미 있으면(사람이 채웠을 수 있음) 다시 돌려도 덮어쓰지 않고 그대로 둠(질문 파일만 다시 냄).

확인 요청 지점: 사람이 쓰지 않은(by가 human:이 아닌) 범위안(scope) 사건 하나마다 하나. 스킬 규칙상 범위안을 적거나 바꿀 때마다
바로 다음 사건으로 사람 확인 또는 확인 건너뜀을 남겨야 하므로(fogmap.record의 human, 기록 검사 E_SCOPE_UNCONFIRMED·E_SCOPE_CHANGE_UNCONFIRMED),
범위안 하나가 곧 확인을 청한 곳 하나다. 범위안 바로 다음 사건으로 무엇이 남았나에 따라 넷으로 나눔:
- unconfirmed: human 단계 scope-unconfirmed(사람이 없어 확인 없이 진행. 평가 실행은 모두 이것)
- answered: human 단계이고 by가 human:, result가 scope-ok 또는 scope-fix(사람이 범위를 받아들이거나 고침)
- human_other: human 단계이고 by가 human:이지만 확인·고침이 아님(되묻기 등. 확인을 마친 것으로 보지 않음, PR #130 검토 1/2 지적 3)
- pending: 범위안이 기록의 마지막 사건(사람 도움 실행에서 답을 기다리며 멈춤)
- none: 그 밖(확인 규칙이 생기기 전의 옛 기록 등). 세지만 따로 보임
지금 상황을 묻는 첫 질문(1단계)은 기록에 물었는지 따로 남지 않아 세지 않는다.

에이전트 입구 조사(MCP 툴로 맡겨져 범위 확인 건너뜀의 by가 record.AGENT_ENTRY_BY인 기록)는 확인을 물을 사람이 없는 모양이라
자율 집계에서 통째로 빼고 따로 셈(tally, PR #210 검토 2/2 지적 1). count의 뜻(확인 요청 수)은 그대로 둔다.
"""

import argparse
import json
import os
import sys

from .record import AGENT_ENTRY_BY

KINDS = ("unconfirmed", "answered", "human_other", "pending", "none")
ANSWER_RESULTS = ("scope-ok", "scope-fix")          # 사람 답 파일에 쓸 수 있는 결과(스킬 3단계의 말 그대로)


class AutonomyError(Exception):
    pass


def read_events(path):
    """기록 파일의 사건들(seq 차례). 읽을 수 없는 줄이 있으면 AutonomyError."""
    out = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError as e:
                raise AutonomyError(f"{path}:{n}: JSON이 아님({e})") from None
            if not isinstance(ev, dict):
                raise AutonomyError(f"{path}:{n}: 사건이 객체가 아님")
            out.append(ev)
    return sorted(out, key=lambda ev: ev.get("seq") if isinstance(ev.get("seq"), int) else 0)


def _human_by(ev):
    return isinstance(ev.get("by"), str) and ev["by"].startswith("human:")


def points(events):
    """[(범위안 사건, 종류)] 확인 요청 지점마다."""
    out = []
    for i, ev in enumerate(events):
        if ev.get("step") != "scope" or _human_by(ev):
            continue
        nxt = events[i + 1] if i + 1 < len(events) else None
        if nxt is None:
            kind = "pending"
        elif nxt.get("step") == "human" and nxt.get("result") == "scope-unconfirmed" and not _human_by(nxt):
            kind = "unconfirmed"
        elif nxt.get("step") == "human" and _human_by(nxt):
            kind = "answered" if nxt.get("result") in ANSWER_RESULTS else "human_other"
        else:
            kind = "none"
        out.append((ev, kind))
    return out


def count(events):
    """{"asked": 확인 요청 지점 수, 종류마다 수}"""
    found = points(events)
    return {"asked": len(found), **{k: sum(1 for _, x in found if x == k) for k in KINDS}}


def agent_entry_run(events):
    """에이전트 입구 조사인가: 범위 확인 건너뜀(human scope-unconfirmed) 가운데 by가 AGENT_ENTRY_BY인 것이 하나라도 있음."""
    return any(ev.get("step") == "human" and ev.get("result") == "scope-unconfirmed" and ev.get("by") == AGENT_ENTRY_BY
               for ev in events)


def tally(events):
    """자율 집계에 넣을 값. 보통 조사는 count 그대로, 에이전트 입구 조사는 집계 밖 표시와 건너뛴 수만
    {"agent_entry_run": True, "skipped": 에이전트 입구 건너뜀 수}(확인 요청 수를 내지 않음)."""
    if agent_entry_run(events):
        return {"agent_entry_run": True,
                "skipped": sum(1 for ev in events if ev.get("step") == "human" and ev.get("result") == "scope-unconfirmed"
                               and ev.get("by") == AGENT_ENTRY_BY)}
    return count(events)


def _list(v):
    if isinstance(v, list):
        return ", ".join(map(str, v)) or "없음"
    return str(v) if v not in (None, "") else "없음"


def questions(events):
    """(질문 파일 글, 답 파일 틀). 답을 기다리는 지점이 없으면 AutonomyError."""
    waiting = [ev for ev, kind in points(events) if kind == "pending"]
    if not waiting:
        raise AutonomyError("답을 기다리는 확인 요청이 없음(마지막 사건이 사람이 쓰지 않은 범위안이어야 함)")
    ev = waiting[-1]
    plan = ev.get("plan") if isinstance(ev.get("plan"), dict) else {}
    run = ev.get("run") or "?"
    lines = [f"조사 {run}: 범위안 확인 요청 (사건 {ev.get('seq')})", "",
             "스킬이 조사 범위를 정하고 사람 확인을 기다리며 멈춤.", "아래 범위로 모으기를 시작해도 되는지 답해 주세요.", "",
             f"목적: {_list(plan.get('purpose'))}", f"볼 곳: {_list(plan.get('sources'))}", f"맞춰 볼 목록: {_list(plan.get('verify_lists'))}",
             f"멈춤 기준: {_list(plan.get('stop_rule'))}", f"이름만 알고 안 볼 곳: {_list(plan.get('unexplored'))}"]
    if ev.get("note"):
        lines += ["", f"스킬의 판단: {ev['note']}"]
    if ev.get("reason"):
        lines += [f"범위를 바꾼 까닭: {ev['reason']}"]
    lines += ["", "답하는 법: 답 파일(answers.json)의 result에 둘 중 하나, say에 하고 싶은 말.", "",
              "  scope-ok: 이 범위로 진행", "", "  scope-fix: 고쳐서 진행(say에 더하거나 뺄 볼 곳, 바꿀 기준)", ""]
    template = {"run": run, "seq": ev.get("seq"), "result": "", "by": "human:", "say": ""}
    return "\n".join(lines), template


def check_answer(answer, events):
    """사람 답 파일 하나가 기다리는 확인 요청에 맞는가. 틀리면 AutonomyError."""
    waiting = [ev for ev, kind in points(events) if kind == "pending"]
    if not waiting:
        raise AutonomyError("답을 기다리는 확인 요청이 없음")
    ev = waiting[-1]
    if not isinstance(answer, dict) or set(answer) != {"run", "seq", "result", "by", "say"}:
        raise AutonomyError("답 파일 칸은 run, seq, result, by, say")
    if (answer["run"], answer["seq"]) != (ev.get("run"), ev.get("seq")):
        raise AutonomyError(f"답이 가리키는 범위안({answer['run']} {answer['seq']})이 기다리는 것({ev.get('run')} {ev.get('seq')})과 다름")
    if answer["result"] not in ANSWER_RESULTS:
        raise AutonomyError(f"result는 {', '.join(ANSWER_RESULTS)} 가운데 하나")
    if not (isinstance(answer["by"], str) and answer["by"].startswith("human:") and answer["by"][6:].strip()):
        raise AutonomyError("by는 human:누구(사람이 직접 답함)")
    if answer["result"] == "scope-fix" and not (isinstance(answer["say"], str) and answer["say"].strip()):
        raise AutonomyError("scope-fix에는 say에 무엇을 고칠지 적음")


def _same_file(x, y):
    """두 경로를 정규화(resolve)해 같은 파일인지."""
    return os.path.normcase(os.path.realpath(x)) == os.path.normcase(os.path.realpath(y))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m fogmap.autonomy", description="확인 요청 세기, 질문 파일 내기")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pc = sub.add_parser("count", help="확인 요청 지점 수(에이전트 입구 조사는 집계 밖 표시)")
    pq = sub.add_parser("questions", help="답을 기다리는 확인 요청을 질문 파일로")
    for p in (pc, pq):
        p.add_argument("record")
    pq.add_argument("--out", help="질문 파일(없으면 화면에)")
    pq.add_argument("--answers", help="사람이 채울 답 파일 틀")
    a = ap.parse_args(argv)
    try:
        events = read_events(a.record)
        if a.cmd == "count":
            print(json.dumps(tally(events), ensure_ascii=False))
            return 0
        text, template = questions(events)
    except (AutonomyError, OSError) as e:
        print(f"멈춤: {e}", file=sys.stderr)
        return 1
    if a.out and a.answers and _same_file(a.out, a.answers):  # 표기만 다른 같은 파일이면 질문 글이 답을 덮어씀(PR #130 검토 3/2 지적 1)
        print(f"멈춤: --out과 --answers가 같은 파일 {a.answers}", file=sys.stderr)
        return 1
    for path, body in ((a.out, text), (a.answers, json.dumps(template, ensure_ascii=False, indent=1) + "\n")):
        if path and path == a.answers and os.path.exists(path):  # 사람이 채웠을 수 있는 답은 덮어쓰지 않음(PR #130 검토 2/2 지적 1)
            print(f"답 파일이 이미 있어 그대로 둠 {path}")
        elif path:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(body)
            print(f"→ {path}")
    if not a.out:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
