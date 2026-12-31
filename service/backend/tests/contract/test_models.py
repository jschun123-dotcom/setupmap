"""롤백과 Pod 상태, 모델 관리 (이슈 #637, 수업의 화면 3과 4). 판정 모델의 /health 와 MLflow 만 가짜다."""
import ast
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

import pytest
import yaml
from test_pipeline import DEVSET, Pipeline, body

from fogmap_web.auth.policy import Principal
from fogmap_web.db.connection import utc
from fogmap_web.integrations import judge_client, mlflow
from fogmap_web.modules.m05_judging import call_stat
from fogmap_web.modules.m15_release import service
from fogmap_web.modules.m18_training import models, retrain
from fogmap_web.worker import judge_watch, probe_loop

T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
STATES = {"학습 중", "탈락", "배포 대기", "배포 중", "서비스 중", None}


class World(Pipeline):
    """answers: 지금 /health 가 말하는 판(None 이면 닿지 않음)"""
    answers = None

    def look(self):
        r = self.ops.get("/ops/models")
        assert r.status_code == 200, r.text
        got = r.json()
        assert {v["state"] for v in got["versions"]} <= STATES
        return got

    def of(self, label):
        return next(v for v in self.look()["versions"] if v["label"] == label)

    def up(self, label, base=None, alias="1", **change):
        """배포하고 새 판이 답함"""
        self.age()
        version = self.deploy(f"judge@{label}", base, alias, **change)
        self.answers = label
        return version

    def age(self):
        """앞의 일들이 10초 전에 일어난 것으로. 이력의 차례가 때로 갈리게"""
        with self.db.tx() as t:
            for table, column, key in (("ops_action", "acted_at", "action_id"), ("ops_action", "done_at", "action_id"), ("ops_notification", "created_at", "note_id")):
                for row in t.all(f"SELECT {key} AS k, {column} AS at FROM {table} WHERE {column} IS NOT NULL"):
                    t.run(f"UPDATE {table} SET {column} = %s WHERE {key} = %s", row["at"] - timedelta(seconds=10), row["k"])
            for row in t.all("SELECT window_start AS at, engine_version_id AS n FROM judge_call_stat WHERE kind = 'probe' ORDER BY window_start"):
                t.run("UPDATE judge_call_stat SET window_start = %s WHERE window_start = %s AND kind = 'probe' AND engine_version_id = %s", row["at"] - timedelta(seconds=10), row["at"], row["n"])
            t.run("UPDATE ops_lock SET last_finished_at = %s", self.db.now() - timedelta(seconds=5))

    def back(self, version, to=None):
        return self.ops.post(f"/ops/versions/{version}/rollback", {"reason": "시험", "to_version_id": to})

    def undo(self, version, label):
        """worker 가 되돌리기를 마침"""
        lock = self.begin(version, "rollback")
        self.answers = label
        assert self.rolled_back(version, lock, "operator").status_code == 200


@pytest.fixture
def m(db, people, call, monkeypatch):
    world = World(db, people, call)
    monkeypatch.setattr(judge_client, "health", lambda: world.answers and {"version": world.answers, "model_version": "x"})
    monkeypatch.setattr(probe_loop, "EVERY_SECONDS", 0)
    return world


# ---------- 화면 4 ----------

def test_the_table_shows_the_record_of_each_model(m):
    first = m.up("0.1.10")
    cells = body("judge@0.1.11", first)["report"]["cells"] | {"recall": "fail"}
    bad = m.report("judge@0.1.11", first, stage_reached="evaluate", exit_code=1, image_tag=None, report={"cells": cells, "reasons": ["까닭"]})
    now, failed = m.of("0.1.10"), m.of("0.1.11")
    assert m.look()["more"] is False
    assert (now["score"], now["gate"], now["state"], now["is_champion"], now["back"]) == (0.91, "pass", "서비스 중", True, None)
    assert now["data"]["hash"] and now["data"]["version_no"] is None
    assert (failed["gate"], failed["state"], failed["reasons"][0], failed["is_champion"], failed["back"]) == ("fail", "탈락", "까닭", False, None)
    assert m.act(bad, "promote").status_code == 409 and m.look()["serving"]["label"] == "0.1.10"


