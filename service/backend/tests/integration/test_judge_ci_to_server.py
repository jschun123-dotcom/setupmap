"""진짜 scripts/judge_ci.py 를 진짜 기록, 배포 코드에 붙여 R1 → R2 → R5 를 끝까지 돌린다.

두 쪽을 따로 시험하면 저마다 상대를 흉내 내어 틈이 생긴다. 판 0.1.2 는 관문을 통과하고 파드까지 뜬 뒤, CI 가 보내지 않은 칸 때문에
서버의 finish 가 409 로 거절해 되돌아갔다. 여기서 가짜는 도커, 쿠버네티스, MLflow 뿐이다.
"""
import base64
import importlib.util
import json
from pathlib import Path

import pytest
from test_judge_watch import erase
from test_pipeline import Pipeline, body

from fogmap_web.modules.m15_release import service

SERVICE = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("judge_ci_tests", SERVICE / "tests/deploy/test_judge_ci.py")
fake = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fake)
ci, w = fake.ci, fake.w  # w: 도커와 쿠버네티스를 흉내 내는 자리(fixture)
LEARNED = ("seed", "lib_versions")  # 학습 단계만 아는 칸. 관문 보고서(judge/evaluate.py)에는 없다


class ServerApi:
    """CI 의 부름을 진짜 앱으로. 판정 확인 주소만 지금 뜬 이미지가 답한 것처럼 돌려준다."""

    def __init__(self, ci_client, world):
        self.http, self.world = ci_client, world

    def call(self, method, path, body=None, retries=0, timeout=30):
        if path == "/judge/check":
            return {"version": self.world.deploy.rpartition(":")[2], "model_version": "m-new"}
        r = self.http.post(path, body) if method == "POST" else self.http.get(path)
        if r.status_code >= 400:
            raise ci.ApiError(f"{method} {path} 가 {r.status_code} {r.text}", r.status_code)
        return r.json()


class Chain:
    def __init__(self, world, pipeline, env):
        self.w, self.p, self.env = world, pipeline, env

    def release(self, version, kind, fault="", sick=False):
        """CI 의 다섯 작업을 차례로. 돌려줌: (release 의 끝 코드, 판 번호)"""
        w, image = self.w, f"{ci.IMAGE}:{version}"
        (ci.JUDGE / "VERSION").write_text(version + "\n")
        w.kind, w.sick = kind, {image} if sick else set()
        self.env("R5_FAULT", fault)
        self.env("KUBECONFIG_MY_NAMESPACE", base64.b64encode(b"fake-kubeconfig").decode())  # 작업마다 새로 받고, 읽으면 지운다
        for old in ci.out_dir().glob("*.json"):
            old.unlink()
        assert fake.go("validate", "build") == 0
        # 관문 보고서: 서버가 보는 숫자는 다 있고 학습 단계의 칸은 없음(evaluate.py 와 같게)
        base = ci.load("run.json")["base"].get("version_id")
        report = {k: v for k, v in body("x", base, kind)["report"].items() if k not in LEARNED}
        ci.save("eval_report.json", {**report, "model_version": "m-new", "exit_code": 0})
        assert fake.go("smoke", "record") == 0
        number = ci.load("record.json")["engine_version_id"]
        assert self.p.status(number) == "passed"
        assert self.p.act(number, "promote").status_code == 200
        return fake.go("release"), number

    def record(self, number):
        with self.p.db.read() as t:
            return service.release_of(t, number)


@pytest.fixture
def chain(w, db, people, call, monkeypatch):
    pipeline = Pipeline(db, people, call)
    fake.first(w)
    w.api = ServerApi(pipeline.ci, w)
    monkeypatch.setenv("CI_COMMIT_SHA", "c0")  # 뒤 판이 현행 판의 커밋(c0)에서 시험 묶음을 읽는다
    card = {**fake.CARD, "mlflow_run_id": "run-2", "seed": 0, "lib_versions": {"numpy": "2"}}  # 학습 기록(stage.json)과 같은 값
    w.log.files = {"model.json": fake.MODEL_FILE, "card.json": json.dumps(card).encode()}
    monkeypatch.setattr(w.log, "file", lambda run, name: w.log.files[name] if run == "run-2" else pytest.fail(run))
    return Chain(w, pipeline, monkeypatch.setenv)


