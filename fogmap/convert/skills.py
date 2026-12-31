"""조사 스킬 셋의 기록 파일 → 조사 기록. 셋 다 Claude Code에서 돌므로, 실행 기록(run.jsonl, 없으면 줄인 steps.jsonl)이 있으면 스킬이 자기 파일에
남기지 않은 웹 검색·연 주소도 함께 옮긴다(시각 차례로 섞음).

파일 형식의 근거
- scholar-deep-research: 실제 실행(2026-12-16, 우주정거장)과 references/state_schema.md (agents365-ai/365-skills 0a1679d)
- deep-research: references/full-methodology.md의 Artifact Schemas (standardhuman/deep-research-skill 80912a2)와 실제 실행
  셋(2026-12-16). 실제 파일은 지시문과 칸 이름이 다르고 과제마다도 달라 COLUMNS에 둘 다 둠
- recursive-research: SKILL.md 5.4절과 파일 목록 (Anjos2/recursive-research 15ed326). 출처마다 "título, URL, autor, fecha,
  tier asignado, justificación"을 적으라고만 하고 모양은 정하지 않아, 표와 글머리표·소제목 묶음 둘 다 읽는다
"""

import csv
import io
import json
import os
import re
import unicodedata
from collections import Counter

from ..mask import urls_in
from . import CHASE_NOTE, NOT_RECORDED, ConvertError, Out, answer_of, claude, key_of, purpose_of, read_text, run_info, short_at, tool_name
from .answer import RULE, cells, plain, reason_text
from .verdict import FAILED, NO_TEXT, READ, answer_rows, decide, verdict


def _begin(folder, run, tool, at, default):
    """(옮길 곳, 실행 기록의 웹 호출, 그 원본 셈)."""
    log = read_text(folder, "run.jsonl", required=False) or read_text(folder, "steps.jsonl", required=False)
    cs = claude.calls(log) if log else []
    if not tool:
        info, model = run_info(folder), claude.model_in(log) if log else None
        tool = tool_name(info, default) if info.get("tool") else f"{default}({model})" if model else default
    at = at or next((c["at"] for c in cs if c["at"]), None)
    if not at:
        raise ConvertError(f"{folder}: 날짜를 알 수 없음. --at 으로 주세요")
    out = Out(run, tool, at, purpose_of(folder), answer_of(folder))
    if not log:
        out.missing.append("실행 기록이 없어 스킬 파일에 남은 검색·출처만 옮김")
    out.said.add_document("답", answer_rows(read_text(folder, "found.md", required=False), [c["open"] for c in cs if "open" in c]), calls=True)
    return out, cs, log


def _in_time_order(out, steps):
    """[(시각 또는 None, 할 일)]을 시각 차례로. 시각이 없는 것은 앞의 것 바로 뒤(같은 시각으로)."""
    last, keyed = "", []
    for at, do in steps:
        last = at or last
        keyed.append((last, do))
    for at, do in sorted(keyed, key=lambda x: x[0]):
        do(max(at, out.at) if at else None)


def _web_steps(out, cs):
    return [(c["at"], lambda at, c=c: claude.put_calls(out, [{**c, "at": at}])) for c in claude.with_said(out, cs)]


def _utc(at):
    return short_at(at).replace("+00:00", "Z")


# ---- scholar-deep-research ----

CHASE = "citation_chase"


def scholar_query_of(paper):
    """논문이 처음 나온 검색의 열쇠 (검색처, 회차). 인용을 따라가 찾은 것은 회차가 남지 않아 (CHASE, None)."""
    if paper.get("discovered_via") == CHASE:
        return CHASE, None
    return (paper.get("source") or [None])[0], paper.get("first_seen_round")


def paper_url(pid, p):
    return p.get("url") or (f'https://doi.org/{p["doi"]}' if p.get("doi") else f"research_state.json({pid})")


