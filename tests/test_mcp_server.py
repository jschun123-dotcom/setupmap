"""MCP 서버 계약(이슈 #186): 툴 입출력 형식, 응답 길이, 잘못된 작업 번호, 프로토콜 오류.

진짜 HTTP 서버를 띄우고 가짜 엔진(tests/fake_engine.py)으로 조사를 흉내 낸다. 기대값은 PlayMCP 규칙
(툴 3~10개, annotations 다섯 값, 이름에 kakao 없음, 설명 1,024자 이하, 응답 24,000자 이하, TextContent)에서 정한다.
"""

import json
import os
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from fogmap import mcp_jobs
from fogmap.mcp_server import serve

FAKE = Path(__file__).resolve().parent / "fake_engine.py"
ANNOTATION_KEYS = {"title", "readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"}
LIMIT = 24_000


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("FOGMAP_ENGINE_CMD", f"{shlex.quote(sys.executable)} {shlex.quote(str(FAKE))}")
    for k in ("FOGMAP_MCP_TOKEN", "FOGMAP_MCP_ALLOWED_ORIGINS", "FAKE_SLEEP", "FAKE_EXIT", "FAKE_FOUND_CHARS",
              "FAKE_BAD_RECORD", "FAKE_NO_FOUND", "FAKE_RECORD", "FAKE_SKIP_BY", "FAKE_PROBE", "FAKE_CHILD", "FOGMAP_ENGINE_TIMEOUT", "FAKE_SCOPE_BY"):
        monkeypatch.delenv(k, raising=False)
    started = []

    def start(max_running=1, **env):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        httpd = serve("127.0.0.1", 0, str(tmp_path / "jobs"), max_running=max_running)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        started.append(httpd)
        return Client(f"http://127.0.0.1:{httpd.server_address[1]}", tmp_path / "jobs")

    yield start
    for h in started:
        h.shutdown()
        h.server_close()
    for pid_file in (tmp_path / "jobs").glob("fm-*/runner.pid"):   # 남은 가짜 조사(실행기와 엔진) 끄기
        try:
            pid = int(pid_file.read_text())
        except ValueError:
            continue
        if hasattr(os, "killpg"):
            try:
                os.killpg(pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
        else:                    # 윈도: 프로세스 묶음이 없어 실행기와 그 아래 엔진을 함께 끔
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)


class Client:
    def __init__(self, base, root):
        self.base, self.root, self.n = base, root, 0

    def post(self, body, headers=None, raw=False):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        h.update(headers or {})
        req = urllib.request.Request(self.base + "/mcp", data=data, headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                text = r.read().decode()
                return r.status, (json.loads(text) if text else None)
        except urllib.error.HTTPError as e:
            text = e.read().decode()
            return e.code, (json.loads(text) if text and e.headers.get("Content-Type", "").startswith("application/json") else None)

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=10) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def rpc(self, method, params=None):
        self.n += 1
        status, body = self.post({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}})
        assert status == 200
        assert body["id"] == self.n
        return body

    def call(self, name, **args):
        res = self.rpc("tools/call", {"name": name, "arguments": args})["result"]
        assert set(res) == {"content", "isError"}
        assert len(res["content"]) == 1 and res["content"][0]["type"] == "text"
        text = res["content"][0]["text"]
        assert len(text) <= LIMIT
        return text, res["isError"]

    def wait_done(self, job_id, timeout=20):
        d = self.root / job_id
        end = time.time() + timeout
        while time.time() < end:
            if mcp_jobs.state(str(d))[0] != "running":
                return mcp_jobs.state(str(d))[0]
            time.sleep(0.05)
        raise AssertionError("가짜 조사가 끝나지 않음")


def map_path_of(text, jid):
    """툴 응답 속 지도 주소의 길(/maps/<번호>?key=<열쇠>)."""
    import re
    m = re.search(r"/maps/" + jid + r"\?key=[A-Za-z0-9_-]{20,}", text)
    assert m, text
    return m.group(0)


def job_id_of(text):
    import re
    m = re.search(r"fm-[0-9a-f]{24}", text)
    assert m, text
    return m.group(0)


