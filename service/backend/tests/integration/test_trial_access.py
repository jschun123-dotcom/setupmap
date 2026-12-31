"""체험 화면을 우리 웹을 거쳐 열기 (I-55, 결정 075의 1). 방과 파드는 가짜다. 브라우저로 본 것은 docs/research/체험_브라우저로_열기_시험_2026-12-23.md."""
import os
import re
import socket
import subprocess
import sys
import time

import httpx
import pytest
from test_trials import FOUND, SETUP, N, expire, leftovers, limits, me, room, rows, start  # noqa: F401  픽스처

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import k8s
from fogmap_web.modules.m12_trials import access
from fogmap_web.worker import trial_net, trial_runner

IFRAME = {"Sec-Fetch-Dest": "iframe"}


class Pod(httpx.AsyncBaseTransport):
    """체험 파드 흉내."""

    def __init__(self):
        self.asked, self.status, self.headers, self.body = [], 200, {"content-type": "text/html", "set-cookie": "a=1", "x-odd": "1"}, b"<p>hi"

    async def handle_async_request(self, request):
        self.asked.append(request)
        return httpx.Response(self.status, headers={access.MARK: self.job, "content-length": str(len(self.body)), **self.headers}, stream=httpx.ByteStream(self.body))


@pytest.fixture
def on(monkeypatch, tmp_path):
    monkeypatch.setenv("FOGMAP_TRIAL_VIEW", "on")
    monkeypatch.setenv("FOGMAP_SESSION_SECRET", "시험용")
    monkeypatch.setenv("FOGMAP_WORKER_BEAT_PATH", str(tmp_path / "worker"))
    monkeypatch.setattr(trial_runner, "_shown", {})
    pod = Pod()
    monkeypatch.setattr(access, "transport", pod)
    return pod


@pytest.fixture
def shown(on, me, room, limits, monkeypatch):  # noqa: F811
    """예제가 끝나 화면이 뜬 체험."""
    limits()
    trial = start(me)
    trial_runner.run_once()
    [on.job] = room.jobs
    assert me.get(f"/trials/{trial}").json()["view_ready"] is False
    room.gate.add(on.job)
    trial_runner.run_once()  # 문을 엶
    monkeypatch.setattr(k8s, "logs", lambda _, box, __: f'{FOUND}\n== 예제 시작 ==\n{{"found": 1}}\n== 예제 끝 == 0\n== 화면 준비 ==\n' if box == "run-pypi" else "")
    monkeypatch.setattr(k8s, "pod_ip", lambda _: "10.244.0.9")
    trial_runner.run_once()
    assert me.get(f"/trials/{trial}").json()["view_ready"] is True
    return trial


def inside(me, trial):  # noqa: F811
    page = me.http.get(f"/api/v1/trials/{trial}/view")
    assert page.status_code == 200, page.text
    assert "frame-src 'self'" in page.headers["content-security-policy"] and 'sandbox="allow-scripts"' in page.text
    return re.search(r'src="([^"]+)"', page.text)[1]


def test_off_by_default(me, room, limits, monkeypatch):  # noqa: F811
    monkeypatch.delenv("FOGMAP_TRIAL_VIEW", raising=False)
    limits()
    trial = start(me)
    trial_runner.run_once()
    [job] = room.made
    assert "ingress" not in room.rules[job["metadata"]["name"]]["spec"] and "http.server" not in str(job)
    assert me.get(f"/trials/{trial}").json()["view_ready"] is False
    assert me.http.get(f"/api/v1/trials/{trial}/view").status_code == 404


def test_only_the_web_pod_may_come_in(on, shown, room):  # noqa: F811
    [rule] = room.rules.values()
    assert rule["spec"]["ingress"] == [{"from": [{"podSelector": {"matchLabels": {"app": "fogmap-web"}}}], "ports": [{"protocol": "TCP", "port": access.PORT}]}]
    assert "egress" not in rule["spec"] and "Egress" in rule["spec"]["policyTypes"]
    assert "ingress" not in trial_net.opening("x", {})["spec"]


def test_the_page_is_sealed_and_our_cookies_stay_home(on, me, demo, shown):  # noqa: F811
    src = inside(me, shown)
    r = me.http.get(src, headers={**IFRAME, "Cookie": "__Host-fogmap_session=x", "Authorization": "Bearer x"})
    assert (r.status_code, r.text) == (200, "<p>hi")
    policy = r.headers["content-security-policy"]
    assert policy.startswith("sandbox allow-scripts;") and "allow-same-origin" not in policy and "frame-ancestors 'self'" in policy
    assert not {"set-cookie", "x-odd", access.MARK} & set(r.headers)
    [asked] = on.asked
    assert not {"cookie", "authorization"} & set(asked.headers) and str(asked.url) == f"http://10.244.0.9:{access.PORT}/"
    assert rows(demo, "SELECT browser_opened_at AS at FROM trial_run WHERE trial_id = %s", shown)[0]["at"]