def scholar(folder, run, tool=None, at=None):
    s = json.loads(read_text(folder, "research_state.json"))
    out, cs, log = _begin(folder, run, tool, _utc(at or s["created_at"]), "scholar-deep-research")
    papers, queries = s.get("papers") or {}, s.get("queries") or []
    out.plan["sources"] = list(dict.fromkeys(f'{q["source"]} 검색' for q in queries)) or out.plan["sources"]
    for pid, p in papers.items():
        out.list_source(paper_url(pid, p), "논문 목록", p.get("title"), rank_score=p.get("score"))
    out.said.add_document("research_state.json", [
        (paper_url(pid, p), NO_TEXT, str(p["evidence"]["method"])) for pid, p in papers.items()
        if p.get("depth") != "full" and str((p.get("evidence") or {}).get("method") or "").startswith("evidence_unavailable")])
    by_query = {}
    for pid, p in papers.items():
        by_query.setdefault(scholar_query_of(p), []).append((pid, p))
    keys = [(CHASE, None) if CHASE in q["source"] else (q["source"], q.get("round")) for q in queries]
    number = {}

    def put_paper(pid, p, frm, query, when):
        number[pid] = out.candidate(paper_url(pid, p), p.get("title") or pid, frm, when, query)

    def put_query(when, q, key):
        chase = key[0] == CHASE
        out.search(q["query"], when, f'{q["source"]} 검색',
                   f'결과 {q.get("hits")}개, 새로 {q.get("new")}개' + (f", {CHASE_NOTE}" if chase else ""))
        if keys.count(key) == 1:          # 검색처와 회차로 검색이 하나로 정해질 때만 그 검색에서 나온 것으로 적음
            for pid, p in by_query.pop(key, []):
                put_paper(pid, p, f'{q["source"]} 검색', q["query"], when)

    _in_time_order(out, [(_utc(q["timestamp"]) if q.get("timestamp") else None, lambda w, q=q, k=k: put_query(w, q, k))
                         for q, k in zip(queries, keys)] + _web_steps(out, cs))
    for group in by_query.values():
        for pid, p in group:
            put_paper(pid, p, "어느 검색에서 나왔는지 기록 없음", None, None)
    # 골랐다는 표시(selected)만 거르기 통과로 옮김. 나머지는 순위 점수만 있고 왜 버렸는지 글이 없어 버림 사건을 만들지 않음
    chosen = [pid for pid, p in papers.items() if p.get("selected")]
    for i in dict.fromkeys(number[pid] for pid in chosen):
        out.add("filter", "pass", "research_state.json", item=i, stage=1)
    if len(chosen) < len(papers):
        out.missing.append(f"고르지 않은 논문 {len(papers) - len(chosen)}편의 이유(순위 점수만 남음)" if chosen else
                           f"찾은 논문 {len(papers)}편을 고르거나 버린 기록(고르기 단계 전에 끝남)")
    full = set()
    for pid, p in papers.items():
        ev, i = p.get("evidence") or {}, number[pid]
        method = " ".join(str(ev.get("method") or "").split())
        if p.get("depth") == "full":
            url = paper_url(pid, p)
            full.add(url)
            out.add("read", "read", url, item=i, note=method or None)
            out.read.add(i)
        elif method and i not in out.tried:
            out.add("skip", "skipped", "research_state.json", item=i, reason=method)
    web_searches, web_opened = claude.tally(log) if log else (0, set())
    _end_time(out, log)
    out.put_answer()
    return out.finish({"searches": len(queries) + web_searches, "opened": len(full | web_opened)})


def _end_time(out, log):
    """답을 적은 때: 실행 기록의 마지막 시각(없으면 앞 사건의 시각)."""
    ats = re.findall(r'"(?:timestamp|at)": *"(\d{4}-[^"]+Z)"', log or "")
    if ats:
        out.at = max(out.at, short_at(max(ats)))