def test_data_saved_on_the_web_goes_by_its_own_number_hash_and_rows(m):
    """합친 뒤의 해시가 아니라 저장한 것의 해시. 화면 1, 2, 4 에서 같은 이름이 보이게(이슈 #657)"""
    m.up("0.1.10")
    merged, saved, at = body("judge@0.1.10")["data_hash"], "5a" * 32, m.db.now()
    assert m.of("0.1.10")["data"] == {"hash": merged[:8], "version_no": None, "rows": None}  # 바탕. 표가 없으면 줄 수를 모른다
    with m.db.tx() as t:
        t.insert("training_draft", draft_id=1, open_mark=None, from_version=None, base_version="7daac9f5", exam_sha="e", status="saved", created_by=9, created_at=at, closed_at=at)
        t.insert("training_version", version_no=4, draft_id=1, from_version=None, base_version="7daac9f5", exam_sha="e", data_hash=saved, row_count=2, added_count=2, removed_count=0, edited_count=0, note=None, body="", saved_by=9, saved_at=at)
        t.insert("training_run", run_no=1, version_no=4, version_label="judge@0.1.10", engine_version_id=m.champion(), release_number=7, state="passed", data_hash=merged, asked_by=9, asked_at=at, moved_at=at)
        for no, state in ((1, "ready"), (2, "loading")):  # 올리는 중인 표는 아직 세지 않는다
            t.insert("training_table", table_no=no, version_no=4, features="[]", state=state, parts=1, rows_erased=5, made_at=at, data_hash=merged, base_rows=1, row_count=100 * no, study_count=1, exam_count=1)
    assert m.of("0.1.10")["data"] == {"hash": saved[:8], "version_no": 4, "rows": 95}
    assert m.of("0.1.10")["release"] == "R7"


def test_saving_the_same_rows_again_does_not_rename_what_an_old_model_learned(m):
    """같은 내용을 다른 번호로 저장해 다시 학습하면 합친 해시가 같다. 앞의 모델은 앞의 번호, 새 모델은 새 번호"""
    same, at = "data1", m.db.now()
    first = m.up("0.1.10")
    code = m.up("0.1.11", first, "2", kind="code", model_from_version_id=first, mlflow_run_id="run-judge@0.1.10", model_sha256="sha-judge@0.1.10")   # 다시 학습하지 않은 판은 견준 판의 데이터
    second = m.up("0.1.12", code, "3")
    with m.db.tx() as t:
        for no, version_id in ((4, first), (5, second)):
            t.insert("training_draft", draft_id=no, open_mark=None, from_version=None, base_version="7daac9f5", exam_sha="e", status="saved", created_by=9, created_at=at, closed_at=at)
            t.insert("training_version", version_no=no, draft_id=no, from_version=None, base_version="7daac9f5", exam_sha="e", data_hash="5a" * 32, row_count=2, added_count=2, removed_count=0, edited_count=0, note=None, body="", saved_by=9, saved_at=at)
            t.insert("training_run", run_no=no, version_no=no, version_label=f"judge@0.1.{no}", engine_version_id=version_id, state="passed", data_hash=same, asked_by=9, asked_at=at, moved_at=at)
    assert [m.of(n)["data"]["version_no"] for n in ("0.1.10", "0.1.11", "0.1.12")] == [4, 4, 5]


def test_a_repository_model_is_not_given_a_number_saved_after_it(m):
    """웹의 자료를 합쳐 저장소에서 배운 판. 이어진 학습이 없으면 그 판보다 앞의 학습에서만 찾는다"""
    m.up("0.1.10")
    with m.db.tx() as t:
        for no, asked in ((1, T0), (2, m.db.now() + timedelta(days=1))):
            t.insert("training_draft", draft_id=no, open_mark=None, from_version=None, base_version="7daac9f5", exam_sha="e", status="saved", created_by=9, created_at=asked, closed_at=asked)
            t.insert("training_version", version_no=no, draft_id=no, from_version=None, base_version="7daac9f5", exam_sha="e", data_hash="5a" * 32, row_count=2, added_count=2, removed_count=0, edited_count=0, note=None, body="", saved_by=9, saved_at=asked)
            t.insert("training_run", run_no=no, version_no=no, version_label=f"judge@0.2.{no}", state="passed", data_hash="data1", asked_by=9, asked_at=asked, moved_at=asked)
    assert m.of("0.1.10")["data"]["version_no"] == 1


# ---------- 화면 3 ----------

def test_four_steps_follow_health_and_not_the_job(m):
    first = m.up("0.1.10")
    second = m.report("judge@0.1.11", first)
    m.act(second, "promote")
    lock = m.begin(second)
    assert m.look()["rollout"] | {"checks": None} == {"kind": "deploy", "before": "0.1.10", "after": "0.1.11", "step": 1, "checks": None}
    m.promoted(second, lock, "2")
    got = m.look()  # 현행 판의 이름표는 옮겨졌지만 아직 옛 모델이 답함
    assert got["rollout"]["step"] == 2 and got["serving"]["label"] == "0.1.10" and got["mismatch"] is None
    assert (m.of("0.1.10")["state"], m.of("0.1.11")["state"]) == ("서비스 중", "배포 중")
    m.answers = "0.1.11"
    assert m.look()["rollout"]["step"] == 3 and m.of("0.1.11")["state"] == "배포 중"
    m.finish(second, lock, "2", "judge@0.1.11")
    assert m.look()["rollout"]["step"] == 4 and m.of("0.1.11")["state"] == "서비스 중"
    m.answers = None  # 작업이 성공했어도 답이 없으면 서비스 중이 아님
    got = m.look()
    assert got["rollout"]["step"] is None and m.of("0.1.11")["state"] is None and not got["serving"]["reachable"]


