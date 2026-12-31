"""조사 (FR-016·019·020·030·080·083). 한 번에 조사 건 하나의 한 단계만 하고 저장한다.

어디까지 했는지는 따로 적지 않고 사건 기록에서 읽는다. 그래서 언제 끊겨도 그 단계부터 이어진다.
    비슷한 공개 프로젝트의 속 보기 → 볼 곳마다 찾기 → 비교 목록 → 확인할 항목을 이름으로 찾기 → 자리마다 읽을 몫만큼 열기 → 자리마다 판정 → 기록 검사, 숫자 고정, 서가
"""
import logging
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

from ..db import Db, tx
from ..integrations import engine_recipe, engine_runner, llm
from ..integrations.engine_recipe import Recipe
from ..integrations.sources import Blocked, Fetcher, Found, content, epo, github, huggingface, openalex, page, patents, websearch
from ..modules.m01_accounts import settings
from ..modules.m02_cases import level, state
from ..modules.m03_scope import field_places, slots
from ..modules.m03_scope import service as scope_service
from ..modules.m04_collect import paper_cache
from ..modules.m06_ledger import ingest, usage
from ..modules.m06_ledger.record import REUSED
from ..modules.m07_proof import record as proof_record
from ..modules.m08_shelf import inside_use, needs, selection
from ..modules.m09_concepts import generate as concepts
from ..modules.m09_concepts import method_template
from ..modules.m11_scan import service as scan
from ..redact import GONE, names_only, whole
from . import STOP, claim, compare_list, known_first, license_list, name_check, placing, project_tools, recheck, second_opinion, similar, thrift, wording

IDLE_SECONDS = 5  # 할 일이 없을 때 쉬는 시간
# 지시문과 검색어·여는 수·읽는 양은 조사 엔진 판의 것이다(fogmap/recipe.toml, integrations/engine_recipe.py)
READ_MIN = 100  # 상한이 가까워 이보다 적게 남으면 내용을 읽지 않고 한 줄로 판정한다
PAPER_SLOTS = slots.PAPERS
# 자리 → (검색어를 만들 때 알려 줄 이름, 찾을 곳들). 여기 없는 자리는 저장소에서 찾는다
SOURCES = {**dict.fromkeys(PAPER_SLOTS, ("papers", (openalex,))),
           2: ("papers", (openalex, patents)), 4: ("datasets", (huggingface.DATASETS, github)), 6: ("models", (huggingface.MODELS, github)),
           8: ("code", (github, websearch)), 10: ("code", (github, patents, websearch)), 11: ("code", (github, websearch)),
           slots.ARCHITECTURE: ("code", (github, websearch)), slots.STANDARDS: ("code", (github, websearch)),
           **dict.fromkeys(slots.UNDER_INFRA | slots.FOR_KINDS, ("code", (github, websearch)))}
SPARING = (epo, patents, websearch)  # 간격이 길거나 한 달 몫이 있는 곳. 하나라도 찾으면 그 볼 곳에서는 더 묻지 않는다
LIBRARY_SLOT = 5  # 셋업에 깔 수 있는지까지 확인하는 자리
FEWER = 2  # 0건일 때 낱말을 줄여 다시 찾는 횟수. 볼 곳 하나를 한 곳에서 찾을 때마다
# 판과 상관없이 언제나 덧붙인다. 검색하는 곳의 규칙이지 조사 방법이 아니다
SEARCH_RULE = """
queries 와 alias_query 는 언제나 영어로만 적는다. source 가 papers 이면 핵심 낱말 셋에서 여섯, 아니면 두세 개로 적는다. 문장, 괄호, 회사나 기관 이름, tool·software·dataset 같은 말은 넣지 않는다.
purpose 에는 inputs 의 목적을 나타내는 영어 낱말을 둘에서 넷까지 적는다. queries 마다 purpose 의 낱말이 하나는 들어가야 한다."""
ENGLISH_RULE = """inputs 는 만들고 싶은 것, slot 은 찾을 자리다. 저장소와 자료를 찾을 검색어를 english 에 영어 낱말 두세 개로만 적는다.
한국어, 문장, 괄호, 회사나 기관 이름은 적지 않는다. 가장 뚜렷한 것부터 적는다."""
KIND_OF = {4: "dataset", 5: "package", 6: "model", 7: "package", 8: "package"}  # 판정 모델이 받는 후보 종류. 쓰던 AI 의 도구(fogmap/toolbox.py KIND_OF)와 같은 표

log = logging.getLogger(__name__)
fetcher = Fetcher(stop=STOP)  # 곳마다의 마지막 요청 시각을 기억하므로 하나를 계속 쓴다


# 검색어는 낱말로 쪼개져 바깥 사이트에도 가므로, 비밀값을 쪼개기 전에 뺀다(결정 132)
Asking = Annotated[str, AfterValidator(lambda q: names_only(q).replace(GONE, " "))]


class Queries(BaseModel):
    queries: list[Asking]
    alias_no: int = -1
    alias_query: Asking = ""
    purpose: list[Asking] = []


class English(BaseModel):
    english: list[Asking]


class Judged(BaseModel):
    candidate_id: int
    label: Literal["use", "irrelevant", "unknown"]
    confidence: float = Field(ge=0, le=1)
    picked: bool
    reason: str


class JudgedOne(BaseModel):
    label: Literal["use", "irrelevant", "unknown"]
    confidence: llm.Share
    reason: str