# ---- 툴 목록 형식 ----
def test_tools_list_meets_playmcp_rules(server):
    c = server()
    tools = c.rpc("tools/list")["result"]["tools"]
    assert 3 <= len(tools) <= 10
    assert [t["name"] for t in tools] == ["fogmap_start_research", "fogmap_research_status", "fogmap_research_result"]
    for t in tools:
        assert {"name", "description", "inputSchema", "annotations"} <= set(t)
        assert "kakao" not in t["name"].lower()
        assert len(t["description"]) <= 1024 and "안개지도" in t["description"]
        assert t["inputSchema"]["type"] == "object" and t["inputSchema"]["required"]
        assert set(t["annotations"]) == ANNOTATION_KEYS
    ro = {t["name"]: t["annotations"]["readOnlyHint"] for t in tools}
    assert ro == {"fogmap_start_research": False, "fogmap_research_status": True, "fogmap_research_result": True}


def test_initialize_negotiates_supported_version(server):
    c = server()
    for want, got in (("2025-03-26", "2025-03-26"), ("2025-11-25", "2025-11-25"), ("2099-01-01", "2025-11-25")):
        r = c.rpc("initialize", {"protocolVersion": want, "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
        assert r["result"]["protocolVersion"] == got
        assert "tools" in r["result"]["capabilities"]
        assert "kakao" not in r["result"]["serverInfo"]["name"].lower()


# ---- 세 툴: 시작 → 진행 → 결과 ----
def test_start_returns_at_once_then_status_and_result(server):
    c = server(FAKE_SLEEP="3")
    t0 = time.perf_counter()
    text, err = c.call("fogmap_start_research", purpose="집에 있는 재료로 저녁 요리를 골라 주는 앱")
    assert time.perf_counter() - t0 < 1.0          # 엔진(3초 이상)을 기다리지 않음
    assert not err
    jid = job_id_of(text)
    path = map_path_of(text, jid)

    text, err = c.call("fogmap_research_status", job_id=jid)
    assert not err and "돌고 있음" in text and jid in text
    text, err = c.call("fogmap_research_result", job_id=jid)
    assert not err and "끝난 뒤" in text

    assert c.wait_done(jid) == "done"
    text, err = c.call("fogmap_research_status", job_id=jid)
    assert not err and "끝남" in text
    text, err = c.call("fogmap_research_result", job_id=jid)
    assert not err
    assert map_path_of(text, jid) == path and "# 찾은 것" in text
    three_numbers_are(text, [json.loads(x) for x in EXAMPLE.read_text(encoding="utf-8").splitlines()], (3, 4, {"W": (1, 3)}, 2))
    assert text.index("## 이미 있는 비슷한 프로젝트") < text.index("## 무엇이 다른가 (AI 초안)") < text.index("### 기록에서 센 숫자")
    status, page = c.get(path)
    assert status == 200 and page.lstrip().lower().startswith("<!doctype html")


EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "record.jsonl"


def known_record(path):
    """예시 기록을 조금 바꾼 알려진 기록(예시 그대로면 예시를 세는 잘못도 통과하므로 숫자가 다르게)."""
    ev = [json.loads(line) for line in EXAMPLE.read_text(encoding="utf-8").splitlines() if line.strip()]
    ev[0]["plan"]["unexplored"] = ev[0]["plan"]["unexplored"] + ["라디오"]
    ev[6].update(result="drop", reason="주제 밖")        # seq 7: 항목 2를 1단계에서 버림
    ev[12].update(result="found", item=2)               # seq 13: 목록 W의 W3이 우리 항목 2
    path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in ev), encoding="utf-8")
    return ev


def three_by_rule(events):
    """세 숫자를 규칙대로 따로 셈(fogmap.count를 쓰지 않음).
    ① 읽음 / 범위 안(범위 단계까지 거르기를 모두 통과했거나 되살린 항목, 같은 항목·단계는 마지막 것)
    ② 목록마다 찾음 / 줄 수(줄은 entry_id) ③ 범위안의 이름만 아는 곳 수"""
    plan = next(e["plan"] for e in events if e["step"] == "scope")
    stage = plan.get("scope_stage", 1)
    filt, rescued, items, read, cross = {}, set(), set(), set(), {}
    for e in events:
        if e["step"] in ("collect", "rescue"):
            items.add(e["item"])
        if e["step"] == "rescue":
            rescued.add(e["item"])
        if e["step"] == "filter":
            filt[(e["item"], e["stage"])] = e["result"]
        if e["step"] == "read" and e["result"] == "read":
            read.add(e["item"])
        if e["step"] == "crosscheck":
            cross.setdefault(e["list"], {})[e.get("entry_id") or e["entry"]] = e["result"]
    in_scope = {i for i in items if i in rescued or all(filt.get((i, s)) == "pass" for s in range(1, stage + 1))}
    overlap = {k: (sum(r == "found" for r in v.values()), len(v)) for k, v in cross.items()}
    return len(read & in_scope), len(in_scope), overlap, len(plan["unexplored"])


