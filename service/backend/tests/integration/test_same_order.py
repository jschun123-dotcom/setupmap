"""웹과 쓰던 AI 의 도구가 같은 후보를 같은 순서로 받는지 (결정 090, #420).

앞의 시험은 목적, 이름, 종류로만 점수를 내는 가짜로 보낸 것이 같은지 보고, 뒤의 시험은 사용 기록이 든 진짜 판정 서버(real_judge.py)로 점수와 순서를 견준다.
"""
import os
import queue
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
import zlib
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import judge_client
from fogmap_web.modules.m15_release import service
from fogmap_web.worker import research_loop

sys.path.append(str(Path(__file__).resolve().parents[4]))
from fogmap.record import SLOT_NO, SLOTS  # noqa: E402
from fogmap.toolbox import KIND_OF, Toolbox  # noqa: E402

WANT = {"situation": "구름 사진이 많음", "want": "구름을 지우고 싶음", "outcome": "맑은 지도"}
PURPOSE = "\n".join(WANT.values())
SITE = "https://a.example.org/x"
CANDS = [(f"{slot} 후보{n}", slot) for n in range(4) for slot in SLOTS if slot != "service"]  # 비슷한 서비스는 웹이 하는 일로 한 번 더 세움


@pytest.fixture
def asked(monkeypatch):
    seen = []

    def rank(purpose, cands, kind="rank"):
        seen.append((purpose, cands))
        score = [zlib.crc32(f"{purpose}|{c['name']}|{c.get('kind')}".encode()) / 2**32 for c in cands]
        return [{"index": i, "confidence": score[i]} for i in sorted(range(len(cands)), key=lambda i: (-score[i], i))]
    monkeypatch.setattr(judge_client, "rank", rank)
    return seen


def by_tool(folder, agent, cands=CANDS):
    """도구의 길: 기록에 후보를 넣고 순서를 물음 → 이름의 차례"""
    def web(method, url, body=None, token=None):
        r = agent.post(url.removeprefix("https://s.test/api/v1"), body)
        return r.status_code, r.json()
    b = Toolbox(env={"CLAUDE_PROJECT_DIR": str(folder), "FOGMAP_AGENT_TOKEN": "t", "FOGMAP_SERVER": "https://s.test"}, web=web, by="ai:시험")
    b.start(PURPOSE, "r")
    b.add([{"step": "scope", "result": "written", "source": "대화", "note": "전체 판단: 구름 지도", "plan": {
        "purpose": PURPOSE, "sources": ["목록", "검색"], "verify_lists": ["다른 목록"], "stop_rule": "다 보면", "unexplored": [], "useful_rule": "바로 씀"}},
        {"step": "human", "result": "scope-ok", "by": "human:사용자", "source": "대화", "quote": "네"}])
    b.add([{"step": "collect", "name": n, "from": [("목록", "검색")[i % 2]], "query": "구름", "source": SITE, "from_memory": False, "slot": s}
           for i, (n, s) in enumerate(cands)])
    b.add([{"step": "filter", "result": "pass", "item": i} for i in range(1, len(cands) + 1)])
    b.add([{"step": "crosscheck", "result": "missing", "list": "다른 목록", "entry": "x", "entry_id": "x", "source": SITE}])
    # 기록은 목적을 한 줄로 적어 두므로(steps._one_line), 웹과 같은 세 줄은 부를 때 넣는다
    said = b.order(purpose=PURPOSE, approved=re.search(r"approved 에 (\w{8})", b.order(purpose=PURPOSE))[1], answer="네")
    assert "판정 모델이 정한" in said
    return [cands[int(i) - 1][0] for i in re.findall(r"(\d+)번 ", said)]


def by_web(slot, cands=CANDS):
    left = [{"candidate_id": i, "cand_name": n, "page_url": f"https://b.example.org/{i}", "title_line": ""} for i, (n, s) in enumerate(cands) if s == slot]
    return [c["cand_name"] for c in research_loop._order({"slot_id": SLOT_NO[slot], "left": left, "asked": Counter()}, WANT)]


