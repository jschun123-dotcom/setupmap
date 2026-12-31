"""대안 등급 점수: 가린 쌍 판정 지시문 묶기, 두 판정 합치기, 열쇠로 과제별 등급 점수 계산(결정 031, 이슈 #145).

    python -m fogmap.graded prompts 쌍.json [--out 지시문.md]
    python -m fogmap.graded merge 쌍.json 판정1.json 판정2.json [--measured 실측.json] [--out 합친판정.json]
    python -m fogmap.graded score 합친판정.json 열쇠.json [--out 등급점수.md] [--json]

관리 칸을 뺀 점수(결정 042, 이슈 #184): merge가 쌍마다 '지금도 관리되나' 칸을 없는 칸으로 보고 매긴 등급도 함께 적고(without_alive),
score가 같은 규칙의 뺀 점수를 원래 점수 옆에 냄. 관리 칸 "?"만 있던 쌍은 뺀 점수에서 보류가 풀림.

기준표·판정 규칙·파일 형식은 eval/대안등급_기준표.md. 요점:
- 칸 다섯(CELLS). 칸마다 "A>B", "A=B"(근거로 같음), "A<B". 앞 네 칸(REQUIRED)은 "?"(가릴 수 없음·근거 없음)도 됨,
  검사 칸만 "-"(띄워 보지 않음)도 됨 → 같음으로 셈
- 판정 하나라도 필요한 칸에 "?"가 있으면 그 쌍은 보류(PENDING): 등급을 매기지 않음. 쌍이 모두 보류인 정답 항목은 0점·표에 '보류'로 따로
- 한쪽에서 본 등급: 한 칸 이상 낫고 못한 칸 없음 → 더 나음, 못한 칸만 있음 → 못함, 섞였거나 모두 같음 → 비슷함,
  판정이 related: false면 무관. 점수는 GRADE_POINTS(같음 1은 엄격 맞힘 쪽)
- 합치기는 원래 쪽을 모른 채 두 경우(A가 원래 / B가 원래)를 모두 계산하고 두 판정 가운데 낮은 쪽(무관 < 못함 < 비슷함 < 더 나음)
- 검사 칸은 시연 과제에서만: 쌍의 demo가 true인 쌍만 판정·실측의 검사 칸을 씀. demo가 없거나 false인 쌍은
  판정의 검사 칸 값을 무시하고 "-"로 셈(무시한 판정자는 tested_ignored에 적음), 실측이 들어오면 거부(끝 코드 1)
- 실측(검사 칸)이 있으면 두 판정의 검사 칸보다 앞섬. 실측을 생략하면(None, 명령에서 --measured 없음) 빈 실측,
  실측 파일이 null·false·배열 등 사전이 아니면 거부(끝 코드 1)
- 점수: 과제마다 (엄격 맞힘 + 엄격으로 못 맞힌 정답 항목마다 가장 가까운 확인된 후보의 점수) / 정답 수, 100% 상한.
  보류 쌍은 같은 항목의 확인된 점수를 내리지 않음(그 항목은 '미확인 후보 있음'으로 따로)

끝 코드: 0 만듦, 1 형식이 틀리거나 맞지 않아 만들지 않음(한 줄 안내), 2 파일을 열 수 없음
"""

import argparse
import json
import os
import sys

CELLS = (("does", "하는 일"), ("terms", "쓰는 조건"), ("alive", "지금도 관리되나"), ("fits", "맞물림"), ("tested", "검사"))
CELL_KEYS = tuple(k for k, _ in CELLS)
VALUES = ("A>B", "A=B", "A<B")
UNTESTED = "-"
UNKNOWN = "?"
REQUIRED = tuple(k for k in CELL_KEYS if k != "tested")    # 근거가 있어야 점수를 매기는 칸
PENDING = "pending"
ORDER = ("unrelated", "worse", "similar", "better")          # 낮은 쪽부터
GRADE_POINTS = {"better": 1.0, "similar": 0.5, "worse": 0.0, "unrelated": 0.0}
GRADE_NAMES = {"better": "더 나음", "similar": "비슷함", "worse": "못함", "unrelated": "무관"}
DROPPED = "alive"                     # 뺀 점수에서 빼는 칸(결정 042: 최신 도구라서 '더 나음'이 나오는지 보려고)
WITHOUT = "without_alive"             # 합친 판정·점수에서 그 칸을 뺀 등급·점수 자리


