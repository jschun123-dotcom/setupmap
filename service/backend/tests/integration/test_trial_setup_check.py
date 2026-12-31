"""총괄이 방에서 돌리는 scripts/trial_setup_check.py 를 가짜 방에서 끝까지 돌려 본다."""
import json
import sys
from contextlib import nullcontext
from pathlib import Path

import pytest
from test_trials import room  # noqa: F401  픽스처

from fogmap_web.integrations import k8s
from fogmap_web.worker import trial_runner

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import trial_net_check as net  # noqa: E402
import trial_setup_check as check  # noqa: E402

GOOD = {"found": 3, "matched": 3, "yolo_images": 1}
LOADED = "numpy 2.5.5: 설치하고 불러옴\nopencv-python: 바꿔 돌림(opencv-python-headless). 내려받는 셋업도 똑같이 바꿔 깖\n"


def example_log(result, code=0):
    return f"{LOADED}{trial_runner.BEGIN}\n{json.dumps(result)}\n\n{trial_runner.END} {code}\n== 가장 큰 메모리 == 324\n"


@pytest.fixture
def world(room, monkeypatch):  # noqa: F811
    """시간이 흐르면 다 깔고 기다리다가, 문이 열리면 끝나는 방. said 는 돌리는 단계의 글, why 는 그 단계가 멈춘 까닭."""
    w = type("World", (), {"room": room, "said": example_log(GOOD), "ends": "done", "why": None, "free": 65, "clock": 0.0, "step": 3})()

    def later(seconds):
        w.clock += w.step
        for name in room.jobs:
            room.gate.add(name)
            if name in room.maps and w.ends:
                room.jobs[name] = w.ends

    def package(_, registry, name):
        return {"registry": registry, "name": name, "version": check.layers.pinned(name) or "1.0", "sha256": ["0" * 64]}, None

    def kubectl(*args):
        end = {"startedAt": "2026-12-23T00:00:00Z", "finishedAt": "2026-12-23T00:01:42Z", "exitCode": 137 if w.why else 0, "reason": w.why or "Completed"}
        return json.dumps({"items": [{"status": {"containerStatuses": [{"name": "run-pypi", "state": {"terminated": end}}]}}]})

    monkeypatch.setattr(net, "bad", [])
    monkeypatch.setattr(net, "kubectl", kubectl)
    monkeypatch.setattr(net, "room", nullcontext)
    monkeypatch.setattr(check.time, "sleep", later)
    monkeypatch.setattr(check.time, "monotonic", lambda: w.clock)
    monkeypatch.setattr(check.scan, "_package", package)
    monkeypatch.setattr(check, "free_percent", lambda: w.free)
    monkeypatch.setattr(check.signal, "signal", lambda *_: None)
    monkeypatch.setattr(k8s, "logs", lambda name, box, _: w.said if box == "run-pypi" and name in room.maps else "")
    return w


def nothing_left(room):  # noqa: F811
    return not (room.jobs or room.rules or room.maps or room.pods)


def test_the_whole_way(world, capsys):
    assert check.main([]) == 0
    out = capsys.readouterr().out
    assert "파이썬 부품 불러오기와 예제: 102초, 한 프로그램이 가장 많이 쓴 것 324MB" in out
    assert "opencv-python: 바꿔 돌림(opencv-python-headless)" in out.partition("[뺀 것과 바꾼 것]")[2].partition("[쓰는")[0]
    assert "통과 - 첫 작업 예제가 돌았고 기대한 결과가 나옴" in out and "== 가장 큰 메모리" not in out
    [job] = world.room.made
    name, pod = job["metadata"]["name"], job["spec"]["template"]["spec"]
    assert name.startswith("fogmap-netcheck-") and job["spec"]["activeDeadlineSeconds"] == 900
    box = {b["name"]: b for b in pod["initContainers"] + pod["containers"]}
    assert box["run-pypi"]["resources"]["limits"] == {"cpu": "500m", "memory": "512Mi"}
    env = {e["name"]: e.get("value") for e in box["pypi"]["env"]}
    assert [x["layer"] for x in json.loads(env["FOGMAP_LAYERS"])] == ["space", "project"]
    assert {p["name"] for p in json.loads(env["FOGMAP_LAYERS"])[1]["locked"]} == {"opencv-python", "ultralytics"}
    for own in ("pypi", "run-pypi"):
        compile(box[own]["command"][2], own, "exec")
    assert nothing_left(world.room)


@pytest.mark.parametrize("change, wrong", [
    ({"said": example_log({**GOOD, "matched": 1})}, "예제"),
    ({"said": example_log({}, 1)}, "예제"),
    ({"said": LOADED}, "예제"),  # 설치만 되고 예제는 돌지 않음
    ({"said": "", "ends": "failed"}, "깔고 불러오기까지 끝남"),
    ({"ends": "failed", "why": "OOMKilled"}, "메모리 512Mi 가 모자람"),
    ({"ends": None, "step": 100}, "시간이 다 됨"),
])
def test_what_went_wrong_is_said_and_cleaned(world, change, wrong):
    vars(world).update(change)
    assert check.main([]) == 1
    assert any(wrong in b for b in net.bad)
    assert nothing_left(world.room)


def test_a_line_every_minute(world, capsys):
    world.ends = None
    check.main([])
    out = capsys.readouterr().out
    assert [f"{n}분째" in out for n in (1, 7, 14)] == [True] * 3 and out.count("분째") == 14


@pytest.mark.parametrize("free, code", [(29, 2), (None, 2), (30, 0)])
def test_it_does_not_start_when_the_server_is_full(world, free, code):
    world.free = free
    assert check.main([]) == code
    assert bool(world.room.made) is (code == 0)


@pytest.mark.parametrize("error", [k8s.Unavailable("x"), KeyboardInterrupt()])
def test_broken_midway_leaves_nothing(world, monkeypatch, error):
    monkeypatch.setattr(k8s, "job_state", lambda _: (_ for _ in ()).throw(error))
    if isinstance(error, KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            check.main([])
    else:
        assert check.main([]) == 1
    assert world.room.made and nothing_left(world.room)


def test_one_lost_answer_does_not_stop_it(world, monkeypatch):
    lost, real, clean = ["보기", "지우기"], k8s.job_state, k8s.delete_job

    def once(what, then):
        def ask(name):
            if what in lost:
                lost.remove(what)
                raise k8s.Unsure("응답 503")
            return then(name)
        return ask

    monkeypatch.setattr(k8s, "job_state", once("보기", real))
    monkeypatch.setattr(k8s, "delete_job", once("지우기", clean))
    assert check.main([]) == 0 and lost == [] and nothing_left(world.room)


def test_a_setup_file_and_an_example_from_outside(world, tmp_path, capsys):
    setup, code = tmp_path / "s.json", tmp_path / "e.py"
    setup.write_text(json.dumps({"layers": [], "parts": [
        {"included": True, "source_url": "https://pypi.org/project/pandas/"}, {"included": False, "source_url": "https://pypi.org/project/scipy/"},
        {"included": True, "source_url": "https://openalex.org/W1"}]}), encoding="utf-8")
    code.write_text("print('{}')", encoding="utf-8")
    world.said = LOADED
    assert check.main([str(setup)]) == 0
    out = capsys.readouterr().out
    assert "깔 것  pandas" in out and "scipy" not in out.partition("층")[0] and "안 함  예제" in out
    world.said = example_log({})
    assert check.main([str(setup), "--example", str(code)]) == 0