def three_numbers_are(text, events, by_hand):
    """답의 세 숫자가 기록에서 규칙대로 따로 센 값, 손으로 적어 둔 값과 모두 같음."""
    seen, in_scope, overlap, unexplored = three_by_rule(events)
    assert (seen, in_scope, overlap, unexplored) == by_hand
    assert f"① 범위 안에서 본 수: {seen} / {in_scope} (" in text
    for name, (found, total) in overlap.items():
        assert f"② 다른 목록과 겹침 {name}(목록 전체): {found} / {total} (" in text
    assert f"③ 어느 목록에도 없는 곳(이름만): {unexplored} (" in text


def test_the_real_cli_run_gives_its_own_numbers(server, tmp_path):
    """CLI 시험(이슈 #414)의 실제 기록을 넣으면 답의 숫자가 그 기록의 것이고, 비슷한 프로젝트가 그 위에 나옴."""
    real = (Path(__file__).parent / "fixtures" / "cli414_workout.jsonl").read_text(encoding="utf-8").splitlines()
    rec = tmp_path / "real.jsonl"                    # 확인 건너뜀은 가짜 엔진이 범위안 바로 뒤에 넣으므로 원래 줄은 뺌
    rec.write_text("\n".join(x for x in real if '"scope-unconfirmed"' not in x) + "\n", encoding="utf-8")
    c = server(FAKE_RECORD=str(rec))
    jid = job_id_of(c.call("fogmap_start_research", purpose="운동 기록 모아 보기")[0])
    assert c.wait_done(jid) == "done"
    text, err = c.call("fogmap_research_result", job_id=jid)
    assert not err
    three_numbers_are(text, [json.loads(x) for x in real], (21, 26, {"Awesome-Selfhosted": (2, 8)}, 2))
    assert text.index("- **workout-tracker** <https://github.com/jovandeginste/workout-tracker>") < text.index("① 범위 안에서 본 수")


def test_result_numbers_match_known_record(server, tmp_path):
    """결과의 세 숫자가 알려진 기록에서 규칙대로 센 값과 하나하나 같음('[세 숫자]' 글자만 보지 않음)."""
    rec = tmp_path / "known.jsonl"
    seen, in_scope, overlap, unexplored = three_by_rule(known_record(rec))
    assert (seen, in_scope, overlap, unexplored) == (3, 3, {"W": (2, 3)}, 3)   # 예시 기록(3/4, 1/3, 2)과 다름
    c = server(FAKE_RECORD=str(rec))
    jid = job_id_of(c.call("fogmap_start_research", purpose="알려진 기록")[0])
    assert c.wait_done(jid) == "done"
    text, err = c.call("fogmap_research_result", job_id=jid)
    assert not err
    assert f"① 범위 안에서 본 수: {seen} / {in_scope} (" in text
    for name, (found, total) in overlap.items():
        assert f"② 다른 목록과 겹침 {name}(목록 전체): {found} / {total} (" in text
    assert f"③ 어느 목록에도 없는 곳(이름만): {unexplored} (" in text


def test_result_is_cut_under_limit_with_map_link(server):
    c = server(FAKE_FOUND_CHARS="100000")
    jid = job_id_of(c.call("fogmap_start_research", purpose="긴 결과")[0])
    assert c.wait_done(jid) == "done"
    text, err = c.call("fogmap_research_result", job_id=jid)
    assert not err and len(text) <= LIMIT
    assert text.rstrip().endswith(map_path_of(text, jid) + ")")       # 잘린 곳 뒤에 전체를 볼 링크(열쇠 포함)


