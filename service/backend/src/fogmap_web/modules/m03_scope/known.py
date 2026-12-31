"""모델이 아는 것으로 만든 항목 초안과 조사 방식 (M03, 결정 063, #271).

방식은 조사 건마다 하나다: none(조사 없이) · needed(확인 필요한 것만) · all(전부). 초안은 앞의 둘에서만 만든다.
초안 항목은 후보가 아니다. 열어 본 쪽이 생기려면 조사를 거쳐야 하고, 셋업의 근거 규칙(G2)은 그대로다.
"""
from typing import Literal

from pydantic import BaseModel

from ...api.errors import Conflict, NotFound
from ...db import Db, now
from ...integrations import llm
from ...integrations.engine_recipe import Recipe
from ...redact import names_only
from ..m04_collect.record import is_shut, item_key
from . import known_names, service
from .draft import KIND, STAGE_OF
from .known_rules import KNOWN_WHY, WHY, Depends, Kind, rule_of

Mode = Literal["none", "needed", "all"]
DEFAULT: Mode = "needed"
LABEL = "모델이 아는 것, 확인 안 함"
PER_PLACE = 4

class Item(BaseModel):
    item_no: int
    name: str
    note: str
    kind: Kind
    depends_on: list[Depends]
    unsure: bool


class Reply(BaseModel):
    items: list[Item]


# --- 방식 ------------------------------------------------------------------

def choose(db: Db, case_id: int, mode: Mode | None) -> None:
    db.insert("case_research_mode", case_id=case_id, mode=mode or DEFAULT, chosen_at=now())


def mode_of(db: Db, case_id: int) -> Mode:
    return db.scalar("SELECT mode FROM case_research_mode WHERE case_id = %s", case_id) or "all"


def needs_draft(db: Db, case_id: int) -> bool:
    return db.scalar("SELECT COUNT(*) FROM case_research_mode WHERE case_id = %s AND mode <> 'all' AND drafted_at IS NULL",
                     case_id) > 0


# --- 초안 ------------------------------------------------------------------

def make(recipe: Recipe, inputs: dict[str, str], places: list[dict], irreversible: bool) -> list[dict]:
    """places: 볼 항목(service.items)에 slot_name 을 더한 것. DB 트랜잭션 밖에서 부른다."""
    if not places:
        return []
    by_no = {p["item_no"]: p for p in places}
    shown = [{k: p[k] for k in ("item_no", "slot_id", "slot_name", "site_name", "look_for")} for p in places]
    made, count, seen = [], dict.fromkeys(by_no, 0), set()
    for i in _said(recipe, inputs, shown):
        place, name, note = by_no.get(i.item_no), names_only(i.name.strip(), clear=True)[:300], names_only(i.note.strip())[:1000]
        key = (i.item_no, item_key(name))
        if place is None or not name or not note or is_shut(name) or key in seen or count[i.item_no] >= PER_PLACE:
            continue
        seen.add(key)
        count[i.item_no] += 1
        rule = rule_of(name, note, slot_id=place["slot_id"], kind=i.kind, depends_on=i.depends_on, unsure=i.unsure,
                       domain=(place["look_for"] or "").startswith(f"[{KIND['domain']}]"), irreversible=irreversible)
        made.append({"scope_item_no": i.item_no, "slot_id": place["slot_id"], "name": name, "note": note, "rule_code": rule})
    return made


def _said(recipe: Recipe, inputs: dict[str, str], places: list[dict]) -> list[Item]:
    """나눠 물을 때는 자리마다 한 번. 답을 못 받은 자리의 곳은 초안이 없는 곳이 되어 조사로 간다(queue)."""
    model = llm.provider(recipe.models)
    if not (recipe.split and model.splits("known_draft")):
        return model.ask("known_draft", recipe.prompts.known, {"inputs": inputs, "places": places}, Reply).data.items
    slots = dict.fromkeys(p["slot_id"] for p in places)
    got = llm.ask_each(model, "known_draft", recipe.prompts.known,
                       [{"inputs": inputs, "places": [p for p in places if p["slot_id"] == n]} for n in slots], Reply)
    return [i for one in got if one for i in one.data.items]


