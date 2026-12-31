"""평가 때만 넣는 막는 주소 목록이 조사 전체에서 지켜지는가 (이슈 #467). 주소와 이름은 모두 지어낸 것이다."""
import io
import json
import logging
import sys
from pathlib import Path

import httpx
import pytest
from research_kit import FULL, every_row, one, rows, run, start

from fogmap_web.db import now
from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.integrations.sources import Blocked, content, github, huggingface, openalex, page, patents, shut, websearch
from fogmap_web.modules.m03_scope import links, places
from fogmap_web.modules.m04_collect import paper_cache
from fogmap_web.modules.m06_ledger import ingest
from fogmap_web.modules.m08_shelf import project_use
from fogmap_web.modules.m10_setups import handoff
from fogmap_web.modules.m11_scan import service as scan
from fogmap_web.worker import known_first, load_loop, research_loop, thrift

sys.path.append(str(Path(__file__).resolve().parents[4]))
from fogmap import steps, tools_server  # noqa: E402
from fogmap.toolbox import Toolbox  # noqa: E402

SEARCH = "https://api.github.com/search/repositories?q=plant+watering&per_page=15"
ANSWER = "https://github.com/quizlab/plant-watering"
KIT = "https://github.com/one/plant-watering-kit"
WORD = "quizlab"  # 막은 곳을 알아보는 낱말. 어디에도 남으면 안 된다
ALL = (3, 7, 9, 27)


@pytest.fixture
def garden(web):
    """비슷한 프로젝트 넷. 막을 곳이 목적과 가장 잘 맞고, 다른 둘의 설명서가 그곳의 누리집을 가리킨다."""
    names = ("quizlab/plant-watering", "one/plant-watering-kit", "two/watering-plant", "three/plant-watering-day")
    web.pages[SEARCH] = httpx.Response(200, json={"items": [{"full_name": n, "description": "plant watering"} for n in names]})
    for repo in names[:3]:
        web.pages[f"https://raw.githubusercontent.com/{repo}/HEAD/requirements.txt"] = httpx.Response(200, text="soil-kit\nquizlab-core\nnumpy")
        web.pages[f"https://raw.githubusercontent.com/{repo}/HEAD/README.md"] = httpx.Response(
            200, text="An LSTM model. [Soil archive](https://soil.demo.gov/archive/) [Quizlab dataset](https://data.quizlab.gov/dataset/)")
    web.pypi |= {"soil-kit": {}, "numpy": {}, "quizlab-core": {"Source": ANSWER}}
    return web


def block(monkeypatch, *urls):
    monkeypatch.setenv("FOGMAP_BLOCK_URLS", " ".join(urls))


def told(db, n):
    """그 조사가 남긴 줄 가운데 막은 곳이 나오는 것. 열린 저장소에서 꺼낸 기록(project_tools)은 막은 주소만 적을 때 뺀다.
    막은 곳의 것인지 아직 모르는 꾸러미의 이름은 남으므로, 그 표는 아래에서 꺼낸 것으로 본다."""
    ids = {r["candidate_id"] for r in rows(db, "SELECT candidate_id FROM candidate WHERE case_id = %s", n)}
    return [(name, r) for name, table in every_row(db).items() if name != "project_tools" for r in table
            if (r.get("case_id") == n or r.get("candidate_id") in ids) and WORD in str(r).lower()]


def shelf(me, n):
    return {i["name"]: i for i in me.get(f"/cases/{n}/shelf").json()["items"]}


