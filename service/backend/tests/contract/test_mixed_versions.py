"""배포하는 동안과 되돌린 뒤: 자리가 열둘이던 옛 판과 지금 판이 같은 DB 를 쓴다 (결정 096, 이슈 #439, PR #453 검토 1의 3번).

옛 판의 코드는 고칠 수 없다. 그래서 옛 판이 자리를 읽던 문장(2d3f338f 의 m03_scope/service.py slots)과 쓰던 버릇(묶음을 적지 않음)을
여기에 그대로 옮겨 두고, 그 손을 거친 조사를 지금 판이 맞게 읽는지 본다.
"""
import dbkit
import pytest
from test_slots import FOURTEEN, FULL, NEW, OLD, UNDER, case_of_fourteen, names, new_case

from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.modules.m02_cases import service
from fogmap_web.modules.m03_scope import slots

IDEA = {"want": FULL["want"]}
OLD_READS = "SELECT slot_id, slot_name FROM taxonomy_slot WHERE parent_slot_id IS NULL ORDER BY slot_id"


@pytest.fixture
def me(db, people, call):
    return call(people.user)


@pytest.fixture
def old(monkeypatch):
    """with 안에서는 옛 판이다."""
    class Old:
        def __enter__(self):
            self.patch = monkeypatch.context()
            m = self.patch.__enter__()
            m.setattr(slots, "of", lambda db, case_id=None: db.all(OLD_READS))
            m.setattr(slots, "to_draft", lambda db, case_id=None, kinds=(): db.all(OLD_READS))
            m.setattr(slots, "shown", lambda db, case_id: db.all(OLD_READS), raising=False)
            m.setattr(slots, "keep", lambda db, case_id: None)
            m.setattr(slots, "home", lambda slot_id, wanted: slot_id)

        def __exit__(self, *why):
            self.patch.__exit__(*why)
    return Old()


def set_no(db, n):
    with db.read() as r:
        return slots.set_of(r, n)


def on(plan):
    return {i["slot"] for i in plan["items"] if i["included"]}


def draft_again(client, n, word):
    """구상을 고치면 초안을 다시 만든다."""
    assert client.put(f"/cases/{n}/inputs/cannot", {"value": word}).status_code == 200


def answer_all(client, n):
    """남은 물음에 모두 답한다. 마지막 답에서 초안을 만든다."""
    for q in client.get(f"/cases/{n}").json()["clarify"]:
        client.post(f"/cases/{n}/clarify/{q['question_id']}", {"accept_suggested": True})


def test_the_old_version_still_sees_twelve(db):
    with db.read() as r:
        assert [s["slot_id"] for s in r.all(OLD_READS)] == list(range(1, 13))


def test_a_case_made_by_the_old_version_reads_as_twelve(me, db, old):
    with old:
        n = new_case(me)
    assert set_no(db, n) == 1 and names(me, n) == OLD
    assert on(me.get(f"/cases/{n}/scope").json()) <= set(OLD)
    assert names(me, new_case(me)) == NEW  # 그 뒤의 새 조사는 열여덟


def test_a_draft_made_over_by_the_old_version_reads_as_what_it_is(me, db, old):
    """되돌린 사이 옛 판이 열여덟짜리 초안을 열둘로 다시 만들었다. 적힌 묶음은 3 그대로지만 범위안은 열둘이다."""
    n = new_case(me)
    with old:
        draft_again(me, n, "사")
    assert on(me.get(f"/cases/{n}/scope").json()) <= set(OLD)
    assert set_no(db, n) == 1 and names(me, n) == OLD
    draft_again(me, n, "아")  # 지금 판이 이어 만들어도 도중에 바뀌지 않는다
    assert set_no(db, n) == 1 and on(me.get(f"/cases/{n}/scope").json()) <= set(OLD)


def test_turning_a_slot_off_does_not_change_the_set(me, db, old):
    """열둘로 다시 만든 초안에서 사람이 진행 방법론을 끄더라도 열둘이다. 열여덟짜리에서 새 자리들을 꺼도 열여덟이다."""
    made_over, new = new_case(me), new_case(me)
    with old:
        draft_again(me, made_over, "사")
    for n, off in ((made_over, {"진행 방법론·표준"}), (new, {"일하는 방식", "아키텍처", "표준과 파일 형식", *UNDER})):
        items = me.get(f"/cases/{n}/scope").json()["items"]
        me.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": False} for i in items if i["slot"] in off and i["included"]]})
    assert (set_no(db, made_over), set_no(db, new)) == (1, 3)
    assert names(me, made_over) == OLD and names(me, new) == NEW


def test_a_place_the_old_version_added_is_not_hidden(me, db, old):
    """열여덟짜리 조사에 옛 판으로 1번 자리의 볼 곳을 더했다. 묶음은 그대로이고, 1번도 목록에 보인다."""
    n = new_case(me)
    assert me.post(f"/cases/{n}/scope/approve").status_code == 200
    with db.tx() as t:
        t.run("UPDATE research_case SET status = 'shelf' WHERE case_id = %s", n)
    with old:
        made = me.post(f"/cases/{n}/extra-scope", {"targets": ["진행 방법론·표준: 스크럼"]})
    assert made.status_code == 201
    assert set_no(db, n) == 3 and sorted(names(me, n)) == sorted([*NEW, "진행 방법론·표준"])


