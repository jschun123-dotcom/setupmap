"""단계마다 방법론을 하나씩 추천하기 (M09, 의도 문서 1절, 결정 067·083). 가장 좋은 것을 고르지 않고 내 조건에 맞춘다.

추천은 규칙으로 계산한다. 조건을 바꾸면 바로 바뀌고 까닭을 하나씩 보일 수 있다. 언어 모델이 하는 일은 둘뿐이다:
구상에서 조건을 짐작하기, 조사에서 찾은 방법론의 맞는 조건 적기. 뒤의 것은 보이기만 하고 추천의 계산에 넣지 않는다. 마지막 선택은 사람이 한다.
"""
from functools import cache
from typing import Literal, get_args

from pydantic import BaseModel

from ...api.errors import NotFound
from ...db import Db, now
from ..m04_collect.record import item_key
from . import method_catalog as cat
from . import method_list as lst
from .method_catalog import CONDITIONS, LEVELS, METHODS, Cell

Basis = Literal["원전", "견해", "추론"]
MISFIT = 2  # 안 맞는 조건 하나는 맞는 조건 둘을 지운다 [추론]
OWN = 2  # 단계를 가르려고 더 물은 조건은 어디에나 쓰는 여섯 조건의 두 배로 친다 [추론]
ALL = {**CONDITIONS, **lst.ASKED}
# 짐작한 것도 없을 때. 이 서비스를 쓰는 사람(그 분야를 모르고 AI로 만드는 개인)에 맞춘다
BASIC = {"people": "solo", "period": "months", "familiarity": "new", "ai_share": "most", "risk": "none", "outside": "none"}
DEFAULT = {**BASIC, "money": "no", "users": "no", "ask": "no", "complex": "screen", "size": "small", "hardware": "no",
           "data": "no", "existing": "no", "question": "none", "measure": "no"}

YesNo = Literal["yes", "no"]
Complex = Literal["screen", "data", "rules", "links", "none"]
Size = Literal["small", "middle", "large"]
Question = Literal["none", "known", "why", "effect", "build"]


class Conditions(BaseModel):
    people: cat.People
    period: cat.Period
    familiarity: cat.Familiarity
    ai_share: cat.AiShare
    risk: cat.Risk
    outside: cat.Outside
    money: YesNo = "no"
    users: YesNo = "no"
    ask: YesNo = "no"
    complex: Complex = "screen"
    size: Size = "small"
    hardware: YesNo = "no"
    data: YesNo = "no"
    existing: YesNo = "no"
    question: Question = "none"
    measure: YesNo = "no"


ConditionName = Literal["people", "period", "familiarity", "ai_share", "risk", "outside"]  # 찾은 방법론에 모델이 적는 조건
assert set(get_args(ConditionName)) == set(CONDITIONS) == set(BASIC)
assert set(ALL) == set(DEFAULT) == set(Conditions.model_fields)
assert all(set(get_args(f.annotation)) == set(ALL[k][1]) for k, f in Conditions.model_fields.items())
WRITTEN = {m.key: m for m in METHODS}
LISTED = {m.key: m for m in lst.GENERAL + lst.DOMAIN}
assert set(WRITTEN) <= set(LISTED)
_NAMES = {item_key(n): m.key for m in lst.GENERAL + lst.DOMAIN for n in (m.name, m.name_en)} | {
    item_key(n): m.key for m in METHODS for n in (m.name, *m.aliases)}


class FoundFit(BaseModel):
    candidate_id: int
    condition: ConditionName
    value: str
    fits: bool
    why: str


# --- 계산 ------------------------------------------------------------------