def test_not_as_a_whole_window(on, me, shown):  # noqa: F811
    src = inside(me, shown)
    for headers in ({}, {"Sec-Fetch-Dest": "document"}):
        assert me.http.get(src, headers=headers).status_code == 404
    assert on.asked == []


def test_not_someone_elses(on, me, call, shown):  # noqa: F811
    src = inside(me, shown)
    assert call(Principal("session", N + 2, "operator")).http.get(f"/api/v1/trials/{shown}/view").status_code == 404
    ticket = src.split("/")[-2]
    number, owner, sign = ticket.split(".")
    signed = f"{number}.{N + 2}"  # 서명은 맞지만 주인이 아닌 표
    for wrong in (f"{signed}.{access._sign(signed)}", f"{int(number) + 1}.{owner}.{sign}", f"{number}.{N + 2}.{sign}", f"{number}.{owner}.{'0' * 64}", "x", "가.나.다"):
        assert me.http.get(f"/api/v1/trial-view/{wrong}/", headers=IFRAME).status_code == 404, wrong
    assert on.asked == []


def test_closed_with_the_trial(on, me, demo, room, shown):  # noqa: F811
    src = inside(me, shown)
    expire(demo, shown)
    assert me.http.get(src, headers=IFRAME).status_code == 404  # worker 가 지우기 전에도
    trial_runner.run_once()
    assert leftovers(demo, room, shown) == 0
    assert me.http.get(src, headers=IFRAME).status_code == 404 and on.asked == []
    got = me.get(f"/trials/{shown}").json()
    assert got["result"].startswith("통과 - 첫 작업 예제가 돌았고") and "화면 준비" not in got["result"]


@pytest.mark.parametrize("change", [{"headers": {"content-length": str(access.MAX_BYTES + 1)}}, {"headers": {"content-encoding": "gzip"}},
                                    {"status": 302, "headers": {"location": "http://10.0.0.1/"}}, {"status": 500}, {"job": "fogmap-trial-other"}])
def test_answers_we_do_not_pass_on(on, me, shown, change):  # noqa: F811
    src = inside(me, shown)
    vars(on).update(change)
    assert me.http.get(src, headers=IFRAME).status_code == 502
    assert len(on.asked) == 1 and access._taken == 0


def test_busy_and_seats_come_back(on, me, shown, monkeypatch):  # noqa: F811
    src = inside(me, shown)
    for _ in range(access.AT_ONCE + 2):
        assert me.http.get(src + "a b.png", headers=IFRAME).status_code == 200
    assert access._taken == 0 and on.asked[0].url.raw_path == b"/a%20b.png"
    monkeypatch.setattr(access, "_taken", access.AT_ONCE)
    assert me.http.get(src, headers=IFRAME).status_code == 503


def test_the_server_in_the_pod(tmp_path):
    """파드 안의 글을 이 PC 에서 돌린다. 그림만 남긴 예제에는 첫 화면을 만들어 준다."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    script = (trial_runner.CHECK + trial_runner.SERVE).replace("/work", tmp_path.as_posix()).replace(f'("", {access.PORT})', f'("127.0.0.1", {port})')
    code = "import os\nos.makedirs('view', exist_ok=True)\nopen('view/a b.svg', 'w').write('<svg/>')\nprint('{}')"
    with subprocess.Popen([sys.executable, "-c", script], cwd=tmp_path, stdout=subprocess.PIPE, text=True, encoding="utf-8",
                          env={**os.environ, "FOGMAP_EXAMPLE": code, "FOGMAP_RUN": "job-1", "PYTHONIOENCODING": "utf-8"}) as p:
        try:
            until = time.monotonic() + 20
            while trial_runner.READY not in (line := p.stdout.readline()):
                assert line and time.monotonic() < until
            r = httpx.get(f"http://127.0.0.1:{port}/", trust_env=False)
            assert r.headers[access.MARK] == "job-1" and 'src="a%20b.svg"' in r.text
            assert httpx.get(f"http://127.0.0.1:{port}/a%20b.svg", trust_env=False).text == "<svg/>"
        finally:
            p.kill()
