"""비슷한 공개 프로젝트들 속에서 꺼낸 이름을 모아 "N곳 가운데 M곳"으로 센다 (M08, 요청 W127의 REA).

꾸러미는 common_tools 가 고른다(PyPI 확인, 범용 층은 뒤로). 여기서는 나머지를 고른다.
- 방법, 띄우는 법, 진행 방식, 평가지표, 개념의 이름: 두 곳 이상이 쓰고 그곳들이 목적과 맞을 때만. 규칙으로 고른 것이 된다.
- npm 꾸러미도 같은 규칙이다. 화면을 만들면 어디에나 있는 것(NPM_PLAIN)은 뺀다.
- 논문, 자료, 모델의 링크: 한 곳만 가리켜도 후보로 올린다. 이름을 몰라 검색으로는 못 찾던 것이라서다. 쓸모는 보통 후보처럼 열어서 판정한다.
- 설명서에 있으나 그 프로젝트의 자료인지 확인하지 못한 링크(inside.ASIDE): 버리지 않고, 열지 않은 후보로 올려 서가에 [미확인]으로 보인다(결정 108). 자리의 수(MOST)에 세지 않는다.
"""
from collections.abc import Callable

from ... import layers
from ...db import Db
from ...integrations.sources import github, inside, source_names, source_words
from ..m04_collect.record import item_key
from ..m03_scope import slots
from . import common_tools, project_use

MOST = {inside.WAYS: 2, inside.METHODS: 5, inside.DATA: 6, inside.LIBRARY: 3, inside.MODELS: 4, inside.INFRA: 2,
        source_names.METRICS: 4, source_words.CONCEPTS: 4}  # 자리마다 올리는 수. 시작값 [추론]
# 소스에서 꺼낸 것의 맞는 비율이 70%에 못 미친 자리(eval/inside/README.md 의 최종 값). 설명서에 적힌 것만 올린다
HELD = frozenset((inside.DATA, inside.MODELS, source_words.CONCEPTS))
# 소스까지 읽었으면 한 곳에서만 쓴 이름도 올리는 자리. 그 한 곳이 목적과 가장 맞을 때만(ENOUGH). 방법(inside.METHODS)이 후보이나
# 먼저 정한 50개를 채워 다시 잴 때까지 끔(eval/inside/README.md 의 '켜기 전의 조건' 3)
ONE_IS_ENOUGH: frozenset[int] = frozenset()
NPM_PLAIN = frozenset("""react react-dom next vue nuxt svelte vite webpack express dotenv typescript eslint prettier tailwindcss postcss autoprefixer clsx axios lodash cors
body-parser morgan debug cookie-parser serve-favicon underscore jquery bootstrap lucide-react react-router-dom react-scripts web-vitals uuid nodemon concurrently""".split())
NAMES_FROM = "비슷한 공개 프로젝트의 파일"
# 아키텍처의 사실 가운데 후보가 되는 것: API 의 약속과 DB 의 이름. 구성 요소, 이음, 표, 경로는 그 프로젝트의 것이라 후보가 아니다
ARCH = ("arch:api:", "arch:db:")
MOST[slots.ARCHITECTURE] = 3


def next_repo(db: Db, case_id: int, close: Callable[[str], int], most: int) -> tuple[int, str] | None:
    """아직 속을 보지 않은 비슷한 프로젝트 하나, 목적과 맞는 것부터."""
    done = {r["candidate_id"] for r in db.all("SELECT t.candidate_id FROM project_tools t JOIN candidate c ON c.candidate_id = t.candidate_id "
                                              "WHERE c.case_id = %s", case_id)}
    if len(done) >= most:
        return None
    left = [(-close(f"{r['cand_name']} {r['title_line'] or ''}"), r["candidate_id"], r["page_url"]) for r in db.all(
        "SELECT e.candidate_id, e.page_url, e.title_line, c.cand_name FROM research_event e JOIN candidate c ON c.candidate_id = e.candidate_id "
        "WHERE e.case_id = %s AND e.event_kind = 'collect' ORDER BY e.event_id", case_id)
        if r["candidate_id"] not in done and github.PAGE.fullmatch(r["page_url"] or "")]
    return min(left)[1:] if left else None