def test_read_first_and_shut_later_is_in_no_number_name_or_address(me, garden, db, monkeypatch, caplog):
    """먼저 읽은 조사가 있고 7일 안이어도, 뒤에 막으면 새 조사의 수, 이름, 주소 어디에도 없다."""
    caplog.set_level(logging.DEBUG)
    before = start(me, *ALL)
    run(research_loop)
    assert told(db, before) and shelf(me, before)["soil-kit"]["used_by"]["used"] == 3  # 막기 전에는 나온다
    with db.read() as r:
        assert "data.quizlab.gov" in str(project_use.looked(r, before))
    asked = len(garden.urls())
    old = [me.get(f"/cases/{before}/{path}").json() for path in ("shelf", "flow", "proof", "scope")]

    block(monkeypatch, ANSWER, "data.quizlab.gov")
    caplog.clear()
    after = start(me, *ALL)
    run(research_loop)
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", after) == "shelf"
    got = shelf(me, after)["soil-kit"]["used_by"]
    assert (got["seen"], got["used"], got["unread"]) == (2, 2, 1)
    assert {x["url"] for x in got["nearest"]} == {"https://github.com/one/plant-watering-kit", "https://github.com/two/watering-plant"}
    assert told(db, after) == []
    with db.read() as r:  # 막은 누리집의 링크는 다른 저장소의 설명서에서 꺼냈어도 없고, 다른 링크는 그대로다
        found = str(project_use.looked(r, after))
    assert "data.quizlab.gov" not in found and ANSWER not in found and "soil.demo.gov" in found
    for path in ("shelf", "flow", "proof", "scope", "known"):
        assert WORD not in me.get(f"/cases/{after}/{path}").text.lower(), path
    assert not [u for u in garden.urls()[asked:] if WORD in u]  # 묻지도 않는다
    assert old == [me.get(f"/cases/{before}/{path}").json() for path in ("shelf", "flow", "proof", "scope")]  # 앞서 끝난 조사는 그대로
    # 목록의 주소는 로그에 없다. 다른 저장소가 적은 꾸러미 이름(quizlab-core)은 그 저장소가 막은 곳인지 PyPI 에 묻느라 나온다
    assert not any(x in caplog.text.lower() for x in ("quizlab/plant-watering", "data.quizlab"))


def on_top(db, n):
    """맨 위의 두 칸(이슈 #436)."""
    with db.read() as r:
        files = handoff.files(r, r.one("SELECT * FROM research_case WHERE case_id = %s", n))
    return next(v for k, v in files.items() if k.endswith("반영지침.md")).partition("## 이미 있는 비슷한 프로젝트")[2].partition("\n## 충돌하면")[0]


@pytest.mark.parametrize("shut_it", [False, True])
def test_a_shut_link_is_neither_data_nor_set_aside(me, garden, db, monkeypatch, shut_it):
    """설명서의 데이터 링크는 확인된 것과 [미확인]으로 나뉜다(결정 108). 막은 곳은 어느 쪽에도 없다."""
    for repo in ("one/plant-watering-kit", "two/watering-plant"):
        garden.pages[f"https://raw.githubusercontent.com/{repo}/HEAD/README.md"] = httpx.Response(
            200, text="[Quizlab dataset](https://data.quizlab.gov/dataset/)\n\nRead [Why quizlab data matters](https://data.quizlab.gov/blog/why)")
    if shut_it:
        block(monkeypatch, ANSWER, "data.quizlab.gov")
    n = start(me, *ALL)
    run(research_loop)
    names = {i["name"]: i["badge"] for i in me.get(f"/cases/{n}/shelf").json()["items"] if "quizlab d" in i["name"].lower()}
    if shut_it:
        assert names == {} and told(db, n) == [] and "data.quizlab.gov" not in str(rows(db, "SELECT tools FROM project_tools"))
    else:
        assert set(names) == {"Quizlab dataset", "Why quizlab data matters"} and names["Why quizlab data matters"] == "unverified"


@pytest.mark.parametrize("listed", [(ANSWER, "data.quizlab.gov"), (ANSWER, "data.quizlab.gov", "pypi.org/project/quizlab-core")])
def test_a_shut_project_is_not_among_the_ones_shown_first(me, garden, db, monkeypatch, listed):
    """막고 시작한 조사의 맨 위 칸에는 막은 저장소도, 그것이 만든 꾸러미를 쓰는 다른 저장소의 '쓴 것'도 나오지 않는다. 먼저 끝난 조사의 글은 그대로다."""
    before = start(me, *ALL)
    run(research_loop)
    old = on_top(db, before)
    assert f"<{ANSWER}>" in old and "quizlab-core" in old  # 막기 전에는 나온다
    block(monkeypatch, *listed)
    after = start(me, *ALL)
    run(research_loop)
    said = on_top(db, after)
    assert WORD not in said.lower() and f"<{KIT}>" in said and "soil-kit" in said
    assert on_top(db, before) == old