def test_both_doors_name_the_kinds_alike():
    assert {SLOT_NO[k]: v for k, v in KIND_OF.items()} == research_loop.KIND_OF


def test_the_tool_and_the_web_send_the_same_and_get_one_order(asked, call, tmp_path):
    got = by_tool(tmp_path, call(Principal("agent", 1, token_id=1)))
    slot_of, (purpose, sent) = dict(CANDS), asked.pop()
    assert len(got) == len(CANDS)
    for slot in dict.fromkeys(slot_of.values()):
        assert [n for n in got if slot_of[n] == slot] == by_web(slot)
        assert asked.pop() == (purpose, [c for c in sent if slot_of[c["name"]] == slot])


# --- 진짜 판정 서버로 -------------------------------------------------------

SERVICE, TOKEN = Path(__file__).resolve().parents[3], "test-only-token"
REAL = {  # 자리마다 후보. 이름은 real_judge.py 의 지어낸 기록에 있는 것과 없는 것을 섞음
    "tool": ["세포 도구1", "처음 보는 도구9", "바다 도구3", "그림 도구2", "구름 도구0"], "method": ["나무 방법2", "겹치기 방법3", "처음 보는 방법9", "가리기 방법1"],
    "principle": ["모래 원리", "가리기 원리"], "practice": ["바다 절차", "맑은 절차"], "data": ["숲 사진 묶음", "구름 사진 묶음", "맑은 지도 묶음"],
    "model": ["바람 신경망", "구름 신경망"], "skill": ["눈 스킬", "지도 스킬"], "infra": ["강 서버", "사진 서버"], "metric": ["바다 점수", "맑은 점수"],
    "license": ["모래 허가", "사진 허가"], "concept": ["숲 개념", "구름 개념"]}
REAL_CANDS = [(names[i], slot) for i in range(5) for slot, names in REAL.items() if i < len(names)]


START_LIMIT = 120  # 띄우기부터 준비까지(초). 의존성을 처음 받는 때까지 넉넉히


@contextmanager
def running(command, mark, limit=START_LIMIT):
    """첫 줄에 포트를 찍는 서버를 띄워 주소를 준다. limit 초 안에 준비되지 않으면 실패. 어떻게 끝나든 띄운 것은 자식까지 정리한다.
    mark 는 명령 끝에 붙는 표시로, 이것으로 띄운 것과 그 자식을 찾는다(명령이 자식에게 넘겨야 함)"""
    env = {**os.environ, "FOGMAP_JUDGE_TOKEN": TOKEN, "JUDGE_VERSION": "0.0.1", "JUDGE_FAULT": ""}
    end = time.monotonic() + limit
    # 표준 입력은 쓰지 않고 이어만 둔다: 시험이 강제로 꺼지면 닫혀서 real_judge.py 가 스스로 끝남
    p = subprocess.Popen([*command, mark], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env, cwd=SERVICE, start_new_session=True)
    try:
        said = queue.Queue()
        threading.Thread(target=lambda: said.put(p.stdout.readline()), daemon=True).start()  # 읽기에는 시간 제한을 걸 수 없어 따로 읽음
        try:
            port = said.get(timeout=limit).strip()
        except queue.Empty:
            pytest.fail(f"판정 서버가 {limit}초 안에 포트를 알리지 않음")
        assert port, "판정 서버가 뜨지 못함"
        url = f"http://127.0.0.1:{port}"
        while True:
            try:
                if (r := httpx.get(f"{url}/health", timeout=5)).status_code == 200:
                    break
                assert r.json()["status"] != "failed", "판정 서버가 준비에 실패함"
            except httpx.TransportError:
                pass
            assert p.poll() is None and time.monotonic() < end, "판정 서버가 준비되지 않음"
            time.sleep(0.05)
        yield url
    finally:
        stop(p, mark)


