"""조사 전에 묻는 수준과 사용 난이도 (결정 078): 묻기, 볼 곳과 고르는 말, 뒤에서 재기, 서가의 차례, 옛 조사."""
import json

import httpx
import pytest
from research_kit import one, run, start

from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.integrations.sources import Blocked
from fogmap_web.layers import fit
from fogmap_web.modules.m02_cases import level
from fogmap_web.modules.m08_shelf import load
from fogmap_web.worker import extra_loop, load_loop, research_loop

IDEA = {"want": "화분에 물 줄 날 알리기"}
HEAVY = {"size_mb": 3100, "part_count": 78, "gpu": "needed"}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setitem(load_loop._state, "not_before", 0.0)
    monkeypatch.setattr(load_loop, "_failed", {})


@pytest.fixture
def told(monkeypatch):
    """단계 → 언어 모델이 받은 지시문들."""
    from fogmap_web.integrations.llm import fake
    got, real = {}, fake.FakeProvider.ask

    def ask(self, task, instruction, *rest, **kw):
        got.setdefault(task, []).append(instruction)
        return real(self, task, instruction, *rest, **kw)
    monkeypatch.setattr(fake.FakeProvider, "ask", ask)
    return got


def shelf(me, n):
    return me.get(f"/cases/{n}/shelf").json()


def by_id(got):
    return {i["candidate_id"]: i for i in got["items"]}


def put(db, candidate, **facts):
    with db.tx() as t:
        load.save(t, candidate, facts)


def forget(db, n):
    """수준을 묻기 전의 조사."""
    with db.tx() as t:
        t.run("DELETE FROM case_level WHERE case_id = %s", n)


def two_picked(me, db, monkeypatch):
    """한 자리에서 둘을 고른 조사: (번호, 앞의 것, 뒤의 것)."""
    real = REPLIES["judge_candidates"]

    def both(data):
        got = real(data)
        for j in got["candidates"]:
            j |= {"label": "use", "picked": True, "confidence": 0.9}
        return got
    monkeypatch.setitem(REPLIES, "judge_candidates", both)
    n = start(me)
    run(research_loop)
    items = [i for i in shelf(me, n)["items"] if i["selected"]]
    slot = next(s for s in {i["slot"] for i in items} if sum(i["slot"] == s for i in items) > 1)
    here = [i["candidate_id"] for i in items if i["slot"] == slot]
    return n, here[0], here[1:]


# --- 묻기 ------------------------------------------------------------------

def test_not_choosing_is_a_guess_that_can_be_changed(me, told):
    n = me.post("/cases", IDEA).json()["case_id"]
    assert me.get(f"/cases/{n}").json()["level"] == {"level": "light", "source": "guess"}
    assert me.put(f"/cases/{n}/level", {"level": "expert"}).json() == {"level": "expert", "source": "human"}
    assert me.get(f"/cases/{n}").json()["level"] == {"level": "expert", "source": "human"}
    assert me.put(f"/cases/{n}/level", {"level": "hard"}).status_code == 422
    assert me.post("/cases", {**IDEA, "level": "service"}).json()["level"] == {"level": "service", "source": "human"}


def test_changing_it_before_the_scope_is_fixed_draws_the_places_again(me, told):
    n = me.post("/cases", {**{f: "자세히" for f in ("situation", "outcome", "who_where", "scope_when", "have", "cannot")}, **IDEA}).json()["case_id"]
    assert len(told["scope_draft"]) == 1 and told["scope_draft"][0].endswith(level.PLACES["light"])
    me.put(f"/cases/{n}/level", {"level": "expert"})
    assert len(told["scope_draft"]) == 2 and told["scope_draft"][1].endswith(level.PLACES["expert"]) and level.PLACES["light"] not in told["scope_draft"][1]
    me.put(f"/cases/{n}/level", {"level": "expert"})  # 같은 것을 다시 고르면 다시 묻지 않는다
    assert len(told["scope_draft"]) == 2
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": 1, "included": False}]})
    me.put(f"/cases/{n}/level", {"level": "light"})  # 사람이 고친 범위안은 건드리지 않는다
    assert len(told["scope_draft"]) == 2