def test_engine_failure_is_reported(server):
    c = server(FAKE_EXIT="3")
    text = c.call("fogmap_start_research", purpose="실패하는 조사")[0]
    jid, path = job_id_of(text), map_path_of(text, job_id_of(text))
    assert c.wait_done(jid) == "failed"
    text, err = c.call("fogmap_research_status", job_id=jid)
    assert not err and "실패" in text and "끝 코드 3" in text
    text, err = c.call("fogmap_research_result", job_id=jid)
    assert not err and "끝난 뒤" in text
    assert c.get(path)[0] == 404


@pytest.mark.parametrize("env, why", [({"FAKE_BAD_RECORD": "1"}, "기록 검사 문제"),
                                      ({"FAKE_NO_FOUND": "1"}, "found.md")])
def test_engine_exit_zero_with_bad_output_is_failed(server, env, why):
    """엔진 끝 코드가 0이어도 기록 검사에 걸리거나 답이 없으면 실패. 결과·지도로 내지 않음."""
    c = server(**env)
    text = c.call("fogmap_start_research", purpose="잘못 끝난 조사")[0]
    jid = job_id_of(text)
    assert c.wait_done(jid) == "failed"
    text, err = c.call("fogmap_research_status", job_id=jid)
    assert not err and "실패" in text and why in text
    text, err = c.call("fogmap_research_result", job_id=jid)
    assert not err and "끝난 뒤" in text and "[세 숫자]" not in text
    assert c.get(map_path_of(text, jid) if "key=" in text else f"/maps/{jid}")[0] in (403, 404)
    assert not (c.root / jid / "fogmap.html").exists()


def test_agent_entry_skip_is_recorded_and_left_out_of_autonomy(server):
    """MCP로 맡긴 조사: 범위안마다 바로 뒤에 '확인 없이 진행(에이전트 입구)' 사건과 이유가 남고, 조사째로 자율 집계 밖으로 따로 셈(확인 요청 수는 내지 않음).
    지시문도 그 모양을 글자 그대로 시킴."""
    from fogmap import autonomy
    from fogmap.record import AGENT_ENTRY_BY, AGENT_ENTRY_REASON
    c = server()
    jid = job_id_of(c.call("fogmap_start_research", purpose="에이전트가 맡긴 조사")[0])
    assert c.wait_done(jid) == "done"
    events = autonomy.read_events(c.root / jid / "work" / "record.jsonl")
    scopes = sum(1 for e in events if e["step"] == "scope")
    assert scopes >= 1 and autonomy.tally(events) == {"agent_entry_run": True, "skipped": scopes}
    for i, e in enumerate(events):
        if e["step"] == "scope":
            nxt = events[i + 1]
            assert (nxt["step"], nxt["result"], nxt["by"]) == ("human", "scope-unconfirmed", AGENT_ENTRY_BY) and nxt["reason"]
    prompt = mcp_jobs.PROMPT.format(run="r", purpose="p", record="a", found="b", usage="c",
                                    agent_by=AGENT_ENTRY_BY, agent_reason=AGENT_ENTRY_REASON)
    assert AGENT_ENTRY_BY in prompt and AGENT_ENTRY_REASON in prompt


def test_human_scope_in_agent_entry_record_is_failed(server):
    """사람이 없는 입구 기록에 사람이 쓴 범위안(human:)이 있으면 지어낸 것이라 결과로 내지 않음(검토 3/3 지적 2)."""
    c = server(FAKE_SCOPE_BY="human:누구")
    jid = job_id_of(c.call("fogmap_start_research", purpose="지어낸 사람 범위안")[0])
    assert c.wait_done(jid) == "failed"
    text, err = c.call("fogmap_research_status", job_id=jid)
    assert not err and "human:" in text and "범위안" in text


def test_prepare_failure_is_recorded_as_failed(tmp_path, monkeypatch):
    """작업 준비(격리 폴더 만들기 등)가 넘어지면 엔진을 띄우지 않고 실패로 끝 표시(검토 3/3 지적 3)."""
    d = tmp_path / "fm-0123456789abcdef01234567"
    d.mkdir()
    (d / "job.json").write_text(json.dumps({"id": d.name, "purpose": "p"}), encoding="utf-8")

    def broken(_):
        raise OSError("디스크 가득")
    monkeypatch.setattr(mcp_jobs, "prepare_work", broken)
    monkeypatch.setattr(mcp_jobs.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("엔진을 띄움")))
    assert mcp_jobs.run(str(d)) != 0
    st, done = mcp_jobs.state(str(d))
    assert st == "failed" and "작업 준비 실패" in done["error"] and "디스크 가득" in done["error"]