class GradedError(ValueError):
    pass


# ---------- 읽기와 형식 검사 ----------

def _no_dup_keys(items):
    """JSON 사전에 같은 키(예: 열쇠·실측의 같은 쌍 번호)가 두 번이면 뒤의 것으로 덮어쓰지 않고 거부."""
    out = {}
    for k, val in items:
        if k in out:
            raise GradedError(f"같은 키 {k}가 두 번")
        out[k] = val
    return out


def _load(path):
    with open(path, encoding="utf-8") as f:
        try:
            return json.load(f, object_pairs_hook=_no_dup_keys)
        except json.JSONDecodeError as e:
            raise GradedError(f"{path}: JSON이 아님({e.msg}, {e.lineno}줄)") from None
        except GradedError as e:
            raise GradedError(f"{path}: {e}") from None


def check_pairs(data, where="쌍 파일"):
    """[{"id", "purpose", "a", "b", "demo"(선택, true면 시연 과제), "alive_a"·"alive_b"(선택, 관리 칸 근거 한 줄)}] → id 순서 목록.
    어느 쪽이 원래 것인지 적힌 칸이 있으면 거부. 관리 근거는 둘 다 있거나 둘 다 없어야 함(한쪽만 있으면 어느 쪽이 후보인지 드러남)."""
    pairs = data.get("pairs") if isinstance(data, dict) else None
    if not isinstance(pairs, list) or not pairs:
        raise GradedError(f"{where}: pairs 목록이 없음")
    seen, out = set(), []
    for i, p in enumerate(pairs, 1):
        if not isinstance(p, dict):
            raise GradedError(f"{where}: {i}번째 쌍이 사전이 아님")
        extra = set(p) - {"id", "purpose", "a", "b", "demo", "alive_a", "alive_b"}
        if extra:
            raise GradedError(f"{where}: {i}번째 쌍에 모르는 칸 {sorted(extra)}(원래 쪽 표시는 열쇠 파일에만)")
        for k in ("id", "purpose", "a", "b"):
            if not isinstance(p.get(k), str) or not p[k].strip():
                raise GradedError(f"{where}: {i}번째 쌍의 {k}가 비었거나 글이 아님")
        if ("alive_a" in p) != ("alive_b" in p):
            raise GradedError(f"{where}: {i}번째 쌍의 관리 근거(alive_a·alive_b)가 한쪽에만 있음")
        for k in ("alive_a", "alive_b"):
            if k in p and (not isinstance(p[k], str) or not p[k].strip()):
                raise GradedError(f"{where}: {i}번째 쌍의 {k}가 비었거나 글이 아님")
        if "demo" in p and not isinstance(p["demo"], bool):
            raise GradedError(f"{where}: {i}번째 쌍의 demo(시연 과제인가)가 true/false가 아님")
        if p["id"] in seen:
            raise GradedError(f"{where}: 쌍 번호 {p['id']}가 두 번")
        seen.add(p["id"])
        out.append(p)
    return out


def check_judgment(data, ids, where):
    """{"judge", "company", "verdicts": [{"id", "related", "cells": {칸: {"v", "why"}}}]} → {id: verdict}.
    쌍 파일의 쌍과 꼭 같아야 함. company는 모델을 만든 회사(같은 회사 판정 둘을 거부하려고)."""
    if not isinstance(data, dict) or not isinstance(data.get("judge"), str) or not data["judge"].strip():
        raise GradedError(f"{where}: judge(판정한 모델 이름)가 없음")
    if not isinstance(data.get("company"), str) or not data["company"].strip():
        raise GradedError(f"{where}: company(모델을 만든 회사)가 없음")
    vs = data.get("verdicts")
    if not isinstance(vs, list):
        raise GradedError(f"{where}: verdicts 목록이 없음")
    out = {}
    for i, v in enumerate(vs, 1):
        if not isinstance(v, dict) or not isinstance(v.get("id"), str):
            raise GradedError(f"{where}: {i}번째 판정에 쌍 번호(id)가 없음")
        pid = v["id"]
        if pid in out:
            raise GradedError(f"{where}: 쌍 {pid} 판정이 두 번")
        if pid not in ids:
            raise GradedError(f"{where}: 쌍 파일에 없는 쌍 {pid}")
        if not isinstance(v.get("related"), bool):
            raise GradedError(f"{where}: 쌍 {pid}의 related가 true/false가 아님")
        cells = v.get("cells")
        if v["related"]:
            if not isinstance(cells, dict) or set(cells) != set(CELL_KEYS):
                raise GradedError(f"{where}: 쌍 {pid}의 칸이 다섯({', '.join(CELL_KEYS)})과 다름")
            for k in CELL_KEYS:
                c = cells[k]
                ok = VALUES + ((UNKNOWN,) if k in REQUIRED else (UNTESTED,))
                if not isinstance(c, dict) or c.get("v") not in ok:
                    raise GradedError(f"{where}: 쌍 {pid}의 {k} 칸 값이 {'·'.join(ok)} 가운데 하나가 아님")
                if not isinstance(c.get("why"), str) or not c["why"].strip():
                    raise GradedError(f"{where}: 쌍 {pid}의 {k} 칸에 이유(why)가 없음")
        out[pid] = v
    missing = [p for p in ids if p not in out]
    if missing:
        raise GradedError(f"{where}: 판정이 빠진 쌍 {', '.join(missing)}")
    return out


