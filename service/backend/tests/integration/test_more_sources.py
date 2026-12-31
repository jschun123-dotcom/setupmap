"""특허와 일반 웹 검색, 근거 배지 (결정 074의 6, docs/research/찾는곳_특허와_일반웹_2026-12-23.md)."""
import json
from collections import Counter
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from research_kit import one, run, start

from fogmap_web.integrations import engine_recipe
from fogmap_web.integrations.llm import fake
from fogmap_web.integrations.sources import Blocked, content, depfiles, patents, websearch
from fogmap_web.worker import research_loop

RECIPE = engine_recipe.of_label("sd@repo")


def asked(web, host, key):
    return [parse_qs(urlsplit(u).query)[key][0] for u in web.urls() if urlsplit(u).netloc == host]


# --- 자료원 -------------------------------------------------------------------

def test_patents(web):
    f = web.fetcher()
    [p] = patents.search(f, "plant watering", 5)  # 번호가 이상한 것은 버림
    assert (p.name, p.url, p.line, p.site) == ("PLANT WATERING SYSTEMS", "https://europepmc.org/article/PAT/WO2011066229",
                                               "PLANT WATERING SYSTEMS - 특허 WO2011066229 2011", "europepmc.org")
    assert asked(web, "www.ebi.ac.uk", "query") == ['SRC:PAT AND ("plant" AND "watering")']
    assert patents.read(f, p.url) == p.line
    assert content.read(f, p.url, 500) == ("특허 요약", "A container which waters a plant when its soil turns dry.")
    assert patents.read(f, "https://europepmc.org/article/MED/123") is None and patents.search(f, "특허 OR", 5) == []
    with pytest.raises(Blocked) as e:
        patents.read(f, "https://europepmc.org/article/PAT/US9999999")
    assert e.value.gone


def test_web_search_keeps_one_page_per_site_and_no_extract(web):
    found = websearch.search(web.fetcher(), "pot care", 5)
    assert [(x.name, x.url, x.line, x.site) for x in found] == [
        ("Pot care guide", "https://pots.example.org/guide", "Pot care guide", "pots.example.org"),
        ("Water day", "http://water.example.org/", "Water day", "water.example.org")]
    assert len(websearch.search(web.fetcher(), "pot care", 1)) == 1


@pytest.mark.parametrize("source, start_of", [(patents, "https://www.ebi.ac.uk/europepmc"), (websearch, "https://api.mwmbl.org/")])
def test_strange_answers_are_blocked(web, monkeypatch, source, start_of):
    for answer in ("<html>", "[]", '{"results": 1, "resultList": {}}'):
        f = web.fetcher()
        f._client = httpx.Client(transport=httpx.MockTransport(
            lambda r, a=answer: httpx.Response(404 if r.url.path == "/robots.txt" else 200, text=a)))
        with pytest.raises(Blocked):
            source.search(f, "plant", 5)


@pytest.mark.parametrize("setting, gap", [(0.1, 1.0), (3.0, 3.0)])
def test_web_search_is_never_asked_more_than_once_a_second(web, setting, gap):
    f = web.fetcher(setting)
    for q in "abc":
        websearch.search(f, q, 5)
    times = [t for u, t in web.asked if "/api/v2/search/" in u]
    assert len(times) == 3 and all(b - a >= gap for a, b in zip(times, times[1:]))


# --- 어느 자리에서 쓰나 ----------------------------------------------------------

@pytest.fixture
def search(web, monkeypatch):
    def go(slot, queries, purpose=("plant", "watering")):
        monkeypatch.setattr(research_loop, "fetcher", web.fetcher())
        monkeypatch.setitem(fake.REPLIES, "search_queries", lambda data: {"english": list(purpose)} if "slot" in data else {
            "queries": list(queries), "alias_no": -1, "alias_query": "", "purpose": list(purpose)})
        item = {"item_no": 7, "slot_id": slot, "slot_name": "자리", "site_name": "곳", "look_for": "[범용] x", "link_url": None}
        return research_loop._search(RECIPE, item, {"want": "화분에 물 줄 날 알리기"}, [])
    return go


