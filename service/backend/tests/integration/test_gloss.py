"""영어 이름 밑의 우리말 한 줄: 조사가 끝난 뒤 뒤에서 채우고, 옛 조사는 [우리말로 보기] (m08_shelf/gloss, worker/gloss_loop)."""
import datetime
import json

import pytest
from research_kit import one, rows, run, start

from fogmap_web.integrations import llm
from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.modules.m08_shelf import gloss
from fogmap_web.worker import gloss_loop, research_loop

KO = "연습용으로 적은 우리말 풀이"


@pytest.fixture
def asked(monkeypatch):
    """모델이 받은 것들. 답은 answer 를 바꿔 정한다."""
    class Asked(list):
        answer = staticmethod(lambda i: KO)
    got = Asked()

    def reply(data):
        got.append(data)
        return {"items": [{"n": i["n"], "ko": ko} for i in data["items"] if (ko := got.answer(i)) is not None]}
    monkeypatch.setitem(REPLIES, "name_gloss", reply)
    monkeypatch.setattr(gloss_loop, "_full", set())
    monkeypatch.setitem(gloss_loop._state, "not_before", 0.0)
    return got


def add(db, case_id, count, slot=2, at=700, name="Lunar crater paper {}", url="https://openalex.org/W{}"):
    """읽지도 고르지도 않은 후보들."""
    scope = one(db, "SELECT MAX(scope_id) FROM scope_plan WHERE case_id = %s", case_id)
    with db.tx() as t:
        for n in range(at, at + count):
            t.insert("candidate", candidate_id=n, case_id=case_id, slot_id=slot, first_scope_id=scope, cand_name=name.format(chr(65 + n % 26) * (n - at + 2)),
                     origin="search", generality="general", item_key=f"k{n}", created_at=db.now())
            t.insert("research_event", event_id=90000 + n, case_id=case_id, scope_id=scope, candidate_id=n, event_kind="collect",
                     page_url=url.format(n), site="openalex.org", title_line="x", occurred_at=db.now())
            t.insert("research_event", event_id=95000 + n, case_id=case_id, scope_id=scope, candidate_id=n, event_kind="discard", reason="읽지 않음", occurred_at=db.now())


def shelf(me, n):
    return me.get(f"/cases/{n}/shelf").json()


def names(asked):
    return [i["name"] for d in asked for i in d["items"]]


def fill(limit=60):
    """더 채울 것이 없을 때까지. 돌린 횟수가 아니라 상한만 본다."""
    for _ in range(limit):
        assert gloss_loop.run_once() is False  # 묶음 사이에 쉰다


def test_research_asks_nothing_and_everything_is_filled_afterwards(me, db, asked):
    n = start(me)
    add(db, n, 14)
    run(research_loop)
    got = shelf(me, n)
    assert not asked and got["gloss_left"] > 14 and got["gloss_filling"] is True  # 조사 시간은 늘지 않고 서가는 이미 열림
    first = {i["name"] for i in got["items"] if i["selected"]}
    gloss_loop.run_once()
    assert len(asked) == 1 and len(asked[0]["items"]) <= gloss.BATCH and {i["name"] for i in asked[0]["items"]} & first
    fill()
    got = shelf(me, n)
    assert (got["gloss_left"], got["gloss_filling"]) == (0, False)
    assert all(i["gloss"] == KO for i in got["items"] if i["name"].startswith("Lunar"))  # 고르지 않고 읽지도 않은 것까지
    count = len(asked)
    fill(3)
    assert len(asked) == count and "화분" not in json.dumps([dict(d) for d in asked], ensure_ascii=False)  # 구상은 넘기지 않는다


def test_the_rest_waits_while_research_is_running_but_what_was_picked_does_not(me, db, asked):
    n = start(me)
    add(db, n, 14)
    run(research_loop)
    start(me)  # 다른 조사가 돌기 시작함
    fill()
    left = [i for i in shelf(me, n)["items"] if not i["gloss"] and i["name"].startswith("Lunar")]
    assert asked and left and not any(i["selected"] or i["has_evidence"] for i in left)
    run(research_loop)
    fill()
    assert shelf(me, n)["gloss_left"] == 0


def test_an_old_case_waits_for_the_button(me, db, asked):
    n = start(me)
    run(research_loop)
    with db.tx() as t:
        t.run("UPDATE research_bundle SET created_at = %s", db.now() - gloss.FRESH - datetime.timedelta(minutes=1))
    fill(5)
    got = shelf(me, n)
    assert not asked and got["gloss_left"] > 0 and got["gloss_filling"] is False
    while me.post(f"/cases/{n}/gloss").json()["left"]:
        pass
    assert shelf(me, n)["gloss_left"] == 0


def test_a_model_that_is_down_is_left_alone_for_a_while(me, db, asked, monkeypatch):
    n = start(me)
    run(research_loop)
    calls = []

    def down(batch):
        calls.append(1)
        raise llm.LlmError()
    with monkeypatch.context() as m:
        m.setattr(gloss, "make", down)
        fill(5)
    assert calls == [1] and shelf(me, n)["gloss_left"] > 0
    monkeypatch.setitem(gloss_loop._state, "not_before", 0.0)
    fill()
    assert shelf(me, n)["gloss_left"] == 0