def check_measured(data, ids, demo_ids, where="실측 파일"):
    """{"쌍 번호": "A>B"|"A=B"|"A<B"} — 검사 칸을 실제로 띄워 본 결과. 시연 과제 쌍(demo_ids)만 받음.
    생략(None)은 부르는 쪽에서 빈 사전으로 바꿈. 여기 오는 null·false·배열·수·글은 형식 오류."""
    if not isinstance(data, dict):
        raise GradedError(f"{where}: 쌍 번호 → 값 사전이 아님")
    for pid, v in data.items():
        if pid not in ids:
            raise GradedError(f"{where}: 쌍 파일에 없는 쌍 {pid}")
        if pid not in demo_ids:
            raise GradedError(f"{where}: 쌍 {pid}는 시연 과제가 아님(검사 칸은 시연 과제에서만, 쌍 파일의 demo)")
        if v not in VALUES:
            raise GradedError(f"{where}: 쌍 {pid} 값이 {'·'.join(VALUES)} 가운데 하나가 아님")
    return data


def check_key(data, where="열쇠 파일"):
    """{"tasks": {과제: {"answer_total", "hit_strict"}}, "pairs": {쌍: {"task", "item", "original": "A"|"B"}}}."""
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), dict) or not isinstance(data.get("pairs"), dict):
        raise GradedError(f"{where}: tasks와 pairs 사전이 있어야 함")
    if not data["tasks"]:
        raise GradedError(f"{where}: tasks가 비었음")
    for t, info in data["tasks"].items():
        if not isinstance(info, dict):
            raise GradedError(f"{where}: 과제 {t}가 사전이 아님")
        total, hit = info.get("answer_total"), info.get("hit_strict")
        if not (isinstance(total, int) and not isinstance(total, bool) and total > 0):
            raise GradedError(f"{where}: 과제 {t}의 answer_total이 1 이상 정수가 아님")
        if not (isinstance(hit, int) and not isinstance(hit, bool) and 0 <= hit <= total):
            raise GradedError(f"{where}: 과제 {t}의 hit_strict가 0~정답 수 정수가 아님")
    for pid, k in data["pairs"].items():
        if not isinstance(k, dict):
            raise GradedError(f"{where}: 쌍 {pid}가 사전이 아님")
        for f in ("task", "item", "original"):                  # 배열·사전이면 아래 비교가 TypeError로 죽으므로 자료형 먼저
            if not isinstance(k.get(f), str) or not k[f].strip():
                raise GradedError(f"{where}: 쌍 {pid}의 {f}가 비었거나 글이 아님")
        if k["original"] not in ("A", "B"):
            raise GradedError(f"{where}: 쌍 {pid}의 original이 A·B가 아님")
        if k["task"] not in data["tasks"]:
            raise GradedError(f"{where}: 쌍 {pid}의 과제 {k['task']}가 tasks에 없음")
    return data


# ---------- 규칙 ----------

def unknown_cells(verdict, skip=()):
    """필요한 칸 가운데 가릴 수 없음("?")인 칸. skip에 든 칸은 보지 않음."""
    if not verdict["related"]:
        return []
    return [k for k in REQUIRED if k not in skip and verdict["cells"][k]["v"] == UNKNOWN]


