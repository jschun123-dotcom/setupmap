"""판정 모델에 저절로 잇기(이슈 #607)의 계약: 사람이 할 일이 없음, 허락 전에는 아무것도 나가지 않음, 토큰이 새지 않음, 썼는지가 기록과 결과에 남음."""
import io
import json
import os
import re
import stat
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from test_steps import GOOD
from test_toolbox import EXAMPLE, PACK, PURPOSE, Web, box, record, walk

from fogmap import bundle, link, tools_server
from fogmap.check import check_file
from fogmap.record import ordered_by
from fogmap.steps import Refused, read_events
from fogmap.toolbox import Toolbox, ToolError

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "fgm_device_" + "Ab3-_" * 8
LOGIN = "fgm_agent_" + "Ab3-_" * 8
RANKED = lambda body: (200, {"order": [{"index": i} for i in reversed(range(len(body["candidates"])))]})  # noqa: E731


class Server(Web):
    """기기 토큰을 주고 차례를 답하는 우리 서버."""

    def __init__(self, device=(201, {"token": TOKEN}), rank=RANKED):
        super().__init__()
        self.device, self.rank = device, rank

    def __call__(self, method, url, body=None, token=None):
        self.seen.append((method, url, body, token))
        if url.endswith("/agent/devices"):
            return self.device
        if url.endswith("/agent/rank"):
            return self.rank(body) if callable(self.rank) else self.rank
        return (0, None) if "/api/v1/" in url else (200, {})

    @property
    def paths(self):
        return [s[1].split("/api/v1")[1] for s in self.to_server]


def fresh(tmp_path, web, **env):
    """토큰이 없는 새 사용자."""
    (tmp_path / "work").mkdir(exist_ok=True)
    return Toolbox(env={"CLAUDE_PROJECT_DIR": str(tmp_path / "work"), "FOGMAP_HOME": str(tmp_path / "home"), "FOGMAP_SERVER": "https://s.test", **env}, web=web, by="ai:시험",
                   pdf=lambda *a: "시험이라 만들지 않음")


def device(tmp_path, server="https://s.test"):
    return Path(link.path({"FOGMAP_HOME": str(tmp_path / "home")}, server))


def kept(tmp_path):
    return read_events(str(tmp_path / "work/fogmap-runs/r/record.jsonl"))


def ask_judge(b):
    return b.order(approved=re.search(r"approved 에 (\w{8})", b.order())[1], answer="네")


def files(folder):
    return {p: p.read_bytes() for p in Path(folder).rglob("*") if p.is_file()}


# ---------- 저절로 잇기 ----------

def test_a_new_user_does_nothing_but_say_yes(tmp_path):
    b = walk(fresh(tmp_path, web := Server()), "read")
    shown = b.order()
    assert web.to_server == [] and not (tmp_path / "home").exists() and "로그인이나 등록은 필요 없고" in shown      # 허락 전에는 토큰도 받지 않는다
    assert "판정 모델이 정한" in b.order(approved=re.search(r"approved 에 (\w{8})", shown)[1], answer="네")
    assert web.paths == ["/agent/devices", "/agent/rank"] and web.to_server[0][2:] == ({}, None) and web.to_server[1][3] == TOKEN
    if os.name != "nt":
        assert stat.S_IMODE(device(tmp_path).stat().st_mode) == 0o600
    ask_judge(b)
    assert web.paths == ["/agent/devices", "/agent/rank", "/agent/rank"]      # 다음부터는 받아 둔 것


def test_a_login_token_comes_first(tmp_path):
    ask_judge(walk(fresh(tmp_path, web := Server(), FOGMAP_AGENT_TOKEN=LOGIN), "read"))
    assert web.paths == ["/agent/rank"] and web.to_server[0][3] == LOGIN and not (tmp_path / "home").exists()


def test_a_device_token_does_not_open_links(tmp_path):
    b = walk(fresh(tmp_path, web := Server()))
    ask = len(web.to_server)
    with pytest.raises(ToolError, match="로그인한 사람만"):
        b.share()
    assert len(web.to_server) == ask


