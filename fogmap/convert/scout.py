"""기술·도구 찾기 프로그램(Trove, Repo-Scout, Tool Scout, ToolUniverse, find-skills)의 실행 기록 → 조사 기록(이슈 #113).

도구마다 출력 모양이 달라, 보관할 때 searches.jsonl 하나로 맞춰 둔 것을 읽는다(eval/tools/keep_scout_run.py). 한 줄이 명령 하나:
- 찾기: {"at", "where", "query", "searched", "results"}
    query     사람이나 에이전트가 넣은 글
    searched  도구가 그 글에서 스스로 만들어 낸 검색어 목록(남기지 않는 도구는 null)
    results   [{"name", "url", "score", "dropped"}]. dropped는 도구가 적은 버린 이유(통과는 null). 목록을 안 남겼으면 null.
              url이 null이면(도구가 주소를 주지 않음) 후보로 만들지 않고 수만 적음
- 열기: {"at", "open", "ok"}(ok는 true·false, 모르면 null). 답의 '검색과 연 곳'에 못 읽었다고 적혀 있으면 그 글을 따름
- 기록 없는 하위 에이전트: {"at", "unread_agent": true}. 그 에이전트가 무엇을 열었는지 모름 → 미확인에 수를 적음

옮기는 규칙은 다른 도구와 같음(__init__ 머리말). 찾기 하나 → 검색 하나(query). 도구가 만든 검색어는 검색 수에 넣지 않고 덧붙임에만.
도구가 스스로 버린 것은 이유와 함께 filter drop, 순위에서 밀린 것은 버림이 아님.
"""

import json

from .claude import with_said
from .verdict import answer_rows, decide
from . import (NOT_RECORDED, ConvertError, Out, answer_of, purpose_of, read_text, run_info, short_at, tool_name)


def rows_in(text):
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def count(text):
    """원본에서 셈(convert와 따로): 찾기 줄 수, 서로 다른 연 주소 수."""
    rows = rows_in(text)
    return {"searches": sum("query" in r for r in rows), "opened": len({r["open"] for r in rows if "open" in r})}


def convert(folder, run, tool=None, at=None):
    text, info = read_text(folder, "searches.jsonl"), run_info(folder)
    rows = rows_in(text)
    if not rows:
        raise ConvertError(f"{folder}/searches.jsonl이 비어 있음")
    out = Out(run, tool or tool_name(info, "찾기 도구"), short_at(rows[0]["at"]), purpose_of(folder), answer_of(folder))
    opens = [r for r in rows if "open" in r]
    out.said.add_document("답", answer_rows(read_text(folder, "found.md", required=False), [r["open"] for r in opens]), calls=True)
    said = iter(with_said(out, opens))
    unlisted = nourl = unread = 0
    for r in rows:
        when = short_at(r["at"])
        if "unread_agent" in r:
            unread += 1
            continue
        if "open" in r:
            result, note = decide(r["ok"], next(said)["said"])
            out.open(r["open"], when, result, note or ("도구 결과가 기록에 없음" if result == "open-unknown" else None))
            continue
        made = r.get("searched")
        note = "도구가 만든 검색어: " + " / ".join(made) if made else "도구가 검색어를 만들지 못함" if made == [] else None
        out.search(r["query"], when, r["where"], note)
        if r["results"] is None:
            unlisted += 1
            continue
        for x in r["results"]:
            if not x.get("url"):
                nourl += 1
                continue
            new = len(out.items)
            i = out.candidate(x["url"], x["name"], r["where"], when, r["query"], rank_score=x.get("score"))
            if x.get("dropped") and len(out.items) > new:      # 앞 검색에서 이미 모은 것은 다시 버리지 않음
                out.add("filter", "drop", r["where"], when, item=i, stage=1, reason=x["dropped"])
    if unlisted:
        out.missing.append(f"결과 목록 {NOT_RECORDED}인 검색 {unlisted}번")
    if unread:
        out.missing.append(f"대화 기록이 없어 연 곳을 모르는 하위 에이전트 {unread}개")
    if nourl:
        out.missing.append(f"주소를 주지 않아 후보로 옮기지 않은 결과 {nourl}개")
    out.put_answer(short_at(rows[-1]["at"]))
    return out.finish(count(text))
