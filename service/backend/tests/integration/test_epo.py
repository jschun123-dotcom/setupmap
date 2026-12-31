"""유럽 특허청 OPS (결정 077, Q55). 답의 모양은 안내서 1.3.21 의 예(3.1.1 의 XML 을 2.2.1 의 규칙으로 옮긴 JSON)에서 만들었다. 진짜 열쇠로는 아직 부르지 않았다."""
import base64
import datetime
import json
import logging
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from research_kit import every_row, run, start

from fogmap_web import settings
from fogmap_web.integrations import engine_recipe
from fogmap_web.integrations.llm import fake
from fogmap_web.integrations.sources import Blocked, content, epo, ops_access, patents, polite
from fogmap_web.modules.m11_scan import service as scan
from fogmap_web.worker import research_loop

KEY, SECRET, TOKEN = "epo-key-for-test", "epo-secret-for-test", "4AWoepfVNgf09DRmimEnGdXcgoFU"
BASIC = "Basic " + base64.b64encode(f"{KEY}:{SECRET}".encode()).decode()
IDLE = "idle (retrieval=green:200, search=green:30, inpadoc=green:60, images=green:200, other=green:1000)"
WALL = datetime.datetime(2026, 12, 23, 10, 0, 30, tzinfo=polite.KST).timestamp()  # 수요일
ABSTRACT = "The invention relates to an apparatus for manufacturing green bricks from clay for the brick industry."


def doc(country="KR", number="20100130646", kind="A", family="37717388", title="INJECTION MOLDED MICROLENSES FOR\nOPTICAL INTERCONNECTS", date="20101213"):
    got = {"@system": "ops.epo.org", "@family-id": family, "@country": country, "@doc-number": number, "@kind": kind, "bibliographic-data": {
        "publication-reference": {"document-id": [
            {"@document-id-type": "docdb", "country": {"$": country}, "doc-number": {"$": number}, "kind": {"$": kind}, "date": {"$": date}},
            {"@document-id-type": "epodoc", "doc-number": {"$": country + number}, "date": {"$": date}}]}},
        "abstract": {"@lang": "en", "p": {"$": ABSTRACT}}}
    if title:
        got["bibliographic-data"]["invention-title"] = [{"@lang": "de", "$": "Titel"}, {"@lang": "en", "$": title}]
    return got


def result(*docs):
    return httpx.Response(200, headers={"X-Throttling-Control": IDLE}, json={"ops:world-patent-data": {"ops:biblio-search": {
        "@total-result-count": str(len(docs)), "ops:search-result": {"exchange-documents": [{"exchange-document": d} for d in docs]}}}})


def error(status, code, **head):
    return httpx.Response(status, text=f"<fault><code>{code}</code></fault>", headers=head)


NOTHING = (404, "SERVER.EntityNotFound")


class Ops:
    """가짜 OPS. searches 에 넣은 답을 차례로 주고, 다 쓰면 하나 찾은 답."""

    def __init__(self, web):
        self.web, self.seen, self.searches, self.tokens = web, [], [], []

    def __call__(self, r):
        host = r.headers["host"]
        if host != "ops.epo.org":
            self.seen.append((r.method, host, "", r.headers.get("authorization"), self.web.clock.now))
            return self.web(r)
        self.seen.append((r.method, host, r.url.raw_path.decode(), r.headers.get("authorization"), self.web.clock.now))
        if r.url.path == "/robots.txt":
            return httpx.Response(403)  # 2026-12-23 에 본 답
        if r.url.path == "/3.2/auth/accesstoken":
            assert r.method == "POST" and r.content == b"grant_type=client_credentials"
            assert r.headers["content-type"] == "application/x-www-form-urlencoded"
            return self.tokens.pop(0) if self.tokens else httpx.Response(200, json={"token_type": "Bearer", "expires_in": "1199", "access_token": TOKEN})
        assert r.headers["accept"] == "application/json"
        if "/publication/docdb/" in r.url.path:
            return httpx.Response(200, json={"ops:world-patent-data": {"exchange-documents": {"exchange-document": doc()}}})
        return self.searches.pop(0) if self.searches else result(doc())

    def asked(self, part):
        return [x for x in self.seen if part in x[2]]