def test_checks_are_counted_while_pods_change_and_never_trigger_a_rollback(m):
    first = m.up("0.1.10")
    assert not probe_loop.run_once() and m.look()["rollout"]["checks"] is None
    second = m.report("judge@0.1.11", first)
    m.act(second, "promote")
    lock = m.begin(second)
    m.promoted(second, lock, "2")
    for m.answers in ("0.1.10", None, "0.1.11"):
        assert probe_loop.run_once()
    assert m.look()["rollout"]["checks"] == {"count": 3, "failed": 1}
    m.finish(second, lock, "2", "judge@0.1.11")
    assert not probe_loop.run_once() and m.look()["rollout"]["checks"] == {"count": 3, "failed": 1}
    with m.db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = '1' WHERE setting_key = 'judge.min_calls'")
        call_stat.probe(t, second, m.db.now() + timedelta(seconds=1), False)
        t.run("UPDATE judge_call_stat SET attempts = 100, attempt_failures = 100")
        assert t.scalar("SELECT COUNT(*) FROM judge_call_stat WHERE kind <> 'probe'") == 0
        assert judge_watch._too_many_failures(t, second, service.lock_state(t)[1]) is None


def test_a_switch_nobody_checked_does_not_borrow_the_last_one(m):
    first = m.up("0.1.10")
    second = m.report("judge@0.1.11", first)
    m.act(second, "promote")
    lock = m.begin(second)
    probe_loop.run_once()
    m.promoted(second, lock, "2")
    m.finish(second, lock, "2", "judge@0.1.11")
    assert m.look()["rollout"]["checks"] == {"count": 1, "failed": 0}
    m.age()
    m.back(second, first)
    m.undo(second, "0.1.10")  # 같은 판이 물러남. 이번에는 확인하지 못함
    got = m.look()["rollout"]
    assert (got["kind"], got["before"], got["checks"]) == ("rollback", "0.1.11", None)
    m.up("0.1.12", first, "3")
    assert m.look()["rollout"]["checks"] is None


def test_a_deploy_that_never_went_live_does_not_lend_its_checks(m):
    first = m.up("0.1.10")
    second = m.report("judge@0.1.11", first)
    m.act(second, "promote")
    lock = m.begin(second)
    probe_loop.run_once()
    assert m.look()["rollout"]["checks"] == {"count": 1, "failed": 0}
    assert m.rolled_back(second, lock, "promote").status_code == 200  # 현행 판이 되기 전에 실패
    got = m.look()["rollout"]
    assert (got["after"], got["checks"]) == ("0.1.10", None)


def test_the_live_model_and_the_way_back_stay_in_a_long_table(m):
    first = m.up("0.1.10")
    second = m.up("0.1.11", first, "2")
    with m.db.tx() as t:
        for n in range(models.SHOWN + 5):
            t.insert("engine_version", engine_version_id=1000 + n, kind="judge_model", version_label=f"judge@9.0.{n}", status="failed", irreversible=False, created_at=m.db.now())
    assert m.look()["more"] is True  # 목록에 없는 판이 있다
    got = m.look()["versions"]
    assert len(got) == models.SHOWN + 2 and [v["engine_version_id"] for v in got[-2:]] == [second, first]
    assert m.of("0.1.11")["is_champion"] and m.of("0.1.10")["back"] == {"why_not": None}


# ---------- 되돌리기 ----------

def three(m):
    a = m.up("0.1.10")
    b = m.up("0.1.11", a, "2")
    return a, b, m.up("0.1.12", b, "3")


