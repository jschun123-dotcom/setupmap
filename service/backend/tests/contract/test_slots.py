"""찾는 자리의 묶음 (결정 096·132, 이슈 #439·#540). 새 조사는 열여덟, 앞의 조사는 그때의 열넷이나 열둘 그대로. 자리의 수를 바꾸는 곳은 slot_set 하나."""
import pytest

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.modules.m03_scope import field_places, slots
from fogmap_web.modules.m03_scope.draft import STAGE_OF
from fogmap_web.modules.m10_setups import picks

N = 900000000
FULL = {"want": "화분에 물 줄 날 알리기", "situation": "가", "outcome": "나", "who_where": "다", "scope_when": "라", "have": "마", "cannot": "바"}
OLD = ["평가지표·기준선", "꼭 알아야 할 개념", "데이터", "진행 방법론·표준", "알고리즘·모델·연구 방법", "다른 분야의 같은 원리·비AI 해결책",
       "라이브러리", "사전학습 모델", "스킬·MCP", "비슷한 서비스·선례", "인프라", "라이선스·비용·보안"]
NEW = ["평가지표·기준선", "꼭 알아야 할 개념", "데이터", "일하는 방식", "알고리즘·모델·연구 방법", "다른 분야의 같은 원리·비AI 해결책", "표준과 파일 형식",
       "라이브러리", "사전학습 모델", "스킬·MCP", "아키텍처", "비슷한 서비스·선례", "인프라", "도는 바탕", "바깥 서비스", "설정과 비밀값의 이름", "남겨 둘 곳", "라이선스·비용·보안"]
UNDER = ["도는 바탕", "바깥 서비스", "설정과 비밀값의 이름", "남겨 둘 곳"]  # 인프라의 아래 항목 16~19
FOURTEEN = [s for s in NEW if s not in UNDER]


@pytest.fixture
def me(db, people, call):
    return call(people.user)


def names(client, n):
    return [s["slot"] for s in client.get(f"/cases/{n}/shelf").json()["slots"]]


def case_of_fourteen(client, database):
    """묶음 3 이 아직 없던 때에 만든 조사."""
    with database.tx() as t:
        kept = t.all("SELECT * FROM slot_set WHERE set_no = 3")
        t.run("DELETE FROM slot_set WHERE set_no = 3")
    n = new_case(client)
    with database.tx() as t:
        for row in kept:
            t.insert("slot_set", **row)
    return n


def new_case(client):
    return client.post("/cases", FULL).json()["case_id"]


def test_a_new_case_has_eighteen(me, db):
    n = new_case(me)
    assert names(me, n) == NEW
    with db.read() as r:
        assert r.scalar("SELECT set_no FROM case_slot_set WHERE case_id = %s", n) == 3
        assert {s["slot_id"] for s in r.all("SELECT slot_id FROM scope_slot")} == set(range(2, 20))


def test_a_case_from_when_there_were_fourteen_keeps_them(me, db):
    """앞의 조사 기록: 묶음 2 로 만든 조사는 새 묶음이 들어온 뒤에도, 초안을 다시 만들어도 열넷이다."""
    n = case_of_fourteen(me, db)
    assert names(me, n) == FOURTEEN
    assert me.put(f"/cases/{n}/inputs/cannot", {"value": "사"}).status_code == 200
    assert names(me, n) == FOURTEEN and not {i["slot"] for i in me.get(f"/cases/{n}/scope").json()["items"]} & set(UNDER)
    assert names(me, new_case(me)) == NEW


def test_the_four_are_under_infra(db):
    """위가 비면 열둘이던 옛 판이 저도 모르게 쓴다."""
    with db.read() as r:
        assert r.all("SELECT slot_name, parent_slot_id FROM taxonomy_slot WHERE slot_id BETWEEN 16 AND 19 ORDER BY slot_id") == [{"slot_name": s, "parent_slot_id": 8} for s in UNDER]