@pytest.mark.parametrize("kept_file", [b"\xff\xfe x", b"hello", b"", b"[]", b"{}", TOKEN.encode(), json.dumps({"server": "https://s.test", "token": 3}).encode(), json.dumps({"server": "https://s.test", "token": "x"}).encode()])
def test_a_broken_file_is_replaced(tmp_path, kept_file):
    (tmp_path / "home").mkdir()
    device(tmp_path).write_bytes(kept_file)
    ask_judge(walk(fresh(tmp_path, web := Server()), "read"))
    assert web.paths[0] == "/agent/devices" and json.loads(device(tmp_path).read_text(encoding="utf-8")) == {"server": "https://s.test", "token": TOKEN}


OTHERS = ["https://evil.test", "http://s.test", "https://s.test:8443", "https://S.test", "https://s.test.evil.test"]


@pytest.mark.parametrize("other", OTHERS)
def test_a_token_goes_only_to_the_server_that_gave_it(tmp_path, other):
    """서버 주소를 바꾸면 앞 서버의 토큰이 나가지 않고, 새 서버의 것을 따로 받으며, 돌아오면 앞의 것을 다시 쓴다."""
    theirs = "fgm_device_" + "Zz9-_" * 8
    ask_judge(walk(fresh(tmp_path, Server()), "read"))
    there = fresh(tmp_path, web := Server(device=(201, {"token": theirs})), FOGMAP_SERVER=other)
    ask_judge(there)
    assert web.paths == ["/agent/devices", "/agent/rank"] and web.to_server[1][3] == theirs and all(s[1].startswith(other + "/api/") for s in web.to_server)
    assert TOKEN not in str(web.seen) and len(list((tmp_path / "home").iterdir())) == 2
    ask_judge(fresh(tmp_path, web := Server()))
    assert web.paths == ["/agent/rank"] and web.to_server[0][3] == TOKEN


def test_a_file_moved_to_another_servers_place_is_not_used(tmp_path):
    ask_judge(walk(fresh(tmp_path, Server()), "read"))
    os.replace(device(tmp_path), device(tmp_path, "https://evil.test"))
    ask_judge(fresh(tmp_path, web := Server(device=(0, None)), FOGMAP_SERVER="https://evil.test"))
    assert web.paths == ["/agent/devices"] and TOKEN not in str(web.seen)


def test_yes_in_advance_and_never(tmp_path):
    b = walk(fresh(tmp_path, web := Server(), FOGMAP_JUDGE="on"), "read")
    assert "판정 모델이 정한" in b.order() and web.paths == ["/agent/devices", "/agent/rank"]
    told = next(e for e in kept(tmp_path) if e["result"] == "send-purpose")
    assert told["by"] == "rule:FOGMAP_JUDGE" and "quote" not in told      # 사람이 한 말로 적지 않는다
    (tmp_path / "off").mkdir()
    b = walk(fresh(tmp_path / "off", web := Server(), FOGMAP_JUDGE="off"), "read")
    assert "꺼 둠" in b.order() and web.to_server == []


# ---------- 썼는지가 남음 ----------

def finish(b):
    for _, batch in GOOD[[n for n, _ in GOOD].index("read"):]:
        b.add(batch)
    return b.map()


def results(tmp_path, said):
    home = tmp_path / "work/fogmap-runs/r"
    return said, (home / "found.md").read_text(encoding="utf-8"), (home / "map.html").read_text(encoding="utf-8")


def test_judge_order_is_in_the_record_and_the_results(tmp_path):
    b = walk(fresh(tmp_path, Server()), "read")
    ask_judge(b)
    for text in results(tmp_path, finish(b)):
        assert "판정 모델이 읽을 차례를 정함" in text and "판정 모델 없이 돎" not in text
    assert ordered_by(kept(tmp_path))[0] is True and not check_file(str(tmp_path / "work/fogmap-runs/r/record.jsonl"))


@pytest.mark.parametrize("web, asks, why", [
    (Server(device=(0, None)), True, "닿지 않음"), (Server(device=(429, None)), True, "이을 수 있는 수"), (Server(device=(201, {"token": "x"})), True, "받지 못함"),
    (Server(device=(201, None)), True, "받지 못함"), (Server(rank=(0, None)), True, "닿지 않음"), (Server(rank=(401, None)), True, "폐기됐거나"),
    (Server(rank=(429, None)), True, "물을 수 있는 수"), (Server(), False, "묻지 않음")])
