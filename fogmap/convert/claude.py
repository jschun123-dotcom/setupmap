"""Claude Code 실행 기록 → 조사 기록. 줄인 기록(steps.jsonl)과 원본(run.jsonl, 대화 기록)을 모두 읽는다.

- WebSearch → 검색, WebFetch → 연 주소(오류면 open-failed, 결과가 없으면 open-unknown)
- 하위 에이전트(web-fetch)에게 맡긴 주소 → 연 주소. 하위 에이전트의 자체 호출이 기록에 있으면 그 호출만 봄
- 맡긴 주소의 성공·실패는 실행 기록에 없음(open-unknown). 답의 '검색과 연 곳' 절에 그 주소의 결과가 적혀 있을 때만 그대로 옮김
"""

import itertools
import json

from ..mask import urls_in
from .verdict import answer_rows, decide
from . import (key_of, NOT_RECORDED, ConvertError, Out, answer_of, purpose_of, read_text, run_info,
               short_at, tool_name)


def _blocks(d):
    """대화 기록 한 줄의 글·도구 덩이들(시스템·진행 줄은 없음)."""
    m = d.get("message") if d.get("type") in ("assistant", "user") else None
    content = m.get("content") if isinstance(m, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def calls(text):
    """웹 호출 목록(기록 차례): {"at", "search"} 또는 {"at", "open", "ok"(True·False·None 모름)}."""
    uses, ok, parents = [], {}, set()
    for line in text.splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        if "kind" in d:                                    # 줄인 기록
            if d["kind"] == "도구 호출":
                uses.append((d["at"], d["id"], d["name"], d["input"], d["input"].get("urls")))
                if d["name"] == "WebFetch" and d.get("parent"):
                    parents.add(d["parent"])
            elif d["kind"] == "도구 결과":
                ok[d["id"]] = d["ok"]
            continue
        for b in _blocks(d):
            if b.get("type") == "tool_use":
                uses.append((d.get("timestamp"), b["id"], b["name"], b.get("input", {}), urls_in(b.get("input", {}).get("prompt"))))
                if b["name"] == "WebFetch" and d.get("parent_tool_use_id"):
                    parents.add(d["parent_tool_use_id"])
            elif b.get("type") == "tool_result":
                ok[b.get("tool_use_id")] = not b.get("is_error")
    out = []
    for at, i, name, inp, urls in uses:
        at = short_at(at) if at else None
        if name == "WebSearch":
            out.append({"at": at, "search": inp.get("query", "")})
        elif name == "WebFetch":
            out.append({"at": at, "open": inp.get("url", ""), "ok": ok.get(i)})
        elif name in ("Agent", "Task") and inp.get("subagent_type") == "web-fetch" and i not in parents:
            out += [{"at": at, "open": u, "ok": None, "handed": True} for u in urls or []]
    return out


def count(text):
    searches, opened = tally(text)
    return {"searches": searches, "opened": len(opened)}


def tally(text):
    """원본에서 셈: (검색 수, 서로 다른 연 주소들)(eval/runs/README.md의 세는 법과 같음). calls와 따로 센다."""
    searches, opened, handed, has_child = 0, set(), {}, set()
    for line in filter(str.strip, text.splitlines()):
        d = json.loads(line)
        blocks = ([{"name": d.get("name"), "input": d.get("input", {}), "id": d.get("id")}] if d.get("kind") == "도구 호출" else
                  [b for b in _blocks(d) if b.get("type") == "tool_use"])
        for b in blocks:
            searches += b["name"] == "WebSearch"
            if b["name"] == "WebFetch":
                opened.add(b["input"].get("url"))
                has_child.add(d.get("parent_tool_use_id") or d.get("parent"))
            elif b["input"].get("subagent_type") == "web-fetch":
                handed[b["id"]] = b["input"].get("urls") or urls_in(b["input"].get("prompt"))
    for i, urls in handed.items():
        if i not in has_child:
            opened.update(urls)
    return searches, opened


def with_said(out, cs):
    """연 호출마다 원본의 판정(said)을 붙인 목록. 같은 주소를 여러 번 열었으면 호출마다 따로(Said.per_call)."""
    cs, same = [dict(c) for c in cs], {}
    for c in cs:
        if "open" in c:
            same.setdefault(key_of(c["open"]), []).append(c)
    for group in same.values():
        for c, said in zip(group, out.said.per_call(group[0]["open"], [c["ok"] for c in group])):
            c["said"] = said
    return cs


def put_calls(out, cs):
    """웹 호출들(with_said를 거친 것)을 차례로 옮김. 잇달아 연 주소는 묶어서(Out.open_all)."""
    for is_search, group in itertools.groupby(cs, key=lambda c: "search" in c):
        if is_search:
            for c in group:
                out.search(c["search"], c["at"])
        else:
            out.open_all([_page(c) for c in group])


def _page(c):
    result, note = decide(c["ok"], c["said"])
    if result == "open-unknown" and not note:
        note = "하위 에이전트에게 맡긴 주소" if c.get("handed") else "도구 결과가 기록에 없음"
    return c["open"], c["at"], result, note


def model_in(text):
    for line in text.splitlines():
        m = json.loads(line).get("message") if '"model"' in line else None
        if isinstance(m, dict) and m.get("model"):
            return m["model"]
    return None


def times(text):
    """글·도구 호출·결과가 있는 줄의 시각들. 원본에서 줄인 기록에 남는 줄만 봐서 둘이 같게."""
    out = []
    for line in filter(str.strip, text.splitlines()):
        d = json.loads(line)
        if "kind" in d:
            out.append(d.get("at"))
        elif d.get("type") in ("assistant", "user") and not d.get("isMeta") and not d.get("isSynthetic"):
            child = d.get("parent_tool_use_id")          # 하위 에이전트의 글은 줄인 기록에 남지 않음
            said = isinstance((d.get("message") or {}).get("content"), str) or any(b.get("type") == "text" and b.get("text", "").strip() for b in _blocks(d))
            if (said and not child) or any(b.get("type") in ("tool_use", "tool_result") for b in _blocks(d)):
                out.append(d.get("timestamp"))
    return [x for x in out if x]


def convert(folder, run, tool=None, at=None):
    text, info = read_text(folder, "steps.jsonl", required=False) or read_text(folder, "run.jsonl"), run_info(folder)
    cs = calls(text)
    ats = times(text)
    if not ats:
        raise ConvertError(f"{folder}의 실행 기록에 시각이 있는 줄이 없음")
    out = Out(run, tool or tool_name(info, "Claude Code"), short_at(ats[0]), purpose_of(folder), answer_of(folder))
    out.said.add_document("답", answer_rows(read_text(folder, "found.md", required=False), [c["open"] for c in cs if "open" in c]), calls=True)
    put_calls(out, with_said(out, cs))
    out.missing.append(f"검색 결과 목록 {NOT_RECORDED}(검색마다 무엇이 나왔는지 모름)")
    out.put_answer(short_at(ats[-1]))
    return out.finish(count(text))