def test_an_old_case_keeps_its_twelve(demo, call):
    """시연 조사는 묶음을 적기 전의 것이다. 적힌 줄이 없으면 옛 열둘이고, 후보도 옛 이름으로 보인다."""
    client = call(Principal("session", N + 1))
    with demo.read() as r:
        assert r.scalar("SELECT COUNT(*) FROM case_slot_set") == 0
        assert [s["slot_name"] for s in slots.of(r, N + 3)][0] == "진행 방법론·표준" and len(slots.of(r, N + 3)) == 12
    assert names(client, N + 3) == OLD


def listed_in_reasons(database, n):
    """설계 파일과 고른 이유 문서(m10_setups/picks.py)가 적는 자리."""
    with database.read() as r:
        return picks.split(r, n, [], set(), {}, {})["slots"]


def test_the_reasons_of_a_new_case_list_its_eighteen(me, db):
    """다른 묶음의 자리를 '아직 고른 것 없음'으로 적지 않는다."""
    assert listed_in_reasons(db, new_case(me)) == NEW


def test_the_reasons_of_an_old_case_list_its_twelve(demo):
    assert listed_in_reasons(demo, N + 3) == OLD


def test_more_research_on_an_old_case_uses_the_old_name(demo, call, monkeypatch):
    client = call(Principal("session", N + 1))
    given = []
    real = REPLIES["extra_places"]
    monkeypatch.setitem(REPLIES, "extra_places", lambda data: given.append(data["slots"]) or real(data))
    made = client.post(f"/cases/{N + 3}/extra-scope", {"targets": ["진행 방법론·표준: 이 목적에 쓸 만한 것"]})
    assert made.status_code == 201 and made.json()["scope"]["items"][-1]["slot"] == "진행 방법론·표준"
    assert [s["slot_id"] for s in given[0]] == list(range(1, 13))
    assert names(client, N + 3) == OLD  # 추가 조사를 해도 묶음은 그대로


def test_the_number_of_slots_changes_in_one_place(me, db):
    """slot_set 에 줄만 더하면 새 조사의 자리가 바뀌고, 앞의 조사는 그대로다."""
    before = new_case(me)
    with db.tx() as t:
        for show, slot in enumerate((4, 13, 5), 1):
            t.insert("slot_set", set_no=4, slot_id=slot, show_no=show)
    after = new_case(me)
    assert names(me, after) == ["데이터", "아키텍처", "라이브러리"] and names(me, before) == NEW
    plan = me.get(f"/cases/{after}/scope").json()
    assert {i["slot"] for i in plan["items"]} == {"데이터", "아키텍처", "라이브러리"}


def test_every_slot_has_a_stage(db):
    with db.read() as r:
        assert set(STAGE_OF) == {s["slot_id"] for s in r.all("SELECT slot_id FROM taxonomy_slot")}


@pytest.mark.parametrize("slot, wanted, home", [(1, {2, 14, 15}, 14), (14, {1, 2}, 1), (15, {1, 2}, 1), (15, {14, 15}, 15), (13, {1, 2}, 13), (1, {1, 14}, 1),
                                                (17, {2, 8, 14}, 8), (19, {1, 8}, 8), (16, {8, 16}, 16), (18, {2, 4}, 18)])
def test_a_number_from_another_set(slot, wanted, home):
    assert slots.home(slot, wanted) == home


def test_known_places_reach_both_kinds_of_cases():
    """볼 곳 목록의 자리 번호가 어느 묶음의 것이든 일하는 방식의 볼 곳은 옛 조사와 새 조사 모두에 있다."""
    old, new = field_places.general(set(range(1, 13))), field_places.general(set(range(2, 20)))
    assert {p["slot_id"] for p in old} == set(range(1, 13)) and 14 in {p["slot_id"] for p in new} and 1 not in {p["slot_id"] for p in new}
    assert "Scrum 안내서" in {p["site_name"] for p in old if p["slot_id"] == 1} & {p["site_name"] for p in new if p["slot_id"] == 14}