def test_going_back_moves_the_champion_and_the_next_opponent_by_itself(m):
    a, b, c = three(m)
    assert [m.of(x)["back"] and bool(m.of(x)["back"]["why_not"]) for x in ("0.1.10", "0.1.11", "0.1.12")] == [False, False, None]
    m.age()
    assert m.back(c, b).status_code == 202
    assert m.look()["rollout"] == {"kind": "rollback", "before": "0.1.12", "after": "0.1.11", "step": 1, "checks": None}
    assert m.back(c, b).status_code == 409 and m.of("0.1.11")["back"] is not None and m.of("0.1.11")["back"]["why_not"]  # 두 번 누름
    m.undo(c, "0.1.11")
    got = m.look()
    assert m.champion() == b and got["rollout"]["step"] == 4 and got["rollout"]["after"] == "0.1.11" and got["mismatch"] is None
    assert m.of("0.1.12")["state"] is None and m.of("0.1.12")["back"] is None and m.of("0.1.10")["back"] == {"why_not": None}
    assert m.ci.get("/ops/pipeline/current").json()["version_id"] == b  # 다음 모델이 견줄 상대
    assert [(h["kind"], h["before"], h["after"], bool(h["who"])) for h in got["history"]] == [
        ("rollback", "0.1.12", "0.1.11", True), ("deploy", "0.1.11", "0.1.12", True), ("deploy", "0.1.10", "0.1.11", True), ("deploy", None, "0.1.10", True)]


def test_going_back_further_skips_the_ones_between(m):
    a, b, c = three(m)
    m.age()
    assert m.back(c, a).status_code == 202
    assert m.look()["rollout"] == {"kind": "rollback", "before": "0.1.12", "after": "0.1.10", "step": 1, "checks": None}
    assert m.act(a, "stop").status_code == 409  # 돌아가는 중인 판은 멈추지 못한다
    lock = m.begin(c, "rollback")
    assert lock["previous"]["version_id"] == a and lock["previous"]["alias_version"] == "1"
    m.answers = "0.1.10"
    assert m.rolled_back(c, lock, "operator").status_code == 200
    got = m.look()
    assert m.champion() == a and m.ci.get("/ops/pipeline/current").json()["version_id"] == a and m.of("0.1.10")["state"] == "서비스 중"
    assert {k: got["history"][0][k] for k in ("kind", "before", "after", "why")} == {"kind": "rollback", "before": "0.1.12", "after": "0.1.10", "why": "시험"} and got["history"][0]["who"]
    # 저절로 되돌릴 때의 직전 판은 먼저 배포한 것만. 건너뛴 판으로 거꾸로 올라가지 않는다
    assert got["previous_id"] is None and m.back(a).status_code == 409
    assert m.of("0.1.11")["back"] == {"why_not": None} and m.of("0.1.12")["back"] is None
    d = m.up("0.1.13", a, "4")
    assert m.look()["previous_id"] == a and m.look()["history"][0]["before"] == "0.1.10"  # 더 늦게 배포했던 0.1.11 이 아님
    assert m.back(d, b).status_code == 202


def test_only_a_model_that_served_can_be_gone_back_to(m):
    a, b, c = three(m)
    bad = m.report("judge@0.1.13", c)
    assert m.act(b, "stop").status_code == 200
    for to in (bad, b, c, 999999):
        assert m.back(c, to).status_code == 409
    assert m.look()["rollout"]["kind"] == "deploy" and m.back(c).status_code == 202 and m.look()["rollout"]["after"] == "0.1.10"


def test_a_model_whose_image_is_gone_is_locked(m):
    """worker 가 방에 남은 기록을 보기 전에는 막지 않고, 본 뒤에는 없는 것만 막는다."""
    a, b, c = three(m)
    assert m.of("0.1.10")["back"] == {"why_not": None}
    with m.db.tx() as t:
        service.note_images(t, {service.release_of(t, v)["image_tag"]: True for v in (b, c)})
    assert m.of("0.1.10")["back"] == {"why_not": service.NOT_KEPT} and m.of("0.1.11")["back"] == {"why_not": None}
    got = m.back(c, a)
    assert (got.status_code, got.json()["message"]) == (409, service.NOT_KEPT) and m.back(c, b).status_code == 202


def test_history_keeps_its_order_within_one_second(m, monkeypatch):
    """되돌리기가 끝난 바로 그 초에 다음 배포가 시작해도, 되돌린 곳은 다음 배포의 판이 아니다."""
    a, b, c = three(m)
    m.age()
    now = service.now()
    monkeypatch.setattr(service, "now", lambda: now)
    assert m.back(c, a).status_code == 202
    m.undo(c, "0.1.10")
    m.deploy("judge@0.1.13", a, "4")
    got = m.look()["history"]
    assert len({h["at"] for h in got[:2]}) == 1
    assert [(h["kind"], h["before"], h["after"]) for h in got[:3]] == [("deploy", "0.1.10", "0.1.13"), ("rollback", "0.1.12", "0.1.10"), ("deploy", "0.1.11", "0.1.12")]


