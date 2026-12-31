"""웹의 [다시 학습]과 [배포]를 끝까지 (이슈 #582 단계 2와 3, 결정 148, 151).

누름 → worker → (가짜 GitLab 이 받은 변수) → 진짜 scripts/judge_ci.py → 진짜 기록 API → 화면. 가짜는 GitLab, 도커, 쿠버네티스, MLflow, 자료 폴더뿐이다.
"""
import base64
import hashlib
import json
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest
from test_judge_ci_to_server import Chain, ServerApi, body, chain, ci, fake, w  # noqa: F401  (chain, w 는 fixture)

from fogmap_web import settings
from fogmap_web.auth.policy import Principal
from fogmap_web.modules.m15_release import service as release
from fogmap_web.modules.m18_training import retrain, rules
from fogmap_web.worker import retrain_loop

KEY = "call-me-" + "k" * 24
RUNS = "/ops/training/runs"
sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731


def lines(*rows):
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def upload(n, name, **more):
    return {"목적 글": f"상황 {n}\n하고 싶은 것 {n}\n결과 {n}", "쓴 것": name, "종류": "도구", "공개된 날": "2022-03", "출처": f"https://github.com/web{n}/app", "써도 되는 자료": "예", **more}


@pytest.fixture
def gitlab(monkeypatch):
    """부름을 받아 적는 가짜 GitLab. answer 로 답을 바꾼다."""
    class Fake(BaseHTTPRequestHandler):
        asked, answer, meanwhile = [], None, None  # meanwhile: 답을 돌려주기 전에 일어나는 일

        def do_POST(self):
            got = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
            Fake.asked.append((self.path, {k: v[0] for k, v in got.items()}))
            if Fake.meanwhile:
                Fake.meanwhile()
            status, told = Fake.answer or (201, {"id": 700 + len(Fake.asked), "web_url": f"{Fake.url}/x/-/pipelines/1"})
            self.send_response(status)
            if status == 302:
                self.send_header("Location", f"{Fake.url}/elsewhere")
            self.end_headers()
            self.wfile.write(json.dumps(told).encode())

        def log_message(self, *_):
            pass
    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Fake.url = f"http://127.0.0.1:{server.server_port}"
    for name, value in (("URL", Fake.url), ("PROJECT", "321"), ("TRIGGER_TOKEN", KEY)):
        monkeypatch.setenv(f"FOGMAP_GITLAB_{name}", value)
    yield Fake
    server.shutdown()
    server.server_close()


class Web:
    """운영자의 화면과 worker"""

    def __init__(self, ops, db):
        self.ops, self.db, self.begun = ops, db, None

    def save(self, *rows):
        assert self.ops.post("/ops/training/uploads", {"file_name": "a.jsonl", "text": lines(*rows)}).status_code == 200
        got = self.try_save()
        assert got.status_code == 201, got.text
        self.begun = got.json()["version_no"] if got.json()["training"]["started"] else None
        return got.json()

    def try_save(self):
        return self.ops.post("/ops/training/versions", {"draft_id": self.ops.get("/ops/training").json()["draft"]["draft_id"]})

    def ask(self, version_no=1):
        """[다시 학습]. 저장이 벌써 불렀으면(결정 156) 그것이 이 누름이다"""
        if self.begun == version_no:
            self.begun = None
            return SimpleNamespace(status_code=202)
        return self.ops.post(f"/ops/training/versions/{version_no}/retrain")

    def deploy(self, run_no=1):
        return self.ops.post(f"/ops/training/runs/{run_no}/deploy")

    def runs(self):
        return self.ops.get(RUNS).json()

    def last_version(self):
        return db_scalar(self.db, "SELECT engine_version_id FROM training_run ORDER BY run_no DESC LIMIT 1")

    @property
    def last(self):
        return self.runs()["runs"][0]


@pytest.fixture
def web(db, people, call, gitlab):
    made = Web(call(people.operator), db)
    retrain_loop.run_once()  # worker 가 떠서 열쇠가 있음을 적는다
    return made


ROWS = [upload(n, name) for n in range(4) for name in (f"tool{n}", f"tool{n + 1}")]


# ---------- 끝까지 ----------