def test_a_case_that_used_its_share_is_not_filled(me, db, asked):
    n = start(me)
    run(research_loop)
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = '1' WHERE setting_key = 'llm.case_token_max'")
    fill(3)
    assert not asked and shelf(me, n)["gloss_filling"] is False


def test_the_button_makes_the_rest_and_the_same_name_is_not_asked_again(me, db, asked):
    n = start(me)
    add(db, n, 23)
    before, lefts = shelf(me, n)["gloss_left"], []
    assert before == 23
    while not lefts or lefts[-1]:
        lefts.append(me.post(f"/cases/{n}/gloss").json()["left"])
    assert lefts == [13, 3, 0]
    assert shelf(me, n)["gloss_left"] == 0 and all(i["gloss"] == KO for i in shelf(me, n)["items"])
    assert sorted(names(asked)) == sorted(set(names(asked)))
    assert one(db, "SELECT calls FROM llm_usage WHERE case_id = %s AND task = 'name_gloss'", n) == 3
    # 다른 조사의 같은 이름
    again = start(me)
    add(db, again, 23, at=800)
    count = len(asked)
    with db.tx() as t:
        for old, new in zip(range(700, 723), range(800, 823)):
            t.run("UPDATE candidate SET cand_name = %s WHERE candidate_id = %s", one(db, "SELECT cand_name FROM candidate WHERE candidate_id = %s", old), new)
    assert shelf(me, again)["gloss_left"] == 0 and len(asked) == count


def test_a_bad_answer_is_asked_twice_and_then_only_the_name_stays(me, db, asked):
    asked.answer = lambda i: "없던 숫자 777 이 든 풀이"
    n = start(me)
    add(db, n, 2)
    assert me.post(f"/cases/{n}/gloss").json() == {"left": 2} and me.post(f"/cases/{n}/gloss").json() == {"left": 0}
    assert len(asked) == 2 and me.post(f"/cases/{n}/gloss").json() == {"left": 0} and len(asked) == 2
    got = shelf(me, n)
    assert got["gloss_left"] == 0 and [i["gloss"] for i in got["items"]] == [None, None]


def test_a_missing_answer_does_not_spoil_the_others(me, db, asked):
    asked.answer = lambda i: None if i["n"] == 1 else KO
    n = start(me)
    add(db, n, 3)
    assert me.post(f"/cases/{n}/gloss").json() == {"left": 1}
    assert [i["gloss"] for i in shelf(me, n)["items"]] == [None, KO, KO]


def test_the_same_tool_name_from_another_place_is_another_thing(me, db, asked):
    n = start(me)
    add(db, n, 1, slot=5, name="utils", url="https://github.com/a{}/utils")
    add(db, n, 1, slot=5, at=750, name="utils", url="https://github.com/b{}/utils")
    with db.tx() as t:
        t.run("UPDATE research_event SET title_line = 'a/utils - Plot star maps quickly' WHERE candidate_id = 700")
        t.run("UPDATE research_event SET title_line = 'b/utils - Water plants on time' WHERE candidate_id = 750")
    me.post(f"/cases/{n}/gloss")
    assert [i["line"] for i in asked[0]["items"]] == ["Plot star maps quickly", "Water plants on time"]
    assert one(db, "SELECT COUNT(*) FROM name_gloss") == 2


def test_not_saved_stops_instead_of_going_round(me, db, asked, monkeypatch):
    n = start(me)
    add(db, n, 2)
    monkeypatch.setattr(gloss, "_put", lambda rows: False)
    assert me.post(f"/cases/{n}/gloss").status_code == 409


def test_the_limit_of_a_case_holds(me, db, asked):
    n = start(me)
    add(db, n, 2)
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = '1' WHERE setting_key = 'llm.case_token_max'")
    assert me.post(f"/cases/{n}/gloss").status_code == 409 and not asked


def test_someone_elses_case_is_not_found(me, db, people, call, asked):
    n = start(me)
    add(db, n, 2)
    assert call(people.other).post(f"/cases/{n}/gloss").status_code == 404 and not asked


def test_downloads_carry_it_once_marked(me, db, asked):
    import io
    import zipfile

    n = start(me)
    run(research_loop)
    fill()
    with zipfile.ZipFile(io.BytesIO(me.get(f"/cases/{n}/handoff").content)) as z:
        files = {f: z.read(f).decode() for f in z.namelist()}
    chosen = next(t for f, t in files.items() if f.endswith("고른것.md"))
    made = json.loads(next(t for f, t in files.items() if f.endswith(".json")))
    assert KO in chosen and chosen.count("저절로 만든 풀이") == 1
    assert any(c["gloss"] == KO for c in made["chosen"])


def test_the_setup_guide_puts_it_under_the_name():
    from fogmap_web.modules.m10_setups import guide

    part = {"candidate_id": 1, "cand_name": "Astropy", "slot_name": "라이브러리", "grade": "required", "reason": "좌표를 셈함", "package": None, "scan": None,
            "source_url": None, "conflict_warning": None}
    setup = {"version_no": 1, "case_id": 2}
    plain, ours = (guide.text(setup, [part], glosses=g) for g in (None, {1: "천문 자료를 다루는 도구"}))
    assert "### Astropy\n\n천문 자료를 다루는 도구\n\n- 자리" in ours and ours.count(guide.GLOSS_NOTE) == 1
    assert "### Astropy\n\n- 자리" in plain and guide.GLOSS_NOTE not in plain and plain == guide.text(setup, [part], glosses={9: "다른 것"})
