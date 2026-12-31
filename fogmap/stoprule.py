"""범위안에 적은 멈춤 기준을 실제로 채웠나, 보고한 쓴 양이 사용량 기록과 같은가(검토 PR #110 지적 4·5).

멈춤 기준(plan.stop_rule)은 자유 글이라 모두 판정하지 못한다. 잴 수 있는 조각만 기록과 사용량에서 보고, 나머지는 "확인 못 함"으로 둔다.
충족은 증거가 있을 때만: 증거가 모자라면 미충족이다(멈춘 뒤 조건을 줄여 말해도 통과하지 않게).
- 몫: "검색 30·열기 40" → 사용량 기록(usage.log)의 검색 수와 열기 수가 둘 다 한도에 닿음("다 씀", "끝남"). "하나라도"·"어느 하나"·"가운데 하나"라고
  적었을 때만 하나로 충족. 사용량을 주지 않으면 확인 못 함
- 마지막 검색: "마지막 검색 3번에서 새 (쓸모) 후보" → 사용량 기록의 검색 줄을 실제 순서대로(결과 없는 검색·같은 말 반복 포함) 마지막 N줄을 보고,
  그 검색어로 처음 모은 항목이 없거나, "쓸모"가 붙으면 그 항목이 모두 지금 버림 상태이거나 마지막 판정이 쓸모 없음.
  항목 상태는 사건 차례대로: 버림 뒤 통과·되살림이면 버림이 아님, 판정은 마지막 것. 판정하지 않은 것이 남으면 미충족.
  사용량 기록이 없거나 검색 줄이 N보다 적으면 확인 못 함. 남은 항목이 앞에서도 쓴 검색어의 것이면 어느 검색에서 나왔는지 몰라 확인 못 함
- 보충 검색: "보충 검색" → 처음 고른(pick) 뒤에 모은(collect) 항목이 있으면 자리별인지는 확인 못 함. 없을 때: 사용량 기록의 검색이 모두
  고르기 전에 후보를 낸 검색어이면 보충 검색을 하지 않은 것이라 미충족. 후보를 내지 않은 검색이 있거나 사용량 기록이 없으면 그것이
  결과 0건인 보충 검색이었을 수 있어 확인 못 함(사용량 기록의 시각이 날짜뿐이라 고른 뒤인지 모름)
- 자리: "네 자리"·"자리 넷"과 "고른 것"·"첫째" → 네 자리(record.SLOTS)마다 고른 것(첫째가 붙으면 이유가 "첫째"로 시작)이 있음.
  항목마다 마지막 고름 결정을 따름(뒤에 unpicked로 뺐으면 안 셈)
- 요구: "요구" → 확인 못 함(자유 글)
- 해석 못 한 조건: 위 조각과 이어 주는 말(KNOWN_WORDS)을 걷어 내고도 글이 남으면 그 갈래는 확인 못 함(아는 조각만으로 충족하지 않음)
"또는"·"거나"로 나눈 갈래 가운데 하나가 모두 충족이면 충족, 모든 갈래에 미충족이 있으면 미충족, 그 밖은 확인 못 함.

쓴 양: 멈춤 사건(stop)의 reason과 보고 글(found.md)에 적은 "검색 N", "열기 N"을 사용량 기록과 견주고,
실행의 도구 호출 수(run.json tool_calls의 WebSearch·WebFetch)를 주면 그것과도 견준다.
"""

import re

from .record import OLD_SLOTS as SLOTS      # 이 조건 말("네 자리")은 자리가 넷이던 때의 것

MET, UNMET, UNKNOWN = "충족", "미충족", "확인 못 함"
BUDGET = re.compile(r"검색\s*(\d+)\s*번?\s*[·,와과및]?\s*열기\s*(\d+)")
LAST = re.compile(r"마지막\s*(?:보충\s*)?검색\s*(\d+)\s*번에서\s*새\s*(쓸모\s*)?(?:있는\s*)?(?:후보|갈래)")
SUPPLY = re.compile(r"보충\s*검색")
SLOTS_WORD = re.compile(r"네\s*자리|자리\s*넷")
# 쓴 양을 적은 꼴: "열기 39/40"(늘 견줌), "열기 38번"·"열기: 37번"·"열기 **39번**"(낱말 바로 뒤의 수만. "열기는 33번"은 다른 수라 안 봄)
SLASH = {k: re.compile(rf"{w}[\s:*]{{0,4}}(\d+)\s*/\s*\d+") for k, w in (("search", "검색"), ("open", "열기"))}
TIMES = {k: re.compile(rf"{w}[\s:*]{{0,4}}(\d+)\s*\**\s*번") for k, w in (("search", "검색"), ("open", "열기"))}
# 해석한 조각과 이어 주는 말. 갈래 글에서 이것을 모두 걷어 내고 남는 글이 있으면 해석 못 한 조건(확인 못 함)
KNOWN_WORDS = re.compile(
    r"\([^)]*\)|네\s*자리|자리\s*넷|자리별|세\s*요구|요구\s*셋|요구|마다|모두|첫째|정해지|고른\s*것|해낼\s*것|"
    r"검색\s*\d+\s*번?|열기\s*\d+\s*번?|\d+\s*번|몫|다\s*쓰|다\s*씀|끝나|끝남|(?:어느\s*|가운데\s*)?하나(?:라도)?|"
    r"마지막|보충|검색|새|쓸모|있는|후보|갈래|없을\s*때|나오지\s*않(?:음|으면)?|않음|없음|없으면|있으면|있을\s*때|있고|있음|있|멈춤|멈추|때|"
    r"에서|으면|면|고|이|가|을|를|와|과|의|에|은|는|도|[·,.:]|\s")