@pytest.fixture
def factory(chain, web, gitlab, monkeypatch, tmp_path):  # noqa: F811
    """바탕 자료의 폴더가 있는 러너. ran(): GitLab 이 받은 부름대로 CI 작업을 돌린다"""
    assert chain.release("0.1.10", "baseline")[0] == 0
    pack = lambda r: {"repo": f"base/r{r}", "purpose": f"바탕 {r}", "candidate": f"old{r}", "label": 1, "label4": "used", "kind": "package", "paper": f"p{r}", "group": f"g{r}", "fold": 0, "month": "2020-01", "about": "", "sure": 1}  # noqa: E731
    files = {"pairs.jsonl": lines(*map(pack, range(3))).encode(), "devset.jsonl": b"{}\n", "exclude_ids.json": b"{}"}
    shas = {n: sha(b) for n, b in files.items()}
    man = {"data_hash": ci.prepare_exclude.data_hash(shas), "files": {n: {"sha256": s, "count": 3} for n, s in shas.items()}}
    base = man["data_hash"][:8]
    store = tmp_path / "store" / base
    store.mkdir(parents=True)
    for name, data in {**files, "MANIFEST.json": json.dumps(man).encode()}.items():
        (store / name).write_bytes(data)
    k = rules.keys()
    monkeypatch.setattr(k, "base", base)
    (ci.JUDGE / "DATA_VERSION").write_text(base + "\n")
    (ci.JUDGE / "RELEASE").write_text("R5b\n")  # 지금 저장소의 이름
    committed = json.loads((ci.JUDGE / "MANIFEST.json").read_text(encoding="utf-8"))
    (ci.JUDGE / "MANIFEST.json").write_text(json.dumps({**committed, "pack": man}))
    monkeypatch.setattr(ci, "fetch_data", lambda version, folder: ci.shutil.copytree(store, Path(folder) / version))
    monkeypatch.setattr(ci.prepare_exclude, "load_pack", lambda folder: (json.loads((Path(folder) / "MANIFEST.json").read_text(encoding="utf-8")),))
    monkeypatch.setattr(ci.prepare_exclude, "check", lambda folder, devset: ci.prepare_exclude.Result(0))
    monkeypatch.setenv("CI_PIPELINE_SOURCE", "trigger")
    monkeypatch.setenv("R5_FAULT", "")
    chain.w.kind, chain.w.sick = "redeploy", set()
    chain.w.log.model_version = lambda run: {"run-2": "4"}[run]

    def ran(before_build=lambda: None, report=None, **change):
        """마지막 부름의 변수로 그 파이프라인의 작업들을 돌린다"""
        sent = {k[10:-1]: v for k, v in gitlab.asked[-1][1].items() if k.startswith("variables[")}
        for name in ("JUDGE_DATA", "JUDGE_NEXT", "JUDGE_DEPLOY", "JUDGE_TICKET"):
            monkeypatch.setenv(name, sent.get(name, ""))
        monkeypatch.setenv("CI_PIPELINE_ID", str(700 + len(gitlab.asked)))
        monkeypatch.setenv("KUBECONFIG_MY_NAMESPACE", base64.b64encode(b"fake-kubeconfig").decode())
        for old in ci.out_dir().glob("*.json"):  # 다른 파이프라인의 산출물은 없다
            old.unlink()
        if "JUDGE_DEPLOY" in sent:
            return fake.go("release")
        code = fake.go("validate")
        before_build()
        code = code or fake.go("build")
        if code == 0:
            got = {k: v for k, v in body("x", ci.load("run.json")["base"]["version_id"], "data")["report"].items() if k not in ("seed", "lib_versions")}
            ci.save("eval_report.json", {**got, "model_version": "m-new", "exit_code": 0, **(report or {})})
            if not (report or {}).get("exit_code"):
                code = fake.go("smoke")
        return fake.go("record") or code
    chain.ran = ran
    return chain