class Picked(BaseModel):
    picked: list[int]
    why: str


class Judgements(BaseModel):
    candidates: list[Judged]


def run_once() -> bool:
    """한 일이 있으면 참. 참이면 쉬지 않고 바로 다시 부른다."""
    return claim.work("researching", plan)


def inputs_of(db: Db, case_id: int) -> dict[str, str]:
    return {r["field"]: r["value"] for r in db.all("SELECT field, value FROM case_input WHERE case_id = %s", case_id)}


def use_interval(db: Db) -> None:
    """운영자가 정한 요청 간격을 단계마다 다시 읽는다."""
    interval = settings.number(db, "crawl.min_interval_ms")
    fetcher.min_interval = None if interval is None else interval / 1000


def plan(db: Db, case: dict, scope: dict) -> claim.Step:
    """이 건에서 다음에 할 단계 하나. 추가 조사도 이 함수를 쓴다(extra_loop)."""
    gather, write = _next(db, case, scope)
    return metered(case["case_id"], gather, write)


def metered(case_id: int, gather, write) -> claim.Step:
    """단계에서 쓴 토큰을 함께 적는다. 실패한 단계도 돈은 나갔으므로 따로 적고 나서 실패를 알린다."""
    def counted():
        with llm.meter() as used:
            try:
                return gather(), used
            except Exception:
                if used:
                    with tx() as own:
                        usage.add(own, case_id, used)
                raise

    def save(db: Db, got) -> None:
        write(db, got[0])
        usage.add(db, case_id, got[1])

    return counted, save


def read_share(db: Db, case_id: int, count: int, most: int) -> int:
    """후보 하나에서 읽을 토큰. 상한이 있으면 남은 것의 절반까지만 읽는 데 쓴다. 답과 뒤 단계의 몫을 남기려는 것이다."""
    limit = settings.number(db, "llm.case_token_max")
    if limit is None:
        return most
    share = int(limit - usage.of_case(db, case_id)["tokens"]) // 2 // count
    return min(most, share) if share >= READ_MIN else 0


def over_limit(db: Db, case_id: int) -> str | None:
    """토큰 상한을 넘었으면 그 까닭. 상한이 비어 있으면 언제나 None."""
    limit = settings.number(db, "llm.case_token_max")
    spent = usage.of_case(db, case_id)["tokens"]
    return f"조사 한 건의 토큰 상한 {limit:,.0f}개에 닿아 멈춤({spent:,}개 씀)" if limit is not None and spent >= limit else None


def _next(db: Db, case: dict, scope: dict) -> claim.Step:
    use_interval(db)
    inputs = inputs_of(db, case["case_id"])
    recipe = level.tuned(engine_recipe.of(db, case["engine_version_id"]), level.of_case(db, case["case_id"]))

    def save(d: Db, events) -> None:
        ingest.take(d, case, scope["scope_id"], events)

    if (why := over_limit(db, case["case_id"])) and (rest := _give_up(db, case, scope, why)):
        return lambda: rest, save
    if not why and (first := known_first.step(db, case, scope, inputs, recipe)):
        return first
    item = _next_item(db, scope)
    if item and not why and (looking := similar.step(db, case, scope, fetcher, _closeness(db, case["case_id"], inputs), " ".join(inputs.values()),
                                                     _slots(db, scope), lambda: _similar_queries(recipe, inputs))):
        return looking
    if item:
        sent, wanted = _sent(db, case["case_id"]), _slots(db, scope)
        papers = _papers(db, scope, recipe, item) if item["slot_id"] in PAPER_SLOTS else None
        seen = inside_use.words(db, case["case_id"], item["slot_id"])
        return lambda: _search(recipe, item, inputs, scope_service.aliases(scope), sent, wanted, papers, seen), save
    if not _compared(db, case):
        return lambda: compare_list.fetch_all(inputs), save
    if not why and (named := name_check.next_item(db, scope)):
        label = db.scalar("SELECT slot_name FROM taxonomy_slot WHERE slot_id = %s", named["slot_id"])
        blocked = {r["site"] for r in db.all("SELECT DISTINCT site FROM research_event WHERE scope_id = %s AND event_kind IN "
                                             "('blocked_robots','blocked_rate') AND reason NOT LIKE %s", scope["scope_id"], ingest.NAMELESS + "%")}
        names = _papers(db, scope, recipe, here_only=True)
        return lambda: name_check.look_for(fetcher, named, label, blocked, names), save
    if group := _next_unread(db, scope, inputs):
        return lambda: _open(recipe, group, inputs), save
    if group := _next_unjudged(db, scope):
        share = read_share(db, case["case_id"], len(group), recipe.read_tokens)
        return lambda: judge(recipe, group, inputs, share), save
    if not over_limit(db, case["case_id"]):
        if key := recheck.next_missed(db, case["case_id"]):
            slots, papers = _slots(db, scope), _papers(db, scope, recipe)
            return lambda: recheck.look_for(fetcher, key, slots, papers), save
        if again := recheck.sample(db, scope["scope_id"]):
            return lambda: again, save
    if more := second_opinion.step(db, case, scope, inputs, KIND_OF):
        return more
    if not over_limit(db, case["case_id"]) and (reading := project_tools.step(db, case, scope, fetcher, _closeness(db, case["case_id"], inputs), " ".join(inputs.values()))):
        return reading
    if gathering := license_list.step(db, case, scope, fetcher):
        return gathering
    return _finish(db, case, scope, inputs)