def grade_side(verdict, original, skip=()):
    """한 판정에서, original("A"|"B")이 원래 것일 때 다른 쪽(후보)의 등급. 필요한 칸에 근거가 없으면 보류.
    skip에 든 칸(예: 관리 칸)은 없는 칸으로 보고 등급과 보류를 정함."""
    if not verdict["related"]:
        return "unrelated"
    if unknown_cells(verdict, skip):
        return PENDING
    cand_better = "A>B" if original == "B" else "A<B"
    cand_worse = "A<B" if original == "B" else "A>B"
    vals = [verdict["cells"][k]["v"] for k in CELL_KEYS if k not in skip]
    better, worse = cand_better in vals, cand_worse in vals
    if better and not worse:
        return "better"
    if worse and not better:
        return "worse"
    return "similar"


def lower(*grades):
    return min(grades, key=ORDER.index)


def _tested_ignored(verdict, demo):
    """시연 과제가 아닌 쌍에서 판정이 검사 칸에 "-" 아닌 값을 적었나(그 값은 셈에 쓰지 않음)."""
    return not demo and verdict["related"] and verdict["cells"]["tested"]["v"] != UNTESTED


def _with_tested(verdict, demo, measured):
    """셈에 쓸 판정: 시연 과제가 아니면 검사 칸을 "-"로, 시연 과제에 실측이 있으면 실측으로."""
    if not verdict["related"]:
        return verdict
    if not demo:
        if not _tested_ignored(verdict, demo):
            return verdict
        tested = {"v": UNTESTED, "why": "시연 과제가 아님(판정 값 무시)"}
    elif measured is not None:
        tested = {"v": measured, "why": "실측(판정보다 앞섬)"}
    else:
        return verdict
    return {**verdict, "cells": {**verdict["cells"], "tested": tested}}


def merge(pairs, judgments, measured=None):
    """판정 둘을 합침. 쌍마다 원래가 A일 때·B일 때 후보 등급을 판정별로, 그리고 낮은 쪽.
    어느 판정이든 필요한 칸이 "?"면 그 쌍은 보류(merged 두 쪽 모두 PENDING, pending에 판정자별 칸).
    관리 칸(DROPPED)을 뺀 합친 등급도 같은 규칙으로 WITHOUT에 둠(결정 042)."""
    if len(judgments) != 2:
        raise GradedError("판정은 꼭 둘(서로 다른 모델)")
    ids = [p["id"] for p in pairs]
    checked = [check_judgment(j, ids, f"판정 {i}") for i, j in enumerate(judgments, 1)]
    names = [j["judge"] for j in judgments]
    if names[0] == names[1]:
        raise GradedError(f"두 판정의 judge가 같음({names[0]}): 서로 다른 모델 둘이 따로 해야 함")
    companies = [j["company"] for j in judgments]
    if companies[0].strip().lower() == companies[1].strip().lower():
        raise GradedError(f"두 판정의 company가 같음({companies[0]}): 서로 다른 회사 모델 둘이 따로 해야 함")
    demo = {p["id"]: p.get("demo", False) for p in pairs}
    measured = {} if measured is None else check_measured(measured, ids, [p for p in ids if demo[p]])
    out = []
    for pid in ids:
        row = {"id": pid, "judges": {}, "merged": {}, WITHOUT: {}}
        used = [_with_tested(c[pid], demo[pid], measured.get(pid)) for c in checked]
        for side in ("A", "B"):
            gs = []
            for name, u in zip(names, used):
                g = grade_side(u, side)
                row["judges"].setdefault(name, {})[f"original_{side}"] = g
                gs.append(g)
            row["merged"][f"original_{side}"] = PENDING if PENDING in gs else lower(*gs)
            ws = [grade_side(u, side, skip=(DROPPED,)) for u in used]
            row[WITHOUT][f"original_{side}"] = PENDING if PENDING in ws else lower(*ws)
        missing = {n: unknown_cells(c[pid]) for n, c in zip(names, checked) if unknown_cells(c[pid])}
        if missing:
            row["pending"] = missing
        row["split"] = any(len({row["judges"][n][f"original_{s}"] for n in names}) > 1 for s in ("A", "B"))
        if pid in measured:
            row["measured_tested"] = measured[pid]
        ignored = [n for n, c in zip(names, checked) if _tested_ignored(c[pid], demo[pid])]
        if ignored:
            row["tested_ignored"] = ignored
        out.append(row)
    return {"judges": names, "companies": companies, "pairs": out}