def test_from_the_button_to_the_new_judge(factory, web, gitlab, db):
    saved = web.save(*ROWS)
    assert saved["training"] == {"started": True, "why_not": None} and web.runs()["ready"]  # 저장이 학습을 부름(결정 156)
    assert web.last["state"] == "asked" and web.last["version_no"] == 1 and web.last["asked_by"] == saved["saved_by"]
    web.begun = None
    assert retrain_loop.run_once() and web.last["state"] == "called"
    path, form = gitlab.asked[0]
    assert path == "/api/v4/projects/321/trigger/pipeline"
    assert form == {"token": KEY, "ref": "main", "variables[JUDGE_DATA]": saved["data_hash"][:8], "variables[JUDGE_NEXT]": "0.1.11"}

    # 학습하는 동안에는 새 판을 저장할 수 없다(계획 4.2의 4). 올리고 고치는 것은 되고, 끝나면 저장된다
    seen = {}

    def meanwhile():
        seen["hash"] = web.last["data_hash"]
        assert web.last["state"] == "running" and web.last["release_name"] == "R6"
        assert web.ops.post("/ops/training/uploads", {"file_name": "b.jsonl", "text": lines(upload(9, "later"))}).status_code == 200
        assert "학습이 끝난 뒤 저장할 수 있습니다" in web.try_save().json()["message"]
        assert "학습하는 중" in web.ask().json()["message"]
    assert factory.ran(meanwhile) == 0
    run = web.last
    assert (run["state"], run["data_hash"], run["gate"]["score"], run["deploy"]["why_not"]) == ("passed", seen["hash"], 0.91, None)
    assert ci.load("run.json")["data_version"] == run["data_hash"][:8] != saved["base_version"]
    assert run["line"].startswith("| R6 | 자료만: 웹의 D3(더함 8, 바꿈 0, 뺌 0) | c0 | " + run["data_hash"][:8]) and "배포를 기다림" in run["line"]
    table = (Path(__file__).parents[3] / "deploy" / "judge_releases.md").read_text(encoding="utf-8")
    assert run["line"].count("|") == next(x for x in table.splitlines() if x.startswith("| R |")).count("|")  # 판 기록의 칸 수와 같음
    assert KEY not in json.dumps(web.ops.get("/ops/training").json())

    # 저절로 나가지 않는다. 기다리는 시간이 한참 지나도 그대로다
    number = db_scalar(db, "SELECT engine_version_id FROM training_run")
    with db.tx() as t:
        t.run("UPDATE ops_notification SET created_at = %s", db.now() - timedelta(days=2))
    turn = factory.p.ci.get(f"/ops/pipeline/versions/{number}/turn").json()
    assert turn["state"] == "stop" and "[배포]" in turn["why"]
    assert next(v for v in web.ops.get("/ops/versions").json()["versions"] if v["engine_version_id"] == number)["promote_at"] is None
    assert factory.p.step(number, "begin", mode="release").status_code == 409
    old = factory.w.deploy

    # [배포]: 따로 부른 파이프라인에서, 학습의 산출물 없이
    assert web.deploy().status_code == 202 and factory.w.deploy == old
    assert "배포가 끝난 뒤 저장할 수 있습니다" in web.try_save().json()["message"]  # 저장이 부를 학습이 돌 수 없다
    assert retrain_loop.run_once() and gitlab.asked[1][1]["variables[JUDGE_DEPLOY]"] == "0.1.11"
    assert factory.ran() == 0
    assert factory.w.deploy == f"{ci.IMAGE}:0.1.11" and factory.p.champion() == number and factory.record(number)["deployed"]
    assert web.last["deploy"]["state"] == "done" and web.last["engine_status"] == "promoted" and "| 배포 |" in web.last["line"]
    assert "이미" in web.ask().json()["message"] or "배웠습니다" in web.ask().json()["message"]
    assert web.deploy().status_code == 409

    # 그 뒤 저장소에서 코드만 바꾼 판도 웹의 자료 위에서 잰다. 옛 자료로 돌아가지 않는다
    now = factory.p.ci.get("/ops/pipeline/current").json()
    assert (now["web_data"], now["web_release"], now["web_used"]) == (saved["data_hash"][:8], "R6", {"labels": ["judge@0.1.11"], "names": ["R6"]})
    assert web.try_save().json()["training"]["started"] and web.last["version_no"] == 2 and web.last["state"] == "asked"  # 다음 저장이 다음 학습을 부름


def test_a_later_commit_release_keeps_the_web_data(factory, web, monkeypatch):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once(), factory.ran(), web.deploy(), retrain_loop.run_once()
    assert factory.ran() == 0
    learned = web.last["data_hash"]
    for name in ("JUDGE_DATA", "JUDGE_NEXT", "JUDGE_DEPLOY"):
        monkeypatch.delenv(name)
    monkeypatch.setenv("CI_PIPELINE_SOURCE", "push")
    (ci.JUDGE / "VERSION").write_text("0.1.12\n")
    factory.w.kind = "code"
    for name, code in (("R5b", 1), ("R6", 1), ("R7", 0)):  # 앞의 이름, 웹이 쓴 이름, 다음 이름
        (ci.JUDGE / "RELEASE").write_text(name + "\n")
        assert fake.go("validate") == code, name
    assert ci.load("run.json")["data_hash"] == learned

    # 그 판이 나가기 전에 삭제 요청이 오면 저장소에서 올린 판도 멈춘다
    assert fake.go("build") == 0
    got = {k: v for k, v in body("x", ci.load("run.json")["base"]["version_id"], "code")["report"].items() if k not in ("seed", "lib_versions")}
    ci.save("eval_report.json", {**got, "model_version": "m-new", "exit_code": 0})
    assert fake.go("smoke", "record") == 0
    number = ci.load("record.json")["engine_version_id"]
    assert factory.p.act(number, "promote").status_code == 200
    turn = lambda: factory.p.ci.get(f"/ops/pipeline/versions/{number}/turn").json()  # noqa: E731
    assert turn()["state"] == "go"
    erase(web)
    assert turn()["state"] == "stop" and "지워 달라" in turn()["why"]


# ---------- 멈춤과 다시 누르기 ----------

def test_a_failed_gate_leaves_the_judge_and_can_be_asked_again(factory, web):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once()
    bad = body("x", 1, "data")["report"]["cells"] | {"recall": "fail"}
    factory.ran(report={"cells": bad, "reasons": ["recall@3 가 최소 점수보다 낮음"], "exit_code": 1})
    run, before = web.last, factory.w.deploy
    assert run["state"] == "failed" and "최소 점수" in run["reason"] and {"name": "recall", "state": "fail"} in run["gate"]["cells"]
    assert web.deploy().status_code == 409 and factory.w.deploy == before
    assert "탈락" in run["line"] and "미배포" in run["line"]
    assert web.ask().status_code == 202 and web.last["version_label"] == "judge@0.1.12"  # 떨어진 번호를 다시 쓰지 않는다