def test_old_history_keeps_its_order_within_one_second_too(m, monkeypatch):
    """돌아간 판과 끝난 때를 적지 않던 때에, 되돌린 바로 그 초에 다음 배포가 있던 것."""
    a, b, c = three(m)
    m.age()
    now = service.now()
    monkeypatch.setattr(service, "now", lambda: now)
    m.back(c, b)
    m.undo(c, "0.1.11")
    m.deploy("judge@0.1.13", b, "4")
    with m.db.tx() as t:
        t.run("UPDATE ops_action SET to_version_id = NULL, done_at = NULL")
    got = m.look()["history"]
    assert [(h["kind"], h["before"], h["after"]) for h in got[:3]] == [("deploy", "0.1.11", "0.1.13"), ("rollback", "0.1.12", "0.1.11"), ("deploy", "0.1.11", "0.1.12")]


def test_history_from_before_this_version_still_reads(m):
    """돌아간 판과 끝난 때를 적지 않던 때의 되돌리기."""
    a, b, c = three(m)
    m.age()
    m.back(c, b)
    m.undo(c, "0.1.11")
    m.up("0.1.13", b, "4")
    with m.db.tx() as t:
        t.run("UPDATE ops_action SET to_version_id = NULL, done_at = NULL, fail_reason = NULL")
    got = m.look()["history"]
    assert [(h["kind"], h["before"], h["after"], bool(h["who"])) for h in got[:3]] == [
        ("deploy", "0.1.11", "0.1.13", True), ("rollback", "0.1.12", "0.1.11", True), ("deploy", "0.1.11", "0.1.12", True)]


def test_a_model_from_before_an_erasure_is_locked(m, monkeypatch):
    a, b, c = three(m)
    monkeypatch.setattr(retrain, "why_erased", lambda db, version_id: "요청이 옴" if version_id == b else None)
    assert m.of("0.1.11")["back"]["why_not"] == models.ERASED
    got = m.back(c, b)
    assert got.status_code == 409 and got.json()["message"] == models.ERASED and m.champion() == c


def test_no_going_back_while_another_model_is_going_out(m):
    a, b, c = three(m)
    d = m.report("judge@0.1.13", c)
    m.act(d, "promote")
    m.begin(d)
    assert m.back(c, b).status_code == 409 and m.of("0.1.11")["back"]["why_not"] == models.BUSY


def test_a_pressed_deploy_locks_the_way_back_before_the_job_starts(m):
    """저장소에서 올린 판. [승격 진행]을 누른 직후, CI 의 작업이 시작하기 전."""
    a, b, c = three(m)
    d = m.report("judge@0.1.13", c)
    m.age()
    assert m.of("0.1.13")["state"] == "배포 대기" and m.of("0.1.11")["back"] == {"why_not": None}
    assert m.act(d, "promote").status_code == 200
    assert m.look()["rollout"] == {"kind": "deploy", "before": "0.1.12", "after": "0.1.13", "step": 1, "checks": None}
    assert m.of("0.1.13")["state"] == "배포 중" and m.of("0.1.12")["state"] == "서비스 중"
    why, got = m.of("0.1.11")["back"]["why_not"], m.back(c, b)
    assert why == models.PRESSED.format("0.1.13") and (got.status_code, got.json()["message"]) == (409, why) and m.champion() == c
    assert m.act(d, "stop").status_code == 200  # 작업이 끝내 시작하지 않아도 멈추면 풀린다
    assert m.of("0.1.11")["back"] == {"why_not": None} and m.back(c, b).status_code == 202


def test_a_failed_deploy_does_not_keep_the_way_back_locked(m):
    a, b, c = three(m)
    d = m.report("judge@0.1.13", c)
    m.act(d, "promote")
    assert m.rolled_back(d, m.begin(d), "promote").status_code == 200  # 누름, 시작, 실패가 모두 같은 초
    assert m.look()["rollout"]["after"] == "0.1.12" and m.back(c, b).status_code == 202


# ---------- 다시 맞추기 ----------

@pytest.fixture
def alias(monkeypatch):
    moved = []
    monkeypatch.setattr(mlflow.Registry, "set_champion", lambda self, version: moved.append(version))
    return moved


def test_realign_follows_the_model_that_answers(m, alias):
    a, b, c = three(m)
    assert m.look()["mismatch"] is None and m.ops.post("/ops/models/realign").status_code == 409 and alias == []
    m.age()
    m.answers = "0.1.11"  # 밖에서 앞 판으로 돌려짐
    got = m.look()
    assert got["mismatch"] == {"champion": "0.1.12", "serving": "0.1.11", "why_not": None} and got["rollout"]["step"] is None
    assert m.ops.post("/ops/models/realign").status_code == 200
    got = m.look()
    assert (m.champion(), alias, got["mismatch"], m.of("0.1.11")["state"]) == (b, ["2"], None, "서비스 중")
    assert (got["history"][0]["before"], got["history"][0]["after"]) == ("0.1.12", "0.1.11")