def spec_level(c: dict[str, str]) -> tuple[int, list[str]]:
    """명세와 설계의 무게와 까닭. docs/research/방법론_견주기_기준.md 의 표 그대로."""
    level = {"solo": 1, "team": 2, "many": 3}[c["people"]]
    why = [f"{_said('people', c)}: {LEVELS[level]}에서 시작"]
    if c["familiarity"] == "new" and level > 2:
        level = 2
        why.append(f"{_said('familiarity', c)}: 길게 써도 곧 바뀌므로 중간까지만")
    if c["familiarity"] == "known" and c["period"] != "weeks":
        level += 1
        why.append(f"{_said('familiarity', c)}: 미리 적을 수 있어 한 단계 올림")
    if c["period"] != "weeks" and level < 2:
        level = 2
        why.append(f"{_said('period', c)}: 까닭을 잊지 않게 결정 기록이 있는 중간부터")
    if c["outside"] in ("documents", "contract"):
        level += 1
        why.append(f"{_said('outside', c)}: 내야 할 것이 있어 한 단계 올림")
    if c["outside"] == "regulated":
        level = 4
        why.append(f"{_said('outside', c)}: 추적과 승인이 필요해 최고로")
    return min(level, 4), why


def verify_level(c: dict[str, str]) -> tuple[int, list[str]]:
    level = 1 if c["ai_share"] == "little" else 2
    why = [f"{_said('ai_share', c)}: " + ("낮음에서 시작" if level == 1 else "사람이 다 보지 못하므로 중간에서 시작")]
    if c["risk"] == "some":
        level += 1
        why.append(f"{_said('risk', c)}: 한 단계 올림")
    if c["period"] == "keep" and level < 3:
        level = 3
        why.append(f"{_said('period', c)}: 고칠 때 깨지지 않게 회귀 묶음이 있는 높음부터")
    if c["risk"] == "high":
        level = 4
        why.append(f"{_said('risk', c)}: 그 부분만이라도 최고로")
    if c["outside"] == "regulated":
        level = 4
        why.append(f"{_said('outside', c)}: 감사 기록이 필요해 최고로")
    return min(level, 4), why


def _said(name: str, c: dict[str, str]) -> str:
    return _words(name, [c[name]])


def _words(name: str, picked) -> str:
    """조건을 화면 글자로. 예와 아니오로 답하는 것은 답만 적어도 뜻이 통한다."""
    label, values = {**ALL, **lst.NOT_ASKED}[name]
    said = ", ".join(values[v] for v in picked)
    return said if set(values) == {"yes", "no"} or picked == ["none"] and name == "question" else f"{label}: {said}"


@cache
def _facts(key: str, good: bool) -> tuple[cat.Fit, ...]:
    """맞는(안 맞는) 조건. 근거를 적어 둔 방법은 여섯 조건을 그것으로 쓰고, 나머지는 목록의 추론."""
    m = LISTED[key]
    listed = m.fits if good else m.unfits
    if known := WRITTEN.get(m.key):
        written = known.fits if good else known.unfits
        return (*written, *(cat.Fit(k, tuple(v), "", "추론") for k, v in listed.items() if k not in CONDITIONS))
    return tuple(cat.Fit(k, tuple(v), "", "추론") for k, v in listed.items())


def _side(facts, c: dict[str, str]) -> list[dict]:
    """mine: 내 조건과 같은가. 묻지 않은 조건은 None."""
    return [{"text": _words(f.condition, f.values), "why": f.why, "name": f.condition,
             "basis": f.basis, "mine": c[f.condition] in f.values if f.condition in c else None} for f in facts]


def _name(m: lst.Item) -> str:
    return WRITTEN[m.key].name if m.key in WRITTEN else m.name


def _option(m: lst.Item, c: dict[str, str], pages: dict[str, str]) -> dict:
    good, bad = _side(_facts(m.key, True), c), _side(_facts(m.key, False), c)
    return {"key": m.key, "name": _name(m), "name_en": m.name_en, "form": m.form, "helper": m.helper,
            "summary": m.summary, "source_url": m.source, "direct": m.direct, "fits": good, "unfits": bad, "score": _score(m.key, c),
            "page_url": pages.get(m.key)}


def _hits(key: str, good: bool, c: dict[str, str]) -> list[str]:
    return [f.condition for f in _facts(key, good) if c.get(f.condition) in f.values]


def _score(key: str, c: dict[str, str]) -> int:
    return sum(OWN if name in lst.ASKED else 1 for name in _hits(key, True, c)) - MISFIT * len(_hits(key, False, c))