@pytest.mark.parametrize(("kind", "said"), [("code", "자료 말고 다른 변화"), ("mixed", "자료 말고 다른 변화")])
def test_only_the_data_may_change(factory, web, kind, said):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once()
    factory.w.kind = kind
    assert factory.ran() == 1
    assert web.last["state"] == "failed" and said in web.last["reason"] and web.last["gate"] is None


def test_an_erasure_after_saving_stops_the_data(factory, web):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once()
    draft = web.ops.post("/ops/training/versions/1/draft").json()["draft_id"]
    assert web.ops.post("/ops/training/rows", {"draft_id": draft, "row_nos": [1], "removed": True, "erase": True, "reason": "요청"}).status_code == 200
    assert factory.ran() == 1 and "지워 달라고" in web.last["reason"]
    assert "지워 달라고" in web.ask().json()["message"]


def erase(web):
    """1판의 첫 줄을 지워 달라는 요청"""
    draft = web.ops.post("/ops/training/versions/1/draft").json()["draft_id"]
    assert web.ops.post("/ops/training/rows", {"draft_id": draft, "row_nos": [1], "removed": True, "erase": True, "reason": "요청"}).status_code == 200


def test_an_erasure_after_training_closes_the_deploy_button(factory, web):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once()
    assert factory.ran() == 0 and web.last["deploy"]["why_not"] is None
    number, before = web.last_version(), factory.w.deploy
    erase(web)
    assert "지워 달라" in web.last["deploy"]["why_not"]
    for got in (web.deploy(), web.ops.post(f"/ops/versions/{number}/promote")):  # 운영 콘솔의 [승격 진행]도 같은 길
        assert got.status_code == 409 and "지워 달라" in got.json()["message"]
    assert web.last["deploy"]["state"] is None and factory.w.deploy == before


def test_while_a_rollback_runs_the_deploy_button_is_closed(factory, web, db):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once()
    assert factory.ran() == 0 and web.last["deploy"]["why_not"] is None
    with db.tx() as t:
        t.run("UPDATE ops_lock SET version_id = %s, holder = 'rollback-x', step = 'rolling_back', expires_at = %s", factory.p.champion(), db.now() + timedelta(minutes=5))
    assert "진행 중" in web.last["deploy"]["why_not"]
    assert web.deploy().status_code == 409 and web.last["deploy"]["state"] is None


def test_a_web_version_and_a_repository_version_do_not_deploy_together(factory, web, db):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once()
    assert factory.ran() == 0
    other = factory.p.report("judge@0.1.99", factory.p.champion())
    factory.p.tick()
    press = lambda: web.ops.post(f"/ops/versions/{other}/promote", {})  # noqa: E731
    assert web.deploy().status_code == 202
    assert press().status_code == 409 and factory.p.kinds("ops_action", "action_kind", other) == []
    with db.tx() as t:  # 부르기가 실패함
        t.run("UPDATE training_run SET deploy_state = 'failed'")
    assert press().status_code == 200
    assert "다른 판의 배포" in web.deploy().json()["message"] and web.last["deploy"]["state"] == "failed"


def test_an_erasure_after_pressing_deploy_stops_the_package(factory, web):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once(), factory.ran(), web.deploy(), retrain_loop.run_once()
    before, champion = factory.w.deploy, factory.p.champion()
    erase(web)
    assert factory.ran() == 1 and (factory.w.deploy, factory.p.champion()) == (before, champion)
    assert web.last["deploy"]["state"] == "failed" and "지워 달라" in web.last["deploy"]["reason"]


@pytest.mark.parametrize(("last_seen", "stopped_at"), [("package", "turn"), ("turn", "begin"), ("begin", "promoted")])
def test_an_erasure_while_the_deploy_job_runs_stops_at_the_very_next_step(factory, web, monkeypatch, last_seen, stopped_at):
    """last_seen: 이 물음까지는 요청이 없었다. 바로 뒤에 온다."""
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once(), factory.ran(), web.deploy(), retrain_loop.run_once()
    before, champion, number, real, came = factory.w.deploy, factory.p.champion(), web.last_version(), ServerApi.call, []
    answered = []

    def call(self, method, path, *a, **kw):
        got = real(self, method, path, *a, **kw)
        answered.append((path.rpartition("/")[2], got.get("state")))
        if path.endswith("/" + last_seen) and not came:
            came.append(path), erase(web), answered.clear()
        return got
    monkeypatch.setattr(ServerApi, "call", call)
    factory.ran()
    assert (stopped_at, "stop") in answered if stopped_at == "turn" else stopped_at not in dict(answered)
    assert came and (factory.w.deploy, factory.p.champion()) == (before, champion)
    assert factory.p.status(number) == "passed" and not factory.record(number)["deployed"]
    assert web.last["deploy"]["state"] == "failed" and "지워 달라" in web.last["deploy"]["reason"]