def test_realign_follows_a_model_further_back(m, alias):
    a, b, c = three(m)
    m.answers = "0.1.10"
    assert m.look()["mismatch"] == {"champion": "0.1.12", "serving": "0.1.10", "why_not": None}
    assert m.ops.post("/ops/models/realign", {"serving": "0.1.10"}).status_code == 200
    assert (m.champion(), alias) == (a, ["1"]) and m.look()["history"][0]["after"] == "0.1.10"


def test_realign_does_only_what_was_shown(m, alias):
    a, b, c = three(m)
    m.answers = "0.1.10"  # 확인 창을 본 뒤에 답하는 모델이 또 바뀜
    got = m.ops.post("/ops/models/realign", {"serving": "0.1.11"})
    assert (got.status_code, got.json()["message"]) == (409, models.MOVED) and alias == [] and m.champion() == c


@pytest.mark.parametrize("answers", ["stopped", "9.9.9", None])
def test_realign_refuses_what_it_cannot_make_right(m, alias, answers):
    a, b, c = three(m)
    if answers == "stopped":
        m.act(a, "stop")
        answers = "0.1.10"
    m.answers = answers
    assert m.ops.post("/ops/models/realign").status_code == 409 and alias == [] and m.champion() == c
    if answers:
        assert m.look()["mismatch"]["why_not"]


def test_realign_changes_nothing_when_the_registry_is_down(m, monkeypatch):
    a, b, c = three(m)
    m.answers = "0.1.11"

    def down(*_):
        raise mlflow.RegistryDown("x")
    monkeypatch.setattr(mlflow.Registry, "set_champion", down)
    assert m.ops.post("/ops/models/realign").status_code == 503 and m.champion() == c and m.look()["mismatch"]


def test_realign_is_locked_for_a_model_from_before_an_erasure(m, alias, monkeypatch):
    a, b, c = three(m)
    m.answers = "0.1.11"
    monkeypatch.setattr(retrain, "why_erased", lambda db, version_id: "요청이 옴" if version_id == b else None)
    assert m.look()["mismatch"]["why_not"] == models.ERASED
    got = m.ops.post("/ops/models/realign")
    assert got.status_code == 409 and got.json()["message"] == models.ERASED and alias == [] and m.champion() == c


@pytest.mark.parametrize("at", ["health", "alias"])
def test_no_deploy_can_start_in_the_middle_of_a_realign(m, monkeypatch, at):
    """판정 모델에 묻는 때나 별칭을 옮기는 때에 배포가 시작하려 해도, 맞추기가 끝난 뒤에야 차례가 온다."""
    a, b, c = three(m)
    d = m.report("judge@0.1.13", c)
    m.act(d, "promote")
    m.answers, started, seen, moved, held = "0.1.11", [], [], [], []
    hold = service.hold_lock
    monkeypatch.setattr(service, "hold_lock", lambda db: (held.append(1), hold(db))[1])
    other = Thread(target=lambda: started.append(m.step(d, "begin", mode="release").status_code))

    def meanwhile():
        assert held  # 배포와 나눠 쥐는 잠금 줄. SQLite 는 트랜잭션만으로도 막혀, MariaDB 에서 막아 주는 것을 따로 본다
        other.start()
        other.join(0.5)
        seen.append(list(started))
    monkeypatch.setattr(judge_client, "health", lambda: (at == "health" and not seen and meanwhile(), {"version": "0.1.11"})[1])
    monkeypatch.setattr(mlflow.Registry, "set_champion", lambda self, version: (at == "alias" and meanwhile(), moved.append(version)))
    got = m.ops.post("/ops/models/realign").status_code
    other.join(30)
    assert seen == [[]] and got == 200 and moved == ["2"] and m.champion() == b
    assert started == [409]  # 견준 판이 바뀌어 다시 평가해야 함


# ---------- 누가 ----------

def test_only_an_operator_may_look_or_press(m, people, call, alias):
    a, b, c = three(m)
    m.answers = "0.1.11"
    asks = [("GET", "/ops/models"), ("POST", "/ops/models/realign"), ("POST", f"/ops/versions/{c}/rollback"), ("POST", f"/ops/versions/{c}/promote")]
    for who, want in ((call(people.user), 403), (call(None), 401)):
        for method, path in asks:
            assert (who.get(path) if method == "GET" else who.post(path, {})).status_code == want
    assert m.champion() == c and alias == []


# ---------- 교체의 기록 (이슈 #662) ----------