def test_runner_is_killed_when_start_fails_after_spawn(server, monkeypatch):
    """실행기는 떴는데 그 뒤(pid 쓰기)가 넘어지면 실행기를 끄고 실패로 남김, 다음 요청 성공(검토 3/3 지적 3)."""
    c = server(FAKE_SLEEP="30")
    real, spawned, real_write_pid = mcp_jobs.subprocess.Popen, [], mcp_jobs._write_pid

    def spy(*a, **k):
        p = real(*a, **k)
        spawned.append(p)
        return p
    monkeypatch.setattr(mcp_jobs.subprocess, "Popen", spy)
    monkeypatch.setattr(mcp_jobs, "_write_pid", lambda d, pid: (_ for _ in ()).throw(OSError("pid 못 씀")))
    text, err = c.call("fogmap_start_research", purpose="pid 못 씀")
    assert err and "pid 못 씀" in text
    assert spawned and spawned[0].poll() is not None          # 첫째가 실행기(뒤는 끄는 명령일 수 있음)
    (failed,) = [p for p in c.root.iterdir() if p.name.startswith("fm-")]
    assert mcp_jobs.state(str(failed))[0] == "failed"
    monkeypatch.setattr(mcp_jobs.subprocess, "Popen", real)      # undo()는 가짜 엔진 설정까지 되돌려 쓰지 않음
    monkeypatch.setattr(mcp_jobs, "_write_pid", real_write_pid)
    monkeypatch.delenv("FAKE_SLEEP", raising=False)
    text, err = c.call("fogmap_start_research", purpose="다음 요청")
    assert not err and c.wait_done(job_id_of(text)) == "done"


@pytest.mark.parametrize("skip_by, why", [("ai:fake-engine", "에이전트 입구"),       # verify가 거름
                                         ("human:누구", "human:")])               # 기록 검사가 먼저 거름
def test_skip_not_marked_as_agent_entry_is_failed(server, skip_by, why):
    """건너뜀을 보통 건너뜀(ai:)이나 사람 답(human:)으로 적으면 결과로 내지 않음(자율 숫자에 섞이거나 없는 사람을 지어냄)."""
    c = server(FAKE_SKIP_BY=skip_by)
    jid = job_id_of(c.call("fogmap_start_research", purpose="표시 없는 건너뜀")[0])
    assert c.wait_done(jid) == "failed"
    text, err = c.call("fogmap_research_status", job_id=jid)
    assert not err and why in text


def test_result_withholds_numbers_when_record_fails_check(server):
    """끝난 뒤 기록이 검사에 걸리게 되면(덧붙여 쓰임 등) 결과는 세 숫자 대신 이유를 냄."""
    c = server()
    jid = job_id_of(c.call("fogmap_start_research", purpose="끝난 뒤 기록이 바뀐 조사")[0])
    assert c.wait_done(jid) == "done"
    rec = c.root / jid / "work" / "record.jsonl"
    n = len(rec.read_text(encoding="utf-8").splitlines())
    with rec.open("a", encoding="utf-8") as f:     # 이유 없는 버림(검사 문제)
        f.write(json.dumps({"seq": n + 1, "run": "example", "step": "filter", "result": "drop", "by": "rule:x",
                            "source": "s", "at": "2026-12-15", "item": 1, "stage": 1}) + "\n")
    text, err = c.call("fogmap_research_result", job_id=jid)
    assert not err
    assert "[세 숫자]" not in text and "범위 안에서 본 수" not in text
    assert "숫자를 내지 않음" in text and "기록 검사 문제" in text and "비슷한 프로젝트" not in text


