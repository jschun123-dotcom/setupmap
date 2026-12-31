"""여섯 칸 범위안 초안 (M03, FR-014·015·086). 언어 모델에 묻고, 빠진 자리와 잘못된 링크를 바로잡는다. DB 에 쓰지 않는다.

작은 모델에는 자리마다 나눠 묻는다(draft_split.py). 어느 길이든 모델이 낸 주소는 있는지 확인하고 넣는다(links.py).
"""
import time
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from ... import settings
from ...integrations import llm
from ...integrations.engine_recipe import Recipe
from ...integrations.sources import Fetcher, asked
from . import field_places as listed
from . import links
from . import slots as slot_list

Stage = Literal["goal", "data", "method", "build", "verify", "release"]
# 찾는 자리마다 흐름 여섯 칸 가운데 어디에 놓이나. 자리의 목록은 DB 에 있고(slots.py), 옛 묶음의 자리까지 모두 적는다
STAGE_OF: dict[int, Stage] = {1: "method", 2: "method", 3: "method", 4: "data", 5: "build", 6: "build", 7: "build",
                              8: "release", 9: "goal", 10: "verify", 11: "release", 12: "goal",
                              13: "build", 14: "method", 15: "method",
                              16: "release", 17: "release", 18: "release", 19: "release",
                              20: "release", 21: "release", 22: "release", 23: "release"}
STAGES: tuple[Stage, ...] = ("goal", "data", "method", "build", "verify", "release")  # 흐름 차례
KIND = {"general": "범용", "domain": "분야 고유", "mine": "앞 조사"}  # mine: 이 사람의 앞 조사에서 온 곳(places.py)

class Item(BaseModel):
    slot_id: int
    flow_stage: Stage
    generality: Literal["general", "domain"]
    included: bool
    site_name: str
    link_url: str
    look_for: str
    reason: str
    plain_note: str
    is_guess: bool


class Reply(BaseModel):
    aliases: list[str]
    stop_rule: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    confidence_reason: str
    items: list[Item] = Field(min_length=1)


@dataclass
class Draft:
    aliases: list[str]
    stop_rule: str
    confidence: float
    confidence_reason: str
    items: list[dict] = field(default_factory=list)
    checked: links.Checked = field(default_factory=links.Checked)
    filled: list[int] = field(default_factory=list)  # 모델이 정하지 못해 확인해 둔 곳으로 메운 자리(나눠 물을 때만)
    searched: list[int] = field(default_factory=list)  # 확인해 둔 곳에 맞는 것이 없어 검색에 맡긴 자리(번호로 고를 때만)


def clean_link(url: str | None) -> str | None:
    """사람이 눌러 열 주소라 http(s) 만 받는다. 아니면 이름만 아는 곳이 된다."""
    url = (url or "").strip()
    try:
        parts = urlsplit(url)
        ok = parts.scheme in ("http", "https") and bool(parts.hostname) and not parts.username and len(url) <= 2000
    except ValueError:
        ok = False
    return url if ok else None


def make(recipe: Recipe, inputs: dict[str, str], answers: list[dict], slots: list[dict], known_places: list[dict] = (),
         field_places: list[dict] = (), examples: list[dict] = (), fetcher: Fetcher | None = None) -> Draft:
    """inputs: 칸 → 값, answers: 되묻기와 답, slots: slot_id · slot_name, known_places: places.confirmed,
    field_places: field_places.matching, examples: m02_cases/example.facts
    fetcher: 주소를 확인할 때 쓸 것. 비우면 사람이 시킨 일을 여는 것을 쓰고, 연습용 답이면 확인하지 않는다."""
    start, model = time.monotonic(), llm.provider(recipe.models)
    if fetcher is None and not model.practice:
        fetcher = asked.ready()
    if recipe.split and model.splits("scope_draft"):
        from . import draft_split
        return draft_split.make(model, recipe, inputs, answers, slots, known_places, field_places, examples, fetcher)
    given = {"inputs": inputs, "answers": answers, "known_places": list(known_places),
             "field_places": [{k: v for k, v in p.items() if k != "fits"} for p in field_places], "examples": list(examples),
             "slots": [{**s, "slot_name": slot_list.told(s["slot_id"], s["slot_name"]), "flow_stage": STAGE_OF.get(s["slot_id"], "method")} for s in slots]}
    got = model.ask("scope_draft", recipe.prompts.scope, given, Reply).data
    known, checked = {s["slot_id"]: s["slot_name"] for s in slots}, {p["link_url"] for p in field_places}
    mine, own = {place_key(p["site"]) for p in known_places}, {place_key(p["link_url"]) for p in field_places}
    items = [_row(i, checked, mine - own) for i in got.items if i.slot_id in known]
    seen, trusted = links.Checked(), {links.same(p["link_url"]) for p in (*field_places, *listed.general(set(known)))}
    until = max(start + settings.load().llm_scope_seconds, time.monotonic()) + links.EXTRA_SECONDS
    for row in items if fetcher else ():
        links.check(row, trusted, fetcher, until, seen)
    return Draft(names(got.aliases), got.stop_rule.strip()[:1000], got.confidence, got.confidence_reason.strip()[:1000],
                 items + untouched(slots, items), seen)


def names(aliases: list[str]) -> list[str]:
    return [a.strip()[:100] for a in aliases if a.strip()][:8]


def untouched(slots: list[dict], items: list[dict]) -> list[dict]:
    """답에 빠진 자리도 숨기지 않고 "안 봄"으로 보인다. 사람이 고치기에서 켤 수 있다."""
    seen = {i["slot_id"] for i in items}
    return [skipped(s, "초안이 다루지 않은 자리") for s in slots if s["slot_id"] not in seen]


def skipped(slot: dict, why: str) -> dict:
    return {"slot_id": slot["slot_id"], "flow_stage": STAGE_OF.get(slot["slot_id"], "method"), "included": False,
            "site_name": slot["slot_name"], "link_url": None, "look_for": None, "reason": why, "plain_note": None, "is_guess": True}


def place_key(site: str) -> str:
    """사이트 이름이나 주소를 견줄 이름. 'https://a.org/' 와 'a.org' 는 같은 곳이다."""
    return links.same(site.strip())


def _row(i: Item, checked: set[str], mine: set[str]) -> dict:
    """mine: 앞 조사에서 온 곳. 모델이 분야 고유라고 적어도 앞 조사로 보인다."""
    link = clean_link(i.link_url)
    kind = "mine" if {place_key(link or ""), place_key(i.site_name)} & mine else i.generality
    return {"slot_id": i.slot_id, "flow_stage": i.flow_stage, "included": i.included,
            "site_name": i.site_name.strip()[:300] or None, "link_url": link,
            "look_for": f"[{KIND[kind]}] {i.look_for.strip()}"[:1000],
            "reason": i.reason.strip()[:1000] or "이유 없음", "plain_note": i.plain_note.strip()[:1000] or None,
            "is_guess": link is None or (i.is_guess and link not in checked)}
