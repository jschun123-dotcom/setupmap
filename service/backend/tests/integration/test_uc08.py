"""UC_08 엔진 판 승격 관리 (quickstart Q14 ⑦ · Q15, data-model §4-2, FR-003·090~097). 보고와 기준 값은 모두 시험용 가짜다."""
from datetime import timedelta

import dbkit
import pytest

from fogmap_web import worker  # noqa: F401  (작업 루프가 이 모듈들을 함께 불러와도 물리지 않는지)
from fogmap_web.auth.policy import Principal
from fogmap_web.modules.m15_release import engine, metrics, service
from fogmap_web.worker import promote_watch

N = 900000000
CI = Principal("ci", 9, "operator")
DOMAINS = ["space", "bio", "trade"]


def ratios(*pairs):
    """과제마다의 이해 재료의 비율 (새 판, 앞 판)"""
    return [{"task": f"과제{i}", "new": new, "base": base} for i, (new, base) in enumerate(pairs, 1)]


CLEARLY_LOWER = ratios((0.10, 0.20), (0.12, 0.24), (0.05, 0.14), (0.20, 0.31))  # 차이 -10, -12, -9, -11: 평균 -10.5, 구간 -12.6~-8.4


def report(base_id, commit="new", **change):
    """모든 관문을 넘는 보고. 시험마다 한 칸만 바꾼다."""
    body = {"version_label": f"sd@{commit}", "code_commit": commit, "base_version_id": base_id, "general_acc": 0.80, "domain_acc": 0.75,
            "process_scores": "여섯 칸", "usage_cost": 1.0, "baseline_compared": True, "asks_per_case": 2.0,
            "redirects_per_case": 0.5, "missed_ask_rate": 0.05,
            "baseline": {"general_acc": 0.60, "domain_acc": 0.55, "usage_cost": 1.0},
            "base": {"general_acc": 0.70, "domain_acc": 0.65, "usage_cost": 1.0, "asks_per_case": 3.0, "redirects_per_case": 0.5},
            "domains": [{"domain": d, "acc": 0.75, "baseline_acc": 0.55, "base_acc": 0.65} for d in DOMAINS],
            "understanding": ratios((0.20, 0.18), (0.10, 0.12), (0.30, 0.25), (0.15, 0.15))}
    for key, value in change.items():
        if isinstance(value, dict):
            body[key] = {**body[key], **value}
        else:
            body[key] = value
    return body


def domain(i, **change):
    rows = report(0)["domains"]
    rows[i] = {**rows[i], **change}
    return rows


@pytest.fixture
def world(db, people, call, monkeypatch):
    packed = {"eval_domains.txt": list(DOMAINS), "engines.txt": ["new", "next"]}
    monkeypatch.setattr(engine, "packed_lines", lambda name: packed[name])
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = '0.05' WHERE setting_key = 'gate.engine.min_gain'")
        t.run("UPDATE service_setting SET setting_value = '0.10' WHERE setting_key = 'gate.engine.missed_ask_max'")
        base = service.champion_id(t, "engine")
        label = service.version(t, base)["version_label"].removeprefix("sd@")
    packed["engines.txt"].append(label)

    class World:
        ci, ops, first, lists = call(CI), call(people.operator), base, packed

        def add(self, **change):
            r = self.ci.post("/ops/pipeline/engine-report", report(change.pop("base_id", base), **change))
            assert r.status_code == 201, r.text
            return r.json()["engine_version_id"], r.json()["status"]

        def act(self, version, action):
            return self.ops.post(f"/ops/versions/{version}/{action}", {"reason": "시험"})

        def champion(self):
            with db.read() as t:
                return service.champion_id(t, "engine")

    return World()