def test_the_choice_is_told_when_picking_but_nothing_changes_without_it(me, db, told):
    n = start(me)
    run(research_loop)
    assert told["judge_candidates"] and all(t.endswith(level.PICKS["light"]) for t in told["judge_candidates"])
    told.clear()
    forget(db, m := start(me))
    run(research_loop)
    assert not any(s in t for t in told["judge_candidates"] for s in level.PICKS.values()) and n != m


def test_only_places_and_picks_are_told(me):
    from fogmap_web.integrations import engine_recipe
    plain = engine_recipe._load(engine_recipe.BASE.parent)
    assert level.tuned(plain, None) is plain
    for name in level.TEXT:
        tuned = level.tuned(plain, {"level": name})
        changed = {k for k, v in tuned.prompts.model_dump().items() if v != getattr(plain.prompts, k)} | {k for k, v in tuned.split.model_dump().items() if v != plain.split.model_dump()[k]}
        assert changed == {"scope", "judge", "scope_slot", "scope_pick", "judge_pick"}


def test_someone_else_cannot_change_it(me, people, call):
    n = me.post("/cases", IDEA).json()["case_id"]
    assert call(people.other).put(f"/cases/{n}/level", {"level": "expert"}).status_code == 404


# --- 차례 ------------------------------------------------------------------

def test_a_hard_one_goes_to_the_back_and_stays_choosable(me, db, monkeypatch):
    n, hard, others = two_picked(me, db, monkeypatch)
    before = shelf(me, n)
    put(db, hard, **HEAVY)
    got = shelf(me, n)
    item, slot = by_id(got)[hard], by_id(before)[hard]["slot"]
    here = [i["candidate_id"] for i in got["items"] if i["slot"] == slot]
    assert (item["selected"], item["put_back"], item["load"]["over"]) == (False, True, ["size", "gpu"]) and here[-1] == hard
    assert item["against"] == "'체험·발표용'과 안 맞음: 설치가 크고 그래픽카드가 꼭 필요함"
    assert {i["candidate_id"] for i in got["items"]} == {i["candidate_id"] for i in before["items"]}  # 빼지 않는다
    assert [i["slot"] for i in got["items"]] == [i["slot"] for i in before["items"]]
    summary = next(c for c in me.get("/cases").json() if c["case_id"] == n)
    assert summary["result"]["picked"] == sum(i["selected"] for i in got["items"])  # 목록의 수도 같다
    said = next(i for i in me.get(f"/cases/{n}/flow").json()["items"] if i["candidate_id"] == hard)
    assert (said["outcome"], said["reason"]) == ("not_selected", item["against"])
    assert me.put(f"/cases/{n}/selection", {"candidate_ids": [hard]}).json()["candidate_ids"] == [hard]
    assert me.post(f"/cases/{n}/selection/confirm").status_code == 200
    assert me.put(f"/cases/{n}/level", {"level": "service"}).status_code == 200  # 확정한 선택은 그대로
    assert shelf(me, n)["selection"]["candidate_ids"] == [hard]


def test_when_nothing_else_is_there_it_stays_picked_with_the_reason(me, db, monkeypatch):
    n, hard, others = two_picked(me, db, monkeypatch)
    for c in (hard, *others):
        put(db, c, **HEAVY)
    items = by_id(shelf(me, n))
    assert all(items[c]["selected"] and not items[c]["put_back"] and items[c]["against"] for c in (hard, *others))