def _similar_queries(recipe: Recipe, inputs: dict) -> tuple[list[str], list[str], int]:
    """비슷한 공개 프로젝트를 찾을 검색어들, 목적의 낱말, 쓴 토큰."""
    asked = {"inputs": inputs, "aliases": [], "source": "code", "item": {"slot": similar.LABEL, "site_name": github.SITE, "look_for": "같은 일을 하는 공개 저장소"}}
    got = llm.provider(recipe.models).ask("search_queries", recipe.prompts.search + "\n" + SEARCH_RULE, asked, Queries)
    about = wording.purpose_words(got.data.purpose)
    return [q for q in got.data.queries if wording.about(q, about)], about, got.tokens


# --- 볼 곳마다 찾기 --------------------------------------------------------

NOTE = " - "  # 볼 곳 표시 뒤에 붙는 말의 시작
NOT_DONE = f"{NOTE}보지 않음: "
OTHER_NAME = f"{NOTE}다른 이름으로 찾음: "
SHORTER = f"{NOTE}0건이라 낱말을 줄여 다시 찾음"


def _mark(item: dict) -> str:
    """검색 사건의 이유 칸에 적어, 어느 볼 곳까지 찾았는지 다시 읽는다."""
    return f"범위안의 볼 곳 {item['item_no']}"


def _next_item(db: Db, scope: dict) -> dict | None:
    return next(iter(_items_left(db, scope)), None)


def _items_left(db: Db, scope: dict) -> list[dict]:
    """아직 찾지 않은 볼 곳들. 추가 조사면 앞 범위안과 달라진 곳만."""
    names = {s["slot_id"]: s["slot_name"] for s in db.all("SELECT slot_id, slot_name FROM taxonomy_slot")}
    before = {}
    if scope["base_scope_id"]:
        before = {i["item_no"]: i for i in scope_service.items(db, scope["base_scope_id"]) if i["included"]}
    done = {(r["reason"] or "").partition(NOTE)[0] for r in db.all(
        "SELECT DISTINCT reason FROM research_event WHERE scope_id = %s AND event_kind IN ('search','blocked_rate')", scope["scope_id"])}
    left = []
    for item in scope_service.items(db, scope["scope_id"]):
        old = before.get(item["item_no"])
        same = old and all(old[k] == item[k] for k in ("site_name", "link_url", "look_for"))
        item["slot_name"] = names[item["slot_id"]]
        if item["included"] and not same and _mark(item) not in done:
            left.append(item)
    return known_first.queue(db, scope, left)


def _wordings(got: Queries, inputs: dict, aliases: list[str], limit: int) -> list[tuple[str, str]]:
    """(검색어, 이유 칸에 덧붙일 말). 다른 이름의 몫을 먼저 떼어 두어 보통 검색어에 밀리지 않게 한다."""
    other = got.alias_query.strip()[:200] if 0 <= got.alias_no < len(aliases) else ""
    plain = list(dict.fromkeys(q.strip()[:200] for q in got.queries if q.strip()))[:max(2, limit - 1)]
    plain = plain or [q for q in [inputs.get("want", "")[:200]] if q]
    if other and other not in plain:
        return [*((q, "") for q in plain[:limit - 1]), (other, OTHER_NAME + aliases[got.alias_no])]
    return [(q, "") for q in plain[:limit]]


def _slots(db: Db, scope: dict) -> set[int]:
    return {r["slot_id"] for r in db.all("SELECT slot_id FROM scope_slot WHERE scope_id = %s AND included = TRUE", scope["scope_id"])}


def _sent_key(site: str, label: str, text: str) -> tuple:
    """같은 물음인가. 낱말의 차례와 대소문자는 보지 않는다. 자료 모음과 모델 모음은 사이트가 같아 자리까지 본다."""
    return site, label if site == huggingface.SITE else "", frozenset(text.lower().split())


def _sent(db: Db, case_id: int) -> set[tuple]:
    """이 조사 건에서 이미 보낸 검색어들. 몫이 없어 묻지 않은 것은 보낸 것이 아니다. 비슷한 프로젝트를 찾은 것은 앞의 몇 곳만 후보로 올렸으므로 넣지 않는다."""
    return {_sent_key(r["site"] or "", r["field_label"] or "", r["query_text"]) for r in db.all(
        "SELECT site, field_label, query_text, reason FROM research_event WHERE case_id = %s AND event_kind = 'search' AND query_text IS NOT NULL "
        "AND (field_label IS NULL OR field_label <> %s)", case_id, similar.LABEL)
        if not (r["reason"] or "").endswith(thrift.NOT_ASKED)}


