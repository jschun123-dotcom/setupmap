"""내려받은 묶음의 fetch.py (이슈 #399). 바깥 대신 이 컴퓨터의 가짜 서버와 가짜 저장소에서 받는다."""
import ast
import hashlib
import json
import shutil
import socket
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from fogmap_web.modules.m10_setups import fetch_items as fetch

DATA, PAPER = b"id,name\n1,a\n", b"%PDF-1.5 small"
FILES = {"/data.csv": DATA, "/paper.pdf": PAPER, "/notice.pdf": b"<html>log in</html>"}


@pytest.fixture
def server(monkeypatch):
    asked = []

    class Reply(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            body = FILES.get(self.path)
            self.send_response(200 if body else 403 if self.path == "/closed" else 404)
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *_):
            pass

    made = ThreadingHTTPServer(("127.0.0.1", 0), Reply)
    threading.Thread(target=made.serve_forever, args=(0.02,), daemon=True).start()
    monkeypatch.setattr(fetch, "open_url", lambda url, stay: urllib.request.urlopen(url.replace("https://zenodo.org", f"http://127.0.0.1:{made.server_port}"), timeout=5))
    yield asked
    made.shutdown()
    made.server_close()


def file(path="data.csv", body=DATA, **more):
    return {"path": path, "url": "https://zenodo.org/" + path, "size": len(body), "hash": "md5:" + hashlib.md5(body).hexdigest()} | more


def item(*files, folder="zenodo-1", **more):
    return {"ok": True, "name": folder, "folder": folder, "source": "https://zenodo.org/records/1", "license": "cc0-1.0", "files": list(files)} | more


def run(tmp_path, *items, limit_mb=1):
    (tmp_path / "fetch.json").write_text(json.dumps({"limit_mb": limit_mb, "items": items}), encoding="utf-8")
    return fetch.run(tmp_path / "fetch.json", tmp_path / "out")


def test_got_and_not_got_are_both_listed_and_one_failure_does_not_stop_the_rest(server, tmp_path):
    rows = run(tmp_path, item(file("gone.csv"), folder="zenodo-0"), item(file()), {"ok": False, "name": "큰 자료", "why": "크기가 상한을 넘음", "source": "https://zenodo.org/records/9"})
    assert [r["state"] for r in rows] == [fetch.FAILED, fetch.GOT, fetch.MANUAL] and "404" in rows[0]["told"]
    assert (tmp_path / "out/zenodo-1/data.csv").read_bytes() == DATA and not (tmp_path / "out/zenodo-0").exists()
    told = (tmp_path / "out/received.md").read_text(encoding="utf-8")
    assert "| 큰 자료 | 직접 받아야 함 | 크기가 상한을 넘음 | https://zenodo.org/records/9 |" in told and "| zenodo-1 | 받음 |" in told


@pytest.mark.parametrize("kind, want", [("md5", hashlib.md5(DATA).hexdigest()), ("sha256", hashlib.sha256(DATA).hexdigest()),
                                        ("git", hashlib.sha1(b"blob 12\0" + DATA).hexdigest())])
def test_every_kind_of_hash_is_compared(server, tmp_path, kind, want):
    assert run(tmp_path, item(file(hash=f"{kind}:{want}")))[0]["state"] == fetch.GOT
    [bad] = run(tmp_path, item(file(hash=f"{kind}:{want[:-1]}{'0' if want[-1] != '0' else '1'}"), folder="zenodo-2"))
    assert bad["state"] == fetch.FAILED and "해시" in bad["told"] and sorted(p.name for p in (tmp_path / "out").iterdir()) == ["received.json", "received.md", "zenodo-1"]


def test_running_again_skips_what_is_there_and_catches_a_change(server, tmp_path):
    run(tmp_path, item(file()))
    asked = len(server)
    assert run(tmp_path, item(file()))[0]["state"] == fetch.HAVE and len(server) == asked
    (tmp_path / "out/zenodo-1/data.csv").write_bytes(b"changed")
    [bad] = run(tmp_path, item(file()))
    assert bad["state"] == fetch.FAILED and (tmp_path / "out/zenodo-1/data.csv").read_bytes() == b"changed"  # 사람이 고친 것일 수 있어 덮지 않는다