def test_rolls_of_the_model_carry_what_was_counted_while_they_ran(m):
    """배포와 되돌리기마다, 그동안 물은 수와 실패와 1초 넘긴 수, 누른 때부터 앞 판이 답할 때까지의 시간"""
    first = m.up("0.1.10")
    second = m.up("0.1.11", first)
    assert m.back(second).status_code == 202
    m.undo(second, "0.1.10")
    with m.db.tx() as t:
        t.run("DELETE FROM judge_call_stat WHERE kind = 'probe'")
        up = t.one("SELECT MAX(acted_at) AS at FROM ops_action WHERE action_kind = 'promote' AND engine_version_id = %s AND actor_user_id IS NULL", second)["at"]
        up = up if not isinstance(up, str) else datetime.fromisoformat(up)
        pressed, ended = up + timedelta(seconds=20), up + timedelta(seconds=61)
        t.run("UPDATE ops_action SET acted_at = %s, done_at = %s WHERE action_kind = 'manual_rollback'", pressed, ended)
        t.run("UPDATE ops_notification SET created_at = %s WHERE kind = 'rolled_back'", ended)
        for began, answers in ((up - timedelta(seconds=5), [(True, False), (True, True), (False, True)]), (pressed + timedelta(seconds=8), [(True, False)])):  # 누른 뒤 잠금을 쥐기까지 8초
            for ok, slow in answers:
                call_stat.probe(t, second, began, ok, slow)
        t.insert("uptime_day", day_on=up.date().isoformat(), total=9, failed=0, over_1s=0, gap_s=0, first_at=up - timedelta(seconds=10), last_at=ended, last_failed_at=None, asking=False)
    got = m.ops.get("/ops/rolls").json()
    back, deploy, unmeasured = sorted(got["rolls"], key=lambda r: (r["total"] is None, r["kind"] == "deploy"))
    assert (unmeasured["after_label"], unmeasured["total"], unmeasured["failed"], unmeasured["over_1s"]) == ("0.1.10", None, None, None)  # 물은 적이 없는 교체도 한 줄로 남고, 0 이 아니라 빈 값
    assert [(r["target"], r["kind"], r["before_label"], r["after_label"], r["total"], r["failed"], r["over_1s"], r["back_s"]) for r in (back, deploy)] == [
        ("judge", "rollback", "0.1.11", "0.1.10", 1, 0, 0, 41), ("judge", "deploy", "0.1.10", "0.1.11", 3, 1, 2, None)]
    since = up - timedelta(seconds=10)
    assert got["uptime"]["rolls"] == sum(utc(datetime.fromisoformat(r["began_at"].replace("Z", "+00:00"))) >= utc(since) for r in got["rolls"]) >= 2  # 웹의 교체가 없어도 판정 모델의 것을 셈


def test_a_retry_nobody_measured_does_not_borrow_the_failed_try(m):
    """같은 판의 첫 시도는 재고 실패, 다시 시도는 재지 못하고 성공. 앞 시도의 수가 무중단의 근거로 보이면 안 된다"""
    first = m.up("0.1.10")
    second = m.report("judge@0.1.11", first)
    m.act(second, "promote")
    lock = m.begin(second)
    assert probe_loop.run_once()
    assert m.rolled_back(second, lock, "promote").status_code == 200
    m.age()
    m.act(second, "promote")
    lock = m.begin(second)
    m.promoted(second, lock, "2")
    m.finish(second, lock, "2", "judge@0.1.11")
    [done] = [r for r in m.ops.get("/ops/rolls").json()["rolls"] if r["after_label"] == "0.1.11"]
    assert (done["result"], done["total"], done["failed"], done["over_1s"]) == ("deployed", None, None, None)
    with m.db.read() as db:
        assert [r["total"] for r in call_stat.probed(db) if r["version_id"] == second] == [1, 0]  # 시도마다 한 줄


def test_a_rollback_that_failed_keeps_its_own_count(m):
    """되돌리려다 본래 판으로 남은 것도 교체다. 그때 잰 수가 뒤의 성공에 붙지 않는다. 시작하기 전에 그만둔 것은 교체가 아니다"""
    first = m.up("0.1.10")
    second = m.up("0.1.11", first)
    m.age()
    m.back(second)
    lock = m.begin(second, "rollback")
    assert probe_loop.run_once()
    assert m.rolled_back(second, lock, "barred").status_code == 200
    m.age()
    m.back(second)
    with m.db.tx() as t:
        service.refuse_rollback(t, second, "이미지가 없음")
    m.age()
    m.back(second)
    m.undo(second, "0.1.10")
    backs = [r for r in m.ops.get("/ops/rolls").json()["rolls"] if r["kind"] == "rollback"]
    assert sorted((r["result"], r["before_label"], r["after_label"], r["total"], r["back_s"] is None) for r in backs) == [("failed", "0.1.11", "0.1.10", 1, True), ("rolled_back", "0.1.11", "0.1.10", None, False)]
    assert [h["kind"] for h in m.look()["history"][:3]] == ["rollback", "rollback_failed", "rollback_failed"]