@pytest.mark.parametrize("slot, sites", [
    (1, {"openalex.org"}), (2, {"openalex.org", "europepmc.org"}), (5, {"github.com"}), (7, {"github.com"}),
    (8, {"github.com", "api.mwmbl.org"}), (10, {"github.com", "europepmc.org", "api.mwmbl.org"}), (11, {"github.com"})])  # 라이선스 자리의 일반 웹은 test_quota.py
def test_which_slots_use_which_places(search, slot, sites):
    events = search(slot, ["plant watering schedule"])
    assert {e["site"] for e in events if e["kind"] == "search"} == sites
    assert not [e for e in events if e["kind"] == "blocked"]


def test_method_slot_asks_papers_in_full_and_patents_in_short(search, web):
    long = "automatic plant watering schedule from soil moisture sensors"
    search(2, [long])
    assert asked(web, "api.openalex.org", "search") == [long]
    [q] = asked(web, "www.ebi.ac.uk", "query")
    assert q.count('"') == 6 and '"plant"' in q and '"watering"' in q


def test_korean_queries_are_asked_again_in_english_for_papers_too(search, web):
    events = search(2, ["화분 물 주기"])
    assert asked(web, "www.ebi.ac.uk", "query") == ['SRC:PAT AND ("plant" AND "watering")']
    assert [e["query"] for e in events if e["kind"] == "search"] == ["plant watering", "plant watering"]
    assert asked(web, "api.openalex.org", "search") == ["plant watering"]


def test_sparing_places_are_asked_once_when_they_answer(search, web):
    search(10, ["plant watering schedule", "plant watering reminder"])
    assert len(asked(web, "api.github.com", "q")) == 2
    assert len(asked(web, "www.ebi.ac.uk", "query")) == len(asked(web, "api.mwmbl.org", "q")) == 1


def test_sparing_places_shorten_when_nothing_is_found(search, web):
    web.patents = web.results = []
    search(10, ["plant watering schedule"])
    assert asked(web, "api.mwmbl.org", "q") == ["plant watering schedule", "plant watering", "watering"]
    assert len(asked(web, "www.ebi.ac.uk", "query")) == 3


@pytest.mark.parametrize("slot, told", [(2, 1), (10, 1), (5, 0)])
def test_no_patents_found_is_told_as_the_range_that_was_seen(search, web, slot, told):
    web.patents = []
    events = [e for e in search(slot, ["plant watering schedule"]) if e["kind"] == "blocked"]
    assert [(e["site"], e["reason"]) for e in events] == [(patents.SITE, patents.ONLY_HERE)] * told
    assert "2012년까지" in patents.ONLY_HERE and "없다는 뜻이 아님" in patents.ONLY_HERE


def test_a_place_that_did_not_answer_is_not_told_as_zero(search, monkeypatch):
    def closed(*_):
        raise Blocked("blocked_rate", "답이 없음", "www.ebi.ac.uk")
    monkeypatch.setattr(patents, "search", closed)
    assert patents.ONLY_HERE not in [e.get("reason") for e in search(2, ["plant watering schedule"])]


def test_the_range_is_told_once_per_case_and_not_when_something_was_found(search, web):
    assert not [e for e in search(2, ["plant watering schedule"]) if e["kind"] == "blocked"]
    web.patents = []
    item = {"item_no": 8, "slot_id": 10, "slot_name": "자리", "site_name": "곳", "look_for": "[범용] x", "link_url": None}
    before = {research_loop._sent_key(patents.SITE, "자리", "plant pot")}
    assert not [e for e in research_loop._search(RECIPE, item, {"want": "화분"}, [], before) if e["kind"] == "blocked"]


# --- 근거 배지 -------------------------------------------------------------------

@pytest.mark.parametrize("name, text, tools", [
    ("requirements.txt", "Scikit_Learn>=1\nnumpy # a/b\n-r more.txt\ngit+https://x.org/a\npandas @ https://x.org/p.whl\n./local\nlibs/mine\n",
     {"pypi:scikit-learn", "pypi:numpy"}),
    ("pyproject.toml", '[project]\ndependencies=["numpy>=1; python_version<\'4\'","torch","mine"]\n[tool.uv.sources]\nmine={git="https://x.org/m"}\ntorch={index="t"}',
     {"pypi:numpy", "pypi:torch"}),
    ("pyproject.toml", '[tool.poetry.dependencies]\npython="^3.12"\nnumpy="^1"\nmine={path="../m"}\nold={version="1"}', {"pypi:numpy", "pypi:old"}),
    ("package.json", '{"dependencies":{"three":"^1","a":"npm:b@1","c":"file:../c","d":"user/repo"},"devDependencies":{"vite":"1"}}', {"npm:three"}),
    ("package.json", "{}", set())])
