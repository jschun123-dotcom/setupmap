"""조사의 첫 단계: 비슷한 공개 프로젝트를 찾고 그 속에서 꺼내기 (요청 W127의 REA)."""
from types import SimpleNamespace

import httpx
import pytest
from research_kit import FULL, one, rows, run, start

from fogmap_web.integrations import engine_runner
from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.integrations.sources import Found
from fogmap_web.modules.m06_ledger import ingest
from fogmap_web.modules.m08_shelf import alike
from fogmap_web.worker import gloss_loop, research_loop, similar, thrift

RAW = "https://raw.githubusercontent.com/demo/"
SEARCH = "https://api.github.com/search/repositories?q=plant+watering&per_page=15"


@pytest.fixture
def garden(web):
    """목적에 맞는 셋과, 별은 많지만 상관없는 하나, 목록 모음 하나."""
    items = [("star/fruit-weight", "strawberry"), ("list/awesome-plant-watering", "plant watering"), ("demo/plant-watering", "x"),
             ("two/watering-plant", "x"), ("three/plant-watering-kit", "x")]
    web.pages[SEARCH] = httpx.Response(200, json={"items": [{"full_name": n, "description": d, "stargazers_count": 9} for n, d in items]})
    for repo in ("demo/plant-watering", "two/watering-plant"):
        web.pages[f"https://raw.githubusercontent.com/{repo}/HEAD/requirements.txt"] = httpx.Response(200, text="soil-kit\nnumpy")
        web.pages[f"https://raw.githubusercontent.com/{repo}/HEAD/README.md"] = httpx.Response(
            200, text="비밀 문장. An LSTM model. [Soil archive](https://soil.demo.gov/archive/)")
    web.pypi |= {"soil-kit": {}, "numpy": {}}
    return web


def names(db, slot):
    return [r["cand_name"] for r in rows(db, "SELECT cand_name FROM candidate WHERE slot_id = %s ORDER BY candidate_id", slot)]


ALL = (3, 7, 9, 27)  # 알고리즘, 데이터, 라이브러리, 비슷한 서비스


def slots(db):
    return {r["slot_id"] for r in rows(db, "SELECT slot_id FROM scope_slot WHERE included = TRUE")}


def test_it_comes_first_and_what_is_inside_becomes_candidates(me, garden, db):
    n = start(me, *ALL)
    wanted = slots(db)
    run(research_loop)
    events = rows(db, "SELECT event_kind, field_label, reason FROM research_event WHERE case_id = %s ORDER BY event_id", n)
    assert events[0]["reason"].startswith(similar.MARK)
    first_item = next(i for i, e in enumerate(events) if (e["reason"] or "").startswith("범위안의 볼 곳"))
    assert any(e["event_kind"] == "open" and e["field_label"] == similar.LABEL for e in events[:first_item])
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "shelf"
    found = {r["cand_name"] for r in rows(db, "SELECT cand_name FROM candidate WHERE case_id = %s", n)}
    assert {"plant-watering", "watering-plant", "soil-kit"} <= found
    assert wanted == {2, 4, 5, 10} and {"LSTM", "Soil archive"} <= found
    looked = [u.split("/repos/")[1].split("/git/")[0] for u in garden.urls() if "/git/trees/" in u]
    assert looked == ["demo/plant-watering", "two/watering-plant", "three/plant-watering-kit"]  # 별이 많아도 목적과 다른 것과 목록 모음은 보지 않는다
    reason = one(db, "SELECT reason FROM research_event e JOIN candidate c ON c.candidate_id = e.candidate_id WHERE c.cand_name = 'soil-kit' AND e.event_kind = 'select'")
    assert reason == "이번에 본 공개 프로젝트 2곳 가운데 2곳이 씀"
    with db.read() as r:
        assert engine_runner.check("sd@repo", ingest.export(r, n)) == []


BLOG = "https://demo.net/blog/soil-data"


