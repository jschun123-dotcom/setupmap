"""관제의 세 신호, 경보 기록, 점수의 분포, 기계가 읽는 숫자 (이슈 #675)."""
import re
from datetime import timedelta

import pytest
from test_drift import DATA, MODEL, ask, judge  # noqa: F401

from fogmap_web.modules.m05_judging import call_stat, drift
from fogmap_web.modules.m15_release import prom, service, watch
from fogmap_web.worker import alarm_loop


@pytest.fixture
def ops(db, judge, call, people):  # noqa: F811
    client = call(people.operator)
    client.look = lambda: client.get("/ops/drift").json()["watch"]
    client.on = lambda: {s["signal"] for s in client.look()["signals"] if s["on"]}
    return client


def older(db, days):
    """지금까지의 답을 며칠 전의 것으로"""
    with db.tx() as t:
        for table in ("judge_answer_day", "judge_score_day"):
            for row in t.all(f"SELECT DISTINCT answered_on AS d FROM {table}"):
                t.run(f"UPDATE {table} SET answered_on = %s WHERE answered_on = %s", (drift.date.fromisoformat(row["d"]) - timedelta(days=days)).isoformat(), row["d"])


def called(db, tried, failed, version=5, ago=0):
    with db.tx() as t:
        t.insert("judge_call_stat", window_start=db.now() - timedelta(seconds=ago), kind="rank", engine_version_id=version, attempts=tried, attempt_failures=failed, request_failures=0)


# ---------- 경보 ----------

def test_a_leaning_week_turns_the_alarm_on_and_a_calm_one_turns_it_off(db, ops):
    """수업의 3-2, 3-3: 쏠린 요청에 켜지고, 평소 요청으로 채워지면 스스로 꺼진다. 둘 다 때와 값이 남는다."""
    ask(30, 40, 30)
    alarm_loop.run_once()
    assert ops.on() == set() and ops.look()["alarms"] == []
    ask(70, 20, 10)
    alarm_loop.run_once()
    assert ops.get("/ops/drift").json()["state"] == "warning" and ops.on() == set()  # '주의'는 화면에만. 경보는 0.25 부터
    ask(200, 0, 0)
    for _ in range(3):  # 켜져 있는 동안 다시 적지 않는다
        alarm_loop.run_once()
    [one] = ops.look()["alarms"]
    assert ops.on() == {"drift"} and one["on_value"] >= one["limit"] == drift.DANGER == 0.25 and (one["off_at"], one["off_value"], one["version_label"]) == (None, None, "judge@1")
    older(db, drift.DAYS)
    alarm_loop.run_once()
    assert ops.on() == {"drift"} and len(ops.look()["alarms"]) == 1  # 답이 모자라 모르는 것은 나아진 것이 아니다
    ask(30, 40, 30)
    alarm_loop.run_once()
    [one] = ops.look()["alarms"]
    assert ops.on() == set() and one["off_at"] and one["off_value"] < drift.DANGER
    ask(100, 0, 0)
    alarm_loop.run_once()
    assert [a["off_at"] is None for a in ops.look()["alarms"]] == [True, False]  # 새것부터


def test_an_alarm_starts_nothing(db, ops):
    ask(100, 0, 0)
    called(db, 100, 100)
    alarm_loop.run_once()
    assert ops.on() == {"drift", "error_rate"}
    with db.read() as t:
        assert [t.scalar(f"SELECT COUNT(*) FROM {x}") for x in ("training_run", "ops_action", "ops_notification")] == [0, 0, 0]
        assert service.lock_state(t)[0] == "free"


@pytest.mark.parametrize("tried, failed, value, on", [(20, 20, None, False), (100, 4, 0.04, False), (100, 5, 0.05, True), (100, 100, 1, True)])
def test_the_error_rate_uses_the_line_of_the_automatic_rollback(db, ops, tried, failed, value, on):
    called(db, tried, failed)
    called(db, 1000, 1000, ago=7200)  # 한 시간보다 앞의 것
    alarm_loop.run_once()
    got = next(s for s in ops.look()["signals"] if s["signal"] == "error_rate")
    assert (got["value"], got["limit"], got["on"]) == (value, 0.05, on)
    assert (got["why_not"] is None) == (value is not None)


def test_health_checks_are_not_calls(db, ops):
    with db.tx() as t:
        call_stat.add(t, call_stat.PROBE, 5, attempts=100, attempt_failures=100, request_failed=False)
    alarm_loop.run_once()
    assert ops.on() == set()


def test_a_new_model_ends_the_old_alarm(db, ops):
    ask(100, 0, 0)
    alarm_loop.run_once()
    with db.tx() as t:
        t.insert("engine_version", engine_version_id=6, kind="judge_model", version_label="judge@2", status="promoted", irreversible=False, created_at=db.now())
        service.set_champion(t, "judge_model", 6)
    alarm_loop.run_once()
    [one] = ops.look()["alarms"]
    assert one["off_at"] and one["off_value"] is None and one["version_label"] == "judge@1" and ops.on() == set()


def test_latency_is_not_made_up(ops):
    got = next(s for s in ops.look()["signals"] if s["signal"] == "latency")
    assert (got["value"], got["why_not"], got["on"]) == (None, "not_yet", False)


# ---------- 점수의 분포 ----------