def test_map_needs_its_own_key(server):
    """지도 주소는 작업마다 다른 열쇠가 있어야 열림. 번호만 알거나 다른 작업의 열쇠로는 403."""
    c = server(FAKE_SLEEP="0")
    t1 = c.call("fogmap_start_research", purpose="첫 조사")[0]
    j1 = job_id_of(t1)
    assert c.wait_done(j1) == "done"
    t2 = c.call("fogmap_start_research", purpose="둘째 조사")[0]
    j2 = job_id_of(t2)
    assert c.wait_done(j2) == "done"
    p1, p2 = map_path_of(t1, j1), map_path_of(t2, j2)
    k1, k2 = p1.split("key=")[1], p2.split("key=")[1]
    assert k1 != k2
    assert c.get(p1)[0] == 200 and c.get(p2)[0] == 200
    for bad in (f"/maps/{j1}", f"/maps/{j1}?key=", f"/maps/{j1}?key={k2}", f"/maps/{j1}?key={k1[:-1]}",
                f"/maps/{j1}?key={k1}x", f"/maps/{j1}?other={k1}"):
        assert c.get(bad)[0] == 403, bad
    with urllib.request.urlopen(c.base + p1, timeout=10) as r:
        assert r.headers.get("Referrer-Policy") == "no-referrer"


def test_second_start_refused_while_running(server):
    c = server(FAKE_SLEEP="5")
    _, err = c.call("fogmap_start_research", purpose="첫 조사")
    assert not err
    text, err = c.call("fogmap_start_research", purpose="둘째 조사")
    assert err and "돌고 있는 조사" in text


@pytest.mark.parametrize("limit", [1, 2])
def test_parallel_starts_stay_within_limit(server, monkeypatch, limit):
    """동시에 들어온 시작 요청 8개 중 한도만큼만 받음. 세기와 만들기 사이를 일부러 늦춰 겹치게 함."""
    slow = mcp_jobs.running_count

    def running_count(root):
        n = slow(root)
        time.sleep(0.2)
        return n

    monkeypatch.setattr(mcp_jobs, "running_count", running_count)
    c = server(max_running=limit, FAKE_SLEEP="5")
    results = []

    def go(i):
        cl = Client(c.base, c.root)
        results.append(cl.call("fogmap_start_research", purpose=f"동시 조사 {i}")[1])

    threads = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(False) == limit and results.count(True) == 8 - limit
    assert len(list(c.root.glob("fm-*"))) == limit


def test_simultaneous_requests_wait_for_busy_server(tmp_path):
    """서버가 바빠 연결을 아직 못 받는 사이 동시에 온 요청 8개도 끊기지 않고 모두 답을 받음(이슈 #480)."""
    httpd = serve("127.0.0.1", 0, str(tmp_path / "jobs"))
    addr = httpd.server_address
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()
    head = f"POST /mcp HTTP/1.1\r\nHost: fogmap\r\nConnection: close\r\nContent-Length: {len(body)}\r\n\r\n".encode()
    socks, started = [], False
    try:
        for _ in range(8):                      # 받기(serve_forever)를 시작하기 전에 연결하고 보냄
            s = socket.create_connection(addr, timeout=5)
            socks.append(s)
            s.sendall(head + body)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        started = True
        for s in socks:
            with s.makefile("rb") as f:
                answer = f.read()
            assert answer.split(b"\r\n")[0].split()[1] == b"200"
            assert json.loads(answer.split(b"\r\n\r\n", 1)[1]) == {"jsonrpc": "2.0", "id": 1, "result": {}}
    finally:
        for s in socks:
            s.close()
        if started:
            httpd.shutdown()
        httpd.server_close()


# ---- 잘못된 입력 ----
@pytest.mark.parametrize("tool", ["fogmap_research_status", "fogmap_research_result"])
@pytest.mark.parametrize("bad", ["", "123", "../../etc", "fm-../x", "FM-" + "a" * 24, "fm-" + "g" * 24, "fm-" + "a" * 25])
def test_bad_job_id_format(server, tool, bad):
    text, err = server().call(tool, job_id=bad)
    assert err and "형식" in text


@pytest.mark.parametrize("tool", ["fogmap_research_status", "fogmap_research_result"])
def test_unknown_job_id(server, tool):
    text, err = server().call(tool, job_id="fm-" + "0" * 24)
    assert err and "없습니다" in text


@pytest.mark.parametrize("tool", ["fogmap_research_status", "fogmap_research_result"])
def test_missing_or_non_string_job_id(server, tool):
    c = server()
    for args in ({}, {"job_id": 7}, {"job_id": None}):
        r = c.rpc("tools/call", {"name": tool, "arguments": args})["result"]
        assert r["isError"] is True


