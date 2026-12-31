"""서비스 상태 (이슈 #674): 화면이 열려 있는 동안만 worker 가 방을 읽고, api 는 남긴 것을 보인다. 방은 가짜다."""
import json
from datetime import datetime, timedelta, timezone

from types import SimpleNamespace

import httpx
import pytest

from fogmap_web.db.connection import utc
from fogmap_web.integrations import cgroup, k8s
from fogmap_web.modules.m15_release import state
from fogmap_web.worker import state_loop

SEE = "/ops/state"
T0 = datetime(2026, 12, 29, 6, 37, 0, tzinfo=timezone.utc)
SECRET = "아무에게도-보이면-안-됨"


def pod(name, image="my-namespace/fogmap-web:0.1.49", ready=True, box_state=None, **status):
    return {"metadata": {"name": name, "labels": {"app": name.rsplit("-", 1)[0], "private": SECRET}, "annotations": {"x": SECRET}},
            "spec": {"containers": [{"name": "api", "image": f"registry.example:5000/{image}", "env": [{"name": "FOGMAP_DB_PASSWORD", "value": SECRET}]}], "volumes": [{"name": SECRET}]},
            "status": {"phase": "Running", "startTime": "2026-12-29T05:37:00Z", "podIP": "10.9.8.7",
                       "containerStatuses": [{"name": "api", "ready": ready, "restartCount": 0, "image": image, "state": box_state or {"running": {}}}], **status}}


def deployment(name="fogmap-web", want=1, **status):
    return {"metadata": {"name": name, "generation": 3}, "spec": {"replicas": want, "template": {"spec": {"containers": [{"name": "api", "image": "my-namespace/fogmap-web:0.1.49", "env": [{"value": SECRET}]}]}}},
            "status": {"observedGeneration": 3, "replicas": want, "updatedReplicas": want, "readyReplicas": want, "availableReplicas": want, **status}}


def event(reason, kind="Warning", at="2026-12-29T06:37:00Z", count=1, message="글", about="fogmap-judge-x"):
    return {"metadata": {"creationTimestamp": at}, "type": kind, "reason": reason, "message": message, "count": count, "lastTimestamp": at, "involvedObject": {"kind": "Pod", "name": about}}


class Room:
    def __init__(self):
        self.pods, self.deployments, self.events, self.calls, self.down = [pod("fogmap-web-a")], [deployment()], [], [], None

    def __call__(self, request):
        assert request.method == "GET"
        self.calls.append(request.url.path.rpartition("/")[2])
        if self.down:
            return httpx.Response(self.down)
        return httpx.Response(200, json={"items": getattr(self, self.calls[-1])})


@pytest.fixture
def room(db, monkeypatch):
    made = Room()
    monkeypatch.setattr(k8s, "transport", httpx.MockTransport(made))
    monkeypatch.setenv("FOGMAP_K8S_NAMESPACE", "my-namespace")
    monkeypatch.setattr(cgroup, "usage", lambda: dict(USE))
    monkeypatch.setattr(state, "now", lambda: made.at)
    made.at = T0
    return made


USE = {"cpu_milli": 120, "cpu_limit": 500, "mem_mib": 200, "mem_limit": 512}


@pytest.fixture
def ops(people, call, room):
    return call(people.operator)


def look(ops, room):
    """화면을 열고, worker 가 한 번 돌고, 화면이 다시 묻는다"""
    ops.get(SEE)
    state_loop.run_once()
    r = ops.get(SEE)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_room_is_read_only_while_someone_looks(ops, room):
    state_loop.run_once()
    assert room.calls == []                                             # 아무도 보지 않음
    first = ops.get(SEE).json()
    assert (first["read_at"], first["is_old"], first["pods"], room.calls) == (None, True, [], [])      # api 는 방을 부르지 않는다
    state_loop.run_once(), state_loop.run_once()
    assert sorted(room.calls) == ["deployments", "events", "pods"]      # 10초에 한 번
    room.at += timedelta(seconds=10)
    state_loop.run_once()
    assert len(room.calls) == 6
    room.at += timedelta(seconds=31)                                    # 화면을 닫은 뒤
    state_loop.run_once()
    assert len(room.calls) == 6