def test_an_erasure_while_the_new_judge_is_being_checked_brings_the_old_one_back(factory, web, monkeypatch):
    """현행 판을 옮기고 새 이미지를 올린 뒤, 끝맺기 전에 온 요청"""
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once(), factory.ran(), web.deploy(), retrain_loop.run_once()
    before, champion, alias, number = factory.w.deploy, factory.p.champion(), factory.w.log.alias, web.last_version()
    real, seen = ServerApi.call, {}

    def call(self, method, path, *a, **kw):
        if path.endswith("/finish"):
            seen.update(deploy=factory.w.deploy, champion=factory.p.champion())
            erase(web)
        return real(self, method, path, *a, **kw)
    monkeypatch.setattr(ServerApi, "call", call)
    assert factory.ran() == 1
    assert seen == {"deploy": f"{ci.IMAGE}:0.1.11", "champion": number}  # 이미 올라가 있었다
    assert (factory.w.deploy, factory.p.champion(), factory.w.log.alias) == (before, champion, alias)
    assert factory.p.status(number) == "rolled_back" and not factory.record(number)["deployed"]
    with web.db.read() as t:
        assert release.lock_state(t)[0] == "free"
    assert web.last["deploy"]["state"] == "failed" and "지워 달라" in web.last["deploy"]["reason"]
    assert web.deploy().status_code == 409


def lose_the_deploy_and_press_again(web, db):
    """배포의 소식이 끊겨 다시 누름. 돌려줌: 앞 파이프라인의 번호. 새 것은 worker 가 아직 부르지 않았다"""
    web.deploy(), retrain_loop.run_once()
    first = db_scalar(db, "SELECT deploy_pipeline_id FROM training_run")
    with db.tx() as t:
        t.run("UPDATE training_run SET deploy_moved_at = %s", db.now() - retrain.QUIET - timedelta(seconds=1))
    retrain_loop.run_once()
    assert web.last["deploy"]["state"] == "lost" and web.deploy().status_code == 202
    return first


def test_an_old_deploy_pipeline_can_neither_take_the_package_nor_tell(factory, web, db):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once(), factory.ran()
    first = lose_the_deploy_and_press_again(web, db)
    package, tell = deploy_asks(factory)
    assert db_scalar(db, "SELECT deploy_pipeline_id FROM training_run") is None and package(first).status_code == 409  # 다시 눌렀고 아직 부르기 전
    assert retrain_loop.run_once()
    second, before = db_scalar(db, "SELECT deploy_pipeline_id FROM training_run"), web.last["deploy"]
    assert second != first and before["state"] == "called"
    for got in (package(first), package(None), *(tell(n, s) for n in (first, None) for s in ("running", "failed", "done"))):
        assert got.status_code == 409 and "다른 파이프라인" in got.json()["message"]
    assert web.last["deploy"] == before  # 화면도 그대로
    assert package(second).status_code == 200 and web.last["deploy"]["state"] == "running"
    assert tell(second, "failed").status_code == 200 and web.last["deploy"]["state"] == "failed"


def deploy_asks(factory):
    """배포 작업의 두 요청을 손으로"""
    ask = lambda what, **b: factory.p.ci.post(f"/ops/pipeline/training-runs/0.1.11/{what}", b)  # noqa: E731
    return (lambda n, ticket=None: ask("package", pipeline_id=n, ticket=ticket)), (lambda n, state, ticket=None: ask("step", stage="deploy", state=state, pipeline_id=n, ticket=ticket))


@pytest.mark.parametrize("answer", [None, (500, {})])  # 답이 늦게 온다 / 오류로 온다. 어느 쪽이든 작업은 벌써 돌았다
def test_a_deploy_job_that_starts_before_gitlab_answers_ships(factory, web, gitlab, db, answer):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once(), factory.ran(), web.deploy()
    seen = []

    def meanwhile():
        seen.append(db_scalar(db, "SELECT deploy_pipeline_id FROM training_run"))
        seen.append(factory.ran())
    gitlab.meanwhile, gitlab.answer = meanwhile, answer
    assert retrain_loop.run_once() and seen == [None, 0]
    assert factory.w.deploy == f"{ci.IMAGE}:0.1.11" and web.last["deploy"]["state"] == "done"
    assert db_scalar(db, "SELECT deploy_pipeline_id FROM training_run") == 702


def test_before_gitlab_answers_only_the_ticket_binds_and_only_once(factory, web, gitlab, db):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once(), factory.ran()
    lose_the_deploy_and_press_again(web, db)
    old = gitlab.asked[-1][1]["variables[JUDGE_TICKET]"]
    package, tell = deploy_asks(factory)
    seen = []

    def meanwhile():
        mine = gitlab.asked[-1][1]["variables[JUDGE_TICKET]"]
        seen.append(mine)
        for n, ticket in ((702, old), (702, None), (None, mine), (703, "0" * 32)):  # 앞 파이프라인, 표 없음, 번호 없음, 다른 표
            assert package(n, ticket).status_code == tell(n, "failed", ticket).status_code == 409, (n, ticket)
        assert package(703, mine).status_code == 200
        assert package(702, mine).status_code == tell(702, "failed", mine).status_code == 409  # 묶인 뒤에는 표로 바꾸지 못한다
        assert package(703).status_code == 200
        seen.append("끝")
    gitlab.meanwhile = meanwhile
    assert retrain_loop.run_once() and seen == [seen[0], "끝"] and seen[0] != old
    assert web.last["deploy"]["state"] == "running" and db_scalar(db, "SELECT deploy_pipeline_id FROM training_run") == 703
    assert seen[0] not in json.dumps(web.runs())


