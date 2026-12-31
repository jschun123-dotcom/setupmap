"""조사 엔진 새 판의 채점을 처음부터 끝까지: 두 판 돌리기 → 세기 → 관문 → 보류나 승격 → 되돌리기 (결정 067·068, FR-091~094).

언어 모델과 인터넷은 가짜이고, 채점 프로그램과 웹은 진짜다.
"""
import importlib.util
import json
import shutil
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from research_kit import one, run

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import engine_home
from fogmap_web.integrations.llm.fake import REPLIES, FakeProvider
from fogmap_web.modules.m15_release import engine, service
from fogmap_web.worker import promote_watch, research_loop

SERVICE = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("engine_eval", SERVICE / "scripts" / "engine_eval.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

OLD, NEW = "a" * 40, "b" * 40
BETTER = "새 판의 지시문"
TASK = {"task_id": "pots", "domain": "practice", "idea": {"want": "화분에 물 줄 날 알리기"}}
ANSWERS = {"task_id": "pots", "answers": [
    {"kind": "general", "slot_id": 5, "names": ["plant-calendar"], "urls": ["https://github.com/demo/plant-calendar"]},
    {"kind": "domain", "slot_id": 5, "names": ["토양 계측기"], "urls": ["https://github.com/demo/soil-meter"]}]}


RATIOS = {"pots": {"new": 0.2, "base": 0.1}, "pots2": {"new": 0.3, "base": 0.3}}


@pytest.fixture
def unpack():
    return ev.unpack


@pytest.fixture
def world(db, people, call, web, tmp_path, monkeypatch):
    """견줄 두 판. 새 판은 덜 묻고, 더 많이 열되 조금씩 읽고, 더 잘 고른다(지시문을 본 가짜 모델이 그렇게 답함)."""
    home, tasks = tmp_path / "out" / "engines", tmp_path / "eval"

    def pack(commit, change=None):
        shutil.copytree(engine_home.REPO / "fogmap", home / commit / "fogmap", ignore=shutil.ignore_patterns("__pycache__"))
        recipe = home / commit / "fogmap" / "recipe.toml"
        recipe.write_text(change(recipe.read_text(encoding="utf-8")), encoding="utf-8") if change else recipe.unlink()
    pack(OLD)
    pack(NEW, lambda t: t.replace("max_questions = 5", "max_questions = 1").replace("read_tokens = 1200", "read_tokens = 200")
         .replace("open_per_slot = 4", "open_per_slot = 8").replace("judge = '''\n", f"judge = '''\n{BETTER}\n"))
    monkeypatch.setattr(engine_home, "HOME", home)
    monkeypatch.setattr(ev, "unpack", lambda commit, _: None)
    for name, body in (("tasks", TASK), ("answers", ANSWERS)):
        (tasks / name).mkdir(parents=True)
        (tasks / name / "pots.json").write_text(json.dumps(body), encoding="utf-8")
    for key, value in {"ENGINE_OUT": tmp_path / "out", "FOGMAP_EVAL_TASKS": tasks, "FOGMAP_EVAL_PRACTICE": "1", "FOGMAP_CI_TOKEN": "t"}.items():
        monkeypatch.setenv(key, str(value))

    seen = {}
    real = FakeProvider._complete

    def watch(self, task, system, *rest):
        seen["better"] = system.startswith(BETTER)
        return real(self, task, system, *rest)
    monkeypatch.setattr(FakeProvider, "_complete", watch)

    def judged(data):
        good = ("plant-calendar", "soil-meter") if seen["better"] else ("plant-calendar",)
        return {"candidates": [{"candidate_id": c["candidate_id"], "label": "use" if c["name"] in good else "irrelevant", "confidence": 0.9,
                                "picked": c["name"] in good, "reason": "까닭"} for c in data["candidates"]]}
    monkeypatch.setitem(REPLIES, "judge_candidates", judged)

    packed = {"eval_domains.txt": ["practice"], "engines.txt": [OLD, NEW]}
    monkeypatch.setattr(engine, "packed_lines", lambda name: packed[name])
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = '0.05' WHERE setting_key = 'gate.engine.min_gain'")
        t.run("UPDATE service_setting SET setting_value = '0.10' WHERE setting_key = 'gate.engine.missed_ask_max'")
        t.run("UPDATE service_setting SET setting_value = '1000' WHERE setting_key = 'crawl.min_interval_ms'")
        t.run("UPDATE engine_version SET version_label = %s WHERE kind = 'engine'", f"sd@{OLD}")
        first = service.champion_id(t, "engine")
    ci, ops, user = call(Principal("ci", 9, "operator")), call(people.operator), call(people.user)

    class Api:
        def call(self, method, path, body=None, **_):
            r = ci.request(method, path, json=body) if hasattr(ci, "request") else getattr(ci, method.lower())(path, *([body] if body else []))
            if r.status_code >= 400:
                raise ev.ApiError(f"{path} 가 {r.status_code}", r.status_code)
            return r.json()
    monkeypatch.setattr(ev, "Api", Api)

    class World:
        out, eval_dir, lists = tmp_path / "out", tasks, packed
        old = first

        def plan(self):
            """engines.txt 대신 시험의 목록으로."""
            now = Api().call("GET", "/ops/pipeline/engine-current")
            new = ev.candidate(packed["engines.txt"], now["versions"], now["version_label"])
            ev.save("plan.json", {"new": new, "base": now["version_label"].removeprefix("sd@"), "base_version_id": now["version_id"]})
            return new

        def evaluate(self):
            self.plan()
            assert [ev.main([s]) for s in ("run", "score", "report")] == [0, 0, 0]
            return ev.load("report.json")

        def shown(self):
            return next(v for v in ops.get("/ops/versions").json()["versions"] if v["version_label"] == f"sd@{NEW}")

        def act(self, action):
            return ops.post(f"/ops/versions/{self.shown()['engine_version_id']}/{action}", {"reason": "시험"})

        def measured(self, **values):
            path = tmp_path / "measured.json"
            path.write_text(json.dumps(values), encoding="utf-8")
            monkeypatch.setenv("FOGMAP_EVAL_MEASURED", str(path))

        def champion(self):
            with db.read() as t:
                return service.champion_id(t, "engine")

        def wait(self, minutes=10):
            ago = db.now() - timedelta(minutes=minutes)
            with db.tx() as t:
                t.run("UPDATE ops_notification SET created_at = %s", ago)
                t.run("UPDATE service_setting SET updated_at = %s WHERE setting_key = 'ops.promote_wait_minutes'", ago)

        def ask_questions(self):
            """새 조사 하나가 되묻는 수. 어느 판의 조사 방법인지 여기서 보인다."""
            return len(user.post("/cases", TASK["idea"]).json()["clarify"])

    return World()


def test_from_new_recipe_to_promotion_and_back(world, db):
    report = world.evaluate()
    assert (report["general_acc"], report["domain_acc"]) == (1.0, 1.0)
    assert (report["base"]["general_acc"], report["base"]["domain_acc"]) == (1.0, 0.0)
    assert (report["baseline"]["general_acc"], report["baseline_compared"]) == (0.0, True)
    assert report["asks_per_case"] == 2 < report["base"]["asks_per_case"] == 6  # 되묻기와 범위 확인
    assert 0 < report["usage_cost"] < report["base"]["usage_cost"] and "검색어" in report["process_scores"]
    # 범용 정답률이 같아 '더 나음'을 넘지 못한다: 탈락하고 지금 판이 그대로
    assert world.shown()["status"] == "failed" and world.shown()["gate"]["cells"]["general_acc"] == "fail"
    world.wait(60)
    assert not promote_watch.run_once() and world.champion() == world.old


@pytest.fixture
def clearly_better(world, monkeypatch):
    """지금 판이 범용도 놓치게 해 새 판이 모든 칸에서 낫게 한다."""
    answers = {**ANSWERS, "answers": [{**ANSWERS["answers"][0], "names": ["soil-meter"], "urls": []}, ANSWERS["answers"][1]]}
    for task_id in ("pots", "pots2"):  # 비율의 구간은 과제가 둘은 있어야 셀 수 있다
        for name, body in (("tasks", TASK), ("answers", answers)):
            (world.eval_dir / name / f"{task_id}.json").write_text(json.dumps({**body, "task_id": task_id}), encoding="utf-8")
    world.measured(understanding=RATIOS)
    return world


def test_new_version_passes_without_a_person_and_the_record_says_why(clearly_better):
    """다시 시킨 횟수를 기록에서 저절로 센다. 지금 판은 자리 5의 정답을 골라 오지 못했다."""
    report = clearly_better.evaluate()
    assert (report["redirects_per_case"], report["base"]["redirects_per_case"]) == (0, 1)
    assert clearly_better.shown()["status"] == "passed"


def test_unmeasured_is_held_then_measured_and_promoted_and_rolled_back(clearly_better, db, web, monkeypatch):
    world = clearly_better
    real = ev.research
    monkeypatch.setattr(ev, "research", lambda label, task: {k: v for k, v in real(label, task).items()
                                                             if k != "picked_slots" or not label.endswith(OLD)})
    world.evaluate()
    # 지금 판의 기록에 셀 칸이 없다. 나머지가 다 좋아도 보류(결정 033)
    cells = world.shown()["gate"]["cells"]
    assert world.shown()["status"] == "held" and [c for c, r in cells.items() if r != "pass"] == ["redirects_per_case"]
    world.wait(60)
    assert not promote_watch.run_once() and world.champion() == world.old

    world.measured(redirects_per_case={"new": 0.5, "base": 0.5}, understanding=RATIOS)
    number = world.shown()["engine_version_id"]
    world.evaluate()  # 보류한 판을 같은 이름으로 다시 잰다
    assert (world.shown()["status"], world.shown()["engine_version_id"]) == ("passed", number) and world.shown()["promote_at"]
    assert world.ask_questions() == 5  # 기다리는 동안에는 지금 판
    assert not promote_watch.run_once()
    world.wait(10)
    assert promote_watch.run_once() and world.champion() == number
    assert world.ask_questions() == 1  # 새 조사는 새 판의 방법으로
    assert world.act("rollback").status_code == 200 and world.champion() == world.old
    assert world.ask_questions() == 5  # 되돌리면 방법도 돌아온다
    assert world.plan() is None  # 되돌린 판은 다시 재지 않는다


def test_nothing_new_costs_nothing(world, monkeypatch):
    world.lists["engines.txt"] = [OLD]
    monkeypatch.setattr(ev, "research", lambda *_: pytest.fail("돌리면 안 됨"))
    world.evaluate_ran = world.plan()
    assert world.evaluate_ran is None and [ev.main([s]) for s in ("run", "score", "report")] == [0, 0, 0]
    assert not (world.out / "report.json").exists()


def test_missing_engine_files_stop_the_run(world, capsys):
    """꺼낸 파일이 없으면 저장소의 방법으로 같은 것 둘을 견주게 된다. 그 전에 멈춘다."""
    world.plan()
    shutil.rmtree(world.out / "engines" / NEW)
    assert ev.main(["run"]) == 1 and "plan 부터" in capsys.readouterr().err


def test_unpack_takes_the_package_of_that_commit(tmp_path, unpack):
    """진짜 git 으로: 지금 쓰는 판에는 recipe.toml 이 없고 옛 값이 쓰인다."""
    commit = engine.packed_lines("engines.txt")[0]
    unpack(commit, tmp_path)
    assert (tmp_path / commit / "fogmap" / "check.py").is_file() and not (tmp_path / commit / "fogmap" / "recipe.toml").exists()
    with pytest.raises(ev.Stop):
        unpack("main; rm -rf /", tmp_path)


def test_failed_run_is_not_measured(clearly_better, monkeypatch):
    """새 판이 조사를 끝내지 못하면 0점이 아니라 못 잼이다."""
    world, real = clearly_better, ev.research
    monkeypatch.setattr(ev, "research", lambda label, task: ev.failed("LlmError", 1, None) if label.endswith(NEW) else real(label, task))
    report = world.evaluate()
    assert report["general_acc"] is None and report["domains"][0]["acc"] is None and report["process_scores"] is None
    assert world.shown()["status"] == "held"


def test_practice_answers_are_not_reported(world, monkeypatch, capsys):
    world.plan()
    assert ev.main(["run"]) == 0 and ev.main(["score"]) == 0
    monkeypatch.delenv("FOGMAP_EVAL_PRACTICE")
    assert ev.main(["report"]) == 1 and ev.main(["run"]) == 1
    assert "연습용" in capsys.readouterr().err


def test_answers_stay_out_of_the_run(world, capsys):
    """돌리는 단계는 정답을 열지 않고, 어느 파일과 기록에도 우리가 고르지 못한 정답의 이름이 없다."""
    kept = (world.eval_dir / "answers" / "pots.json")
    text = kept.read_text(encoding="utf-8")
    world.plan()
    kept.unlink()
    assert ev.main(["run"]) == 0
    kept.write_text(text, encoding="utf-8")
    assert ev.main(["score"]) == 0
    assert "계측기" not in capsys.readouterr().out + "".join(p.read_text(encoding="utf-8") for p in world.out.glob("*.json"))


def test_the_service_database_is_untouched(world, db):
    before = one(db, "SELECT COUNT(*) FROM research_case")
    world.plan()
    ev.main(["run"])
    assert one(db, "SELECT COUNT(*) FROM research_case") == before == 0


# --- 세기 -------------------------------------------------------------------

def ran(who, picked=(), **more):
    return {"who": who, "task_id": "t", "domain": "d", "ok": True, "asks": 3, "skipped_scope": False, "tokens": 100, "cost_usd": 0.5,
            "picked": list(picked), "slots": [5], "picked_slots": [5], "process": dict.fromkeys("abcdef", 1), **more}


def count(new, base=None, baseline=None, by_hand=None):
    keys = {"t": [{"kind": "general", "slot_id": 5, "keys": {"a"}}, {"kind": "general", "slot_id": 9, "keys": {"b", "bee"}},
                  {"kind": "domain", "slot_id": 9, "keys": {"c"}}]}
    return ev.make_report({"new": NEW, "base": OLD, "base_version_id": 1}, [new, base or ran("base"), baseline or ran("baseline")], keys, by_hand or {})


def test_accuracy_counts_any_name_once():
    got = count(ran("new", ["b", "bee", "x"]))
    assert (got["general_acc"], got["domain_acc"], got["domains"][0]["acc"]) == (0.5, 0.0, 0.3333)


def test_missed_without_asking():
    assert count(ran("new", ["a"]))["missed_ask_rate"] == 0
    # 확인을 건너뛴 조사에서 볼 곳으로 잡지 않은 자리(9)의 정답 둘을 놓침
    assert count(ran("new", ["a"], skipped_scope=True))["missed_ask_rate"] == 0.6667
    assert count(ran("new", ["a", "b"], skipped_scope=True))["missed_ask_rate"] == 0.3333


def redirects(*runs, **more):
    got = count(*runs, **more)
    return got["redirects_per_case"], got["base"]["redirects_per_case"]


def test_redirects_are_slots_that_have_an_answer_but_ended_empty():
    """정답은 자리 5에 하나, 9에 둘. 자리마다 한 번이고, 무엇을 골랐는지는 정답률이 따로 본다."""
    assert redirects(ran("new", picked_slots=[5, 9]), ran("base", picked_slots=[5])) == (0, 1)
    assert redirects(ran("new", picked_slots=[]), ran("base", picked_slots=[1, 5, 9])) == (2, 0)
    # 정답 b 를 다른 자리(1)에서 먼저 모아 골랐으면 자리 9는 빈손이 아니다
    assert redirects(ran("new", ["b"], picked_slots=[1]), ran("base", ["x"], picked_slots=[1])) == (1, 2)


@pytest.mark.parametrize("base", [ran("base", picked_slots=None), {k: v for k, v in ran("base").items() if k != "picked_slots"},
                                  ran("base", ok=False)])
def test_uncountable_is_never_zero(base):
    """한쪽을 셀 수 없으면 두 칸 모두 비워 보류하게 한다."""
    assert redirects(ran("new"), base) == (None, None)


def test_hand_counts_replace_both_or_neither():
    assert redirects(ran("new"), by_hand={"redirects_per_case": {"new": 0.5, "base": 0.7}}) == (0.5, 0.7)
    assert redirects(ran("new"), by_hand={"redirects_per_case": {"new": 0.0}}) == (1, 1)  # 한쪽만 쟀으면 쓰지 않는다


@pytest.mark.parametrize("other", [None, 0.0])
def test_cost_uses_one_unit(other):
    """값을 모르거나 공짜인 모델이 섞이면 달러가 아니라 토큰으로 견준다."""
    assert count(ran("new"))["usage_cost"] == 0.5
    got = count(ran("new"), ran("base", cost_usd=other))
    assert (got["usage_cost"], got["base"]["usage_cost"], got["baseline"]["usage_cost"]) == (100, 100, 100)


def test_which_version_is_measured():
    versions = [{"version_label": "sd@one", "status": "promoted"}, {"version_label": "sd@two", "status": "failed"}, {"version_label": "sd@three", "status": "held"}]
    assert ev.candidate(["one", "two"], versions, "sd@one") is None
    assert ev.candidate(["one", "two", "three"], versions, "sd@one") == "three"
    assert ev.candidate(["one", "three", "four"], versions, "sd@one") == "four"


def test_practice_tasks_are_whole_and_never_enough():
    folder = SERVICE / "eval" / "practice"
    names = {p.name for p in (folder / "tasks").glob("*.json")}
    assert names and names == {p.name for p in (folder / "answers").glob("*.json")}
    for name in names:
        task, answers = (json.loads((folder / d / name).read_text(encoding="utf-8")) for d in ("tasks", "answers"))
        assert task["domain"] not in engine.packed_lines("eval_domains.txt")  # 연습 과제만으로는 승격할 수 없다
        assert "answers" not in task and {a["kind"] for a in answers["answers"]} == {"general", "domain"}


@pytest.mark.parametrize("given, want", [
    ({"t": {"new": 0.2, "base": 0.1}}, [{"task": "t", "new": 0.2, "base": 0.1}]),
    ({"t": {"new": 0.2}}, [{"task": "t", "new": 0.2, "base": None}]),       # 빈 값은 지어내지 않고 웹이 보류하게 한다
    ({"t": {"new": 0.2, "base": 0.1}, "u": {"new": 0.2, "base": 0.1}}, None),  # 돌리지 않은 과제가 섞임
    ({}, None), (None, None)])
def test_ratio_is_sent_only_when_every_task_is_measured(given, want):
    assert count(ran("new"), by_hand={"understanding": given})["understanding"] == want