def with_blog(garden):
    for repo in ("demo/plant-watering", "two/watering-plant"):
        garden.pages[f"https://raw.githubusercontent.com/{repo}/HEAD/README.md"] = httpx.Response(
            200, text=f"An LSTM model. [Soil archive](https://soil.demo.gov/archive/)\n\nRead [Why soil data matters]({BLOG}).")


def test_a_link_not_confirmed_stays_on_the_shelf_unverified(me, garden, db):
    """설명서의 데이터 링크 가운데 확인하지 못한 것: 지워지지 않고, 열지도 판정하지도 않고, [미확인]과 까닭으로 보인다(결정 108)."""
    with_blog(garden)
    n = start(me, *ALL)
    run(research_loop)
    shelf = {i["name"]: i for i in me.get(f"/cases/{n}/shelf").json()["items"]}
    kept = shelf["Why soil data matters"]
    assert (kept["badge"], kept["selected"], kept["has_evidence"], kept["reason"]) == ("unverified", False, False, ingest.ASIDE)
    assert kept["slot"] == shelf["Soil archive"]["slot"] and shelf["Soil archive"]["reason"] != ingest.ASIDE and not kept.get("used_by")
    assert not any("demo.net/blog" in u for u in garden.urls())
    with db.read() as r:
        assert engine_runner.check("sd@repo", ingest.export(r, n)) == []


def test_what_was_set_aside_is_read_when_a_search_finds_it_too(me, web, db):
    n = start(me, *ALL)
    case, scope = {"case_id": n, "engine_version_id": 1}, one(db, "SELECT MAX(scope_id) FROM scope_plan WHERE case_id = %s", n)
    found = {"kind": "collect", "slot_id": 4, "name": "Soil", "url": BLOG, "line": "Soil", "site": "demo.net", "generality": "domain"}
    kinds = lambda: [r["event_kind"] for r in rows(db, "SELECT event_kind FROM research_event WHERE case_id = %s AND candidate_id IS NOT NULL ORDER BY event_id", n)]  # noqa: E731
    for again, want in ((found | {"aside": True}, ["collect", "discard"]), (found | {"aside": True}, ["collect", "discard"]),
                        (found, ["collect", "discard", "reopen"]), (found, ["collect", "discard", "reopen"])):
        with db.tx() as t:
            ingest.take(t, case, scope, [again])
        assert kinds() == want


def test_found_names_become_the_next_search_words(me, garden, db):
    start(me, *ALL)
    run(research_loop)
    asked = {r["query_text"] for r in rows(db, "SELECT query_text FROM research_event WHERE event_kind = 'search' AND reason LIKE %s", f"%{similar.SEEN}%")}
    assert "plant soil-kit" in asked and not any("numpy" in q for q in asked)  # 범용 층의 이름은 쓰지 않는다


def test_the_text_of_files_is_not_kept(me, garden, db):
    start(me, *ALL)
    run(research_loop)
    assert "비밀 문장" not in str(rows(db, "SELECT tools FROM project_tools")) + str(rows(db, "SELECT * FROM research_event"))


def test_the_place_it_came_from_is_told(me, garden, db):
    n = start(me, *ALL)
    run(research_loop)
    flow = me.get(f"/cases/{n}/flow").json()
    source = {s["source_no"]: s for s in flow["sources"]}
    kit = next(i for i in flow["items"] if i["name"] == "soil-kit")
    assert source[kit["source_no"]]["field"] == similar.LABEL and source[kit["source_no"]]["kind"] == "page"


def test_paper_repositories_are_looked_at_too(me, web, db):
    web.papers = [{"paper": {"title": "Plant watering with deep models", "githubRepo": "https://github.com/lab/pwdm"}},
                  {"paper": {"title": "Plant watering, no code"}}, {"paper": {"title": "Plant watering", "githubRepo": "https://evil.example.org/x"}}]
    start(me, *ALL)
    run(research_loop)
    assert "pwdm" in names(db, 10) and "https://api.github.com/repos/lab/pwdm/git/trees/HEAD?recursive=1" in web.urls()


