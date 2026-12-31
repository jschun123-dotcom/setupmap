"""12-22 달 충돌구 조사(0.1.11)에서 드러난 것: 상관없는 논문, 자리 잘못, 같은 검색어 거듭, 설치할 것 없음, 빈 층.

견본 fixtures/sources/moon_0.1.11.json 은 그 조사의 검색어와 이름만이다. 저장소 글은 담지 않았다.
"""
import json
from pathlib import Path

import httpx
import pytest
from research_kit import FULL, one, rows, run, start

from fogmap_web import layers
from fogmap_web.integrations import engine_recipe, engine_runner
from fogmap_web.integrations.llm import fake
from fogmap_web.integrations.sources import Found
from fogmap_web.modules.m06_ledger import ingest
from fogmap_web.modules.m06_ledger.record import REUSED
from fogmap_web.modules.m08_shelf import common_tools
from fogmap_web.worker import placing, research_loop, similar, wording

RECIPE = engine_recipe.of_label("sd@repo")
MOON = json.loads((Path(__file__).parents[1] / "fixtures/sources/moon_0.1.11.json").read_text(encoding="utf-8"))
EVERY = set(range(1, 13))
SLOT = {"데이터": 4, "사전학습 모델": 6, "스킬·MCP": 7, "인프라": 8, "라이선스·비용·보안": 11}


# --- 읽기 전에 거르기 ---------------------------------------------------------------

@pytest.fixture(scope="module")
def core():
    return wording.core(sorted({(s["text"], False) for s in MOON["searches"] if not wording.HANGUL.search(s["text"])}))


def test_words_of_the_purpose(core):
    assert {"lunar", "crater", "moon", "impact"} <= core
    assert not core & {"efficiency", "real-time", "notification", "detecting", "identifying", "detection", "method"}


@pytest.mark.parametrize("name, kept", [
    ("Non-Destructive Estimation of Strawberry Fruit Weight", False), ("인공지능 시대의 공공정책 아틀라스", False), ("MediaCreationTool.bat", False),
    ("agents-course", False), ("DeepMoon", True), ("Crater_Detection", True), ("lunar-crater-detection", True), ("달 충돌구 목록", True)])
def test_off_topic_names_are_told_apart(core, name, kept):
    assert (wording.closeness(name, core, MOON["want"]) > 0) is kept


def test_what_the_old_research_picked_is_still_read(core):
    lost = [i["name"] for i in MOON["read"] if i["outcome"] == "selected" and not wording.closeness(i["name"], core, MOON["want"])]
    dropped = [i for i in MOON["read"] if not wording.closeness(i["name"], core, MOON["want"])]
    assert lost == [] and len(dropped) >= 15


def test_off_topic_ones_do_not_use_the_reading_share(me, web, db):
    web.pages["https://api.github.com/search/repositories?q=plant+watering&per_page=5"] = httpx.Response(200, json={"items": [
        *({"full_name": f"demo/strawberry-{n}", "description": "fruit weight"} for n in range(4)),
        {"full_name": "demo/plant-helper", "description": "watering"}]})
    n = start(me, 9)
    run(research_loop)
    ends = {r["cand_name"]: (r["event_kind"], r["reason"]) for r in rows(
        db, "SELECT c.cand_name, e.event_kind, e.reason FROM research_event e JOIN candidate c ON c.candidate_id = e.candidate_id "
            "WHERE e.case_id = %s AND e.event_kind IN ('discard','select','not_select') ORDER BY e.event_id", n)}
    assert all(ends[f"strawberry-{k}"] == ("discard", research_loop.OFF_TOPIC) for k in range(4))
    assert ends["plant-helper"][0] == "select"
    assert not [u for u in web.urls() if "strawberry" in u]


# --- 자리 -------------------------------------------------------------------------

def repo(name, about=""):
    return Found(name, f"https://github.com/demo/{name}", f"demo/{name} - {about}", "github.com")