FAIL = {
    "평균은 올랐는데 한 도메인만 직전 판보다 낮음": {"domains": domain(1, acc=0.64)},
    "가장 약한 도메인만 일반 AI 보다 낮음": {"domains": domain(2, acc=0.50, base_acc=0.45)},
    "사람 확인 횟수가 많음": {"asks_per_case": 3.1},
    "비용이 늚": {"usage_cost": 1.01},
    "다시 시킨 횟수가 늚": {"redirects_per_case": 0.51},
    "일반 AI 보다 낫지 않음": {"baseline": {"general_acc": 0.80}},
    "일반 AI 와 차이가 기준보다 작음": {"baseline": {"domain_acc": 0.71}},
    "직전 판보다 낫지 않음": {"base": {"domain_acc": 0.75}},
    "묻지 않은 실수가 기준을 넘음": {"missed_ask_rate": 0.11},
    "이해 재료의 비율이 분명히 내려감": {"understanding": CLEARLY_LOWER},
    "어긴 칸이 있으면 못 잰 칸이 있어도 탈락": {"usage_cost": 1.5, "missed_ask_rate": None},
}
HOLD = {
    "일반 AI 값이 빠짐": {"baseline": {"general_acc": None}},
    "일반 AI 와 견주지 않음": {"baseline_compared": False},
    "직전 판 값이 빠짐": {"base": {"asks_per_case": None}},
    "묻지 않은 실수를 못 잼": {"missed_ask_rate": None},
    "비용을 못 잼": {"usage_cost": None},
    "과정 칸을 못 잼": {"process_scores": None},
    "도메인이 하나 적음": {"domains": domain(0)[:2]},
    "도메인이 하나 많음": {"domains": [*domain(0), {"domain": "etc", "acc": 0.9, "baseline_acc": 0.1, "base_acc": 0.1}]},
    "도메인이 겹침": {"domains": [*domain(0), domain(0)[0]]},
    "도메인이 겹치고 하나 빠짐": {"domains": [*domain(0)[:2], domain(0)[0]]},
    "도메인이 빈 배열": {"domains": []},
    "도메인 값 하나가 빔": {"domains": domain(1, base_acc=None)},
    "비율을 보내지 않음": {"understanding": None},
    "비율이 빈 목록": {"understanding": []},
    "비율의 과제가 하나라 구간을 셀 수 없음": {"understanding": ratios((0.2, 0.1))},
    "비율의 값 하나가 빔": {"understanding": ratios((0.2, 0.1), (None, 0.1), (0.2, 0.1))},
    "비율의 과제가 겹침": {"understanding": ratios((0.2, 0.1), (0.3, 0.1)) + ratios((0.2, 0.1))},
}


@pytest.mark.parametrize("why, status", [*((w, "failed") for w in FAIL), *((w, "held") for w in HOLD)])
def test_versions_that_must_not_pass(world, db, why, status):
    version, got = world.add(**{**FAIL, **HOLD}[why])
    assert got == status
    r = world.act(version, "promote")
    assert r.status_code == 409 and r.json()["gate_id"] == {"failed": "G9", "held": "G8"}[status]
    assert world.champion() == world.first
    shown = next(v for v in world.ops.get("/ops/versions").json()["versions"] if v["engine_version_id"] == version)
    cells = set(shown["gate"]["cells"].values())
    assert ("fail" in cells) == (status == "failed") and shown["gate"]["reasons"] and shown["blocked"]["gate_id"] == r.json()["gate_id"]
    assert world.act(version, "remeasure").status_code == (200 if status == "held" else 409)


@pytest.mark.parametrize("asks", [3.0, 0])
def test_asking_as_often_as_the_last_version_is_enough(world, asks):
    """앞 판과 같게 물어도 다른 조건을 채우면 오른다. 이미 0번 묻는 판의 다음 판도(결정 090)."""
    version, status = world.add(asks_per_case=asks, base={"asks_per_case": asks})
    assert status == "passed" and world.act(version, "promote").status_code == 200 and world.champion() == version


@pytest.mark.parametrize("change", [{"base": {"general_acc": 0.80}}, {"missed_ask_rate": 0.11}])
def test_asking_as_often_does_not_excuse_the_other_gates(world, change):
    base = {"asks_per_case": 2.0, **change.get("base", {})}
    assert world.add(**{**change, "base": base})[1] == "failed"


def of(world, version):
    return next(v for v in world.ops.get("/ops/versions").json()["versions"] if v["engine_version_id"] == version)


@pytest.mark.parametrize("tasks, warned", [
    (ratios((0.10, 0.10), (0.20, 0.20)), False),                                   # 같음
    (ratios((0.12, 0.15), (0.20, 0.18), (0.10, 0.16), (0.15, 0.16)), False),       # 평균 -2
    (ratios((0.10, 0.30), (0.30, 0.20), (0.05, 0.15), (0.20, 0.20)), False),       # 평균 -5: 넘지는 않음
    (ratios((0.05, 0.30), (0.30, 0.20), (0.05, 0.15), (0.20, 0.20)), True),        # 평균 -6.25, 구간은 0에 걸침
    (ratios((0.30, 0.05), (0.40, 0.20)), False)])                                  # 올라감