def test_tools_in_a_list(name, text, tools):
    assert depfiles.tools_in(name, text) == tools


@pytest.mark.parametrize("name, text, own", [
    ("pyproject.toml", '[project]\nname="Scikit_Image"', {"self:pypi:scikit-image"}), ("pyproject.toml", '[tool.poetry]\nname="torch"', {"self:pypi:torch"}),
    ("package.json", '{"name":"@demo/kit"}', {"self:npm:@demo/kit"}), ("package.json", '{"name":["x"]}', set()), ("package.json", "{깨짐", set()),
    ("pyproject.toml", "[project]\nname='a b/<c>'", set()), ("requirements.txt", "name", set())])
def test_the_name_a_repository_gives_itself(name, text, own):
    assert depfiles.own(name, text) == own


def test_its_own_name_is_kept_apart_from_what_it_uses(web):
    web.files = {"pyproject.toml": '[project]\nname="kit"\ndependencies=["numpy"]'}
    assert depfiles.declared(web.fetcher(), "https://github.com/demo/x") == {"pypi:numpy": "pyproject.toml", "self:pypi:kit": "pyproject.toml"}
    web.files = {"pyproject.toml": '[project]\nname="kit"'}
    assert depfiles.declared(web.fetcher(), "https://github.com/demo/x") is None  # 이름만 있는 곳은 도구 목록을 읽어 낸 곳이 아니다


def test_unreadable_lists_are_not_counted_as_not_using(web):
    f, url = web.fetcher(), "https://github.com/demo/x"
    assert depfiles.declared(f, url) is None  # 목록이 없음
    web.files = {"requirements.txt": "numpy", "package.json": "{깨짐"}
    assert depfiles.declared(f, url) is None
    web.files = {"requirements.txt": "numpy"}
    assert depfiles.declared(f, url) == {"pypi:numpy": "requirements.txt"}
    assert not [u for u in web.urls() if "api.github.com" in u]  # 한 시간 60번 몫을 쓰지 않는다
    web.pages["https://raw.githubusercontent.com/demo/x/HEAD/package.json"] = httpx.Response(500)
    assert depfiles.declared(f, url) is None


NAME = "leaf-kit"


@pytest.fixture
def shelf(me, web, db):
    """끝난 조사에 연 저장소들을 넣고, 도구 목록 읽기를 끝까지 돌린 뒤의 서가. lists: 저장소 이름 → requirements.txt 또는 None."""
    def go(lists, package=f"https://pypi.org/project/{NAME}/", own=True, items=(3, 9)):
        n = start(me, *items)
        run(research_loop)
        with db.tx() as t:
            t.run("DELETE FROM project_tools")
            scope, slot = t.scalar("SELECT first_scope_id FROM candidate WHERE case_id = %s", n), 5
            made = {}
            for name in [NAME, *lists]:
                made[name] = t.next_id("candidate")
                t.insert("candidate", candidate_id=made[name], case_id=n, slot_id=slot, first_scope_id=scope, cand_name=name, origin="search",
                         generality="general", item_key=name, created_at=db.now())
                urls = [f"https://github.com/demo/{name}"] if name != NAME or own else []
                for url in urls + ([package] if name == NAME and package else []):
                    e = t.next_id("research_event")
                    t.insert("research_event", event_id=e, case_id=n, scope_id=scope, event_kind="open", candidate_id=made[name],
                             page_url=url, site="x", title_line="x", occurred_at=db.now())
                    t.insert("source_path", candidate_id=made[name], open_event_id=e)
        for name, text in {NAME: "leaf-kit\nnumpy", **lists}.items():
            web.pages[f"https://raw.githubusercontent.com/demo/{name}/HEAD/requirements.txt"] = httpx.Response(200, text=text) if text else httpx.Response(404)
        from fogmap_web.worker import project_tools
        for _ in range(30):
            with db.read() as r:
                case, plan = r.one("SELECT * FROM research_case WHERE case_id = %s", n), r.one("SELECT * FROM scope_plan WHERE scope_id = %s", scope)
                step = project_tools.step(r, case, plan, research_loop.fetcher, lambda text: 1)
            if step is None:
                break
            got = step[0]()
            with db.tx() as t:
                step[1](t, got)
        else:
            raise AssertionError("끝나지 않음")
        items = {i["name"]: i for i in me.get(f"/cases/{n}/shelf").json()["items"]}
        return items, n
    return go


