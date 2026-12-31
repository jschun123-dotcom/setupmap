"""사람이 하듯 처음부터 끝까지 한 번 (I-57). 덩어리마다의 시험이 보지 못하는, 이어지는 자리를 본다.

로그인 → 구상 → 되묻기 → 범위안 승인 → 조사 → 서가 → 선택 확정 → 셋업 → 검사 → 체험 → 내려받기 → 볼 곳 추가 → 새 셋업.
작업 프로그램은 운영과 같은 루프 다섯을 스레드로 함께 돌린다. 인터넷·언어 모델·쿠버네티스만 가짜다.
"""
import io
import threading
import time
import zipfile

import httpx
import pytest
import yaml

from contract.test_setups import Outside
from fogmap_web import admin_user
from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import k8s
from fogmap_web.modules.m10_setups import scans
from fogmap_web.modules.m11_scan import service as scan
from fogmap_web.worker import __main__ as worker
from fogmap_web.worker import claim, extra_loop, research_loop, trial_runner
from integration.test_trials import LIMITS, N, Room

PYPI = """<html><head><title>PyPI</title></head><body>
<a href="/project/pot-water/">화분 물 주기 계산</a><a href="/project/leaf-color/">화분 잎 색 읽기</a></body></html>"""
IDEA = {"want": "화분에 물 줄 날 알리기", "research_mode": "all"}  # 모든 자리를 지나게


@pytest.fixture
def world(db, web, monkeypatch):
    """바깥 세상과, 시험 내내 도는 작업 프로그램."""
    web.pages["https://pypi.org/"] = httpx.Response(200, html=PYPI)
    room = Room()
    monkeypatch.setattr(scan, "transport", httpx.MockTransport(Outside()))
    monkeypatch.setattr(k8s, "transport", httpx.MockTransport(room))
    monkeypatch.setenv("FOGMAP_K8S_NAMESPACE", "room-1")
    for name in ("_later", "_checked"):
        monkeypatch.setattr(scans, name, {})
    monkeypatch.setattr(trial_runner, "_missing", {})
    for loop in worker.LOOPS:
        monkeypatch.setattr(loop, "IDLE_SECONDS", 0.05)
    stop = threading.Event()
    running = threading.Thread(target=worker.run, args=(stop,), daemon=True)
    running.start()
    yield room
    stop.set()
    running.join(30)
    assert not running.is_alive()


def until(look, seconds=60):
    """작업 프로그램이 해 줄 때까지 화면처럼 다시 물어본다."""
    end = time.monotonic() + seconds
    while not (got := look()):
        assert time.monotonic() < end, "작업 프로그램이 마치지 않음"
        time.sleep(0.05)
    return got


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json() if response.content and "json" in response.headers["content-type"] else response


@pytest.fixture
def sign_in(call):
    def go(login_id, password):
        client = call(None)
        ok(client.post("/auth/login", {"login_id": login_id, "password": password}), 204)
        return client
    return go


@pytest.fixture
def boss(db, sign_in, capsys):
    """명령으로 만든 첫 운영자. 설정 화면에서 요청 간격과 체험 제한값을 넣는다."""
    assert admin_user.main(["create", "--login", "ops1", "--role", "operator"]) == 0
    client = sign_in("ops1", capsys.readouterr().out.split()[-1])
    ok(client.put("/admin/settings", {**LIMITS, "crawl.min_interval_ms": "1000"}))
    return client


@pytest.fixture
def me(boss, sign_in):
    made = ok(boss.post("/admin/users", {"login_id": "hana", "display_name": "한나래", "user_role": "user"}), 201)
    return sign_in("hana", made["temp_password"])


def status(me, n):
    return ok(me.get(f"/cases/{n}"))["status"]


def ask(me, idea=IDEA):
    """구상을 적고 되묻기에 모두 답해 범위안까지. 첫 물음에는 직접 답하고 나머지는 추천대로."""
    case = ok(me.post("/cases", idea), 201)
    n, left = case["case_id"], case["clarify"]
    assert 0 < len(left) <= 5 and all(q["suggested_answer"] for q in left)
    for i, q in enumerate(left):
        got = ok(me.post(f"/cases/{n}/clarify/{q['question_id']}", {"answer": "물 주는 날을 자꾸 잊음"} if i == 0 else {"accept_suggested": True}))
        assert (got["scope"] is None) == bool(got["clarify"])
    return n