def test_a_late_answer_of_the_call_before_does_not_replace_the_new_one(factory, web, gitlab, db):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once(), factory.ran()
    lose_the_deploy_and_press_again(web, db)
    before = {"run_no": 1, "what": "deploy", "variables": {"JUDGE_TICKET": gitlab.asked[-1][1]["variables[JUDGE_TICKET]"]}}
    seen = []

    def meanwhile():  # 새로 부르고 답을 기다리는 사이에 앞 부름의 오류가 온다
        with db.tx() as t:
            retrain.not_called(t, before, "늦은 오류")
        seen.append(web.last["deploy"]["state"])
    gitlab.meanwhile = meanwhile
    assert retrain_loop.run_once() and seen == ["called"]
    now = web.last["deploy"]
    with db.tx() as t:
        retrain.called(t, before, 702, None), retrain.not_called(t, before, "늦은 오류")
    assert web.last["deploy"] == now and db_scalar(db, "SELECT deploy_pipeline_id FROM training_run") == 703


def test_a_training_that_starts_before_gitlab_fails_to_answer_goes_on(factory, web, gitlab):
    web.save(*ROWS)
    web.ask()
    seen = []
    gitlab.meanwhile, gitlab.answer = (lambda: seen.append(fake_step(factory, 701))), (500, {})
    assert retrain_loop.run_once() and seen == [200] and web.last["state"] == "running"
    gitlab.meanwhile = gitlab.answer = None
    assert factory.ran() == 0 and web.last["state"] == "passed"


def fake_step(factory, pipeline_id):
    return factory.p.ci.post("/ops/pipeline/training-runs/0.1.11/step", {"stage": "check", "floor": 5, "pipeline_id": pipeline_id}).status_code


def test_an_old_deploy_job_stops_and_the_new_one_ships(factory, web, db, monkeypatch, gitlab):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once(), factory.ran()
    first, before = lose_the_deploy_and_press_again(web, db), factory.w.deploy
    monkeypatch.setenv("JUDGE_TICKET", gitlab.asked[-1][1]["variables[JUDGE_TICKET]"])  # 앞 작업은 앞 표를 들고 있다
    retrain_loop.run_once()
    monkeypatch.setenv("CI_PIPELINE_ID", str(first))
    monkeypatch.setenv("JUDGE_DEPLOY", "0.1.11"), monkeypatch.setenv("JUDGE_NEXT", "")
    assert fake.go("release") == 1 and factory.w.deploy == before and web.last["deploy"]["state"] == "called"
    assert factory.ran() == 0 and web.last["deploy"]["state"] == "done" and factory.w.deploy == f"{ci.IMAGE}:0.1.11"


def test_changed_rows_on_the_way_are_not_used(factory, web, monkeypatch):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once()
    real = ServerApi.call
    monkeypatch.setattr(ServerApi, "call", lambda self, method, path, *a, **kw: (got := real(self, method, path, *a, **kw)) | ({"body": got["body"] + lines({})} if "body" in got else {}))
    assert factory.ran() == 1 and "해시와 다름" in web.last["reason"]


def test_deploy_settings_changed_after_training_are_not_shipped(factory, web):
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once(), factory.ran(), web.deploy(), retrain_loop.run_once()
    path, before = ci.JUDGE / "k8s" / "deployment.yaml", factory.w.deploy
    path.write_text(path.read_text(encoding="utf-8") + "# 바뀜\n", encoding="utf-8")
    assert factory.ran() == 1 and factory.w.deploy == before
    assert web.last["deploy"]["state"] == "failed" and "배포 설정" in web.last["deploy"]["reason"]
    assert web.deploy().status_code == 202  # 다시 누를 수 있다


def db_scalar(db, sql, *args):
    with db.read() as t:
        return t.scalar(sql, *args)


# ---------- 열쇠와 부르기 ----------

@pytest.mark.parametrize("gone", ["PROJECT", "TRIGGER_TOKEN", "URL"])
def test_without_the_key_the_button_says_so(web, gitlab, monkeypatch, gone):
    web.save(upload(1, "a"))
    web.begun = None  # 저장이 부른 것 말고, 열쇠가 없어진 뒤의 누름을 본다
    monkeypatch.setenv(f"FOGMAP_GITLAB_{gone}", "")
    retrain_loop.run_once()
    now = web.runs()
    assert not now["ready"] and "열쇠가 등록되지 않았습니다" in now["message"] and "열쇠" in now["versions"][0]["why_not"]
    got = web.ask()
    assert got.status_code == 409 and "열쇠가 등록되지 않았습니다" in got.json()["message"] and gitlab.asked == []