def _task_scores(key, grade_of):
    """열쇠와 쌍별 등급(grade_of(쌍 번호, 원래 쪽))으로 과제별 점수 행."""
    best, has_pending = {}, set()       # (과제, 항목) → 확인된 후보의 가장 높은 등급(없으면 None) / 보류 쌍이 있는 항목
    for pid, k in key["pairs"].items():
        g = grade_of(pid, k["original"])
        slot = (k["task"], k["item"])
        if g == PENDING:
            has_pending.add(slot)
            best.setdefault(slot, None)
        else:
            best[slot] = g if best.get(slot) is None else max(best[slot], g, key=ORDER.index)
    out = {}
    for t, info in key["tasks"].items():
        total, hit = info["answer_total"], info["hit_strict"]
        slots = [s for s in best if s[0] == t]
        if hit + len(slots) > total:
            raise GradedError(f"과제 {t}: 엄격 맞힘 {hit} + 쌍이 있는 항목 {len(slots)} > 정답 수 {total}")
        grades = [PENDING if best[s] is None else best[s] for s in slots]
        points = hit + sum(GRADE_POINTS.get(g, 0.0) for g in grades)
        count = {g: grades.count(g) for g in ORDER + (PENDING,)}
        out[t] = {"graded_points": points, "graded": min(points / total, 1.0),
                  "better": count["better"], "similar": count["similar"], "worse": count["worse"],
                  "unrelated": count["unrelated"], "pending": count[PENDING],
                  "unconfirmed_too": sum(1 for s in slots if s in has_pending and best[s] is not None),
                  "no_candidate": total - hit - len(slots)}
    return out


def score(merged, key):
    """과제별 등급 점수. 열쇠와 합친 판정의 쌍이 꼭 같아야 함. 한 정답 항목에 쌍이 여럿이면 확인된(보류 아닌) 것 가운데 가장 높은 것.
    보류 쌍은 그 점수를 내리지 않고, 확인된 후보도 있는 항목은 unconfirmed_too(미확인 후보 있음)로 따로 셈.
    쌍이 모두 보류인 항목만 보류(0점, pending 수로 따로). 그래서 보류가 있으면 등급 점수는 하한.
    합친 판정의 모든 쌍에 관리 칸을 뺀 등급(WITHOUT)이 있으면 같은 규칙의 뺀 점수를 행의 WITHOUT에, 없으면(옛 파일) None."""
    check_key(key)
    rows = merged.get("pairs") if isinstance(merged, dict) else None
    if not isinstance(rows, list):
        raise GradedError("합친 판정 파일: pairs 목록이 없음")
    got = {}
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get("merged"), dict) or not isinstance(r.get("id"), str):
            raise GradedError("합친 판정 파일: 쌍 형식이 틀림(merge 결과를 그대로 주세요)")
        for field in ("merged", WITHOUT):
            if field == WITHOUT and field not in r:
                continue
            if not isinstance(r[field], dict):
                raise GradedError(f"합친 판정 파일: 쌍 {r['id']}의 {field}가 사전이 아님")
            for s in ("A", "B"):
                if r[field].get(f"original_{s}") not in ORDER + (PENDING,):
                    raise GradedError(f"합친 판정 파일: 쌍 {r['id']}의 등급이 틀림({field})")
        if r.get("id") in got:
            raise GradedError(f"합친 판정 파일: 쌍 {r['id']}가 두 번")
        got[r.get("id")] = r
    no_key = sorted(set(got) - set(key["pairs"]))
    if no_key:
        raise GradedError(f"열쇠가 없는 쌍: {', '.join(no_key)}")
    no_verdict = sorted(set(key["pairs"]) - set(got))
    if no_verdict:
        raise GradedError(f"판정이 없는 쌍: {', '.join(no_verdict)}")
    full = _task_scores(key, lambda pid, o: got[pid]["merged"][f"original_{o}"])
    has_without = all(WITHOUT in r for r in got.values())
    without = _task_scores(key, lambda pid, o: got[pid][WITHOUT][f"original_{o}"]) if has_without else {}
    out = []
    for t, info in key["tasks"].items():
        total, hit = info["answer_total"], info["hit_strict"]
        out.append({"task": t, "answer_total": total, "hit_strict": hit, "strict": hit / total,
                    **full[t], WITHOUT: without.get(t)})
    return out


# ---------- 출력 ----------