def _put_said(out, i, url, source, opened):
    """아직 열기 사건이 없는 출처에, 원본이 열었다·못 읽었다·열지 않았다고 적은 것만 옮김. 적힌 것이 없으면 아무것도 안 만듦."""
    said = out.said.get(url)
    if i in out.tried or not said:
        return
    if said[0] in (READ, FAILED, NO_TEXT):
        out.open(url, None, *decide(None, said))
        opened.add(url)
    else:
        out.not_opened(i, url, source)


# ---- deep-research (standardhuman) ----

# 칸 이름: 앞의 것이 공식 지시문, 뒤의 것이 실제 실행(2026-12-16, 과제마다 다름)에서 나온 것
COLUMNS = {
    "02_query_log.csv": {"query": ("query_text", "query_or_url", "query"), "type": ("type", "kind"), "at": ("datetime_utc",),
                         "tool": ("tool",), "results": ("top_results_urls",), "note": ("notes", "note", "result")},
    "03_source_catalog.csv": {"url": ("url",), "id": ("source_id", "id"), "title": ("title", "name", "source"),
                              "grade": ("quality_grade", "grade"), "date": ("accessed_date",), "opened": ("opened",)},
    "04_evidence_ledger.csv": {"claim": ("claim_text", "claim"), "source": ("source_id", "sources"), "quote": ("evidence_quote",)}}


def _csv(folder, name, required):
    """CSV 줄 목록(칸 이름은 COLUMNS의 왼쪽 이름으로). 첫 칸(검색어, 주소, 주장)을 못 찾으면 멈춤: 빈 채로 세지 않게."""
    t = read_text(folder, name, required)
    rows = list(csv.reader(io.StringIO(t))) if t and t.strip() else []
    if not rows:
        return []
    head = [re.split(r"[ (/]", h.strip())[0].lower() for h in rows[0]]
    at = {k: next((head.index(n) for n in names if n in head), None) for k, names in COLUMNS[name].items()}
    main = next(iter(at))
    if at[main] is None:
        raise ConvertError(f"{name}에서 {main} 칸을 못 찾음(있는 칸: {', '.join(head)})")
    return [{k: r[n].strip() if n is not None and n < len(r) else "" for k, n in at.items()} for r in rows[1:] if any(c.strip() for c in r)]


def find_folder(folder, name):
    """스킬이 만든 하위 폴더까지 뒤져 name이 든 폴더. 없거나 둘 이상이면 오류."""
    hits = sorted(d for d, subs, files in os.walk(folder) if name in files and ".claude" not in d)
    if len(hits) != 1:
        raise ConvertError(f"{folder} 아래에 {name}이 {len(hits)}개(하나여야 함)")
    return hits[0]


def _when(text):
    m = re.match(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)", text or "")
    return f"{m.group(1)}T{m.group(2)}Z" if m else None


def query_text(r):
    return r["query"] or NOT_RECORDED


def row_kind(r):
    """검색 기록의 줄: "search", "open"(쪽을 연 것), "other"(검색도 열기도 아니라고 적힌 것). 종류 칸이 없으면 글을 보고."""
    t = r["type"].lower()
    if not t:
        return "open" if re.fullmatch(r"https?://\S+", r["query"]) else "search"
    return "search" if t.startswith(("search", "검색")) else "open" if t.startswith(("fetch", "open", "열")) else "other"


def catalog_said(r):
    """출처 목록 한 줄의 열기 판정. 주소가 여럿인 줄의 '열었음'은 어느 주소인지 몰라 쓰지 않음(열지 않음·실패는 모두에)."""
    urls, what, text = urls_in(r["url"]), verdict(r["opened"]), r["opened"]
    if what is None and r["date"]:
        what, text = READ, f'본 날짜 {r["date"]}'
    return [(u, what, text) for u in urls] if what != READ or len(urls) == 1 else []


def source_url(r):
    return next(iter(urls_in(r["url"])), None) or f'03_source_catalog.csv({r["id"] or r["title"]})'