@pytest.mark.parametrize("numbers", [(3,), (5,)])
def test_nothing_is_done_when_no_slot_can_hold_repositories(me, web, db, numbers):
    start(me, *numbers)
    assert not {5, 10} & slots(db)
    run(research_loop)
    assert not rows(db, "SELECT 1 FROM research_event WHERE field_label = %s", similar.LABEL)


def test_no_english_words_is_told_and_the_research_goes_on(me, web, db, monkeypatch):
    good = REPLIES["search_queries"]
    monkeypatch.setitem(REPLIES, "search_queries", lambda d: {"queries": ["화분 물주기"], "purpose": []} if d.get("item", {}).get("slot") == similar.LABEL else good(d))
    n = start(me, 9)
    run(research_loop)
    assert one(db, "SELECT COUNT(*) FROM research_event WHERE reason = %s", f"{similar.MARK} - 영어 검색어를 만들지 못함") == 1
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "shelf"


def test_when_the_api_is_used_up_the_lists_are_still_read(me, garden, db):
    garden.pages["https://api.github.com/repos/demo/plant-watering/git/trees/HEAD?recursive=1"] = httpx.Response(
        403, json={"message": "API rate limit exceeded"}, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "9999999999"})
    n = start(me, *ALL)
    run(research_loop)
    assert one(db, "SELECT COUNT(*) FROM candidate WHERE cand_name = 'soil-kit'") == 1
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "shelf"


def test_with_every_paper_place_and_known_names_it_stays_inside_the_fifteen(me, garden, db, monkeypatch):
    """꺼낸 이름으로 묻는 것(#361), 자리들의 물음(#351), 모델이 아는 것을 이름으로 찾기(#354)가 몫 하나를 나눠 쓴다. 우리말 풀이는 논문 목록에 묻지 않는다."""
    words = "alpha bravo carbon delta ember fossil garnet harbor island jasper kelp lagoon marble nectar opal pollen quartz raven saffron tundra".split()
    count = iter(range(1000))

    def reply(data):
        k = next(count)
        return {"queries": ["plant watering"] if k == 0 else [f"plant watering {words[k % 20]}", f"plant watering {words[(k + 7) % 20]} {words[(k + 3) % 20]}"], "alias_no": -1, "alias_query": "",
                "purpose": ["plant", "watering"]}
    monkeypatch.setitem(REPLIES, "search_queries", reply)
    monkeypatch.setitem(REPLIES, "known_draft", lambda d: {"items": [
        {"item_no": p["item_no"], "name": f"Zebra {words[p['item_no'] % 20]}", "note": "설명", "kind": "paper", "depends_on": [], "unsure": False} for p in d["places"]]})
    n = me.post("/cases", {**FULL, "research_mode": "needed"}).json()["case_id"]
    items = me.get(f"/cases/{n}/scope").json()["items"]
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": (i["item_no"] + 1) // 2 in {1, 2, 3, 9, 12, 5, 10}} for i in items]})
    assert me.post(f"/cases/{n}/scope/approve").status_code == 200
    run(research_loop, 500)
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "shelf"
    monkeypatch.setattr(gloss_loop, "_full", set())
    for _ in range(40):
        gloss_loop.run_once()
    asked = [u for u in garden.urls() if "api.openalex.org/works?" in u]
    assert 12 < len(asked) <= thrift.CASE_MOST
    ours = [r["reason"] for r in rows(db, "SELECT reason FROM research_event WHERE case_id = %s AND site = 'openalex.org' AND event_kind = 'search'", n)]
    assert any(similar.SEEN in r and thrift.KEPT not in r for r in ours)  # 꺼낸 이름으로도 실제로 물었다
    shelf = me.get(f"/cases/{n}/shelf").json()["items"]
    assert any(i["gloss"] for i in shelf)
    assert all(i["gloss"] is None for i in shelf if i["name"] in ("LSTM", "Soil archive"))  # 쓰인 횟수만 있으면 지어내지 않는다