PROMPT_HEAD = """# 대안 판정 지시문

아래 쌍마다 A와 B를 기준표 다섯 칸으로 견줍니다. 어느 쪽이 원래 프로젝트가 쓴 것인지는 알려 주지 않습니다. 짐작하지 말고 적힌 설명과 공개 문서·기록만으로 판정합니다.
다른 판정자의 답을 보지 않고 따로 합니다.

칸(키 / 이름 / 무엇을 보나)
{cells}

칸마다 값 하나: "A>B"(A가 나음), "A=B"(근거를 보니 같음), "A<B"(B가 나음).
근거를 찾지 못해 가릴 수 없으면 "A=B"로 두지 말고 "?"(검사 칸 빼고 네 칸). 그 쌍은 점수를 매기지 않고 보류합니다.
"?"는 칸 설명의 확인할 곳(지금도 관리되나는 공식 저장소 커밋·릴리스나 갱신 시각·공지, 맞물림은 목적에 적힌 조건)을 찾아봐도 근거가 없을 때만 씁니다.
검사 칸은 시연 과제에서만 판정합니다. 쌍에 '시연 과제: 아니오'로 적힌 쌍은 검사 칸을 꼭 "-"로 둡니다(다른 값을 적어도 셈에 쓰지 않음).
시연 과제라도 실제로 띄워 보지 않았으면 "-".
칸마다 이유 한 줄(why)을 적습니다.
A와 B가 목적에 비춰 아예 다른 일을 하면 related를 false로 두고 cells는 비워도 됩니다.

답 형식(JSON 하나, 다른 글 없이)
```json
{{"judge": "<모델 이름>", "company": "<모델을 만든 회사>", "verdicts": [
  {{"id": "<쌍 번호>", "related": true, "cells": {{
    "does": {{"v": "A>B", "why": "…"}}, "terms": {{"v": "A=B", "why": "…"}}, "alive": {{"v": "A<B", "why": "…"}},
    "fits": {{"v": "A=B", "why": "…"}}, "tested": {{"v": "-", "why": "띄워 보지 않음"}}}}}}
]}}
```
"""

CELL_HELP = {
    "does": "목적에 필요한 일을 하나(예: 궤도 자료로 지금 위치를 계산하나)",
    "terms": "돈·가입·설치 없이 쓰나, 라이선스가 쓰는 데 걸리지 않나",
    "alive": ("최근 1년 안에 새 판이나 고친 기록이 있나. 확인할 곳: 코드는 공식 저장소의 커밋·릴리스, "
              "자료·서비스는 갱신 시각·변경 공지·상태 페이지(예: 지난달 새 판이 3년 전 마지막 판보다 나음)"),
    "fits": ("목적에 적힌 조건(설치 없이 브라우저, 학습 흐름 등)에서 흔히 같이 쓰는 부품·형식과 함께 돌아가나. "
             "특정 부품 목록은 주지 않으니 목적 글로 가림(예: 설치 없이 브라우저가 조건이면 브라우저에서 바로 불리는 쪽이 설치가 필요한 쪽보다 나음)"),
    "tested": "셋업에서 실제로 띄워 검사를 통과하나(띄워 본 것만)",
}


# 쌍에 후보 건강도 근거(fogmap.health의 evidence)가 있을 때만 그 쌍 아래에 붙임(이슈 #241). 등급은 판정이 정하고 점수로 자동으로 정하지 않음
ALIVE_HELP = ("'지금도 관리되나' 칸의 참고 근거(공개 기록을 자동으로 모은 것). 점수가 낮다는 이유만으로 못하다고 하지 않습니다"
              "(고칠 것이 없는 작은 도구도 낮게 나옴). '모름'은 나쁘다는 뜻이 아니니 칸 설명의 확인할 곳을 직접 찾아봅니다.")


def prompts(pairs):
    cells = "\n".join(f"- {k} / {name} / {CELL_HELP[k]}" for k, name in CELLS)
    parts = [PROMPT_HEAD.format(cells=cells), "## 쌍\n"]
    for p in pairs:
        demo = "예(검사 칸 판정)" if p.get("demo") else "아니오(검사 칸은 -)"
        parts.append(f"### {p['id']}\n- 목적: {p['purpose']}\n- 시연 과제: {demo}\n- A: {p['a']}\n- B: {p['b']}\n")
        if "alive_a" in p:
            parts.append(f"{ALIVE_HELP}\n- A 관리 근거: {p['alive_a']}\n- B 관리 근거: {p['alive_b']}\n")
    return "\n".join(parts)