TOOL = {"search": "WebSearch", "open": "WebFetch"}
WORD = {"search": "검색", "open": "열기"}


def usage_kinds(text):
    """usage.log 글 -> {"search": 수, "open": 수}(둘째 칸으로 셈)."""
    out = {"search": 0, "open": 0}
    for line in text.splitlines():
        cols = line.split("\t")
        if len(cols) > 1 and cols[1] in out:
            out[cols[1]] += 1
    return out


def usage_searches(text):
    """usage.log 글 -> 검색 줄의 검색어 목록(실제 순서, 넷째 칸)."""
    return [cols[3] if len(cols) > 3 else "" for cols in (line.split("\t") for line in text.splitlines()) if len(cols) > 1 and cols[1] == "search"]


def _first_query(events):
    first = {}
    for ev in events:
        if ev.get("step") == "collect" and ev.get("item") is not None:
            first.setdefault(ev["item"], ev.get("query"))
    return first


def _states(events):
    """항목마다 (지금 버림 상태인가, 마지막 판정의 useful). 사건 차례대로 따라감."""
    dropped, useful = set(), {}
    for ev in events:
        item, step = ev.get("item"), ev.get("step")
        if step == "filter":
            (dropped.add if ev.get("result") == "drop" else dropped.discard)(item)
        elif step == "rescue":
            dropped.discard(item)
        elif step == "judge":
            useful[item] = ev.get("useful")
    return dropped, useful


def clauses(part, events, usage, searches=None):
    """갈래 하나의 잴 수 있는 조각들: [(조각, 판정, 근거)]. searches: usage_searches 결과(마지막 검색 조각에 씀)."""
    out = []
    m = BUDGET.search(part)
    if m:
        s, o = int(m[1]), int(m[2])
        either = bool(re.search(r"하나라도|어느\s*하나|가운데\s*하나", part))
        if usage is None:
            out.append(("몫", UNKNOWN, "사용량 기록 없음"))
        else:
            reached = (usage["search"] >= s, usage["open"] >= o)
            hit = any(reached) if either else all(reached)
            out.append(("몫" + (" 하나" if either else " 둘 다"), MET if hit else UNMET, f"검색 {usage['search']}/{s}, 열기 {usage['open']}/{o}"))
    m = LAST.search(part)
    if m:
        n, need_useful = int(m[1]), bool(m[2])
        name = f"마지막 검색 {n}번에 새 {'쓸모 ' if need_useful else ''}후보 없음"
        if searches is None or len(searches) < n:
            out.append((name, UNKNOWN, "사용량 기록 없음" if searches is None else f"사용량 기록의 검색 {len(searches)}줄이 {n}보다 적음"))
        else:
            last, before = searches[-n:], searches[:-n]
            first = _first_query(events)
            new = [i for i, q in first.items() if q in last]
            dropped, useful = _states(events)
            left = [i for i in new if i not in dropped and useful.get(i) is not False] if need_useful else new
            unclear = [i for i in left if first[i] in before or last.count(first[i]) > 1]
            verdict = MET if not left else UNKNOWN if len(unclear) == len(left) else UNMET
            out.append((name, verdict, f"마지막 검색 {n}줄의 새 후보 {len(new)}개 가운데 남은 것 {len(left)}개"
                        + (f"(앞에서도 쓴 검색어라 어느 검색인지 모름 {len(unclear)}개)" if unclear else "")))
    elif SUPPLY.search(part):
        picks = [ev["seq"] for ev in events if ev.get("step") == "pick" and isinstance(ev.get("seq"), int)]
        after = [ev for ev in events if ev.get("step") == "collect" and picks and isinstance(ev.get("seq"), int) and ev["seq"] > min(picks)]
        if after:
            out.append(("보충 검색", UNKNOWN, f"처음 고른 뒤 모은 항목 {len(after)}개(자리별인지는 확인 못 함)"))
        elif searches is None:
            out.append(("보충 검색", UNKNOWN, "처음 고른 뒤 모은 항목 0개, 사용량 기록이 없어 결과 0건인 보충 검색이 있었는지 모름"))
        else:
            fed = {ev.get("query") for ev in events if ev.get("step") == "collect" and picks and isinstance(ev.get("seq"), int) and ev["seq"] < min(picks)}
            empty = [q for q in searches if q not in fed]
            out.append(("보충 검색", UNKNOWN if empty else UNMET,
                        f"처음 고른 뒤 모은 항목 0개, 후보를 내지 않은 검색 {len(empty)}번"
                        + (" — 결과 0건인 보충 검색이었을 수 있음" if empty else " — 검색이 모두 고르기 전의 것이라 보충 검색을 하지 않음")))
    if SLOTS_WORD.search(part) and re.search(r"고른\s*것|첫째", part):
        first_only = "첫째" in part
        last = {}                    # 항목 -> 마지막 고름 결정(고른 자리, 뺐으면 None)
        for ev in events:
            if ev.get("step") == "pick":
                ok = ev.get("result") == "picked" and (not first_only or str(ev.get("reason", "")).startswith("첫째"))
                last[ev.get("item")] = ev.get("slot") if ok else None
        got = set(last.values())
        missing = [SLOTS[k] for k in SLOTS if k not in got]
        out.append(("네 자리" + ("의 첫째" if first_only else "에 고른 것"), UNMET if missing else MET,
                    "빠진 자리: " + ", ".join(missing) if missing else "네 자리 모두"))
    if "요구" in part:
        out.append(("요구", UNKNOWN, "자유 글이라 기록으로 판정하지 않음"))
    left = KNOWN_WORDS.sub("", part)
    if left:
        out.append(("해석 못 한 조건", UNKNOWN, f"기록으로 판정하지 않음(남은 말: {left[:30]})"))
    return out