def test_badge_counts_other_opened_projects(shelf):
    items, _ = shelf({"a": "Leaf_Kit>=1\nnumpy", "b": "numpy", "c": "leaf.kit", "d": None})
    assert items[NAME]["project_use"] == {"seen": 3, "used": 2}  # 자기 저장소와 목록이 없는 d 는 세지 않는다
    assert items["a"]["project_use"] is None  # 꾸러미를 확인하지 못한 후보


def test_no_badge_under_three_projects(shelf):
    items, _ = shelf({"a": "leaf-kit", "b": "leaf-kit", "d": None})
    assert items[NAME]["project_use"] is None  # 자기 저장소까지 넣어야 셋


def test_same_name_in_another_registry_is_not_the_same_package(shelf):
    items, _ = shelf({"a": "leaf-kit", "b": "leaf-kit", "c": "numpy"}, package=f"https://www.npmjs.com/package/{NAME}")
    assert items[NAME]["project_use"] == {"seen": 3, "used": 0}


def test_nothing_is_read_when_there_is_no_use_for_it(shelf, web, db):
    """라이브러리를 보지 않는 조사이고 배지를 낼 후보도 없으면."""
    _, n = shelf({"a": "x", "b": "x", "c": "x"}, package=None, items=(3,))
    assert one(db, "SELECT COUNT(*) FROM project_tools t JOIN candidate c ON c.candidate_id = t.candidate_id WHERE c.case_id = %s", n) == 0


def test_only_names_are_kept(shelf, db):
    _, n = shelf({"a": "leaf-kit # 비밀 메모", "b": "numpy", "c": "numpy"})
    with db.read() as r:
        kept = [x["tools"] for x in r.all("SELECT tools FROM project_tools WHERE tools IS NOT NULL")]
    assert json.dumps({"pypi:leaf-kit": "requirements.txt"}) in kept and "비밀" not in "".join(kept)


def test_whole_research_reads_the_lists_before_the_shelf(me, web, db, monkeypatch):
    """진짜 조사 흐름에서도 마치기 전에 읽는다."""
    from fogmap_web.modules.m08_shelf import project_use
    monkeypatch.setattr(project_use, "FEWEST", 1)
    web.pypi = {"plant-calendar": {"Source": "https://github.com/demo/plant-calendar"}}
    web.files = {"requirements.txt": "numpy"}
    n = start(me)
    run(research_loop)
    opened = one(db, "SELECT COUNT(DISTINCT p.candidate_id) FROM source_path p JOIN research_event e ON e.event_id = p.open_event_id "
                     "WHERE e.case_id = %s AND e.page_url LIKE 'https://github.com/%%'", n)
    read = one(db, "SELECT COUNT(*) FROM project_tools t JOIN candidate c ON c.candidate_id = t.candidate_id WHERE c.case_id = %s", n)
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "shelf"
    assert read == opened > 1
    used = {i["name"]: i["project_use"] for i in me.get(f"/cases/{n}/shelf").json()["items"]}
    assert used["plant-calendar"] == {"seen": opened - 1, "used": 0} and sum(u is not None for u in used.values()) == 1


# --- 특허 알림 --------------------------------------------------------------------

def test_patents_carry_a_plain_note_on_the_shelf(me, web, db):
    n = start(me, 3)
    run(research_loop)
    items = me.get(f"/cases/{n}/shelf").json()["items"]
    assert [i["name"] for i in items if i["note"]] == ["PLANT WATERING SYSTEMS"]
    assert {i["note"] for i in items} == {None, patents.NOTE} and not any(w in patents.NOTE for w in ("침해", "위반", "안전"))