def test_a_file_without_a_recorded_hash_is_told_apart(server, tmp_path):
    paper = item(file("paper.pdf", PAPER, size=None, hash=None))
    assert run(tmp_path, paper)[0]["state"] == fetch.NOHASH
    assert run(tmp_path, paper)[0]["state"] == fetch.HAVE
    (tmp_path / "out/zenodo-1/paper.pdf").write_bytes(b"%PDF-other")
    assert run(tmp_path, paper)[0]["state"] == fetch.FAILED  # 처음 받은 것과 견준다
    (tmp_path / "out/received.json").write_text("{}", encoding="utf-8")
    assert run(tmp_path, paper)[0]["state"] == fetch.UNSURE  # 기록이 없어졌고 파일도 바뀜. 받은 것으로 세지 않는다
    [notice] = run(tmp_path, item(file("notice.pdf", size=None, hash=None), folder="zenodo-3"))
    assert notice["state"] == fetch.FAILED and "논문 파일이 아니라" in notice["told"]


@pytest.mark.parametrize("left", [None, "", "{}", '{"first_sha256": {"zenodo-1/paper.pdf": "sha256:"}}'])
def test_a_lost_record_is_not_called_the_same_file(server, tmp_path, left):
    """기록이 없어지면 파일이 그대로여도 알 수 없다. 다시 실행해도 지금 파일을 새 기준으로 삼지 않는다."""
    paper, kept = item(file("paper.pdf", PAPER, size=None, hash=None)), tmp_path / "out/received.json"
    run(tmp_path, paper)
    kept.unlink() if left is None else kept.write_text(left, encoding="utf-8")
    for _ in range(2):
        [row] = run(tmp_path, paper)
        assert row["state"] == fetch.UNSURE and "처음 받은 기록이 없어" in row["told"]
    assert "| 검증 못 함 |" in (tmp_path / "out/received.md").read_text(encoding="utf-8")
    shutil.rmtree(tmp_path / "out/zenodo-1")
    assert [run(tmp_path, paper)[0]["state"] for _ in range(2)] == [fetch.NOHASH, fetch.HAVE]


@pytest.mark.parametrize("state, code", [(fetch.HAVE, 0), (fetch.NOHASH, 0), (fetch.MANUAL, 0), (fetch.UNSURE, 1), (fetch.FAILED, 1)])
def test_the_exit_code_says_if_something_needs_a_look(monkeypatch, capsys, state, code):
    monkeypatch.setattr(fetch.sys, "stdout", type("Out", (), {"reconfigure": lambda *a, **k: None, "write": lambda *a: None, "flush": lambda *a: None})())
    monkeypatch.setattr(fetch.sys, "stderr", fetch.sys.stdout)
    monkeypatch.setattr(fetch, "run", lambda *_: [{"name": "x", "state": state, "told": ""}])
    assert fetch.main() == code


@pytest.mark.parametrize("bad, said", [
    (file("closed"), "로그인이나 허락"), (file(size=5), "크기보다 큼"), (file(size=99), "크기와 다름"),
    (file(url="http://zenodo.org/data.csv"), "https"), (file(url="https://evil.example.org/data.csv"), "정해 둔 곳"),
    (file(url="https://zenodo.org@evil.example.org/data.csv"), "정해 둔 곳"), (file(hash="crc:1"), "모르는 해시"),
    *((file(path=p, url="https://zenodo.org/data.csv"), "안전하지 않음") for p in (".git/config", "a/.GIT/x", "../x", "/x", "a/../../x", "C:/x", "a\\x", "x:y", "nul.txt", "x.", ""))])
def test_unsafe_or_wrong_entries_are_not_kept(server, tmp_path, bad, said):
    [row] = run(tmp_path, item(bad))
    assert row["state"] == fetch.FAILED and said in row["told"]
    assert sorted(p.name for p in tmp_path.rglob("*")) == ["fetch.json", "out", "received.json", "received.md"]


def test_the_limit_stops_a_file_of_unknown_size(server, tmp_path, monkeypatch):
    monkeypatch.setitem(FILES, "/data.csv", b"x" * 1_000_001)
    [row] = run(tmp_path, item(file(size=None, hash=None)))
    assert row["state"] == fetch.FAILED and "상한" in row["told"]