@pytest.fixture
def ops(web, monkeypatch):
    monkeypatch.setenv("FOGMAP_EPO_KEY", KEY)
    monkeypatch.setenv("FOGMAP_EPO_SECRET", SECRET)
    room = Ops(web)
    room.f = web.fetcher()
    began = web.clock.now
    room.f._wall = room.f._ops._wall = lambda: WALL + web.clock.now - began
    room.f._client = httpx.Client(transport=httpx.MockTransport(room))
    monkeypatch.setattr(research_loop, "fetcher", room.f)
    return room


def why(call, *args):
    with pytest.raises(Blocked) as e:
        call(*args)
    return e.value


# --- 찾고 읽기 ---------------------------------------------------------------------

def test_search(ops):
    ops.searches = [result(doc(), doc("US", "2006142694", "A1"), doc("EP", "1676595", "A1", "2", "Lunar crater map", ""), doc(family="3", title=""))]
    one, two = epo.search(ops.f, "lunar crater", 5)  # 같은 발명은 하나, 제목이 없는 자리는 뺌
    assert (one.name, one.url, one.site) == ("INJECTION MOLDED MICROLENSES FOR OPTICAL INTERCONNECTS",
                                             "https://worldwide.espacenet.com/patent/search?q=pn%3DKR20100130646A", "worldwide.espacenet.com")
    assert one.line == f"{one.name} - 특허 KR20100130646A 2010-12-13, 출처 European Patent Office, OPS"
    assert "날짜 모름" in two.line and ABSTRACT not in one.line
    [(_, _, path, key, _)] = ops.asked("/search/")
    assert urlsplit(path).path == "/3.2/rest-services/published-data/search/biblio" and key == f"Bearer {TOKEN}"
    assert parse_qs(urlsplit(path).query) == {"q": ['ta all "lunar crater"'], "Range": ["1-15"]} and "+" not in path


def test_one_result_and_none(ops):
    alone = result()
    ops.searches = [httpx.Response(200, json={"ops:world-patent-data": {"ops:biblio-search": {"ops:search-result": {
        "exchange-documents": {"exchange-document": doc()}}}}}), error(*NOTHING), alone]
    assert [len(epo.search(ops.f, "x", 5)) for _ in range(3)] == [1, 0, 0]
    assert epo.search(ops.f, "한국어", 5) == []


@pytest.mark.parametrize("answer", [httpx.Response(200, text="<html>"), httpx.Response(200, json=[]), httpx.Response(200, json={"ops:world-patent-data": {}}),
                                    error(404, "CLIENT.NotFound"), error(400, "CLIENT.CQL")])
def test_a_wrong_answer_is_not_read_as_zero(ops, answer):
    ops.searches = [answer]
    assert not why(epo.search, ops.f, "lunar", 5).gone


def test_read_and_abstract_in_one_request(ops):
    url = epo.PREFIX + "KR20100130646A"
    assert epo.read(ops.f, url).endswith("출처 European Patent Office, OPS")
    assert content.read(ops.f, url, 500) == ("특허 요약", ABSTRACT)
    assert len(ops.asked("/published-data/publication/docdb/KR.20100130646.A/biblio")) == 1
    assert epo.read(ops.f, "https://worldwide.espacenet.com/patent/search?q=pn%3DEP1/../x") is None


@pytest.mark.parametrize("missing", ["FOGMAP_EPO_KEY", "FOGMAP_EPO_SECRET"])
def test_without_both_keys_nothing_is_asked(ops, monkeypatch, missing):
    monkeypatch.delenv(missing)
    assert not epo.ready() and epo.read(ops.f, epo.PREFIX + "KR20100130646A") is None and not ops.seen


# --- 열쇠 -------------------------------------------------------------------------

def test_the_keys_go_only_where_they_belong(ops):
    epo.search(ops.f, "lunar", 5)
    patents.search(ops.f, "plant", 5)
    for url in ("http://ops.epo.org/3.2/rest-services/x", "https://ops.epo.org.example.org/3.2/rest-services/x", "https://ops.epo.org/elsewhere"):
        try:
            ops.f.get(url)
        except (Blocked, AssertionError):
            pass
    assert [x[2] for x in ops.seen if x[3] == BASIC] == ["/3.2/auth/accesstoken"]
    assert [x[2].partition("?")[0] for x in ops.seen if x[3] and x[3] != BASIC] == ["/3.2/rest-services/published-data/search/biblio"]


def test_the_token_does_not_follow_a_redirect(ops, web):
    ops.searches = [httpx.Response(302, headers={"location": "https://pots.example.org/x"})]
    ops.f.get(f"{ops_access.SERVICES}/published-data/search/biblio?q=x", "application/json")
    assert ops.seen[-1][1] == "pots.example.org" and ops.seen[-1][3] is None


