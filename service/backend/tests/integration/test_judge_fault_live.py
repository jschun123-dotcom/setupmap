"""R5a, R5b 를 진짜 판정 서버(HTTP), 진짜 연결부, 진짜 감시, 진짜 재는 도구로 돌린다.

다른 시험은 실패 수를 표에 바로 넣는다. 그러면 0.2초마다 부를 때 실패율이 5%를 넘는지, 다시 부르면 정말 성공하는지는 보지 못한다.
가짜는 쿠버네티스와 MLflow, 그리고 모델이 내는 점수뿐이다.
"""
import json
import re
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import uvicorn
from room import NS, Room
from test_judge_ci_to_server import ServerApi, chain, ci, w  # noqa: F401  chain, w: fixture
from test_judge_drill import WEB, drill, pod
from test_pipeline import Pipeline

from fogmap_web.integrations import judge_client, k8s
from fogmap_web.modules.m15_release import service
from fogmap_web.worker import judge_watch

JUDGE = Path(__file__).resolve().parents[3] / "judge"
TOKEN = "test-only-token"
pause = time.sleep  # w(fixture)가 time.sleep 을 가짜로 바꿔도 여기서는 정말 쉼. 쉬지 않고 돌면 서버를 띄우는 스레드가 차례를 얻지 못함(#464)


class Scores:
    """모델 자리. 점수만 지어내고 나머지 길(토큰, 입력 검사, 장애 넣기, 준비)은 진짜 app/main.py 가 한다"""
    version = "m-new"

    def confidence(self, purpose, names, kinds):
        return [0.5] * len(names)

    def table(self, *a):
        return None

    def rank(self, purpose, names, kinds, x):
        return [(i, 0.5) for i in range(len(names))]