def deep_research(folder, run, tool=None, at=None):
    home = find_folder(folder, "02_query_log.csv")
    log_rows, catalog = _csv(home, "02_query_log.csv", True), _csv(home, "03_source_catalog.csv", False)
    ledger = _csv(home, "04_evidence_ledger.csv", False)
    out, cs, log = _begin(folder, run, tool, at or next((_when(r["at"]) for r in log_rows if _when(r["at"])), None), "deep-research")
    linked = set()
    for r in catalog:                # 등급과 장부의 주장·인용문(판정으로 바꾸지 않고 모으기 사건에 붙임)
        claims = [c for c in ledger if r["id"] and c["claim"] and re.search(rf"(?<!\w){re.escape(r['id'])}(?!\w)", c["source"])]
        linked |= {c["claim"] for c in claims}
        note = [f'등급 {r["grade"]}'] if r["grade"] else []
        note += ["근거로 댄 주장: " + " / ".join(c["claim"] for c in claims)] if claims else []
        for u in urls_in(r["url"]) or [source_url(r)]:
            out.list_source(u, "출처 목록", r["title"], note=" · ".join(note) or None,
                            quote=next((c["quote"] for c in claims if c["quote"]), None))
    out.said.add_document("02_query_log.csv", [(u, verdict(r["note"]), r["note"]) for r in log_rows if row_kind(r) == "open"
                                               for u in urls_in(r["query"])[:1]], calls=True)
    out.said.add_document("03_source_catalog.csv", [x for r in catalog for x in catalog_said(r)])
    loose = sum(1 for c in ledger if c["claim"] and c["claim"] not in linked)
    if loose:
        out.missing.append(f"출처 번호로 이어지지 않는 주장 {loose}개")
    searched = [r for r in log_rows if row_kind(r) == "search"]
    others = [f'{r["type"]}: {r["query"]}' for r in log_rows if row_kind(r) == "other"]
    if others:
        out.missing.append(f"검색도 열기도 아닌 줄 {len(others)}개({'; '.join(others)})")
    in_log = Counter(c["search"].strip() for c in cs if "search" in c)
    left = in_log.copy()              # 아직 짝짓지 않은 실행 기록의 검색(검색어마다 몇 번)
    web_searches, web_opened = claude.tally(log) if log else (0, set())
    opened, in_run = set(), {key_of(u) for u in web_opened}
    tries = {}                       # 실행 기록에 없는 주소: 검색 기록에 연 것으로 적힌 줄마다의 판정(차례대로)
    for r in log_rows:
        for u in urls_in(r["query"])[:1] if row_kind(r) == "open" else []:
            tries.setdefault(key_of(u), []).append(u)
    tries = {k: iter(out.said.per_call(us[0], [None] * len(us))) for k, us in tries.items()}

    def put_row(when, r):
        if row_kind(r) == "other":
            return
        if row_kind(r) == "open":
            for u in urls_in(r["query"])[:1]:
                if key_of(u) not in in_run:           # 실행 기록에 있는 주소는 그 호출을 옮길 때 이 줄의 판정과 견줌
                    out.open(u, when, *decide(None, next(tries[key_of(u)])))
                    opened.add(u)
            return
        where, q = f'{r["tool"] or "웹"} 검색', query_text(r)
        if left[q]:                               # 실행 기록의 같은 검색 한 번과 짝지음: 그쪽에서 옮김
            left[q] -= 1
        else:
            out.search(q, when, where, r["note"] or None)
        for u in urls_in(r["results"].replace(";", " ").replace(",http", " http").replace("|", " ")):
            out.candidate(u, frm=where, at=when, query=q)

    timed = [_when(r["at"]) for r in log_rows]
    if cs and not all(timed):
        timed = [None] * len(log_rows)            # 시각이 빠진 줄이 있으면 실행 기록과 섞지 않고 앞에 둠
    _in_time_order(out, [(t, lambda w, r=r: put_row(w, r)) for t, r in zip(timed, log_rows)] + _web_steps(out, cs))
    for r in catalog:
        u = source_url(r)
        i = out.candidate(u, r["title"], "출처 목록")
        _put_said(out, i, u, "03_source_catalog.csv", opened)
    _end_time(out, log)
    out.put_answer()
    in_csv = Counter(query_text(r) for r in searched)        # 원본 셈: 검색어마다 두 기록 가운데 많은 쪽
    searches = web_searches + sum(max(0, n - in_log[q]) for q, n in in_csv.items())
    return out.finish({"searches": searches, "opened": len(opened | web_opened)})