@pytest.mark.parametrize("card_knows", [True, False])
def test_every_release_reaches_the_end(chain, card_knows):
    code, first = chain.release("0.1.10", "baseline")
    assert code == 0 and chain.record(first)["deployed"]
    if not card_knows:  # 카드에 그 칸이 없어도 서버가 모델을 받아 온 판의 것으로 채운다
        card = json.loads(chain.w.log.files["card.json"])
        chain.w.log.files["card.json"] = json.dumps({k: v for k, v in card.items() if k not in LEARNED}).encode()
    learned = [chain.record(first)[k] for k in ("seed", "lib_versions", "model_version", "mlflow_run_id")]
    assert None not in learned

    # R2: 코드만. 다시 학습하지 않은 판의 칸은 앞 판과 같다
    code, second = chain.release("0.1.11", "code")
    assert code == 0 and chain.p.champion() == second and chain.record(second)["deployed"]
    assert [chain.record(second)[k] for k in ("seed", "lib_versions", "model_version", "mlflow_run_id")] == learned
    assert chain.w.log.alias == "4"  # 모델이 같아 별칭은 그대로

    # R5a: 준비되지 않는 판. 배포 작업이 스스로 되돌리고 현행 판은 R2 그대로
    code, third = chain.release("0.1.12", "incident", "ready_fail", sick=True)
    assert code == 1 and chain.p.champion() == second and chain.p.status(third) == "rolled_back"
    assert not chain.record(third)["deployed"] and chain.w.deploy == f"{ci.IMAGE}:0.1.11" and chain.w.log.alias == "4"

    # R5b: 배포는 끝까지 되고, 되돌리는 것은 그 뒤 worker 의 일이다. 한 다리 건너온 판에서도 칸이 이어진다
    code, fourth = chain.release("0.1.13", "incident", "first_try_500")
    assert code == 0 and chain.p.champion() == fourth and chain.record(fourth)["deployed"]
    assert [chain.record(fourth)[k] for k in ("seed", "lib_versions", "model_version", "mlflow_run_id")] == learned
    assert 'value: "first_try_500"' in chain.w.applied

    with chain.p.db.read() as t:
        assert service.lock_state(t)[0] == "free"


def rolls_back(chain):
    chain.env("KUBECONFIG_MY_NAMESPACE", base64.b64encode(b"fake-kubeconfig").decode())
    return fake.go("rollback")


@pytest.fixture
def asked(chain):
    """판 둘을 배포하고 앞 판으로 되돌리기를 누름"""
    first, second = chain.release("0.1.10", "baseline")[1], chain.release("0.1.11", "code")[1]
    with chain.p.db.tx() as t:  # 별칭이 옮겨지는 것이 보이게 두 판의 별칭을 다르게
        t.run("UPDATE ops_action SET reason = %s WHERE engine_version_id = %s AND action_kind = 'promote' AND actor_user_id IS NULL", json.dumps({"mlflow_alias_version": "3"}), first)
    assert chain.p.act(second, "rollback").status_code == 202
    return first, second


def test_the_ci_rollback_reaches_the_end(chain, asked):
    first, second = asked
    assert rolls_back(chain) == 0
    assert (chain.p.champion(), chain.w.deploy, chain.w.log.alias, chain.p.status(second)) == (first, f"{ci.IMAGE}:0.1.10", "3", "rolled_back")


