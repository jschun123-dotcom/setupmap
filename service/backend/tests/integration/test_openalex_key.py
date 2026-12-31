"""OpenAlex 의 열쇠와 하루 몫 (결정 077. 근거는 integrations/sources/openalex_access.py)."""
import datetime
import logging
import threading

import httpx
import pytest

from fogmap_web import settings
from fogmap_web.integrations import engine_recipe
from fogmap_web.integrations.llm import fake
from fogmap_web.integrations.sources import Blocked, Stopped, openalex, polite
from fogmap_web.worker import research_loop

KEY = "openAlex" + "Dd4" * 6
HOST = "api.openalex.org"
WALL = datetime.datetime(2026, 12, 23, 10, 2, 30, tzinfo=polite.KST).timestamp()
WORK = "https://openalex.org/W1"


def full(reason, **head):
    return httpx.Response(429, json={"error": "x", "reason": reason}, headers={k.replace("_", "-"): str(v) for k, v in head.items()})


@pytest.fixture
def net(web, monkeypatch):
    """(가져오기, 곳과 열쇠 머리말과 주소들, 먼저 줄 답들)."""
    seen, answers = [], []

    def go(r):
        seen.append((r.headers["host"], r.headers.get("authorization"), str(r.url)))
        if r.headers["host"] == HOST and "search=" in str(r.url) and answers:
            return answers.pop(0)
        return web(r)
    monkeypatch.setenv("FOGMAP_OPENALEX_KEY", KEY)
    f = web.fetcher()
    f._client, began = httpx.Client(transport=httpx.MockTransport(go)), web.clock.now
    f._wall = lambda: WALL + web.clock.now - began
    return f, seen, answers


def searches(seen):
    return [key for host, key, url in seen if host == HOST and "search=" in url]


def test_the_key_goes_only_to_openalex_and_only_in_the_header(net, web):
    f, seen, answers = net
    web.pages["https://moved.example.org/x"] = httpx.Response(200, text="x")
    answers.append(httpx.Response(302, headers={"location": "https://moved.example.org/x"}))
    f.get(f"https://{HOST}/works?search=a")  # 옮겨진 곳으로는 따라가지 않는다
    openalex.search(f, "plant", 5)
    for url in (f"http://{HOST}/works", f"https://{HOST}.example.org/x", "https://openalex.org/W1", "https://api.github.com/repos/demo/x"):
        f.get(url)
    assert {host for host, key, _ in seen if key} == {HOST} and searches(seen) == [f"Bearer {KEY}"] * 2
    assert ("moved.example.org", None) in {(h, k) for h, k, _ in seen}
    assert [k for h, k, u in seen if h == HOST and u.startswith("http://")] and not [k for h, k, u in seen if u.startswith("http://") and k]
    assert not any(KEY in url for _, _, url in seen)


def test_a_refused_key_is_put_aside(net, caplog):
    f, seen, answers = net
    answers.append(httpx.Response(401))
    with caplog.at_level(logging.DEBUG):
        assert openalex.search(f, "plant", 5) and openalex.search(f, "other", 5)
    assert searches(seen) == [f"Bearer {KEY}", None, None]
    assert caplog.text.count("OpenAlex 열쇠를 받지 않음") == 1 and KEY not in caplog.text


@pytest.mark.parametrize("key", ["", "한글\n열쇠"])
def test_without_a_usable_key_it_asks_as_before(net, monkeypatch, key):
    f, seen, _ = net
    monkeypatch.setenv("FOGMAP_OPENALEX_KEY", key)
    assert openalex.search(f, "plant", 5) and {k for _, k, _ in seen} == {None}


def test_the_key_never_shows(net):
    assert settings.load().openalex_key == KEY and KEY not in repr(settings.load())


@pytest.mark.parametrize("reason", ["first_dollar", "requests_per_second", "처음 보는 까닭"])
def test_a_short_rest_is_waited_out(net, web, reason):
    f, seen, answers = net
    answers += [full(reason, retry_after=40), full(reason, retry_after=2)]
    before = web.clock.now
    assert openalex.search(f, "plant", 5)
    assert 42 <= web.clock.now - before < 50 and len(searches(seen)) == 3