def research(me, n):
    """자리 셋(논문·꾸러미·저장소)만 남겨 승인하고 서가가 될 때까지 기다린다."""
    items = ok(me.get(f"/cases/{n}/scope"))["items"]
    keep = {next(i["item_no"] for i in items if i["site_name"] == s) for s in ("OpenAlex", "PyPI", "GitHub")}
    ok(me.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i["item_no"] in keep} for i in items]}))
    assert ok(me.post(f"/cases/{n}/scope/approve"))["status"] == "researching"
    until(lambda: status(me, n) == "shelf")


def files(response):
    with zipfile.ZipFile(io.BytesIO(response.content)) as z:
        return {name: z.read(name).decode() for name in z.namelist()}


def test_whole_path(world, me):
    n = ask(me)
    assert me.post(f"/cases/{n}/selection/confirm").status_code == 409  # 아직 서가가 없음
    research(me, n)

    shelf = ok(me.get(f"/cases/{n}/shelf"))
    assert {"화분 물 주기 계산", "plant-calendar", "Watering Plants On Time"} <= {i["name"] for i in shelf["items"]}
    proof = ok(me.get(f"/cases/{n}/proof"))
    assert proof and ok(me.get(f"/cases/{n}/flow")) and ok(me.get(f"/cases/{n}/concepts")) and ok(me.get(f"/cases/{n}/method-template"))
    picked = [i for i in shelf["items"] if i["selected"] and i["has_evidence"]]
    assert picked and all(ok(me.get(f"/candidates/{i['candidate_id']}/trace"))["page_url"] for i in picked)

    ids = [i["candidate_id"] for i in picked]
    assert ok(me.put(f"/cases/{n}/selection", {"candidate_ids": ids}))["gate_g2"] is None
    assert ok(me.post(f"/cases/{n}/selection/confirm"))["status"] == "selected"

    ok(me.put("/env-card", {"language": "Python 3.12", "framework": None, "dependencies": None}))
    setup = ok(me.post(f"/cases/{n}/setups", {}), 201)
    s = setup["setup_id"]
    assert {p["candidate_id"] for p in setup["parts"]} == set(ids) and status(me, n) == "setup"
    done = until(lambda: (v := ok(me.get(f"/setups/{s}"))) and v["gate_g5"] is None and v)
    assert {p["scan"]["state"] for p in done["parts"] if p["included"]} == {"passed"}

    trial = ok(me.post(f"/setups/{s}/trials"), 202)["trial_id"]
    until(lambda: world.jobs)
    world.jobs = dict.fromkeys(world.jobs, "done")
    ended = until(lambda: (t := ok(me.get(f"/trials/{trial}"))) and t["status"] == "stopped" and t)
    assert ended["result"].startswith("통과") and ended["residual_count"] == 0

    first = files(ok(me.post(f"/setups/{s}/download")))
    assert yaml.safe_load(first["docker-compose.yml"])["services"]["python"]["build"] == "."  # 범용 → 프로젝트 층으로 지음(결정 066)
    project = yaml.safe_load(first["project.json"])
    # 다시 열 것을 번호로 흩어 뽑으므로 둘 가운데 어느 것인지는 정하지 않는다
    assert {"leaf-color==1.2.3", "pot-water==1.2.3"} & {f"{p['name']}=={p['version']}" for p in project["locked"]}
    assert IDEA["want"] not in str(first)
    assert ok(me.get(f"/setups/{s}"))["status"] == "fixed" and files(me.post(f"/setups/{s}/download")) == first

    # 볼 곳을 더하면 서가가 새 판이 되고, 앞의 선택이 담긴 채 다시 확정해 새 셋업을 만든다
    ok(me.post(f"/cases/{n}/extra-scope", {"targets": ["https://github.com/demo"]}), 201)
    ok(me.post(f"/cases/{n}/extra-scope/approve"))
    until(lambda: status(me, n) == "shelf")
    again = ok(me.get(f"/cases/{n}/shelf"))
    assert again["bundle_version"] == 2 and again["stale_selection"] and again["selection"]["candidate_ids"] == sorted(ids)
    ok(me.post(f"/cases/{n}/selection/confirm"))
    second = ok(me.post(f"/cases/{n}/setups", {}), 201)
    assert second["version_no"] == 2 and second["base_setup_id"] == s and status(me, n) == "setup"
    until(lambda: ok(me.get(f"/setups/{second['setup_id']}"))["gate_g5"] is None)
    assert files(ok(me.post(f"/setups/{second['setup_id']}/download")))
    [mine] = ok(me.get("/cases"))
    assert mine["rail"]["setup"]["state"] == "판 고정" and mine["blocked_gates"] in ([], ["G3"])