def judge(events, usage=None, searches=None):
    """마지막 범위안의 멈춤 기준 판정: {"rule", "verdict", "parts": [{"text", "verdict", "clauses"}]}. usage: usage_kinds, searches: usage_searches."""
    plans = [ev["plan"] for ev in events if ev.get("step") == "scope" and isinstance(ev.get("plan"), dict)]
    rule = plans[-1].get("stop_rule") if plans else None
    if not isinstance(rule, str) or not rule.strip():
        return {"rule": rule, "verdict": UNKNOWN, "parts": []}
    parts = []
    for text in (p.strip(" ,.") for p in re.split(r"또는|거나", rule)):
        if not text:
            continue
        cl = clauses(text, events, usage, searches)
        states = {c[1] for c in cl}
        verdict = UNMET if UNMET in states else MET if states == {MET} else UNKNOWN
        parts.append({"text": text, "verdict": verdict, "clauses": cl})
    verdicts = {p["verdict"] for p in parts}
    overall = MET if MET in verdicts else UNMET if verdicts == {UNMET} else UNKNOWN
    return {"rule": rule, "verdict": overall, "parts": parts}


def usage_problems(events, usage, found=None, tool_calls=None):
    """보고한 쓴 양과 사용량 기록이 다른 곳: [(검사 이름, 글)]. E_USAGE_CLAIM 보고 글, E_USAGE_TOOLS 실행의 도구 호출 수."""
    out = []
    said = [("멈춤 사건", ev.get("reason") or "") for ev in events if ev.get("step") == "stop"]
    if found:
        said.append(("보고 글(found.md)", found))
    plans = [ev["plan"] for ev in events if ev.get("step") == "scope" and isinstance(ev.get("plan"), dict)]
    m = BUDGET.search(str(plans[-1].get("stop_rule", ""))) if plans else None
    limit = {"search": int(m[1]), "open": int(m[2])} if m else {}
    for where, text in said:
        for kind in SLASH:
            got = {int(x) for x in SLASH[kind].findall(text)}
            got |= {int(x) for x in TIMES[kind].findall(text) if int(x) != limit.get(kind)}   # "검색 30번·열기 40번" 같은 한도 글은 뺌
            for n in sorted(got - {usage[kind]}):
                out.append(("E_USAGE_CLAIM", f"{where}에 {WORD[kind]} {n}이라 적었는데 사용량 기록은 {usage[kind]}"))
    for kind, tool in TOOL.items():
        if tool_calls is not None and tool_calls.get(tool, 0) != usage[kind]:
            out.append(("E_USAGE_TOOLS", f"사용량 기록의 {WORD[kind]} {usage[kind]}과 실행의 {tool} 호출 {tool_calls.get(tool, 0)}이 다름"))
    return out
