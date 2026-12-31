"""시험용 요청 보내기 (이슈 #675). 수업의 '평소 손님 20명'과 '새 장비 손님 20명' 단추. 판정 모델만 가짜다."""
import random
import threading
import time
from datetime import timedelta

import pytest
from test_drift import DATA, MODEL, ask, judge  # noqa: F401

from fogmap_web.api import ops_more
from fogmap_web.db.connection import Db
from fogmap_web.integrations import judge_client
from fogmap_web.modules.m05_judging import drift
from fogmap_web.modules.m15_release import service, watch
from fogmap_web.modules.m18_training import practice
from fogmap_web.worker import alarm_loop


@pytest.fixture
def table(db, judge):  # noqa: F811
    """연구 40편(space 25, bio 15). 저마다 쓴 것 다섯과 쓴 기록 없는 것 스무 개. 0번 연구는 지워 달라고 한 것"""
    with db.tx() as t:
        t.insert("training_table", table_no=1, data_hash="h", version_no=None, base_rows=1, row_count=1000, study_count=40, exam_count=0, features="[]", state="ready", parts=1, rows_erased=0, made_at=db.now())
        n = 0
        for study in range(40):
            t.insert("training_table_study", table_no=1, study_no=study, purpose=f"목적 {study}", domain="space" if study < 25 else "bio", month="2024-01", repo="r", fold=0, source_key="s", goal_key="g", erased=int(study == 0))
            for i in range(26):
                n += 1
                t.insert("training_table_row", table_no=1, row_no=n, study_no=study, item_name=f"{'use' if i < 5 else 'unclear'} {study}-{i}", kind="package", label=int(i < 5), role="record" if i == 25 else "taught", features="[]")
        t.insert("training_table", table_no=2, data_hash="h", version_no=None, base_rows=1, row_count=1, study_count=1, exam_count=0, features="[]", state="loading", parts=0, rows_erased=0, made_at=db.now())
        # 학습 때의 답. 평소 요청은 제 것 하나와 남의 것 열아홉(그 가운데 다섯에 하나쯤이 use)이라 이쯤 나온다
        drift.save_base(t, 5, {"model_version": MODEL, "data_hash": DATA, "answers": {"use": 25, "unclear": 75, "irrelevant": 0, "unsure": 0}})


@pytest.fixture
def ops(call, people, table):
    client = call(people.operator)
    client.send = lambda kind: client.post("/ops/drift/practice", {"kind": kind})
    client.look = lambda: client.get("/ops/drift").json()
    return client


def test_calm_then_leaning_then_calm_on_stage(db, ops):
    """무대의 차례: 아직 모름 → 정상 → 위험(경보 켜짐) → 정상(경보 꺼짐). 실제 요청의 수는 그대로다."""
    assert ops.look()["state"] == "unknown" and ops.look()["practice"] is None
    calm = ops.send("calm").json()
    assert (calm["practice"]["state"], calm["practice"]["answers"], calm["practice"]["requests"]) == ("normal", 200, 10) and calm["watch"]["alarms"] == []
    bad = ops.send("leaning").json()
    assert bad["practice"]["state"] == "danger" and bad["practice"]["answers"] >= 100 and bad["practice"]["sent_by"]
    [alarm] = bad["watch"]["alarms"]  # 1분을 기다리지 않고 보내자마자
    assert (alarm["signal"], alarm["practice"], alarm["limit"], alarm["off_at"]) == ("drift", True, 0.25, None) and alarm["on_value"] == bad["practice"]["psi"]
    [alarm] = ops.send("calm").json()["watch"]["alarms"]
    assert alarm["off_at"] and alarm["off_value"] < 0.25
    got = ops.look()
    assert (got["state"], got["answers"], got["requests"]) == ("unknown", 0, 0) and not any(s["on"] for s in got["watch"]["signals"])
    with db.read() as t:
        assert [t.scalar(f"SELECT COUNT(*) FROM {x}") for x in ("judge_answer_day", "judge_score_day", "training_run", "ops_action")] == [0] * 4
        assert [(r["action_kind"], r["actor_user_id"] is not None) for r in t.all("SELECT * FROM watch_practice ORDER BY practice_no")] == [("calm", True), ("leaning", True), ("calm", True)]