def test_risky_idea_waits_for_the_operator(world, me, boss, web):
    """되돌릴 수 없는 일: 승인 전에는 범위 확정도 수집도 없고, 승인하면 끝까지, 거절하면 중단."""
    yes, no = (ask(me, {**IDEA, "want": f"화분 {x} 자료 지우기"}) for x in ("옛", "새"))
    waiting = {a["target_id"]: a["approval_id"] for a in ok(boss.get("/ops/approvals"))}
    assert set(waiting) == {yes, no}
    assert me.post(f"/cases/{yes}/scope/approve").json()["gate_id"] == "G4"
    time.sleep(0.3)
    assert web.asked == []
    ok(boss.post(f"/ops/approvals/{waiting[yes]}", {"decision": "approved"}))
    ok(boss.post(f"/ops/approvals/{waiting[no]}", {"decision": "rejected"}))
    research(me, yes)
    assert status(me, no) == "aborted" and me.post(f"/cases/{no}/scope/approve").status_code == 409


@pytest.fixture
def gaon(demo, web, call):
    """시연 자료의 사람. 요청 간격만 정해 둔다."""
    with demo.tx() as t:
        t.run("UPDATE service_setting SET setting_value = '1000' WHERE setting_key = 'crawl.min_interval_ms'")
    return call(Principal("session", N + 1))


def finish_research():
    while research_loop.run_once() or extra_loop.run_once():
        pass
    assert claim._later == {}  # 실패해서 미뤄 둔 건이 없다


def test_demo_examples_stay_in_progress(gaon, demo, web):
    """시연 자료에 처음부터 있던 '조사 중' 건은 화면 예시라 실제로 조사하지 않는다."""
    busy = {c["case_id"]: c["status"] for c in ok(gaon.get("/cases")) if c["status"] in ("researching", "extra_researching")}
    assert set(busy.values()) == {"researching", "extra_researching"}
    with demo.read() as t:
        scopes = {r["scope_id"] for r in t.all("SELECT g.scope_id FROM v_gate_g1_live g JOIN research_case c ON c.case_id = g.case_id "
                                               "WHERE c.status IN ('researching','extra_researching') AND g.is_open = TRUE")}
    assert scopes == set(claim.DEMO_RUNNING)  # 시연 자료를 고치면 이 목록도 고친다
    assert not research_loop.run_once() and not extra_loop.run_once() and web.asked == []
    assert {n: status(gaon, n) for n in busy} == busy


def test_confirming_a_demo_draft_starts_the_research(gaon, demo):
    """시연 자료의 확인 대기 범위안을 사람이 확정하면 새 조사 건처럼 돈다."""
    ok(gaon.post(f"/cases/{N + 1}/scope/approve"))
    ok(gaon.post(f"/cases/{N + 7}/extra-scope/approve"))
    finish_research()
    assert (status(gaon, N + 1), status(gaon, N + 7)) == ("shelf", "shelf")


def test_adding_to_a_demo_case_goes_on(gaon, demo):
    """사람이 더한 것은 이어진다(시연 번호가 새 번호보다 커서 멈추던 문제)."""
    done = N + 3
    ok(gaon.post(f"/cases/{done}/extra-scope", {"targets": ["https://github.com/demo"]}), 201)
    ok(gaon.post(f"/cases/{done}/extra-scope/approve"))
    finish_research()
    shelf = ok(gaon.get(f"/cases/{done}/shelf"))
    assert status(gaon, done) == "shelf" and any(i["is_extra"] for i in shelf["items"])

    old = next(i["candidate_id"] for i in shelf["items"] if i["has_evidence"] and not i["is_extra"])
    ok(gaon.post(f"/candidates/{old}/fetch-more"), 202)
    finish_research()
    with demo.read() as t:
        [last, before] = t.all("SELECT event_kind, reason FROM research_event WHERE candidate_id = %s AND event_kind IN "
                               "('reopen','open','blocked_robots','blocked_rate') ORDER BY occurred_at DESC, event_id DESC LIMIT 2", old)
    assert before["reason"] == "더 가져오기 요청" and last["event_kind"] != "reopen"


@pytest.mark.parametrize("number", [3, 4, 5])
def test_demo_shelves_take_an_extra_place(gaon, demo, number):
    n = N + number
    ok(gaon.post(f"/cases/{n}/extra-scope", {"targets": ["https://github.com/demo"]}), 201)
    ok(gaon.post(f"/cases/{n}/extra-scope/approve"))
    finish_research()
    assert status(gaon, n) == "shelf"
