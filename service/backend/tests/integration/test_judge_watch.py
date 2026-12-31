"""판정 모델 감시와 되돌리기 (quickstart Q14·R5-b, FR-094·096). 방과 MLflow 는 가짜다."""
import json
from datetime import timedelta

import httpx
import pytest
from room import NS, Room
from test_pipeline import Pipeline

from fogmap_web.integrations import judge_client, k8s
from fogmap_web.integrations.mlflow import Registry
from fogmap_web.modules.m05_judging import call_stat
from fogmap_web.modules.m15_release import rollback, service
from fogmap_web.modules.m18_training import models, rules
from fogmap_web.worker import image_loop, judge_watch


@pytest.fixture
def room(monkeypatch):
    made = Room()
    clock = {"now": 1000.0}
    made.clock = clock
    monkeypatch.setenv("FOGMAP_K8S_NAMESPACE", NS)
    monkeypatch.setattr(k8s, "transport", httpx.MockTransport(made))
    # 판정 모델은 방에 실제로 떠 있는 파드의 판으로 답한다
    monkeypatch.setattr(judge_client, "health", lambda: made.answers and made.live and {"version": made.live.rpartition(":")[2]})
    monkeypatch.setattr(judge_client, "check", lambda: made.checked.append(made.image))
    made.answers, made.checked = True, []
    monkeypatch.setattr(judge_watch, "Registry", made.registry)
    monkeypatch.setattr(judge_watch, "_unready_since", None)
    monkeypatch.setattr(judge_watch, "_retry_at", 0.0)
    monkeypatch.setattr(image_loop, "_lost", {})
    monkeypatch.setattr(judge_watch.time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(judge_watch.time, "sleep", lambda s: clock.__setitem__("now", clock["now"] + s))
    return made


@pytest.fixture
def two(db, people, call, room):
    """판 1 다음에 판 2 가 현행인 상태."""
    p = Pipeline(db, people, call)
    p.first = p.deploy("1", alias="7")
    room.deploy("fogmap-judge:1")
    p.second = p.deploy("2", base=p.first, alias="8")
    room.deploy("fogmap-judge:2")
    room.alias = "8"
    p.tick(100)
    return p


def called(db, version, tried, failed, ago=0):
    with db.tx() as t:
        t.insert("judge_call_stat", window_start=call_stat.window_start(t) - timedelta(seconds=ago), kind="rank",
                 engine_version_id=version, attempts=tried, attempt_failures=failed, request_failures=0)


def went_back(p, room):
    return (p.champion(), room.image, room.alias, p.status(p.second)) == (p.first, "fogmap-judge:1", "7", "rolled_back")


def untouched(p, room):
    return p.champion() == p.second and room.image == "fogmap-judge:2" and room.alias == "8" and room.changes == []


def test_nothing_deployed_nothing_to_do(db, room):
    assert judge_watch.run_once() is False and room.changes == []


def test_healthy_is_left_alone(two, room, db):
    called(db, two.second, 1000, 0)
    assert judge_watch.run_once() is False and untouched(two, room)


@pytest.mark.parametrize("tried, failed, back", [
    (21, 21, True), (20, 20, False),  # 20번을 넘어야 함
    (100, 6, True), (100, 5, False), (40, 2, False), (41, 3, True)])  # 5% 를 넘어야 함
def test_failure_rate(two, room, db, tried, failed, back):
    called(db, two.second, tried, failed)
    assert judge_watch.run_once() is back
    assert went_back(two, room) if back else untouched(two, room)
    if back:
        assert two.kinds("ops_notification", "kind", two.second)[-2:] == ["rollback_needed", "rolled_back"]
        assert two.kinds("ops_action", "action_kind", two.second)[-1] == "auto_rollback"


def test_windows_are_counted_apart(two, room, db):
    """창을 넘겨 합치면 넘지만 한 창으로는 넘지 않는다."""
    with db.tx() as t:
        t.run("UPDATE ops_lock SET last_finished_at = %s", db.now() - timedelta(seconds=700))
    called(db, two.second, 15, 15)
    called(db, two.second, 15, 15, ago=300)
    assert judge_watch.run_once() is False and untouched(two, room)


def test_window_length_is_the_setting(two, room, db):
    with db.tx() as t:  # 299초로 두면 재는 사이 초가 넘어갈 때 300초가 되어 가끔 실패한다
        t.run("UPDATE ops_lock SET last_finished_at = %s", db.now() - timedelta(seconds=280))
        first = call_stat.window_start(t)
        t.run("UPDATE ops_lock SET last_finished_at = %s", db.now() - timedelta(seconds=300))
        second = call_stat.window_start(t)
    assert (db.now() - first).total_seconds() >= 280 and (db.now() - second).total_seconds() <= 5


@pytest.mark.parametrize("key", ["judge.watch_window_s", "judge.min_calls", "judge.error_rate_max"])
def test_blank_setting_only_counts(two, room, db, key):
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = NULL WHERE setting_key = %s", key)
    called(db, two.second, 100, 100)
    assert judge_watch.run_once() is False and untouched(two, room)


def test_other_versions_and_older_failures_do_not_count(two, room, db):
    called(db, two.first, 100, 100)
    called(db, two.second, 100, 100, ago=600)  # 배포가 끝나기 전
    assert judge_watch.run_once() is False and untouched(two, room)


def test_after_rollback_the_old_failures_are_forgotten(two, room, db):
    called(db, two.first, 100, 100)
    called(db, two.second, 100, 100)
    assert judge_watch.run_once() and went_back(two, room)
    before = len(room.changes)
    assert judge_watch.run_once() is False and len(room.changes) == before


def test_no_ready_pod_for_a_while(two, room):
    room.ready = False
    assert judge_watch.run_once() is False
    room.clock["now"] += judge_watch.NOT_READY_SECONDS - 1
    assert judge_watch.run_once() is False and untouched(two, room)
    room.ready = True  # 잠깐 살아나면 처음부터 다시 센다
    judge_watch.run_once()
    room.ready = False
    judge_watch.run_once()
    room.clock["now"] += judge_watch.NOT_READY_SECONDS - 1
    assert judge_watch.run_once() is False and untouched(two, room)
    room.clock["now"] += 1
    heal(room)
    assert judge_watch.run_once() and went_back(two, room)


def heal(room):
    """앞 판으로 바뀌는 순간 파드가 준비된다."""
    good = room._set

    def set_and_ready(template):
        good(template)
        room.ready = True
    room._set = set_and_ready


def test_live_lock_means_hands_off(two, room, db):
    called(db, two.second, 100, 100)
    with db.tx() as t:
        service.notify(t, "rollback_needed", "시험", two.second)
        service.begin(t, two.second, "rollback")  # CI 의 rollback 작업이 먼저 쥠
    assert judge_watch.run_once() is False and untouched(two, room)


def test_operator_request(two, room):
    assert two.act(two.second, "rollback").status_code == 202
    assert judge_watch.run_once() and went_back(two, room)
    assert "auto_rollback" not in two.kinds("ops_action", "action_kind", two.second)


@pytest.mark.parametrize("dies_at", ["rollback_judge", "set_champion", "judge_ready", "rolled_back"])
def test_dies_midway_and_finishes_later(two, room, db, monkeypatch, dies_at):
    called(db, two.second, 100, 100)
    owner = {"set_champion": Registry, "rolled_back": rollback.service}.get(dies_at, k8s)
    with monkeypatch.context() as m:
        def die(*_a, **_k):
            raise KeyboardInterrupt
        m.setattr(owner, dies_at, die)
        with pytest.raises(KeyboardInterrupt):
            judge_watch.run_once()
    assert judge_watch.run_once() is False  # 잠금이 아직 살아 있음
    two.kill()
    assert judge_watch.run_once() and went_back(two, room)


def test_first_version_dies_midway_and_is_cleared(db, people, call, room):
    p = Pipeline(db, people, call)
    version = p.report("1")
    p.act(version, "promote")
    p.promoted(version, p.begin(version), "7")
    room.deploy("fogmap-judge:1")
    room.alias = "7"
    p.kill()
    assert judge_watch.run_once()
    assert (p.champion(), room.judge, room.alias, p.status(version)) == (None, None, None, "rolled_back")
    assert judge_watch.run_once() is False


def test_first_version_failing_has_nowhere_to_go(db, people, call, room):
    p = Pipeline(db, people, call)
    version = p.deploy("1", alias="7")
    room.deploy("fogmap-judge:1")
    p.tick(100)
    called(db, version, 100, 100)
    for _ in range(3):
        assert judge_watch.run_once() is False
    assert p.champion() == version and p.kinds("ops_notification", "kind", version).count("rollback_needed") == 1


def test_unreachable_room_only_alerts(two, room, db):
    called(db, two.second, 100, 100)
    room.down = True
    assert judge_watch.run_once() is False and untouched(two, room)
    assert two.kinds("ops_notification", "kind", two.second)[-1] == "rollback_needed"
    with db.read() as r:
        assert service.lock_state(r)[0] == "free"  # 사람이 rollback 작업을 바로 누를 수 있음


def test_room_comes_back(two, room, db):
    called(db, two.second, 100, 100)
    room.down = True
    assert judge_watch.run_once() is False
    room.down = False
    assert judge_watch.run_once() is False  # 곧바로 두드리지 않음
    room.clock["now"] += judge_watch.RETRY_SECONDS
    assert judge_watch.run_once() and went_back(two, room)


def test_registry_down_midway_is_finished_later(two, room, db):
    called(db, two.second, 100, 100)
    room.mlflow_down = True
    assert judge_watch.run_once() is False
    assert room.image == "fogmap-judge:1" and two.champion() == two.second  # 사용자가 쓰는 파드부터 되돌아감
    assert room.checked == ["fogmap-judge:1"]  # 이름표는 앞 판이 답하는 것을 본 뒤에야 옮기려 함
    room.mlflow_down = False
    room.clock["now"] += judge_watch.RETRY_SECONDS
    assert judge_watch.run_once() is False  # 잠금이 아직 살아 있음
    two.kill()
    assert judge_watch.run_once() and went_back(two, room)


def mute(room, monkeypatch, *tags):
    """이 이미지의 판은 떠도 답하지 않는다"""
    monkeypatch.setattr(judge_client, "health", lambda: room.live and room.live not in tags and {"version": room.live.rpartition(":")[2]} or None)


def test_not_done_until_the_old_version_answers(two, room, db, monkeypatch):
    """파드는 준비됐다는데 웹이 쓰는 주소에서 앞 판이 답하지 않으면 끝났다고 적지 않고 본래 판을 다시 세운다."""
    called(db, two.second, 100, 100)
    mute(room, monkeypatch, "fogmap-judge:1")
    assert judge_watch.run_once() is False and two.champion() == two.second and (room.alias, room.image) == ("8", "fogmap-judge:2")
    assert "rolled_back" not in two.kinds("ops_notification", "kind", two.second)
    mute(room, monkeypatch)
    room.changes.clear()
    for n in range(3):  # 감시는 같은 실패를 되풀이하지 않는다
        called(db, two.second, 100, 100, ago=-300 * (n + 1))
        room.clock["now"] += judge_watch.RETRY_SECONDS
        assert judge_watch.run_once() is False and room.changes == []


def test_nothing_is_opened_until_the_original_answers(two, room, db, monkeypatch):
    """본래 판도 답하지 않으면 별칭도 잠금도 그대로 두고 사람을 부른다. 이어받은 쪽은 뜨지 못한 판으로 다시 가지 않고 본래 판만 다시 세운다."""
    called(db, two.second, 100, 100)
    mute(room, monkeypatch, "fogmap-judge:1", "fogmap-judge:2")
    room.alias = "7"  # 옛 코드가 옮겨 놓은 것
    new = two.report("3", two.second)
    two.act(new, "promote")
    assert judge_watch.run_once() is False
    assert (room.image, room.alias, two.champion()) == ("fogmap-judge:2", "7", two.second)
    with db.read() as r:
        assert service.lock_state(r)[0] == "held"
    assert two.step(new, "begin", mode="release").status_code == 409
    said = two.kinds("ops_notification", "message", two.second)
    assert "사람이 봐야 합니다" in said[-1] and [h["kind"] for h in two.ops.get("/ops/models").json()["history"]] == ["deploy"] * 2
    for _ in range(2):
        two.kill()
        room.changes.clear()
        assert two.step(new, "begin", mode="release").status_code == 409  # 만료돼도 새 배포는 열리지 않는다
        room.clock["now"] += judge_watch.RETRY_SECONDS
        assert judge_watch.run_once() is False and room.changes == [] and room.image == "fogmap-judge:2"
    assert two.kinds("ops_notification", "message", two.second) == said  # 한 번만 부른다
    mute(room, monkeypatch)
    two.kill()
    room.clock["now"] += judge_watch.RETRY_SECONDS
    assert judge_watch.run_once() is False and (room.image, room.alias) == ("fogmap-judge:2", "8")
    with db.read() as r:
        assert service.lock_state(r)[0] == "free"
    assert two.ops.get("/ops/models").json()["history"][0]["kind"] == "rollback_failed"


def test_skips_a_failed_version_in_between(two, room, db):
    """배포하다 실패한 판이 교체 기록에 끼어 있어도 직전 판으로 간다."""
    room.sets.insert(1, {**room.sets[1], "spec": {"template": {**room.sets[1]["spec"]["template"], "spec": {"containers": [{"image": "fogmap-judge:bad"}]}}}})
    called(db, two.second, 100, 100)
    assert judge_watch.run_once() and went_back(two, room)


def test_image_changed_under_us_is_refused(two, room, monkeypatch):
    seen = k8s._judge
    monkeypatch.setattr(k8s, "_judge", lambda: (seen(), room.deploy("fogmap-judge:3"))[0])
    with pytest.raises((k8s.Unavailable, k8s.Unsure)):
        k8s.rollback_judge("fogmap-judge:1")
    assert room.image == "fogmap-judge:3"


def test_not_seeing_the_pods_is_not_a_failure(two, room):
    room.down = True
    judge_watch.run_once()
    room.clock["now"] += 1000
    assert judge_watch.run_once() is False
    room.down = False
    assert untouched(two, room)


# ---------- 더 앞의 판으로 (이슈 #658) ----------

@pytest.fixture
def third(two, room):
    """판 3 이 현행이고 앞에 판 1 과 2."""
    two.third = two.deploy("3", base=two.second, alias="9")
    room.deploy("fogmap-judge:3")
    room.alias = "9"
    two.tick(100)
    return two


def ask(p, to):
    r = p.ops.post(f"/ops/versions/{p.third}/rollback", {"reason": "시험", "to_version_id": to})
    assert r.status_code == 202, r.text


def test_operator_goes_back_two_steps(third, room):
    ask(third, third.first)
    assert judge_watch.run_once()
    assert (third.champion(), room.image, room.alias, third.status(third.third), third.status(third.second)) == (third.first, "fogmap-judge:1", "7", "rolled_back", "promoted")
    assert room.checked == ["fogmap-judge:1"] and judge_watch.run_once() is False


@pytest.mark.parametrize("dies_at", ["rollback_judge", "judge_ready", "set_champion", "rolled_back"])
def test_the_chosen_model_survives_a_crash(third, room, monkeypatch, dies_at):
    """중간에 죽어도 직전 판이 아니라 고른 판으로 이어 간다."""
    ask(third, third.first)
    owner = {"set_champion": Registry, "rolled_back": rollback.service}.get(dies_at, k8s)
    with monkeypatch.context() as patch:
        patch.setattr(owner, dies_at, lambda *_a, **_k: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            judge_watch.run_once()
    third.kill()
    assert judge_watch.run_once() and (third.champion(), room.image, room.alias) == (third.first, "fogmap-judge:1", "7")


def test_a_failing_model_goes_back_one_step_only(third, room, db):
    called(db, third.third, 100, 100)
    assert judge_watch.run_once() and (third.champion(), room.image) == (third.second, "fogmap-judge:2")


def free(db, version):
    with db.read() as r:
        return service.lock_state(r)[0] == "free" and not service.manual_rollback_waiting(r, version)


def history(p):
    return [(h["kind"], h["before"], h["after"]) for h in p.ops.get("/ops/models").json()["history"]]


@pytest.mark.parametrize("lost", ["record", "image"])
def test_a_request_for_a_lost_image_ends_without_a_change(third, room, db, lost):
    """요청을 받은 뒤 교체 기록이나 이미지가 지워짐."""
    ask(third, third.first)
    if lost == "record":
        del room.sets[0]
    else:
        room.gone = {"fogmap-judge:1"}
    assert judge_watch.run_once() and room.changes == [] and third.champion() == third.third and free(db, third.third)
    assert third.kinds("ops_notification", "kind", third.third)[-1] == "failed" and room.jobs == {}
    assert judge_watch.run_once() is False and history(third)[0] == ("rollback_failed", "3", "1")
    ask(third, third.second)  # 남은 판으로는 된다
    assert judge_watch.run_once() and third.champion() == third.second


def test_a_model_that_cannot_start_puts_the_original_back(third, room, db, monkeypatch):
    """12-29 에 겪은 것: 이미지가 없는 줄 모르고 시작해 새 Pod가 ImagePullBackOff. 본래 판으로 두고 잠금을 놓는다."""
    monkeypatch.setattr(image_loop, "present", lambda images: {})  # 미리 알지 못함
    ask(third, third.first)
    room.gone = {"fogmap-judge:1"}
    began = room.clock["now"]
    assert judge_watch.run_once() is False
    assert room.clock["now"] - began < rollback.READY_SECONDS  # 뜨지 못할 것이 분명하면 시간을 다 쓰지 않는다
    assert (third.champion(), room.image, room.live, room.alias, third.status(third.third)) == (third.third, "fogmap-judge:3", "fogmap-judge:3", "9", "promoted")
    assert free(db, third.third) and third.kinds("ops_notification", "kind", third.third)[-1] == "failed"
    got = third.ops.get("/ops/models").json()
    assert got["history"][0]["kind"] == "rollback_failed" and "이미지가 서버에 없어" in got["history"][0]["why"] and got["history"][0]["who"]
    assert got["rollout"]["step"] is None or got["rollout"]["after"] == "3"
    room.changes.clear()
    room.clock["now"] += 10_000
    assert judge_watch.run_once() is False and room.changes == []  # 되풀이하지 않는다
    new = third.report("4", third.third)
    third.act(new, "promote")
    assert third.begin(new)["previous"]["version_id"] == third.third  # 새 배포가 막히지 않는다


def test_a_rollback_left_stuck_by_the_old_code_is_put_right(third, room, db, monkeypatch):
    """옛 코드가 별칭까지 옮겨 놓고 잠금을 쥔 채 멈춘 것을 새 worker 가 이어받는다."""
    monkeypatch.setattr(image_loop, "present", lambda images: {})
    ask(third, third.first)
    third.begin(third.third, "rollback")
    room.gone, room.alias = {"fogmap-judge:1"}, "7"
    k8s.rollback_judge("fogmap-judge:1")
    third.kill()
    assert judge_watch.run_once() is False
    assert (third.champion(), room.image, room.alias) == (third.third, "fogmap-judge:3", "9") and free(db, third.third)


def test_dying_on_the_way_home_still_ends(third, room, db, monkeypatch):
    monkeypatch.setattr(image_loop, "present", lambda images: {})
    ask(third, third.first)
    room.gone = {"fogmap-judge:1"}
    with monkeypatch.context() as patch:
        patch.setattr(rollback.service, "rollback_failed", lambda *_a: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            judge_watch.run_once()
    third.kill()
    room.changes.clear()
    assert judge_watch.run_once() is False and room.image == "fogmap-judge:3" and free(db, third.third)
    assert ("PATCH", "deployments") not in room.changes  # 뜨지 못한 판으로 다시 가지 않는다


@pytest.mark.parametrize("lost", ["record", "image"])
def test_a_failing_model_with_nowhere_to_go_only_alerts(two, room, db, lost):
    called(db, two.second, 100, 100)
    if lost == "record":
        del room.sets[0]
    else:
        room.gone = {"fogmap-judge:1"}
    for _ in range(20):  # 고장이 이어지는 동안 감시는 5초마다 돈다
        room.clock["now"] += judge_watch.IDLE_SECONDS
        assert judge_watch.run_once() is False
    assert untouched(two, room) and free(db, two.second) and len(room.probed) == (0 if lost == "record" else 1)
    assert two.kinds("ops_notification", "kind", two.second)[-1] == "rollback_needed"
    room.gone = set()  # 이미지를 다시 넣음
    room.clock["now"] += image_loop.LOST_SECONDS
    if lost == "image":
        assert judge_watch.run_once() and went_back(two, room) and len(room.probed) == 2


def test_a_person_does_not_wait_for_the_next_look(third, room):
    """없다고 안 것을 간직하는 동안에도 사람이 누르면 다시 본다."""
    room.gone = {"fogmap-judge:1"}
    ask(third, third.first)
    judge_watch.run_once()
    room.gone = set()
    ask(third, third.first)
    assert judge_watch.run_once() and third.champion() == third.first and len(room.probed) == 2


@pytest.mark.parametrize("by", ["operator", "watch"])
def test_a_record_lost_right_after_the_look_does_not_hold_the_lock(third, room, db, monkeypatch, by):
    """사전 확인을 지난 바로 뒤에 교체 기록이 지워짐. 본래 판이 답하는 것을 보고 실패로 끝내, 15분마다 되풀이하지도 새 배포를 막지도 않는다."""
    to = third.first if by == "operator" else third.second
    if by == "operator":
        ask(third, to)
    else:
        called(db, third.third, 100, 100)

    def lose_it(image, again):
        room.sets[:] = [s for s in room.sets if s["spec"]["template"]["spec"]["containers"][0]["image"] != image]
        return False
    monkeypatch.setattr(image_loop, "is_gone", lose_it)
    assert judge_watch.run_once() is False
    assert ("PATCH", "deployments") not in room.changes and room.checked == ["fogmap-judge:3"]  # 본래 판이 답하는 것을 봄
    assert (third.champion(), room.image, room.alias, third.status(third.third)) == (third.third, "fogmap-judge:3", "9", "promoted") and free(db, third.third)
    got = third.ops.get("/ops/models").json()["history"][0]
    assert (got["kind"], got["after"], "기록이 서버에 남아 있지 않음" in got["why"]) == ("rollback_failed", "1" if by == "operator" else "2", True)
    room.changes.clear()
    room.clock["now"] += 10_000
    assert judge_watch.run_once() is False and room.changes == []
    new = third.report("4", third.third)
    third.act(new, "promote")
    assert third.begin(new)["previous"]["version_id"] == third.third


def test_a_record_lost_while_the_worker_was_dead_is_put_right(third, room, db, monkeypatch):
    ask(third, third.first)
    third.begin(third.third, "rollback")
    third.kill()
    del room.sets[0]
    assert judge_watch.run_once() is False and room.image == "fogmap-judge:3" and free(db, third.third)


def test_an_unreachable_room_is_not_a_lost_record(third, room, db, monkeypatch):
    """바꾸려는 순간 방에 닿지 않은 것은 실패로 정하지 않고, 잠금이 만료된 뒤 고른 판으로 이어 간다."""
    ask(third, third.first)
    with monkeypatch.context() as patch:
        patch.setattr(k8s, "rollback_judge", lambda image: (_ for _ in ()).throw(k8s.Unavailable("닿지 않음")))
        assert judge_watch.run_once() is False and not free(db, third.third)
    third.kill()
    room.clock["now"] += judge_watch.RETRY_SECONDS
    assert judge_watch.run_once() and third.champion() == third.first


# ---------- 지워 달라는 요청이 온 자료로 배운 판 ----------

def erase(db, version):
    """그 판이 배운 웹의 자료에, 저장한 뒤 지워 달라는 요청이 옴"""
    row = {"source": "github.com/a/b", "purpose": "목적 글", "item_name": "x"}
    source, goal = rules.marks(row)
    with db.tx() as t:
        who, at = t.scalar("SELECT MIN(user_id) FROM app_user"), db.now()
        t.insert("training_draft", draft_id=1, base_version="R4", exam_sha="e", status="saved", created_by=who, created_at=at)
        t.insert("training_version", version_no=1, draft_id=1, base_version="R4", exam_sha="e", data_hash="web1", row_count=1, added_count=1, removed_count=0, edited_count=0,
                 body=json.dumps(row), saved_by=who, saved_at=at - timedelta(seconds=60))
        t.insert("training_run", run_no=1, version_no=1, version_label="judge@web", state="passed", data_hash="web1", engine_version_id=version, asked_by=who, asked_at=at, moved_at=at)
        t.insert("training_erasure", erasure_no=1, draft_id=1, source_key=source, goal_key=goal, reason="본인 요청", asked_by=who, asked_at=at)


def stayed(p, room, db):
    """본래 판 그대로이고 막힌 것이 없음"""
    return (p.champion(), room.image, room.alias, p.status(p.third)) == (p.third, "fogmap-judge:3", "9", "promoted") and free(db, p.third)


def test_an_erasure_after_the_request_stops_the_rollback(third, room, db):
    """요청 접수 → 지워 달라는 요청 → worker 실행."""
    ask(third, third.first)
    erase(db, third.first)
    assert judge_watch.run_once() and room.changes == [] and room.probed == [] and stayed(third, room, db)
    got = third.ops.get("/ops/models").json()["history"][0]
    assert (got["kind"], got["before"], got["after"]) == ("rollback_failed", "3", "1") and models.ERASED in got["why"] and got["who"]
    assert judge_watch.run_once() is False
    r = third.ops.post(f"/ops/versions/{third.third}/rollback", {"reason": "시험", "to_version_id": third.first})
    assert (r.status_code, r.json()["message"]) == (409, models.ERASED)
    ask(third, third.second)  # 다른 판으로는 된다
    assert judge_watch.run_once() and third.champion() == third.second


def test_an_erasure_just_before_the_lock_changes_nothing(third, room, db, monkeypatch):
    """worker 가 본 뒤, 잠금을 쥐기 전에 옴."""
    ask(third, third.first)
    seen = k8s.judge_image
    with monkeypatch.context() as patch:
        patch.setattr(k8s, "judge_image", lambda: (erase(db, third.first), seen())[1])
        assert judge_watch.run_once() is False
    with db.read() as r:
        assert service.lock_state(r)[0] == "free"
    assert room.changes == [] and third.champion() == third.third
    room.clock["now"] += judge_watch.RETRY_SECONDS
    assert judge_watch.run_once() and room.changes == [] and stayed(third, room, db)


def test_an_erasure_while_the_pods_change_brings_the_original_back(third, room, db, monkeypatch):
    ask(third, third.first)
    came = []

    def check():
        if not came:
            came.append(room.live)
            erase(db, third.first)
    monkeypatch.setattr(judge_client, "check", check)
    assert judge_watch.run_once() is False and came == ["fogmap-judge:1"] and room.live == "fogmap-judge:3" and stayed(third, room, db)
    assert history(third)[0] == ("rollback_failed", "3", "1")


@pytest.mark.parametrize("dies_at", ["rollback_judge", "judge_ready"])
def test_an_erasure_while_the_worker_was_dead_brings_the_original_back(third, room, db, monkeypatch, dies_at):
    ask(third, third.first)
    with monkeypatch.context() as patch:
        patch.setattr(k8s, dies_at, lambda *_a: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            judge_watch.run_once()
    erase(db, third.first)
    third.kill()
    room.checked.clear()
    assert judge_watch.run_once() is False and room.checked == ["fogmap-judge:3"] and stayed(third, room, db)


def test_a_failing_model_does_not_go_back_to_erased_data_by_itself(third, room, db):
    called(db, third.third, 100, 100)
    erase(db, third.second)
    for _ in range(3):
        room.clock["now"] += judge_watch.RETRY_SECONDS
        assert judge_watch.run_once() is False
    assert room.changes == [] and stayed(third, room, db)
    said = third.kinds("ops_notification", "message", third.third)
    assert sum(models.ERASED in x and "사람이 봐야 합니다" in x for x in said) == 1


def test_the_ci_rollback_is_held_to_the_same_rule(third, room, db):
    ask(third, third.first)
    erase(db, third.first)
    r = third.step(third.third, "begin", mode="rollback")
    assert (r.status_code, r.json()["message"]) == (409, models.ERASED)
    with db.read() as t:
        assert service.lock_state(t)[0] == "free"


def test_a_dead_deploy_still_returns_to_the_model_it_replaced(third, room, db):
    """배포하다 멈춘 것을 치우는 일은 막지 않는다. 돌아갈 판은 방금까지 답하던 판이다."""
    new = third.report("4", third.third)
    third.act(new, "promote")
    third.promoted(new, third.begin(new), "10")
    room.deploy("fogmap-judge:4")
    room.alias = "10"
    erase(db, third.third)
    third.kill()
    assert judge_watch.run_once() and (third.champion(), room.image, room.alias) == (third.third, "fogmap-judge:3", "9")


# ---------- 화면이 읽을 이미지의 기록 ----------

def later(db, **past):
    """본 때와 물은 때를 앞으로 밀기"""
    with db.tx() as t:
        for column, seconds in past.items():
            t.run(f"UPDATE judge_image_look SET {column} = %s WHERE {column} IS NOT NULL", t.scalar("SELECT asked_at FROM judge_image_look") - timedelta(seconds=seconds))


def test_the_images_are_noted_for_the_screen(third, room, db):
    def kept():
        with db.read() as r:
            return service.images_kept(r)

    def locked(label):
        return next(v for v in third.ops.get("/ops/models").json()["versions"] if v["label"] == label)["back"]["why_not"]
    room.gone = {"fogmap-judge:1"}
    assert locked("1") is None  # 아직 본 적이 없으면 막지 않는다
    image_loop.run_once()
    assert kept() == {"fogmap-judge:1": False, "fogmap-judge:2": True, "fogmap-judge:3": True} and room.jobs == {} and room.changes == []
    assert (locked("1"), locked("2")) == (service.NO_IMAGE, None)
    room.gone, room.down = {"fogmap-judge:1", "fogmap-judge:2"}, True
    later(db, looked_at=600)
    image_loop.run_once()
    assert kept()["fogmap-judge:2"] is True  # 못 본 것은 없어진 것이 아니다
    room.down = False
    del room.sets[0]
    later(db, looked_at=600)
    image_loop.run_once()
    assert kept() == {"fogmap-judge:2": False, "fogmap-judge:3": True} and locked("1") == service.NOT_KEPT


def test_the_shared_server_is_asked_only_while_someone_looks(third, room, db):
    """함께 쓰는 서버. 화면이 닫혀 있으면 확인용 파드를 띄우지 않고, 열려 있어도 10분에 한 번. 실패해도 곧바로 다시 하지 않는다."""
    for _ in range(3):
        image_loop.run_once()
    assert room.probed == []
    for _ in range(5):
        third.ops.get("/ops/models")
        image_loop.run_once()
    assert len(room.probed) == 1
    later(db, looked_at=600, asked_at=61)
    image_loop.run_once()
    assert len(room.probed) == 1  # 본 지 오래됐어도 아무도 보지 않음
    room.down = True
    third.ops.get("/ops/models")
    image_loop.run_once()
    room.down = False
    image_loop.run_once()
    assert len(room.probed) == 1


def test_an_image_nobody_could_check_is_not_locked(third, room, db, monkeypatch):
    monkeypatch.setattr(k8s, "images_here", lambda name: {})
    third.ops.get("/ops/models")
    image_loop.run_once()
    with db.read() as r:
        assert set(service.images_kept(r).values()) == {None} and service.why_not_to(r, third.first) is None
    assert room.jobs == {}


def test_no_deploy_without_a_way_back(two, room, db):
    """배포가 실패하면 지금 판으로 돌아가야 한다. 그 이미지가 없으면 시작하지 않고 까닭을 보인다."""
    def look(*gone):
        room.gone = set(gone)
        two.ops.get("/ops/models")
        later(db, looked_at=600)
        image_loop.run_once()
    new = two.report("3", two.second)
    look("fogmap-judge:2")
    got = two.act(new, "promote")
    assert got.status_code == 409 and "돌아갈 수 없습니다" in got.json()["message"]
    look()
    assert two.act(new, "promote").status_code == 200
    look("fogmap-judge:2")  # 누른 뒤에 지워짐
    assert two.step(new, "begin", mode="release").status_code == 409


def closed_screen_said_gone(p, room, db, tag):
    """화면이 열려 있을 때 이미지가 없는 것으로 적고, 닫힌 뒤 이미지가 돌아옴"""
    p.ops.get("/ops/models")
    room.gone = {tag}
    image_loop.run_once()
    with db.read() as r:
        assert service.images_kept(r)[tag] is False
    room.gone = set()


def noted(db, tag):
    with db.read() as r:
        return service.images_kept(r)[tag]


def test_an_image_that_came_back_does_not_hold_a_request(third, room, db):
    """접수된 되돌리기. 화면을 다시 열지 않아도 바꾸기 직전에 본 것으로 판단한다."""
    ask(third, third.first)
    closed_screen_said_gone(third, room, db, "fogmap-judge:1")
    assert judge_watch.run_once() and (third.champion(), room.image, room.alias) == (third.first, "fogmap-judge:1", "7") and noted(db, "fogmap-judge:1") is True


def test_an_image_that_came_back_does_not_hold_the_automatic_rollback(two, room, db):
    called(db, two.second, 100, 100)
    closed_screen_said_gone(two, room, db, "fogmap-judge:1")
    assert judge_watch.run_once() and went_back(two, room)


@pytest.mark.parametrize("how", ["silent", "refused"])
def test_an_old_record_does_not_hold_what_cannot_be_checked(third, room, db, monkeypatch, how):
    """지금 볼 수 없으면 낡은 기록을 믿지 않는다. 정말 없으면 뜨지 못해 본래 판으로 돌아온다."""
    ask(third, third.first)
    closed_screen_said_gone(third, room, db, "fogmap-judge:1")
    if how == "silent":
        monkeypatch.setattr(k8s, "images_here", lambda name: {})
    else:
        monkeypatch.setattr(k8s, "create_job", lambda manifest: (_ for _ in ()).throw(k8s.Unavailable("자리가 없음")))
    assert judge_watch.run_once() and third.champion() == third.first


def test_an_image_that_just_went_is_noted_for_the_screen(third, room, db):
    third.ops.get("/ops/models")
    image_loop.run_once()
    ask(third, third.first)
    room.gone = {"fogmap-judge:1"}
    assert judge_watch.run_once() and room.changes == [] and noted(db, "fogmap-judge:1") is False
    r = third.ops.post(f"/ops/versions/{third.third}/rollback", {"reason": "시험", "to_version_id": third.first})
    assert (r.status_code, r.json()["message"]) == (409, service.NO_IMAGE)


def test_reading_no_record_at_all_locks_every_model(third, room, db):
    """다 읽었는데 하나도 없는 것은 '아직 모름'이 아니다. 모든 앞 판이 잠기고 까닭이 보인다."""
    def locks():
        return {v["label"]: v["back"]["why_not"] for v in third.ops.get("/ops/models").json()["versions"] if v["back"]}

    def kept():
        with db.read() as r:
            return service.images_kept(r)
    room.sets, room.down = [], True
    assert locks() == {"1": None, "2": None}
    image_loop.run_once()  # 읽지 못함
    assert kept() is None and locks() == {"1": None, "2": None}
    room.down = False
    later(db, looked_at=600)
    image_loop.run_once()
    assert kept() == {} and locks() == {"1": service.NOT_KEPT, "2": service.NOT_KEPT} and room.probed == []
    for to in (third.first, third.second, None):
        r = third.ops.post(f"/ops/versions/{third.third}/rollback", {"reason": "시험", "to_version_id": to})
        assert (r.status_code, r.json()["message"]) == (409, service.NOT_KEPT)
    room.deploy("fogmap-judge:3")  # 다시 읽어 기록이 보이면 그것대로
    later(db, looked_at=600)
    image_loop.run_once()
    assert kept() == {"fogmap-judge:3": True}