def test_a_real_alarm_and_a_practice_alarm_are_told_apart(db, ops):
    ask(100, 0, 0)
    alarm_loop.run_once()
    ops.send("leaning")
    ops.send("calm")
    got = ops.look()
    assert [(a["practice"], a["off_at"] is None) for a in got["watch"]["alarms"]] == [(True, False), (False, True)]
    assert next(s for s in got["watch"]["signals"] if s["signal"] == "drift")["on"] and got["state"] == "danger" and got["practice"]["state"] == "normal"


def test_the_practice_view_ends_by_itself(db, ops):
    ops.send("leaning")
    with db.tx() as t:
        t.run("UPDATE watch_practice SET acted_at = %s", db.now() - drift.PRACTICE_FOR - timedelta(seconds=1))
    alarm_loop.run_once()
    got = ops.look()
    assert got["practice"] is None and got["watch"]["alarms"][0]["off_at"] and got["watch"]["alarms"][0]["off_value"] is None


def test_another_model_starts_without_practice(db, ops):
    ops.send("leaning")
    with db.tx() as t:
        t.insert("engine_version", engine_version_id=6, kind="judge_model", version_label="judge@2", status="promoted", irreversible=False, created_at=db.now())
        service.set_champion(t, "judge_model", 6)
    alarm_loop.run_once()
    got = ops.look()
    assert got["practice"] is None and got["watch"]["alarms"][0]["off_at"]


def goes_to_another(db):
    """판 6 을 배포함"""
    with db.tx() as t:
        if t.scalar("SELECT COUNT(*) FROM engine_version WHERE engine_version_id = 6") == 0:
            t.insert("engine_version", engine_version_id=6, kind="judge_model", version_label="judge@2", status="promoted", irreversible=False, base_version_id=5, created_at=db.now())
        service.set_champion(t, "judge_model", 6)
        service.act(t, 6, "promote", None, '{"mlflow_alias_version": "2"}')


def comes_back(db):
    """판 6 에서 판 5 로 되돌림"""
    with db.tx() as t:
        service.notify(t, "rollback_needed", "시험", 6)
        service.rolled_back(t, 6, service.begin(t, 6, "rollback")["lock_holder"], "watch")
        assert service.champion_id(t, "judge_model") == 5


@pytest.mark.parametrize("loop_sees_the_other", [True, False])
def test_the_old_practice_does_not_return_with_the_model(db, ops, monkeypatch, loop_sees_the_other):
    """A 에서 시험 → B 로 배포 → A 로 되돌림. 모두 같은 초에 일어나도, 가운데의 B 를 주기 작업이 보지 못했어도 앞의 시험과 경보는 끝난 것이다."""
    now = db.now()
    for module in (drift, service, watch):
        monkeypatch.setattr(module, "now", lambda: now)
    with db.tx() as t:  # 판 5 도 앞서 배포된 것이다
        service.act(t, 5, "promote", None, '{"mlflow_alias_version": "1"}')
    ops.send("leaning")
    goes_to_another(db)
    if loop_sees_the_other:
        alarm_loop.run_once()
    comes_back(db)
    for _ in range(2):
        alarm_loop.run_once()
    got = ops.look()
    [alarm] = got["watch"]["alarms"]
    assert got["practice"] is None and alarm["off_at"] and alarm["off_value"] is None
    again = ops.send("leaning").json()  # 돌아온 뒤 새로 보낸 것은 보인다
    assert again["practice"]["state"] == "danger" and [a["off_at"] is None for a in again["watch"]["alarms"]] == [True, False]