def _rank(m: lst.Item, c: dict[str, str]) -> tuple:
    """혼자 쓰는 것이 곁들이는 것보다 먼저. 그 안에서 점수, 그 단계의 조건에 맞은 수, 적어 둔 조건 가운데 맞은 몫, 글을 직접 본 것, 여러 목록에 나온 것 차례."""
    mine = _hits(m.key, True, c)
    return m.helper, -_score(m.key, c), -sum(n in lst.ASKED for n in mine), -len(mine) / len(_facts(m.key, True)), not m.direct, -m.seen, m.key


def _matched(stage: str, c: dict[str, str]) -> list[lst.Item]:
    """조건에 맞는 것을 맞는 차례로. 안 맞는 조건에 하나라도 걸리거나 맞는 조건이 하나도 없으면 뺀다."""
    ok = [m for m in lst.GENERAL if m.stage == stage and _hits(m.key, True, c) and not _hits(m.key, False, c)]
    return sorted(ok, key=lambda m: _rank(m, c))


def _first(matched: list[lst.Item]) -> str | None:
    return next((m.key for m in matched if not m.helper), None)


def _left_out(gone: list[dict]) -> list[dict]:
    """뺀 까닭마다 몇 개와 이름. 까닭이 여럿이면 먼저 걸린 것 하나."""
    by: dict[str, list[str]] = {}
    for o in gone:
        bad = next((u["text"] for u in o["unfits"] if u["mine"]), None)
        by.setdefault(f"이럴 때는 맞지 않음 - {bad}" if bad else "내 조건과 맞는 것이 하나도 없음", []).append(o["name"])
    return [{"why": why, "names": names} for why, names in sorted(by.items(), key=lambda x: -len(x[1]))]


def _best(stage: str, c: dict[str, str]) -> str | None:
    """이 조건에서 화면이 추천하는 것. 그 단계가 필요 없으면 None."""
    return _first(_matched(stage, c)) if _needed(stage, c)[0] else None


def _otherwise(stage: str, c: dict[str, str], best: str) -> list[dict]:
    """조건 하나만 달랐다면 무엇을 추천했을까. 서로 다른 답 둘까지. 그 조건에서 단계가 필요 없어지면 적지 않는다."""
    seen, out = {best, None}, []
    for name in [*(k for k, s in lst.STAGE_OF.items() if s == stage), *CONDITIONS]:
        for value in ALL[name][1]:
            top = _best(stage, {**c, name: value}) if value != c[name] else None
            if top not in seen:
                seen.add(top)
                out.append({"when": _said(name, {name: value}), "name": _name(LISTED[top])})
                break
        if len(out) == 2:
            break
    return out


def _needed(stage: str, c: dict[str, str]) -> tuple[bool, str]:
    if stage == "plan" and c["familiarity"] == "known" and c["money"] == c["users"] == "no":
        return False, "무엇을 만들지 이미 정해져 있어, 다시 정리하지 않고 바로 설계로 넘어감"
    if stage == "study" and c["question"] == "none":
        return False, "새로 알아내거나 확인할 물음이 없음"
    return True, ""


BACK = {"plan": "만들 것이 바뀌거나, 쓸 사람이나 돈이 걸릴 때", "study": "답이 알려지지 않은 물음이 생길 때"}


def stage_view(stage: str, c: dict[str, str], picked: str | None = None, pages: dict[str, str] | None = None, own: dict | None = None) -> dict:
    """own: 목록에 없지만 사람이 고른 것(조사에서 찾은 후보)."""
    here, fit = [m for m in lst.GENERAL if m.stage == stage], _matched(stage, c)
    gone = [_option(m, c, pages or {}) for m in here if m not in fit]
    shown = [_option(m, c, pages or {}) for m in fit]
    needed, why = _needed(stage, c)
    first, best = _first(fit), _best(stage, c)
    if picked and (other := next((o for o in gone if o["key"] == picked), None)):
        shown = [*shown, other]  # 조건에 안 맞는데 사람이 고른 것
    if own:
        shown, picked = [*shown, own], own["key"]
    title, when = lst.STAGES[stage]
    return {"key": stage, "title": title, "when": when, "total": len(here), "matched": len(fit), "needed": needed,
            "why_not_needed": why, "needed_when": BACK.get(stage, ""), "recommended": best, "suggest": first,
            "chosen": picked or best, "picked": bool(picked), "options": shown, "left_out": _left_out(gone),
            "otherwise": _otherwise(stage, c, best) if best else [],
            "lists": [{"title": v["title"], "url": v["url"]} for k, v in lst.LISTS.items() if any(k in m.lists for m in here)]}