@pytest.mark.parametrize("when", ["pods", "alias"])
def test_an_erasure_during_the_ci_rollback_brings_the_original_back(chain, asked, monkeypatch, when):
    """GitLab 의 되돌리기가 Pod 를 바꾸는 동안, 또는 마지막으로 본 뒤 이름표를 옮기는 사이에 지워 달라는 요청이 옴."""
    first, second = asked
    owner, name = (ci, "verify_back") if when == "pods" else (chain.w.log, "set_alias")
    real, came = getattr(owner, name), []

    def then_erase(*args):
        real(*args)
        if not came:
            came.append(chain.w.deploy)
            erase(chain.p.db, first)
    monkeypatch.setattr(owner, name, then_erase)
    assert rolls_back(chain) == 1 and came == [f"{ci.IMAGE}:0.1.10"]
    assert (chain.p.champion(), chain.w.deploy, chain.w.log.alias, chain.p.status(second)) == (second, f"{ci.IMAGE}:0.1.11", "4", "promoted")
    with chain.p.db.read() as t:
        assert service.lock_state(t)[0] == "free" and not service.manual_rollback_waiting(t, second)
    last = chain.p.ops.get("/ops/models").json()["history"][0]
    assert (last["kind"], last["before"], last["after"]) == ("rollback_failed", "0.1.11", "0.1.10") and "지워 달라는 요청" in last["why"] and "본래 판으로" in last["why"]


@pytest.fixture
def halfway(chain, asked):
    """앞 판이 뜨지 못해 worker 가 본래 판으로 돌아오다 죽음. Pod 와 별칭은 아직 앞 판의 것"""
    first, second = asked
    with chain.p.db.tx() as t:
        service.going_home(t, second, service.begin(t, second, "rollback")["lock_holder"])
    chain.w.deploy, chain.w.log.alias = f"{ci.IMAGE}:0.1.10", "3"
    chain.p.kill()
    return first, second


@pytest.mark.parametrize("erased", [False, True])
def test_a_rollback_the_worker_was_undoing_is_brought_home_by_the_ci(chain, halfway, erased):
    """이미 실패한 판으로 다시 가지 않고, 본래 판이 답하는 것을 본 뒤 실패로 끝내 잠금을 놓는다."""
    first, second = halfway
    if erased:
        erase(chain.p.db, first)
    chain.w.log.moves.clear()
    chain.w.calls.clear()
    assert rolls_back(chain) == 1
    assert (chain.p.champion(), chain.w.deploy, chain.w.log.alias, chain.w.log.moves, chain.p.status(second)) == (second, f"{ci.IMAGE}:0.1.11", "4", ["4"], "promoted")
    assert len([c for c in chain.w.calls if "rollout undo" in c]) == 1  # 본래 판으로 한 번뿐
    with chain.p.db.read() as t:
        assert service.lock_state(t)[0] == "free" and not service.manual_rollback_waiting(t, second)
    last = chain.p.ops.get("/ops/models").json()["history"][0]
    assert last["kind"] == "rollback_failed" and "본래 판으로 두었습니다" in last["why"]


def test_an_original_that_does_not_answer_keeps_the_lock(chain, halfway):
    """본래 판도 답하지 않으면 끝났다고 적지 않는다. 잠금이 만료되면 worker 가 잇는다."""
    first, second = halfway
    chain.w.sick = {f"{ci.IMAGE}:0.1.11"}
    assert rolls_back(chain) == 1 and chain.p.champion() == second and chain.w.log.alias == "3"
    with chain.p.db.read() as t:
        assert service.lock_state(t)[0] == "held" and service.is_going_home(t)


def test_an_older_ci_cannot_finish_on_the_failed_model(chain, halfway):
    """방향을 모르는 옛 작업이 앞 판으로 끝내려 하면 거절하고 잠금을 남긴다."""
    first, second = halfway
    lock = chain.p.begin(second, "rollback")
    assert lock["going_home"] is True
    assert chain.p.rolled_back(second, lock, "lock_expired").status_code == 409 and chain.p.champion() == second
    with chain.p.db.read() as t:
        assert service.is_going_home(t)


def test_a_first_try_is_not_going_home(chain, asked):
    assert chain.p.begin(asked[1], "rollback")["going_home"] is False


def test_only_the_original_can_be_kept(chain, asked):
    """barred 는 지금 쓰는 판의 되돌리기에만, 잠금을 쥔 쪽만"""
    first, second = asked
    lock = chain.p.begin(second, "rollback")
    assert chain.p.rolled_back(first, lock, "barred").status_code == 409
    assert chain.p.rolled_back(second, {"lock_holder": "남"}, "barred").status_code == 409
    with chain.p.db.read() as t:
        assert service.lock_state(t)[0] == "held"