@pytest.fixture
def serve(monkeypatch):
    """(판, 장애) → 주소. 파드 하나처럼 띄운다"""
    monkeypatch.syspath_prepend(str(JUDGE))
    # 고른 까닭 글은 모델 셈이라 이 시험과 상관없고, 웹의 시험 환경에 없는 numpy 를 부른다
    monkeypatch.setitem(sys.modules, "app.reason", type(sys)("app.reason"))
    sys.modules["app.reason"].reasons = lambda predictor, x: [""] * 200
    from app import main as serving
    up = []

    def start(version, fault):
        for k, v in {"FOGMAP_JUDGE_TOKEN": TOKEN, "JUDGE_VERSION": version, "JUDGE_FAULT": fault}.items():
            monkeypatch.setenv(k, v)
        made = serving.create_app(lambda: (Scores(), {"model_version": "m-new", "data_hash": "d" * 64}))
        server = uvicorn.Server(uvicorn.Config(made, port=0, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        up.append((server, thread))  # 뜨지 못해도 끝에서 정리하게 먼저 적음
        thread.start()
        end = time.monotonic() + 15
        while not server.started:
            assert thread.is_alive(), "판정 서버가 뜨다가 죽음"
            assert time.monotonic() < end, "판정 서버가 15초 안에 뜨지 않음"
            pause(0.01)
        return f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"

    yield start
    for server, thread in up:
        server.should_exit = True
        if thread.ident:
            thread.join(10)
    for name in [n for n in sys.modules if n == "app" or n.startswith("app.")]:
        del sys.modules[name]


def wait_for(what, seconds):
    end = time.monotonic() + seconds
    while not (got := what()):
        assert time.monotonic() < end, "기다리다 끝남"
        pause(0.1)
    return got


def done(code, out=b""):
    return SimpleNamespace(returncode=code, stdout=out, stderr=b"")


def through_the_app(real):
    """CI 가 부르는 판정 확인 주소도 진짜 앱 → 진짜 판정 서버로"""
    def call(self, method, path, *a, **k):
        if path != "/judge/check":
            return real(self, method, path, *a, **k)
        r = self.http.get(path)
        if r.status_code != 200:
            raise ci.ApiError(f"{path} 가 {r.status_code}", r.status_code)
        return r.json()
    return call


@contextmanager
def probing(monkeypatch):
    """watch 가 하는 것: worker 안에서 0.2초마다, 도메인으로 1초마다. 안에서 무엇이 실패해도 둘 다 멈추고, 정말 끝났는지 봄"""
    done = threading.Event()
    monkeypatch.setattr(pod.sys, "stdin", type("In", (), {"read": lambda self: done.wait(120)})())
    got = SimpleNamespace(done=done, inside={}, http={})
    inside = threading.Thread(target=lambda: got.inside.update(pod.probe()), daemon=True)
    outside = drill.HttpProbe(type("Api", (), {"call": lambda self, *a, **k: judge_client.check()})())
    got.threads = inside, outside
    inside.start()
    outside.start()
    try:
        yield got
    finally:
        done.set()
        got.http.update(outside.finish())
        inside.join(30)
        assert not inside.is_alive() and not outside.is_alive(), "탐침이 멈추지 않음"


def status_of(url):
    return httpx.get(url + "/health").status_code


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_server_that_dies_while_starting_does_not_hang(serve, monkeypatch):
    def die(self, *a, **k):
        raise SystemExit(1)
    monkeypatch.setattr(uvicorn.Server, "run", die)
    with pytest.raises(AssertionError, match="죽음"):
        serve("0.1.7", "")


def test_waiting_for_the_server_really_waits(serve, monkeypatch):
    """time.sleep 이 가짜여도 쉬지 않고 돌지 않음. 돌면 뜨는 데 몇 초가 걸려, 바쁠 때 15초를 넘김"""
    spun = []
    monkeypatch.setattr(time, "sleep", lambda _: spun.append(threading.current_thread() is threading.main_thread()))
    url = serve("0.1.7", "")
    tries = iter([False, True])
    wait_for(lambda: next(tries) and status_of(url) == 200, 10)
    assert True not in spun


def test_probes_stop_even_when_the_watch_fails(monkeypatch):
    """감시가 예외를 내거나 제한 시간을 넘겨도 탐침이 남아 다음 시험의 기록을 더럽히지 않음"""
    calls = []
    monkeypatch.setattr(judge_client, "check", lambda: calls.append(1) or {"version": "1"})
    with pytest.raises(RuntimeError, match="감시"), probing(monkeypatch) as probe:
        while not calls:
            time.sleep(0.01)
        raise RuntimeError("감시가 죽음")
    seen = len(calls)
    time.sleep(0.5)
    assert len(calls) == seen > 0 and not any(t.is_alive() for t in probe.threads) and probe.http["completed"]


def test_r5a_is_undone_by_the_release_job_and_the_old_pod_keeps_answering(chain, serve, monkeypatch):  # noqa: F811
    """CI 의 다섯 작업(judge_ci.py)과 서버의 기록은 진짜. 방은 가짜지만 파드는 진짜 판정 서버이고, 배포 파일에 적힌 장애로 뜬다.
    가짜 방이 쿠버네티스에서 흉내 내는 것 셋: 새 파드가 준비되지 않으면 rollout status 가 실패함, 그동안 옛 파드가 남음, 준비된 파드에만 요청을 보냄"""
    w, p, pods = chain.w, chain.p, {}  # noqa: F811
    fake_kubectl = w.kubectl

    def answer(image):
        return pods[image] if image in pods and status_of(pods[image]) == 200 else None

    def kubectl(a, data, env):
        what = a[2:4]
        if what == ["rollout", "status"]:  # 120초 대신 2초만 기다림
            end = time.monotonic() + 2
            while not answer(w.deploy):
                if time.monotonic() > end:
                    return done(1)
                pause(0.01)
            return done(0)
        got = fake_kubectl(a, data, env)
        if a[2] == "apply" and "kind: Deployment" in data.decode():
            fault = re.search(r'name: JUDGE_FAULT\n\s+value: "(\w*)"', w.applied)[1]
            pods[w.deploy] = serve(w.deploy.rpartition(":")[2], fault)
        if a[2] == "exec":
            return done(0, httpx.get(pods[w.deploy] + "/health").content)
        return got

    def client(timeout):
        url = answer(w.deploy) or next(u for i, u in reversed(pods.items()) if answer(i))  # 새 파드가 준비되기 전에는 옛 파드
        return httpx.Client(base_url=url, timeout=timeout, headers={"Authorization": f"Bearer {TOKEN}"})

    monkeypatch.setattr(w, "kubectl", kubectl)
    monkeypatch.setattr(judge_client, "_client", client)
    monkeypatch.setattr(ServerApi, "call", through_the_app(ServerApi.call))
    monkeypatch.setattr(pod, "registry", lambda: {"alias": w.log.alias, "runs": ["run-2"]})

    def snap():
        got = json.loads(json.dumps(pod.snapshot(), default=str))
        return {**got, "room": {"image": w.deploy, "data_version": "d", "fault": "", "ready": 1}}

    code, good = chain.release("0.1.10", "baseline")
    assert code == 0 and p.champion() == good
    before = snap()
    with probing(monkeypatch) as probe:
        code, bad = chain.release("0.1.11", "incident", "ready_fail")
        probe.done.wait(1)  # 되돌린 뒤에도 조금 더 잼(time.sleep 은 이 시험에서 가짜)
    out, http = probe.inside, probe.http
    new = "my-namespace/fogmap-judge:0.1.11"
    assert code == 1 and status_of(pods[new]) == 503 and httpx.get(pods[new] + "/health").json()["model_loaded"]
    assert (p.champion(), p.status(bad), w.deploy) == (good, "rolled_back", "my-namespace/fogmap-judge:0.1.10")
    assert out["total"] > 5 and out["failed"] == 0 and http["failed"] == 0 and [v for _, v in out["versions"]] == ["0.1.10"]
    assert [name for name, *_, ok in drill.rows("R5a", before, snap(), out, WEB, http) if not ok] == []


def test_r5b_is_rolled_back_by_the_watch_and_no_request_fails(serve, db, people, call, monkeypatch):
    pods = {"fogmap-judge:0.1.6": serve("0.1.6", ""), "fogmap-judge:0.1.8": serve("0.1.8", "first_try_500")}
    for url in pods.values():
        wait_for(lambda url=url: status_of(url) == 200, 10)
    room, p = Room(), Pipeline(db, people, call)
    monkeypatch.setenv("FOGMAP_K8S_NAMESPACE", NS)
    monkeypatch.setattr(k8s, "transport", httpx.MockTransport(room))
    monkeypatch.setattr(judge_watch, "Registry", room.registry)
    monkeypatch.setattr(judge_watch, "_unready_since", None)
    monkeypatch.setattr(judge_watch, "_retry_at", 0.0)
    monkeypatch.setattr(judge_client, "_client", lambda timeout: httpx.Client(  # Service 처럼 지금 뜬 이미지의 파드로 보낸다
        base_url=pods[room.image], timeout=timeout, headers={"Authorization": f"Bearer {TOKEN}"}))
    monkeypatch.setattr(pod, "registry", lambda: {"alias": room.alias, "runs": ["run-0.1.6"]})

    def snap():
        got = json.loads(json.dumps(pod.snapshot(), default=str))
        return {**got, "room": {"image": room.image, "data_version": "d", "fault": "", "ready": 1}}

    first = p.deploy("0.1.6", alias="7", training_commit="c", report={"model_version": "m-new"})
    room.deploy("fogmap-judge:0.1.6")
    room.alias = "7"
    p.tick()
    before = snap()

    with probing(monkeypatch) as probe:
        bad = p.deploy("0.1.8", base=first, alias="7", kind="incident", mlflow_run_id="run-0.1.6", model_sha256="sha-0.1.6",
                       model_from_version_id=first, report={"model_version": "m-new"})
        room.deploy("fogmap-judge:0.1.8")
        finished, began = p.champion(), time.monotonic()
        assert finished == bad
        while not judge_watch.run_once():
            assert time.monotonic() - began < 40, "감시가 되돌리지 않음"
            time.sleep(0.5)
        took = time.monotonic() - began
        time.sleep(1)
    out, http = probe.inside, probe.http
    after = snap()
    calls = after["latest"]["calls"]
    print(f"되돌리기까지 {took:.1f}초, 시도 {calls['attempts']} 실패 {calls['attempt_failures']} 사용자 실패 {calls['request_failures']}, "
          f"worker 안 {out['total']}번 실패 {out['failed']}, HTTP {http['total']}번 실패 {http['failed']}")
    assert (p.champion(), p.status(bad), room.image, room.alias) == (first, "rolled_back", "fogmap-judge:0.1.6", "7")
    assert calls["attempt_failures"] > 0.05 * calls["attempts"] and calls["attempts"] > 20
    found = drill.rows("R5b", before, after, out, WEB, http)
    assert [w for w, *_, ok in found if not ok] == []
    with db.read() as t:
        assert service.lock_state(t)[0] == "free"
