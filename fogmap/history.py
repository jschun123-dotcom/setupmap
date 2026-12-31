"""다른 조사 이력과 맞춰 보기(결정 026, 이슈 #108): 같은 목적으로 다른 도구가 찾은 것 가운데 우리 후보에 없는 것을 되살린다.

    python -m fogmap.history names 이력.jsonl [이력2.jsonl ...]                  # 목록 이름만(범위안 verify_lists에 적을 것)
    python -m fogmap.history show  기록.jsonl 이력.jsonl [...] [--same 짝 ...]    # 무엇이 겹치고 무엇이 없나(쓰지 않음)
    python -m fogmap.history lines 이력.jsonl [...]                             # 맞춰 볼 줄만 짧게(명령을 쓸 수 없는 실행에 미리 만들어 주는 것)
    python -m fogmap.history write 기록.jsonl 이력.jsonl [...] [--same 짝 ... --by ai:모델(판)]    # 맞춰 보기와 되살리기 사건을 기록 끝에 붙임

이력: fogmap.convert가 옮긴 기록(첫 범위안에 plan.converted_from). 목록 이름은 LIST_PREFIX + 도구 이름, 줄 번호(entry_id)는 "이력의 조사 이름#항목 번호".
맞춰 보는 줄: 그 도구가 고른 것과, 고르지 않았으나 열어 읽은 것(열었는지 남기지 않은 것 포함). 조건(subsets)으로 나눠 셈.
빼는 것(수만 보임): 검색을 적은 줄, 그 도구가 이유를 적고 버린 것, 검색 결과로 이름만 본 것, 열지 못한 것.

같은 것으로 보는 규칙(앞의 것부터)
1. --same 짝: "이력줄=우리 항목 번호" 또는 "이력줄=다른 이력줄"(두 도구가 같은 것을 다른 이름으로 적음). 이름이 달라도 같은 것인지는 사람이나 AI가 show를 보고 정함
2. 이름이 같음(대소문자·빈칸 무시)
3. 열어 본 것만: 주소가 같고 그 주소가 우리 항목 하나에만 쓰임. 고른 것은 주소가 같아도 다른 것일 때가 많아(한 글에 자료·방법·지표가 함께 있음)
   "없음"으로 두고 show에 같은 주소의 우리 항목을 보임. 짝을 빠뜨리면 겹침이 낮게 나올 뿐 높게 나오지 않음
앞서 이력에서 되살린 것과 같은 것은 "없음"(우리 조사가 스스로 찾은 것이 아님)이고 같은 번호로 다시 되살린다.

없는 줄은 모두 되살려 번호를 받는다(여러 도구가 찾은 같은 것은 번호 하나). 되살림은 후보로 받는다는 뜻뿐이라, 그 뒤 우리 거르기·읽기·판정을
거쳐야 한다(검사 E_HISTORY_LEFT, E_HISTORY_NO_FILTER). 우리가 거르기를 끝내기 전에는 맞춰 보지 않는다(E_HISTORY_EARLY).
이미 맞춰 본 줄은 건너뛰므로 write를 다시 해도 겹쳐 적지 않는다.
"""

import argparse
import json
import sys
from collections import Counter
from datetime import datetime

from .check import from_history, is_text
from .convert import is_search, key_of
from .mask import urls_in
from .record import BY_RE, load
from .record import HISTORY_PREFIX as LIST_PREFIX

BY = "rule:fogmap.history"
HINTS = 6               # show에 보일 같은 주소의 항목 수
PICKED, OPENED = "그 도구가 고른 것", "그 도구가 열어 본 것"


class HistoryError(Exception):
    """사람이 읽는 한 줄."""


def same_name(text):
    return " ".join(text.lower().split())


def url_key(url):
    return key_of(url) if isinstance(url, str) and url.startswith(("http://", "https://")) else None


def events_in(path):
    rows = load(path)
    bad = next((no for no, ev, _ in rows if ev is None), None)
    if bad:
        raise HistoryError(f"{path}의 {bad}줄을 읽을 수 없음")
    if not rows:
        raise HistoryError(f"빈 기록: {path}")
    return [ev for _, ev, _ in rows]


