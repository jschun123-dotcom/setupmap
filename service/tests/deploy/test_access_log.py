"""지도 링크의 열쇠가 기록에 남지 않는다 (Q129, #561). 뒤쪽 서버와 nginx 를 실제로 띄워 열어 보고 기록을 읽는다.

nginx 는 리눅스 CI 와 pretest.sh 에만 있다(이 PC 에서는 건너뜀). 거기서 빠지면 건너뛰지 않고 실패한다.
"""
import http.client
import os
import pathlib
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time

import pytest

from fogmap_web.access_log import hide_map_key

CONF = pathlib.Path(__file__).resolve().parents[2] / "deploy" / "web" / "nginx.conf"
KEY = secrets.token_urlsafe(32)  # 열쇠와 같은 꼴(shared_map.add)
SHUT = "/api/v1/maps/***"
LINKS = [f"/api/v1/maps/{KEY}", f"/api/v1/maps/{KEY}/more?x=1", f"/api/v1/maps/{KEY}?next=/../../../../..", f"/api/v1/%6D%61ps/{KEY}",
         f"/api/v1%2Fmaps%2F{KEY}", f"/api/v1//maps/{KEY}", f"/api/v1/x/../maps/{KEY}", f"/API/v1/maps/{KEY}",
         f"/?u=%2Fapi%2Fv1%2Fmaps%2F{KEY}"]
OTHERS = ["/api/health", "/api/health?q=%EC%A7%80%EB%8F%84&x=1", "/api/v1/agent/maps/7", "/api/v1/none/%6D", "/api/v1/maps"]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ask(port, path, **headers):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        conn.request("GET", path, headers=headers)
        answer = conn.getresponse()
        answer.read()
        return answer.status
    finally:
        conn.close()


def wait_up(port, process):
    end = time.monotonic() + 40
    while True:
        assert process.poll() is None, "뜨다가 죽음"
        try:
            return ask(port, "/up")
        except OSError:
            assert time.monotonic() < end, "40초 안에 뜨지 않음"
            time.sleep(0.2)


def ask_until(port, path, code, seconds=10):
    """그 코드가 올 때까지 되묻는다. 끝내 오지 않으면 마지막에 받은 것을 알리며 실패한다."""
    end = time.monotonic() + seconds
    while (got := ask(port, path)) != code:
        assert time.monotonic() < end, f"{path.replace(KEY, '***')}: {seconds}초 안에 {code}가 오지 않음. 마지막 답 {got}"
        time.sleep(0.2)


def stop(process):
    process.terminate()
    process.wait(20)


@pytest.fixture
def back(tmp_path):
    """배포와 같은 앱을 uvicorn 으로. DB 가 없어 지도는 열리지 않지만 접속 기록은 똑같이 적힌다."""
    port, log = free_port(), tmp_path / "back.log"
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("FOGMAP_")}, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    with log.open("wb") as out:
        run = subprocess.Popen([sys.executable, "-m", "uvicorn", "fogmap_web.main:app", "--host", "127.0.0.1", "--port", str(port), "--lifespan", "off"],
                               stdout=out, stderr=out, env=env)
        try:
            wait_up(port, run)
            yield port, log
        finally:
            stop(run)


@pytest.fixture
def front(back, tmp_path):
    """진짜 nginx 에 진짜 설정. 포트와 파일 자리만 바꾸고, 견줄 기본 꼴의 기록을 하나 더 적게 한다."""
    if not shutil.which("nginx"):
        if os.environ.get("CI"):
            pytest.fail("CI 에 nginx 가 없음")
        pytest.skip("nginx 없음")
    port, text = free_port(), CONF.read_text(encoding="utf-8")
    (tmp_path / "html").mkdir()
    (tmp_path / "html/index.html").write_text("home", encoding="utf-8")
    ours = re.search(r"(?m)^    access_log /dev/stdout\b.*$", text)[0]
    for old, new in [(" /tmp/", f" {tmp_path}/"), (ours, f"{ours}\n    access_log {tmp_path}/plain.log combined;"), ("/dev/stdout", f"{tmp_path}/access.log"),
                     ("/dev/stderr", f"{tmp_path}/error.log"), ("listen 8080;", f"listen 127.0.0.1:{port};"),
                     ("127.0.0.1:8000", f"127.0.0.1:{back[0]}"), ("/usr/share/nginx/html", f"{tmp_path}/html")]:
        assert old in text, old
        text = text.replace(old, new)
    text = re.sub(r"(?m)^\s*keepalive_min_timeout .*$", "", text)  # 1.27.4 부터 있는 줄. 데비안의 nginx 는 더 옛것이다
    if os.geteuid() == 0:
        text = "user root;\n" + text  # 시험 폴더는 만든 사람만 볼 수 있다
    (tmp_path / "nginx.conf").write_text(text, encoding="utf-8")
    run = subprocess.Popen(["nginx", "-c", f"{tmp_path}/nginx.conf", "-g", "daemon off;"])
    try:
        wait_up(port, run)
        yield port, tmp_path
    finally:
        stop(run)