@pytest.mark.parametrize("folder", ["../x", "x", "github-", "zenodo-1/..", "zenodo-1.", "zenodo-1;rm"])
def test_the_folder_name_cannot_leave(server, tmp_path, folder):
    assert run(tmp_path, item(file(), folder=folder))[0]["state"] == fetch.FAILED and server == []


@pytest.mark.parametrize("host, stay, to, ok", [
    ("arxiv.org", True, "https://arxiv.org/pdf/1v1", True), ("arxiv.org", True, "https://other.org/x", False), ("arxiv.org", False, "http://arxiv.org/x", False),
    ("huggingface.co", False, "https://us.aws.cdn.hf.co/x?a=b", True), ("huggingface.co", False, "https://huggingface.co/api/x", True),
    ("huggingface.co", True, "https://us.aws.cdn.hf.co/x", False), ("huggingface.co", False, "http://us.aws.cdn.hf.co/x", False),
    ("huggingface.co", False, "https://evilhf.co/x", False), ("huggingface.co", False, "https://cdn.hf.co.evil.org/x", False),
    ("huggingface.co", False, "https://cdn.hf.co@evil.org/x", False), ("huggingface.co", False, "https://evil.org#.hf.co", False),
    ("huggingface.co", False, "https://cdn.hf.co:8443/x", False), ("huggingface.co", False, "https://192.168.0.1/x", False),
    ("huggingface.co", False, "https://localhost/x", False), ("zenodo.org", False, "https://us.aws.cdn.hf.co/x", False), ("zenodo.org", False, "https://any.example.org/x", False)])
def test_a_redirect_goes_only_to_the_known_places(host, stay, to, ok):
    """해시가 있으면 아무 https 주소로나 넘겨지던 일(PR #401 검토 2)."""
    request = urllib.request.Request(f"https://{host}/x")
    if ok:
        assert fetch.SameRules(host, stay).redirect_request(request, None, 302, "", {}, to).full_url == to
    else:
        with pytest.raises(fetch.Stop, match="정해 두지 않은 곳"):
            fetch.SameRules(host, stay).redirect_request(request, None, 302, "", {}, to)


INSIDE = ["127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.0.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "::", "fe80::1%eth0", "fd00::1", "::ffff:10.0.0.1"]


def test_only_internet_addresses_are_public():
    for address in ("140.82.112.3", "2606:50c0:8000::153", "::ffff:140.82.112.3"):
        fetch.check_public(address)
    for address in INSIDE:
        with pytest.raises(fetch.Stop, match="안쪽 주소"):
            fetch.check_public(address)


@pytest.fixture
def listening():
    """이 컴퓨터에서 듣는 자리. (번호, 이어 온 것이 보낸 첫 글들)"""
    heard = []
    with socket.create_server(("127.0.0.1", 0)) as door:
        def wait():
            while True:
                try:
                    with door.accept()[0] as line:
                        line.settimeout(2)
                        heard.append(line.recv(300))
                except OSError:
                    return
        threading.Thread(target=wait, daemon=True).start()
        yield door.getsockname()[1], heard


def _names(monkeypatch, *answers):
    """이름을 물을 때마다 차례로 주는 주소. 마지막 것은 되풀이한다."""
    left = list(answers)
    monkeypatch.setattr(fetch.socket, "getaddrinfo", lambda host, port, *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (at, port)) for at in (left.pop(0) if len(left) > 1 else left[0])])


@pytest.mark.parametrize("answers", [[["127.0.0.1"]], [["140.82.112.3", "127.0.0.1"]]])
def test_a_name_that_points_inside_is_not_even_connected(monkeypatch, listening, answers):
    port, heard = listening
    _names(monkeypatch, *answers)
    with pytest.raises(fetch.Stop, match="안쪽 주소"):
        fetch.PublicOnly("us.aws.cdn.hf.co", port, timeout=3).connect()
    time.sleep(0.05)
    assert heard == []