def _knob(steps: dict[int, tuple[str, tuple[Cell, ...]]], advised: tuple[int, list[str]], chosen: int | None) -> dict:
    level, why = advised
    return {"level": chosen or level, "recommended": level, "why": why,
            "steps": [{"level": n, "name": LEVELS[n], "effort": effort, "adds": [c.cell_name for c in cells]}
                      for n, (effort, cells) in steps.items()]}


def compute(c: dict[str, str], found: list[dict] = (), spec: int | None = None, verify: int | None = None,
            picked: dict[str, str | None] | None = None, domain: str | None = None) -> dict:
    c, picked = {**DEFAULT, **c}, picked or {}
    kept = next((f for f in found if f"c{f['candidate_id']}" == picked.get("run")), None)
    pages, extra, books = _sorted_found([f for f in found if f is not kept])
    mine = {m.key: m for m in lst.GENERAL}
    stages = [stage_view(s, c, k if (k := picked.get(s)) in mine and mine[k].stage == s else None, pages, _kept(kept) if kept and s == "run" else None)
              for s in lst.STAGES]
    knobs = {"spec": _knob(cat.SPEC, spec_level(c), spec), "verify": _knob(cat.VERIFY, verify_level(c), verify)}
    chosen = [WRITTEN[s["chosen"]] for s in stages if s["chosen"] in WRITTEN]
    cells = [{"group": "method", "level": 0, "of": m.name, **cell._asdict()} for m in chosen for cell in m.cells]
    for group, steps in (("spec", cat.SPEC), ("verify", cat.VERIFY)):
        cells += [{"group": group, "level": n, "of": LEVELS[n], **cell._asdict()} for n in steps if n <= knobs[group]["level"] for cell in steps[n][1]]
    here = [_option(m, c, pages) | {"stage": lst.STAGES[m.stage][0]} for m in lst.DOMAIN if m.domain == domain]
    return {"stages": stages, "domain": {"name": domain, "items": here}, "found": extra, "books": books, **knobs, "cells": cells,
            "disagreements": list(cat.DISAGREE)}


def _kept(f: dict) -> dict:
    """단계를 나누기 전의 화면에서 고른 조사 후보. 어느 단계의 것인지 적힌 적이 없어, 그때의 한 칸을 이어받은 진행 단계에 둔다."""
    good, bad = _found_sides(f)
    return {"key": f"c{f['candidate_id']}", "name": f["name"], "name_en": f["name"], "form": "방법", "helper": False, "summary": f["line"] or "",
            "source_url": f["page_url"], "direct": True, "fits": good, "unfits": bad, "score": 0, "page_url": f["page_url"]}


def _found_sides(f: dict) -> list[list[dict]]:
    return [_side([cat.Fit(r["condition_name"], (r["condition_value"],), r["reason"], "추론") for r in f["fit"] if bool(r["fits"]) is good], {})
            for good in (True, False)]


def _known(name: str) -> str | None:
    """그 이름의 방법이 목록에 있으면 열쇠."""
    return _NAMES.get(item_key(name))


