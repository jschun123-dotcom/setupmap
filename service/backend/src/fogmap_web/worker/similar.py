"""조사의 첫 단계: 비슷한 공개 프로젝트를 먼저 찾고, 그 속에서 실제로 쓴 것을 꺼낸다 (요청 W127의 REA, 결정 032의 선 안에서).

검색어로 도구를 찾으면 이름이 떠올라야 한다. 비슷한 프로젝트의 파일을 열면 이름을 몰라도 나온다.
    찾기(GitHub, 논문에 이어진 저장소) → 한 곳씩 속 보기 → 꺼낸 것을 후보로 → 그 이름을 다음 검색에
어디까지 했는지는 사건 기록과 project_tools 에서 읽는다. 언어 모델은 첫 검색어를 만들 때 한 번만 부른다.
"""
import re
import time
from collections.abc import Callable

from ..db import Db, now
from ..integrations.sources import Blocked, Fetcher, Found, github, huggingface, inside
from ..modules.m06_ledger import ingest
from ..modules.m08_shelf import common_tools, inside_use, project_use
from . import claim, placing, project_tools, wording

MARK = "비슷한 공개 프로젝트 찾기"  # 이유 칸의 시작. 이것이 있으면 이미 찾은 것
LABEL = "비슷한 공개 프로젝트"
LOOK = 8  # 속까지 볼 곳. 한 곳에 요청이 네댓 번(소스 안까지 읽으면 두 번에서 여덟 번)이라 이만큼만. 시작값 [추론]
CASE_SECONDS = 120  # 조사 하나에서 속을 보는 데 쓰는 시간의 위. 넘으면 남은 곳은 읽지 못한 것으로 둔다
EACH = 15  # 검색 한 번에서 받는 수. 별이 아니라 목적에 맞는 것으로 고르려고 넉넉히 받는다
QUERIES = 3
SEEN = " - 비슷한 프로젝트에서 본 이름으로 찾음: "
_spent: dict[int, float] = {}  # 조사 → 지금까지 속을 보는 데 쓴 초. 이 프로세스 안에서만 센다
_facts: dict[int, dict[str, dict[str, str]]] = {}  # 조사 → 저장소 주소 → 그 조사의 검색에서 함께 받은 사실. 그 사이 프로세스가 바뀌면 '확인 못 함'이 된다
FACTS_MOST = 100  # 들고 있는 조사의 수. 중단한 조사의 것은 지울 때가 오지 않아 오래된 것부터 버린다
_LIST = re.compile(r"\bawesome\b|\bcurated\b|\bcheat ?sheet\b", re.I)


def step(db: Db, case: dict, scope: dict, fetcher: Fetcher, close: Callable[[str], int], purpose: str, wanted: set[int],
         ask: Callable[[], tuple[list[str], list[str], int]]) -> claim.Step | None:
    """할 일이 없으면 None. ask: 언어 모델에게 (검색어들, 목적의 낱말, 토큰)을 받는다."""
    case_id, home = case["case_id"], next((n for n in (placing.SERVICE, placing.LIBRARY) if n in wanted), None)
    if scope["base_scope_id"] or home is None or db.scalar(
            "SELECT COUNT(*) FROM research_event WHERE case_id = %s AND reason LIKE %s", case_id, "범위안의 볼 곳 %"):
        return None  # 추가 조사이거나, 저장소를 둘 자리를 안 보기로 했거나, 이미 다음 단계로 넘어감

    def save(d: Db, events: list[dict]) -> None:
        ingest.take(d, case, scope["scope_id"], events)

    if not db.scalar("SELECT COUNT(*) FROM research_event WHERE case_id = %s AND reason LIKE %s", case_id, MARK + "%"):
        return lambda: find(fetcher, home, purpose, *ask(), case_id=case_id), save
    if found := inside_use.next_repo(db, case_id, close, LOOK):
        candidate_id, url = found
        if before := project_use.read_before(db, url, inside.marks()[0]):
            return lambda: before, lambda d, got: project_use.save(d, candidate_id, _with_facts(case_id, url, got[0]), got[1])
        return lambda: _look(fetcher, case_id, url), lambda d, tools: project_use.save(d, candidate_id, _with_facts(case_id, url, tools))
    _spent.pop(case_id, None)
    _facts.pop(case_id, None)
    # 꺼낸 것이 어디서 왔는지 순서도에 검색이 아니라 이 줄로 보이게, 올리기 앞에 한 번 적는다
    if (seen := project_use.looked(db, case_id)) and not db.scalar(
            "SELECT COUNT(*) FROM research_event WHERE case_id = %s AND event_kind = 'open' AND field_label = %s", case_id, LABEL):
        visit = {"kind": "visit", "label": LABEL, "url": next(iter(seen)), "line": f"{LABEL} {len(seen)}곳의 {'소스, ' if any(inside.DEEP in t for t in seen.values()) else ''}의존성 파일, 설명서, 띄우는 파일", "site": github.SITE}
        new = inside_use.waiting(db, case_id, close, wanted)
        return lambda: [visit, *new], save
    return project_tools.propose(db, case, scope, close, purpose)