def tool_answer(db, n, folder):
    """그 조사의 기록을 쓰던 AI 의 도구에 넣고 지도를 부른 답(글, 칸). 웹의 기록에는 비슷한 프로젝트라는 표시가 없어 저장소마다 붙인다."""
    with db.read() as r:
        events = [e | {"slot": "service"} if e["step"] == "collect" and github.PAGE.fullmatch(e["source"]) else e for e in ingest.export(r, n)]
    home = folder / f"fogmap-runs/case-{n}"
    home.mkdir(parents=True)
    (home / "record.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events), encoding="utf-8")
    out, box = io.BytesIO(), Toolbox(env={"CLAUDE_PROJECT_DIR": str(folder)}, by="ai:시험", pdf=lambda *a: "시험이라 만들지 않음")
    asked = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "fogmap_map", "arguments": {"run": f"case-{n}"}}}
    tools_server.serve(box, [json.dumps(asked).encode()], out)
    got = json.loads(out.getvalue())["result"]
    assert not got["isError"], got
    return got["content"][0]["text"], got["structuredContent"]


def test_a_shut_project_is_in_neither_the_text_nor_the_fields_of_the_tool(me, garden, db, monkeypatch, tmp_path):
    """막는 목록을 지난 조사의 기록으로 만든 도구의 답(이슈 #500). 막은 곳은 글에도 칸에도 없고, 막지 않은 곳은 둘 다에 있다."""
    monkeypatch.setattr(steps, "missing", lambda events, whole=steps.missing: whole(events, core=True))  # 웹의 조사가 지키는 규칙으로 끝났는지 본다
    before = start(me, *ALL)
    run(research_loop)
    text, made = tool_answer(db, before, tmp_path)
    others = {KIT, "https://github.com/two/watering-plant", "https://github.com/three/plant-watering-day"}
    assert {ANSWER} | others <= {p["url"] for p in made["similar"]["projects"]} and f"<{ANSWER}>" in text  # 막기 전에는 둘 다에 나온다

    block(monkeypatch, ANSWER, "data.quizlab.gov")
    after = start(me, *ALL)
    run(research_loop)
    text, made = tool_answer(db, after, tmp_path)
    assert others <= {p["url"] for p in made["similar"]["projects"]} and all(f"<{u}>" in text for u in others)
    assert "plant-watering-kit" in [p["name"] for p in made["different"]["projects"]]
    assert WORD not in text.lower() and WORD not in json.dumps(made, ensure_ascii=False).lower()


def test_an_empty_list_changes_nothing(me, garden, db, monkeypatch):
    """목록이 없을 때, 비었을 때, 상관없는 곳만 들었을 때의 기록과 물은 주소가 같다."""
    seen = []
    for value in (None, "", "nowhere.example.net"):
        monkeypatch.delenv("FOGMAP_BLOCK_URLS", raising=False) if value is None else monkeypatch.setenv("FOGMAP_BLOCK_URLS", value)
        with db.tx() as t:  # 앞 조사의 기록을 다시 쓰지 않게
            t.run("DELETE FROM project_tools")
            t.run("DELETE FROM paper_search")
        monkeypatch.setattr(research_loop, "fetcher", garden.fetcher())
        garden.asked.clear()
        n = start(me, *ALL)
        run(research_loop)
        events = rows(db, "SELECT e.event_kind, e.field_label, e.query_text, e.site, e.page_url, e.title_line, e.reason, c.cand_name FROM research_event e "
                          "LEFT JOIN candidate c ON c.candidate_id = e.candidate_id WHERE e.case_id = %s ORDER BY e.event_id", n)
        used = {name: i["used_by"] for name, i in shelf(me, n).items()}
        seen.append((events, used, garden.urls()))
    # 서로만 견주면 셋이 똑같이 틀려도 모른다. 손으로 센 값: 찾은 넷 가운데 목록이 있는 셋이 모두 쓰고, 첫째가 가장 가깝다
    used = seen[0][1]["soil-kit"]
    assert (used["seen"], used["used"], used["unread"]) == (3, 3, 1) and used["nearest"][0]["url"] == ANSWER
    assert seen[0] == seen[1] and seen[0][:2] == seen[2][:2]
    assert not [u for u in seen[0][2] if github.PAGE.fullmatch(u)]  # 목록이 비면 지금 이름을 묻지 않는다
    # 상관없는 곳이라도 목록이 있으면 저장소마다 이름이 바뀌었는지 한 번 더 물을 뿐이다
    more = [u for u in seen[2][2] if not github.PAGE.fullmatch(u)]
    assert more == [u for u in seen[0][2] if not github.PAGE.fullmatch(u)]