def test_a_slot_the_old_version_could_not_draft_is_drafted_again(me, db, old, people, monkeypatch):
    """옛 화면의 조직 겹쳐 보기에는 새 자리도 빈 자리로 보인다. 옛 판에 맡기면 항목 없는 범위안이 생긴다. 열면 그 자리로 다시 만든다."""
    def link(t, case_id):
        t.insert("org_gap_request", gap_request_id=t.next_id("org_gap_request"), org_id=org, member_id=people.user.user_id,
                 slot_id=slots.ARCHITECTURE, case_id=case_id, created_at=service.now())
    with db.tx() as t:
        org = t.next_id("organization")
        t.insert("organization", org_id=org, org_name="시험 조직")
        t.insert("org_member", org_id=org, user_id=people.user.user_id, member_role="member")
    real = REPLIES["scope_draft"]
    with old, monkeypatch.context() as m:  # 옛 판은 자리를 하나도 주지 못해, 모델이 무엇을 답하든 모두 버린다
        m.setitem(REPLIES, "scope_draft", lambda data: real({**data, "slots": [{"slot_id": 10, "flow_stage": "verify"}]}) if not data["slots"] else real(data))
        n = service.create(people.user.user_id, IDEA, channel="org_gap", org_id=org, only_slot=slots.ARCHITECTURE, link=link)
    plan = me.get(f"/cases/{n}/scope").json()
    assert {i["slot"] for i in plan["items"]} == {"아키텍처"} and set_no(db, n) == 2


def test_a_case_without_a_draft_follows_whoever_drafts_it(me, db, old):
    """물음에 답하기 전이면 범위안이 없다. 옛 판이 만들기 시작한 조사도 지금 판이 초안을 만들면 열여덟, 그 반대는 열둘."""
    with old:
        a = me.post("/cases", IDEA).json()["case_id"]
    b = me.post("/cases", IDEA).json()["case_id"]
    answer_all(me, a)
    with old:
        answer_all(me, b)
    assert (set_no(db, a), set_no(db, b)) == (3, 1) and names(me, a) == NEW and names(me, b) == OLD


# --- 열넷이던 판(웹 0.1.25 까지)과 섞일 때 (결정 132, 이슈 #540). 그 판은 묶음을 DB 에서 읽지만 새 넷의 뜻, 찾을 곳, 단계를 모른다


@pytest.fixture
def before_four(monkeypatch):
    """새 넷을 모르던 판의 표들."""
    from fogmap_web.modules.m03_scope import draft
    from fogmap_web.worker import placing, research_loop
    for table in (slots.MEANS, draft.STAGE_OF, placing.KEEPS, research_loop.SOURCES):
        for n in slots.UNDER_INFRA:
            monkeypatch.delitem(table, n)
    monkeypatch.setattr(slots, "UNDER_INFRA", frozenset())


def test_a_case_made_by_the_fourteen_version_during_a_rollout(me, db, before_four, monkeypatch):
    """새 묶음이 들어온 DB 에서 열넷이던 판이 조사를 만들면 열여덟로 적히고, 지금 판이 이어도 같은 조사다. 단계는 지금 판의 것으로 보인다."""
    n = new_case(me)
    assert set_no(db, n) == 3 and sorted(names(me, n)) == sorted(NEW)
    monkeypatch.undo()
    assert set_no(db, n) == 3 and names(me, n) == NEW


def test_applying_the_older_files_again_keeps_the_new_slots(me, db):
    """옛 파드가 다시 뜨면 제 마이그레이션(0040, 0041, 0045, 0046)을 다시 돌린다. 새 묶음과 자리의 번호표가 그대로여야 한다."""
    old_case, n = case_of_fourteen(me, db), new_case(me)
    apply = dbkit.dbapply
    want = "SELECT set_no, slot_id, show_no FROM slot_set ORDER BY set_no, show_no", "SELECT * FROM taxonomy_slot ORDER BY slot_id", \
        "SELECT * FROM slot_type_fit ORDER BY slot_id, type_key", "SELECT next_val FROM id_sequence WHERE seq_name = 'taxonomy_slot'"
    with db.read() as r:
        before = [r.all(q) for q in want]
    with db.tx() as t:
        for name in ("0040_slot_sets.sql", "0041_project_types.sql", "0045_infra_slots.sql", "0046_more_project_types.sql"):
            for stmt in apply.split_sql((apply.DB_DIR / "migrations" / name).read_text(encoding="utf-8")):
                t.run(stmt)
    with db.read() as r:
        assert [r.all(q) for q in want] == before and before[3] == [{"next_val": 24}]
    assert names(me, n) == NEW and names(me, old_case) == FOURTEEN