def test_a_slow_answer_while_the_model_changes_is_counted(m, monkeypatch):
    first = m.up("0.1.10")
    second = m.report("judge@0.1.11", first)
    m.act(second, "promote")
    m.begin(second)
    clock = iter([0.0, 1.3])
    monkeypatch.setattr(probe_loop, "time", SimpleNamespace(monotonic=lambda: next(clock, 9.0), sleep=lambda _: None))
    assert probe_loop.run_once()
    with m.db.read() as db:
        [row] = [r for r in call_stat.probed(db) if r["total"]]
    assert (row["total"], row["failed"], row["over_1s"]) == (1, 0, 1)


# ---------- 바뀐 것 한 줄 (이슈 #657) ----------

def test_old_versions_say_what_the_release_record_says():
    """화면의 글이 릴리스 표와 다르면 안 된다. 표의 '(앞의 … )'는 다른 표를 가리키는 말이라 뺀다"""
    text = (Path(__file__).parents[3] / "deploy" / "judge_releases.md").read_text(encoding="utf-8")
    told = {}
    for name, what, *rest in re.findall(r"^\| (R\d[ab]?) \| ([^|]+) \|" + r"([^|]*)\|" * 5, text, re.M):
        if tag := re.search(r"0\.1\.\d+", rest[4]):
            told[tag[0]] = f"{name} {re.sub(r'[(]앞의[^)]*[)]', '', what)}"
    assert set(models.RECORDED) == set(told) and len(told) == 7
    for label, line in told.items():
        assert models.RECORDED[label].startswith(line), label
    assert all("모델과 데이터는 0.1.7과 같음" in models.RECORDED[n] for n in ("0.1.8", "0.1.9"))


def test_each_version_says_what_changed(m):
    m.up("0.1.7")
    assert m.of("0.1.7")["changed"] == models.RECORDED["0.1.7"]
    other = m.up("0.1.30", m.champion())
    with m.db.read() as db:
        assert m.of("0.1.30")["changed"] == models.CHANGE[service.release_of(db, other)["change_kind"]]


# ---------- 어떤 모델인지, 해시 (이슈 #657) ----------

JUDGE = Path(__file__).parents[3] / "judge"


def test_the_live_version_says_which_model_exam_and_hash_it_is(m):
    first = m.up("0.1.7", model_sha256="4d" * 32, devset_sha=DEVSET)
    got = m.of("0.1.7")
    assert (got["release"], got["hash"], got["exam"]) == ("R4", "4d4d4d4d", DEVSET[:8])
    assert got["made"]["learner"].startswith("LightGBM") and len(got["made"]["features"]) == 11 and got["made"]["encoder"] == "E5-small"
    m.up("0.1.30", first, "2")  # 데이터만 바뀐 판은 모델의 짜임이 견준 판과 같다
    assert m.of("0.1.30")["made"] == got["made"] and m.of("0.1.30")["release"] is None


def test_a_model_nobody_recorded_is_not_guessed(m):
    first = m.up("0.1.7")
    second = m.up("0.1.30", first, "2", kind="model")
    m.up("0.1.31", second, "3")  # 모르는 판에서 이은 것도 모른다
    assert m.of("0.1.30")["made"] is None and m.of("0.1.31")["made"] is None


def test_the_record_of_models_follows_the_settings_and_the_release_table():
    """모델의 설정을 바꾸고 MADE 에 적지 않으면 여기서 걸린다"""
    config = yaml.safe_load((JUDGE / "model_config.yaml").read_text(encoding="utf-8"))
    assert list(models.MADE.values())[-1] == (config["learner"], tuple(config["features"]))
    code = (JUDGE / "app" / "model.py").read_text(encoding="utf-8")
    assert models.FEATURE == ast.literal_eval(re.search(r"^FEATURES = ({.*?^})", code, re.M | re.S)[1])
    assert "multilingual-e5-small|" in (JUDGE / "app" / "encoder.py").read_text(encoding="utf-8")
    count = {"0.1.3": ("피처 둘", 2), "0.1.6": ("피처 아홉", 9), "0.1.7": ("피처 아홉에 쓴 연구 프로필 유사도(두 칸)", 11)}
    assert set(count) == set(models.MADE)
    for label, (said, n) in count.items():
        learner, features = models.MADE[label]
        assert said in models.RECORDED[label] and len(features) == n and models.LEARNER[learner].split("(")[0] in models.RECORDED[label]
