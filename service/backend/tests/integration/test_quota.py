"""횟수 아끼기, 라이선스 자리, 비슷한 서비스 차례 (12-23 0.1.12 조사에서 드러난 것, 결정 072 끝의 표, Q57)."""
import datetime
import logging
from collections import Counter

import httpx
import pytest
from research_kit import one, rows, run, start

from fogmap_web import settings
from fogmap_web.integrations import engine_recipe, engine_runner
from fogmap_web.integrations.llm import fake
from fogmap_web.integrations.sources import Blocked, Found, content, depfiles, github, polite, websearch
from fogmap_web.modules.m06_ledger import ingest
from fogmap_web.modules.m08_shelf import licenses, project_use
from fogmap_web.modules.m10_setups import scans
from fogmap_web.modules.m11_scan import service as scan
from fogmap_web.worker import placing, research_loop, wording

RECIPE = engine_recipe.of_label("sd@repo")
WALL = datetime.datetime(2026, 12, 23, 2, 10, 30, tzinfo=polite.KST).timestamp()
SEARCH = "https://api.github.com/search/repositories?q={}&per_page=5"
REPO = "https://github.com/demo/x"
MIT = "MIT License\n\nPermission is hereby granted, free of charge, to any person"


@pytest.fixture
def f(web):
    """시계와 벽시계가 함께 가는 가져오기."""
    fetcher = web.fetcher()
    began = web.clock.now
    fetcher._wall = lambda: WALL + web.clock.now - began
    return fetcher


def limit(left, after, status=200, **more):
    return httpx.Response(status, json={"items": [], "full_name": "demo/x"}, headers={
        "x-ratelimit-remaining": str(left), "x-ratelimit-reset": str(int(WALL + after)), **more})


def why(call, *args):
    with pytest.raises(Blocked) as e:
        call(*args)
    return e.value


# --- 횟수 -----------------------------------------------------------------------

def test_stops_when_the_site_says_none_is_left(web, f):
    web.pages["https://api.github.com/repos/demo/a"] = limit(0, 1800)
    f.get("https://api.github.com/repos/demo/a")  # 마지막 한 번은 잘 받음
    before = len(web.asked)
    b = why(f.get, "https://api.github.com/repos/demo/b")
    assert (b.kind, b.reason, b.limited) == ("blocked_rate", "횟수 제한으로 못 봄, 02:41부터 다시 됨", True)
    assert len(web.asked) == before  # 다 쓴 뒤에는 두드리지 않는다
    web.clock.now += 1802
    assert f.get("https://api.github.com/repos/demo/b").status == 200


def test_search_and_reading_are_counted_apart(web, f):
    web.pages["https://api.github.com/repos/demo/a"] = limit(0, 3000)
    f.get("https://api.github.com/repos/demo/a")
    assert github.search(f, "plant", 5)  # 읽기를 다 써도 찾기는 된다
    web.pages[SEARCH.format("last")] = limit(0, 40)
    github.search(f, "last", 5)
    assert (f.left("https://api.github.com/repos/x/y"), f.left("https://api.github.com/search/x")) == (0, 0)


def test_search_waits_for_the_next_minute(web, f):
    web.pages[SEARCH.format("last")] = limit(0, 40)
    github.search(f, "last", 5)
    asked = web.clock.now
    assert github.search(f, "plant", 5) and 40 <= web.clock.now - asked <= 45


def test_a_long_search_limit_is_not_waited_for(web, f):
    web.pages[SEARCH.format("last")] = limit(0, 600, 403)
    assert "부터 다시 됨" in why(github.search, f, "last", 5).reason
    asked = web.clock.now
    assert why(github.search, f, "plant", 5).limited and web.clock.now == asked


@pytest.mark.parametrize("answer, reason", [
    (httpx.Response(403, headers={"retry-after": "120", "x-ratelimit-remaining": "30"}), "횟수 제한으로 못 봄, 02:13부터 다시 됨"),
    (httpx.Response(403, json={"message": "You have exceeded a secondary rate limit"}), "요청 속도 제한에 걸림"),
    (httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "60"}), "요청 속도 제한에 걸림"),  # 1970년부터 센 초가 아님
    (httpx.Response(403, json={"message": "Repository access blocked"}), "사이트가 열어 주지 않음(403)")])