def test_every_way_of_getting_refuses_like_any_other_place(web, monkeypatch):
    """받아 둔 것도 주지 않고, 까닭에 막았다는 말이 없고, 통째로 막은 사이트는 이름도 없다."""
    f = web.fetcher()
    raw = "https://raw.githubusercontent.com/quizlab/plant-watering/HEAD/README.md"
    f.get(raw, "text/plain")
    f.get_once(raw, "text/plain")
    web.pages["https://short.example.org/x"] = httpx.Response(302, headers={"location": ANSWER})
    block(monkeypatch, ANSWER, "quizlab.example.org")
    web.asked.clear()
    for get in (lambda: f.get(raw, "text/plain", recent=True), lambda: f.get_once(raw, "text/plain"),
                lambda: f.pull("https://codeload.github.com/quizlab/plant-watering/tar.gz/HEAD", 100), lambda: f.get("https://short.example.org/x")):
        with pytest.raises(Blocked) as b:
            get()
        assert (b.value.kind, b.value.reason) == ("blocked_rate", "사이트가 열어 주지 않음(403)")
    with pytest.raises(Blocked) as b:
        f.get("https://docs.quizlab.example.org/a")
    assert WORD not in b.value.site + b.value.reason
    assert web.urls() == ["https://short.example.org/x"]


ROUND = ("/public/../private", "/public/%2e%2e/private", "/public/%252E%252e/private/a", "/x%2f..%2fprivate", "//private", "/./PRIVATE/", "/public/../private?a=1#b")


@pytest.mark.parametrize("path", ROUND)
def test_a_roundabout_address_is_never_asked(web, monkeypatch, path):
    """돌려 적은 주소로도, 그리로 옮겨지는 주소로도 막은 곳에 요청이 나가지 않는다."""
    block(monkeypatch, "pots.example.org/private")
    f = web.fetcher()
    web.pages["https://short.example.net/x"] = httpx.Response(302, headers={"location": f"https://pots.example.org{path}"})
    web.pages["https://pots.example.org/go/x"] = httpx.Response(302, headers={"location": path if path[1] != "/" else f"https://pots.example.org{path}"})
    for url in (f"https://pots.example.org{path}", f"https://POTS.example.org.{path}", "https://short.example.net/x", "https://pots.example.org/go/x"):
        with pytest.raises(Blocked):
            f.get(url)
    assert web.urls() == ["https://short.example.net/x", "https://pots.example.org/go/x"]
    assert f.get("https://pots.example.org/private/../public").status == 200  # 막지 않은 곳으로 풀리는 주소는 그대로