def test_the_whole_research_gives_the_number_of_users(me, garden, db):
    """진짜 조사 흐름: 세 곳을 찾고, 목록이 있는 두 곳이 모두 씀(이슈 #446). 세 번째는 속은 봤으나 꾸러미가 없다."""
    n = start(me, *ALL)
    run(research_loop)
    items = {i["name"]: i for i in me.get(f"/cases/{n}/shelf").json()["items"]}
    got = items["soil-kit"]["used_by"]
    assert (got["seen"], got["used"], got["unread"], got["few"]) == (2, 2, 1, True)
    assert {x["url"] for x in got["nearest"]} == {"https://github.com/demo/plant-watering", "https://github.com/two/watering-plant"}
    assert items["LSTM"]["used_by"]["used"] == 2 and items["plant-watering"]["used_by"] is None


def test_the_repository_a_package_names_as_its_own_is_not_a_user(me, garden, db):
    """진짜 조사 흐름: PyPI 의 soil-kit 이 자기 저장소로 적은 demo/plant-watering 은 세지 않는다."""
    garden.pypi["soil-kit"] = {"Issues": "https://github.com/demo/plant-watering/issues", "Source": "git+https://github.com/Demo/plant-watering.git"}
    n = start(me, *ALL)
    run(research_loop)
    got = next(i for i in me.get(f"/cases/{n}/shelf").json()["items"] if i["name"] == "soil-kit")["used_by"]
    assert (got["seen"], got["used"], got["unread"]) == (1, 1, 1)
    assert [x["url"] for x in got["nearest"]] == ["https://github.com/two/watering-plant"]


def test_a_place_that_refuses_is_only_counted_as_unread(me, garden, db):
    """검색에는 나오지만 받기가 막힌 곳(403): 수 N, M 에도 가까운 곳에도 없고, 읽지 못한 곳의 수에만 든다."""
    for url in ("https://api.github.com/repos/demo/plant-watering/git/trees/HEAD?recursive=1",
                *(f"{RAW}plant-watering/HEAD/{name}" for name in ("requirements.txt", "README.md"))):
        garden.pages[url] = httpx.Response(403, text="no")
    n = start(me, *ALL)
    run(research_loop)
    shelf = me.get(f"/cases/{n}/shelf").json()["items"]
    used = [i["used_by"] for i in shelf if i["used_by"]]
    # 속까지 본 곳은 둘(three 는 빈 저장소)이고 한 곳이 씀. 꾸러미는 두 곳이 쓸 때만 후보로 올라 여기에는 없다
    assert {(x["seen"], x["used"], x["unread"]) for x in used} == {(2, 1, 1)}
    assert {y["url"] for x in used for y in x["nearest"]} == {"https://github.com/two/watering-plant"}