def _papers(db: Db, scope: dict, recipe: Recipe, item: dict | None = None, here_only: bool = False) -> thrift.Papers:
    """이 볼 곳이 논문 목록에 새로 물을 수 있는 수와, 이 조사가 앞에서 물은 것. item 이 없으면 한 건에서 남은 수.
    here_only 이면 이 범위안에서 물은 것만 센다. 추가 조사에서 사람이 맡긴 이름이 첫 조사가 쓴 몫에 막히지 않게."""
    rows = db.all("SELECT query_text, field_label, scope_id, reason FROM research_event WHERE case_id = %s AND event_kind = 'search' "
                  "AND site = %s AND query_text IS NOT NULL ORDER BY event_id", scope["case_id"], openalex.SITE)
    asked = [(r["query_text"], r["field_label"] or "") for r in rows]

    def paid(reasons: list[str]) -> int:
        return sum(thrift.KEPT not in r and not r.endswith((REUSED, thrift.NOT_ASKED)) for r in reasons)

    if item is None:
        told = db.scalar("SELECT COUNT(*) FROM research_event WHERE case_id = %s AND reason = %s", scope["case_id"], thrift.NO_NAMES)
        used = paid([r["reason"] or "" for r in rows if not here_only or r["scope_id"] == scope["scope_id"]])
        return thrift.Papers(asked, left=max(0, thrift.CASE_MOST - used), get=paper_cache.get, put=paper_cache.put, told=bool(told))
    here = [r["reason"] or "" for r in rows if r["scope_id"] == scope["scope_id"] and r["field_label"] == item["slot_name"]]
    others = sum(i["slot_id"] == item["slot_id"] and i["item_no"] != item["item_no"] for i in _items_left(db, scope))
    shown = {r["page_url"] for r in db.all("SELECT page_url FROM research_event WHERE case_id = %s AND event_kind = 'collect' AND site = %s", scope["case_id"], openalex.SITE)}
    return thrift.Papers(asked, shown, thrift.share(paid(here), others, max(2, recipe.queries_papers)),
                         paper_cache.get, paper_cache.put, bool(here) and not any(OTHER_NAME in r for r in here))


def _search(recipe: Recipe, item: dict, inputs: dict, aliases: list[str], sent: set[tuple] = frozenset(), wanted: set[int] = frozenset(),
            papers_asked: thrift.Papers | None = None, seen: list[str] = ()) -> list[dict]:
    label, papers = item["slot_name"], item["slot_id"] in PAPER_SLOTS
    kind, sources = SOURCES.get(item["slot_id"], ("code", (github,)))
    if patents in sources and epo.ready():  # 열쇠가 있으면 모든 분야의 특허를 먼저 찾는다(Q55)
        sources = tuple(x for s in sources for x in ((epo, s) if s is patents else (s,)))
    asked = {"inputs": inputs, "aliases": aliases, "source": kind,
             "item": {"slot": slots.told(item["slot_id"], item["slot_name"]), "site_name": item["site_name"], "look_for": item["look_for"]}}
    model = llm.provider(recipe.models)
    got = model.ask("search_queries", recipe.prompts.search + "\n" + SEARCH_RULE, asked, Queries)
    tokens, purpose = got.tokens, wording.purpose_words(got.data.purpose)
    got.data.queries = [q for q in got.data.queries if wording.about(q, purpose)] or [" ".join(purpose[:wording.MOST])]
    queries = _wordings(got.data, inputs, aliases, recipe.queries_papers if papers else recipe.queries_code) or [(label, "")]
    generality = "domain" if (item["look_for"] or "").startswith("[분야 고유]") else "general"
    events: list[dict] = []

    def collect(found, here: bool = False) -> None:
        events.extend({"kind": "collect", "slot_id": item["slot_id"] if here else placing.slot_for(item["slot_id"], f, wanted), "name": f.name, "url": f.url, "line": f.line,
                       "site": f.site, "generality": generality} for f in found)

    # 논문 목록은 긴 말도 찾아 주므로 줄이지 않는다. 우리말로 물으면 상관없는 논문이 나온다(12-22 딸기 무게, 공공정책)
    long = [([q], note) for q, note in queries if not wording.HANGUL.search(q)] if papers else []
    rest = [s for s in sources if s is not openalex]
    plans = [(words, note) for q, note in queries if (words := wording.short(q, purpose))]
    if not (long or plans):  # 한국어로만 답함
        again = model.ask("search_queries", ENGLISH_RULE, {"inputs": inputs, "slot": slots.told(item["slot_id"], label)}, English)
        tokens += again.tokens
        plans = [(words, "") for words in [wording.short(" ".join(again.data.english), purpose) or purpose[:wording.MOST]] if words]
    if papers and not long:
        long = [([" ".join(words)], note) for words, note in plans]
    if not (long or plans):
        events.append({"kind": "blocked", "label": label, "blocked_kind": "blocked_rate", "site": sources[0].SITE,
                       "reason": f"{_mark(item)}{NOT_DONE}영어 검색어를 만들지 못함"})
    terms = item["slot_id"] == placing.LICENSE
    fewer, empty, answered = dict.fromkeys(sources, FEWER), set(sources), set()
    done: set[tuple] = set()
    shared: list[tuple[str, str]] = []
    ask_papers = papers_asked or thrift.Papers()
    if ask_papers.left == 1:
        long = thrift.best_first(long, OTHER_NAME, ask_papers.other_first)
    if more := similar.query(seen, purpose, item["item_no"]):  # 비슷한 프로젝트에서 꺼낸 이름. 몫이 모자라면 밀리지 않게 논문은 둘째에
        if papers:
            long.insert(1, ([" ".join(more[0])], more[1]))
        else:
            plans.append(more)
    asks = [*((w, n, openalex) for w, n in long), *((w, n, s) for w, n in plans for s in rest if not (terms and s is websearch))]
    if terms:  # 이 자리의 일반 웹은 목적과 라이선스를 함께 말하는 검색어만. 광고 글이 읽을 몫을 쓴다(12-23)
        asks += [(words, note, websearch) for q, note in queries if (words := placing.terms_query(q, purpose))]
    for words, note, source in asks:
        if source in SPARING and source not in empty or source is patents and epo in answered - empty:  # 모든 분야에서 이미 찾음
            continue
        while words and (key := (source, frozenset(w.lower() for w in words))) not in done:
            done.add(key)
            if source is openalex and (kept := ask_papers.reuse(words[0], label, recipe.found_per_search)):
                same = kept.query == words[0]
                events.append({"kind": "search", "label": label, "query": kept.query, "site": source.SITE, "tokens": tokens,
                               "reason": _mark(item) + (note if same else "") + NOTE + kept.note})
                tokens = 0
                answered.add(source)
                collect(kept.found)
                break
            if _sent_key(source.SITE, label, " ".join(words)) in sent:  # 앞 자리에서 물었다. 찾은 것은 이미 후보에 있다
                shared.append((" ".join(words), source.SITE))
                break
            events.append({"kind": "search", "label": label, "query": " ".join(words), "site": source.SITE, "reason": _mark(item) + note,
                           "tokens": tokens})
            tokens = 0
            try:
                found = ask_papers.ask(fetcher, words[0], label, recipe.found_per_search) if source is openalex else \
                    source.search(fetcher, " ".join(words), recipe.found_per_search)
            except Blocked as b:
                events.append(_blocked(b, label))
                break
            answered.add(source)
            if terms and source is websearch:
                found = [f for f in found if placing.about_terms(f, purpose)]
            if found:
                collect(found)
                empty.discard(source)
            # 이미 찾은 것이 있는 곳에서는 줄이지 않는다. 줄일수록 엉뚱한 것이 섞인다
            if source is openalex or terms and source is websearch or source not in empty or not fewer[source]:
                break
            fewer[source] -= 1
            words, note = wording.shrink(words), SHORTER
    # 0건을 '없다'로 읽지 않게. 답을 받았는데 0건일 때만, 한 조사에 한 번만
    seen = [s for s in (epo, patents) if s in answered]
    if seen and all(s in empty for s in seen) and not any(key[0] == s.SITE for key in sent for s in seen):
        events.append({"kind": "blocked", "label": label, "blocked_kind": "blocked_rate", "site": seen[0].SITE, "reason": seen[0].ONLY_HERE})
    if shared and not events:  # 모두 앞에서 물은 것. 이 볼 곳을 마쳤다는 표시만 남긴다
        events.append({"kind": "search", "label": label, "query": shared[0][0], "site": shared[0][1], "reason": _mark(item) + REUSED, "tokens": tokens})
    if item["link_url"]:
        try:
            title, found = page.links(fetcher, item["link_url"], " ".join([*(w for words, _ in long + plans for w in words), inputs.get("want", "")]),
                                      recipe.found_per_search)
            events.append({"kind": "visit", "label": label, "url": item["link_url"], "line": title,
                           "site": item["link_url"].split("/")[2][:300]})
            if item["link_url"] in field_places.pickable():  # 자료 보관소 같은 곳은 그곳 자체도 후보다
                collect([Found(item["site_name"] or title[:300], item["link_url"], title, item["link_url"].split("/")[2])], here=True)
            collect(found)
        except Blocked as b:
            events.append(_blocked(b, label))
    return events