def _sorted_found(found: list[dict]) -> tuple[dict[str, str], list[dict], list[dict]]:
    """조사에서 찾은 것 → (목록에 있는 방법 → 이번에 연 쪽, 목록에 없는 방법, 읽을 글). DDBM 캔버스는 어디에도 넣지 않고, 그것을 다룬 책과 논문만 읽을 글로."""
    pages, extra, books = {}, [], []
    for f in found:
        if known := _known(f["name"]):
            pages.setdefault(known, f["page_url"])
            continue
        dropped = lst.is_not_method(f["name"])
        if dropped and not lst.is_reading(f["name"], f["page_url"]):
            continue
        about = set() if dropped else lst.named_in(f"{f['name']} {f['line'] or ''}")
        for key in about:
            pages.setdefault(key, f["page_url"])
        row = {"name": f["name"], "summary": f["line"] or "", "page_url": f["page_url"]}
        if about or dropped or lst.is_reading(f["name"], f["page_url"]):
            books.append(row)
        else:
            sides = _found_sides(f)
            extra.append({**row, "fits": sides[0], "unfits": sides[1]})
    return pages, extra, books


# --- 저장과 보기 --------------------------------------------------------------

def view(db: Db, case_id: int) -> dict:
    row = db.one("SELECT * FROM method_choice WHERE case_id = %s", case_id)
    more = {(r["kind"], r["name"]): r["value"] for r in db.all("SELECT kind, name, value FROM method_more WHERE case_id = %s", case_id)}
    c = {k: more.get(("condition", k), v) for k, v in DEFAULT.items()} | ({k: row[k] for k in CONDITIONS} if row else {})
    found = _found(db, case_id)
    picked = _picked(row, {name: value for (kind, name), value in more.items() if kind == "method"}, found)
    said = {r["field"]: r["value"] for r in db.all("SELECT field, value FROM case_input WHERE case_id = %s", case_id)}
    # 출처를 적기 전의 판이 남긴 줄은 무엇을 사람이 골랐는지 모른다. 고르지 않은 것을 골랐다고 하지 않게 짐작으로 본다
    sources = {k: more.get(("source", k)) or ("guess" if row and (k in CONDITIONS or ("condition", k) in more) else "default") for k in DEFAULT}
    made = compute(c, found, row and row["spec_level"], row and row["verify_level"], picked, lst.domain_of(said))
    return {"conditions": c, "source": row["source"] if row else "default", "sources": sources,
            "asked": [{"name": k, "label": label, "stage": lst.STAGE_OF.get(k), "values": [{"value": v, "text": t} for v, t in values.items()]}
                      for k, (label, values) in ALL.items()], **made}


def _stage_of(key: str | None) -> str | None:
    return next((m.stage for m in lst.GENERAL if m.key == key), None)


def _picked(row: dict | None, more: dict[str, str], found: list[dict]) -> dict[str, str]:
    """단계마다 사람이 고른 것. 단계를 나누기 전에는 무엇을 골라도 method_key 한 칸에 적었으므로, 그 방법의 단계로 읽는다.
    그때는 조사에서 찾은 것도 'c후보번호'로 골랐다. 지금 목록에 있는 방법이면 그것으로 읽고, 없으면 그대로 둔다.
    책, 안내서, 논문은 방법이 아니라 읽을거리라 골랐던 것이라도 '참고할 책'에 둔다(_sorted_found 와 같은 규칙)."""
    key = row and row["method_key"]
    if mine := next((f for f in found if f"c{f['candidate_id']}" == key), None):
        if (listed := _known(mine["name"])) and _stage_of(listed):
            key = listed
        elif listed or _sorted_found([mine])[1]:
            return {"run": key} | more
    return ({stage: key} if (stage := _stage_of(key)) else {}) | more


def _found(db: Db, case_id: int) -> list[dict]:
    """조사의 1번 자리에서 찾아 열어 본 것. 고른 것만."""
    rows = db.all("SELECT c.candidate_id, c.cand_name AS name, e.page_url, e.title_line AS line FROM candidate c "
                  "JOIN source_path p ON p.candidate_id = c.candidate_id JOIN research_event e ON e.event_id = p.open_event_id "
                  "WHERE c.case_id = %s AND EXISTS (SELECT 1 FROM method_found_fit f WHERE f.candidate_id = c.candidate_id) "
                  "ORDER BY e.event_id", case_id)
    fit = db.all("SELECT f.* FROM method_found_fit f JOIN candidate c ON c.candidate_id = f.candidate_id WHERE c.case_id = %s "
                 "ORDER BY f.candidate_id, f.condition_name, f.condition_value", case_id)
    return [{**r, "fit": [f for f in fit if f["candidate_id"] == r["candidate_id"]]}
            for r in {r["candidate_id"]: r for r in rows}.values()]