def read_history(path):
    """이력 하나: {"list", "run", "purpose", "entries": [...], "left": {뺀 까닭: 수}}"""
    events = events_in(path)
    plan = events[0].get("plan") or {}
    if not is_text(plan.get("converted_from")):
        raise HistoryError(f"옮긴 기록이 아님(python -m fogmap.convert로 먼저 옮길 것): {path}")
    items, picked, tried, dropped = {}, {}, {}, set()
    for ev in events:
        step, item = ev["step"], ev.get("item")
        if step == "collect" and not is_search(ev):
            items[item] = ev
        elif step == "pick":
            picked[item] = ev["reason"] if ev["result"] == "picked" else None
        elif step == "read":
            # 한 번이라도 읽었으면 읽은 것. 못 연 것보다 "성공 여부 모름"이 앞
            tried[item] = max(tried.get(item, 0), {"read": 2, "open-unknown": 1}.get(ev["result"], 0))
        elif step == "filter" and ev["result"] == "drop":
            dropped.add(item)
    entries, left = [], Counter()
    for item, ev in items.items():
        if picked.get(item):
            kind, why = PICKED, picked[item]
        elif item in dropped:
            left["그 도구가 이유를 적고 버림"] += 1
            continue
        elif tried.get(item):
            kind, why = OPENED, None
        else:
            left["열지 못함" if item in tried else "이름만 봄(열지도 고르지도 않음)"] += 1
            continue
        entries.append({"id": f"{ev['run']}#{item}", "name": ev["name"], "url": ev["source"] if url_key(ev["source"]) else None,
                        "kind": kind, "why": why})
    return {"list": LIST_PREFIX + plan["converted_from"], "run": events[0]["run"], "purpose": plan.get("purpose"), "entries": entries, "left": dict(left)}


def read_histories(paths):
    out = [read_history(p) for p in paths]
    for what in ("list", "run"):
        twice = [k for k, n in Counter(h[what] for h in out).items() if n > 1]
        if twice:
            raise HistoryError(f"이력 둘이 같은 이름({what}): {twice[0]}")
    return out


class Known:
    """지금까지 번호를 받은 우리 항목을 이름과 주소로 찾는 곳."""

    def __init__(self, events):
        self.names, self.urls, self.items = {}, {}, {}
        for ev in events:
            step, item = ev["step"], ev.get("item")
            if step in ("collect", "rescue"):
                # 이력에서 되살린 것의 주소는 덧붙임에 있음(source는 그 도구)
                links = [ev["source"], *(urls_in(ev.get("note")) if step == "rescue" else [])]
                self.add(item, ev.get("name"), links)
            elif step == "read":
                self.add(item, None, [ev["source"]])

    def add(self, item, name, links):
        if name:
            self.items.setdefault(item, name)
            self.names.setdefault(same_name(name), item)
        for k in filter(None, map(url_key, links)):
            self.urls.setdefault(k, set()).add(item)

    def at(self, url):
        return sorted(self.urls.get(url_key(url), ())) if url else []


def pairs(texts):
    out = {}
    for t in texts:
        left, _, right = t.rpartition("=")
        if not left or not right:
            raise HistoryError(f"짝은 '이력줄=번호' 또는 '이력줄=다른 이력줄': {t}")
        if left in out:
            raise HistoryError(f"같은 이력줄의 짝이 둘: {left}")
        out[left] = right
    return out


def compare(events, histories, same=()):
    """맞춰 본 줄 목록 [{"list", "entry", "item", "new", "hint"}]. item: 우리 번호(새로 되살릴 것이면 새 번호), new: 우리 후보에 없던 줄인가."""
    same = pairs(same)
    known = Known(events)
    before = set(known.items) - {ev["item"] for ev in events if ev["step"] == "rescue" and from_history(ev)} | {ev["item"] for ev in events if ev["step"] == "collect"}
    done = {(ev["list"], ev.get("entry_id")) for ev in events if ev["step"] == "crosscheck"}
    entries = {e["id"]: (h, e) for h in histories for e in h["entries"]}
    for left, right in same.items():
        if left not in entries:
            raise HistoryError(f"이력에 없는 줄: {left}")
        if not (int(right) in known.items if right.isdigit() else right in entries):
            raise HistoryError(f"우리 항목 번호도 이력의 줄도 아님: {right}")
    placed, following = {}, set()
    earlier = {ev["entry_id"]: ev["item"] for ev in events if ev["step"] in ("crosscheck", "rescue") and ev.get("entry_id") and ev.get("item")}
    last = max(known.items, default=0)

    def place(key):
        """그 줄의 우리 번호."""
        nonlocal last
        if key in placed or key in earlier:
            return placed.get(key) or earlier[key]
        if key in following:
            raise HistoryError(f"짝이 서로를 가리켜 돎: {key}")
        following.add(key)
        e = entries[key][1]
        right, alone = same.get(key), known.at(e["url"])
        if right:
            item = int(right) if right.isdigit() else place(right)
        elif same_name(e["name"]) in known.names:
            item = known.names[same_name(e["name"])]
        elif e["kind"] == OPENED and len(alone) == 1:
            item = alone[0]
        else:
            last = item = last + 1
            known.add(item, e["name"], [e["url"]])
        placed[key] = item
        return item

    out = []
    for key, (h, e) in entries.items():
        if (h["list"], key) in done:
            continue
        near = [i for i in known.at(e["url"]) if i in before]
        item = place(key)
        out.append({"list": h["list"], "entry": e, "item": item, "new": item not in before, "hint": near if item not in before else [],
                    "told": key in same})
    return out