def test_kinds_of_refusal(web, f, answer, reason):
    web.pages["https://api.github.com/repos/demo/a"] = answer
    b = why(f.get, "https://api.github.com/repos/demo/a")
    assert b.reason == reason and b.limited is ("제한" in reason)


def test_opening_a_repository_does_not_use_the_api(web, f):
    assert github.read(f, REPO, "demo/x - 소개") == "demo/x - 소개" and content.read(f, REPO, 500)[0] == "README"
    assert web.urls() == ["https://raw.githubusercontent.com/demo/x/HEAD/README.md"]  # 읽고 판정해도 한 번


def test_the_same_readme_is_not_read_again_for_a_day(web, f):
    for hours, times in ((0, 1), (23, 1), (2, 2)):
        web.clock.now += hours * 3600
        github.read(f, REPO)
        assert len(web.urls()) == times


def test_only_so_many_readmes_are_kept(web, f, monkeypatch):
    monkeypatch.setattr(polite, "LONG_PAGES", 3)
    for n in range(5):
        github.read(f, f"https://github.com/demo/r{n}")
    assert len(f._long) == 3
    monkeypatch.setattr(polite, "LONG_CHARS", 10)
    github.read(f, "https://github.com/demo/long")
    assert max(len(p.text) for _, p in list(f._long.values())[-1:]) == 10


def test_a_repository_without_a_readme_uses_the_api_and_tells_when_it_cannot(web, f):
    for name in github.READMES:
        web.pages[f"https://raw.githubusercontent.com/demo/x/HEAD/{name}"] = httpx.Response(404)
    assert github.read(f, REPO) == "demo/x - 한 줄"
    web.pages["https://api.github.com/repos/demo/x"] = limit(0, 60, 403)
    assert why(github.read, f, REPO).reason == "횟수 제한으로 못 봄, 02:12부터 다시 됨"


def test_tool_lists_without_the_listing(web, f):
    """환경 카드 채우기: 목록을 묻는 횟수가 없으면 흔한 이름을 바로 물어 본다."""
    web.files = {"requirements.txt": "numpy", "package.json": "{}"}
    web.pages["https://api.github.com/repos/demo/x/contents/"] = limit(0, 900, 403)
    assert depfiles.fetch(f, REPO) == {"requirements.txt": "numpy", "package.json": "{}"}
    web.files = {}
    assert why(depfiles.fetch, f, REPO).limited


def test_when_little_is_left_the_closest_slot_goes_first(web, monkeypatch):
    left = [{"slot_id": s, "page_url": f"https://github.com/demo/{n}", "cand_name": n, "title_line": ""} for s, n in ((4, "game"), (5, "crater"), (10, "moon"))]
    close = {"game": 1, "crater": 3, "moon": 2}
    f = web.fetcher()
    monkeypatch.setattr(research_loop, "fetcher", f)
    first = lambda: research_loop._slot_first(left, lambda text: close[text.strip()])  # noqa: E731
    assert first() == 4
    f._left["api.github.com core"] = (web.clock.now + 60, 2)
    assert first() == 5
    f._left["api.github.com core"] = (web.clock.now + 60, 3)
    assert first() == 4


def test_tool_lists_read_by_an_earlier_research_are_used_again(me, web, db):
    web.files = {"requirements.txt": "numpy"}

    def lists():
        return Counter(u for u in web.urls() if u.endswith("/requirements.txt"))
    first = start(me)
    run(research_loop)
    before = lists()
    assert before and max(before.values()) == 1
    second = start(me)
    run(research_loop)
    assert lists() == before
    sql = ("SELECT COUNT(*) FROM project_tools t JOIN candidate c ON c.candidate_id = t.candidate_id WHERE c.case_id = %s AND t.tools IS NOT NULL")
    assert one(db, sql, first) == one(db, sql, second) > 0
    with db.tx() as t:
        t.run("UPDATE project_tools SET read_at = %s", db.now() - datetime.timedelta(days=project_use.AGAIN_DAYS, hours=1))
    start(me)
    run(research_loop)
    assert max(lists().values()) == 2


# --- 열쇠 -----------------------------------------------------------------------

KEY = "github_pat_secret-for-test"