def test_the_token_is_reused_and_renewed(ops, web):
    epo.search(ops.f, "a", 5)
    epo.search(ops.f, "b", 5)
    assert len(ops.asked("accesstoken")) == 1
    web.clock.now += 1150
    epo.search(ops.f, "c", 5)
    assert len(ops.asked("accesstoken")) == 2
    ops.searches = [error(400, "400</code><message>invalid_access_token</message><code>"), result(doc())]
    assert epo.search(ops.f, "d", 5) and len(ops.asked("accesstoken")) == 3
    ops.searches = [error(401, "x"), error(401, "x")]
    before = len(ops.asked("/search/"))
    why(epo.search, ops.f, "e", 5)
    assert len(ops.asked("/search/")) == before + 2  # 한 번만 다시


@pytest.mark.parametrize("answer", [error(401, "401"), error(400, "invalid_client")])
def test_refused_keys_are_told_once_and_not_tried_again(ops, caplog, answer):
    ops.tokens = [answer]
    with caplog.at_level(logging.DEBUG):
        reasons = {why(epo.search, ops.f, q, 5).reason for q in "ab"}
    assert reasons == {ops_access.REFUSED} and len(ops.asked("accesstoken")) == 1 and not ops.asked("/search/")
    assert caplog.text.count("유럽 특허청 열쇠를 받지 않음") == 1
    assert not [s for s in (KEY, SECRET, BASIC[6:]) if s in caplog.text]


@pytest.mark.parametrize("answer", [httpx.Response(200, text="x"), httpx.Response(200, json={"access_token": "a\nb", "expires_in": "9"}), httpx.Response(503)])
def test_a_broken_token_answer(ops, answer):
    ops.tokens = [answer]
    assert "토큰을 받지 못함" in why(epo.search, ops.f, "a", 5).reason
    assert epo.search(ops.f, "a", 5)


# --- 한도 -------------------------------------------------------------------------

@pytest.mark.parametrize("light, gap", [("search=green:30", 2), ("search=yellow:15", 4), ("search=red:15", 8), ("search=green:5", 12)])
def test_the_pace_follows_the_light(ops, light, gap):
    ops.searches = [httpx.Response(404, text=NOTHING[1], headers={"X-Throttling-Control": f"busy (retrieval=green:100, {light})"})]
    epo.search(ops.f, "a", 5)
    epo.search(ops.f, "b", 5)
    a, b = [x[4] for x in ops.asked("/search/")]
    assert gap <= b - a < gap + 1


@pytest.mark.parametrize("later", ["", " Retry-After: 60000"])
def test_black_waits_for_the_next_minute(ops, web, later):
    ops.searches = [httpx.Response(403, headers={"X-Throttling-Control": "overloaded (retrieval=green:50, search=black:0)" + later})]
    assert why(epo.search, ops.f, "a", 5).limited
    at = web.clock.now
    assert epo.search(ops.f, "b", 5) and 59 <= web.clock.now - at <= 66


@pytest.mark.parametrize("answer, reason, rest", [
    (error(403, "403", **{"X-Rejection-Reason": "RegisteredQuotaPerWeek"}), "유럽 특허청의 한 주 몫을 다 써서 못 봄, 12-28 09:00부터 다시 됨", 4 * 86400),
    (error(403, "403", **{"X-Rejection-Reason": "IndividualQuotaPerHour"}), "유럽 특허청의 한 시간 몫을 다 써서 못 봄, 12-23 11:0", 3500),
    (error(403, "CLIENT.RobotDetected"), "유럽 특허청이 지금 열어 주지 않아 못 봄, 12-23 10:1", 500)])
def test_a_used_up_quota_is_told_and_not_knocked_on(ops, web, answer, reason, rest):
    ops.searches = [answer]
    first = why(epo.search, ops.f, "a", 5)
    assert first.reason.startswith(reason) and first.limited
    before = len(ops.seen)
    web.clock.now += rest
    assert why(epo.search, ops.f, "b", 5).reason == first.reason and len(ops.seen) == before
    web.clock.now += 5 * 86400
    assert epo.search(ops.f, "b", 5)


def test_stops_a_little_before_the_free_week_is_used_up(ops):
    ops.searches = [result(doc()), result(doc())]
    ops.searches[0].headers["X-RegisteredQuotaPerWeek-Used"] = "900006"
    ops.searches[1].headers["X-RegisteredQuotaPerWeek-Used"] = "3.9E9"
    assert epo.search(ops.f, "a", 5) and epo.search(ops.f, "b", 5)  # 받은 답은 쓴다
    assert "한 주 몫" in why(epo.search, ops.f, "c", 5).reason