def test_a_pod_that_cannot_get_its_image_comes_first_and_says_why(ops, room):
    """12-29 15:37 의 일: 되돌리기가 이미지를 받지 못해 멈췄는데 화면 어디에도 보이지 않았다"""
    waiting = {"waiting": {"reason": "ImagePullBackOff", "message": 'Back-off pulling image "my-namespace/fogmap-judge:0.1.6"'}}
    room.pods = [pod("fogmap-a"), pod("fogmap-judge-x", "my-namespace/fogmap-judge:0.1.6", ready=False, box_state=waiting, phase="Pending")]
    room.deployments = [deployment("fogmap-judge", updatedReplicas=1, replicas=2, conditions=[{"type": "Progressing", "status": "False", "reason": "ProgressDeadlineExceeded", "message": "has timed out progressing"}])]
    room.events = [event("Pulled", "Normal", "2026-12-29T06:40:00Z"), event("Failed", at="2026-12-29T06:30:00Z", count=7), event("BackOff", at="2026-12-29T06:36:00Z")]
    got = look(ops, room)
    assert (got["pods"][0]["name"], got["pods"][0]["trouble"], got["pods"][0]["ready"]) == (
        "fogmap-judge-x", {"box": "api", "reason": "ImagePullBackOff", "message": "이미지 받기를 미룸"}, 0)
    assert got["pods"][0]["images"] == ["fogmap-judge:0.1.6"] and got["pods"][1]["trouble"] is None
    assert (got["deployments"][0]["moving"], got["deployments"][0]["stuck"]) == (True, "ProgressDeadlineExceeded")
    assert [(e["reason"], e["warning"], e["count"]) for e in got["events"]] == [("BackOff", True, 1), ("Failed", True, 7), ("Pulled", False, 1)]


@pytest.mark.parametrize("made, reason", [
    (pod("p", box_state={"waiting": {"reason": "CrashLoopBackOff"}}), "CrashLoopBackOff"), (pod("p", box_state={"terminated": {"reason": "OOMKilled", "exitCode": 137}}), "OOMKilled"),
    (pod("p", initContainerStatuses=[{"name": "db-apply", "state": {"terminated": {"exitCode": 1}}}]), "Error"), (pod("p", phase="Failed", reason="Evicted", containerStatuses=[]), "Evicted"),
    (pod("p", phase="Pending", containerStatuses=[], conditions=[{"type": "PodScheduled", "status": "False", "reason": "Unschedulable", "message": "0/1 nodes"}]), "Unschedulable"),
    (pod("p", box_state={"waiting": {"reason": "ContainerCreating"}}, phase="Pending"), None), (pod("p", initContainerStatuses=[{"name": "db-apply", "state": {"terminated": {"reason": "Completed", "exitCode": 0}}}]), None),
    (pod("p", ready=False), None)])
def test_every_way_a_pod_fails_and_getting_ready_is_not_one(ops, room, made, reason):
    room.pods = [made]
    trouble = look(ops, room)["pods"][0]["trouble"]
    assert (trouble and trouble["reason"]) == reason


def test_a_pod_that_is_leaving_is_not_trouble(ops, room):
    gone = pod("p", box_state={"terminated": {"exitCode": 143}})
    gone["metadata"]["deletionTimestamp"] = "2026-12-29T06:37:00Z"
    room.pods = [gone]
    assert (look(ops, room)["pods"][0]["phase"], look(ops, room)["pods"][0]["trouble"]) == ("Terminating", None)


@pytest.mark.parametrize("status, moving", [({}, False), ({"updatedReplicas": 0}, True), ({"replicas": 2}, True), ({"availableReplicas": 0}, True), ({"observedGeneration": 2}, True)])
def test_a_rollout_that_has_not_ended(ops, room, status, moving):
    room.deployments = [deployment(**status)]
    assert look(ops, room)["deployments"][0]["moving"] is moving


LEAK = "FOGMAP_DB_" + "PASS" + "WORD=" + "hunter2-" + "abc"  # 비밀값 꼴의 글. 저장소의 비밀값 검사에 걸리지 않게 나눠 적음


@pytest.mark.parametrize("text", [LEAK, f"Readiness probe failed: HTTP probe failed with statuscode: 503 {LEAK}", f"dial tcp: connection refused {LEAK}", f"manifest for {LEAK} not found", "HunterTwoAbc", f"back-off 5m0s restarting failed container={LEAK}"])
def test_what_a_program_printed_never_leaves_the_room(ops, room, db, text):
    """종료 글(terminationMessage), 확인 실패의 응답, 사건 글에는 프로그램이 찍은 것이 그대로 든다. 까닭의 이름 자리도 꼴이 다르면 옮기지 않는다"""
    late = [{"type": "Progressing", "status": "False", "reason": text, "message": text}]
    room.pods = [pod("p1", box_state={"terminated": {"reason": "Error", "exitCode": 3, "message": text}}), pod("p2", box_state={"waiting": {"reason": text, "message": text}}),
                 pod("p3", phase="Failed", reason=text, message=text, containerStatuses=[]), pod("p4", containerStatuses=[], conditions=[{"type": "PodScheduled", "status": "False", "reason": text, "message": text}])]
    room.deployments, room.events = [deployment(conditions=late)], [event("Unhealthy", message=text), event(text, message=text)]
    got = look(ops, room)
    with db.read() as r:
        kept = r.scalar("SELECT body FROM service_state")
    assert len(got["events"]) == 2 and sum(p["trouble"] is not None for p in got["pods"]) == 4
    assert not any(word in told for word in ("hunter2", "HunterTwoAbc") for told in (kept, json.dumps(got, ensure_ascii=False)))
    assert "Unknown" in {e["reason"] for e in got["events"]} and got["deployments"][0]["stuck"] == "Unknown"
    assert next(p for p in got["pods"] if p["name"] == "p1")["trouble"]["message"].startswith("끝 코드 3")