@pytest.fixture
def sent(web, monkeypatch):
    """(곳, 열쇠 머리말)들."""
    seen, answer = [], Web401()

    def go(request):
        seen.append((request.headers["host"], request.headers.get("authorization")))
        return answer(request) or web(request)
    monkeypatch.setenv("FOGMAP_GITHUB_TOKEN", KEY)
    fetcher = web.fetcher()
    fetcher._client = httpx.Client(transport=httpx.MockTransport(go))
    return fetcher, seen, answer


class Web401:
    on = False

    def __call__(self, request):
        return httpx.Response(401) if self.on and "authorization" in request.headers else None


def test_the_key_goes_only_to_the_github_api(sent):
    fetcher, seen, _ = sent
    github.search(fetcher, "plant", 5)
    github.read(fetcher, REPO)
    websearch.search(fetcher, "plant", 5)
    fetcher.get("https://api.github.com.example.org/x")
    fetcher.get("http://api.github.com/x")
    assert {host for host, key in seen if key} == {"api.github.com"} and ("api.github.com", f"Bearer {KEY}") in seen
    assert seen[-1] == ("api.github.com", None)  # 암호화하지 않는 주소로는 보내지 않는다


def test_an_expired_key_is_put_aside(sent, caplog):
    fetcher, seen, answer = sent
    answer.on = True
    with caplog.at_level(logging.DEBUG):
        assert github.search(fetcher, "plant", 5) and github.search(fetcher, "other", 5)
    assert sum(key is not None for _, key in seen) == 1
    assert "열쇠" in caplog.text and KEY not in caplog.text


def test_no_key_no_header(web, monkeypatch):
    monkeypatch.delenv("FOGMAP_GITHUB_TOKEN", raising=False)
    seen = []
    fetcher = web.fetcher()
    fetcher._client = httpx.Client(transport=httpx.MockTransport(lambda r: seen.append(r.headers.get("authorization")) or web(r)))
    github.search(fetcher, "plant", 5)
    assert seen and set(seen) == {None}


def test_the_key_never_shows(monkeypatch):
    monkeypatch.setenv("FOGMAP_GITHUB_TOKEN", KEY)
    assert settings.load().github_token == KEY and KEY not in repr(settings.load())


def test_what_the_person_needs_is_left(web, f, monkeypatch):
    """한 시간 5,000번은 열쇠를 만든 사람과 함께 쓴다. 1,000번이 남으면 새로 셀 때까지 쉰다. 1분마다 세는 검색은 상관없다."""
    monkeypatch.setenv("FOGMAP_GITHUB_TOKEN", KEY)
    a, b = (f"https://api.github.com/repos/demo/{n}" for n in "ab")
    web.pages[a] = limit(1001, 1800)
    f.get(a)
    assert f.left(a) == 1 and f.get(b).status == 200
    web.pages[a] = limit(999, 1800)
    assert f.get(a).status == 200
    assert why(f.get, b).reason == "횟수 제한으로 못 봄, 02:41부터 다시 됨"
    web.pages[SEARCH.format("last")] = limit(29, 40)
    asked = web.clock.now
    assert github.search(f, "last", 5) == [] and github.search(f, "plant", 5) and web.clock.now - asked < 5


def test_the_reserve_is_only_for_the_key(web, f, monkeypatch):
    monkeypatch.delenv("FOGMAP_GITHUB_TOKEN", raising=False)
    web.pages["https://api.github.com/repos/demo/a"] = limit(20, 1800)
    f.get("https://api.github.com/repos/demo/a")
    assert f.left("https://api.github.com/repos/demo/a") == 20 and f.get("https://api.github.com/repos/demo/b").status == 200


@pytest.mark.parametrize("first, after, told", [
    (httpx.Response(401), [None], 1),
    (httpx.Response(200, json={}, headers={"x-ratelimit-remaining": "999", "x-ratelimit-reset": "9999999999"}), [], 0),
    (httpx.Response(200, json={}, headers={"x-ratelimit-remaining": "999", "x-ratelimit-reset": "1000"}), [], 0)])