def test_before_the_worker_ever_ran_there_is_no_key(db, people, call):
    assert call(people.operator).get(RUNS).json()["ready"] is False


@pytest.mark.parametrize(("answer", "said"), [((400, {"message": KEY}), "400"), ((401, {}), "열쇠가 맞지 않습니다"), ((404, {}), "열쇠가 맞지 않습니다(404). 열쇠를 다시 등록"), ((500, {}), "500"), ((302, {}), "302"), ((201, {"id": "x"}), "읽지 못했습니다"), ((201, [1]), "읽지 못했습니다")])
def test_a_refused_call_is_told_and_can_be_pressed_again(web, gitlab, caplog, answer, said):
    web.save(upload(1, "a"))
    web.ask()
    gitlab.answer = answer
    assert retrain_loop.run_once() and web.last["state"] == "failed" and said in web.last["reason"] and "프로젝트 번호" not in web.last["reason"]
    assert KEY not in caplog.text + json.dumps(web.runs()) and len(gitlab.asked) == 1  # 옮겨 간 주소를 따라가지 않는다
    gitlab.answer = None
    assert web.ask().status_code == 202 and retrain_loop.run_once() and web.last["state"] == "called"


def test_gitlab_out_of_reach(web, monkeypatch):
    web.save(upload(1, "a"))
    monkeypatch.setenv("FOGMAP_GITLAB_URL", "http://127.0.0.1:9")
    web.ask()
    assert retrain_loop.run_once() and "닿지 못했습니다" in web.last["reason"]


def test_the_key_is_not_in_the_settings_text(gitlab):
    assert KEY not in repr(settings.load())


def test_pressing_twice_calls_once(web, gitlab):
    web.save(upload(1, "a"))
    assert [web.ask().status_code for _ in range(2)] == [202, 409]
    retrain_loop.run_once(), retrain_loop.run_once()
    assert len(gitlab.asked) == 1 and web.ask().status_code == 409


def test_a_worker_that_died_while_calling_does_not_call_again(web, gitlab, db):
    web.save(upload(1, "a"))
    web.ask()
    with db.tx() as t:
        assert retrain.claim(t)["variables"]["JUDGE_NEXT"]
    assert not retrain_loop.run_once() and gitlab.asked == []
    with db.tx() as t:
        t.run("UPDATE training_run SET moved_at = %s", db.now() - retrain.CALLING - timedelta(seconds=1))
    retrain_loop.run_once()
    assert web.last["state"] == "lost" and web.ask().status_code == 202


@pytest.mark.parametrize("state", ["asked", "called", "running", "passed", "failed", "lost"])
def test_a_version_waits_for_the_training_before_it(web, db, state):
    web.save(upload(1, "a"))
    web.ask()
    moving = state in retrain.OPEN
    with db.tx() as t:
        t.run("UPDATE training_run SET state = %s, open_mark = %s", state, "open" if moving else None)
    assert web.ops.post("/ops/training/uploads", {"file_name": "b.jsonl", "text": lines(upload(2, "b"))}).status_code == 200
    why, got = web.ops.get("/ops/training").json()["draft"]["why_not_save"], web.try_save()
    if moving:
        assert got.status_code == 409 and got.json()["message"] == why and "학습이 끝난 뒤 저장할 수 있습니다" in why
        assert db_scalar(db, "SELECT COUNT(*) FROM training_version") == 1 and web.ops.get("/ops/training").json()["draft"]["kept"] == 2  # 고치던 것은 그대로
    else:
        assert why is None and got.status_code == 201


def test_no_news_for_long_opens_the_button_again(web, db):
    web.save(upload(1, "a"))
    web.ask(), retrain_loop.run_once()
    with db.tx() as t:
        t.run("UPDATE training_run SET moved_at = %s", db.now() - timedelta(minutes=100))
    retrain_loop.run_once()
    assert web.last["state"] == "called"  # 가장 긴 작업보다 오래 기다린다
    with db.tx() as t:
        t.run("UPDATE training_run SET moved_at = %s", db.now() - retrain.QUIET - timedelta(seconds=1))
    retrain_loop.run_once()
    assert web.last["state"] == "lost" and "다시 누를 수 있습니다" in web.last["reason"]


@pytest.fixture
def late(factory, web, db, monkeypatch):
    """record 만 남은 학습. 부르면 마지막 보고를 보내고, 돌려줌: (끝 코드, 서버가 거절한 까닭)"""
    web.save(*ROWS)
    web.ask(), retrain_loop.run_once()
    real_go, told = fake.go, []
    monkeypatch.setattr(fake, "go", lambda *steps: 0 if steps == ("record",) else real_go(*steps))
    assert factory.ran() == 0 and web.last["state"] == "running"
    monkeypatch.setattr(fake, "go", real_go)
    real = ServerApi.call

    def call(self, method, path, *a, **kw):
        try:
            return real(self, method, path, *a, **kw)
        except ci.ApiError as e:
            told.append((path, str(e)))
            raise
    monkeypatch.setattr(ServerApi, "call", call)

    def send():
        told.clear()
        return fake.go("record"), dict(told).get("/ops/pipeline/report", "")
    return send