def save(db: Db, scope: dict, made: list[dict]) -> None:
    for n, item in enumerate(made, 1):
        db.insert("known_item", case_id=scope["case_id"], known_no=n, scope_id=scope["scope_id"], **item)
    db.run("UPDATE case_research_mode SET drafted_at = %s WHERE case_id = %s", now(), scope["case_id"])


def queue(db: Db, scope: dict, left: list[dict]) -> list[dict]:
    """조사 대기열에 남길 볼 곳. 사람이 더한 곳(추가 조사)은 언제나 조사한다."""
    mode = mode_of(db, scope["case_id"])
    if scope["base_scope_id"] or mode == "all":
        return left
    if mode == "none":
        return []
    drafted: dict[int, list[dict]] = {}
    for r in db.all("SELECT scope_item_no, name, rule_code FROM known_item WHERE case_id = %s AND scope_id = %s ORDER BY known_no",
                    scope["case_id"], scope["scope_id"]):
        drafted.setdefault(r["scope_item_no"], []).append(r)
    kept = []
    for place in left:
        mine = drafted.get(place["item_no"], [])
        names = [r["name"] for r in mine if r["rule_code"]]
        if names:
            kept.append({**place, "look_for": f"{place['look_for'] or ''} (확인할 것: {', '.join(names)})".strip()})
        elif not mine or not (place["site_name"] or place["link_url"]):  # 모델이 아무것도 적지 못한 곳, 검색에 맡긴 자리(draft_split)
            kept.append(place)
    return kept


# --- 보기와 [이것도 확인] ------------------------------------------------------

def view(db: Db, case_id: int) -> dict:
    """화면에 줄 모양(openapi KnownItems)."""
    row = db.one("SELECT mode, drafted_at FROM case_research_mode WHERE case_id = %s", case_id)
    return {"mode": row["mode"] if row else "all", "drafted": bool(row and row["drafted_at"]), "label": LABEL,
            "items": items(db, case_id)}


def items(db: Db, case_id: int) -> list[dict]:
    """state: opened(이름이 같은 후보의 쪽을 열어 봄) · searched(찾아봤지만 그런 쪽은 없음) · queued(차례를 기다림) · unchecked(확인 안 함)

    looked 는 searched 의 속뜻이다. 자리를 찾은 것과 그 이름을 찾은 것은 다르다.
    found(이름이 같은 것이 나왔지만 열지 않음) · limited(사이트가 막아 이름으로 못 찾음) · by_name(이름으로 찾았지만 없음) · by_place(자리만 찾음)"""
    mode = mode_of(db, case_id)
    rows = db.all("SELECT k.*, t.slot_name FROM known_item k JOIN taxonomy_slot t ON t.slot_id = k.slot_id "
                  "WHERE k.case_id = %s ORDER BY k.slot_id, k.known_no", case_id)
    if not rows:
        return []
    running = db.scalar("SELECT status FROM research_case WHERE case_id = %s", case_id) in ("researching", "extra_researching")
    # 이유 칸의 글은 worker/research_loop.py 의 _mark 가 적는다. 뒤에 " - 다른 이름으로 찾음" 이 붙기도 한다
    searched = {(r["scope_id"], (r["reason"] or "").partition(" - ")[0]) for r in db.all(
        "SELECT DISTINCT scope_id, reason FROM research_event WHERE case_id = %s AND event_kind = 'search'", case_id)}
    opened = {r["item_key"]: r for r in db.all(
        "SELECT c.item_key, c.candidate_id, e.page_url FROM candidate c JOIN source_path p ON p.candidate_id = c.candidate_id "
        "JOIN research_event e ON e.event_id = p.open_event_id WHERE c.case_id = %s ORDER BY e.event_id DESC", case_id)}
    found = {r["item_key"]: {"name": r["cand_name"], "url": r["page_url"]} for r in db.all(
        "SELECT c.item_key, c.cand_name, e.page_url FROM candidate c JOIN research_event e ON e.candidate_id = c.candidate_id "
        "WHERE c.case_id = %s AND e.event_kind IN ('collect','reopen') AND e.page_url IS NOT NULL ORDER BY e.event_id DESC", case_id)}
    named, places = known_names.looked(db, case_id), known_names.official(db, case_id)
    shown = []
    for r in rows:
        key = item_key(r["name"])
        page = opened.get(key)
        asked = r["check_scope_id"] is not None
        place = (r["check_scope_id"], r["check_item_no"]) if asked else (r["scope_id"], r["scope_item_no"])
        wanted = asked or (mode == "needed" and r["rule_code"] is not None)
        by_name = named.get((place[0], key))
        there = by_name or (place[0], f"범위안의 볼 곳 {place[1]}") in searched
        state = ("opened" if page else "unchecked" if not wanted else "queued" if running and not by_name else
                 "searched" if there else "unchecked")
        looked = None if state != "searched" else ("found" if key in found else "by_place" if not by_name else
                                                   "limited" if by_name["why"] else "by_name")
        shown.append({"known_no": r["known_no"], "slot": r["slot_name"], "name": r["name"], "note": r["note"], "state": state,
                      "needs_check": r["rule_code"] is not None, "why": WHY.get(r["rule_code"], KNOWN_WHY),
                      "page_url": page and page["page_url"], "looked": looked, "limited_why": by_name["why"] if looked == "limited" else None,
                      "similar": [] if page else _similar(key, places, found, by_name)})
    return shown