def test_a_run_without_the_judge_says_so_and_why(tmp_path, web, asks, why):
    b = walk(fresh(tmp_path, web), "read")
    if asks:
        assert sorted(re.findall(r"(\d)번 ", ask_judge(b))) == ["1", "2", "4"]      # 그래도 차례는 나온다
    said = finish(b)
    for text in results(tmp_path, said):
        assert "판정 모델 없이 돎" in text and why in text
    b.map()
    assert sum(e["step"] == "order" for e in kept(tmp_path)) == 1 and not check_file(str(tmp_path / "work/fogmap-runs/r/record.jsonl"))


def test_the_ai_cannot_write_that_the_judge_was_used(tmp_path):
    b = walk(box(tmp_path), "read")
    with pytest.raises(Refused, match="도구가 적는다"):
        b.add([{"step": "order", "result": "judge-model", "source": "https://s.test"}])


def test_a_record_from_before_says_nothing(tmp_path):
    assert ordered_by([{"step": "scope"}]) is None


# ---------- 토큰이 새지 않음 ----------

class Judge(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path, self.headers.get("Authorization"), body))
        self.send_response(201 if self.path.endswith("/devices") else 200)
        self.end_headers()
        self.wfile.write(json.dumps({"token": TOKEN} if self.path.endswith("/devices") else RANKED(body)[1]).encode())

    def log_message(self, *a):
        pass


def test_the_real_program_uses_the_judge_and_the_token_stays_out(tmp_path):
    """진짜 프로그램을 띄워 표준 입출력으로 조사 하나를 끝까지. 서버만 이 시험이 흉내 낸다."""
    server = HTTPServer(("127.0.0.1", 0), Judge)
    server.seen = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    work = tmp_path / "work"
    work.mkdir()
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(work), "FOGMAP_HOME": str(tmp_path / "home"), "FOGMAP_SERVER": f"http://127.0.0.1:{server.server_port}", "PYTHONUTF8": "1", "PYTHONPATH": str(ROOT)}
    env.pop("FOGMAP_AGENT_TOKEN", None)
    env.pop("FOGMAP_JUDGE", None)
    # PDF 를 만들려고 브라우저를 띄우는 것만 뺀다
    program = "from fogmap import slides, tools_server; slides.browsers = lambda: []; tools_server.main()"
    p = subprocess.Popen([sys.executable, "-c", program], cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    heard = []

    def call(tool, **args):
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}).encode() + b"\n")
        p.stdin.flush()
        heard.append(p.stdout.readline().decode("utf-8"))
        return json.loads(heard[-1])["result"]["content"][0]["text"]

    call("fogmap_start", purpose=PURPOSE, name="r")
    for name, batch in GOOD:
        if name == "read":
            code = re.search(r"approved 에 (\w{8})", call("fogmap_order"))[1]
            assert not server.seen                   # 허락하기 전에는 아무것도 나가지 않는다
            call("fogmap_order", approved=code, answer="네")
        call("fogmap_add", events=batch)
    call("fogmap_map")
    _, err = p.communicate(timeout=30)
    server.shutdown()
    assert [(path, auth) for path, auth, _ in server.seen] == [("/api/v1/agent/devices", None), ("/api/v1/agent/rank", f"Bearer {TOKEN}")]
    assert ordered_by(read_events(str(work / "fogmap-runs/r/record.jsonl")))[0]
    assert TOKEN not in "".join(heard) + err.decode("utf-8") and not any(TOKEN.encode() in data for data in files(work).values())


def test_setup_and_errors_do_not_carry_the_token(tmp_path):
    b = walk(box(tmp_path, Web((500, None)), LOGIN))
    said = [b.map(), b.setup([PACK], example=EXAMPLE), b.share()]
    out = io.BytesIO()
    tools_server.serve(b, [json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "fogmap_share", "arguments": {"approved": "x"}}}).encode()], out)
    assert LOGIN not in "".join(said) + out.getvalue().decode("utf-8") and not any(LOGIN.encode() in data for data in files(tmp_path).values())


def test_a_token_pasted_into_the_talk_is_not_written(tmp_path):
    b = box(tmp_path)
    b.start(f"{PURPOSE}. 토큰은 {TOKEN} 이야", "r")
    b.add(GOOD[0][1])
    text = record(tmp_path).read_text(encoding="utf-8")
    assert TOKEN not in text and "토큰은" in text
    assert bundle._secret_hits(f"x {TOKEN}")