# ---- recursive-research ----

# 칸 이름: 지시문은 스페인어, 실제 실행(2026-12-16)은 답의 말(한국어)로 적음
FIELDS = {"title": ("titulo", "fuente", "title", "nombre", "제목", "출처", "이름"), "url": ("url", "enlace", "link", "주소", "링크"),
          "why": ("justificacion", "razon", "motivo", "justification", "reason", "이유", "사유", "근거"), "tier": ("tier", "등급")}
FIELD_LINE = re.compile(r"^[\s>*+-]*\**([^:*|]{2,40}?)\**\s*:\s*\**\s*(.+)$")


def _field(word):
    w = unicodedata.normalize("NFD", word.lower())
    w = unicodedata.normalize("NFC", "".join(ch for ch in w if not unicodedata.combining(ch))).strip()      # 한글은 다시 합침
    return next((k for k, starts in FIELDS.items() if w.startswith(starts)), None)


def read_sources(text, named=False):
    """출처 파일 하나 → [{"url"(표에서 주소 없이 이름만 있으면 None), "title", "why", "said"(그 줄·묶음의 글 전부)}]. 표는 줄마다, 그 밖은 주소가 나올 때마다 한 묶음.
    named: 주소 없이 "이름 — 이유"로 적은 글머리표도 읽음(버린 출처 파일)."""
    out, lines, i, head, block = [], text.splitlines(), 0, None, {}

    def close():
        if block.get("url"):
            out.append({"url": block["url"], "title": block.get("title"), "why": reason_text(block.get("why") or "") or None,
                        "said": plain(re.sub(r"https?://\S+", "", " · ".join(block["lines"])))})
        block.clear()

    while i < len(lines):
        line = lines[i]
        i += 1
        if line.lstrip().startswith("|"):
            if i < len(lines) and RULE.match(lines[i].strip()):
                close()
                head = [_field(plain(h)) for h in cells(line)]
                i += 1
            elif head:
                row = {}
                for k, c in zip(head, cells(line)):
                    if k:
                        row.setdefault(k, c)
                urls, title = urls_in(row.get("url") or line), plain(row.get("title") or "") or None
                if urls or title:
                    out.append({"url": urls[0] if urls else None, "title": title, "why": reason_text(plain(row.get("why") or "")) or None,
                                "said": plain(" · ".join(c for c in cells(line) if not urls_in(c)))})
            continue
        head = None
        if not line.strip():
            continue
        bare = re.match(r"^(?:[-*+]|\d+[.)]) +(.+?) +[—–-] +(.+)$", line) if named and not urls_in(line) else None
        if bare:
            close()
            out.append({"url": None, "title": plain(bare.group(1)), "why": reason_text(plain(bare.group(2))) or None, "said": plain(line)})
            continue
        starts = re.match(r"^(#{2,}|\d+[.)]|[-*+]) +", line)          # 들여 쓰지 않은 소제목·번호·글머리표
        field = FIELD_LINE.match(line)
        key = _field(field.group(1)) if field and not urls_in(field.group(1)) else None
        urls = urls_in(line)
        here = line.strip()
        other = bool(field) and key is None and not urls and not line.startswith("#")      # 쓰지 않는 칸(Autor: … 등)
        if starts and not other and (key is None or key == "title" or key in block):
            close()
        block.setdefault("lines", []).append(here)
        if key and key != "url":
            block.setdefault(key, plain(field.group(2)))
        if urls:
            if "url" in block and key is None:
                block["lines"].pop()
                close()
                block["lines"] = [here]
            block.setdefault("url", urls[0])
        if key is None and not other and "title" not in block:
            title = plain(re.sub(r"https?://\S+", "", re.sub(r"^\W*(\d+[.)] )?", "", line))).strip(" -–—:()[]")
            if title:
                block["title"] = title
    close()
    return out