def last(log, count):
    """마지막 줄들. 기록은 답을 보낸 뒤에 적혀서 조금 기다린다."""
    end = time.monotonic() + 10
    while True:
        lines = [ln for ln in log.read_text(encoding="utf-8").splitlines() if "HTTP/1.1" in ln and "/up " not in ln]
        if len(lines) >= count or time.monotonic() > end:
            assert len(lines) == count, lines
            return lines
        time.sleep(0.1)


@pytest.mark.parametrize("path", LINKS)
def test_every_spelling_of_a_link_is_hidden(path):
    assert hide_map_key(path) == SHUT


@pytest.mark.parametrize("path", OTHERS + ["/", "/maps"])
def test_other_addresses_are_written_as_they_came(path):
    assert hide_map_key(path) == path


def test_backend_log_has_no_key(back):
    port, log = back
    codes = [ask(port, path) for path in LINKS + OTHERS]
    lines = last(log, len(codes))
    assert KEY not in log.read_text(encoding="utf-8")  # 오류로 찍힌 글까지
    for line, path, code in zip(lines, [SHUT] * len(LINKS) + OTHERS, codes):
        assert f'"GET {path} HTTP/1.1" {code}' in line


def test_front_log_has_no_key_and_other_lines_do_not_change(front):
    port, where = front
    agent = {"User-Agent": "test"}
    codes = [ask(port, path, **agent) for path in LINKS]
    for path in OTHERS + ["/", "/cases/1/shelf"]:
        ask(port, path, **agent)
        ask(port, path, Referer="https://example.org/a?b=1", **agent)
    for path in [LINKS[0], LINKS[-1]]:
        ask(port, "/favicon.ico", Referer=f"https://example.org{path}", **agent)

    count = len(LINKS) + 2 * (len(OTHERS) + 2) + 2
    plain, ours = last(where / "plain.log", count), last(where / "access.log", count)
    print("\n".join(ln.replace(KEY, "(열쇠)") for pair in zip(plain, ours) for ln in pair))
    assert sum(KEY in ln for ln in plain) == len(LINKS) + 2  # 기본 꼴이면 남는다
    assert not any(KEY in ln for ln in ours)
    for line, code in zip(ours, codes):
        assert re.search(rf'\] "GET {re.escape(SHUT)} HTTP/1\.1" {code} \d+ "-" "test"$', line), line
    assert ours[len(LINKS):-2] == plain[len(LINKS):-2]
    for line in ours[-2:]:
        assert f'"GET /favicon.ico HTTP/1.1" 200 4 "{SHUT}" "test"' in line


def test_front_passes_on_the_answer_of_the_backend(front, back):
    """nginx 가 스스로 답하면(빗금을 붙이라는 301 같은) 응답 코드가 뒤쪽 서버의 것과 달라진다."""
    assert {path: ask(front[0], path) for path in OTHERS} == {path: ask(back[0], path) for path in OTHERS}


def test_front_error_log_has_no_key_when_the_backend_is_gone(front):
    port, where = front
    conf = where / "nginx.conf"
    conf.write_text(re.sub(r"(proxy_pass http://127\.0\.0\.1:)\d+", rf"\g<1>{free_port()}", conf.read_text(encoding="utf-8")), encoding="utf-8")
    subprocess.run(["nginx", "-c", str(conf), "-s", "reload"], check=True)
    for path in ["/api/health", *LINKS[:-2]]:
        ask_until(port, path, 502)  # 다시 읽힌 뒤에도 옛 작업자가 잠깐 남아 답할 수 있어, 하나가 502여도 다음 것은 아닐 수 있다 (#598)
    errors = (where / "error.log").read_text(encoding="utf-8")
    assert "GET /api/health" in errors and KEY not in errors
    assert KEY not in (where / "access.log").read_text(encoding="utf-8")