def test_understanding_that_is_not_clearly_lower_passes(world, db, tasks, warned):
    """가릴 수 없으면 통과. 5%포인트 넘게 내려갔을 때만 경고를 적고, 경고는 승격을 막지 않는다(결정 111)."""
    version, status = world.add(understanding=tasks)
    shown = of(world, version)
    assert status == "passed" and shown["gate"]["cells"]["understanding"] == "pass"
    assert [("경고" in r, "이해 재료의 비율" in r) for r in shown["gate"]["reasons"]] == [(True, True)] * warned
    with db.read() as t:
        assert ("경고" in t.scalar("SELECT message FROM ops_notification WHERE engine_version_id = %s AND kind = 'promote_ready'", version)) == warned
    assert world.act(version, "promote").status_code == 200


def test_understanding_interval_is_counted_from_the_numbers(world):
    """차이 -10, -12, -9, -11(%포인트): 평균 -10.5, 표준편차 1.291, 자유도 3의 t 3.182, 반폭 2.054."""
    shown = of(world, world.add(understanding=CLEARLY_LOWER)[0])
    got = shown["scorecard"]["understanding"]
    assert got["diff"] == pytest.approx({"mean": -0.105, "lo": -0.12554, "hi": -0.08446}, abs=1e-5)
    assert (got["new"], got["base"]) == pytest.approx((0.1175, 0.2225)) and shown["gate"]["cells"]["understanding"] == "fail"


@pytest.mark.parametrize("bad", [ratios((1.2, 0.1), (0.2, 0.1)), ratios((-0.1, 0.1), (0.2, 0.1)), ratios(("0.2", 0.1), (0.2, 0.1)),
                                 ratios((True, 0.1), (0.2, 0.1)), [{"task": "가", "new": 0.2}], [{"new": 0.2, "base": 0.1}], {"new": 0.2, "base": 0.1}, "pass"])
def test_misshapen_understanding_is_sent_back(world, bad):
    body = {**report(world.first), "understanding": bad}
    assert world.ci.post("/ops/pipeline/engine-report", body).status_code == 422
    assert world.champion() == world.first and len(world.ops.get("/ops/versions").json()["versions"]) == 1


def test_a_report_without_the_ratio_is_held_then_measured(world):
    """새 코드가 받은 보고에 칸이 없으면 옛 기록이 아니라 못 잰 것이다. 다시 재면 풀린다."""
    body = report(world.first)
    del body["understanding"]
    r = world.ci.post("/ops/pipeline/engine-report", body)
    assert r.json()["status"] == "held" and of(world, r.json()["engine_version_id"])["gate"]["reasons"] == ["이해 재료의 비율: 못 잼"]
    assert world.add() == (r.json()["engine_version_id"], "passed")


def old_code_scores(db, version):
    """이 표를 모르는 옛 코드의 save 가 하던 그대로: 채점표 둘을 지우고 같은 값으로 다시 쓴 뒤 뷰를 본다. 채점한 때도 같은 초다."""
    with db.tx() as t:
        rows = {name: t.one(f"SELECT * FROM {name} WHERE engine_version_id = %s", version) for name in ("scorecard", "scorecard_extra")}
        for name in ("scorecard_extra", "scorecard"):
            t.run(f"DELETE FROM {name} WHERE engine_version_id = %s", version)
        for name, row in rows.items():
            t.insert(name, **row)
        return t.scalar("SELECT hold_reason FROM v_gate_g8_live WHERE engine_version_id = %s", version)


def test_versions_scored_before_the_condition_skip_it(world, db):
    """조건을 들이기 전의 기록(0042 가 표시한 줄)만 이 조건을 건너뛰고 그대로 오른다(결정 111)."""
    version, _ = world.add()
    with db.tx() as t:
        t.run("UPDATE scorecard_understanding SET tasks_json = NULL WHERE engine_version_id = %s", version)
    shown = of(world, version)
    assert shown["gate"]["cells"]["understanding"] == "not_applicable" and shown["gate"]["reasons"] == [] and shown["scorecard"]["understanding"] is None
    assert world.act(version, "promote").status_code == 200