def _blocked(b: Blocked, label: str | None = None, candidate_id: int | None = None) -> dict:
    return {"kind": "blocked", "label": label, "blocked_kind": b.kind, "site": b.site, "reason": b.reason,
            "candidate_id": candidate_id}


# --- 자리마다 읽을 몫만큼 열기 -----------------------------------------------

OFF_TOPIC = "읽지 않음 - 이름과 한 줄에 목적의 낱말이 하나도 없음"


def _closeness(db: Db, case_id: int, inputs: dict):
    """이름과 한 줄이 이 조사의 목적과 겹치는 정도를 재는 함수. 아직 가릴 낱말이 없으면 늘 1."""
    asked = [(r["query_text"], OTHER_NAME in r["reason"]) for r in db.all(
        "SELECT DISTINCT query_text, reason FROM research_event WHERE case_id = %s AND event_kind = 'search' AND query_text IS NOT NULL "
        "AND (reason LIKE %s OR reason LIKE %s)", case_id, "범위안의 볼 곳 %", similar.MARK + "%")
        if not r["reason"].endswith((SHORTER, REUSED)) and similar.SEEN not in r["reason"]]
    words = wording.core(list({q: (q, other) for q, other in sorted(asked, key=lambda a: a[1])}.values()))
    return (lambda text: wording.closeness(text, words, inputs.get("want", ""))) if words else lambda text: 1