@pytest.mark.parametrize("purpose", ["", "   ", "가" * 501, "목적\x00숨김"])
def test_bad_purpose(server, purpose):
    text, err = server().call("fogmap_start_research", purpose=purpose)
    assert err


def test_purpose_at_limit_is_accepted(server):
    _, err = server().call("fogmap_start_research", purpose="가" * 500)
    assert not err


# ---- 프로토콜 ----
def test_protocol_errors(server):
    c = server()
    assert c.rpc("tools/call", {"name": "kakao_x", "arguments": {}})["error"]["code"] == -32602
    assert c.rpc("resources/list")["error"]["code"] == -32601
    assert c.rpc("ping")["result"] == {}
    status, body = c.post(b"{not json")
    assert status == 400 and body["error"]["code"] == -32700
    status, body = c.post({"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert status == 202 and body is None
    assert c.get("/mcp")[0] == 405
    assert c.get("/maps/fm-" + "0" * 24)[0] == 404
    status, _ = c.post({"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"MCP-Protocol-Version": "1999-01-01"})
    assert status == 400


@pytest.mark.parametrize("name", [["fogmap_research_status"], {"x": 1}, 7, None])
def test_non_string_tool_name_is_rpc_error(server, name):
    c = server()
    r = c.rpc("tools/call", {"name": name, "arguments": {}})
    assert r["error"]["code"] == -32602 and "result" not in r
    assert c.rpc("ping")["result"] == {}          # 서버는 그대로 답함


def test_token_and_origin(server):
    c = server(FOGMAP_MCP_TOKEN="t0ken", FOGMAP_MCP_ALLOWED_ORIGINS="https://ok.example")
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    assert c.post(ping)[0] == 401
    assert c.post(ping, {"Authorization": "Bearer nope"})[0] == 401
    assert c.post(ping, {"Authorization": "Bearer t0ken"})[0] == 200
    assert c.post(ping, {"Authorization": "Bearer t0ken", "Origin": "https://evil.example"})[0] == 403
    assert c.post(ping, {"Authorization": "Bearer t0ken", "Origin": "https://ok.example"})[0] == 200


def test_alive_does_not_end_the_process():
    """진행 보기는 실행기가 살아 있나만 본다. 보는 것으로 프로세스를 끝내면 안 됨(윈도의 os.kill(pid, 0)은 끝내 버림)."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert mcp_jobs._alive(p.pid) and mcp_jobs._alive(p.pid)
        assert p.poll() is None
    finally:
        p.kill()
        p.wait()
    assert not mcp_jobs._alive(p.pid)


def test_refusal_reaches_client_even_with_unread_body(server):
    """거절(401·403)도 클라이언트가 받아야 함. 몸을 읽지 않고 답하면 연결이 끊겨(윈도 RST) 답 대신 연결 오류가 남."""
    c = server(FOGMAP_MCP_TOKEN="t0ken", FOGMAP_MCP_ALLOWED_ORIGINS="https://ok.example")
    big = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"pad": "x" * 900_000}}).encode()
    for _ in range(3):
        assert c.post(big)[0] == 401
        assert c.post(big, {"Authorization": "Bearer t0ken", "Origin": "https://evil.example"})[0] == 403


def test_engine_runs_in_isolated_work_folder(server, tmp_path):
    """엔진은 작업마다의 격리 폴더(work/)를 작업 폴더로 받고, 그 안에는 스킬 글만 있음. 저장소·job.json(지도 열쇠)은 밖
    (PR #210 검토 2/2 지적 2)."""
    probe_file = tmp_path / "probe.json"            # 진단 파일은 테스트 임시 폴더에만(검토 3/3 지적 4)
    c = server(FAKE_PROBE=str(probe_file))
    jid = job_id_of(c.call("fogmap_start_research", purpose="격리 폴더 확인")[0])
    assert c.wait_done(jid) == "done"
    probe = json.loads(probe_file.read_text(encoding="utf-8"))
    assert os.path.realpath(probe["cwd"]) == os.path.realpath(c.root / jid / "work")
    assert probe["files"] == ["plugin/skills/research/SKILL.md"]          # 엔진이 쓰기 전: 스킬 글 하나뿐
    assert (c.root / jid / "job.json").is_file() and not (c.root / jid / "work" / "job.json").exists()


def test_default_engine_tools_are_limited_to_work_folder():
    """기본 엔진 명령: 파일 툴은 ./ 안으로만, 명령은 경로를 강제하는 fogmap.jobcmd와 date만. 넓은 허용 없음."""
    cmd = mcp_jobs.DEFAULT_ENGINE_CMD
    assert "acceptEdits" not in cmd and "bypassPermissions" not in cmd and "--dangerously-skip-permissions" not in cmd
    tools = cmd[cmd.index("--allowedTools") + 1].split(",")
    for t in ("Read", "Write", "Edit"):
        assert f"{t}(./**)" in tools and t not in tools
    assert {t for t in tools if t.startswith("Bash(")} == {"Bash(python -m fogmap.jobcmd:*)", "Bash(date:*)"}
    assert "python -m fogmap.jobcmd check" in mcp_jobs.PROMPT


def test_engine_env_drops_server_token(tmp_path, monkeypatch):
    monkeypatch.setenv("FOGMAP_MCP_TOKEN", "t0ken")
    d = tmp_path / "fm-x"
    env = mcp_jobs.engine_env(str(d), {"record": "r", "found": "f"}, "run")
    assert "FOGMAP_MCP_TOKEN" not in env and env["FOGMAP_JOB_DIR"] == str(d / "work")


def test_runner_spawn_failure_is_failed_and_next_start_works(server, monkeypatch):
    """실행기를 못 띄우면 그 작업은 실패로 끝나고 동시 실행 자리가 풀려 다음 요청이 시작됨(PR #210 검토 2/2 지적 3)."""
    c = server(max_running=1)
    real = mcp_jobs.subprocess.Popen

    def broken(*a, **kw):
        raise OSError("실행 파일 없음")
    monkeypatch.setattr(mcp_jobs.subprocess, "Popen", broken)
    text, err = c.call("fogmap_start_research", purpose="실행기 못 띄움")
    assert err and "실행기를 띄우지 못함" in text
    (failed,) = [p for p in c.root.iterdir() if p.name.startswith("fm-")]
    assert mcp_jobs.state(str(failed))[0] == "failed" and mcp_jobs.running_count(str(c.root)) == 0
    monkeypatch.setattr(mcp_jobs.subprocess, "Popen", real)
    text, err = c.call("fogmap_start_research", purpose="다음 요청")
    assert not err
    assert c.wait_done(job_id_of(text)) == "done"


def test_engine_over_time_limit_is_killed_with_children(server, monkeypatch):
    """엔진이 제한 시간을 넘으면 엔진과 아래 프로세스를 끄고 실패로 남김, 자리가 풀려 다음 요청이 시작됨(PR #210 검토 2/2 지적 4)."""
    c = server(FOGMAP_ENGINE_TIMEOUT="2", FAKE_SLEEP="60", FAKE_CHILD="1")
    jid = job_id_of(c.call("fogmap_start_research", purpose="끝나지 않는 조사")[0])
    t0 = time.time()
    assert c.wait_done(jid, timeout=30) == "failed"
    assert time.time() - t0 < 30
    text, err = c.call("fogmap_research_status", job_id=jid)
    assert not err and "제한 시간" in text
    child = int((c.root / jid / "work" / "child.pid").read_text())
    end = time.time() + 10
    while mcp_jobs._alive(child) and time.time() < end:
        time.sleep(0.1)
    assert not mcp_jobs._alive(child)
    monkeypatch.delenv("FAKE_SLEEP")        # 다음 요청은 바로 끝나게
    text, err = c.call("fogmap_start_research", purpose="다음 요청")
    assert not err and c.wait_done(job_id_of(text)) == "done"


@pytest.mark.parametrize("raw, want", [(None, mcp_jobs.ENGINE_TIMEOUT), ("90", 90.0), ("0", mcp_jobs.ENGINE_TIMEOUT),
                                       ("x", mcp_jobs.ENGINE_TIMEOUT)])
def test_engine_timeout_setting(monkeypatch, raw, want):
    if raw is None:
        monkeypatch.delenv("FOGMAP_ENGINE_TIMEOUT", raising=False)
    else:
        monkeypatch.setenv("FOGMAP_ENGINE_TIMEOUT", raw)
    assert mcp_jobs.engine_timeout() == want