def test_rests_add_up_to_five_minutes_in_an_hour(net, web):
    f, seen, answers = net
    answers += [full("first_dollar", retry_after=200), full("first_dollar", retry_after=100), full("first_dollar", retry_after=60)]
    with pytest.raises(Blocked) as e:
        openalex.search(f, "plant", 5)
    assert e.value.limited and e.value.reason == "논문 목록이 잠시 쉬라고 해서 못 봄, 12-23 10:09부터 다시 됨"
    asked = len(seen)
    with pytest.raises(Blocked):
        openalex.search(f, "other", 5)
    assert len(seen) == asked  # 쉬라는 동안 두드리지 않는다
    web.clock.now += 3600
    answers.append(full("first_dollar", retry_after=200))
    assert openalex.search(f, "plant", 5)  # 한 시간이 지나면 다시 5분


def test_a_spent_day_stops_at_once_and_says_when(net, web):
    f, seen, answers = net
    answers.append(full("daily_budget", retry_after=61200, x_ratelimit_reset=61200, x_ratelimit_remaining=0))
    before = web.clock.now
    with pytest.raises(Blocked) as e:
        openalex.search(f, "plant", 5)
    assert (e.value.kind, e.value.reason) == ("blocked_rate", "논문 목록의 하루 몫을 다 써서 못 봄, 12-24 03:03부터 다시 됨")
    with pytest.raises(Blocked):
        openalex.search(f, "other", 5)
    assert len(searches(seen)) == 1 and web.clock.now - before < 5
    assert openalex.read(f, WORK)  # 번호로 읽기는 무료라 계속 됨
    web.clock.now += 61201
    assert openalex.search(f, "plant", 5)


def test_a_short_time_to_the_new_day_is_not_waited(net, web):
    f, seen, answers = net
    answers.append(full("daily_budget", x_ratelimit_reset=30))
    with pytest.raises(Blocked) as e:
        openalex.search(f, "plant", 5)
    assert "하루 몫" in e.value.reason and len(searches(seen)) == 1


def test_an_unclear_refusal_rests_ten_minutes(net, web):
    f, seen, answers = net
    answers.append(httpx.Response(429, text="<html>", headers={"retry-after": "Wed, 23 Dec 2026 10:00:00 GMT"}))
    with pytest.raises(Blocked) as e:
        openalex.search(f, "plant", 5)
    assert e.value.reason == "요청 속도 제한에 걸림"


def test_other_sites_are_not_held_up_and_a_stop_ends_the_rest(net, web):
    f, _, answers = net
    answers.append(full("first_dollar", retry_after=200))
    free = []

    class Stop:
        def wait(self, seconds):
            if seconds > 100:  # 쉬는 동안 다른 스레드가 물을 수 있나
                t = threading.Thread(target=lambda: free.append(f._one_at_a_time.acquire(timeout=1)))
                t.start()
                t.join()
                return True
            return web.clock.wait(seconds)
    f._stop = Stop()
    with pytest.raises(Stopped):
        openalex.search(f, "plant", 5)
    assert free == [True]


def test_the_research_leaves_the_spent_day_as_not_seen_and_goes_on(net, monkeypatch):
    f, _, answers = net
    answers += [full("daily_budget", retry_after=61200) for _ in range(5)]
    monkeypatch.setattr(research_loop, "fetcher", f)
    monkeypatch.setitem(fake.REPLIES, "search_queries", lambda _: {"queries": ["plant watering schedule"], "alias_no": -1, "alias_query": "", "purpose": ["plant", "watering"]})
    item = {"item_no": 7, "slot_id": 2, "slot_name": "자리", "site_name": "곳", "look_for": "[범용] x", "link_url": None}
    events = research_loop._search(engine_recipe.of_label("sd@repo"), item, {"want": "화분에 물 줄 날 알리기"}, [])
    assert [(e["site"], e["reason"]) for e in events if e["kind"] == "blocked"] == [(HOST, "논문 목록의 하루 몫을 다 써서 못 봄, 12-24 03:03부터 다시 됨")]
    assert "europepmc.org" in {e["site"] for e in events if e["kind"] == "collect"}