@pytest.mark.parametrize("before", [ratios((0.3, 0.1), (0.3, 0.1)), "old"])
def test_a_new_score_by_the_old_code_is_held(world, db, before):
    """섞여 도는 동안 옛 코드가 새 보고를 받으면 비율이 없다. 앞의 비율도, 옛 기록이라는 표시도 이어받지 못하고 보류다. 같은 초여도."""
    version, _ = world.add(**({} if before == "old" else {"understanding": before}))
    if before == "old":
        with db.tx() as t:
            t.run("UPDATE scorecard_understanding SET tasks_json = NULL WHERE engine_version_id = %s", version)
    assert old_code_scores(db, version) == "not_measured"  # 옛 코드도 이 답을 보고 보류로 적는다
    shown = of(world, version)
    assert shown["gate"]["cells"]["understanding"] == "not_measured" and shown["scorecard"]["understanding"] is None
    assert shown["promote_at"] is None and world.act(version, "promote").json()["gate_id"] == "G8" and world.champion() == world.first


def old_pod_starts(db, monkeypatch, knows_the_number):
    """옛 이미지의 파드가 다시 떠 db/apply.py 를 돌린다. 옛 뷰는 비율의 표를 보지 않고, 0.1.25 까지의 코드는 뷰의 판 번호도 모른다."""
    apply = dbkit.dbapply
    with monkeypatch.context() as old, db.tx() as t:
        old.setattr(apply, "VIEW_VERSION", apply.VIEW_VERSION - 1)
        if not knows_the_number:
            old.setattr(apply, "_views_are_newer", lambda *_: False)
            old.setattr(apply, "_note_view_version", lambda *_: None)
        if t.kind == "mariadb":
            apply.init_mariadb_session(t._conn.cursor())
        apply.apply(t._conn, t.kind, rename=lambda sql: t.database.rename(
            "\n".join(line for line in sql.splitlines() if "su.engine_version_id" not in line)))


@pytest.mark.parametrize("starts", [1, 2])
def test_an_old_pod_that_knows_the_number_keeps_the_condition(world, db, monkeypatch, starts):
    """뷰의 판이 낮은 코드는 다시 떠도 뷰를 건드리지 않아, 옛 코드가 받은 비율 없는 보고도 보류다(결정 117)."""
    version, _ = world.add()
    for _ in range(starts):
        old_pod_starts(db, monkeypatch, knows_the_number=True)
    assert old_code_scores(db, version) == "not_measured"
    with db.tx() as t:
        service.settle(t, version, "sd@new", "held", False)
    assert world.act(version, "promote").json()["gate_id"] == "G8"
    later(db, 60)
    assert not promote_watch.run_once() and world.champion() == world.first


def test_a_pass_written_by_the_old_code_becomes_held(world, db, monkeypatch):
    """옛 파드가 다시 떠 뷰를 옛것으로 되돌리고 비율 없는 보고를 통과로 적었어도, 바로 올리기도 기다린 뒤의 승격도 막고 보류로 고쳐 다시 잴 수 있게 한다."""
    version, _ = world.add()
    old_pod_starts(db, monkeypatch, knows_the_number=False)
    assert old_code_scores(db, version) is None  # 옛 뷰는 보류할 까닭을 보지 못한다. 옛 코드는 통과로 적는다
    with db.tx() as t:
        service.settle(t, version, "sd@new", "passed", False)
    assert world.act(version, "promote").json()["gate_id"] == "G8" and world.champion() == world.first
    later(db, 60)
    assert not promote_watch.run_once() and world.champion() == world.first and of(world, version)["status"] == "held"
    assert world.act(version, "promote").status_code == 409 and world.champion() == world.first
    assert world.add() == (version, "passed")


@pytest.mark.parametrize("key", ["gate.engine.min_gain", "gate.engine.missed_ask_max"])
def test_blank_setting_holds(world, db, key):
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = NULL WHERE setting_key = %s", key)
    assert world.add()[1] == "held"


def test_blank_domain_list_holds(world):
    world.lists["eval_domains.txt"] = []
    assert world.add()[1] == "held"
    assert world.add(commit="next", domains=[])[1] == "held"


