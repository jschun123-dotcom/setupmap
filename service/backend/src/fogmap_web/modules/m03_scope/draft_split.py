"""범위안 초안을 자리마다 나눠 묻기 (M03, 결정 069의 6·7). 공개 모델은 자리를 모두 한 번에 물으면 반도 채우지 못한다(2026-12-22 잰 것).

자리마다 확인해 둔 볼 곳(엔진의 목록, 그 분야의 목록, 앞 조사에서 고른 곳)을 먼저 깔고, 모델은 그 가운데 고르고 모자란 것만 더한다.
시간이 다 되거나 답을 못 받은 자리는 확인해 둔 곳을 그대로 넣고 그렇게 적는다. 그래서 확인해 둔 곳이 적은 자리부터 묻는다.
지시문에 scope_pick 이 있으면 새 주소를 내게 하지 않고 깔아 둔 것에서 번호로만 고르게 한다. 작은 모델이 스스로 낸 곳은 열려도 자리와
맞지 않았다(결정 072). 맞는 곳이 없다고 하면(0번) 그 자리는 주소 없이 두고, 조사가 자료원에서 검색해 찾는다.
멈추는 때와 확신은 없어도 되는 것이라 맨 뒤에 묻는다. 먼저 물었더니 그것이 시간을 다 써 자리를 하나도 묻지 못하고 실패했다(12-22).
"""
import re
import time

from pydantic import BaseModel

from ... import settings
from ...integrations import llm
from ...integrations.engine_recipe import Recipe
from ...integrations.sources import Fetcher
from . import field_places as listed
from . import links
from . import slots as slot_list
from .draft import KIND, STAGE_OF, Draft, clean_link, names, skipped, untouched