def test_the_same_find_is_in_front_at_the_expert_level(me, db, monkeypatch):
    n, hard, _ = two_picked(me, db, monkeypatch)
    before = [i["candidate_id"] for i in shelf(me, n)["items"]]
    put(db, hard, **HEAVY)
    assert [i["candidate_id"] for i in shelf(me, n)["items"]] != before
    me.put(f"/cases/{n}/level", {"level": "expert"})
    got = shelf(me, n)
    assert [i["candidate_id"] for i in got["items"]] == before and by_id(got)[hard]["selected"] and by_id(got)[hard]["load"]["over"] == []


def test_an_old_case_keeps_its_order_until_a_level_is_set(me, db, monkeypatch):
    n, hard, _ = two_picked(me, db, monkeypatch)
    forget(db, n)
    put(db, hard, **HEAVY)
    got = shelf(me, n)
    assert (got["level"], got["load_filling"]) == (None, False) and all(i["load"] is None and not i["put_back"] for i in got["items"])
    assert load_loop.run_once() is False and one(db, "SELECT COUNT(*) FROM candidate_load") == 1  # 정하지 않은 조사는 재지도 않는다
    events = one(db, "SELECT COUNT(*) FROM research_event WHERE case_id = %s", n)
    me.put(f"/cases/{n}/level", {"level": "light"})
    assert by_id(shelf(me, n))[hard]["put_back"] and shelf(me, n)["load_filling"]
    run(research_loop), run(extra_loop)
    assert one(db, "SELECT COUNT(*) FROM research_event WHERE case_id = %s", n) == events  # 다시 조사하지 않는다


# --- 재기 ------------------------------------------------------------------

def fill(limit=80):
    for _ in range(limit):
        assert load_loop.run_once() is False


def test_everything_read_is_measured_afterwards(me, db):
    n = start(me)
    run(research_loop)
    got = shelf(me, n)
    assert got["load_filling"] and all(i["load"] is None for i in got["items"])  # 조사 시간은 늘지 않는다
    fill()
    got = shelf(me, n)
    assert got["load_filling"] is False and all((i["load"] is not None) == i["has_evidence"] for i in got["items"])
    paper = next(i for i in got["items"] if i["load"] and "openalex" in me.get(f"/candidates/{i['candidate_id']}/trace").json()["page_url"])
    assert paper["load"] == {"size_mb": None, "part_count": None, "gpu": None, "access_need": None, "over": []} and paper["against"] is None


def test_what_cannot_be_reached_is_tried_again_then_left_unknown(me, db, monkeypatch):
    n = start(me)
    run(research_loop)
    monkeypatch.setattr(load_loop, "measure", lambda *_: (_ for _ in ()).throw(load_loop.NotReached("x")))
    fill(5)
    assert one(db, "SELECT COUNT(*) FROM candidate_load") == 0  # 쉬는 동안 두드리지 않는다
    load_loop._state["not_before"] = 0.0
    load_loop.run_once()
    assert one(db, "SELECT COUNT(*) FROM candidate_load WHERE size_mb IS NULL") == 1


def test_a_package_is_counted_from_nothing(web, monkeypatch):
    pages = {"star-kit": {"info": {"version": "1.0", "requires_dist": ["httpx"], "description": "Reads star tables.", "classifiers": []}, "releases": {
        "1.0": [{"filename": "star_kit-1.0-py3-none-any.whl", "size": 6_000_000, "packagetype": "bdist_wheel", "upload_time_iso_8601": "2020-01-01T00:00:00Z"}]}},
        "httpx": {"info": {"version": "1.0", "requires_dist": []}, "releases": {"1.0": [{"filename": "httpx-1.0-py3-none-any.whl", "size": 1_000_000, "packagetype": "bdist_wheel"}]}}}

    def fetch(url, method="GET"):
        name = url.removeprefix("https://pypi.org/pypi/").split("/")[0]
        if name not in pages:
            raise OSError("없음")
        return json.dumps(pages[name])
    monkeypatch.setattr(fit, "fetch", fetch)
    web.pypi["star-kit"] = {}
    ask = lambda: load_loop.measure(research_loop.fetcher, ["https://github.com/a/star-kit", "https://pypi.org/project/star-kit/"])  # noqa: E731
    assert ask() == {"size_mb": 7, "part_count": 1, "gpu": "none", "access_need": "none", "upkeep": "stopped", "license_name": None}
    del pages["httpx"]  # 하나라도 못 찾으면 더한 값이 작아지므로 모름
    assert (ask()["size_mb"], ask()["part_count"], ask()["gpu"]) == (None, None, None)
    pages.clear()
    with pytest.raises(load_loop.NotReached):
        ask()