def test_what_did_not_switch_the_model_does_not_end_the_practice(db, ops, people):
    """누르기만 한 되돌리기, 하지 못하고 끝난 되돌리기, 누르기만 한 배포"""
    ops.send("leaning")
    with db.tx() as t:
        service.act(t, 5, "promote", people.operator.user_id, "누름")
        service.act(t, 5, "manual_rollback", people.operator.user_id, "시험", 5)
        assert drift.practice(t)
        service.refuse_rollback(t, 5, "이미지가 없음")
    assert ops.look()["practice"]["state"] == "danger"


def only(db, studies):
    """쓸 수 있는 연구를 이만큼만"""
    with db.tx() as t:
        t.run("UPDATE training_table_study SET erased = 1 WHERE study_no > %s", studies)


@pytest.mark.parametrize("studies", [1, 5, 9])
def test_too_few_studies_for_a_calm_run_is_said_and_nothing_is_sent(db, ops, monkeypatch, studies):
    only(db, studies)
    monkeypatch.setattr(judge_client, "rank_by", lambda *a, **k: pytest.fail("보내면 안 됨"))
    r = ops.send("calm")
    made = 20 * studies if studies > 1 else 1  # 연구가 하나면 남의 것이 없다
    assert r.status_code == 409 and f"200건이 있어야 하는데 {made}건만" in r.json()["message"] and ops.look()["practice"] is None


def test_ten_studies_are_just_enough(db, ops):
    only(db, 10)
    got = ops.send("calm").json()["practice"]
    assert (got["requests"], got["answers"]) == (10, 200)


def test_a_leaning_run_is_full_or_not_sent(db, ops):
    only(db, 19)  # 한 연구가 쓴 것이 다섯이라 95건
    r = ops.send("leaning")
    assert r.status_code == 409 and "100건이 있어야 하는데 95건만" in r.json()["message"]
    only(db, 0)
    with db.tx() as t:
        t.run("UPDATE training_table_study SET erased = 0 WHERE study_no BETWEEN 1 AND 20")
    assert ops.send("leaning").json()["practice"]["answers"] == 100


def test_what_is_asked(db, table):
    with db.read() as t:
        for seed in range(5):
            calm, leaning = (practice.pick(t, kind, random.Random(seed)) for kind in ("calm", "leaning"))
            for purpose, asked in calm:  # 목적 하나에 제 것 하나와 남의 것 열아홉
                own = [c for c in asked if c["name"].split()[1].split("-")[0] == purpose.split()[1]]
                assert len(asked) == 20 and len(own) == 1 and own[0]["name"].startswith("use")
            fields = {"space" if int(p.split()[1]) < 25 else "bio" for p, _ in leaning}
            assert len(fields) == 1 and all(c["name"].startswith("use") for _, asked in leaning for c in asked)
            assert "목적 0" not in [p for p, _ in calm + leaning] and not [c for _, a in calm + leaning for c in a if c["name"].split()[1].startswith("0-") or c["name"].endswith("-25")]
        assert practice.pick(t, "calm") != practice.pick(t, "calm")


def test_without_the_table_it_says_where_to_look(db, ops):
    with db.tx() as t:
        t.run("UPDATE training_table SET state = 'loading'")
    r = ops.send("calm")
    assert r.status_code == 409 and "데이터 변화 화면" in r.json()["message"]


def test_a_silent_model_leaves_nothing_half_done(db, ops, monkeypatch):
    real, count = judge_client.rank_by, []

    def dies(*a, **k):
        count.append(1)
        if len(count) == 3:
            raise judge_client.JudgeDown()
        return real(*a, **k)
    monkeypatch.setattr(judge_client, "rank_by", dies)
    assert ops.send("calm").status_code == 503 and ops.look()["practice"] is None


def during(monkeypatch, happens, nth=3, by=None):
    """nth 번째 답을 받은 뒤 happens 가 일어나고, 그 뒤의 답은 by 모델이 한다. 물은 횟수를 돌려준다"""
    real, asked = judge_client.rank_by, []

    def rank_by(*a, **k):
        order, model = real(*a, **k)
        asked.append(1)
        if len(asked) == nth:
            happens()
        return order, by if by and len(asked) > nth else model
    monkeypatch.setattr(judge_client, "rank_by", rank_by)
    return asked