NO_ANSWER = "모델에게 답을 받지 못해 확인해 둔 볼 곳을 그대로 넣음"
NO_CHOICE = "모델이 고르지 않아 확인해 둔 볼 곳을 그대로 넣음"
PLAN_SECONDS = 15  # 자리를 묻는 시간이 지났어도 이만큼까지는 멈추는 때와 확신을 묻는다
NONE_NO, NONE_NAME = 0, "맞는 곳 없음"
SEARCH_NOTE = "확인해 둔 볼 곳에 맞는 것이 없어, 조사할 때 논문·저장소 같은 자료원에서 검색으로 찾는 자리"
SEARCH_LOOK = "검색으로 찾기: "
FILL = 2  # 모델 대신 메울 때 넣는 수
STOP_RULE = "자리마다 새 후보가 연달아 나오지 않으면 멈춤"
HOST = re.compile(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", re.I)
VAGUE = re.compile(r"^(?:관련|각종|다양한|여러|기타|일반)\s|(?:사이트|커뮤니티|포럼|블로그|자료|논문|문서|검색)(?:들|\s*등)?$")


class Plan(BaseModel):
    aliases: list[str]
    stop_rule: str
    confidence: llm.Share
    confidence_reason: str


class Pick(BaseModel):
    no: int
    look_for: str
    reason: str


class More(BaseModel):
    site_name: str
    link_url: str
    look_for: str
    reason: str
    plain_note: str


class PickReply(BaseModel):
    needed: bool
    why: str
    picks: list[Pick]


class SlotReply(PickReply):
    more: list[More]


def make(model: llm.LlmProvider, recipe: Recipe, inputs: dict[str, str], answers: list[dict], slots: list[dict], known_places: list[dict],
         field_places: list[dict], examples: list[dict], fetcher: Fetcher | None) -> Draft:
    """draft.make 가 부른다. 인자도 그쪽과 같다."""
    until = time.monotonic() + settings.load().llm_scope_seconds
    ready = _ready({s["slot_id"] for s in slots}, known_places, field_places)
    trusted = {links.same(p["link_url"]) for places in ready.values() for p in places if p["link_url"]}
    order = sorted(slots, key=lambda s: len(ready[s["slot_id"]]))
    said = {"inputs": inputs, "answers": answers, "examples": list(examples)}
    choose = recipe.split.scope_pick
    pieces = [{**said, "slot": slot_list.told(s["slot_id"], s["slot_name"]), **(_choices if choose else _laid_out)(ready[s["slot_id"]])} for s in order]
    rows: dict[int, list[dict]] = {}
    seen = links.Checked()

    def take(n: int, got: llm.Answer) -> None:
        slot = order[n]
        made = (_picked if choose else _rows)(slot, got.data, ready[slot["slot_id"]], recipe.split.per_slot)
        for row in made if fetcher else ():
            links.check(row, trusted, fetcher, until + links.EXTRA_SECONDS, seen)
        rows[slot["slot_id"]] = [r for r in made if r["link_url"] or not r["included"] or not VAGUE.search(r["site_name"] or "")]

    try:
        got = llm.ask_each(model, "scope_draft", choose or recipe.split.scope_slot, pieces, PickReply if choose else SlotReply,
                           until=until, then=take, tolerate=1)
    except llm.WrongShape:
        got = [None] * len(order)
    answered = {s["slot_id"] for s, one in zip(order, got) if one}
    plan = _plan(model, recipe, inputs, slots) if time.monotonic() < until + PLAN_SECONDS else None
    if plan is None and not answered:  # 모델에게서 하나도 받지 못했으면 확인해 둔 곳만으로 범위안인 척하지 않는다
        raise llm.WrongShape()
    plan = plan or Plan(aliases=[], stop_rule=STOP_RULE, confidence=0, confidence_reason="확신을 받지 못함")
    items, filled = [], []
    for slot in slots:
        n = slot["slot_id"]
        if not rows.get(n):
            rows[n] = [_row(slot, p, p["look_for"], NO_CHOICE if n in answered else NO_ANSWER) for p in ready[n][:FILL]]
            filled.append(n)
        items += rows[n]
    draft = Draft(names(plan.aliases), plan.stop_rule.strip()[:1000] or STOP_RULE, plan.confidence,
                  plan.confidence_reason.strip()[:1000], items + untouched(slots, items), seen, filled,
                  [i["slot_id"] for i in items if i["included"] and not i["site_name"]])
    if filled:  # 모델이 정하지 못한 자리가 있으면 사람 확인을 건너뛰지 않게 한다(skip.py)
        draft.confidence, draft.confidence_reason = 0.0, f"모델이 정하지 못한 자리 {len(filled)}곳"
    return draft


def _plan(model: llm.LlmProvider, recipe: Recipe, inputs: dict, slots: list[dict]) -> Plan | None:
    try:
        return model.ask("scope_draft", recipe.split.scope_plan, {"inputs": inputs, "slots": [slot_list.told(s["slot_id"], s["slot_name"]) for s in slots]}, Plan).data
    except llm.LlmError:  # 자리를 이미 받았으면 이것 때문에 버리지 않는다
        return None


def _ready(slot_ids: set[int], known_places: list[dict], field_places: list[dict]) -> dict[int, list[dict]]:
    """자리마다 깔아 둘 볼 곳. 분야의 곳, 이 사람의 앞 조사에서 온 곳, 어디에나 쓰는 곳 차례. 앞에 나온 주소는 되풀이하지 않는다."""
    mine = [{"slot_id": p["slot_id"], "site_name": p["site"], "link_url": f"https://{p['site']}/" if HOST.fullmatch(p["site"]) else None,
             "look_for": "앞 조사에서 고른 것이 나온 곳"} for p in known_places]
    found: dict[int, list[dict]] = {n: [] for n in slot_ids}
    for kind, places in (("domain", field_places), ("mine", mine), ("general", listed.general(slot_ids))):
        for p in places:
            there = found.get(p["slot_id"])
            if there is not None and all(_key(p) != _key(x) for x in there):
                there.append({**p, "kind": kind})
    return found


def _key(place: dict) -> str:
    return links.same(place["link_url"]) if place["link_url"] else place["site_name"].strip().lower()


def _laid_out(places: list[dict]) -> dict:
    return {"ready": [{"no": n, "name": p["site_name"], "look_for": p["look_for"]} for n, p in enumerate(places, 1)]}


def _choices(places: list[dict]) -> dict:
    """번호로 고를 목록. 맞는 곳 없음도 고를 것의 하나로 넣어, 빈 답(고르지 않음)과 가린다."""
    return {"places": [{"no": NONE_NO, "name": NONE_NAME, "look_for": "목록에 없어 검색으로 찾음", "fits": "아래 곳이 모두 맞지 않을 때"},
                       *({"no": n, "name": p["site_name"], "look_for": p["look_for"], "fits": p.get("fits", "")}
                         for n, p in enumerate(places, 1))]}


def _picked(slot: dict, said: PickReply, ready: list[dict], limit: int) -> list[dict]:
    """목록에 있는 번호만 받는다. 0번은 다른 곳을 하나도 고르지 않았을 때만 뜻이 있다. 없는 번호뿐이면 고르지 않은 것이다."""
    made = {p.no: _row(slot, ready[p.no - 1], p.look_for, p.reason) for p in reversed(said.picks) if 1 <= p.no <= len(ready)}
    if made:
        return [made[n] for n in dict.fromkeys(p.no for p in said.picks) if n in made][:limit]
    if not said.needed:
        return [skipped(slot, said.why.strip()[:1000] or "이 목적에는 볼 필요가 없다고 봄")]
    none = next((p for p in said.picks if p.no == NONE_NO), None)
    if none is None:
        return []
    # 이름을 비워 둔다. 이름만 있고 주소가 없으면 증명이 '이름만 아는 곳'으로 센다(m07_proof/estimate.name_only_places)
    place = {"site_name": None, "link_url": None, "look_for": SEARCH_NOTE, "kind": "general"}
    row = _row(slot, place, SEARCH_LOOK + (none.look_for.strip() or slot["slot_name"]), none.reason.strip() or said.why)
    return [{**row, "is_guess": False}]  # 짐작한 곳이 아니라 일부러 주소 없이 둔 자리


def _rows(slot: dict, said: SlotReply, ready: list[dict], limit: int) -> list[dict]:
    if not said.needed and not said.picks and not said.more:
        return [skipped(slot, said.why.strip()[:1000] or "이 목적에는 볼 필요가 없다고 봄")]
    by_no, by_key, made = dict(enumerate(ready, 1)), {_key(p): p for p in ready}, {}
    for pick in said.picks:
        if place := by_no.get(pick.no):
            made.setdefault(_key(place), _row(slot, place, pick.look_for, pick.reason))
    for m in said.more:
        place = {"site_name": m.site_name.strip()[:300], "link_url": clean_link(m.link_url), "look_for": m.plain_note, "kind": "domain"}
        if place["site_name"]:
            place = by_key.get(_key(place), place)  # 이미 깔아 둔 곳을 다시 적은 것
            made.setdefault(_key(place), _row(slot, place, m.look_for, m.reason))
    return list(made.values())[:limit]


def _row(slot: dict, place: dict, look_for: str, reason: str) -> dict:
    n = slot["slot_id"]
    return {"slot_id": n, "flow_stage": STAGE_OF.get(n, "method"), "included": True, "site_name": place["site_name"],
            "link_url": place["link_url"], "look_for": f"[{KIND[place['kind']]}] {look_for.strip() or place['look_for']}"[:1000],
            "reason": reason.strip()[:1000] or "이유 없음", "plain_note": place["look_for"].strip()[:1000] or None,
            "is_guess": place["link_url"] is None}
