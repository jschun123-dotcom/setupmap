"""체험의 네트워크 막기 (결정 071). 방은 test_trials 의 가짜이고, 차례를 어기면 가짜가 그 자리에서 실패한다."""
import ipaddress
import json
import socket
import subprocess
import sys

import pytest
from test_trials import SETUP, box_of, expire, leftovers, limits, me, room, start  # noqa: F401  픽스처

from fogmap_web.integrations import k8s
from fogmap_web.worker import trial_net, trial_runner


@pytest.fixture
def launched(me, limits, room):  # noqa: F811
    limits()
    trial = start(me)
    trial_runner.run_once()
    [job] = room.made
    return trial, job, job["metadata"]["name"]


def test_every_trial_is_walled_in(room, launched):  # noqa: F811
    _, job, name = launched
    wall, opening = room.rules[name]["spec"], room.rules[f"{name}-open"]["spec"]
    mine = {"matchLabels": {"fogmap.run": name}}
    assert wall == {"podSelector": mine, "policyTypes": ["Ingress", "Egress"]}  # 줄이 없으면 모두 막음
    assert opening["podSelector"] == mine and opening["policyTypes"] == ["Egress"] and "ingress" not in opening
    assert job["spec"]["template"]["metadata"]["labels"]["fogmap.run"] == name
    dns, outside = opening["egress"]
    assert {p["port"] for p in dns["ports"]} == {53} and "ipBlock" not in json.dumps(dns)
    assert outside["ports"] == [{"protocol": "TCP", "port": 443}]
    [block] = [to["ipBlock"] for to in outside["to"]]
    closed = [ipaddress.ip_network(c) for c in block["except"]]
    for inside in ("10.96.0.1", "10.244.3.4", "172.20.0.5", "192.168.65.254", "169.254.169.254", "127.0.0.1", "100.100.1.1"):
        assert any(ipaddress.ip_address(inside) in c for c in closed), inside
    assert not any(ipaddress.ip_address("151.101.0.223") in c for c in closed)  # 꾸러미 창고 같은 바깥은 열림


def test_running_waits_for_the_wall(room, launched):  # noqa: F811
    """돌리는 단계는 여는 규칙이 없어진 뒤에 생기는 ConfigMap 없이는 시작할 수 없다."""
    _, job, name = launched
    [go] = box_of(job, "close")["env"]
    assert go["valueFrom"]["configMapKeyRef"] == {"name": name, "key": "go"}  # optional 이 아님
    assert "volumeMounts" not in box_of(job, "close") and "volumeMounts" not in box_of(job, "fence")
    assert "FOGMAP_EXAMPLE" not in json.dumps(box_of(job, "pypi"))
    trial_runner.run_once()
    assert not room.maps and f"{name}-open" in room.rules  # 아직 까는 중
    room.gate.add(name)
    for _ in range(3):  # 여러 번 봐도 같다
        trial_runner.run_once()
    assert name in room.maps and set(room.rules) == {name}


def test_the_gate_stays_shut_without_the_wall(room, launched):  # noqa: F811
    _, _, name = launched
    room.gate.add(name)
    del room.rules[name]
    trial_runner.run_once()
    assert not room.maps


@pytest.mark.parametrize("broken", ["refused", "changed", "job refused"])
def test_no_confirmed_rule_no_trial(me, demo, room, limits, broken):  # noqa: F811
    limits()
    if broken == "changed":  # 방이 받았지만 내용이 다름
        room.change_rule = lambda spec: {**spec, "policyTypes": ["Ingress"]}
    else:
        room.refuse_kind = "networkpolicies" if broken == "refused" else "jobs"
    trial = start(me)
    trial_runner.run_once()
    assert room.made == [] and room.rules == {}
    assert me.get(f"/trials/{trial}").json()["status"] == "blocked_resource"
    assert me.post(f"/setups/{SETUP}/download").status_code == 200


def test_unknown_db_address_stops_it(me, room, limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(trial_net, "_our_public", lambda: (_ for _ in ()).throw(k8s.Unavailable("x")))
    limits()
    trial = start(me)
    trial_runner.run_once()
    assert room.made == [] and room.rules == {} and me.get(f"/trials/{trial}").json()["status"] == "blocked_resource"


def test_a_public_db_is_closed_too(monkeypatch):
    monkeypatch.setenv("FOGMAP_DB_HOST", "db.example.org")
    for found, want in (("203.0.114.7", ["203.0.114.7/32"]), ("10.1.2.3", [])):
        monkeypatch.setattr(trial_net.socket, "getaddrinfo", lambda *_, found=found: [(0, 0, 0, "", (found, 0))])
        assert trial_net._our_public() == want
    monkeypatch.setattr(trial_net.socket, "getaddrinfo", lambda *_: (_ for _ in ()).throw(socket.gaierror()))
    with pytest.raises(k8s.Unavailable):
        trial_net._our_public()


def test_rules_go_only_after_the_pod(demo, room, launched):  # noqa: F811
    trial, _, name = launched
    room.pods[name] = 4  # 천천히 내려감
    expire(demo, trial)
    trial_runner.run_once()
    assert name in room.rules
    for _ in range(4):
        trial_runner.run_once()
    assert leftovers(demo, room, trial) == 0


def test_not_closed_is_said_plainly(me, demo, room, launched, monkeypatch):  # noqa: F811
    trial, _, name = launched
    monkeypatch.setattr(k8s, "logs", lambda _, box, __: trial_net.NOT_CLOSED if box == "fence" else "")
    room.jobs[name] = "failed"
    trial_runner.run_once()
    assert me.get(f"/trials/{trial}").json()["result"] == "네트워크가 막힌 것을 확인하지 못해 멈춤. 도커 컴포즈 내려받기를 써 주세요."


@pytest.mark.parametrize("where, api, code", [("closed", "127.0.0.1", 0), ("api", "127.0.0.1", 1), ("other", "127.0.0.1", 1), ("closed", None, 1)])
def test_the_probe_itself(where, api, code):
    """재는 글을 이 PC 에서 돌린다. 하나라도 열려 있거나 어디를 볼지 모르면 실패."""
    shut, live = socket.create_server(("127.0.0.1", 0)), socket.create_server(("127.0.0.1", 0), backlog=99)
    closed_port, open_port = shut.getsockname()[1], live.getsockname()[1]
    shut.close()
    env = {"KUBERNETES_SERVICE_PORT": str(open_port if where == "api" else closed_port), "PYTHONIOENCODING": "utf-8", "SYSTEMROOT": "C:\\Windows"}
    if api:
        env["KUBERNETES_SERVICE_HOST"] = api
    script = trial_net.PROBE.replace("+ 60", "+ 8" if code == 0 else "+ 2")
    ran = subprocess.run([sys.executable, "-c", script, f"127.0.0.1:{open_port if where == 'other' else closed_port}"], env=env,
                         capture_output=True, text=True, encoding="utf-8", timeout=40)
    live.close()
    assert ran.returncode == code and (trial_net.NOT_CLOSED in ran.stdout) is bool(code), ran.stderr