def stop(p, mark):
    """uv 와 그것이 띄운 파이썬을 함께 끝낸다. 듣지 않으면 강제로"""
    for how in ("SIGTERM", "SIGKILL"):
        try:
            if hasattr(os, "killpg"):
                os.killpg(p.pid, getattr(signal, how))
            else:  # 윈도우는 uv 만 끄면 그 아래 파이썬 둘이 남음. 부모가 먼저 끝난 자식은 taskkill /T 도 못 찾아 표시로 찾음
                p.kill()
                kill(left(mark))
        except (ProcessLookupError, PermissionError):  # 맥은 이미 끝난 묶음에 PermissionError 를 냄
            pass
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:
            continue
        if how == "SIGTERM" and hasattr(os, "killpg") and alive(p.pid):
            continue
        break
    p.stdin.close()
    p.stdout.close()


def alive(group):
    try:
        os.killpg(group, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def left(mark):
    """명령에 이 표시가 든 프로세스의 번호들. 표시는 돌릴 때마다 달라 다른 작업 폴더나 앞서 돌린 것은 세지 않음"""
    if os.name == "nt":
        ask = "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId) $($_.CommandLine -replace '\\s+', ' ')\" }"
        said = subprocess.run(["powershell", "-NoProfile", "-Command", ask], capture_output=True, text=True, errors="replace", check=True).stdout
    elif Path("/proc/self/cmdline").exists():  # CI 의 작은 이미지에는 ps 가 없음
        said = ""
        for at in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                said += f"{at.parent.name} {' '.join(at.read_bytes().decode(errors='replace').split())}\n"
            except OSError:  # 그 사이 끝난 것
                pass
    else:
        said = subprocess.run(["ps", "-axww", "-o", "pid=,command="], capture_output=True, text=True, errors="replace", check=True).stdout
    return [int(line.split()[0]) for line in said.splitlines() if mark in line]


def kill(pids):
    for pid in pids:
        try:
            os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))  # 윈도우의 SIGTERM 은 강제로 끄기
        except OSError:  # 그 사이 끝난 것
            pass


def leftovers(mark, wait=10):
    """끝나는 데 걸리는 잠깐을 기다린 뒤에도 남은 것. 남은 것은 번호로 끄고 알려 준다"""
    end = time.monotonic() + wait
    while (found := left(mark)) and time.monotonic() < end:
        time.sleep(0.2)
    kill(found)
    return found


def real_judge(learner):
    return ["uv", "run", "--quiet", "--isolated", "--no-project", "--python", "3.12", "--with-requirements", str(SERVICE / "judge" / "requirements-serve.txt"),
            "python", str(Path(__file__).with_name("real_judge.py")), learner]


@pytest.fixture(scope="session")
def judge_mark():
    """이 시험 묶음이 띄운 판정 서버의 표시. 묶음이 끝날 때 남은 것이 있으면 실패"""
    mark = f"fogmap-test-{uuid.uuid4().hex}"
    yield mark
    assert not (found := leftovers(mark)), f"시험이 띄운 판정 서버가 남아 있었음(번호 {found}, 지금 끔)"


@pytest.fixture(scope="module", params=["logreg", "lgbm"])
def judge_url(request, judge_mark):
    """판정 모델의 서빙 의존성으로 따로 띄운 진짜 서버. 분류기 둘: 단순한 것과 지금 배포한 종류(나무)"""
    with running(real_judge(request.param), judge_mark) as url:
        yield url


@pytest.fixture
def answered(judge_url, db, monkeypatch):
    """진짜 연결부로 진짜 서버를 부르고, 부른 것과 받은 점수를 모음: [(목적, 후보들, {이름: 점수})]"""
    monkeypatch.setattr(judge_client, "_client", lambda timeout: httpx.Client(base_url=judge_url, timeout=timeout, headers={"Authorization": f"Bearer {TOKEN}"}))
    monkeypatch.setenv("FOGMAP_DB_SQLITE", "configured")
    with db.tx() as t:
        t.insert("engine_version", engine_version_id=5, kind="judge_model", version_label="judge@1", status="promoted", irreversible=False, created_at=db.now())
        service.set_champion(t, "judge_model", 5)
    seen, real = [], judge_client.rank

    def rank(purpose, cands, kind="rank"):
        order = real(purpose, cands, kind)
        seen.append((purpose, cands, {cands[o["index"]]["name"]: o["confidence"] for o in order}))
        return order
    monkeypatch.setattr(judge_client, "rank", rank)
    return seen