@pytest.mark.parametrize("slot, found, home", [
    (11, repo("DeepMoon", "crater counting with deep learning"), 10), (7, repo("lunar-crater-detection"), 10),
    (7, repo("astro-kit", "Python library for craters"), 5), (7, repo("crater-mcp", "MCP server"), 7), (11, repo("license-checker"), 11),
    (4, repo("crater-catalog", "catalogue of craters"), 4), (4, repo("lunar-game"), 10), (8, repo("deploy-kit", "docker compose files"), 8),
    (5, repo("DeepMoon"), 5), (10, repo("DeepMoon"), 10), (2, repo("DeepMoon"), 2),
    (11, Found("Normal Lunar Crater", "https://shop.example.org/x", "Normal Lunar Crater", "shop.example.org"), 10),
    (11, Found("이용 약관", "https://a.example.org/x", "이용 약관", "a.example.org"), 11),
    (10, Found("x", "https://huggingface.co/datasets/demo/x", "x", "huggingface.co"), 4), (10, Found("x", "https://huggingface.co/demo/x", "x", "huggingface.co"), 6)])
def test_the_kind_decides_the_slot(slot, found, home):
    assert placing.slot_for(slot, found, EVERY) == home


def test_a_slot_left_out_of_the_scope_is_not_used():
    assert placing.slot_for(11, repo("DeepMoon"), {5, 11}) == 5 and placing.slot_for(11, repo("DeepMoon"), {11}) == 11


def test_old_repositories_in_the_wrong_slots_all_move():
    moved = {i["name"] for i in MOON["read"] if i["site"] == "github.com" and i["slot"] in ("스킬·MCP", "라이선스·비용·보안")
             and placing.slot_for(SLOT[i["slot"]], repo(i["name"]), EVERY) in (5, 10)}
    assert {"DeepMoon", "lunar-crater-detection", "Crater_Detection"} <= moved


# --- 같은 검색어 ---------------------------------------------------------------------

def test_the_same_query_is_sent_once_in_a_case(me, web, db):
    n = start(me, 9, 13, 15, 27, 29)  # 라이브러리, 스킬, 인프라, 비슷한 서비스, 라이선스
    run(research_loop)
    asked = [u for u in web.urls() if "/search/repositories" in u and "q=plant+watering&per_page=5" in u]  # 15개씩 받는 것은 비슷한 프로젝트 찾기
    assert len(asked) == 1
    told = rows(db, "SELECT reason FROM research_event WHERE case_id = %s AND event_kind = 'search' AND query_text = 'plant watering' AND site = 'github.com' AND field_label <> %s", n, similar.LABEL)
    assert sum(not r["reason"].endswith(REUSED) for r in told) == 1
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "shelf"  # 볼 곳마다 마친 표시가 남아 끝난다
    shown = [s for s in me.get(f"/cases/{n}/flow").json()["sources"] if s["kind"] == "search" and s["site"] == "github.com" and s["text"] == "plant watering"]
    assert [s["field"] == similar.LABEL for s in shown] == [True, False]


def test_data_and_model_shelves_are_not_the_same_place():
    key = research_loop._sent_key
    assert key("huggingface.co", "데이터", "a b") != key("huggingface.co", "사전학습 모델", "a b")
    assert key("github.com", "데이터", "Lunar Crater") == key("github.com", "인프라", "crater lunar")


# --- 함께 쓰는 꾸러미 -------------------------------------------------------------------

LISTS = {"plant-calendar": "torch\nnumpy\npytest\nsix\nsklearn\nonly-here", "rain-check": "Torch>=2\nnumpy\npytest\nsix\nscikit-learn",
         "pot-list": "numpy\njson\nghost-kit", "soil-meter": "json\nghost-kit"}


@pytest.fixture
def lists(web):
    for name, text in LISTS.items():
        web.pages[f"https://raw.githubusercontent.com/demo/{name}/HEAD/requirements.txt"] = httpx.Response(200, text=text)
    web.pypi |= {n: {} for n in ("torch", "numpy", "scikit-learn", "pytest", "six", "json", "only-here")}
    return web


