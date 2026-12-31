"""릴리스 증거 도구(scripts/judge_drill.py · judge_pod.py)가 실제 기록에서 맞고 틀림을 가르는지 (quickstart §4)."""
import copy
import importlib.util
import json
from pathlib import Path

import httpx
import pytest
from test_pipeline import Pipeline

from fogmap_web.integrations import judge_client
from fogmap_web.modules.m05_judging import call_stat
from fogmap_web.modules.m15_release import service

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
WEB = {"ok": True, "failed": 0, "paths": []}
ASKED = {"total": 50, "failed": 0, "failed_after_first_ok": 0, "first_ok_at": "t", "versions": [["t", "1"]]}


def script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    made = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(made)
    return made


drill, pod = script("judge_drill"), script("judge_pod")


@pytest.fixture
def p(db, people, call, monkeypatch):
    """서버: 방에 뜬 판과 별칭, 학습 기록은 시험이 정한다."""
    made = Pipeline(db, people, call)
    made.room, made.alias, made.runs = None, None, []

    def health():
        with db.read() as t:
            now = made.room and t.one("SELECT model_version FROM release_record WHERE image_tag = %s", made.room)
        return now and {"version": made.room.rpartition(":")[2], "model_version": now["model_version"]}

    def snap():
        monkeypatch.setattr(pod, "registry", lambda: {"alias": made.alias, "runs": list(made.runs)})
        got = json.loads(json.dumps(pod.snapshot(), default=str))
        return {**got, "room": made.room and {"image": made.room, "data_version": "d", "fault": "", "ready": 1}}

    monkeypatch.setattr(judge_client, "health", health)
    made.snap = snap
    return made


def release(p, label, base=None, alias="1", trains=True, **change):
    """CI 의 배포처럼: 기록 → 승격 → 배포 → 마침."""
    change = {"training_commit": "c", **change}
    if trains:
        p.runs.append(f"run-{label}")
    version = p.report(label, base, **change)
    p.act(version, "promote")
    lock = p.begin(version)
    p.promoted(version, lock, alias)
    p.room, p.alias = f"fogmap-judge:{label}", alias
    r = p.step(version, "finish", lock_holder=lock["lock_holder"], image_tag=p.room, image_digest="sha256:x",
               mlflow_alias_version=alias, previous_image_tag=lock["previous"]["image_tag"])
    assert r.status_code == 200, r.text
    return version


def same_model(first, label="1"):
    return {"model_from_version_id": first, "mlflow_run_id": f"run-{label}", "model_sha256": f"sha-{label}",
            "report": {"model_version": f"m-{label}"}, "trains": False}


SAME = object()


def http_of(after):
    """진짜 주소가 마지막에 이번 판을 답한 기록"""
    r = (after["latest"] or {}).get("release") or {}
    return {**ASKED, "completed": True, "path": "/api/v1/judge/check",
            "versions": [["t", "0", "m-0", "d-0"], ["t", (r.get("image_tag") or ":1").rpartition(":")[2], r.get("model_version"), r.get("data_hash")]]}


def wrong(name, before, after, probe=ASKED, web=WEB, http=SAME):
    return [what for what, *_, ok in drill.rows(name, before, after, probe, web, http_of(after) if http is SAME else http) if not ok]