def test_the_spread_counts_every_answer_once(db, judge, ops):  # noqa: F811
    with db.tx() as t:
        drift.save_base(t, 5, {"model_version": MODEL, "data_hash": DATA, "answers": {"use": 20, "unclear": 60, "irrelevant": 20, "unsure": 10, "bins": [5] * 20}})
        for _ in range(2):
            drift.add(t, 5, "목적", ["후보"] * 60, [0.0] * 20 + [0.05] * 10 + [0.5] * 20 + [1.0] * 10)
        drift.add(t, 5, "목적", [], [])
    got = ops.get("/ops/drift").json()["scores"]
    assert got["train"] == {"bins": [0.05] * 20, "skew": 0, "answers": 100}
    assert got["recent"]["answers"] == 120 and {i: b for i, b in enumerate(got["recent"]["bins"]) if b} == {0: 0.3333, 1: 0.1667, 10: 0.3333, 19: 0.1667}
    older(db, drift.DAYS)
    assert ops.get("/ops/drift").json()["scores"]["recent"] is None


def test_skew_tells_the_side():
    low, high = [50, 20, 10, 5, 2, *[1] * 15], [*[1] * 15, 2, 5, 10, 20, 50]
    assert drift.skew(low) > 1 and drift.skew(high) == -drift.skew(low) and drift.skew([3] * 20) == 0
    assert drift.skew([0] * 20) is None and drift.skew([9, *[0] * 19]) is None


@pytest.mark.parametrize("bins", [None, [1] * 19, [1] * 20, [5] * 19 + [-5], ["5"] * 20, [5.0] * 20])
def test_bins_that_do_not_add_up_are_not_used(db, judge, ops, bins):  # noqa: F811
    """옛 보고에는 칸이 없다. 답의 비율은 그대로 쓴다."""
    with db.tx() as t:
        drift.save_base(t, 5, {"model_version": MODEL, "data_hash": DATA, "answers": {"use": 20, "unclear": 60, "irrelevant": 20, "unsure": 10, "bins": bins}})
    got = ops.get("/ops/drift").json()
    assert got["scores"]["train"] is None and got["base"]["answers"] == 100


def test_the_measured_base_has_a_spread_that_adds_up():
    for one in drift.measured_bases():
        assert drift._bins(one["bins"], sum(one[a] for a in drift.ANSWERS)) == one["bins"]


# ---------- 기계가 읽는 숫자 ----------

LINE = re.compile(r'^fogmap_\w+(\{\w+="[^"\n]*"(,\w+="[^"\n]*")*\})? -?\d+(\.\d+)?$')


def test_metrics_follow_the_text_format_in_two_layers(db, ops):
    ask(70, 20, 10, purpose="비밀 목적 글")
    alarm_loop.run_once()
    r = ops.get("/ops/metrics/text")
    assert r.headers["content-type"].startswith("text/plain") and r.text.endswith("\n")
    lines = r.text.splitlines()
    named = {x.split()[2] for x in lines if x.startswith("# TYPE")}
    for x in lines:
        assert x.startswith(("# HELP ", "# TYPE ")) or LINE.match(x), x
        assert x.startswith("#") or re.match(r"\w+", x)[0] in named
    assert 'fogmap_judge_answers_7d{model="judge@1",answer="use"} 70' in lines and "fogmap_database_up 1" in lines
    assert 'fogmap_alarm{signal="drift"} 1' in lines and not [x for x in lines if 'signal="latency"' in x]  # 모르는 것을 0 이라 하지 않는다
    assert "비밀" not in r.text and "use 1" not in r.text


def test_a_rare_answer_is_not_rounded_away(db, ops):
    """10만 건 가운데 1건도 1건. 비율에서 되돌린 수가 아니다."""
    with db.tx() as t:
        for days, counts in ((0, (1, 60000, 9999)), (6, (0, 30000, 0)), (7, (500, 500, 500))):  # 마지막은 7일보다 앞
            day = (drift.date.fromisoformat(drift.today()) - timedelta(days=days)).isoformat()
            t.insert("judge_answer_day", answered_on=day, engine_version_id=5, requests=1, use_count=counts[0], unclear_count=counts[1], irrelevant_count=counts[2], unsure_count=0, purpose_chars=0, name_chars=0, words=0, new_words=0)
    lines = ops.get("/ops/metrics/text").text.splitlines()
    assert [x.split("answer=")[1] for x in lines if x.startswith("fogmap_judge_answers_7d")] == ['"use"} 1', '"unclear"} 90000', '"irrelevant"} 9999']


def test_no_answers_means_no_line(ops):
    assert "fogmap_judge_answers_7d" not in ops.get("/ops/metrics/text").text


def test_the_machine_reads_the_same_text_and_survives_a_lost_database(db, judge, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient

    from fogmap_web import main
    client = TestClient(main.create_app())
    assert "fogmap_judge" in client.get("/metrics").text
    monkeypatch.setattr(main, "read", lambda: (_ for _ in ()).throw(RuntimeError("DB 주소 10.0.0.1")))
    r = client.get("/metrics")
    assert r.status_code == 200 and "fogmap_database_up 0" in r.text and "fogmap_judge" not in r.text and "10.0.0.1" not in r.text


def test_a_label_cannot_break_the_text():
    assert prom._tags({"model": 'a"b\\c\nd'}) == '{model="a\\"b\\\\c\\nd"}'
