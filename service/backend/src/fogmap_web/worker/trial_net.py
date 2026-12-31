"""체험 파드를 바깥과 떼어 놓는 규칙과 확인 (결정 071). 방에 내리는 명령은 integrations/k8s.py 가 한다.

규칙은 더해지는 것이라 둘로 나눈다. 둘 다 이 체험의 표시(fogmap.run)가 붙은 파드에만 걸린다.
    <이름>       모두 막음. 파드가 다 내려갈 때까지 언제나 있다. 체험 화면을 켜면 웹 파드가 들어오는 길 하나만 예외
    <이름>-open  까는 동안만 여는 길: 이름 찾기와 공개 인터넷(443). 사설 주소는 여기서도 뺀다

파드 하나의 차례
    fence      사설 주소가 막혔는지 재 봄           ┐ 여는 규칙이 있는 동안
    pypi·npm   꾸러미를 깖                          ┘
    close      worker 가 만드는 ConfigMap 이 없으면 시작하지 못함. 바깥까지 모두 막혔는지 재 봄
    run-*      불러와 보고 예제를 돌림. 예제 코드도 그 ConfigMap 에 있음

파드를 둘로 나누지 않은 까닭: 깐 것을 다음 파드로 넘기려면 PVC 가 있어야 하고, 지울 것이 하나 는다.
파드의 표시를 바꾸지 않은 까닭: 파드는 그대로 두고 여는 규칙만 지우면 되고, 지워졌는지는 읽어서 알 수 있다.
멈춤을 깐 꾸러미가 볼 수 있는 파일로 알리지 않은 까닭: 깔 때 도는 남의 코드가 그 파일을 만들어 먼저 넘어갈 수 있다.
ConfigMap 은 쿠버네티스가 지키고, fence 와 close 에는 /work 를 붙이지 않아 깔린 것이 손댈 수 없다.
"""
import ipaddress
import socket

from .. import settings
from ..integrations import k8s
from ..modules.m12_trials import access

# 공개 인터넷이 아닌 IPv4 (IANA special-purpose registry). IPv6 는 여는 줄이 없어 언제나 막힌다
PRIVATE = ("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24",
           "192.168.0.0/16", "198.18.0.0/15", "224.0.0.0/4", "240.0.0.0/4")
OUTSIDE = ("1.1.1.1:443", "8.8.8.8:443")  # 이름 찾기 없이 닿는 바깥 두 곳. 이어지는지만 보고 끊는다
GO = "go"  # ConfigMap 에 이 칸이 있어야 close 가 시작한다
NOT_CLOSED = "네트워크가 막힌 것을 확인하지 못함"
PROBE = """
import os, socket, sys, time
from concurrent.futures import ThreadPoolExecutor
api = os.environ.get("KUBERNETES_SERVICE_HOST")
targets = [*(x.rsplit(":", 1) for x in sys.argv[1:]), (api, os.environ.get("KUBERNETES_SERVICE_PORT", "443"))]
def opened(t):
    try:
        socket.create_connection((t[0], int(t[1])), 2).close()
        return True
    except OSError:
        return False
blocked, end = 0, time.monotonic() + WAIT
while api and time.monotonic() < end:
    with ThreadPoolExecutor(len(targets)) as pool:
        blocked = 0 if any(pool.map(opened, targets)) else blocked + 1
    if blocked == 2:
        sys.exit(0)
    time.sleep(1)
print("NOT_CLOSED", flush=True)
sys.exit(1)
""".replace("NOT_CLOSED", NOT_CLOSED).replace("WAIT", "60")  # 규칙이 파드에 걸리기까지 잠깐 늦을 수 있어 기다린다


def wall(name: str, labels: dict) -> dict:
    """모두 막음. 체험 화면을 여는 길이 켜져 있으면 웹 파드에서 화면 포트로 들어오는 것 하나만 연다. 나가는 길은 그대로 막힌다."""
    web = {"ingress": [{"from": [{"podSelector": {"matchLabels": {"app": "fogmap-web"}}}],
                        "ports": [{"protocol": "TCP", "port": access.PORT}]}]} if access.is_on() else {}
    return _policy(name, name, labels, {"policyTypes": ["Ingress", "Egress"], **web})


def opening(name: str, labels: dict) -> dict:
    dns = {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
           "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}}}
    return _policy(open_name(name), name, labels, {"policyTypes": ["Egress"], "egress": [
        {"to": [dns], "ports": [{"protocol": "UDP", "port": 53}, {"protocol": "TCP", "port": 53}]},
        {"to": [{"ipBlock": {"cidr": "0.0.0.0/0", "except": [*PRIVATE, *_our_public()]}}], "ports": [{"protocol": "TCP", "port": 443}]}]})


def open_name(name: str) -> str:
    return f"{name}-open"


def _policy(own: str, name: str, labels: dict, spec: dict) -> dict:
    return {"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy", "metadata": {"name": own, "labels": labels},
            "spec": {"podSelector": {"matchLabels": {k8s.LABEL: name}}, **spec}}


def _our_public() -> list[str]:
    """DB 가 공개 주소에 있으면 그것도 뺀다. 주소를 모르면 막을 수 없으므로 띄우지 않는다."""
    host = settings.load().db_host
    if not host:
        return []
    try:
        found = {ipaddress.ip_address(a[4][0]) for a in socket.getaddrinfo(host, None, socket.AF_INET)}
    except OSError:
        raise k8s.Unavailable("막을 DB 주소를 찾지 못함") from None
    return sorted(f"{ip}/32" for ip in found if not any(ip in ipaddress.ip_network(p) for p in PRIVATE))


def gate(name: str, labels: dict, examples: dict[str, str]) -> dict:
    """돌리는 단계를 여는 열쇠이자 예제 코드. 없는 칸은 빈 글이다."""
    return {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": name, "labels": labels}, "data": {GO: "1", **examples}}


def from_gate(name: str, env: str, key: str) -> dict:
    return {"name": env, "valueFrom": {"configMapKeyRef": {"name": name, "key": key}}}