def test_models_data_and_repositories(web, monkeypatch):
    raw = "https://raw.githubusercontent.com/a/b/HEAD/README.md"
    web.pages["https://huggingface.co/api/models/demo/leaf?blobs=true"] = httpx.Response(200, json={"id": "demo/leaf", "gated": False, "siblings": [
        {"rfilename": "model.safetensors", "size": 100_000_000}, {"rfilename": "pytorch_model.bin", "size": 100_000_000}]})
    web.pages["https://huggingface.co/api/datasets/demo/pots?expand%5B%5D=gated&expand%5B%5D=usedStorage"] = httpx.Response(200, json={"id": "demo/pots", "gated": "manual", "usedStorage": 900_000_000})
    web.pages[raw] = httpx.Response(200, text="# b\n\nRequires an NVIDIA GPU.\n\nYou need an API key.")
    web.pages["https://api.github.com/repos/a/b"] = httpx.Response(200, json={"full_name": "a/b", "archived": True, "pushed_at": "2026-12-01T00:00:00Z"})
    ask = lambda url: load_loop.measure(research_loop.fetcher, [url])  # noqa: E731
    research_loop.fetcher.min_interval = 1.0
    leaf, pots, repo = ask("https://huggingface.co/demo/leaf"), ask("https://huggingface.co/datasets/demo/pots"), ask("https://github.com/a/b")
    assert (leaf["size_mb"], leaf["access_need"], leaf.get("part_count")) == (100, "none", None)
    assert (pots["size_mb"], pots["access_need"]) == (900, "needed")
    assert (repo["gpu"], repo["access_need"], repo["upkeep"], repo.get("size_mb")) == ("needed", "needed", "stopped", None)
    monkeypatch.setattr(research_loop.fetcher, "left", lambda url: load_loop.API_SPARE - 1)
    asked = len(web.asked)
    assert ask("https://github.com/a/b")["upkeep"] is None and not any("api.github.com" in u for u, _ in web.asked[asked:])  # 조사 몫을 남긴다


def test_a_page_that_is_gone_is_unknown_but_a_block_is_tried_again(web, monkeypatch):
    def refuse(gone):
        def ask(*_):
            raise Blocked("blocked_rate", "x", "github.com", gone=gone)
        monkeypatch.setattr(load_loop.github, "content", ask)
    refuse(True)
    assert load_loop.measure(research_loop.fetcher, ["https://github.com/a/b"]) == {}
    refuse(False)
    with pytest.raises(load_loop.NotReached):
        load_loop.measure(research_loop.fetcher, ["https://github.com/a/b"])


# --- 에이전트 입구 -----------------------------------------------------------

def test_an_agent_that_does_not_say_is_not_guessed(me, db):
    from fogmap_web.modules.m02_cases import agent
    with db.tx() as t:
        t.insert("agent_token", token_id=77, user_id=1, token_hash="x" * 64, label="시험", kind="agent", created_at=db.now())
    quiet = agent.start(1, 77, IDEA)
    said = agent.start(1, 77, IDEA, wanted_level="expert")
    assert (quiet["level"], quiet["level_text"], said["level"], said["level_text"]) == (None, level.NOT_CHOSEN, "expert", "전문가나 연구 수준")
    assert one(db, "SELECT COUNT(*) FROM case_level WHERE case_id = %s", quiet["job_id"]) == 0
    assert one(db, "SELECT level FROM case_level WHERE case_id = %s", said["job_id"]) == "expert"
