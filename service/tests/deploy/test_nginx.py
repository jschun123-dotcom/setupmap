"""화면 컨테이너 설정 deploy/web/nginx.conf 의 약속. 실제 동작은 web-smoke 가 지은 이미지로 본다."""
import pathlib
import re

import pytest

WEB = pathlib.Path(__file__).resolve().parents[2] / "deploy" / "web"


def parse(text):
    """설정을 [(낱말들, 안쪽 블록 또는 None)] 으로. 이 파일이 쓰는 문법만 안다."""
    tokens = re.findall(r'"[^"]*"|[{};]|[^\s{};"]+', re.sub(r"(?m)^\s*#.*$", "", text))

    def block(i):
        out, words = [], []
        while i < len(tokens) and tokens[i] != "}":
            if tokens[i] == ";":
                out.append((words, None))
                words = []
            elif tokens[i] == "{":
                inner, i = block(i + 1)
                out.append((words, inner))
                words = []
            else:
                words.append(tokens[i].strip('"'))
            i += 1
        assert not words, f"; 가 빠짐: {words}"
        return out, i

    tree, end = block(0)
    assert end == len(tokens), "괄호가 맞지 않음"
    return tree


def inside(tree, *head):
    found = [b for w, b in tree if b is not None and w == list(head)]
    assert len(found) == 1, f"{head} 블록이 하나여야 함"
    return found[0]


def values(tree, name):
    return [w[1:] for w, b in tree if b is None and w[0] == name]


@pytest.fixture(scope="module")
def main():
    return parse((WEB / "nginx.conf").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def http(main):
    return inside(main, "http")


@pytest.fixture(scope="module")
def server(http):
    """바깥 문"""
    return at_port(http, "8080")


def at_port(http, port):
    [found] = [b for w, b in http if w == ["server"] and values(b, "listen") == [[port]]]
    return found


def test_machine_numbers_are_only_inside_the_room(http, server):
    """/metrics 는 9102 에만 있고 그 문은 다른 것을 열지 않는다. 바깥 문에서는 화면 파일로 답한다. 파드의 문을 서비스에 묶지 않는다."""
    door = at_port(http, "9102")
    assert [w for w, b in door if b is not None] == [["location", "=", "/metrics"], ["location", "/"]]
    assert values(inside(door, "location", "=", "/metrics"), "proxy_pass") == [["http://127.0.0.1:8000"]] and values(inside(door, "location", "/"), "return") == [["404"]]
    assert not [w for w, _ in server if "metrics" in " ".join(w)]
    for name in ("service.yaml", "door.yaml", "door-service.yaml"):
        assert "9102" not in (WEB / "k8s" / name).read_text(encoding="utf-8")


def test_api_and_health_go_to_backend_unchanged(server):
    assert values(server, "listen") == [["8080"]]
    # 주소 뒤에 경로를 붙이면 /api 가 잘려 나간다
    for where in (["/api/"], ["=", "/health"]):
        assert values(inside(server, "location", *where), "proxy_pass") == [["http://127.0.0.1:8000"]]


def test_streaming_is_not_held_or_cut(http, server):
    assert values(http, "proxy_buffering") == [["off"]]
    assert values(http, "proxy_http_version") == [["1.1"]]
    seconds = re.fullmatch(r"(\d+)s", values(http, "proxy_read_timeout")[0][0])
    assert int(seconds[1]) >= 600  # 기본 60초로는 긴 응답이 끊긴다
    # 안쪽에서 다시 적으면 위의 값이 무시된다
    nested = [w[0] for _, b in server if b for w, _ in b] + [w[0] for w, _ in server]
    assert not {"proxy_buffering", "proxy_read_timeout", "proxy_set_header", "client_max_body_size"} & set(nested)


def test_body_limit_is_1mb(http):
    assert values(http, "client_max_body_size") == [["1m"]]


def test_unknown_screen_falls_back_but_api_and_assets_do_not(server):
    assert values(inside(server, "location", "/"), "try_files") == [["$uri", "/index.html"]]
    api = inside(server, "location", "/api/")
    assert not values(api, "try_files") and not values(api, "error_page")
    assert not values(server, "error_page")
    assert values(inside(server, "location", "/assets/"), "try_files") == [["$uri", "=404"]]


def test_install_files_are_kept_but_the_list_is_not(server):
    """설치 파일을 오래 간직해도 된다고 말하지 않으면 uvx 가 뜰 때마다 묻고, 이 서버가 꺼지면 도구도 안 뜬다(12-23 확인)."""
    files, listed = inside(server, "location", "/install/"), inside(server, "location", "=", "/install/install.json")
    assert values(files, "try_files") == values(listed, "try_files") == [["$uri", "=404"]]
    assert values(files, "add_header") == [["Cache-Control", "public, max-age=31536000, immutable"]]
    assert values(listed, "add_header") == [["Cache-Control", "no-cache"]]
    for file in ("setupmap.json", "marketplace.json"):      # 지금의 목록과 옛 이름의 목록
        catalog = inside(server, "location", "=", f"/install/{file}")
        assert (values(catalog, "try_files"), values(catalog, "add_header")) == (values(listed, "try_files"), values(listed, "add_header"))


def test_runs_without_root(main, http):
    """결정 059: 8080, 관리자 아닌 사용자, pid 와 임시 폴더는 /tmp."""
    assert values(main, "pid") == [["/tmp/nginx.pid"]]
    assert not values(main, "user")
    for kind in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"):
        assert values(http, f"{kind}_temp_path")[0][0].startswith("/tmp/"), kind
    docker = (WEB / "front.Dockerfile").read_text(encoding="utf-8")
    last = docker[docker.rindex("\nFROM "):]
    assert last.startswith("\nFROM nginx:1.30.7-alpine\n")
    assert re.findall(r"(?m)^USER (.+)$", last) == ["101"]
    assert "COPY deploy/web/nginx.conf /etc/nginx/nginx.conf" in last