@pytest.mark.parametrize("path", ROUND)
def test_package_questions_do_not_follow_into_the_place(monkeypatch, path):
    """꾸러미 정보를 묻는 길은 저절로 옮겨 가므로 걸음마다 본다."""
    asked = []

    def answer(request):
        asked.append(str(request.url))
        return httpx.Response(302, headers={"location": f"https://pots.example.org{path}"}) if "pypi.org" in str(request.url) else httpx.Response(200, json={"info": {}})
    monkeypatch.setattr(scan, "transport", httpx.MockTransport(answer))
    assert scan.pypi_about("some-kit") == ("", None) and len(asked) == 2  # 막지 않으면 따라간다
    asked.clear()
    block(monkeypatch, "pots.example.org/private")
    with pytest.raises(scan.NotRun) as e:
        scan.pypi_about("some-kit")
    assert asked == ["https://pypi.org/pypi/some-kit/json"] and "pots" not in str(e.value)


# --- 먼저 받아 두고 뒤에 막기 ----------------------------------------------------

POT, SHORT = "https://pots.example.org/private", "https://short.example.net/x"
README = "https://raw.githubusercontent.com/quizlab/plant-watering/HEAD/README.md"
PATENT = "https://europepmc.org/article/PAT/WO2011066229"


def moved(web, *steps):
    """steps 의 첫 주소를 물으면 차례로 옮겨 가 마지막 쪽이 나온다."""
    for one, other in zip(steps, steps[1:]):
        web.pages[one] = httpx.Response(302, headers={"location": other})
    web.pages[steps[-1]] = httpx.Response(200, html="<title>정답</title>" + "막은 곳의 긴 본문입니다. " * 9)


def papers_of(name):
    """DB 에 30일 두는 논문 목록을 다시 쓰는 세 길."""
    def take(f):
        kept = thrift.Papers(asked=[("plant", "논문")] if name == "near" else [], get=paper_cache.get)
        first = openalex.found(paper_cache.get("plant", 25)[0][0])
        got = kept.named("plant", lambda x: x.url == first.url)[1:2] if name == "named" else kept.reuse("plant", "논문", 25).found
        return [x for x in got if x and x.url == first.url]
    return take


def keep_papers(web, f):
    works = openalex.works(f, "plant", 25)
    paper_cache.put("plant", 25, works)
    return works[0][0]


def follow(web, f, *steps, ask):
    moved(web, *steps)
    ask(f)
    return POT


KEPT = {  # 자리 → (받아 두기. 막을 주소를 돌려준다, 다시 쓰기)
    "방금 연 화면": (lambda w, f: follow(w, f, POT, ask=lambda f: f.get(POT)), lambda f: f.get(POT, recent=True)),
    "방금 연 화면, 옮겨 간 끝": (lambda w, f: follow(w, f, SHORT, POT, ask=lambda f: f.get(SHORT)), lambda f: f.get(SHORT, recent=True)),
    "방금 연 화면, 거쳐 온 곳": (lambda w, f: follow(w, f, SHORT, POT, "https://ok.example.org/", ask=lambda f: f.get(SHORT)), lambda f: f.get(SHORT, recent=True)),
    "하루 두는 설명서": (lambda w, f: f.get_once(README, "text/plain") and ANSWER, lambda f: f.get_once(README, "text/plain")),
    "하루 두는 설명서, 옮겨 간 끝": (lambda w, f: follow(w, f, SHORT, POT, ask=lambda f: f.get_once(SHORT, "text/plain")), lambda f: f.get_once(SHORT, "text/plain")),
    "하루 두는 설명서, 거쳐 온 곳": (lambda w, f: follow(w, f, SHORT, POT, "https://ok.example.org/", ask=lambda f: f.get_once(SHORT, "text/plain")),
                          lambda f: f.get_once(SHORT, "text/plain")),
    "판정할 때 읽는 본문": (lambda w, f: follow(w, f, SHORT, POT, ask=lambda f: page.read(f, SHORT)), lambda f: content.read(f, SHORT, 500)[1]),
    "판정할 때 읽는 특허 요약": (lambda w, f: patents.content(f, PATENT) and PATENT, lambda f: content.read(f, PATENT, 500)[1]),
    "받아 둔 논문 목록": (keep_papers, papers_of("same")),
    "앞에서 물은 것의 논문 목록": (keep_papers, papers_of("near")),
    "이름으로 찾은 논문": (keep_papers, papers_of("named")),
}