def _keep_facts(case_id: int, found: list[Found]) -> None:
    while len(_facts) >= FACTS_MOST:
        del _facts[next(iter(_facts))]
    today = now().date().isoformat()
    _facts[case_id] = {f.url.lower(): {f"{project_use.FACT}{said}": today for said in f.facts} for f in found if f.facts}


def _with_facts(case_id: int, url: str, tools: dict[str, str] | None) -> dict[str, str] | None:
    """속에서 꺼낸 것에 이 조사의 검색에서 받은 사실을 더한다. 앞 조사의 기록을 다시 쓸 때도 그때의 사실은 뺀다. 읽지 못한 곳은 그대로 None."""
    if tools is None:
        return None
    return {**{k: v for k, v in tools.items() if not k.startswith(project_use.FACT)}, **_facts.get(case_id, {}).get(url.lower(), {})}


def _look(fetcher: Fetcher, case_id: int, url: str) -> dict[str, str] | None:
    """한 곳의 속을 본다. 조사 하나의 시간을 다 썼으면 묻지 않고 None."""
    left = CASE_SECONDS - _spent.get(case_id, 0.0)
    if left <= 0:
        return None
    began = time.monotonic()
    try:
        return inside.look(fetcher, url, seconds=left)
    finally:
        _spent[case_id] = _spent.get(case_id, 0.0) + time.monotonic() - began


def find(fetcher: Fetcher, home: int, purpose: str, queries: list[str], about: list[str], tokens: int, case_id: int | None = None) -> list[dict]:
    """목적에 맞는 저장소 LOOK 곳까지. 별의 수는 보지 않는다.
    case_id: 함께 받은 사실을 둘 조사. 조사 없이 고르기만 하는 도구(scripts/similar_table.py, eval/inside/choose.py)는 비우고, 그러면 사실을 남기지 않는다."""
    plans = list(dict.fromkeys(tuple(w) for q in queries if (w := wording.short(q, about))))[:QUERIES] or [tuple(about[:wording.MOST])]
    events: list[dict] = []
    if not plans[0]:
        return [{"kind": "blocked", "label": LABEL, "blocked_kind": "blocked_rate", "site": github.SITE, "reason": f"{MARK} - 영어 검색어를 만들지 못함"}]
    found: dict[str, tuple[Found, dict, int]] = {}  # 주소 → (저장소, 그것을 찾은 검색 사건, 그 검색에서의 차례)

    def look_for(words: list[str], source, site: str, note: str = "") -> int:
        nonlocal tokens
        asked = {"kind": "search", "label": LABEL, "query": " ".join(words), "site": site, "reason": MARK + note, "tokens": tokens}
        events.append(asked)
        tokens = 0
        try:
            got = source(fetcher, " ".join(words), EACH)
        except Blocked as b:
            events.append({"kind": "blocked", "label": LABEL, "blocked_kind": b.kind, "site": b.site, "reason": b.reason})
            return -1
        for n, f in enumerate(got):
            found.setdefault(f.url.lower(), (f, asked, n))
        return len(got)

    for words in plans:
        if look_for(list(words), github.search, github.SITE) == 0 and (fewer := wording.shrink(list(words))):
            look_for(fewer, github.search, github.SITE, " - 0건이라 낱말을 줄여 다시 찾음")
    look_for(list(plans[0]), huggingface.paper_repos, huggingface.SITE, " - 논문에 이어진 저장소")
    core = wording.core([(" ".join(w), False) for w in plans]) | set(about)
    fit = {f.url: wording.closeness(f"{f.name} {f.line}", core, purpose) for f, *_ in found.values()}
    enough = min(2, len(core))  # 낱말 하나만 겹친 것은 이름만 비슷한 것이 많다
    # 같은 만큼 맞으면 검색마다 앞의 것부터 번갈아. 첫 검색어의 결과만 다 차지하지 않게 한다
    ranked = sorted((x for x in found.values() if fit[x[0].url] >= enough and not _LIST.search(f"{x[0].name} {x[0].line}")), key=lambda x: (-fit[x[0].url], x[2]))
    # 한 사람이 올린 비슷한 저장소 둘은 서로 베낀 것이 많아 하나만. 둘로 세면 'M곳이 씀'이 부푼다
    owners = {x[0].url.lower().split("/")[3]: x for x in reversed(ranked)}
    near = [x for x in ranked if owners[x[0].url.lower().split("/")[3]] is x][:LOOK]
    if case_id is not None:
        _keep_facts(case_id, [f for f, *_ in near])
    # 후보를 자기를 찾은 검색 바로 뒤에 적는다. 근거 화면이 그 차례로 검색어를 보인다
    return [x for e in events for x in (e, *({"kind": "collect", "slot_id": home, "name": f.name, "url": f.url, "line": f.line, "site": f.site, "generality": "domain"}
                                             for f, asked, _ in near if asked is e))]


def query(names: list[str], about: list[str], turn: int) -> tuple[list[str], str] | None:
    """꺼낸 이름 하나로 만든 다음 검색어와 이유 칸에 덧붙일 말. turn: 몇 번째 볼 곳인가. 볼 곳마다 다른 이름을 쓴다."""
    if not names or not about:
        return None
    name = names[turn % len(names)]
    return [about[0], name], SEEN + name