def to_events(events, lines, at, by=BY):
    """by: --same 짝을 정한 이. 붙일 사건: 맞춰 보기를 모두 적은 뒤 되살리기."""
    run, seq, out = events[0]["run"], events[-1]["seq"], []

    def add(step, result, line, **kw):
        e = line["entry"]
        out.append({"seq": seq + len(out) + 1, "run": run, "step": step, "result": result, "list": line["list"], "entry_id": e["id"],
                    **kw, "by": by if line["told"] else BY, "source": line["list"][len(LIST_PREFIX):], "at": at})
    for x in lines:
        add("crosscheck", "missing" if x["new"] else "found", x, entry=x["entry"]["name"], subsets=[x["entry"]["kind"]],
            **({} if x["new"] else {"item": x["item"]}), **({"note": "이름이 달라도 같은 것으로 정함"} if x["told"] else {}))
    for x in lines:
        if x["new"]:
            e = x["entry"]
            add("rescue", "rescued", x, item=x["item"], name=e["name"], reason=f"우리 후보에 없음. {e['kind']}" + (f": {e['why']}" if e["why"] else ""),
                note=f"주소 {e['url']}" if e["url"] else "주소를 남기지 않음")
    return out


def lines_of(histories):
    """맞춰 볼 줄을 사건에 옮겨 적을 칸 이름으로(명령 없이 crosscheck·rescue를 적는 실행용, 이슈 #108)."""
    return [{"list": h["list"], "source": h["list"][len(LIST_PREFIX):], "entry_id": e["id"], "entry": e["name"], "subsets": [e["kind"]],
             **({"why": e["why"]} if e["why"] else {}), **({"url": e["url"]} if e["url"] else {})} for h in histories for e in h["entries"]]


def given_problems(events, given):
    """실행에 넘겨준 맞춰 볼 줄(lines_of 모양)과 기록의 이력 맞춰 보기(crosscheck)를 견줌(검토 PR #110 지적 3).
    줄을 빼고 적으면 ②의 분모가 줄어 겹침이 부풀고, 주지 않은 줄을 적으면 이력이 아닌 것을 이력으로 셈.
    돌려주는 것: [(검사 이름, 글)]. E_HISTORY_GIVEN 준 줄이 기록에 없음, E_HISTORY_NOT_GIVEN 주지 않은 줄이 기록에 있음,
    E_HISTORY_GIVEN_CHANGED 같은 줄 번호인데 entry·source·subsets가 준 것과 다름(다른 것을 맞춰 보거나 조건별 겹침이 틀어짐)."""
    given_by = {(x["list"], x["entry_id"]): x for x in given}
    want = set(given_by)
    rows = [ev for ev in events if ev.get("step") == "crosscheck" and from_history(ev)]
    have = {(ev["list"], ev.get("entry_id") or ev.get("entry")) for ev in rows}
    out = []
    changed = {}             # (목록, 다른 칸) -> [(seq, 줄 번호)]. 목록과 칸마다 한 줄로 알림
    for ev in rows:
        g = given_by.get((ev["list"], ev.get("entry_id") or ev.get("entry")))
        if g is None:
            continue
        for k in ("entry", "source", "subsets"):
            if ev.get(k) != g.get(k):
                changed.setdefault((ev["list"], k), []).append((ev.get("seq"), g["entry_id"]))
    for (lst, k), rows_ in changed.items():
        shown = ", ".join(f"seq {q} {i}" for q, i in rows_[:3])
        out.append(("E_HISTORY_GIVEN_CHANGED", f"{lst}: {len(rows_)}줄의 {k}이 넘겨준 줄과 다름({shown}{' 등' if len(rows_) > 3 else ''})"))
    for code, keys, what in (("E_HISTORY_GIVEN", want - have, "넘겨준 이력 줄이 기록에 맞춰 보기로 없음"),
                             ("E_HISTORY_NOT_GIVEN", have - want, "넘겨주지 않은 이력 줄이 기록에 있음")):
        for lst, n in sorted(Counter(k[0] for k in keys).items()):
            ids = sorted(k[1] for k in keys if k[0] == lst)
            out.append((code, f"{what}: {lst} {n}줄({', '.join(ids[:5])}{' 등' if n > 5 else ''})"))
    return out