def nothing_kept(db, r, message):
    assert (r.status_code, r.json()["message"]) == (409, message)
    with db.read() as t:
        assert [t.scalar(f"SELECT COUNT(*) FROM {x}") for x in ("watch_practice", "watch_alarm")] == [0, 0]


def test_answers_of_two_models_are_never_mixed(db, ops, monkeypatch):
    """묻는 사이 다른 모델이 답하기 시작하면 거기서 멈춘다."""
    asked = during(monkeypatch, lambda: None, by="m2")
    nothing_kept(db, ops.send("calm"), ops_more.SWITCHED)
    assert len(asked) == 4


def moves(db, **change):
    with db.tx() as t:
        if "champion" in change:
            t.insert("engine_version", engine_version_id=6, kind="judge_model", version_label="judge@2", status="promoted", irreversible=False, created_at=db.now())
            t.insert("release_record", release_id=6, engine_version_id=6, release_name="judge@2", change_kind="code", code_commit="c", data_hash=DATA, devset_sha="v", model_version=MODEL, base_image_id="b", deployed=False, created_at=db.now())
            service.set_champion(t, "judge_model", 6)
        if "busy" in change:
            t.run("UPDATE ops_lock SET holder = 'release-x', version_id = 5, step = 'promoting', acquired_at = %s, expires_at = %s", db.now(), db.now() + timedelta(minutes=15))
        if "finished" in change:
            t.run("UPDATE ops_lock SET last_finished_at = %s", db.now())


@pytest.mark.parametrize("what", ["champion", "busy", "finished"])
@pytest.mark.parametrize("nth", [1, 10])
def test_a_switch_the_answers_cannot_show_is_noticed(db, ops, monkeypatch, what, nth):
    """모델 파일이 같은 교체(코드만 바뀜), 막 시작한 배포, 바꾸다 본래 판으로 돌아온 것. 마지막 답 뒤에 일어나도 안다."""
    during(monkeypatch, lambda: moves(db, **{what: True}), nth)
    nothing_kept(db, ops.send("calm"), ops_more.SWITCHED)


def test_the_last_look_and_the_record_are_one_step_under_the_deploy_lock(db, ops, monkeypatch):
    """확인한 바로 뒤에 배포가 시작돼 앞 모델의 답이 새 교체의 것으로 적히지 않게. SQLite 는 쓰기를 하나씩 하므로 잠그는 차례를 본다."""
    seen, real, run = [], Db.all, Db.run

    def spy(self, sql, *args, lock=False):
        seen.append((" ".join(sql.split()), lock))
        return real(self, sql, *args, lock=lock)
    monkeypatch.setattr(Db, "all", spy)
    monkeypatch.setattr(Db, "run", lambda self, sql, *args: (seen.append((" ".join(sql.split()), False)), run(self, sql, *args))[1])
    assert ops.send("calm").status_code == 200
    wrote = next(n for n, (sql, _) in enumerate(seen) if sql.startswith("INSERT INTO watch_practice"))
    held = max(n for n, (sql, lock) in enumerate(seen[:wrote]) if lock and "FROM ops_lock" in sql)
    looks = [n for n, (sql, lock) in enumerate(seen[:wrote]) if not lock and "FROM ops_lock" in sql]
    assert held < looks[-1] and not [sql for sql, _ in seen[held:wrote] if "SELECT engine_version_id, item_name" in sql]


def test_a_deploy_that_starts_while_the_answers_are_kept_waits(db, ops, monkeypatch):
    """적는 사이에 시작한 배포는 다 적은 뒤에 잠금을 쥔다."""
    inside, order, failed, real = threading.Event(), [], [], drift.add_practice

    def slow(*args):
        inside.set()
        time.sleep(0.8)
        real(*args)
        order.append("적음")

    def deploy():
        try:
            assert inside.wait(20)
            with db.tx() as t:
                service.hold_lock(t)
                order.append("배포")
        except Exception as e:
            failed.append(repr(e))
    monkeypatch.setattr(drift, "add_practice", slow)
    other = threading.Thread(target=deploy)
    other.start()
    assert ops.send("calm").status_code == 200
    other.join(30)
    assert failed == [] and order == ["적음", "배포"]