def change(db: Db, case_id: int, conditions: dict[str, str], levels: dict[str, int | None], methods: dict[str, str | None]) -> dict:
    """보낸 것만 바꾼다. 부르는 쪽이 조사 건을 잠근다. levels: spec_level · verify_level, methods: 단계 → 열쇠. None 이면 추천으로 되돌림."""
    row = db.one("SELECT * FROM method_choice WHERE case_id = %s", case_id)
    kept = _picked(row, {}, _found(db, case_id)) if row else {}
    known = {(m.stage, m.key) for m in lst.GENERAL} | set(kept.items())  # 이미 고른 것을 다시 보내는 것은 된다
    if any(key is not None and (stage, key) not in known for stage, key in methods.items()):
        raise NotFound("그 단계의 목록에 없는 방법론입니다.")
    source = {"source": "human"} if conditions or row is None else {}
    if set(kept) - {"run"}:  # 진행이 아닌 것을 골라 둔 옛 줄은 고칠 때 제 단계로 옮긴다
        methods = {**kept, **methods}
        methods.setdefault("run", None)
    run = {"method_key": methods["run"]} if "run" in methods else {}
    _write(db, case_id, row, {**{k: v for k, v in conditions.items() if k in CONDITIONS}, **levels, **run, **source})
    _more(db, case_id, "condition", {k: v for k, v in conditions.items() if k not in CONDITIONS})
    _more(db, case_id, "source", ({k: "default" for k in DEFAULT} if row is None else {}) | {k: "human" for k in conditions})
    _more(db, case_id, "method", {k: v for k, v in methods.items() if k != "run"})
    return view(db, case_id)


def _more(db: Db, case_id: int, kind: str, values: dict[str, str | None]) -> None:
    for name, value in values.items():
        db.run("DELETE FROM method_more WHERE case_id = %s AND kind = %s AND name = %s", case_id, kind, name)
        if value is not None:
            db.insert("method_more", case_id=case_id, kind=kind, name=name, value=value)


def _write(db: Db, case_id: int, row: dict | None, values: dict) -> None:
    values = {**values, "updated_at": now()}
    if row is None:
        db.insert("method_choice", case_id=case_id, **{**BASIC, "source": "guess", **values})
    else:
        db.run(f"UPDATE method_choice SET {', '.join(f'{k} = %s' for k in values)} WHERE case_id = %s", *values.values(), case_id)


def clean(found: list[FoundFit], known: set[int]) -> list[dict]:
    """없는 후보와 값, 같은 조건에 두 번 적은 것은 버린다."""
    made: dict[tuple, dict] = {}
    for f in found:
        why = f.why.strip()[:500]
        if f.candidate_id in known and f.value in CONDITIONS[f.condition][1] and why:
            made.setdefault((f.candidate_id, f.condition), {"candidate_id": f.candidate_id, "condition_name": f.condition,
                                                            "condition_value": f.value, "fits": f.fits, "reason": why})
    return list(made.values())


def save_guess(db: Db, case_id: int, conditions: dict[str, str], found: list[dict]) -> None:
    """조사를 마치며 한 번. 사람이 먼저 고른 조건은 덮지 않는다."""
    if db.one("SELECT case_id FROM method_choice WHERE case_id = %s", case_id) is None:
        _write(db, case_id, None, {**{k: conditions[k] for k in CONDITIONS}, "source": "guess"})
        _more(db, case_id, "condition", {k: v for k, v in conditions.items() if k not in CONDITIONS})
        _more(db, case_id, "source", {k: "guess" for k in conditions})
    for f in found:
        if not db.scalar("SELECT COUNT(*) FROM method_found_fit WHERE candidate_id = %s AND condition_name = %s",
                         f["candidate_id"], f["condition_name"]):
            db.insert("method_found_fit", **f)