def summary(histories, lines, names):
    out = []
    for h in histories:
        mine = [x for x in lines if x["list"] == h["list"]]
        out.append(f"[{h['list']}] 맞춰 볼 줄 {len(mine)}, 우리 후보에 있음 {sum(not x['new'] for x in mine)}, 없음 {sum(x['new'] for x in mine)}"
                   + "".join(f", 뺌({k}) {n}" for k, n in h["left"].items()))
        for x in mine:
            e = x["entry"]
            near = "\n      같은 주소의 우리 항목: " + ", ".join(f"{i} {names.get(i)}" for i in x["hint"][:HINTS]) if x["hint"] else ""
            near += f" 밖에 {len(x['hint']) - HINTS}개" if len(x["hint"]) > HINTS else ""
            state = f"새 번호 {x['item']}" if x["new"] else f"우리 {x['item']} {names.get(x['item'])}"
            out.append(f"   {'없음' if x['new'] else '있음'} {e['id']} {e['name']} ({e['kind']}) {e['url'] or '주소 없음'} → {state}{near}")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.history", description="다른 조사 이력과 맞춰 보기")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("names", help="목록 이름만").add_argument("histories", nargs="+")
    sub.add_parser("lines", help="맞춰 볼 줄만(JSON Lines)").add_argument("histories", nargs="+")
    for name, what in (("show", "겹침과 없는 것 보기"), ("write", "맞춰 보기와 되살리기 사건을 기록 끝에 붙임")):
        p = sub.add_parser(name, help=what)
        p.add_argument("record")
        p.add_argument("histories", nargs="+")
        p.add_argument("--same", action="extend", nargs="+", default=[], metavar="이력줄=번호", help="이름이 달라도 같은 것(여럿을 이어 적음)")
        p.add_argument("--by", help="짝을 정한 이(ai:모델(판) 또는 human:누구). write에서 --same을 쓰면 꼭 있어야 함")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        histories = read_histories(a.histories)
        if a.cmd == "names":
            print("\n".join(h["list"] for h in histories))
            return 0
        if a.cmd == "write" and a.same and not (a.by and BY_RE.match(a.by)):
            raise HistoryError("짝(--same)을 누가 정했는지 --by ai:모델(판) 또는 human:누구로 적을 것")
        if a.cmd == "lines":
            print("\n".join(json.dumps(x, ensure_ascii=False) for x in lines_of(histories)))
            return 0
        events = events_in(a.record)
        lines = compare(events, histories, a.same)
        purpose = next((ev["plan"]["purpose"] for ev in reversed(events) if ev["step"] == "scope"), None)
        for h in histories:
            if h["purpose"] and purpose and same_name(h["purpose"]) != same_name(purpose):
                print(f"주의: {h['list']}의 목적 글이 이 조사와 다름(같은 목적의 이력인지 볼 것)", file=sys.stderr)
        if a.cmd == "show":
            print(summary(histories, lines, Known(events).items))
            return 0
        made = to_events(events, lines, datetime.now().strftime("%Y-%m-%dT%H:%M"), a.by or BY)
        with open(a.record, "rb+") as f:
            f.seek(-1, 2)
            ends = f.read(1) == b"\n"
            f.seek(0, 2)
            f.write(("" if ends else "\n").encode() + "".join(json.dumps(ev, ensure_ascii=False) + "\n" for ev in made).encode("utf-8"))
    except (HistoryError, OSError, KeyError) as e:
        print(f"맞춰 보지 못함: {e}", file=sys.stderr)
        return 1
    new = {x["item"] for x in lines if x["new"]}
    print(f"맞춰 본 줄 {len(lines)}, 되살린 항목 {len(new)}개" + (f"(번호 {min(new)}~{max(new)}). 이제 하나하나 거르기(filter)" if new else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