def test_a_name_that_changes_while_connecting_is_caught(monkeypatch, listening):
    """처음 물을 때는 바깥, 이을 때는 안쪽을 가리키는 이름. TLS 를 건너뛰고 상대의 주소만 본다."""
    port, heard = listening
    _names(monkeypatch, ["140.82.112.3"], ["127.0.0.1"])
    monkeypatch.setattr(fetch.http.client.HTTPSConnection, "connect", fetch.http.client.HTTPConnection.connect)
    made = fetch.PublicOnly("us.aws.cdn.hf.co", port, timeout=3)
    with pytest.raises(fetch.Stop, match="안쪽 주소"):
        made.request("GET", "/x")
    time.sleep(0.05)
    assert made.sock is None and b"".join(heard) == b""  # 요청은 나가지 않음


def test_open_url_uses_the_check_and_a_proxy_still_works(monkeypatch, listening):
    port, heard = listening
    for name in ("https_proxy", "HTTPS_PROXY", "no_proxy", "NO_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(fetch.urllib.request, "getproxies", dict)
    with monkeypatch.context() as inside:
        _names(inside, ["192.168.0.1"])
        with pytest.raises(fetch.Stop, match="안쪽 주소"):
            fetch.open_url("https://zenodo.org/x", stay=False)
    monkeypatch.setattr(fetch.urllib.request, "getproxies", lambda: {"https": f"http://127.0.0.1:{port}"})
    with pytest.raises(OSError):  # 듣기만 하는 자리라 답은 없다
        fetch.open_url("https://zenodo.org/x", stay=False)
    assert heard and heard[0].startswith(b"CONNECT zenodo.org:443")


def test_papers_are_asked_for_with_a_pause(monkeypatch, tmp_path, server):
    slept = []
    monkeypatch.setattr(fetch.time, "sleep", slept.append)
    monkeypatch.setattr(fetch, "_last", {})
    monkeypatch.setitem(fetch.PAUSE, "zenodo.org", 15)
    run(tmp_path, item(file()), item(file(), folder="zenodo-2"))
    assert len(slept) == 1 and 14 < slept[0] <= 15


def test_it_needs_nothing_installed():
    """묶음에 글 그대로 들어가 남의 컴퓨터에서 돈다."""
    text = Path(fetch.__file__).read_text(encoding="utf-8")
    tree = ast.parse(text, feature_version=(3, 8))
    used = {a.name.partition(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {n.module.partition(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert used <= set(sys.stdlib_module_names) and not used & {"subprocess", "multiprocessing", "ctypes", "importlib", "runpy", "pickle", "zipfile"}
    called = {n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "") for n in ast.walk(tree) if isinstance(n, ast.Call)}
    assert not called & {"system", "popen", "startfile", "eval", "exec", "__import__", "extract", "extractall", "symlink", "symlink_to", "chmod"}


@pytest.mark.parametrize("names", [("A.txt", "a.txt"), ("Dir/x", "dir/y"), ("a", "A/b"), ("caf\u00e9", "cafe\u0301"), ("\uac00", "\u1100\u1161"), ("x", "x")])
def test_names_that_would_cover_each_other_are_refused(server, tmp_path, monkeypatch, names):
    """대소문자만 다른 파일이 서로 덮고도 받음으로 적히던 일(PR #401 검토 3). 이름을 가리는 컴퓨터에서도 결과가 같다."""
    for order in (names, names[::-1]):
        [row] = run(tmp_path, item(*(file(n, url="https://zenodo.org/data.csv") for n in order)))
        assert row["state"] == fetch.FAILED and "서로 덮을 수 있는" in row["told"] and server == []
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["received.json", "received.md"]


def test_every_file_is_compared_again_at_the_end(server, tmp_path, monkeypatch):
    """이름을 미리 보는 것을 지나쳤어도 덮인 파일은 받음이 되지 않는다."""
    keep = fetch.download

    def later(entry, target, *more):
        keep(entry, target, *more)
        if target.name == "b.csv":
            (target.parent / "a.csv").write_bytes(b"covered")

    monkeypatch.setattr(fetch, "download", later)
    [row] = run(tmp_path, item(file("a.csv", url="https://zenodo.org/data.csv"), file("b.csv", url="https://zenodo.org/data.csv")))
    assert row["state"] == fetch.FAILED and "a.csv" in row["told"] and not (tmp_path / "out/zenodo-1").exists()