def test_packages_that_projects_share_become_picked_libraries(me, lists, db):
    n = start(me, 9)
    run(research_loop)
    items = {i["name"]: i for i in me.get(f"/cases/{n}/shelf").json()["items"]}
    shared = {name: i for name, i in items.items() if "공개 프로젝트" in (i.get("reason") or "")}
    assert set(shared) == {"numpy", "torch", "scikit-learn"}  # 시험 도구, 밑바닥, 표준, 한 곳만 쓰는 것, PyPI 에 없는 것은 빠진다
    assert shared["numpy"]["reason"] == "이번에 본 공개 프로젝트 4곳 가운데 3곳이 씀"
    assert shared["numpy"]["project_use"] == {"seen": 4, "used": 3}
    assert all(i["selected"] and i["has_evidence"] and i["badge"] == "verified" and i["slot"] == "라이브러리" for i in shared.values())
    pages = {r["page_url"] for r in rows(db, "SELECT e.page_url FROM source_path p JOIN research_event e ON e.event_id = p.open_event_id "
                                             "WHERE p.candidate_id = %s", items["torch"]["candidate_id"])}
    assert pages == {"https://pypi.org/project/torch/", "https://github.com/demo/plant-calendar/blob/HEAD/requirements.txt",
                     "https://github.com/demo/rain-check/blob/HEAD/requirements.txt"}
    with db.read() as r:
        events = ingest.export(r, n)
    assert engine_runner.check("sd@repo", events) == []
    assert {e["by"] for e in events if e["step"] == "pick" and "공개 프로젝트" in e["reason"]} == {ingest.COLLECTOR}  # 언어 모델이 골랐다고 적지 않는다
    assert one(db, "SELECT COUNT(*) FROM research_event WHERE reason = %s", common_tools.NOT_FOUND + "ghost-kit") == 1


def test_no_shared_packages_without_the_library_slot(me, lists, db):
    n = start(me, 27)
    run(research_loop)
    assert not [i for i in me.get(f"/cases/{n}/shelf").json()["items"] if "공개 프로젝트" in (i.get("reason") or "")]


def test_only_so_many_are_raised(me, web, db):
    names = [f"kit{n}" for n in range(common_tools.MOST + 4)]
    web.files, web.pypi = {"requirements.txt": "\n".join(names)}, {n: {} for n in names}
    start(me, 9)
    run(research_loop)
    assert one(db, "SELECT COUNT(*) FROM candidate WHERE cand_name LIKE 'kit%%'") == common_tools.MOST


# --- 셋업의 층 ---------------------------------------------------------------------

@pytest.mark.parametrize("want, expected", [("위성 궤도 사진에서 화분 찾기", ["general", "space"]), (FULL["want"], ["general"])])
def test_space_research_gets_the_space_layer(me, lists, want, expected):
    n = me.post("/cases", {**FULL, "want": want}).json()["case_id"]
    items = me.get(f"/cases/{n}/scope").json()["items"]
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i["item_no"] == 9} for i in items]})
    me.post(f"/cases/{n}/scope/approve")
    run(research_loop)
    shelf = me.get(f"/cases/{n}/shelf").json()["items"]
    me.put(f"/cases/{n}/selection", {"candidate_ids": [i["candidate_id"] for i in shelf if i["name"] in ("numpy", "plant-calendar")]})
    assert me.post(f"/cases/{n}/selection/confirm").status_code == 200
    setup = me.post(f"/cases/{n}/setups", {}).json()
    assert [x["layer"] for x in setup["layers"]] == expected and setup["no_tool"] is None


def test_plan_adds_the_field_layer_only_with_something_to_install():
    numpy = {"registry": "pypi", "name": "numpy", "version": layers.pinned("numpy"), "sha256": []}
    assert [x["layer"] for x in layers.plan([numpy], frozenset({"space"}))] == ["general", "space"]
    assert layers.plan([], frozenset({"space"})) == []


# --- 논문 검색어 ---------------------------------------------------------------------

def test_papers_are_never_asked_in_korean(me, web, db, monkeypatch):
    monkeypatch.setitem(fake.REPLIES, "search_queries", lambda d: {"english": ["plant", "watering"]} if "slot" in d else {
        "queries": ["화분 물 주기 알고리즘"], "alias_no": 0, "alias_query": "관수 시점", "purpose": ["plant", "watering"]})
    start(me, 1, 3, 5, 25, 31)
    run(research_loop)
    asked = [r["query_text"] for r in rows(db, "SELECT query_text FROM research_event WHERE event_kind = 'search' AND site = 'openalex.org' AND reason LIKE %s", "범위안의%")]
    assert asked and not [q for q in asked if wording.HANGUL.search(q)]