@pytest.mark.parametrize("place", KEPT)
def test_what_was_kept_before_is_not_given_after(web, db, monkeypatch, place):
    """받아 둔 것을 다시 쓰는 자리마다: 막기 전에는 주고, 뒤에 막으면 묻지도 주지도 않는다."""
    f = web.fetcher()
    keep, take = KEPT[place]
    address = keep(web, f)
    web.asked.clear()
    assert take(f) and web.asked == []  # 정말 받아 둔 것을 다시 쓰는 자리다
    block(monkeypatch, address)
    try:
        got = take(f)
    except Blocked as b:
        got = None
        assert b.reason == shut.REFUSED
    assert not got and web.asked == []


def test_places_picked_in_an_earlier_research_do_not_come_back(me, web, db, monkeypatch):
    """새 범위안은 앞 조사에서 고른 곳에서 출발한다. 앞 조사 뒤에 막은 곳은 올라오지 않는다."""
    start(me)
    run(research_loop)
    with db.read() as r:
        [known] = places.confirmed(r, 1, FULL)
        opened = r.scalar("SELECT MIN(page_url) FROM research_event WHERE event_kind = 'open' AND site = %s", known["site"])
        for address in (known["site"], opened):  # 사이트를 막은 때와 그 쪽만 막은 때
            block(monkeypatch, address)
            assert places.confirmed(r, 1, FULL) == []
        block(monkeypatch, "nowhere.example.net")
        assert places.confirmed(r, 1, FULL) == [known]


def test_a_shut_package_is_not_measured(monkeypatch):
    """크기를 재는 길은 받기(Fetcher)를 지나지 않고 PyPI 에 바로 묻는다."""
    monkeypatch.setattr(load_loop.fit, "fetch", lambda *a: pytest.fail("물어봄"))
    block(monkeypatch, "pypi.org/project/quizlab-core")
    with pytest.raises(load_loop.NotReached) as e:
        load_loop.measure(None, ["https://pypi.org/project/Quizlab_Core/"])
    assert WORD not in str(e.value).lower()


def test_search_results_leave_the_place_out(web, monkeypatch):
    f = web.fetcher()
    web.papers = [{"paper": {"id": "2401.00001", "title": "a", "githubRepo": "https://github.com/x/of-shut-paper"}},
                  {"paper": {"id": "2401.00002", "title": "b", "githubRepo": ANSWER}}, {"paper": {"id": "2401.00003", "title": "c", "githubRepo": "https://github.com/x/open"}}]
    web.results = [{"url": "https://pots.example.org/shut", "title": "막은 쪽"}, {"url": "https://pots.example.org/open", "title": "다른 쪽"}]
    web.pages["https://list.example.org/"] = httpx.Response(200, html=f'<a href="{ANSWER}">plant one</a><a href="https://ok.example.org/">plant two</a>')
    first = github.search(f, "plant", 5)[0].url
    block(monkeypatch, ANSWER, "arxiv.org/abs/2401.00001", "pots.example.org/shut", first, "huggingface.co/datasets/demo/pot-moisture")
    assert [x.url for x in huggingface.paper_repos(f, "plant", 5)] == ["https://github.com/x/open"]
    assert [x.url for x in websearch.search(f, "plant", 5)] == ["https://pots.example.org/open"]  # 막은 쪽이 그 사이트의 자리를 차지하지 않는다
    assert [x.url for x in page.links(f, "https://list.example.org/", "plant", 5)[1]] == ["https://ok.example.org/"]
    assert first not in [x.url for x in github.search(f, "plant", 5)] and huggingface.DATASETS.search(f, "plant", 5) == []