def test_slow_repositories_do_not_hold_the_research(me, garden, db, monkeypatch):
    """조사 하나에서 속을 보는 데 2분까지. 다 쓰면 남은 곳은 묻지 않고, 조사는 끝까지 간다(PR #441 검토 2)."""
    now, asked = [0.0], []

    def slow(fetcher, url, deep=None, seconds=30):
        asked.append((url.rsplit("/", 1)[1], seconds))
        now[0] += 70
        return {"inside:1": ""}
    monkeypatch.setattr(similar, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(similar.inside, "look", slow)
    n = start(me, *ALL)
    run(research_loop)
    assert asked == [("plant-watering", 120), ("watering-plant", 50)]
    assert rows(db, "SELECT t.tools FROM project_tools t JOIN candidate c ON c.candidate_id = t.candidate_id WHERE c.cand_name = 'plant-watering-kit'") == [{"tools": None}]
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "shelf" and n not in similar._spent


def test_what_came_with_the_search_is_told_without_asking_again(me, garden, db):
    """진짜 조사 흐름(이슈 #436): 검색의 답에 함께 온 라이선스와 고친 날이 글에 나오고, 그것을 물으려고 더 묻지 않는다."""
    items = garden.pages[SEARCH].json()["items"]
    items[2] |= {"license": {"spdx_id": "Apache-2.0"}, "pushed_at": "2026-12-01T02:03:04Z", "archived": False}
    items[3] |= {"license": {"spdx_id": "NOASSERTION"}, "pushed_at": None, "archived": True}
    garden.pages[SEARCH] = httpx.Response(200, json={"items": items})
    n = start(me, *ALL)
    run(research_loop)
    assert "https://api.github.com/repos/demo/plant-watering" not in garden.urls() and not [u for u in garden.urls() if "/LICENSE" in u and "plant-watering" in u]
    with db.read() as t:
        got = alike.of_case(t, n, set())
    assert (got["state"], got["unread"]) == ("found", 0)
    facts = {p["name"]: (p["license"], p["pushed"], p["archived"]) for p in got["projects"]}
    assert facts == {"demo/plant-watering": ("Apache-2.0", "2026-12-01", False), "two/watering-plant": ("이름을 알 수 없는 조건", None, True),
                     "three/plant-watering-kit": (None, None, False)}
    assert {p["name"]: p["used"] for p in got["projects"]} == {"demo/plant-watering": ["LSTM", "soil-kit", "numpy"], "two/watering-plant": ["LSTM", "soil-kit", "numpy"], "three/plant-watering-kit": []}
    assert {(p["hit"], p["asked"]) for p in got["projects"]} == {(2, 2)}


@pytest.mark.parametrize("again", ["앞 조사가 읽은 것을 다시 씀", "새로 읽음", "앞 조사가 끝까지 가지 못함"])
def test_facts_of_an_earlier_research_do_not_show_in_a_later_one(me, garden, db, monkeypatch, again):
    """앞 조사가 받은 라이선스와 고친 날은, 그것을 받지 못한 뒤 조사에서는 '확인 못 함'이다(PR #483 검토 1의 2)."""
    said = {"license": {"spdx_id": "MIT"}, "pushed_at": "2020-01-01T00:00:00Z", "archived": True}
    plain = garden.pages[SEARCH].json()["items"]

    def facts(n):
        with db.read() as t:
            return [(p["license"], p["pushed"], p["archived"]) for p in alike.of_case(t, n, set())["projects"] if p["name"] == "demo/plant-watering"]

    garden.pages[SEARCH] = httpx.Response(200, json={"items": [{**i, **said} for i in plain]})
    first = start(me, *ALL)
    if again == "앞 조사가 끝까지 가지 못함":  # 찾기만 하고 멈춤. 받은 사실이 프로세스에 남아 있다
        research_loop.run_once()
        with db.tx() as t:
            t.run("UPDATE research_case SET status = 'aborted' WHERE case_id = %s", first)
        assert similar._facts[first]
    else:
        run(research_loop)
        assert facts(first) == [("MIT", "2020-01-01", True)] and first not in similar._facts
    if again == "새로 읽음":
        with db.tx() as t:
            t.run("UPDATE project_tools SET read_at = %s", "2020-01-01 00:00:00")
    garden.pages[SEARCH] = httpx.Response(200, json={"items": plain})
    after = start(me, *ALL)
    run(research_loop)
    assert facts(after) == [(None, None, False)]


def test_choosing_without_a_research_keeps_nothing(monkeypatch):
    """scripts/similar_table.py 와 eval/inside/choose.py 는 조사 없이 고르기만 한다. 조사 번호 없이 불러도 되고, 받은 사실은 남지 않는다."""
    found = Found("plant-watering", "https://github.com/demo/plant-watering", "plant watering", "github.com", ("license:MIT",))
    monkeypatch.setattr(similar.github, "search", lambda *_: [found])
    monkeypatch.setattr(similar.huggingface, "paper_repos", lambda *_: [])
    before = dict(similar._facts)
    got = similar.find(None, 10, "화분 물주기", ["plant watering"], ["plant", "watering"], 0)
    assert [e["url"] for e in got if e["kind"] == "collect"] == [found.url] and similar._facts == before