def test_first_release(p):
    before = p.snap()
    assert drill.agree(before) and before["champion"] is None
    release(p, "1")
    after = p.snap()
    early = {**ASKED, "failed": 30}  # 첫 판이 뜨기 전의 503
    assert wrong("R1", before, after, early) == []
    assert wrong("R1", before, after, {**early, "failed_after_first_ok": 1}) == ["판정 요청(worker 안, 보조): 첫 응답 뒤 실패"]
    assert wrong("R1", before, after, None, None) == ["화면·API 요청 실패", "판정 요청(worker 안, 보조): 첫 응답 뒤 실패"]
    # 안쪽 연결부가 멀쩡해도 진짜 주소가 안 되거나 재지 않았거나 옛 판을 답하면 통과하지 않음
    assert wrong("R1", before, after, early, http=None) == ["판정 확인 주소(HTTP): 첫 응답 뒤 실패"]
    assert wrong("R1", before, after, early, http={**http_of(after), "failed": 9, "failed_after_first_ok": 9}) == ["판정 확인 주소(HTTP): 첫 응답 뒤 실패"]
    assert wrong("R1", before, after, early, http={**http_of(after), "versions": []}) == [f"판정 확인 주소가 마지막에 답한 {x}" for x in ("판", "모델", "자료")]
    # 판 번호가 같아도 다른 모델이나 자료가 답하면 통과하지 않음
    for at, what in ((1, "판"), (2, "모델"), (3, "자료")):
        last = list(http_of(after)["versions"][-1])
        last[at] = "다른 것"
        assert wrong("R1", before, after, early, http={**http_of(after), "versions": [last]}) == [f"판정 확인 주소가 마지막에 답한 {what}"]
    # 앞의 성공만 남기고 재던 쪽이 죽었으면 실패가 0이어도 통과하지 않음
    assert wrong("R1", before, after, early, http={**http_of(after), "completed": False}) == ["판정 확인 주소를 끝까지 잼"]
    text = drill.markdown("R1", before, after, early, WEB, drill.rows("R1", before, after, early, WEB, http_of(after)), http_of(after))
    assert "| GET /api/v1/judge/check (토큰) | 50 | 0 |" in text and "놓침@3" in text and "놓침@10" not in text
    assert "모두 맞음" in text and "promote(사람)" in text and "promote(자동)" in text


def test_code_release_keeps_the_training(p):
    first = release(p, "1")
    before = p.snap()
    assert wrong("R2", before, p.snap()) == ["이번에 기록된 새 판"]
    release(p, "2", first, kind="code", **same_model(first))
    after = p.snap()
    assert wrong("R2", before, after) == []
    assert "변화 종류" in wrong("R1b", before, after)
    assert wrong("R2", before, after, {**ASKED, "failed": 1}) == ["판정 요청(worker 안, 보조) 실패"]
    more = copy.deepcopy(after)
    more["mlflow"]["runs"].append("run-extra")
    assert wrong("R2", before, more) == ["새 학습 기록 수"]
    more["mlflow"] = {"error": "ConnectError"}
    assert "새 학습 기록 수" in wrong("R2", before, more)
    astray = copy.deepcopy(after)
    astray["room"]["image"] = "fogmap-judge:1"
    assert wrong("R2", before, astray) == ["이미지·별칭·현행 판이 서로 같은 판"]


def test_release_that_promoted_itself_has_no_approval(p):
    """저절로 승격된 판에는 사람의 승인 기록이 없다. 그 밖의 빈 칸은 그대로 잡는다"""
    before = p.snap()
    release(p, "1")
    after = p.snap()
    after["latest"]["release"]["approval_ref"] = None
    assert wrong("R1", before, after) == []
    after["latest"]["release"]["image_digest"] = None
    assert wrong("R1", before, after) == ["릴리스 기록의 빈 칸"]


def test_data_release_passes_or_is_rejected(p):
    first = release(p, "1")
    before = p.snap()
    p.runs.append("run-bad")
    p.report("bad", first, data_hash="data2", exit_code=1, stage_reached="evaluate", image_tag=None,
             report={"reasons": ["현행 판보다 나쁨"], "cells": {"champion": "fail"}})
    assert wrong("R3", before, p.snap(), None, None) == []  # 떨어져도 남긴 기록이 맞으면 증거다
    before = p.snap()
    release(p, "3", first, alias="2", data_hash="data2")
    assert wrong("R3", before, p.snap()) == []
    assert {"변화 종류", "자료 해시가 앞과 같음"} <= set(wrong("R4", before, p.snap()))