def test_register_promote_roll_back(world, db):
    with db.tx() as t:  # 진행 중인 조사 하나
        t.insert("research_case", case_id=1, channel="web", owner_user_id=1, idea_text="구상", status="researching", irreversible=False,
                 engine_version_id=world.first, created_at=db.now())
    version, status = world.add()
    assert status == "passed" and world.champion() == world.first
    assert [n["kind"] for n in world.ops.get("/ops/notifications").json()] == ["promote_ready"]
    r = world.act(version, "promote")
    assert r.status_code == 200 and r.json()["status"] == "promoted" and world.champion() == version
    assert world.act(version, "stop").status_code == 409  # 쓰는 판은 되돌리기로
    r = world.act(version, "rollback")
    assert r.status_code == 200 and world.champion() == world.first
    assert world.act(world.first, "rollback").status_code == 409  # 더 돌아갈 판이 없음
    assert world.act(version, "promote").status_code == 409  # 되돌린 판은 다시 오르지 않음
    with db.read() as t:
        assert [(a["action_kind"], a["actor_user_id"]) for a in t.all(
            "SELECT * FROM ops_action WHERE engine_version_id = %s ORDER BY action_id", version)] == [("promote", 9), ("manual_rollback", 9)]
        assert t.scalar("SELECT engine_version_id FROM research_case WHERE case_id = 1") == world.first
        assert t.scalar("SELECT status FROM engine_version WHERE engine_version_id = %s", world.first) == "promoted"


def test_base_changed_or_not_packed(world):
    first, _ = world.add()
    second, _ = world.add(commit="next")
    assert world.act(first, "promote").status_code == 200
    assert world.act(second, "promote").status_code == 409  # 견준 판이 더는 현행이 아님
    third, _ = world.add(commit="unpacked", base_id=first)
    r = world.act(third, "promote")
    assert r.status_code == 409 and "웹을 먼저 배포" in r.json()["message"]


def test_approval_then_promote(world):
    version, status = world.add(irreversible=True)
    assert status == "awaiting_approval" and world.act(version, "promote").json()["gate_id"] == "G4"
    waiting = world.ops.get("/ops/approvals").json()
    world.ops.post(f"/ops/approvals/{waiting[0]['approval_id']}", {"decision": "approved"})
    assert world.act(version, "promote").status_code == 200


def test_report_twice_or_misnamed(world, db):
    world.add()
    assert world.ci.post("/ops/pipeline/engine-report", report(world.first)).status_code == 409
    assert world.ci.post("/ops/pipeline/engine-report", report(world.first, commit="b", version_label="sd@c")).status_code == 422
    assert world.ci.post("/ops/pipeline/engine-report", report(987654, commit="b")).status_code == 404
    assert world.ci.post("/ops/pipeline/engine-report", report(world.first, commit="b", general_acc=1.5)).status_code == 422


def test_real_files_are_found():
    assert engine.packed_lines("eval_domains.txt") == DOMAINS
    assert engine.packed_lines("engines.txt")[0] == "eeb1672f180df6ffea507424cf3d8ed439e74be2"
    assert engine.packed_lines("nope.txt") == []


# ── 화면에 보일 것들

@pytest.fixture
def ops(demo, call):
    return call(Principal("session", N + 2, "operator"))


def test_console_shows_engine_scorecards(ops):
    by = {v["version_label"]: v for v in ops.get("/ops/versions").json()["versions"]}
    failed, held = by["demo-engine-1"], by["demo-engine-2"]
    assert failed["gate"]["cells"]["domains"] == "fail" and held["gate"]["cells"]["missed_ask_rate"] == "not_measured"
    assert failed["gate"]["cells"]["understanding"] == held["gate"]["cells"]["understanding"] == "not_applicable"  # 비율 칸이 생기기 전의 기록
    assert failed["scorecard"]["asks_per_case"] == 2.1 and failed["scorecard"]["domains_total"] == 2


def test_releases_and_notifications(ops):
    rows = ops.get("/ops/releases").json()
    assert [(r["release_name"], r["deployed"]) for r in rows] == [("demo-judge-3", False), ("demo-judge-2", False), ("demo-judge-1", False)]
    assert all({"code_commit", "data_hash", "mlflow_run_id", "model_version", "seed", "lib_versions", "version_label"} <= r.keys() for r in rows)
    assert [n["kind"] for n in ops.get("/ops/notifications").json()] == ["approval_wait", "held", "failed"]