def read_threads(text):
    """갈래 이름들. 번호(H1 …)를 붙인 줄·칸이 있으면 번호마다 처음 것, 없으면 목록 줄, 그것도 없으면 소제목."""
    numbered = {}
    for line in text.splitlines():
        for part in (cells(line) if line.lstrip().startswith("|") else [re.sub(r"^\s*(?:#{1,} +|[-*+] +|\d+[.)] +)", "", line)]):
            m = re.match(r"(H\d+)\b[ .:·—-]*(?=\S)(?!H\d)", plain(part))
            if m and len(plain(part)) > len(m.group(0)) and " · H" not in part:
                numbered.setdefault(m.group(1), plain(part))
    return (list(numbered.values()) or [plain(x) for x in re.findall(r"^(?:[-*+]|\d+[.)]) +(.+)$", text, re.M)]
            or [plain(x) for x in re.findall(r"^#{2,} +(.+)$", text, re.M)])


def recursive_research(folder, run, tool=None, at=None):
    home = find_folder(folder, "hilos.md")
    out, cs, log = _begin(folder, run, tool, at, "recursive-research")
    threads = read_threads(read_text(home, "hilos.md"))
    out.plan["sources"] = [f"갈래: {t}" for t in dict.fromkeys(threads)] or out.plan["sources"]
    if not log:
        out.missing.append("검색어(스킬이 파일에 남기지 않음)")
    files = sorted(f for f in os.listdir(home) if re.match(r"fuentes-.*\.md$", f))
    rows = {name: read_sources(read_text(home, name), named="rechazad" in name) for name in files}
    for name in files:
        text = read_text(home, name)
        head = re.split(r"^\s*(?:\||[-*+] |\d+[.)] |#{2,} )", text, maxsplit=1, flags=re.M)[0]      # 파일 머리(제목 줄들)의 판정은 줄에 없을 때만
        for r in rows[name]:
            if r["url"]:
                own = verdict(r["said"], prose=True)
                out.said.add_document(name, [(r["url"], own or verdict(head, prose=True), r["said"] if own else head)])
                out.list_source(r["url"], "출처 파일", r["title"], note=" · ".join(x for x in (name[:-3], r["why"]) if x))
    _in_time_order(out, _web_steps(out, cs))
    opened, silent = set(), 0
    for name in files:
        rejected = "rechazad" in name
        for r in rows[name]:
            note = " · ".join(x for x in (name[:-3], r["why"]) if x)
            if r["url"]:
                i = out.candidate(r["url"], r["title"], "출처 파일")
            else:
                i = out.named(r["title"], f"{name}(주소 없음)", "출처 파일", note)
            if rejected and r["why"]:
                out.add("filter", "drop", name, item=i, stage=1, reason=r["why"])
            elif rejected:
                out.missing.append(f"버린 출처로 적혔으나 이유가 없는 것: {r['url'] or r['title']}")
            elif r["url"]:
                silent += i not in out.tried and not out.said.get(r["url"])
                _put_said(out, i, r["url"], name, opened)
    if silent:
        out.missing.append(f"출처 파일에 있으나 열었다는 기록이 없는 것 {silent}개")
    web_searches, web_opened = claude.tally(log) if log else (0, set())
    _end_time(out, log)
    out.put_answer()
    return out.finish({"searches": web_searches, "opened": len(opened | web_opened)})