def test_the_checks_put_the_key_aside(monkeypatch, caplog, first, after, told):
    monkeypatch.setenv("FOGMAP_GITHUB_TOKEN", KEY)
    monkeypatch.setattr(scan, "_aside", ("", 0.0))
    seen = []

    def answer(r):
        seen.append(r.headers.get("authorization"))
        return first if len(seen) == 1 else httpx.Response(200, json={})
    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        scan._get(client, "https://api.github.com/a")
        scan._get(client, "https://api.github.com/b")
    again = first.headers.get("x-ratelimit-reset") == "1000"  # 새로 셀 때가 지났으면 다시 쓴다
    assert seen == [f"Bearer {KEY}", *after, f"Bearer {KEY}" if again else None]
    assert caplog.text.count("열쇠를 받지 않음") == told and KEY not in caplog.text


def test_the_checks_use_the_key_too(monkeypatch):
    monkeypatch.setattr(scan, "_aside", ("", 0.0))
    monkeypatch.setenv("FOGMAP_GITHUB_TOKEN", KEY)
    seen = []

    def answer(r):
        seen.append((r.url.host, r.headers.get("authorization")))
        return httpx.Response(401 if "authorization" in r.headers else 200, json={"info": {}, "sbom": {}})
    monkeypatch.setattr(scan, "transport", httpx.MockTransport(answer))
    with httpx.Client(transport=scan.transport) as client:
        assert scan._repo_packages(client, "demo/x") == []
    scan.pypi_about("numpy")
    assert seen == [("api.github.com", f"Bearer {KEY}"), ("api.github.com", None), ("pypi.org", None)]


# --- 라이선스 자리 -----------------------------------------------------------------

@pytest.mark.parametrize("text, name", [
    (MIT, "MIT"), ("Apache License\n Version 2.0, January 2004", "Apache-2.0"),
    ("GNU GENERAL PUBLIC LICENSE\n Version 3, 29 June 2007 ... " + "x " * 400 + "GNU Lesser General Public License", "GPL-3.0"),
    ("GNU LESSER GENERAL PUBLIC LICENSE Version 2.1", "LGPL-2.1"), ("GNU AFFERO GENERAL PUBLIC LICENSE Version 3", "AGPL-3.0"),
    ("Redistribution and use in source and binary forms ... Neither the name of", "BSD-3-Clause"),
    ("Redistribution and use in source and binary forms, with", "BSD-2-Clause"),
    ("Creative Commons Attribution-NonCommercial 4.0 International", "CC-BY-NC"), ("All rights reserved.", github.OWN_TERMS)])
def test_license_names(text, name):
    assert github.license_name(text) == name


@pytest.mark.parametrize("query, words", [
    ("lunar crater data license", ["lunar", "crater", "license"]), ("do ensure compliance", []), ("lunar crater detection", []), ("open data license", []),
    ("lunar imagery terms", ["lunar", "terms"])])
def test_the_web_is_asked_only_about_terms_of_the_purpose(query, words):
    assert placing.terms_query(query, ["lunar", "crater"]) == words


@pytest.mark.parametrize("name, kept", [
    ("Ensure Compliance with CSRD Reporting Requirements with BeCause", False), ("The #1 Privacy Copilot - Ensure compliance and avoid fines", False),
    ("GPSR – Ensure Compliance for Consumer-Facing AI Products | Naaia", False), ("Official Meteor Crater License Plate - Meteor Crater", False),
    ("Lunar data use policy", True), ("Crater database license", True), ("Lunar Crater Radio Telescope", False)])
def test_advertisements_are_dropped(name, kept):
    assert placing.about_terms(Found(name, "https://a.example.org/", name, "a.example.org"), ["lunar", "crater"]) is kept


def test_license_slot_search(web, monkeypatch):
    web.results = [{"url": "https://ads.example.org/", "title": "Ensure plant compliance fast"}, {"url": "https://ok.example.org/", "title": "Plant data license"}]

    def go(*queries):
        monkeypatch.setattr(research_loop, "fetcher", web.fetcher())
        monkeypatch.setitem(fake.REPLIES, "search_queries", lambda _: {"queries": list(queries), "alias_no": -1, "alias_query": "", "purpose": ["plant", "watering"]})
        item = {"item_no": 7, "slot_id": 11, "slot_name": "자리", "site_name": "곳", "look_for": "[범용] x", "link_url": None}
        events = research_loop._search(RECIPE, item, {"want": "화분에 물 줄 날 알리기"}, [])
        return ([e["query"] for e in events if e["kind"] == "search" and e["site"] == websearch.SITE],
                [e["name"] for e in events if e["kind"] == "collect" and "example.org" in e["url"]])
    assert go("plant watering schedule") == ([], [])
    assert go("plant data license") == (["plant license"], ["Plant data license"])