def ranked(seen: dict[str, dict[str, str]], near: dict[str, int]) -> list[dict]:
    """올릴 것들. seen: 속까지 본 저장소 → 꺼낸 이름과 적힌 파일, near: 목적과 맞는 정도."""
    where: dict[str, dict[str, str]] = {}
    aside: dict[str, dict[str, str]] = {}
    for url, found in seen.items():
        for key, file in found.items():
            name = key.removeprefix("npm:")
            if key.startswith(inside.ASIDE):
                aside.setdefault(key.removeprefix(inside.ASIDE), {})[url] = file
            elif key.startswith(("name:", "link:")):
                if int(key.split(":")[1]) in HELD and not inside.is_readme(file.partition("#")[0]):
                    continue
                where.setdefault(key, {})[url] = file
            elif key.startswith(ARCH):
                where.setdefault(f"name:{slots.ARCHITECTURE}:{key.split(':', 2)[2]}", {})[url] = file
            elif name != key and name not in NPM_PLAIN and not name.startswith("@types/") and "vite" not in name:
                where.setdefault(f"name:{inside.LIBRARY}:{name}", {})[url] = file
    best = max((near.get(url, 0) for url in seen), default=0) or 1
    weight = {key: sum(near.get(url, 0) for url in at) / best for key, at in where.items()}
    out, kept = [], dict.fromkeys(MOST, 0)
    deep = any(inside.DEEP in found for found in seen.values())

    def bare(key: str) -> bool:
        """소스 안까지 읽었을 때만 본다. 이름 없이 주소만 있는 것(소스에서 나온 것이 많다). 설명서가 이름을 적어 준 것이 자리를 먼저 갖는다."""
        return deep and key.startswith("link:") and all(file.partition("#")[2] in key for file in where[key].values())

    def alone(key: str) -> bool:
        """한 곳에서만 쓴 이름. 남는 자리에만 들어가고 다른 것을 밀어내지 않는다."""
        return key.startswith("name:") and len(where[key]) < common_tools.FEWEST

    for key, at in sorted(where.items(), key=lambda x: (alone(x[0]), bare(x[0]), -weight[x[0]], -len(x[1]), x[0])):
        kind, slot, what = key.split(":", 2)
        slot = int(slot)
        if kept[slot] >= MOST[slot] or kind == "name" and (len(at) < (1 if deep and slot in ONE_IS_ENOUGH else common_tools.FEWEST) or weight[key] < common_tools.ENOUGH):
            continue
        kept[slot] += 1
        first = max(at, key=lambda url: near.get(url, 0))
        used = f"비슷한 공개 프로젝트 {len(seen)}곳 가운데 {len(at)}곳이 씀"
        file, _, shown = at[first].partition("#")
        page = f"{first.rstrip('/')}/blob/HEAD/{file}"
        if kind == "link":
            name = shown or what
            out.append({"kind": "collect", "slot_id": slot, "name": name, "url": what, "line": f"{name} - {used}: {first.partition('.com/')[2]}"[:500],
                        "site": what.split("/")[2], "generality": "domain", "key": item_key(name, what)})
        else:
            pages = sorted(f"{url.rstrip('/')}/blob/HEAD/{f.partition('#')[0]}" for url, f in at.items())
            out.append({"kind": "shared", "slot_id": slot, "name": what, "url": page, "line": f"{what} - {used}", "site": github.SITE, "generality": "general",
                        "pages": [p for p in pages if p != page], "reason": used, "key": item_key(what), "page_line": NAMES_FROM, "basis": NAMES_FROM})
    for rest, at in sorted(aside.items(), key=lambda x: (-sum(near.get(url, 0) for url in x[1]), x[0])):
        if f"link:{rest}" in where:
            continue  # 다른 프로젝트에서는 자료로 확인됨
        slot, _, what = rest.partition(":")
        first = max(at, key=lambda url: near.get(url, 0))
        name = at[first].partition("#")[2] or what
        out.append({"kind": "collect", "slot_id": int(slot), "name": name, "url": what, "site": what.split("/")[2], "generality": "domain", "key": item_key(name, what), "aside": True,
                    "line": f"{name} - 비슷한 공개 프로젝트 {len(seen)}곳 가운데 {len(at)}곳의 설명서에 적힘: {first.partition('.com/')[2]}"[:500]})
    return out


def waiting(db: Db, case_id: int, close: Callable[[str], int], wanted: set[int]) -> list[dict]:
    """아직 후보로 올리지 않은 것들. 범위안에서 보기로 한 자리만."""
    seen, lines = project_use.looked(db, case_id), project_use.lines(db, case_id)
    have = {r["item_key"] for r in db.all("SELECT item_key FROM candidate WHERE case_id = %s", case_id)}
    fresh = {}
    for e in ranked(seen, {url: close(lines.get(url, "")) for url in seen}):
        e["slot_id"] = slots.home(e["slot_id"], wanted)  # 이름표의 번호는 적힌 채로 남아 자리를 나누기 전의 것이다
        if e["slot_id"] in wanted and e["key"] not in have:
            fresh.setdefault(e["key"], e)
    return list(fresh.values())


def words(db: Db, case_id: int, slot_id: int) -> list[str]:
    """그 자리의 다음 검색에 쓸 이름들. 방법과 모델 자리는 방법의 이름, 그 밖은 꾸러미의 이름. 범용과 분야 층에 있는 것은 뺀다."""
    methods = slot_id in (inside.METHODS, inside.MODELS)
    rows = db.all("SELECT c.cand_name, c.slot_id, e.page_url FROM candidate c JOIN research_event e ON e.candidate_id = c.candidate_id "
                  "WHERE c.case_id = %s AND e.event_kind = 'collect' ORDER BY c.candidate_id", case_id)
    if methods:
        return [r["cand_name"] for r in rows if r["slot_id"] == inside.METHODS and github.PAGE.fullmatch(r["page_url"] or "") is None
                and (r["page_url"] or "").startswith("https://github.com/")]
    return [r["cand_name"] for r in rows if r["page_url"] == common_tools.page(r["cand_name"]) and layers.pinned(r["cand_name"]) is None]