def lose(db):
    with db.tx() as t:
        t.run("UPDATE training_run SET moved_at = %s WHERE open_mark = 'open'", db.now() - retrain.QUIET - timedelta(seconds=1))
    retrain_loop.run_once()


def left_by_reports(db):
    return [db_scalar(db, f"SELECT COUNT(*) FROM {t}") for t in ("engine_version", "release_record", "judge_gate_result", "ops_notification")]


def test_a_report_after_the_run_was_lost_does_not_bring_it_back(factory, web, db, late):
    lose(db)
    run, before = web.last, left_by_reports(db)
    assert run["state"] == "lost"
    code, why = late()
    assert code == 1 and "이미 끝난 학습" in why
    assert web.last == run and left_by_reports(db) == before  # 판도 알림도 남지 않는다
    assert web.deploy().status_code == 409


def test_a_late_report_does_not_touch_the_run_asked_after_it(factory, web, db, late):
    lose(db)
    assert web.ask().status_code == 202 and retrain_loop.run_once()
    code, why = late()
    first, second = web.runs()["runs"][::-1]
    assert code == 1 and "이미 끝난 학습" in why and (first["state"], second["state"]) == ("lost", "called")
    assert web.ask().status_code == 409  # 새 학습은 그대로 돌고 있다


def test_a_report_of_another_pipeline_is_refused(factory, web, monkeypatch, late):
    mine = ci.os.environ["CI_PIPELINE_ID"]
    monkeypatch.setenv("CI_PIPELINE_ID", "999")
    code, why = late()
    assert code == 1 and "다른 파이프라인" in why and web.last["state"] == "running"
    monkeypatch.setenv("CI_PIPELINE_ID", mine)
    assert late()[0] == 0 and web.last["state"] == "passed"


def test_a_report_without_a_pipeline_never_passes(factory, web, db, monkeypatch, late):
    before = left_by_reports(db)
    monkeypatch.setenv("CI_PIPELINE_ID", "")
    code, why = late()
    assert code == 1 and "다른 파이프라인" in why and left_by_reports(db) == before
    assert web.last["state"] == "failed" and "다른 파이프라인" in web.last["reason"]  # 멈춘 까닭이 화면에 남는다


# ---------- 권한과 CI 의 입구 ----------

def test_who_may_ask_and_who_may_take_the_rows(db, people, call, web):
    data = web.save(upload(1, "a"))["data_hash"][:8]
    screens = [("get", RUNS), ("post", "/ops/training/versions/1/retrain"), ("post", "/ops/training/runs/1/deploy")]
    machine = [("get", f"/ops/pipeline/training/{data}"), ("post", "/ops/pipeline/training-runs/0.9.9/step"), ("post", "/ops/pipeline/training-runs/0.9.9/package")]
    user, guest, tour, agent, robot = Principal("session", people.user), Principal("session", people.user, guest=True), Principal("tour", 900000001, "operator"), Principal("agent", 9, "operator", 1), Principal("ci", 9, "operator", 1)
    ask = lambda who, method, path: getattr(call(who), method)(path, **({"json": {"stage": "check"}} if method == "post" else {})).status_code  # noqa: E731
    for who in (user, guest, tour, agent, robot):
        assert {ask(who, *s) for s in screens} <= {401, 403}, who
    for who in (user, guest, tour, agent, Principal("session", people.operator.user_id, "operator")):
        assert {ask(who, *m) for m in machine} <= {401, 403}, who
    assert ask(robot, *machine[0]) == 200 and ask(robot, *machine[1]) == 404
    assert call(robot).get("/ops/pipeline/training/00000000").status_code == 404


def test_an_old_pipeline_cannot_write_on_a_finished_run(web, call):
    web.save(upload(1, "a"))
    web.ask(), retrain_loop.run_once()
    robot = call(Principal("ci", 9, "operator", 1))
    number = web.last["version_label"].partition("@")[2]
    step = lambda **b: robot.post(f"/ops/pipeline/training-runs/{number}/step", b)  # noqa: E731
    assert step(stage="train").status_code == 409  # 점검을 건너뛰지 못한다
    assert step(stage="check", floor=5, pipeline_id=1).status_code == 409  # 다른 파이프라인
    assert step(stage="check", floor=7, pipeline_id=701).json()["release_name"] == "R8"
    assert step(stage="check", floor=7, pipeline_id=701).json()["release_name"] == "R8"
    assert step(stage="train", state="done").status_code == 409  # 통과는 판의 보고로만
    assert robot.post(f"/ops/pipeline/training-runs/{number}/package").status_code == 409  # 누르지 않은 배포
    assert step(stage="deploy", state="done").status_code == 409
    assert step(stage="check", state="failed", reason="그만").status_code == 200
    assert step(stage="train").status_code == 409 and web.last["reason"] == "그만"
