"""기기 토큰(이슈 #607)의 계약: 로그인 없이 받되 읽을 차례만 되고, 한도와 폐기가 듣고, 물은 글이 남지 않는다."""
import apikit
import pytest
from apikit import Caller

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import judge_client
from fogmap_web.modules.m01_accounts import devices

ASK = {"purpose": "비밀스러운 목적 8841", "candidates": [{"name": "비밀후보 8841"}, {"name": "b"}]}


@pytest.fixture
def web(db, monkeypatch):
    monkeypatch.setattr(judge_client, "rank", lambda purpose, cands, kind="rank": [{"index": i, "confidence": 0.5} for i in range(len(cands))])
    caller = Caller(None)
    yield caller
    caller.close()


def limit(db, **values):
    with db.tx() as t:
        for key, value in values.items():
            t.run("UPDATE service_setting SET setting_value = %s WHERE setting_key = %s", value if value is None else str(value), f"device.{key}")


def made(web, address=None):
    return web.post("/agent/devices", headers={"X-Forwarded-For": f"{address}, 10.0.0.7"} if address else {})


def bearer(r):
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_a_stranger_gets_a_token_that_only_asks_for_the_order(web):
    head = bearer(made(web))
    r = web.post("/agent/rank", ASK, headers=head)
    assert r.status_code == 200 and len(r.json()["order"]) == 2
    others = [(m, p) for m, p in apikit.implemented() if (m, p) in apikit.operations() and (m, p) != ("post", "/agent/rank")
              and apikit.operations()[m, p]["x-auth"]["principal"] != ["none"]]
    assert len(others) > 60
    for method, path in others:
        url = apikit.re.sub(r"\{[^}]+\}", "1", path)
        assert web.http.request(method.upper(), apikit.PREFIX + url, headers=head, json={}).status_code == 401, (method, path)
    assert web.http.post(apikit.PREFIX + "/mcp", headers=head, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code in (401, 403)


def test_what_was_asked_is_kept_nowhere(web, db):
    r = made(web, "203.0.114.9")
    assert web.post("/agent/rank", ASK, headers=bearer(r)).status_code == 200
    with db.read() as t:
        tables = [x["name"] for x in t.all("SELECT name FROM sqlite_master WHERE type = 'table'")] if t.kind == "sqlite" else ["device_token", "judge_call_stat"]
        everything = "".join(str(t.all(f"SELECT * FROM {name}")) for name in tables)
    assert "8841" not in everything and r.json()["token"] not in everything and "203.0.114.9" not in everything


def test_limits_of_making(web, db):
    limit(db, per_address=2, per_day=3)
    assert [made(web, a).status_code for a in ("8.8.8.8", "8.8.8.8", "8.8.8.8", "8.8.4.4", "8.8.4.5")] == [201, 201, 429, 201, 429]


def test_an_unknown_address_is_held_only_by_the_day(web, db):
    """중계가 주소를 넘기지 않으면 모두가 한 주소로 보인다. 그때 주소 한도로 막으면 모두가 막힌다."""
    limit(db, per_address=1, per_day=3)
    assert [made(web).status_code for _ in range(4)] == [201, 201, 201, 429]


def test_limits_of_asking(web, db):
    limit(db, calls_each=2, calls_all=3)
    a, b = bearer(made(web)), bearer(made(web))
    ask = lambda head: web.post("/agent/rank", ASK, headers=head)  # noqa: E731
    got = [ask(h) for h in (a, a, a, b, b)]
    assert [r.status_code for r in got] == [200, 200, 429, 200, 429] and got[2].json()["code"] == "device_limit"


def test_the_day_passes(web, db, monkeypatch):
    limit(db, calls_each=1, per_day=1)
    head = bearer(made(web, "8.8.8.8"))
    assert [web.post("/agent/rank", ASK, headers=head).status_code for _ in range(2)] == [200, 429]
    monkeypatch.setattr(devices, "_day", lambda: "2099-01-01")
    assert web.post("/agent/rank", ASK, headers=head).status_code == 200 and made(web, "8.8.8.8").status_code == 201
    with db.read() as t:
        assert t.scalar("SELECT COUNT(*) FROM device_token WHERE made_from IS NOT NULL") == 1      # 앞날의 것은 지움


def test_zero_stops_it_and_empty_does_not_open_it(web, db):
    head = bearer(made(web))
    limit(db, calls_all=0, per_day=0)
    assert web.post("/agent/rank", ASK, headers=head).status_code == 429 and made(web).status_code == 429
    limit(db, calls_all=None)
    with db.read() as t:
        assert devices.limits(t)["device.calls_all"] == 2000


def test_an_operator_sees_numbers_and_revokes(web, db, call, people):
    head = bearer(made(web, "8.8.8.8"))
    web.post("/agent/rank", ASK, headers=head)
    seen = call(people.operator).get("/ops/devices").json()
    assert (seen["devices"], seen["made_today"], seen["used_today"], seen["calls_today"]) == (1, 1, 1, 1)
    assert call(people.operator).delete(f"/ops/devices/{seen['most_used'][0]['device_id']}").status_code == 204
    assert web.post("/agent/rank", ASK, headers=head).status_code == 401
    assert call(people.operator).get("/ops/devices").json()["devices"] == 0


def test_a_login_token_has_no_device_limit(db, call, monkeypatch):
    monkeypatch.setattr(judge_client, "rank", lambda *a, **k: [{"index": 0, "confidence": 0.5}])
    limit(db, calls_all=0)
    assert call(Principal("agent", 1, token_id=1)).post("/agent/rank", {"purpose": "p", "candidates": [{"name": "a"}]}).status_code == 200


def test_another_site_cannot_make_tokens_from_a_browser(web):
    assert web.http.post(apikit.PREFIX + "/agent/devices", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403


@pytest.mark.parametrize("header, want", [(None, None), ("", None), ("10.0.0.1", None), ("8.8.8.8, 10.0.0.1", "8.8.8.8"), ("1.1.1.1, 8.8.8.8, 127.0.0.1", "8.8.8.8"),
                                          ("아무 말, 8.8.8.8", "8.8.8.8"), ("2001:4860:4860:1:2:3:4:5", "2001:4860:4860:1::/64")])
def test_address(header, want):
    assert devices.address_of(header) == want