def test_metrics(demo, ops):
    with demo.tx() as t:
        service.set_champion(t, "judge_model", N + 3)
        t.insert("judge_call_stat", window_start=demo.now(), kind="rank", engine_version_id=N + 3, attempts=40, attempt_failures=3, request_failures=1)
    metrics.Timing.seen = {}
    ops.get("/ops/versions")
    got = ops.get("/ops/metrics").json()
    assert got["judge"]["attempts"] == 40 and got["judge"]["attempt_failure_rate"] == 0.075
    web = got["response_time"]["entries"]["web"]
    assert web["count"] == 1 and web["failed"] == 0 and 0 < web["avg_s"] <= web["max_s"] and got["response_time"]["entries"]["mcp"] is None
    assert got["human_tally"][-1]["confirms"] == 10 and got["human_tally"][-1]["clarifies"] == 2


def test_accounts(ops, call, demo):
    rows = {r["user_id"] - N: r for r in ops.get("/admin/users").json()}
    assert rows[1]["orgs"] == [{"org_id": N + 1, "org_name": "푸른마을 만들기 모임", "member_role": "admin"}] and rows[2]["orgs"] == []
    made = ops.post("/admin/users", {"login_id": "Duri", "display_name": "두리", "user_role": "user"})
    assert made.status_code == 201 and made.json()["login_id"] == "duri"
    c = call(None)
    assert c.post("/auth/login", {"login_id": "duri", "password": made.json()["temp_password"]}).status_code == 204
    assert made.json()["temp_password"] not in ops.get("/admin/users").text
    assert ops.post("/admin/users", {"login_id": "duri", "display_name": "x", "user_role": "user"}).status_code == 409
    with demo.read() as t:
        assert t.all("SELECT actor_user_id, target_id FROM admin_audit WHERE action_kind = 'issue_user'") == \
            [{"actor_user_id": N + 2, "target_id": str(made.json()["user_id"])}]


# --- 저절로 승격 (결정 068) ---------------------------------------------------

def later(db, minutes):
    ago = db.now() - timedelta(minutes=minutes)
    with db.tx() as t:
        t.run("UPDATE ops_notification SET created_at = %s", ago)
        t.run("UPDATE service_setting SET updated_at = %s WHERE setting_key = 'ops.promote_wait_minutes'", ago)


def test_engine_goes_up_after_the_wait(world, db):
    version, _ = world.add()
    assert not promote_watch.run_once() and world.champion() == world.first
    shown = next(v for v in world.ops.get("/ops/versions").json()["versions"] if v["engine_version_id"] == version)
    assert shown["promote_at"]
    later(db, 10)
    assert promote_watch.run_once() and world.champion() == version
    assert not promote_watch.run_once()
    with db.read() as t:
        assert [(a["action_kind"], a["actor_user_id"]) for a in t.all("SELECT * FROM ops_action WHERE engine_version_id = %s", version)] \
            == [("promote", None)]
    assert world.act(version, "rollback").status_code == 200 and world.champion() == world.first
    later(db, 60)
    assert not promote_watch.run_once() and world.champion() == world.first  # 되돌린 판은 저절로 다시 오르지 않음


@pytest.mark.parametrize("change, stop", [({}, True), ({"missed_ask_rate": None}, False), ({"irreversible": True}, False),
                                          ({"commit": "unpacked"}, False)])
def test_engine_that_must_stay_down(world, db, change, stop):
    """멈춤, 재지 못함, 승인 대기, 배포된 웹에 없는 판."""
    version, _ = world.add(**change)
    if stop:
        assert world.act(version, "stop").status_code == 200
    later(db, 60)
    assert not promote_watch.run_once() and world.champion() == world.first


def test_old_passed_version_waits_from_the_day_this_arrives(world, db):
    version, _ = world.add()
    with db.tx() as t:  # 이 기능이 생기기 오래 전에 통과해 둔 판
        t.run("UPDATE ops_notification SET created_at = %s", db.now() - timedelta(days=9))
    assert not promote_watch.run_once() and world.champion() == world.first