def with_licenses(me):
    n = start(me, 9, 29)  # 라이브러리 자리와 라이선스 자리
    run(research_loop)
    return n


def summary(db, n):
    return rows(db, "SELECT candidate_id, slot_id FROM candidate WHERE case_id = %s AND item_key = %s", n, licenses.KEY)


def test_licenses_of_the_chosen_come_together(me, web, db):
    web.files = {"LICENSE": MIT}
    n = with_licenses(me)
    [made] = summary(db, n)
    assert made["slot_id"] == placing.LICENSE
    item = next(i for i in me.get(f"/cases/{n}/shelf").json()["items"] if i["candidate_id"] == made["candidate_id"])
    assert item["selected"] and item["has_evidence"] and "MIT: " in item["reason"] and "원문을 봐야 함" in item["reason"]
    assert not [u for u in web.urls() if "api.github.com/repos" in u and "/git/trees/" not in u]
    with db.read() as r:
        assert engine_runner.check("sd@repo", ingest.export(r, n)) == []
        assert scans.addresses(r, made["candidate_id"]) == []  # 다른 것의 주소라 설치하거나 검사하지 않는다


def test_no_license_is_said_first(me, web, db):
    web.files = {"LICENSE": MIT}
    n = start(me, 9)
    run(research_loop)
    picked = one(db, "SELECT c.cand_name FROM candidate c JOIN research_event e ON e.candidate_id = c.candidate_id WHERE c.case_id = %s AND e.event_kind = 'select'", n)
    for name in github.LICENSES:
        web.pages[f"https://raw.githubusercontent.com/demo/{picked}/HEAD/{name}"] = httpx.Response(404)
    from fogmap_web.worker import license_list
    got = license_list._gather(web.fetcher(), [("좋은 것", "https://github.com/demo/good"), (picked, f"https://github.com/demo/{picked}")], licenses.NAME, "자리")
    assert got["reason"].startswith("고른 것 2개 가운데 1개의 라이선스 이름을 확인함.") and got["reason"].index(license_list.NO_FILE) < got["reason"].index("MIT")


def test_no_license_at_all_ends_the_research(me, web, db):
    n = with_licenses(me)
    assert summary(db, n) == [] and one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "shelf"
    assert one(db, "SELECT COUNT(*) FROM research_event WHERE case_id = %s AND reason LIKE %s", n, licenses.NOTHING + "%") == 1


def test_not_gathered_when_the_slot_is_left_out(me, web, db):
    web.files = {"LICENSE": MIT}
    n = start(me)
    run(research_loop)
    assert summary(db, n) == []


# --- 비슷한 서비스 ------------------------------------------------------------------

WANT = {"want": "달 궤도 사진을 비교하여 새로 생긴 충돌구를 탐지하는 서비스"}
NAMES = ["Lunar Crater Observation and Sensing Satellite (LCROSS) Site Selection", "Lunar Crater Radio Telescope (LCRT) on the Far-Side of the Moon",
         "Crater detection - Image Processing Group", "LunarCraterChangeDetection", "달 충돌구 목록"]


def ordered(slot):
    left = [{"candidate_id": n, "cand_name": name, "page_url": f"https://x.example.org/{n}", "title_line": name} for n, name in enumerate(NAMES)]
    asked = wording.asked_words(["lunar crater detection", "lunar crater", "moon crater"])
    return [c["candidate_id"] for c in research_loop._order({"slot_id": slot, "left": left, "asked": asked}, WANT)]


def test_similar_services_that_do_the_same_work_come_first(db, monkeypatch):
    assert ordered(10)[:2] == [3, 2]  # 견주고 찾는 것, 그다음 찾는 것
    assert ordered(5)[0] != 3
    from fogmap_web.integrations import judge_client
    monkeypatch.setattr(judge_client, "rank", lambda purpose, items: [{"index": n} for n in range(len(items))])
    assert set(ordered(10)[:2]) == {2, 3}


def test_kinds_of_work():
    assert len(wording.tasks(WANT["want"])) == 2 and wording.tasks("Lunar Crater Radio Telescope") == set()
    assert wording.tasks("crater_detection") == wording.tasks("CraterDetector") == wording.tasks("충돌구 탐지") != set()