def _next_unread(db: Db, scope: dict, inputs: dict) -> dict | None:
    """아직 열지도 버리지도 않은 후보가 있는 자리 하나와 그 자리에서 이미 연 수."""
    rows = _reading(db, scope)
    left = [r for r in rows if not r["opened"] and not r["closed"]]
    if not left:
        return None
    asked = wording.asked_words([r["query_text"] for r in db.all(
        "SELECT query_text FROM research_event WHERE scope_id = %s AND event_kind = 'search' AND query_text IS NOT NULL", scope["scope_id"])])
    if again := [r for r in left if r["reopened"]]:  # 다시 열기로 한 것은 몫과 상관없이 연다
        return {"slot_id": again[0]["slot_id"], "left": again[:1], "opened": 0, "asked": asked}
    names = name_check.keys(db, scope)
    if check := [r for r in left if r["item_key"] in names]:  # 확인하려던 바로 그 이름
        return {"slot_id": check[0]["slot_id"], "left": check[:1], "opened": 0, "asked": asked}
    close = _closeness(db, scope["case_id"], inputs)
    slot = _slot_first(left, close)
    here = [r for r in left if r["slot_id"] == slot]
    off = [r for r in here if r["page_url"] not in field_places.pickable() and not close(f"{r['cand_name']} {r['title_line'] or ''}")]
    return {"slot_id": slot, "left": here, "off": off,
            "opened": sum(bool(r["opened"]) for r in rows if r["slot_id"] == slot), "asked": asked}


def _slot_first(left: list[dict], close) -> int:
    """먼저 읽을 자리. 보통은 자리 차례이고, GitHub 의 남은 횟수가 남은 저장소보다 적으면 목적에 가장 맞는 저장소가 있는 자리부터 쓴다."""
    repos = [r for r in left if github.PAGE.fullmatch(r["page_url"] or "")]
    if any((n := fetcher.left(place)) is not None and n < len(repos) for place in (f"{github.API}/repos", github.RAW)):
        return max(repos, key=lambda r: close(f"{r['cand_name']} {r['title_line'] or ''}"))["slot_id"]
    return left[0]["slot_id"]


def _unread(db: Db, scope: dict) -> list[dict]:
    return [r for r in _reading(db, scope) if not r["opened"] and not r["closed"]]


def _reading(db: Db, scope: dict) -> list[dict]:
    return db.all(
        "SELECT c.candidate_id, c.slot_id, c.cand_name, c.item_key, "
        "(SELECT e.page_url FROM research_event e WHERE e.candidate_id = c.candidate_id AND e.event_kind IN ('collect','reopen') "
        " AND e.page_url IS NOT NULL ORDER BY e.event_id LIMIT 1) AS page_url, "
        "(SELECT e.title_line FROM research_event e WHERE e.candidate_id = c.candidate_id AND e.event_kind IN ('collect','reopen') "
        " AND e.page_url IS NOT NULL ORDER BY e.event_id LIMIT 1) AS title_line, "
        "(SELECT COUNT(*) FROM source_path p WHERE p.candidate_id = c.candidate_id) AS opened, "
        "(SELECT COUNT(*) FROM research_event e WHERE e.candidate_id = c.candidate_id "
        " AND e.event_kind IN ('discard','blocked_robots','blocked_rate') AND e.event_id > COALESCE((SELECT MAX(r.event_id) "
        " FROM research_event r WHERE r.candidate_id = c.candidate_id AND r.event_kind = 'reopen'), 0)) AS closed, "
        "(SELECT COUNT(*) FROM research_event e WHERE e.candidate_id = c.candidate_id AND e.event_kind = 'reopen') AS reopened "
        "FROM candidate c WHERE c.first_scope_id = %s ORDER BY c.slot_id, c.candidate_id", scope["scope_id"])


def _open(recipe: Recipe, group: dict, inputs: dict) -> list[dict]:
    """판정 모델이 매긴 차례로 하나를 연다. 몫을 다 썼으면 나머지를 읽지 않음으로 적는다."""
    if group.get("off"):  # 읽을 몫을 상관없는 것이 쓰지 않게 먼저 거른다
        return [{"kind": "skip", "candidate_id": c["candidate_id"], "reason": OFF_TOPIC} for c in group["off"]]
    if group["opened"] >= recipe.open_per_slot:
        return [{"kind": "skip", "candidate_id": c["candidate_id"],
                 "reason": f"읽지 않음 - 이 자리에서 읽을 몫 {recipe.open_per_slot}개를 먼저 온 후보가 다 씀"} for c in group["left"]]
    first = _order(group, inputs)[0]
    events = read_one(first["candidate_id"], first["page_url"], first.get("title_line"))
    if group["slot_id"] == LIBRARY_SLOT and events[0]["kind"] == "open" and (url := _package_page(first["page_url"])):
        # 판정은 마지막에 연 곳을 읽으므로 꾸러미 쪽을 앞에 적는다
        events.insert(0, {**events[0], "url": url, "line": f"{first['cand_name']} - PyPI 에서 설치할 수 있음", "site": "pypi.org"})
    return events


def _package_page(url: str) -> str | None:
    """그 저장소가 PyPI 에도 있으면 꾸러미 주소. 이 주소를 연 후보만 셋업에 깔 수 있다(m10_setups/compose)."""
    try:
        return scan.pypi_page(url)
    except scan.NotRun as e:
        log.warning("PyPI 에 있는지 확인하지 못함: %s", e)
        return None


def read_one(candidate_id: int, url: str | None, known: str | None = None) -> list[dict]:
    """후보 하나의 화면을 연다. known: 찾을 때 받아 둔 이름과 한 줄."""
    if not url or not whole(url):  # 비밀값을 지운 주소를 열면 다른 쪽이 나와, 그 쪽으로 판정하게 된다
        return [{"kind": "skip", "candidate_id": candidate_id, "reason": "읽지 않음 - 열 주소를 모름"}]
    try:
        line = (openalex.read(fetcher, url) or github.read(fetcher, url, known) or huggingface.read(fetcher, url)
                or patents.read(fetcher, url) or epo.read(fetcher, url) or page.read(fetcher, url))
    except Blocked as b:
        return [_blocked(b, candidate_id=candidate_id)]
    return [{"kind": "open", "candidate_id": candidate_id, "url": url, "line": line, "site": url.split("/")[2][:300]}]