@pytest.mark.parametrize("text, says", [
    ("Readiness probe failed: HTTP probe failed with statuscode: 503", "준비 확인에 실패. 응답 503"), ("0/1 nodes are available: 1 Insufficient memory.", "메모리가 모자람"),
    ('Get "http://10.9.8.7:8080/health": dial tcp 10.9.8.7:8080: connect: connection refused', "연결이 거절됨"), ("아무도 모르는 글", ""), (None, "")])
def test_known_words_are_told_in_ours(ops, room, text, says):
    room.events = [event("Unhealthy", message=text)]
    assert look(ops, room)["events"][0]["message"] == says


def test_restarts_of_the_boxes_that_prepare_are_counted(ops, room):
    """DB 를 준비하는 컨테이너가 되풀이해 멈추면 까닭만 보이고 수는 0 이던 것"""
    room.pods = [pod("p", phase="Pending", initContainerStatuses=[{"name": "db-apply", "restartCount": 4, "state": {"waiting": {"reason": "CrashLoopBackOff"}}}])]
    room.pods[0]["status"]["containerStatuses"][0]["restartCount"] = 2
    assert look(ops, room)["pods"][0]["restarts"] == 6


def test_the_pod_that_looks_for_old_images_is_not_trouble(ops, room):
    """되돌릴 옛 판의 이미지가 없으면 확인용 Pod 가 일부러 멈춘다(#658). 줄로는 보이되 고장도 경고도 아니다. 같은 까닭이라도 진짜 Pod 는 고장이다"""
    absent = {"waiting": {"reason": "ErrImageNeverPull", "message": "Container image is not present with pull policy of Never"}}
    check = "fogmap-image-check-1a2b3c4d"
    room.pods = [pod(f"{check}-x9z", "my-namespace/fogmap-judge:0.1.5", ready=False, box_state=absent, phase="Pending"), pod("fogmap-web-a")]
    room.events = [event("ErrImageNeverPull", about=f"{check}-x9z"), event("BackoffLimitExceeded", about=check), event("Pulled", "Normal", about="fogmap-web-a")]
    got = look(ops, room)
    assert [(p["name"], p["check"], p["trouble"]) for p in got["pods"]] == [("fogmap-web-a", False, None), (f"{check}-x9z", True, None)]
    assert [e["reason"] for e in got["events"]] == ["Pulled"]
    room.at += timedelta(seconds=11)
    room.pods = [pod("fogmap-judge-x", ready=False, box_state=absent, phase="Pending")]
    assert look(ops, room)["pods"][0]["trouble"]["reason"] == "ErrImageNeverPull"


def test_two_first_looks_at_once_are_both_answered(room, db):
    """처음 여는 두 요청이 나란히: 둘 다 고칠 줄도, 있는 줄도 보지 못한 채 넣는다"""
    with db.tx() as t:
        blind = SimpleNamespace(kind=t.kind, one=lambda *_: None, insert=t.insert, run=lambda sql, *args: 0 if sql.startswith("UPDATE") else t.run(sql, *args))
        state.watch(blind)
        room.at += timedelta(seconds=5)
        state.watch(blind)
        [row] = t.all("SELECT row_no, watched_at FROM service_state")
    assert utc(row["watched_at"]) == room.at


def test_looking_again_keeps_what_was_read(ops, room):
    first = look(ops, room)
    assert ops.get(SEE).json()["pods"] == first["pods"] != []


def test_images_pinned_by_digest_look_different(ops, room):
    a, b = "a1" * 32, "b2" * 32
    room.pods = [pod("p1", f"x/nginx@sha256:{a}"), pod("p2", f"x/nginx@sha256:{b}"), pod("p3", f"x/nginx:1.30@sha256:{a}")]
    assert [p["images"] for p in look(ops, room)["pods"]] == [["nginx@sha256:a1a1a1a1a1a1"], ["nginx@sha256:b2b2b2b2b2b2"], ["nginx:1.30@sha256:a1a1a1a1a1a1"]]