def test_kept_papers_are_stored_whole_and_given_without_the_place(web, monkeypatch):
    """30일 두는 논문 목록은 모든 조사가 나눠 쓴다. 평가가 구멍을 남기지 않는다."""
    f, kept = web.fetcher(), {}
    everything = openalex.works(f, "plant", 25)
    papers = thrift.Papers(get=lambda q, n: kept.get(q), put=lambda q, n, works: kept.update({q: (works, now())}))
    block(monkeypatch, everything[0][0])
    fresh = papers.ask(f, "plant", "논문", 25)
    again = thrift.Papers(get=papers.get).reuse("plant", "논문", 25).found
    assert kept["plant"][0] == everything and fresh == again == [openalex.found(w) for w in everything[1:]]
    assert thrift.Papers(get=papers.get).named("plant", lambda x: x.url == everything[0][0])[1] is None


def test_what_the_model_remembers_is_left_out(me, garden, db, monkeypatch):
    """비교 목록과 초안에 모델이 기억으로 댄 막은 곳은 검색어로도 남지 않는다."""
    monkeypatch.setitem(REPLIES, "compare_list", lambda _: {"names": [{"name": "Quizlab Pot", "url": ""}, {"name": "x", "url": "https://github.com/quizlab/pot"},
                                                                      {"name": "Water Day", "url": ""}]})
    block(monkeypatch, "github.com/quizlab", "github.com/any/quizlab-pot")
    n = start(me, 9)
    run(research_loop)
    assert [r["item_key"] for r in rows(db, "SELECT item_key FROM other_tool_result WHERE case_id = %s", n)] == ["water day"]
    assert told(db, n) == []

    said = {"items": [{"item_no": 1, "name": name, "note": "설명", "kind": "tool", "depends_on": [], "unsure": False} for name in ("Quizlab-Pot", "Water Day")]}
    monkeypatch.setitem(REPLIES, "known_draft", lambda _: said)
    from fogmap_web.integrations import engine_recipe
    with db.read() as r:
        recipe = engine_recipe.of(r, r.scalar("SELECT engine_version_id FROM research_case WHERE case_id = %s", n))
    places = [{"item_no": 1, "slot_id": 5, "slot_name": "라이브러리", "site_name": "x", "look_for": "y"}]
    assert [m["name"] for m in known_first.known.make(recipe, {"want": "화분"}, places, False)] == ["Water Day"]


def test_a_place_the_draft_names_loses_its_name_and_address(web, monkeypatch):
    block(monkeypatch, "quizlab.example.org")
    row = {"link_url": "https://quizlab.example.org/a", "site_name": "Quizlab", "included": True, "is_guess": False, "reason": "x"}
    links.check(row, (), web.fetcher(), float("inf"), links.Checked())
    assert row["link_url"] is row["site_name"] is None and row["is_guess"] and not web.asked


def test_the_list_is_in_no_answer_of_the_service(me, call, people, monkeypatch):
    block(monkeypatch, "secret-pot.example.org")
    assert [e for e, _ in shut.entries()] == ["secret-pot.example.org"]
    for client, path in ((me, "/me"), (call(people.operator), "/admin/settings")):
        assert "secret-pot" not in client.get(path).text and "BLOCK_URLS" not in client.get(path).text.upper()


def test_a_read_kept_by_an_earlier_research_is_not_used_again(me, garden, db, monkeypatch):
    start(me, *ALL)
    run(research_loop)
    with db.read() as r:
        assert project_use.read_before(r, ANSWER)
        block(monkeypatch, ANSWER)
        assert project_use.read_before(r, ANSWER) is None and project_use.read_before(r, KIT) is None  # 옮겨 간 곳을 모르는 기록은 모두 새로 읽는다
        block(monkeypatch)
        assert project_use.read_before(r, KIT)


OLD = "https://github.com/oldquizlab/plant-watering"