def _order(group: dict, inputs: dict) -> list[dict]:
    """읽을 차례. 판정 모델이 아직 없거나 닿지 않으면 확인해 둔 볼 곳부터, 그다음은 제목이 목적과 많이 겹치는 것부터 읽는다.
    비슷한 서비스 자리는 이름만 겹친 것이 많아, 하는 일까지 겹치는 것을 먼저 읽는다."""
    from ..integrations import judge_client
    from ..modules.m05_judging.purpose import lines as purpose_lines

    wanted = wording.tasks(inputs.get("want", "")) if group["slot_id"] == placing.SERVICE else set()

    def same_work(c: dict) -> int:
        return -len(wanted & wording.tasks(f"{c['cand_name']} {c.get('title_line') or ''}"))

    def near(c: dict) -> tuple[int, int]:
        strong, mild = wording.overlap(f"{c['cand_name']} {c.get('title_line') or ''}", group["asked"], inputs.get("want", ""))
        return -strong, -mild

    left = sorted(group["left"], key=lambda c: (c["page_url"] not in field_places.pickable(), same_work(c), *near(c)))[:200]
    if len(left) < 2:
        return left
    kind = KIND_OF.get(group["slot_id"], "method")
    try:
        order = judge_client.rank(purpose_lines(inputs), [{"name": c["cand_name"], "kind": kind} for c in left])
    except (judge_client.JudgeDown, RuntimeError) as e:
        log.info("판정 모델 없이 목적과 많이 겹치는 것부터 읽음(%s)", type(e).__name__)
        return left
    return sorted((left[o["index"]] for o in order), key=same_work)


# --- 자리마다 판정 ----------------------------------------------------------

def _next_unjudged(db: Db, scope: dict) -> list[dict]:
    rows = _unjudged(db, scope)
    return [r for r in rows if r["slot_id"] == rows[0]["slot_id"]]


def _unjudged(db: Db, scope: dict) -> list[dict]:
    return db.all(
        "SELECT c.candidate_id, c.slot_id, t.slot_name, c.cand_name AS name, "
        "(SELECT e.title_line FROM source_path p JOIN research_event e ON e.event_id = p.open_event_id "
        " WHERE p.candidate_id = c.candidate_id ORDER BY e.event_id DESC LIMIT 1) AS line, "
        "(SELECT e.page_url FROM source_path p JOIN research_event e ON e.event_id = p.open_event_id "
        " WHERE p.candidate_id = c.candidate_id ORDER BY e.event_id DESC LIMIT 1) AS page_url "
        "FROM candidate c JOIN taxonomy_slot t ON t.slot_id = c.slot_id WHERE c.first_scope_id = %s "
        "AND EXISTS (SELECT 1 FROM source_path p WHERE p.candidate_id = c.candidate_id) "
        "AND NOT EXISTS (SELECT 1 FROM research_event e WHERE e.candidate_id = c.candidate_id "
        " AND e.event_kind IN ('select','not_select')) ORDER BY c.slot_id, c.candidate_id", scope["scope_id"])


def judge(recipe: Recipe, group: list[dict], inputs: dict, share: int) -> list[dict]:
    """후보마다 실제 내용을 share 토큰까지 읽고 판정한다. 읽은 글은 이 함수를 벗어나지 않는다."""
    texts = {c["candidate_id"]: content.read(fetcher, c["page_url"], share) for c in group}
    shown = [{**{k: c[k] for k in ("candidate_id", "name", "line")}, "text": texts[c["candidate_id"]][1]} for c in group]
    model, asked = llm.provider(recipe.models), {"inputs": inputs, "slot": slots.told(group[0]["slot_id"], group[0]["slot_name"])}
    if recipe.split and model.splits("judge_candidates"):
        found, tokens = _judge_each(model, recipe, asked, shown)
    else:
        got = model.ask("judge_candidates", recipe.prompts.judge, {**asked, "candidates": shown}, Judgements)
        found, tokens = got.data.candidates, got.tokens
    said = {j.candidate_id: j for j in found}
    events = []
    for n, c in enumerate(group):
        j, (what, text) = said.get(c["candidate_id"]), texts[c["candidate_id"]]
        # 답에서 빠진 후보는 모름으로 두어 사람에게 물을 수 있게 한다
        label, confidence = (j.label, j.confidence) if j else ("unknown", 0.0)
        picked = bool(j and j.picked and label == "use")
        reason = content.own_words(j.reason, text) if j and j.reason.strip() else "이유를 받지 못함"
        events.append({"kind": "judge", "candidate_id": c["candidate_id"], "label": label, "confidence": confidence,
                       "picked": picked, "reason": reason, "read": what, "tokens": 0 if n else tokens})
    return events


NOT_COMPARED = "서로 견준 답을 받지 못해 확신이 가장 높은 것으로 고름"