# --- 조사에서 ----------------------------------------------------------------------

@pytest.fixture
def slot(ops, monkeypatch):
    def go(n=2):
        monkeypatch.setitem(fake.REPLIES, "search_queries", lambda _: {"queries": ["plant watering schedule"], "alias_no": -1, "alias_query": "", "purpose": ["plant", "watering"]})
        item = {"item_no": 7, "slot_id": n, "slot_name": "자리", "site_name": "곳", "look_for": "[범용] x", "link_url": None}
        return research_loop._search(engine_recipe.of_label("sd@repo"), item, {"want": "화분에 물 줄 날 알리기"}, [])
    return go


def sites(events, kind):
    return [(e["site"], e.get("reason")) if kind == "blocked" else e["site"] for e in events if e["kind"] == kind]


@pytest.mark.parametrize("n", [2, 10])
def test_every_field_is_searched_first(slot, n):
    events = slot(n)
    assert epo.SITE in sites(events, "search") and patents.SITE not in sites(events, "search") and not sites(events, "blocked")


def test_zero_goes_on_to_the_other_place_and_tells_the_range(slot, ops, web):
    ops.searches = [error(*NOTHING) for _ in range(3)]
    assert patents.SITE in sites(events := slot(), "search") and not sites(events, "blocked")
    ops.searches, web.patents = [error(*NOTHING) for _ in range(3)], []
    assert sites(slot(), "blocked") == [(epo.SITE, epo.ONLY_HERE)]


def test_a_used_up_week_is_left_as_not_seen(slot, ops, web):
    web.patents = []
    ops.searches = [error(403, "403", **{"X-Rejection-Reason": "RegisteredQuotaPerWeek"})]
    [(where, reason), other] = sites(slot(), "blocked")
    assert where == "ops.epo.org" and "한 주 몫" in reason and other == (patents.SITE, patents.ONLY_HERE)


# --- 새지 않음 ----------------------------------------------------------------------

@pytest.mark.parametrize("trouble", [False, True])
def test_nothing_secret_and_no_abstract_is_left(me, ops, db, caplog, monkeypatch, trouble):
    """조사 한 건을 끝까지 돌린 뒤 기록·화면·로그에 열쇠와 토큰과 요약 원문이 없다. 잘 될 때와 GitHub·특허청이 거절할 때."""
    github = "github_pat_secret-for-test"
    monkeypatch.setenv("FOGMAP_GITHUB_TOKEN", github)
    if trouble:
        ops.searches = [error(401, "x"), error(401, "x"), error(500, "x")]
        web = ops.f._client._transport.handler
        ops.f._client = httpx.Client(transport=httpx.MockTransport(
            lambda r: httpx.Response(401) if r.headers["host"] == "api.github.com" and "authorization" in r.headers else web(r)))
    with caplog.at_level(logging.DEBUG):
        n = start(me, 3)
        run(research_loop)
    shelf = me.get(f"/cases/{n}/shelf")
    if not trouble:
        noted = [i for i in shelf.json()["items"] if i["note"]]
        assert [i["name"] for i in noted] == ["INJECTION MOLDED MICROLENSES FOR OPTICAL INTERCONNECTS"] and noted[0]["note"] == patents.NOTE
    tables = every_row(db)
    kept = json.dumps(tables, default=str, ensure_ascii=False)
    assert "research_event" in tables and "plant" in kept
    for said in (kept, shelf.text, caplog.text, repr(settings.load())):
        assert not [s for s in (KEY, SECRET, TOKEN, BASIC[6:], github) if s in said]
        assert ABSTRACT not in said


def test_a_strange_key_is_put_aside_and_does_not_show(ops, monkeypatch, caplog):
    """붙여 넣다 줄바꿈이나 다른 글자가 섞인 열쇠. 보내지도 못하므로 열쇠 없이 이어 간다."""
    monkeypatch.setenv("FOGMAP_GITHUB_TOKEN", "github_pat_한글\n비밀")
    assert ops.f.get("https://api.github.com/repos/demo/x").status == 200 and scan._key_for("https://api.github.com/x") == {}
    assert ops.seen[-1][3] is None and caplog.text.count("GitHub 열쇠를 받지 않음") == 1 and "비밀" not in caplog.text