@pytest.mark.parametrize("name", ["R5a", "R5b"])
def test_faults(p, db, name):
    first = release(p, "1")
    p.tick()
    before = p.snap()
    fault = {"kind": "incident", "training_commit": "c", **same_model(first)}
    if name == "R5a":  # 배포 작업이 되돌림
        fault.pop("trains")
        bad = p.report("2", first, **fault)
        p.act(bad, "promote")
        lock = p.begin(bad)
        p.promoted(bad, lock, "1")
        p.rolled_back(bad, lock, "verify")
    else:  # 배포를 마친 뒤 worker 가 되돌림
        fault.pop("training_commit")
        bad = release(p, "2", first, **fault)
        with db.tx() as t:
            call_stat.add(t, "check", bad, attempts=40, attempt_failures=5, request_failed=False)
        p.tick()
        assert "판 상태" in wrong(name, before, p.snap())  # 아직 되돌리지 않음
        with db.tx() as t:
            service.notify(t, "rollback_needed", "실패율", bad)
        p.rolled_back(bad, p.begin(bad, "rollback"), "watch")
        p.room = "fogmap-judge:1"
    after = p.snap()
    assert wrong(name, before, after) == []
    other = {"R5a": "R5b", "R5b": "R5a"}[name]
    assert wrong(other, before, after)
    pressed = copy.deepcopy(after)
    pressed["latest"]["actions"].append({"action_kind": "manual_rollback", "by_person": True, "acted_at": "t"})
    assert wrong(name, before, pressed) == ["사람이 누른 되돌리기 없음"]


def test_finished(p):
    first = release(p, "1")
    p.tick()
    begun = p.snap()
    assert not drill.finished("R2", begun, begun)
    release(p, "2", first, kind="code", **same_model(first))
    assert drill.finished("R2", begun, p.snap()) and not drill.finished("R5b", begun, p.snap())


def test_snapshot_never_takes_a_demo_version_for_the_latest(demo, monkeypatch):
    """시연 판(demo-judge-3, 900000003)은 번호가 늘 가장 커서, 그대로 고르면 새 판의 증거가 시연 판을 보고 나온다."""
    monkeypatch.setattr(pod, "registry", dict)
    monkeypatch.setattr(judge_client, "health", lambda: None)
    with demo.read() as t:
        assert t.scalar("SELECT MAX(engine_version_id) FROM engine_version WHERE kind = 'judge_model'") > 900000000
    assert pod.snapshot()["latest"] is None
    with demo.tx() as t:
        service.new_version(t, "judge_model", "judge@1", False, None)
        second = service.new_version(t, "judge_model", "judge@2", False, None)
    assert pod.snapshot()["latest"]["engine_version_id"] == second


def test_registry_reads_runs_and_alias(monkeypatch):
    def answer(request):
        path = request.url.path.rpartition("/")[2]
        return httpx.Response(200, json={
            "alias": {"model_version": {"version": "3"}}, "get-by-name": {"experiment": {"experiment_id": "1"}},
            "search": {"runs": [{"info": {"run_id": "b"}}, {"info": {"run_id": "a"}}]}}[path])

    real = httpx.Client
    monkeypatch.setattr(pod.httpx, "Client", lambda **kw: real(base_url="http://mlflow", transport=httpx.MockTransport(answer)))
    assert pod.registry() == {"alias": "3", "runs": ["a", "b"]}


def test_probe_counts_and_stops_when_input_closes(monkeypatch):
    answers = iter([RuntimeError("뜨기 전"), "1", "1", ValueError("끊김"), "2"])

    class Input:
        def read(self):
            done.wait(10)

    import threading
    done = threading.Event()

    def check():
        got = next(answers, None)
        if got is None:
            done.set()
            got = "2"
        if isinstance(got, Exception):
            raise got
        return {"version": got}

    monkeypatch.setattr(pod.judge_client, "check", check)
    monkeypatch.setattr(pod.sys, "stdin", Input())
    monkeypatch.setattr(pod, "INTERVAL", 0.001)
    got = pod.probe()
    assert (got["failed"], got["failed_after_first_ok"], [v for _, v in got["versions"]]) == (2, 1, ["1", "2"])
    assert got["total"] >= 6 and [k for _, k in got["failures"]] == ["RuntimeError", "ValueError"]