def renamed(web):
    """GitHub 이 이름 바뀐 저장소에 하는 답(2026-12-25 실제 응답): 화면은 새 이름으로, API 는 번호로 옮기고, raw 는 옛 주소에서 바로 준다."""
    web.pages[OLD] = httpx.Response(301, headers={"location": ANSWER})
    web.pages["https://api.github.com/repos/oldquizlab/plant-watering/git/trees/HEAD?recursive=1"] = httpx.Response(
        301, headers={"location": "https://api.github.com/repositories/7/git/trees/HEAD?recursive=1"})
    web.pages["https://api.github.com/repositories/7/git/trees/HEAD?recursive=1"] = httpx.Response(200, json={"tree": [{"path": "requirements.txt"}, {"path": "README.md"}]})
    web.pages["https://raw.githubusercontent.com/oldquizlab/plant-watering/HEAD/requirements.txt"] = httpx.Response(200, text="soil-kit\nnumpy")
    web.pages["https://raw.githubusercontent.com/oldquizlab/plant-watering/HEAD/README.md"] = httpx.Response(200, text="An LSTM model.")


def test_a_place_read_by_its_old_name_is_out_when_only_the_new_one_is_shut(me, garden, db, monkeypatch):
    """옛 주소로 먼저 읽고 뒤에 지금 주소만 막는다. 새 조사의 수, 이름, 주소에 없고 막은 곳으로 요청도 나가지 않는다."""
    renamed(garden)
    items = json.loads(garden.pages[SEARCH].content)["items"]
    garden.pages[SEARCH] = httpx.Response(200, json={"items": items[1:]})  # 검색 API 는 지금 이름만 주고, 여기서는 막은 곳이라 빠진다
    garden.papers = [{"paper": {"title": "Plant watering with deep models", "githubRepo": OLD}}]
    before = start(me, *ALL)
    run(research_loop)
    old = shelf(me, before)
    assert old["soil-kit"]["used_by"]["used"] == 3 and told(db, before)
    block(monkeypatch, ANSWER, "data.quizlab.gov")
    garden.asked.clear()
    after = start(me, *ALL)
    run(research_loop)
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", after) == "shelf"
    got = shelf(me, after)["soil-kit"]["used_by"]
    assert (got["seen"], got["used"], got["unread"]) == (2, 2, 1) and WORD not in str(got)
    assert told(db, after) == []
    assert {u for u in garden.urls() if WORD in u} == {OLD}  # 옛 화면 주소에 어디로 옮겼는지만 묻는다
    assert shelf(me, before) == old


@pytest.mark.parametrize("keep", [True, False])
def test_the_old_name_opens_nothing(web, monkeypatch, keep):
    """옮겨지지 않고 바로 나오는 길(raw, codeload)과 받아 둔 것, 목록에 오르는 길."""
    renamed(web)
    f = web.fetcher()
    raw = "https://raw.githubusercontent.com/oldquizlab/plant-watering/HEAD/README.md"
    if keep:
        assert f.get_once(raw, "text/plain") and f.get(raw)
    block(monkeypatch, ANSWER)
    web.asked.clear()
    for ask in (lambda: f.get_once(raw, "text/plain"), lambda: f.get(raw, recent=True), lambda: f.pull("https://codeload.github.com/oldquizlab/plant-watering/tar.gz/HEAD", 9),
                lambda: f.get("https://api.github.com/repos/oldquizlab/plant-watering"), lambda: f.get(OLD)):
        with pytest.raises(Blocked):
            ask()
    web.results = [{"url": OLD, "title": "plant"}]
    web.pages["https://list.example.org/"] = httpx.Response(200, html=f'<a href="{OLD}/issues">plant one</a>')
    assert websearch.search(f, "plant", 5) == [] and page.links(f, "https://list.example.org/", "plant", 5)[1] == []
    assert {u for u in web.urls() if WORD in u} == {OLD}


def test_a_name_that_cannot_be_checked_is_not_read(web, monkeypatch):
    f = web.fetcher()
    web.pages[KIT] = httpx.Response(500)
    raw = "https://raw.githubusercontent.com/one/plant-watering-kit/HEAD/README.md"
    assert f.get(raw)
    block(monkeypatch, ANSWER)
    with pytest.raises(Blocked):
        f.get(raw)
    web.pages[KIT] = httpx.Response(200, html="x")
    web.asked.clear()
    assert f.get(raw) and f.get(raw) and web.urls().count(KIT) == 1  # 저장소마다 한 번만 묻는다