def test_the_real_judge_gives_both_doors_the_same_scores_and_order(answered, call, tmp_path):
    """사용 기록을 찾아 점수를 내는 진짜 코드로도 자리마다 점수와 순서가 같음"""
    got = by_tool(tmp_path, call(Principal("agent", 1, token_id=1)), REAL_CANDS)
    slot_of, (purpose, sent, scores) = dict(REAL_CANDS), answered.pop()
    assert purpose == PURPOSE and len(got) == len(sent) == len(REAL_CANDS) and not answered
    for slot, names in REAL.items():
        web = by_web(slot, REAL_CANDS)
        asked_purpose, _, web_scores = answered.pop()  # 비어 있으면 판정 모델 없이 세운 것
        mine = {n: scores[n] for n in names}
        assert (asked_purpose, web_scores) == (purpose, mine)
        assert len(set(mine.values())) == len(names)  # 같은 점수가 있으면 넣은 차례로 서서 견줄 수 없음
        assert web == [n for n in got if slot_of[n] == slot] == sorted(names, key=lambda n: -mine[n])


def test_the_real_judge_finds_the_record_by_kind(answered):
    """위의 자료가 정말 사용 기록을 거치는지: 종류를 안 보내거나 틀리게 보내면 점수와 순서가 달라짐"""
    names = REAL["tool"]
    for kind in ("package", None, "method"):
        judge_client.rank(PURPOSE, [{"name": n, **({"kind": kind} if kind else {})} for n in names])
    right, none, wrong = (s for *_, s in answered)
    assert next(iter(right)) == "구름 도구0" and right["구름 도구0"] > wrong["구름 도구0"] > none["구름 도구0"]
    assert list(right) != list(none) and right["처음 보는 도구9"] == none["처음 보는 도구9"]  # 기록에 없는 이름은 종류와 상관없음


@pytest.mark.parametrize("code, why", [
    ("time.sleep(60)", "포트를 알리지 않음"),              # 아무 말도 하지 않음
    ("print(9, end='', flush=True); time.sleep(60)", "포트를 알리지 않음"),  # 줄을 끝내지 않음
    ("print(PORT, flush=True); time.sleep(60)", "준비되지 않음"),    # 포트는 알렸지만 답하지 않음
    ("sys.exit(1)", "뜨지 못함")])
def test_a_server_that_never_gets_ready_fails_in_time_and_leaves_nothing(code, why):
    """끝없이 기다리지 않는다. 띄운 것과 그 자식이 하나도 남지 않는다"""
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    mark = f"fogmap-test-{uuid.uuid4().hex}"
    script = ("import signal, subprocess, sys, time; signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"  # 멈추라는 말도 듣지 않는 자식
              "subprocess.Popen([sys.executable, '-c', 'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)', sys.argv[1]], stdout=subprocess.DEVNULL)\n"
              f"PORT = {port}\n{code}")
    began = time.monotonic()
    with pytest.raises((AssertionError, pytest.fail.Exception), match=why), running([sys.executable, "-c", script], mark, limit=2):
        pass
    assert time.monotonic() - began < 2 + 6 + 5  # 제한 + 정리(말로 3초, 강제로 3초) + 여유
    assert not leftovers(mark)


def test_the_judge_leaves_when_the_test_run_is_cut_off():
    """시험이 정리도 못 하고 꺼져도(강제 종료, 메모리 부족) 진짜 서버가 남지 않는다"""
    mark = f"fogmap-test-{uuid.uuid4().hex}"
    script = ("import os, sys; sys.path.insert(0, sys.argv[1]); import test_same_order as t\n"
              "with t.running(t.real_judge('logreg'), os.environ['MARK']): print(len(t.left(os.environ['MARK'])), flush=True); os._exit(9)")
    cut = subprocess.run([sys.executable, "-c", script, str(Path(__file__).parent)], env={**os.environ, "MARK": mark}, stdout=subprocess.PIPE, text=True, timeout=START_LIMIT + 30)
    assert cut.returncode == 9 and int(cut.stdout) > 0  # 꺼지기 직전에는 떠 있었음
    assert not leftovers(mark)