def _similar(key: str, places: list[dict], found: dict[str, dict], by_name: dict | None) -> list[dict]:
    """확인해 둔 공식 사이트부터, 이름이 같거나 비슷한 것. 같은 것인지는 사람이 본다."""
    rows = [{"name": p["name"], "url": p["url"], "official": True, "same_name": p["key"] == key}
            for p in places if p["key"] == key or known_names.near(key, p["key"])]
    rows.sort(key=lambda p: not p["same_name"])
    if key in found:
        rows.append({**found[key], "official": False, "same_name": True})
    rows += [{**f, "official": False, "same_name": False} for f in
             (*(by_name["near"] if by_name else ()), *(f for other, f in found.items() if known_names.near(key, other)))]
    first: dict[str, dict] = {}
    for r in rows:
        first.setdefault(r["url"], r)
    return list(first.values())[:known_names.NEAR_MOST]


def unchecked(db: Db, case_id: int) -> list[dict]:
    """내려받는 파일과 에이전트 결과에 함께 넣을 것. 열어 본 쪽이 없는 항목은 모두 여기에 든다."""
    return [{"slot": i["slot"], "name": i["name"]} for i in items(db, case_id) if i["state"] != "opened"]


def to_check(db: Db, case_id: int, numbers: list[int]) -> list[dict]:
    """[이것도 확인]을 누른 항목들."""
    now_at = {i["known_no"]: i for i in items(db, case_id)}
    if set(numbers) - set(now_at):
        raise NotFound()
    # 그 이름으로는 아직 찾지 못한 것(자리만 찾음, 사이트가 막음)도 맡길 수 있다
    if any(now_at[n]["state"] != "unchecked" and now_at[n]["looked"] not in ("by_place", "limited") for n in numbers):
        raise Conflict("이미 찾아본 항목이 있습니다. 화면을 새로 고쳐 주세요.")
    rows = {r["known_no"]: r for r in db.all("SELECT * FROM known_item WHERE case_id = %s", case_id)}
    return [rows[n] for n in sorted(set(numbers))]


def as_places(rows: list[dict]) -> list[dict]:
    """추가 범위안의 줄 모양(extra.places 와 같음). 이름을 그대로 찾게 한다."""
    return [{"slot_id": r["slot_id"], "flow_stage": STAGE_OF.get(r["slot_id"], "method"), "included": True,
             "site_name": r["name"], "link_url": None, "look_for": f"{r['name']}: {r['note']}"[:1000],
             "reason": "모델이 아는 것을 사용자가 확인해 달라고 함", "plain_note": None, "is_guess": True} for r in rows]


def sent(db: Db, rows: list[dict], scope: dict) -> None:
    """만든 범위안의 줄 번호를 이어 적는다. 새 줄은 보낸 차례대로 붙는다."""
    added = [i["item_no"] for i in service.items(db, scope["scope_id"]) if i["change_kind"] == "added"]
    for r, item_no in zip(rows, added, strict=True):
        db.run("UPDATE known_item SET check_scope_id = %s, check_item_no = %s WHERE case_id = %s AND known_no = %s",
               scope["scope_id"], item_no, r["case_id"], r["known_no"])