def _pct(x):
    return f"{x * 100:.0f}%"


def _pts(r):
    return f"{r['graded_points']:g} ({_pct(r['graded'])})"


def _counts(r):
    return f"| {r['better']} | {r['similar']} | {r['worse']} | {r['unrelated']} | {r['pending']} | {r['unconfirmed_too']} | {r['no_candidate']} |"


COUNT_HEAD = "더 나은 대안 | 비슷한 대안 | 못한 대안 | 무관 | 보류 | 미확인 후보 있음 | 후보 없음 |"


def table(rows):
    """두 점수(관리 칸 넣음·뺌)를 한 표에 나란히, 아래에 뺀 점수의 등급 나눔. 뺀 등급이 없는 옛 파일이면 '없음'."""
    lines = ["| 과제 | 정답 수 | 엄격 | 등급 점수 | 등급 점수(관리 칸 뺌) | " + COUNT_HEAD,
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        w = r.get(WITHOUT)
        lines.append(f"| {r['task']} | {r['answer_total']} | {r['hit_strict']} ({_pct(r['strict'])}) | {_pts(r)} "
                     f"| {_pts(w) if w else '없음'} " + _counts(r))
    if any(r.get(WITHOUT) for r in rows):
        lines += ["", "관리 칸(지금도 관리되나)을 뺀 등급 나눔", "",
                  "| 과제 | 등급 점수(관리 칸 뺌) | " + COUNT_HEAD, "|---|---|---|---|---|---|---|---|---|"]
        lines += [f"| {r['task']} | {_pts(r[WITHOUT])} " + _counts(r[WITHOUT]) for r in rows if r.get(WITHOUT)]
    else:
        lines += ["", "관리 칸을 뺀 점수: 없음(합친 판정에 뺀 등급이 없음. merge를 다시 돌리면 나옴)"]
    return "\n".join(lines) + "\n"


def _write(path, text):
    if path:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"→ {path}")
    else:
        sys.stdout.write(text)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.graded", description="대안 등급 점수(결정 031)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prompts", help="가린 쌍 → 판정 지시문 묶음")
    p.add_argument("pairs")
    p.add_argument("--out")
    p = sub.add_parser("merge", help="판정 둘 → 합친 판정(낮은 쪽)")
    p.add_argument("pairs")
    p.add_argument("judgments", nargs=2)
    p.add_argument("--measured", help="검사 칸 실측(쌍 번호 → A>B·A=B·A<B)")
    p.add_argument("--out")
    p = sub.add_parser("score", help="합친 판정 + 열쇠 → 과제별 등급 점수")
    p.add_argument("merged")
    p.add_argument("key")
    p.add_argument("--out")
    p.add_argument("--json", action="store_true", help="표 대신 JSON")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    if a.cmd == "prompts":
        paths = [a.pairs]
    elif a.cmd == "merge":
        paths = [a.pairs, *a.judgments] + ([a.measured] if a.measured else [])
    else:
        paths = [a.merged, a.key]
    for path in paths:
        if not os.path.isfile(path):
            print(f"파일을 열 수 없음: {path}. 경로를 확인하세요", file=sys.stderr)
            return 2
    try:
        if a.cmd == "prompts":
            _write(a.out, prompts(check_pairs(_load(a.pairs))))
        elif a.cmd == "merge":
            pairs = check_pairs(_load(a.pairs))
            measured = None                                     # None은 '생략'만 뜻함
            if a.measured:
                measured = _load(a.measured)
                if measured is None:                            # 파일 내용 null은 생략이 아니라 형식 오류
                    raise GradedError("실측 파일: 쌍 번호 → 값 사전이 아님(null)")
            result = merge(pairs, [_load(j) for j in a.judgments], measured)
            _write(a.out, json.dumps(result, ensure_ascii=False, indent=1) + "\n")
            n = sum(r["split"] for r in result["pairs"])
            print(f"쌍 {len(result['pairs'])}개 합침, 두 판정이 갈린 쌍 {n}개(낮은 쪽으로 셈)", file=sys.stderr)
        else:
            rows = score(_load(a.merged), _load(a.key))
            _write(a.out, json.dumps(rows, ensure_ascii=False, indent=1) + "\n" if a.json else table(rows))
    except GradedError as e:
        print(f"만들지 않음: {e}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"파일을 열 수 없음: {e.filename} ({e.strerror})", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