def test_nothing_is_asked_while_the_model_is_being_switched(db, ops, monkeypatch):
    asked = during(monkeypatch, lambda: None)
    moves(db, busy=True)
    nothing_kept(db, ops.send("leaning"), ops_more.SWITCHING)
    assert asked == []
    with db.tx() as t:
        service._free(t)
    assert ops.send("leaning").status_code == 200  # 끝난 뒤에는 된다


def test_a_model_other_than_the_live_one_is_not_counted_as_it(db, ops, monkeypatch):
    real = judge_client.rank_by
    monkeypatch.setattr(judge_client, "rank_by", lambda *a, **k: (real(*a, **k)[0], "m9"))
    nothing_kept(db, ops.send("calm"), ops_more.SWITCHED)


# ---------- 주기 작업과 같은 때에 ----------

def test_the_alarms_are_measured_after_the_lock(db, ops, monkeypatch):
    """재고, 켜진 것을 읽고, 적는 일이 모두 잠근 뒤. SQLite 는 쓰기를 하나씩 하므로 잠그는 차례를 본다."""
    seen, real = [], Db.all

    def spy(self, sql, *args, lock=False):
        seen.append((" ".join(sql.split()), lock))
        return real(self, sql, *args, lock=lock)
    monkeypatch.setattr(Db, "all", spy)
    alarm_loop.run_once()
    assert "id_sequence" in seen[0][0] and "'watch_alarm'" in seen[0][0] and seen[0][1]
    assert [lock for sql, lock in seen if "FROM watch_alarm" in sql] == [True]  # 켜진 경보도 잠그며 읽는다: 기다리는 동안 남이 켠 것을 보게
    seen.clear()
    assert ops.send("leaning").status_code == 200
    held = next(n for n, (sql, lock) in enumerate(seen) if lock and "'watch_alarm'" in sql)
    assert held < next(n for n, (sql, _) in enumerate(seen) if "FROM watch_alarm" in sql) and held < next(n for n, (sql, _) in enumerate(seen) if "FROM watch_practice" in sql)


@pytest.mark.parametrize("first", ["loop", "send"])
def test_the_loop_and_the_button_at_the_same_time_open_one_alarm(db, ops, monkeypatch, first):
    """둘 다 경보를 켤 때. 앞의 것이 켜고 아직 끝내지 않은 사이에 뒤의 것이 온다."""
    ask(100, 0, 0)  # 실제 요청의 경보도 켜질 때
    inside, failed, got, real = threading.Event(), [], [], watch.step

    def slow(t):
        done = real(t)
        if not inside.is_set():
            inside.set()
            time.sleep(0.8)
        return done
    monkeypatch.setattr(watch, "step", slow)

    def run(work, waits):
        try:
            if waits:
                assert inside.wait(20)
            got.append(work())
        except Exception as e:
            failed.append(repr(e))
    threads = [threading.Thread(target=run, args=(alarm_loop.run_once, first == "send")), threading.Thread(target=run, args=(lambda: ops.send("leaning").status_code, first == "loop"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(40)
    assert failed == [] and sorted(got) == [False, 200]
    with db.read() as t:
        assert sorted(r["open_mark"] for r in t.all("SELECT open_mark FROM watch_alarm")) == ["drift", watch.PRACTICE]


def test_only_an_operator_sends(call, people, table):
    assert call(people.user).post("/ops/drift/practice", {"kind": "calm"}).status_code == 403
    assert call(None).post("/ops/drift/practice", {"kind": "calm"}).status_code == 401
    assert call(people.operator).post("/ops/drift/practice", {"kind": "loud"}).status_code == 422