def test_every_box_of_a_pod_is_named(ops, room):
    """한 Pod 에서 일부만 잰 것을 화면이 가려낼 수 있게"""
    room.pods[0]["spec"]["containers"].append({"name": "front", "image": "x/y:1"})
    assert look(ops, room)["pods"][0]["boxes"] == ["api", "front"]


def test_no_secret_leaves_the_room(ops, room, db):
    text = json.dumps(look(ops, room), ensure_ascii=False)
    with db.read() as r:
        kept = r.scalar("SELECT body FROM service_state")
    for word in (SECRET, "FOGMAP_DB_PASSWORD", "10.9.8.7", "registry.example"):
        assert word not in text and word not in kept


def test_when_the_room_cannot_be_read_the_old_picture_is_called_old(ops, room):
    look(ops, room)
    room.down, room.at = 403, room.at + timedelta(seconds=15)
    got = look(ops, room)
    assert (got["pods"][0]["name"], got["is_old"]) == ("fogmap-web-a", False) and "403" in got["why_not"]
    room.at += timedelta(seconds=30)
    assert look(ops, room)["is_old"] is True
    room.down, room.at = None, room.at + timedelta(seconds=11)
    got = look(ops, room)
    assert (got["is_old"], got["why_not"]) == (False, None)


def test_two_workers_read_once(ops, room, db):
    ops.get(SEE)
    with db.tx() as t:
        assert state.due(t) and not state.due(t)


def test_what_each_container_uses(ops, room, db):
    got = look(ops, room)
    assert {u["box_name"]: (u["cpu_milli"], u["mem_mib"], u["mem_limit"]) for u in got["uses"]} == {"api": (120, 200, 512), "worker": (120, 200, 512)}
    room.at += timedelta(seconds=61)                                    # 지난 것은 보이지 않는다. 지금 물은 api 만
    assert [u["box_name"] for u in ops.get(SEE).json()["uses"]] == ["api"]


def test_not_measured_is_not_zero(ops, room, monkeypatch):
    monkeypatch.setattr(cgroup, "usage", lambda: dict.fromkeys(USE))
    assert look(ops, room)["uses"] == []


def test_only_operators(people, call, room):
    assert call(people.user).get(SEE).status_code == 403 and call(None).get(SEE).status_code == 401


# ---------- 스스로 재기 ----------

@pytest.fixture
def box(tmp_path, monkeypatch):
    def write(**files):
        for name, text in files.items():
            (tmp_path / name.replace("_", ".")).write_text(text, encoding="utf-8")
    monkeypatch.setattr(cgroup, "ROOT", tmp_path)
    monkeypatch.setattr(cgroup, "_last", None)
    return write


def test_cpu_and_memory_come_from_the_files_of_this_container(box, monkeypatch):
    clock = iter([10.0, 11.0])
    monkeypatch.setattr(cgroup.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(cgroup.time, "sleep", lambda _: box(cpu_stat="usage_usec 1250000\nuser_usec 1"))
    box(cpu_stat="usage_usec 1000000\nuser_usec 1", cpu_max="50000 100000", memory_current=str(300 << 20), memory_stat=f"anon 1\ninactive_file {100 << 20}", memory_max=str(512 << 20))
    assert cgroup.usage() == {"cpu_milli": 250, "cpu_limit": 500, "mem_mib": 200, "mem_limit": 512}


def test_cpu_that_cannot_be_read_the_second_time_is_unknown(box, monkeypatch):
    """첫 읽기와 둘째 읽기 사이에 파일이 사라짐. 화면이 500 이 되지 않고, 틀린 값도 남지 않는다"""
    box(cpu_stat="usage_usec 1000000", memory_current=str(10 << 20))
    monkeypatch.setattr(cgroup.time, "sleep", lambda _: (cgroup.ROOT / "cpu.stat").unlink())
    got = cgroup.usage()
    assert (got["cpu_milli"], got["mem_mib"], cgroup._last) == (None, 10, None)
    clock = iter([10.0, 11.0])
    monkeypatch.setattr(cgroup.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(cgroup.time, "sleep", lambda _: box(cpu_stat="usage_usec 1250000"))
    box(cpu_stat="usage_usec 1000000")
    assert cgroup.usage()["cpu_milli"] == 250  # 다음에는 처음부터 다시 잰다


def test_no_limit_and_no_files_are_unknown(box):
    assert cgroup.usage() == dict.fromkeys(USE)
    box(memory_current=str(10 << 20), memory_max="max", cpu_max="max 100000")
    assert cgroup.usage() == {"cpu_milli": None, "cpu_limit": 0, "mem_mib": 10, "mem_limit": 0}  # 한도 없음(0)은 읽지 못함(None)과 다르다