def _judge_each(model: llm.LlmProvider, recipe: Recipe, asked: dict, shown: list[dict]) -> tuple[list[Judged], int]:
    """후보마다 따로 읽히고, 쓸모 있다고 본 것끼리만 짧게 견주게 한다. 본문 여럿을 한 번에 보내면 작은 모델은 앞의 것을 잊는다."""
    got = llm.ask_each(model, "judge_candidates", recipe.split.judge_one, [{**asked, "candidate": c} for c in shown], JudgedOne)
    made = [Judged(candidate_id=c["candidate_id"], picked=False, **one.data.model_dump()) for c, one in zip(shown, got) if one]
    tokens, useful = sum(one.tokens for one in got if one), [j for j in made if j.label == "use"]
    if not useful:
        return made, tokens
    names = {c["candidate_id"]: c["name"] for c in shown}
    try:
        answer = model.ask("judge_candidates", recipe.split.judge_pick, {**asked, "useful": [
            {"candidate_id": j.candidate_id, "name": names[j.candidate_id], "reason": j.reason} for j in useful]}, Picked)
        tokens, chosen = tokens + answer.tokens, set(answer.data.picked)
    except llm.WrongShape:
        best = max(useful, key=lambda j: j.confidence)
        best.reason, chosen = f"{best.reason} ({NOT_COMPARED})", {best.candidate_id}
    for j in useful:
        j.picked = j.candidate_id in chosen
    return made, tokens


# --- 마치기 ----------------------------------------------------------------

def _compared(db: Db, case: dict) -> bool:
    return db.scalar("SELECT COUNT(*) FROM research_event WHERE case_id = %s AND event_kind = 'compare'", case["case_id"]) > 0


def _give_up(db: Db, case: dict, scope: dict, why: str) -> list[dict]:
    """상한을 넘으면 언어 모델 없이 마무리한다: 남은 것마다 보지 않은 까닭을 적고, 그때까지 모은 것으로 서가를 만든다."""
    events = [{"kind": "blocked", "label": i["slot_name"], "blocked_kind": "blocked_rate", "reason": f"{_mark(i)}{NOT_DONE}{why}",
               "site": i["site_name"] or i["slot_name"]} for i in _items_left(db, scope)]
    if not _compared(db, case):
        events.append({"kind": "compare", "alias": compare_list.ALIAS, "names": [], "reason": f"비교 목록 없음 - {why}"})
    for c in _unread(db, scope):
        events.append({"kind": "skip", "candidate_id": c["candidate_id"], "reason": f"읽지 않음 - {why}"})
    for c in _unjudged(db, scope):
        events.append({"kind": "leave", "candidate_id": c["candidate_id"], "reason": f"판정하지 않음 - {why}"})
    return events


def _or_none(what: str, make):
    """덧붙는 것 때문에 조사 결과를 붙잡아 두지 않는다."""
    try:
        return make()
    except llm.LlmError as e:
        log.warning("%s 없이 서가를 만듦: %s", what, type(e).__name__)
        return None


def _finish(db: Db, case: dict, scope: dict, inputs: dict) -> claim.Step:
    """엔진의 검사를 통과한 기록만 서가가 된다. 숫자는 여기서 한 번 고정하고, 서가에 나온 개념의 카드도 함께 만든다."""
    found = None if over_limit(db, case["case_id"]) else concepts.material(db, case["case_id"])
    methods = method_template.material(db, case["case_id"])
    chosen = needs.material(db, case["case_id"])
    version = db.scalar("SELECT version_label FROM engine_version WHERE engine_version_id = %s", case["engine_version_id"])
    events, proof = ingest.export(db, case["case_id"]), proof_record.count(db, case["case_id"], scope["scope_id"])

    def gather() -> tuple[list[dict], dict | None, list[dict]]:
        if events and (wrong := engine_runner.check(version, events)):
            raise engine_runner.EngineFailed(f"기록 검사 문제 {len(wrong)}건: {wrong[:3]}")
        if events and (left := engine_runner.missing(version, events)):  # 쓰던 AI 안의 조사와 같은 규칙(결정 069)
            raise engine_runner.EngineFailed(f"끝내기 전에 남은 일 {len(left)}건: {left[:3]}")
        theirs = engine_runner.estimate(version, proof.route_a, proof.route_b, proof.common_found)
        if (theirs["status"], theirs["missing"], theirs["low"], theirs["high"]) != (
                proof.estimate.status, proof.estimate.value, proof.estimate.low, proof.estimate.high):
            raise engine_runner.EngineFailed("엔진의 추정과 다름")
        if found is None:
            return [], None, []
        cards = _or_none("개념 카드", lambda: concepts.make(inputs, found)) or []
        # 추가 조사에서는 방법론을 다시 추천하지 않는다
        method = None if scope["base_scope_id"] else _or_none("방법론 틀", lambda: method_template.make(inputs, methods))
        return cards, method, _or_none("준비 차례", lambda: needs.make(inputs, chosen)) or []

    def write(d: Db, got) -> None:
        concepts.save(d, case["case_id"], got[0])
        method_template.save(d, case["case_id"], got[1])
        needs.save(d, case["case_id"], got[2])
        bundle_id = proof_record.bundle(d, case["case_id"], scope["scope_id"], case["engine_version_id"], proof)
        if scope["base_scope_id"]:  # 추가분을 합친 새 판. 옛 선택은 두고 새 초안에 미리 담는다(FR-053)
            selection.carry_over(d, case["case_id"], bundle_id)
        state.move(d, case["case_id"], "shelf")

    return gather, write
