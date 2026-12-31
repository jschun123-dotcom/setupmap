"""웹 앞의 문 deploy/web/k8s/door.yaml 의 약속 (결정 083). 학교 통로가 파드 하나에 묶여도 웹을 바꿀 때 끊기지 않게."""
import pathlib
import re

import pytest
import yaml
from test_nginx import inside, parse, values

WEB = pathlib.Path(__file__).resolve().parents[2] / "deploy" / "web"


@pytest.fixture(scope="module")
def made():
    return {d["kind"]: d for n in ("door", "door-service") for d in yaml.safe_load_all((WEB / f"k8s/{n}.yaml").read_text(encoding="utf-8"))}


@pytest.fixture(scope="module")
def http(made):
    return inside(parse(made["ConfigMap"]["data"]["nginx.conf"]), "http")


@pytest.fixture(scope="module")
def pod(made):
    return made["Deployment"]["spec"]["template"]["spec"]


def test_only_the_door_holds_the_tunnel(made):
    svc, deploy = made["Service"], made["Deployment"]
    assert svc["metadata"]["labels"]["tunnel"] == "on"  # 따옴표가 없으면 참으로 읽혀 거절된다
    assert svc["spec"]["selector"] == deploy["spec"]["selector"]["matchLabels"] == deploy["spec"]["template"]["metadata"]["labels"] == {"app": "fogmap-door"}
    assert svc["spec"]["ports"] == [{"port": 80, "targetPort": 8080}] and svc["spec"].get("type", "ClusterIP") == "ClusterIP"


def test_every_request_opens_its_own_connection_to_the_web(http):
    """연결을 다시 쓰면 꺼지는 파드의 연결로 POST 를 보내 잃는다. nginx 1.29.7 부터 다시 쓰는 것이 기본이다."""
    way = inside(inside(http, "server"), "location", "/")
    web = yaml.safe_load((WEB / "k8s/service.yaml").read_text(encoding="utf-8"))
    assert values(way, "proxy_pass") == [["http://" + web["metadata"]["name"]]] and web["spec"]["ports"][0]["port"] == 80
    assert ["Connection", "close"] in values(way, "proxy_set_header")
    assert not [w for w, b in http if w[0] == "upstream"]
    assert values(way, "proxy_next_upstream") == [["off"]]  # POST 를 두 번 보내지 않는다
    assert values(way, "add_header") == [["X-Fogmap-Door", "1", "always"]]


def test_idle_connections_outlive_the_relay(http):
    """중계는 쉬는 연결을 스스로 닫지 않는다. 문이 먼저 닫으면 막 보낸 POST 를 잃는다."""
    assert values(http, "keepalive_timeout") == [["3600s"]]


def test_door_does_not_change_what_the_web_accepts(http):
    front = inside(parse((WEB / "nginx.conf").read_text(encoding="utf-8")), "http")
    assert values(http, "client_max_body_size") == values(front, "client_max_body_size")
    way = inside(inside(http, "server"), "location", "/")
    for name in ("proxy_buffering", "proxy_read_timeout"):  # 이어지는 응답을 모으거나 먼저 끊지 않는다
        assert values(way, name) == values(front, name)
    assert ["Host", "$http_host"] in values(way, "proxy_set_header")


def test_door_stays_up_when_the_web_is_down(http, pod):
    probe = pod["containers"][0]["readinessProbe"]["httpGet"]
    own = inside(inside(http, "server"), "location", "=", probe["path"])
    assert not values(own, "proxy_pass") and values(own, "return")[0][0] == "200"


def test_door_never_moves_with_the_web_version(made, pod):
    """판 번호가 들어가면 배포마다 문도 바뀌어 다시 끊긴다."""
    text = (WEB / "k8s/door.yaml").read_text(encoding="utf-8") + (WEB / "k8s/door-service.yaml").read_text(encoding="utf-8")
    assert "__VERSION__" not in text
    image = pod["containers"][0]["image"]
    assert f"FROM {image}\n" in (WEB / "front.Dockerfile").read_text(encoding="utf-8")  # 러너가 이미 받아 둔 것
    assert made["ConfigMap"]["immutable"] is True and re.fullmatch(r"fogmap-door-\d+", made["ConfigMap"]["metadata"]["name"])
    assert pod["volumes"][0]["configMap"]["name"] == made["ConfigMap"]["metadata"]["name"]


def test_door_is_locked_and_small(made, pod):
    spec, box = made["Deployment"]["spec"], pod["containers"][0]
    assert spec["replicas"] == 1 and spec["strategy"]["rollingUpdate"] == {"maxSurge": 1, "maxUnavailable": 0}
    assert pod["automountServiceAccountToken"] is False and "env" not in box and pod["securityContext"]["runAsNonRoot"] is True
    s = box["securityContext"]
    assert (s["runAsUser"], s["allowPrivilegeEscalation"], s["readOnlyRootFilesystem"], s["capabilities"]) == (101, False, True, {"drop": ["ALL"]})
    assert box["resources"]["limits"]["memory"] == "64Mi" and set(box["resources"]) == {"requests", "limits"}
    conf = parse(made["ConfigMap"]["data"]["nginx.conf"])
    assert values(conf, "pid") == [["/tmp/nginx.pid"]]
