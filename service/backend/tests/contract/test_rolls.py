"""무중단의 증거 (이슈 #662): 교체에서 잰 값, 교체를 넘어 이어진 조사, 이어서 잰 가용률."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest

from fogmap_web.auth.policy import Principal
from fogmap_web.db.connection import utc
from fogmap_web.modules.m15_release import rolls
from fogmap_web.worker import uptime_loop

CI = Principal("ci", 9, "operator")
UP, SEE = "/ops/pipeline/rolls", "/ops/rolls"
T0 = datetime(2026, 12, 29, 1, 0, 0, tzinfo=timezone.utc)
ROLL = {"source_key": "job-1", "kind": "deploy", "before_label": "0.1.47", "after_label": "0.1.48", "result": "deployed", "began_at": "2026-12-29T01:00:00.123+00:00",
        "ended_at": "2026-12-29T01:01:00.9+00:00", "total": 100, "failed": 0, "over_1s": 97}


def after(**kw):
    return T0 + timedelta(**kw)


@pytest.fixture
def ci(people, call):
    return call(CI)


@pytest.fixture
def ops(people, call):
    return call(people.operator)


# ---------- 교체 ----------

def test_a_roll_is_kept_once_and_shown_newest_first(ci, ops):
    first = ci.post(UP, ROLL)
    assert first.status_code == 201 and ci.post(UP, {**ROLL, "total": 5, "over_1s": 0}).json() == first.json()  # 같은 작업을 다시 돌림
    ci.post(UP, {**ROLL, "source_key": "job-2", "kind": "rollback", "result": "rolled_back", "back_s": 41, "began_at": "2026-12-29T02:00:00Z", "ended_at": "2026-12-29T02:00:50Z"})
    back, deploy = ops.get(SEE).json()["rolls"]
    assert (back["kind"], back["back_s"], deploy["back_s"]) == ("rollback", 41, None)
    assert (deploy["target"], deploy["before_label"], deploy["after_label"], deploy["total"], deploy["failed"], deploy["over_1s"]) == ("web", "0.1.47", "0.1.48", 100, 0, 97)


@pytest.mark.parametrize("wrong", [{"failed": 101}, {"over_1s": 101}, {"total": -1}, {"ended_at": "2026-12-29T00:59:00Z"}, {"result": "좋음"}, {"kind": "x"}, {"back_s": -1}, {"began_at": "2026-12-29T01:00:00"}])
def test_numbers_that_do_not_add_up_are_refused(ci, ops, wrong):
    assert ci.post(UP, {**ROLL, **wrong}).status_code == 422 and ops.get(SEE).json()["rolls"] == []


def test_only_the_pipeline_writes_and_only_operators_read(people, call):
    assert call(people.operator).post(UP, ROLL).status_code == 403
    assert call(people.user).get(SEE).status_code == 403 and call(CI).get(SEE).status_code == 403 and call(None).get(SEE).status_code == 401


# ---------- 조사 도중의 교체 ----------

def case(db, n, status, *times, done=None, fixed=T0 - timedelta(hours=1)):
    """조사 하나와 그 기록의 때. fixed: 범위안을 고정한 때, done: 묶음이 생긴 때(조사를 마침)"""
    with db.tx() as t:
        engine = t.scalar("SELECT engine_version_id FROM champion WHERE kind = 'engine'")
        t.insert("research_case", case_id=n, channel="web", owner_user_id=1, idea_text="x", status=status, irreversible=False, engine_version_id=engine, created_at=T0)
        t.insert("scope_plan", scope_id=n, case_id=n, **SCOPE, fixed_at=fixed)
        if done:
            t.insert("research_bundle", bundle_id=n, case_id=n, version_no=1, scope_id=n, engine_version_id=engine, seen_count=0, overlap_count=0, outside_count=0, created_at=done)
        for i, at in enumerate(times):
            t.insert("research_event", event_id=n * 100 + i, case_id=n, scope_id=n, event_kind="search", query_text="q", occurred_at=at)


SCOPE = {"version_no": 1, "status": "fixed", "stop_criterion": "x", "confidence_label": "verified", "approved_by_kind": "user"}


def test_research_that_goes_on_over_a_roll_is_counted(db, ci, ops):
    ci.post(UP, ROLL)                                                                     # 01:00:00 ~ 01:01:00
    case(db, 11, "shelf", after(seconds=-30), after(seconds=80), done=after(seconds=90))  # 이어져 마침
    case(db, 12, "researching", after(seconds=-5), after(minutes=5))                      # 이어지는 중
    case(db, 13, "researching", after(seconds=-5))                                        # 멈춤
    case(db, 14, "shelf", after(seconds=-60), after(seconds=20), done=after(seconds=25))  # 교체하는 사이에 마침
    case(db, 15, "shelf", after(minutes=5), done=after(minutes=6), fixed=after(minutes=4))  # 뒤에 시작
    case(db, 16, "researching", after(hours=-1), after(minutes=5))                        # 바로 앞에 돌고 있지 않았음
    case(db, 17, "aborted", after(seconds=-5), after(seconds=70))                         # 이어졌고 사람이 멈춤
    assert ops.get(SEE).json()["rolls"][0]["cases"] == {"went_on": 3, "finished": 1, "stuck": 1, "unsure": 1}


def test_a_case_is_not_called_stuck_before_ten_minutes(db, ci, ops, monkeypatch):
    ci.post(UP, ROLL)
    case(db, 13, "researching", after(seconds=-5))
    monkeypatch.setattr(rolls, "now", lambda: after(minutes=5))
    assert ops.get(SEE).json()["rolls"][0]["cases"] == {"went_on": 0, "finished": 0, "stuck": 0, "unsure": 1}


def test_research_that_ended_after_the_look_is_not_lost(db, ci, ops):
    """교체가 끝나고 11분 뒤에 마친 조사. '도는 조사 없음'이 되면 거짓"""
    ci.post(UP, ROLL)
    case(db, 18, "shelf", after(seconds=-5), after(minutes=12), done=after(minutes=12))
    assert ops.get(SEE).json()["rolls"][0]["cases"] == {"went_on": 0, "finished": 0, "stuck": 0, "unsure": 1}


@pytest.mark.parametrize("done, finished", [(dict(minutes=11), 1), (dict(minutes=11, seconds=1), 0), (dict(minutes=40), 0)])
def test_only_an_end_seen_within_ten_minutes_is_finished(db, ci, ops, done, finished):
    """보는 동안(교체가 끝난 01:01 부터 10분) 기록이 이어진 것은 모두 이어짐, 그 안에 마친 것만 마침"""
    ci.post(UP, ROLL)
    case(db, 19, "shelf", after(seconds=-5), after(minutes=5), done=after(**done))
    assert ops.get(SEE).json()["rolls"][0]["cases"] == {"went_on": 1, "finished": finished, "stuck": 0, "unsure": 0}


def test_research_that_was_over_before_the_roll_is_not_counted(db, ci, ops):
    """기록은 바로 앞까지 있지만 교체가 시작될 때는 이미 마친 것. 그 뒤에 사람이 고르거나 다시 조사해도 셈이 달라지지 않는다"""
    ci.post(UP, ROLL)
    case(db, 21, "shelf", after(seconds=-40), done=after(seconds=-30))
    case(db, 22, "selected", after(seconds=-40), after(minutes=3), done=T0)              # 시작한 그 초에 마침. 뒤의 기록은 사람이 고른 것
    case(db, 23, "extra_researching", after(seconds=-40), after(minutes=4), done=after(seconds=-30))
    with db.tx() as t:
        t.insert("scope_plan", scope_id=230, case_id=23, **{**SCOPE, "version_no": 2}, base_scope_id=23, fixed_at=after(minutes=3))
    assert ops.get(SEE).json()["rolls"][0]["cases"] == {"went_on": 0, "finished": 0, "stuck": 0, "unsure": 0}


def test_choosing_after_the_end_is_not_going_on(db, ci, ops):
    """교체하는 사이에 마쳤고, 뒤의 기록은 사람이 고른 것뿐"""
    ci.post(UP, ROLL)
    case(db, 24, "selected", after(seconds=-5), after(minutes=3), done=after(seconds=20))
    assert ops.get(SEE).json()["rolls"][0]["cases"] == {"went_on": 0, "finished": 0, "stuck": 0, "unsure": 1}


def test_a_second_search_in_the_same_case_is_its_own(db, ci, ops):
    """볼 곳을 더한 추가 조사 도중의 교체. 첫 조사의 묶음이 있어도 돌고 있던 것이다"""
    ci.post(UP, ROLL)
    case(db, 25, "extra_researching", after(seconds=-5), after(minutes=3), done=after(minutes=-30))
    with db.tx() as t:
        t.insert("scope_plan", scope_id=250, case_id=25, **{**SCOPE, "version_no": 2}, base_scope_id=25, fixed_at=after(minutes=-10))
    assert ops.get(SEE).json()["rolls"][0]["cases"] == {"went_on": 1, "finished": 0, "stuck": 0, "unsure": 0}


# ---------- 가용률 ----------

class Site:
    def __init__(self, *answers):
        self.answers, self.seen = list(answers), []

    def __call__(self, request):
        self.seen.append(str(request.url))
        got = self.answers.pop(0) if self.answers else 200
        if isinstance(got, Exception):
            raise got
        return httpx.Response(got)


@pytest.fixture
def tick(db, monkeypatch):
    """정한 때에 한 번 돈다"""
    monkeypatch.setenv("FOGMAP_PUBLIC_URL", "https://site.test/")

    def go(at, site):
        monkeypatch.setattr(rolls, "now", lambda: at)
        monkeypatch.setattr(uptime_loop, "transport", httpx.MockTransport(site))
        assert uptime_loop.run_once() is False
    return go


def test_the_site_is_asked_every_thirty_seconds_and_failures_are_kept(db, ci, ops, tick, monkeypatch):
    site = Site(200, 503, httpx.ConnectError("끊김"), 302)
    for s in (0, 10, 30, 60, 90):                       # 10초 뒤는 아직 차례가 아님
        tick(after(seconds=s), site)
    ci.post(UP, {**ROLL, "began_at": "2026-12-29T01:00:30Z"})
    ci.post(UP, {**ROLL, "source_key": "job-0", "began_at": "2026-12-28T01:00:30Z"})      # 재기 전의 교체
    assert site.seen == ["https://site.test/api/v1/health"] * 4
    got = read_as_of(ops, monkeypatch)
    assert (got["total"], got["failed"], got["gap_s"], got["rolls"]) == (4, 3, 0, 1)
    assert utc(got["last_failed_at"]) == after(seconds=90) and utc(got["since"]) == T0


def read_as_of(ops, monkeypatch):
    class Then(datetime):
        @classmethod
        def now(cls, tz=None):
            return after(hours=30)
    monkeypatch.setattr(rolls, "datetime", Then)
    return ops.get(SEE).json()["uptime"]


def test_time_that_was_not_measured_is_told(ops, tick, monkeypatch):
    """웹이 통째로 멈추면 재는 것도 멈춘다. 실패 0 만 보이면 거짓이 된다"""
    site = Site()
    for at in (T0, after(seconds=80), after(seconds=380), after(hours=23), after(hours=23, seconds=30)):      # 80초는 조금 늦은 것, 300초와 하루를 넘긴 사이는 빈 것
        tick(at, site)
    got = read_as_of(ops, monkeypatch)
    assert (got["total"], got["failed"], got["gap_s"]) == (5, 0, 300 + 23 * 3600 - 380)


@pytest.mark.parametrize("silent,gap", [(80, 0), (3600, 3600)])
def test_a_worker_that_stopped_is_told_when_read(ops, tick, monkeypatch, silent, gap):
    """api 는 살아 있고 재는 작업자만 멈춤. 다음에 잴 때까지 기다리지 않고 볼 때 셈"""
    tick(T0, Site())
    monkeypatch.setattr(rolls, "now", lambda: after(seconds=silent))
    assert read_as_of(ops, monkeypatch)["gap_s"] == gap


def test_a_measurement_cut_off_halfway_is_not_measured_time(ops, tick, monkeypatch):
    """부르는 도중 작업자가 죽음. 다음 작업자가 30초 뒤에 이어 재도 그 30초는 재지 못한 시간이다"""
    class Killed(BaseException):
        pass

    def die(_):
        raise Killed
    tick(T0, Site())
    with pytest.raises(Killed):
        tick(after(seconds=30), die)
    monkeypatch.setattr(rolls, "now", lambda: after(seconds=40))
    assert read_as_of(ops, monkeypatch)["gap_s"] == 0        # 아직 재는 중일 수 있다
    monkeypatch.setattr(rolls, "now", lambda: after(seconds=70))
    assert read_as_of(ops, monkeypatch)["gap_s"] == 40       # 다음 차례를 넘김. 볼 때 바로
    for s in (75, 105):
        tick(after(seconds=s), Site())
    got = read_as_of(ops, monkeypatch)
    assert (got["total"], got["failed"], got["gap_s"]) == (3, 0, 45)


def test_a_late_end_does_not_close_the_next_measurement(db, monkeypatch):
    """옛 작업자의 늦은 끝이 새 작업자의 '재는 중'을 지우면, 새 작업자가 죽어도 모른다"""
    with db.tx() as t:
        turns = []
        for s in (0, 30):
            monkeypatch.setattr(rolls, "now", lambda s=s: after(seconds=s))
            turns.append(rolls.take_turn(t))
        rolls.count(t, turns[0], True, False)
        assert t.scalar("SELECT asking FROM uptime_day")
        rolls.count(t, turns[1], True, False)
        assert not t.scalar("SELECT asking FROM uptime_day") and t.scalar("SELECT total FROM uptime_day") == 2


def test_measurements_around_midnight_are_kept_on_the_day_they_began(db, monkeypatch):
    """자정 앞에 시작한 재기가, 새 날의 재기가 시작한 뒤에 끝남. 끝나는 차례가 엇갈려도 제 날에 적히고 둘 다 닫힌다"""
    late = datetime(2026, 12, 29, 23, 59, 50, tzinfo=timezone.utc)
    with db.tx() as t:
        monkeypatch.setattr(rolls, "now", lambda: late)
        old = rolls.take_turn(t)
        monkeypatch.setattr(rolls, "now", lambda: late + timedelta(seconds=30))
        new = rolls.take_turn(t)
        rolls.count(t, new, True, False)
        monkeypatch.setattr(rolls, "now", lambda: late + timedelta(seconds=35))
        rolls.count(t, old, False, True)
        days = t.all("SELECT day_on, total, failed, over_1s, asking, last_failed_at FROM uptime_day ORDER BY day_on")
    assert [(d["day_on"], d["total"], d["failed"], d["over_1s"], bool(d["asking"]), d["last_failed_at"] is not None) for d in days] == [
        ("2026-12-29", 1, 1, 1, False, True), ("2026-12-30", 1, 0, 0, False, False)]


def test_two_workers_measure_once(db, tick, monkeypatch):
    """교체하는 동안 옛 작업자와 새 작업자가 함께 있다"""
    monkeypatch.setattr(rolls, "now", lambda: T0)
    with db.tx() as t:
        assert rolls.take_turn(t) and not rolls.take_turn(t)
    monkeypatch.setattr(rolls, "now", lambda: after(seconds=30))
    with db.tx() as t:
        assert rolls.take_turn(t) and not rolls.take_turn(t)


def test_two_workers_that_read_the_same_moment_measure_once(db, monkeypatch):
    """둘이 함께 읽고 나서 하나씩 적는다. 먼저 적은 쪽만 잰다"""
    monkeypatch.setattr(rolls, "now", lambda: T0)
    with db.tx() as t:
        rolls.take_turn(t)
        seen = t.one("SELECT day_on, last_at, asking FROM uptime_day")
        monkeypatch.setattr(rolls, "now", lambda: after(seconds=30))
        both = SimpleNamespace(one=lambda *_: seen, run=t.run, insert=t.insert)
        assert [rolls.take_turn(both), rolls.take_turn(both)] == [after(seconds=30), None]


def test_nothing_is_asked_without_an_address(db, ops, monkeypatch):
    monkeypatch.delenv("FOGMAP_PUBLIC_URL", raising=False)
    monkeypatch.setattr(uptime_loop, "transport", httpx.MockTransport(lambda _: pytest.fail("바깥을 부름")))
    uptime_loop.run_once()
    assert ops.get(SEE).json() == {"rolls": [], "uptime": None}


def test_slow_answers_are_counted_but_not_as_failures(ops, tick, monkeypatch):
    clock = iter([0.0, 1.4])
    monkeypatch.setattr(uptime_loop.time, "monotonic", lambda: next(clock, 9.0))
    tick(T0, Site())
    got = read_as_of(ops, monkeypatch)
    assert (got["total"], got["failed"], got["over_1s"]) == (1, 0, 1)
