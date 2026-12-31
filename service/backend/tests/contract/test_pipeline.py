"""판정 모델 기록·배포·되돌리기 (openapi /ops/pipeline, /ops/versions, quickstart Q14 ①~⑥·⑧~⑩, FR-090~096)."""
import hashlib
import importlib
import json
import pathlib
import random
import sys
from datetime import timedelta

import pytest
import yaml

from fogmap_web.auth.policy import Principal
from fogmap_web.modules.m14_scoring import judge_gate
from fogmap_web.modules.m15_release import service

CI = Principal("ci", 9, "operator")
CELLS = {k: "pass" for k in ("random", "recall", "champion", "domain_values", "domain_champion", "p95", "memory",
                             "image", "train_seconds", "leak", "slices", "rank200", "unseen")}
JUDGE = pathlib.Path(__file__).parents[3] / "judge"
DEVSET = "80dda6fdc432a5f747d0d49f4958f75649ec0e402ae761c9a112544305a8df19"
GATE_R1, GATE_R3, GATE_R6 = ("51d4b8c128ad6ed398070e986f09df858ec82ffe4be268d7ca87f68c907c3642", "9b8d63e5c1be5f3d876f4cbfe2a48a86883b839e54d1c456ca8a66db4bf60daa",
                             "8644ac9d04c3c02dff7420fe78c4f004cf243bee479ec382a6cfb91affda14ac")
OLD_GATES = {"0.1.3": GATE_R1, "0.1.4": GATE_R1, "0.1.5": GATE_R3, "0.1.6": GATE_R3, "0.1.7": GATE_R3, "0.1.8": GATE_R3, "0.1.9": GATE_R3}
DOMAINS, KINDS = ("space", "bio", "traffic", "language", "medical"), ("task", "package", "method")


def part(state="pass", mean=0.01, lo=-0.05, hi=0.07):
    return {"questions": 101, "groups": 69, "recall": 0.4, "lo": 0.34, "hi": 0.46, "champion_recall": 0.4 - mean, "state": state,
            "diff": {"mean": mean, "lo": lo, "hi": hi}}


def with_parts(first=False, **bio):
    """R6 부터의 보고에 드는 여덟 부분과 후보 200개의 p95. first: 견줄 판이 없는 첫 판"""
    def one(**change):
        return {k: v for k, v in part(**change).items() if k not in ("diff", "champion_recall")} | {"state": "not_applicable"} if first else part(**change)
    return {"slices": {"domain": {d: one(**bio) if d == "bio" else one() for d in DOMAINS}, "kind": {k: one() for k in KINDS}},
            "slice_interval": 0.994, "rank200_p95_ms": 549.0}


def unseen(mean=0.01, lo=-0.02, hi=0.04, **change):
    """처음 보는 분야(이슈 #608): 모은 값과 도메인마다의 값"""
    one = {"questions": 300, "groups": 200, "recall": 0.5, "champion_recall": 0.49, "diff": {"mean": 0.01, "lo": -0.05, "hi": 0.07}}
    return {**one, "questions": 1500, "groups": 1000, "diff": {"mean": mean, "lo": lo, "hi": hi}, "domains": {d: dict(one) for d in DOMAINS}, "kinds": {k: {**one, "questions": n} for k, n in (("task", 1000), ("package", 300), ("method", 200), ("tools_and_methods", 500))}, **change}


def domain_values(**change):
    """도메인마다의 놓침과 구간"""
    return {d: {"miss10": 0.08, "lo": 0.04, "hi": 0.13, "groups": 69} for d in DOMAINS} | change


def body(label, base=None, kind=None, **change):
    kind = kind or ("baseline" if base is None else "data")
    cells = dict(CELLS)
    if kind == "baseline":
        cells |= {"champion": "not_applicable", "domain_champion": "not_applicable", "slices": "not_applicable", "unseen": "not_applicable"}
    if kind in ("code", "redeploy", "incident"):
        cells |= {"train_seconds": "not_applicable", "unseen": "not_applicable"}
    report = {"cells": cells, "reasons": [], "model_version": f"m-{label}", "seed": 0, "lib_versions": {"numpy": "2"},
              "miss10": 0.09, "miss10_lo": 0.05, "miss10_hi": 0.14, "random_miss10": 0.54, "random_lo": 0.48,
              "random_hi": 0.60, "domain_json": domain_values(), "p95_ms": 38.0,
              "simple_diff": {"mean": -0.45, "lo": -0.5, "hi": -0.4}, "train_seconds": None if cells["train_seconds"] == "not_applicable" else 22.2,
              "memory_mb": 300.0, "image_mb": 470.0, "leak_overlap": 0, **with_parts(first=kind == "baseline")}
    if cells["unseen"] == "pass":
        report |= {"unseen": unseen(), "unseen_margin": 0.03}
    if base is not None:
        report |= {"champion_miss10": 0.09, "champion_lo": 0.05, "champion_hi": 0.14}  # 견준 판이 남긴 값과 같음
    report |= change.pop("report", {})
    return {"version_label": label, "change_kind": kind, "base_version_id": base, "base_image_id": "sha256:base",
            "code_commit": f"commit-{label}", "data_hash": "data1", "devset_sha": DEVSET, "gate_spec_sha": OLD_GATES.get(label.removeprefix("judge@"), GATE_R6),
            "mlflow_run_id": f"run-{label}", "model_sha256": f"sha-{label}", "stage_reached": "done", "exit_code": 0,
            "image_tag": f"fogmap-judge:{label}", "report": report, **change}


class Pipeline:
    def __init__(self, db, people, call):
        self.db, self.ci, self.ops = db, call(CI), call(people.operator)

    def report(self, label, base=None, **change):
        r = self.ci.post("/ops/pipeline/report", body(label, base, **change))
        assert r.status_code == 201, r.text
        return r.json()["engine_version_id"]

    def act(self, version, action):
        return self.ops.post(f"/ops/versions/{version}/{action}", {"reason": "시험"})

    def step(self, version, name, **json):
        return self.ci.post(f"/ops/pipeline/versions/{version}/{name}", json)

    def begin(self, version, mode="release"):
        r = self.step(version, "begin", mode=mode)
        assert r.status_code == 200, r.text
        return r.json()

    def promoted(self, version, lock, alias):
        return self.step(version, "promoted", lock_holder=lock["lock_holder"], mlflow_alias_version=alias)

    def finish(self, version, lock, alias, label):
        return self.step(version, "finish", lock_holder=lock["lock_holder"], image_tag=f"fogmap-judge:{label}",
                         mlflow_alias_version=alias, previous_image_tag=lock["previous"]["image_tag"])

    def rolled_back(self, version, lock, step="verify"):
        return self.step(version, "rolled-back", lock_holder=lock["lock_holder"], failed_step=step)

    def deploy(self, label, base=None, alias="1", **change):
        version = self.report(label, base, **change)
        assert self.act(version, "promote").status_code == 200
        lock = self.begin(version)
        assert self.promoted(version, lock, alias).status_code == 200
        assert self.finish(version, lock, alias, label).status_code == 200
        return version

    def status(self, version):
        with self.db.read() as t:
            return t.scalar("SELECT status FROM engine_version WHERE engine_version_id = %s", version)

    def champion(self):
        with self.db.read() as t:
            return service.champion_id(t, "judge_model")

    def kill(self):
        """작업이 죽어 잠금이 만료된 때."""
        with self.db.tx() as t:
            t.run("UPDATE ops_lock SET expires_at = %s", self.db.now() - timedelta(seconds=1))

    def tick(self, seconds=5):
        """앞의 배포가 끝난 지 조금 지난 때."""
        with self.db.tx() as t:
            t.run("UPDATE ops_lock SET last_finished_at = %s", self.db.now() - timedelta(seconds=seconds))

    def kinds(self, table, column, version):
        with self.db.read() as t:
            key = {"ops_action": "action_id", "ops_notification": "note_id"}[table]
            return [r[column] for r in t.all(f"SELECT {column} FROM {table} WHERE engine_version_id = %s ORDER BY {key}", version)]


@pytest.fixture
def p(db, people, call):
    return Pipeline(db, people, call)


def test_first_release_from_nothing_to_deployed(p):
    empty = p.ci.get("/ops/pipeline/current").json()
    assert empty.pop("web_used") == {"labels": [], "names": []}
    assert set(empty.values()) == {None}
    version = p.report("1")
    lockless = p.step(version, "begin", mode="release")
    assert lockless.status_code == 409  # ② [승격 진행] 없이 release
    p.act(version, "promote")
    lock = p.begin(version)
    assert lock["previous"] == {"version_id": None, "image_tag": None, "alias_version": None}
    assert p.champion() is None
    p.promoted(version, lock, "7")
    assert p.champion() == version
    assert p.finish(version, lock, "7", "1").json()["deployed"] is True
    now = p.ci.get("/ops/pipeline/current").json()
    assert (now["version_id"], now["code_commit"], now["image_tag"], now["model_version"], now["expired_lock_version_id"]) == \
        (version, "commit-1", "fogmap-judge:1", "m-1", None)
    assert now["eval_report"]["domain_json"]["bio"]["miss10"] == 0.08
    second = p.report("2", version)
    p.act(second, "promote")
    assert p.begin(second)["previous"] == {"version_id": version, "image_tag": "fogmap-judge:1", "alias_version": "7"}


@pytest.mark.parametrize("change, status", [
    ({"report": {"p95_ms": None, "cells": {**CELLS, "p95": "not_measured", "champion": "not_applicable", "domain_champion": "not_applicable"}},
      "exit_code": 2, "stage_reached": "evaluate"}, "held"),
    ({"report": {"p95_ms": None}}, "held"),  # 끝 코드 0 이어도 빈 칸이 있으면 보류
    ({"report": {"cells": {"random": "pass"}}}, "held"),
    ({"report": {"cells": {**CELLS, "recall": "fail"}}, "exit_code": 1, "stage_reached": "evaluate"}, "failed"),
    ({"report": {"cells": {**CELLS, "recall": "fail", "p95": "not_measured"}, "p95_ms": None}, "exit_code": 2}, "failed"),
    ({"report": {"leak_overlap": 1, "cells": {}}, "exit_code": 1, "stage_reached": "train"}, "failed"),
    ({"report": {"miss10": 0.54}}, "failed"),  # 칸은 pass 인데 단순 규칙보다 낫지 않음
    ({"report": {"miss10_hi": 0.50}}, "passed"),  # 두 구간이 겹쳐도 ①은 짝지은 차이로 정함(결정 065)
    ({"exit_code": 1, "stage_reached": "smoke"}, "failed"),
    ({"exit_code": 2, "stage_reached": "train", "report": {"cells": {}}}, "held"),
    ({"irreversible": True}, "awaiting_approval"),
    ({}, "passed"),
])
def test_verdict(p, change, status):
    if change.get("exit_code"):
        change = {**change, "report": {**change.get("report", {}), "reasons": ["까닭"]}}
    if change.get("report", {}).get("cells") and status != "held":
        change["report"]["cells"] |= {"champion": "not_applicable", "domain_champion": "not_applicable"}
    if not {"miss10", "miss10_hi"} & set(change.get("report", {})) and change.get("report") and not change.get("exit_code"):
        change["report"]["reasons"] = ["까닭"]
    version = p.report("1", **change)
    assert p.status(version) == status
    if status != "passed":
        r = p.act(version, "promote")
        assert r.status_code == 409 and r.json()["gate_id"] == {"held": "G8", "failed": "G9", "awaiting_approval": "G4"}[status]
        assert p.step(version, "begin", mode="release").status_code == 409
    assert p.champion() is None


@pytest.mark.parametrize("change", [
    {"exit_code": 1}, {"image_tag": None}, {"model_sha256": None}, {"mlflow_run_id": None}, {"base_version_id": 1},
    {"change_kind": "code"}, {"stage_reached": "evaluate", "exit_code": 1, "report": {"cells": None, "reasons": ["x"]}},
])
def test_incomplete_report_is_sent_back(p, change):
    r = p.ci.post("/ops/pipeline/report", body("1", **change))
    assert r.status_code == 422
    with p.db.read() as t:
        assert t.scalar("SELECT COUNT(*) FROM engine_version WHERE kind = 'judge_model'") == 0


def test_parts_are_shown_and_old_values_stay(p):
    """결정 100: 부분마다의 값은 새 칸에만. 있던 도메인 값(다음 판이 견줄 값)에는 섞이지 않고, 재지 않은 판은 null"""
    old = p.deploy("0.1.7", report=dict.fromkeys(PART_KEYS))
    new = p.report("0.1.10", old, report=with_parts(state="warn", mean=-0.046, lo=-0.12, hi=0.03) | {"warnings": ["bio"], "reasons": ["경고: bio"]})
    assert p.status(new) == "passed"  # 경고는 판정을 바꾸지 않음
    shown = {v["engine_version_id"]: v["gate"] for v in p.ops.get("/ops/versions").json()["versions"] if v["kind"] == "judge_model"}
    assert shown[old]["parts"] is None and shown[new]["domains"] == domain_values()
    got = shown[new]["parts"]
    assert (got["interval"], got["rank200_p95_ms"], [(r["part"], r["name"], r["state"]) for r in got["rows"]]) == \
        (0.994, 549.0, [("domain", d, "warn" if d == "bio" else "pass") for d in DOMAINS] + [("kind", k, "pass") for k in KINDS])
    assert got["rows"][1]["diff"] == {"mean": -0.046, "lo": -0.12, "hi": 0.03} and got["rows"][1]["questions"] == 101
    with p.db.read() as t:
        assert "내려간 부분 1개(경고)" in t.scalar("SELECT message FROM ops_notification WHERE engine_version_id = %s AND kind = 'promote_ready'", new)
    p.act(new, "promote")
    lock = p.begin(new)
    p.promoted(new, lock, "2")
    p.finish(new, lock, "2", "2")
    assert set(p.ci.get("/ops/pipeline/current").json()["eval_report"]["domain_json"]) == set(DOMAINS)


def test_a_part_that_clearly_fell_fails_even_if_the_cell_says_pass(p):
    old = p.deploy("1")
    assert p.status(p.report("2", old, report=with_parts(mean=-0.1, lo=-0.2, hi=-0.01))) == "failed"
    assert p.status(p.report("3", old, report=with_parts(state="warn", mean=-0.1, lo=-0.2, hi=0.0))) == "passed"  # 0에 닿으면 통째로 아래가 아님


PART_KEYS = ("slices", "slice_interval", "rank200_p95_ms")


def broken(change):
    """온전한 보고에서 한 군데만 바꿈"""
    report = with_parts()
    change(report)
    return report


def drop_part(where, name):
    return lambda r: r["slices"][where].pop(name)


def put(where, name, **new):
    return lambda r: r["slices"][where][name].update(new)


MISSING = {
    "부분 없음": lambda r: r.update(slices=None), "p95 없음": lambda r: r.update(rank200_p95_ms=None), "구간 없음": lambda r: r.update(slice_interval=None),
    "종류 없음": lambda r: r["slices"].pop("kind"), "일곱(도메인)": drop_part("domain", "medical"), "일곱(종류)": drop_part("kind", "method"),
    "견준 차이 없음": put("kind", "task", diff=None), "차이의 끝 없음": put("kind", "task", diff={"mean": 0.0, "lo": -0.1}),
    "현행 판의 값 없음": put("domain", "bio", champion_recall=None), "recall 없음": put("domain", "bio", recall=None), "문제 수 없음": put("domain", "bio", questions=None),
}
WRONG = {
    "부분이 글": lambda r: r.update(slices="글"), "도메인이 목록": lambda r: r["slices"].update(domain=[]), "부분 하나가 수": lambda r: r["slices"]["domain"].update(bio=3),
    "여덟이지만 모르는 이름": lambda r: r["slices"]["kind"].update(other=r["slices"]["kind"].pop("method")), "아홉": lambda r: r["slices"]["kind"].update(other=part()),
    "모르는 상태": put("kind", "task", state="모름"), "못 잰 상태": put("kind", "task", state="not_measured"), "견줄 판이 있는데 해당 없음": put("kind", "task", state="not_applicable"),
    "recall 이 1 넘음": put("domain", "bio", recall=40.0), "recall 이 글": put("domain", "bio", recall="0.4"), "recall 이 참거짓": put("domain", "bio", recall=True),
    "구간이 뒤집힘": put("domain", "bio", lo=0.5, hi=0.4), "차이의 구간이 뒤집힘": put("kind", "task", diff={"mean": 0.0, "lo": 0.1, "hi": 0.05}),
    "문제 0개": put("domain", "bio", questions=0, groups=0), "그룹이 문제보다 많음": put("domain", "bio", groups=102), "문제 수가 소수": put("domain", "bio", questions=100.5),
    "95% 구간": lambda r: r.update(slice_interval=0.95), "조금 넓은 구간": lambda r: r.update(slice_interval=0.995), "아주 넓은 구간": lambda r: r.update(slice_interval=0.9999),
    "p95 가 글": lambda r: r.update(rank200_p95_ms="549"), "p95 가 0": lambda r: r.update(rank200_p95_ms=0), "구간이 1 넘음": lambda r: r.update(slice_interval=99.4),
}


@pytest.mark.parametrize("change", [*MISSING.values(), *WRONG.values()], ids=[*MISSING, *WRONG])
def test_a_pass_without_all_eight_parts_and_the_200_time_is_held(p, change):
    """R6 부터(결정 098, 101): 칸이 모두 통과이고 끝 코드가 0 이어도 보류. 까닭이 남고 승격할 수 없음"""
    version = p.report("0.1.10", p.deploy("0.1.7"), report=broken(change))
    assert p.status(version) == "held"
    gate = next(v["gate"] for v in p.ops.get("/ops/versions").json()["versions"] if v["engine_version_id"] == version)
    assert any("부분마다의 값" in x for x in gate["reasons"])
    r = p.act(version, "promote")
    assert r.status_code == 409 and r.json()["gate_id"] == "G8"


@pytest.mark.parametrize("cell", ["slices", "rank200"])
@pytest.mark.parametrize("state", [None, "not_measured", "not_applicable"])
def test_the_two_new_cells_must_say_pass(p, cell, state):
    cells = {k: v for k, v in {**CELLS, cell: state}.items() if v}
    assert p.status(p.report("0.1.10", p.deploy("0.1.7"), report={"cells": cells})) == "held"


@pytest.mark.parametrize("label, status", [("0.1.3", "passed"), ("0.1.7", "passed"), ("0.1.9", "passed"), ("0.1.10", "held"), ("0.2.0", "held"), ("1.0.0", "held"),
                                           ("0.1.9-1", "held"), ("0.1", "held"), ("R4", "held"),
                                           ("judge@0.1.7", "passed"), ("judge@0.1.9", "passed"), ("judge@0.1.10", "held"), ("other@0.1.7", "held")])
def test_only_versions_before_r6_may_leave_the_parts_out(p, label, status):
    """0.1.9 가 부분을 재지 않던 마지막 판(R5b). 그 밖의 이름은 모두 새 규칙"""
    old = {"report": dict.fromkeys(PART_KEYS) | {"cells": {k: v for k, v in CELLS.items() if k not in ("slices", "rank200")} | dict.fromkeys(("champion", "domain_champion"), "not_applicable")}}
    assert p.status(p.report(label, **old)) == status


def test_first_version_gives_the_values_without_a_comparison(p):
    """첫 판은 견줄 판이 없어 차이가 없지만 부분마다의 값은 있어야 함"""
    assert p.status(p.report("0.1.10")) == "passed"
    seven = with_parts(first=True)
    seven["slices"]["kind"].pop("task")
    assert p.status(p.report("0.1.11", report=seven)) == "held"


def test_a_fall_is_a_failure_even_when_another_part_is_missing(p):
    """탈락이 보류보다 먼저"""
    report = with_parts(mean=-0.1, lo=-0.2, hi=-0.01)
    report["slices"]["kind"].pop("task")
    assert p.status(p.report("0.1.10", p.deploy("0.1.7"), report=report)) == "failed"


@pytest.mark.parametrize("p95, status", [(1999.9, "passed"), (2000, "passed"), (2000.1, "failed"), (9000.0, "failed")])
def test_a_slow_200_fails_even_if_the_cell_says_pass(p, p95, status):
    """2초(결정 098)는 서버도 숫자로 봄. 칸에 통과라고 적혀 있어도 넘으면 탈락하고 까닭이 남음"""
    version = p.report("0.1.10", p.deploy("0.1.7"), report=with_parts() | {"rank200_p95_ms": p95})
    assert p.status(version) == status
    gate = next(v["gate"] for v in p.ops.get("/ops/versions").json()["versions"] if v["engine_version_id"] == version)
    assert gate["cells"]["rank200"] == "pass" and any("2000ms" in x for x in gate["reasons"]) == (status == "failed")
    if status == "failed":
        assert p.act(version, "promote").json()["gate_id"] == "G9"


FELL, DROPPED, FINE = dict(mean=-0.1, lo=-0.2, hi=-0.01), dict(mean=-0.046, lo=-0.12, hi=0.03), dict(mean=0.01, lo=-0.05, hi=0.07)


@pytest.mark.parametrize("numbers, said, status, shown", [
    (FELL, "pass", "failed", "fail"), (FELL, "warn", "failed", "fail"),            # 탈락: 글자와 상관없이
    (DROPPED, "pass", "held", "warn"), (DROPPED, "warn", "passed", "warn"),        # 경고: 숨기면 보류
    (FINE, "warn", "held", "pass"), (FINE, "fail", "held", "pass"), (FINE, "pass", "passed", "pass"),
    (dict(mean=-0.03, lo=-0.1, hi=0.02), "pass", "passed", "pass"), (dict(mean=-0.0301, lo=-0.1, hi=0.02), "pass", "held", "warn"),  # 3%포인트까지는 경고가 아님
    (dict(mean=-0.02, lo=-0.05, hi=-1e-12), "pass", "passed", "pass"),            # 셈의 끝자리는 0으로 봄(judge/evaluate.py 의 EPS)
])
def test_the_server_judges_each_part_by_its_numbers(p, numbers, said, status, shown):
    """보고의 글자가 숫자와 어긋나면 받지 않음. 화면에는 숫자로 정한 상태가 보이고 까닭이 남음"""
    version = p.report("0.1.10", p.deploy("0.1.7"), report=with_parts(state=said, **numbers))
    assert p.status(version) == status
    gate = next(v["gate"] for v in p.ops.get("/ops/versions").json()["versions"] if v["engine_version_id"] == version)
    assert next(r["state"] for r in gate["parts"]["rows"] if r["name"] == "bio") == shown
    assert any("bio" in x and "보고" in x for x in gate["reasons"]) == (said != shown)
    with p.db.read() as t:
        told = t.scalar("SELECT message FROM ops_notification WHERE engine_version_id = %s ORDER BY note_id DESC", version)
    assert ("내려간 부분 1개(경고)" in told) == (status == "passed" and shown == "warn")


def test_the_eight_parts_are_the_ones_in_the_gate_file():
    gate = yaml.safe_load((pathlib.Path(__file__).parents[3] / "judge" / "gate.yaml").read_text(encoding="utf-8"))
    rules = gate["rules"]
    assert (judge_gate.PART_INTERVAL, judge_gate.PART_WARN_DROP, judge_gate.RANK200_MAX_MS) == \
        (rules["slice_interval"], rules["slice_warn_drop"], gate["limits"]["rank200_p95_ms"]) == (0.994, 0.03, 2000)
    assert judge_gate.PART_NAMES == {"domain": tuple(rules["domains"]), "kind": tuple(rules["kinds"])} == {"domain": DOMAINS, "kind": KINDS}


# --- 있던 상한 다섯과 비교를 숫자로 다시 판정(#464) ---------------------------------

def gate_of(p, version):
    return next(v["gate"] for v in p.ops.get("/ops/versions").json()["versions"] if v["engine_version_id"] == version)


def test_real_reports_from_r1_to_r5_keep_their_verdicts(p):
    """서버 증거 폴더의 저장 값. 짝지은 차이와 학습 시간은 저장되지 않아 릴리스 표와 기록의 값(소수 한 자리)을 씀. 0.1.6 만 탈락"""
    rows, ids = json.loads(pathlib.Path(__file__).with_name("judge_reports_r1_r5.json").read_text(encoding="utf-8")), {}
    for row in rows:
        passed, base, trained = row["verdict"] == "passed", ids.get(row["base"]), row["change_kind"] in ("baseline", "data", "model")
        source = {} if trained else {"model_from_version_id": base, "mlflow_run_id": f"run-{ROOT[row['base']]}", "model_sha256": f"sha-{ROOT[row['base']]}"}
        change = {**source, "report": {**dict.fromkeys(PART_KEYS), **row["report"]}, **{k: row[k] for k in ("gate_spec_sha", "devset_sha", "stage_reached")},
                  "exit_code": 0 if passed else 1, **({} if passed else {"image_tag": None})}
        version = ids[row["version_label"]] = p.report(row["version_label"], base, kind=row["change_kind"], **change)
        assert (row["version_label"], p.status(version), gate_of(p, version)["reasons"]) == (row["version_label"], row["verdict"], row["report"]["reasons"])
    assert [r["version_label"] for r in rows if r["verdict"] == "failed"] == ["judge@0.1.6"] and len(rows) == 7


ROOT = {"judge@0.1.3": "judge@0.1.3", "judge@0.1.7": "judge@0.1.7"}  # 학습하지 않은 판이 모델을 받아 온 판


def far(**bio):
    return {"domain_json": domain_values(bio={"miss10": 0.3, "lo": 0.2, "hi": 0.4, **bio})}


@pytest.mark.parametrize("change, status, name", [
    ({"miss10": 0.5, "random_miss10": 0.6}, "passed", "최소 recall@3"), ({"miss10": 0.501, "random_miss10": 0.6}, "failed", "최소 recall@3"),
    ({"p95_ms": 150}, "passed", "p95"), ({"p95_ms": 150.1}, "failed", "p95"),
    ({"memory_mb": 1000}, "passed", "메모리"), ({"memory_mb": 1000.1}, "failed", "메모리"),
    ({"image_mb": 1000}, "passed", "이미지"), ({"image_mb": 1000.1}, "failed", "이미지"),
    ({"train_seconds": 120}, "passed", "학습"), ({"train_seconds": 120.1}, "failed", "학습"),
    ({"simple_diff": {"mean": -0.01, "lo": -0.03, "hi": -0.0001}}, "passed", "단순 규칙"), ({"simple_diff": {"mean": -0.01, "lo": -0.03, "hi": 0.0}}, "failed", "단순 규칙"),
    ({"miss10_lo": 0.14, "miss10": 0.2, "miss10_hi": 0.3}, "passed", "현행 판과의 비교"), ({"miss10_lo": 0.141, "miss10": 0.2, "miss10_hi": 0.3}, "failed", "현행 판과의 비교"),
    (far(lo=0.13), "passed", "도메인마다"), (far(lo=0.131), "failed", "도메인마다"),  # 견준 판의 생명과학 구간 위쪽이 0.13
])
def test_a_number_over_the_limit_fails_even_if_the_cell_says_pass(p, change, status, name):
    """경계에 닿은 값은 통과, 넘으면 탈락. 칸에는 모두 통과라고 적혀 있음"""
    version = p.report("0.1.11", p.deploy("0.1.10"), report=change)
    assert p.status(version) == status
    assert any(name in x and "보고에는 통과, 숫자로는 탈락" in x for x in gate_of(p, version)["reasons"]) == (status == "failed")
    if status == "failed":
        assert p.act(version, "promote").json()["gate_id"] == "G9"


# 꼭 있어야 하는 숫자마다의 자리와 그것을 쓰는 칸(judge-api.md 의 목록). 첫 판과 옛 판에 없는 것은 따로
EVERY = {**{(k,): "random" for k in ("simple_diff", "random_miss10", "random_lo", "random_hi")}, **{("simple_diff", k): "random" for k in ("mean", "lo", "hi")},
         **{(k,): "recall" for k in ("miss10", "miss10_lo", "miss10_hi")}, ("domain_json",): "domain_values", ("domain_json", "bio"): "domain_values",
         **{("domain_json", "bio", k): "domain_values" for k in ("miss10", "lo", "hi")},
         ("p95_ms",): "p95", ("memory_mb",): "memory", ("image_mb",): "image", ("train_seconds",): "train_seconds", ("leak_overlap",): "leak"}
SINCE_R6 = {("rank200_p95_ms",): "rank200", ("slice_interval",): "slices", ("slices",): "slices", ("slices", "kind"): "slices", ("slices", "kind", "task"): "slices",
            **{("slices", "kind", "task", k): "slices" for k in ("questions", "groups", "recall", "lo", "hi")}}
WITH_CHAMPION = {**{(f"champion_{k}",): "champion" for k in ("miss10", "lo", "hi")}, ("slices", "kind", "task", "champion_recall"): "slices",
                 ("unseen",): "unseen", ("unseen_margin",): "unseen", ("unseen", "diff"): "unseen", ("unseen", "diff", "lo"): "unseen", ("unseen", "domains", "bio", "recall"): "unseen",
                 ("slices", "kind", "task", "diff"): "slices", **{("slices", "kind", "task", "diff", k): "slices" for k in ("mean", "lo", "hi")}}
GONE = object()
BAD = {"빠짐": GONE, "null": None, "글자": "0.1", "빈 글자": "", "참": True, "목록": [], "NaN": float("nan"), "무한대": float("inf"), "음의 무한대": float("-inf"), "음수": -5, "아주 큰 수": 10 ** 400}


@pytest.mark.parametrize("lo, status", [(-0.02, "passed"), (-0.03, "passed"), (-0.0301, "failed"), (-0.2, "failed")])
def test_an_unseen_domain_may_not_fall_past_the_margin(p, lo, status):
    """구간의 아래 끝이 여유(3%포인트)에 닿으면 통과, 넘으면 탈락. 평균은 올랐어도. 값은 판 기록에 보임"""
    version = p.report("0.1.11", p.deploy("0.1.10"), report={"unseen": unseen(lo=lo)})
    gate = gate_of(p, version)
    assert p.status(version) == status and gate["cells"]["unseen"] == "pass" and gate["parts"]["unseen"]["diff"]["lo"] == lo
    assert set(gate["parts"]["unseen"]["kinds"]) == {*KINDS, "tools_and_methods"}
    assert any("처음 보는 분야: 보고에는 통과, 숫자로는 탈락" in x for x in gate["reasons"]) == (status == "failed")


@pytest.mark.parametrize("change", [{"unseen": None}, {"unseen_margin": 0.05}, {"unseen_margin": None}, {"unseen": unseen(domains={})}, {"unseen": unseen(groups=0)}, {"unseen": unseen(lo=0.1)}, {"unseen": unseen(recall=50)},
                                    {"unseen": unseen(domains={d: unseen() for d in DOMAINS[1:]})}, {"unseen": unseen(domains={**{d: unseen() for d in DOMAINS[1:]}, "space": None})}])
def test_an_unseen_domain_that_was_not_measured_is_held(p, change):
    version = p.report("0.1.11", p.deploy("0.1.10"), report=change)
    assert p.status(version) == "held" and any("처음 보는 분야" in x for x in gate_of(p, version)["reasons"])


def drop_kind(name):
    return lambda u: u["kinds"].pop(name)


@pytest.mark.parametrize("change", [lambda u: u.pop("kinds"), lambda u: u.update(kinds={}), lambda u: u.update(kinds=[]), *map(drop_kind, (*KINDS, "tools_and_methods")),
                                    lambda u: u["kinds"].update(other=u["kinds"]["task"]), lambda u: u["kinds"].update(method=None), lambda u: u["kinds"]["package"].update(recall=33.8),
                                    lambda u: u["kinds"]["tools_and_methods"]["diff"].pop("hi"), lambda u: u["kinds"]["tools_and_methods"].update(questions=499),
                                    lambda u: u["kinds"]["task"].update(questions=999), lambda u: u["kinds"]["package"].update(questions=310), lambda u: u["domains"]["bio"].update(questions=299)])
def test_unseen_without_every_kind_and_tools_with_methods_is_held(p, change):
    """종류 셋과 도구와 방법을 모은 값이 다 있고 꼴과 문제 수가 맞아야 통과. 칸에 통과라고 적혀 있어도"""
    sent, now = unseen(), p.deploy("0.1.10")
    assert p.status(p.report("0.1.11", now, report={"unseen": sent})) == "passed"
    change(sent)
    version = p.report("0.1.12", now, report={"unseen": sent})
    assert p.status(version) == "held" and any("처음 보는 분야" in x for x in gate_of(p, version)["reasons"])


def test_the_margin_is_the_one_in_the_gate_file():
    assert judge_gate.UNSEEN_MARGIN == yaml.safe_load((JUDGE / "gate.yaml").read_text(encoding="utf-8"))["rules"]["unseen_margin"] == 0.03


def test_the_required_cells_are_all_in_the_table():
    """표에 빠진 칸이 없는가. 서버가 숫자로 정하는 칸과 R6 부터의 두 칸"""
    states = judge_gate._cell_states(body("0.1.11", 1), None)
    assert set(states) == set(judge_gate.CELL_NAMES) and set(states) | {"slices", "rank200"} == set(CELLS)
    assert {*EVERY.values(), *SINCE_R6.values(), *WITH_CHAMPION.values(), "domain_champion"} == set(CELLS)


@pytest.mark.parametrize("version", ["first", "like_r3", "like_r6"])
@pytest.mark.parametrize("path, cell", [*EVERY.items(), *SINCE_R6.items(), *WITH_CHAMPION.items()], ids=lambda x: ".".join(x) if isinstance(x, tuple) else x)
def test_a_required_number_that_is_missing_or_malformed_never_passes(p, version, path, cell):
    """칸에 통과라고 적든 못 잼이라고 적든, 끝 코드가 0 이어도 통과가 나오지 않고 까닭이 남음"""
    first, old = version == "first", version == "like_r3"
    if (first and path in WITH_CHAMPION) or (old and cell in ("slices", "rank200", "unseen")):
        pytest.skip("이 판에는 없는 숫자")
    base = None if first else p.deploy("judge@0.1.4" if old else "judge@0.1.10")
    for n, (name, bad) in enumerate(BAD.items()):
        for said in ("pass", "not_measured"):
            # 옛 판은 이름이 정해져 있어 같은 판(0.1.5)을 다시 보고함. 보류나 탈락인 동안에는 됨
            sent = body("judge@0.1.5" if old else f"judge@0.2.{2 * n + (said == 'pass')}", base)
            if old:
                for k in PART_KEYS:
                    del sent["report"][k]
                sent["report"]["cells"] = {k: v for k, v in sent["report"]["cells"].items() if k not in ("slices", "rank200", "unseen")}
            sent["report"]["cells"] = {**sent["report"]["cells"], cell: said}
            *way, last = path
            at = sent["report"] = json.loads(json.dumps(sent["report"]))
            for k in way:
                at = at[k]
            if bad is GONE:
                del at[last]
            else:
                at[last] = bad
            r = p.ci.request("POST", "/ops/pipeline/report", content=json.dumps(sent), headers={"Content-Type": "application/json"})  # NaN 과 무한대도 그대로 보냄
            assert r.status_code == 201, (name, said, r.text)
            got = r.json()
            with p.db.read() as t:
                assert got["status"] in ("held", "failed") and judge_gate.result(t, got["engine_version_id"])["reasons"], (name, said)
    assert p.act(got["engine_version_id"], "promote").status_code == 409
    assert p.ops.get("/ops/versions").status_code == 200  # NaN 이 저장돼 화면이 깨지지 않음


@pytest.mark.parametrize("cell", judge_gate.CELL_NAMES)
def test_only_numbers_that_prove_every_cell_make_a_pass(cell):
    """뒤집은 규칙 하나만 봄(글자 견주기와 DB 의 보류 뷰가 없어도): 한 칸이라도 숫자로 통과를 보이지 못하면 통과가 아님"""
    sent = body("0.1.11", 1)
    states = judge_gate._cell_states(sent, {"miss10": 0.09, "miss10_lo": 0.05, "miss10_hi": 0.14, "domains": domain_values()})
    assert judge_gate.judge("done", 0, sent["report"], states) == "passed"
    said = {**sent["report"], "cells": {**CELLS, cell: "not_measured"}}
    assert judge_gate.judge("done", 0, said, {**states, cell: ("not_measured", "")}) == "held"
    assert judge_gate.judge("done", 0, sent["report"], {**states, cell: ("fail", "")}) == "failed"


@pytest.mark.parametrize("name", ["NaN", "무한대", "음의 무한대"])
def test_what_is_stored_is_still_json(p, name):
    """NaN 과 무한대는 JSON 이 아니라 읽는 쪽이 깨질 수 있어 null 로 적음"""
    sent = body("0.1.11", p.deploy("0.1.10"))
    sent["report"]["domain_json"]["bio"]["lo"] = BAD[name]
    r = p.ci.request("POST", "/ops/pipeline/report", content=json.dumps(sent), headers={"Content-Type": "application/json"})
    assert r.status_code == 201 and r.json()["status"] == "held"
    with p.db.read() as t:
        text = t.scalar("SELECT domain_json FROM judge_gate_result WHERE engine_version_id = %s", r.json()["engine_version_id"])
    assert "NaN" not in text and "Infinity" not in text and json.loads(text)["bio"]["lo"] is None


@pytest.mark.parametrize("leak, status", [(0, "passed"), (1, "failed"), (-1, "held"), (None, "held")])
def test_leak(p, leak, status):
    """음수는 새는 것이 아니라 잘못 잰 것"""
    assert p.status(p.report("0.1.11", p.deploy("0.1.10"), report={"leak_overlap": leak})) == status


@pytest.mark.parametrize("cells", [{"random": "not_measured"}, dict.fromkeys(CELLS, "not_measured"), {}])
def test_nothing_measured_and_nothing_claimed_is_not_a_pass(p, cells):
    """검토 2/2 의 보고: 숫자도 없고 칸에도 못 잼이라 어긋난 것이 없음"""
    version = p.report("0.1.11", p.deploy("0.1.10"), report={"cells": {**CELLS, **cells} if cells else {}, "simple_diff": None})
    assert p.status(version) == "held" and any("단순 규칙" in x and "숫자로는 못 잼" in x for x in gate_of(p, version)["reasons"])


WORSE = {"miss10": 0.3, "miss10_lo": 0.2, "miss10_hi": 0.4}  # 견준 판은 0.09 (0.05~0.14)


@pytest.mark.parametrize("change, status, told", [
    ({**WORSE, "champion_miss10": 0.5, "champion_lo": 0.4, "champion_hi": 0.6}, "failed", True),   # 나빠졌는데 현행 판의 값을 부풀림
    ({**WORSE, "champion_miss10": 0.3}, "failed", True), ({**WORSE, "champion_hi": 0.2}, "failed", True),  # 하나만 부풀림
    (WORSE, "failed", False),
    ({"champion_miss10": 0.10}, "held", True), ({"champion_lo": 0.06}, "held", True), ({"champion_hi": 0.15}, "held", True), ({"champion_hi": None}, "held", True),
    ({"champion_miss10": 0.0900004, "champion_lo": 0.0499996, "champion_hi": 0.1400004}, "passed", False), ({"champion_miss10": 0.0900007}, "held", True),  # 저장할 때의 반올림(여섯 자리)까지만 같음
    ({"miss10": 0.2, "miss10_lo": 0.1400003, "miss10_hi": 0.3, "champion_hi": 0.1400004}, "passed", False),  # 반올림 전의 값으로 구간이 겹침
])
def test_the_champion_is_the_one_the_server_stored(p, change, status, told):
    version = p.report("0.1.11", p.deploy("0.1.10"), report=change)
    assert p.status(version) == status
    assert any("저장된 값" in x and "다름" in x for x in gate_of(p, version)["reasons"]) == told


@pytest.mark.parametrize("change, name", [
    ({"simple_diff": None}, "단순 규칙"), ({"simple_diff": {"mean": -0.1, "lo": -0.2}}, "단순 규칙"), ({"train_seconds": None}, "학습"), ({"train_seconds": "22"}, "학습"),
    ({"memory_mb": 0}, "메모리"), ({"image_mb": -1}, "이미지"), ({"domain_json": {k: v for k, v in domain_values().items() if k != "bio"}}, "도메인마다"),
    ({"domain_json": domain_values(bio={"miss10": 0.08})}, "도메인마다"),
])
def test_a_pass_without_the_number_is_held(p, change, name):
    version = p.report("0.1.11", p.deploy("0.1.10"), report=change)
    assert p.status(version) == "held"
    assert any(name in x and "숫자로는 못 잼" in x for x in gate_of(p, version)["reasons"])
    assert p.act(version, "promote").json()["gate_id"] == "G8"


@pytest.mark.parametrize("cell", ["random", "recall", "champion", "domain_champion", "p95", "memory", "image", "train_seconds"])
@pytest.mark.parametrize("said, status", [("not_measured", "held"), ("not_applicable", "held"), (None, "held"), ("fail", "failed")])
def test_a_cell_that_disagrees_with_a_good_number_does_not_pass(p, cell, said, status):
    version = p.report("0.1.11", p.deploy("0.1.10"), report={"cells": {k: v for k, v in {**CELLS, cell: said}.items() if v}})
    assert p.status(version) == status
    assert any("숫자로는 통과" in x for x in gate_of(p, version)["reasons"])


@pytest.mark.parametrize("label, recall, status", [("judge@0.1.5", 0.4, "passed"), ("judge@0.1.5", 0.399, "failed"), ("judge@0.1.6", 0.499, "failed"), ("judge@0.1.6", 0.5, "passed")])
def test_the_least_recall_follows_the_release(p, label, recall, status):
    """R1~R3 은 0.40, R4(0.1.6)부터 0.50(결정 082)"""
    assert p.status(p.report(label, report={"miss10": 1 - recall, "random_miss10": 0.7})) == status


@pytest.mark.parametrize("label, change, status", [
    ("0.1.10", {}, "passed"), ("0.1.10", {"gate_spec_sha": GATE_R3}, "held"), ("0.1.10", {"gate_spec_sha": "gate1"}, "held"), ("0.1.10", {"devset_sha": "dev1"}, "held"),
    ("0.1.10", {"report": {"gate_spec_sha": GATE_R3}}, "held"), ("0.1.10", {"report": {"devset_sha": "dev1"}}, "held"), ("0.1.10", {"report": {"devset_sha": [DEVSET]}}, "held"),  # 잰 곳이 다른 파일을 본 때
    ("0.1.10", {"report": {"gate_spec_sha": GATE_R6, "devset_sha": DEVSET}}, "passed"),
    ("0.1.7", {"gate_spec_sha": GATE_R6}, "held"), ("0.1.4", {"gate_spec_sha": GATE_R3}, "held"),
    ("0.1.10", {"devset_sha": "dev1", "report": {"p95_ms": 151}}, "failed"),  # 탈락이 보류보다 먼저
])
def test_another_gate_file_or_test_set_is_held(p, label, change, status):
    version = p.report(label, **change)
    assert p.status(version) == status
    assert any("해시가 정한 것과 다름" in x for x in gate_of(p, version)["reasons"]) == (status != "passed")


@pytest.mark.parametrize("key", ["gate_spec_sha", "devset_sha"])
@pytest.mark.parametrize("bad", ["", [], {}, 0, None, False, "upper", "short", "space"], ids=str)
def test_an_inner_hash_that_is_written_must_be_right(p, key, bad):
    """바깥의 해시가 맞아도 안쪽에 적힌 값이 비었거나 꼴이 다르면 보류. 칸이 없는 것과 다름"""
    right = {"gate_spec_sha": GATE_R6, "devset_sha": DEVSET}[key]
    bad = {"upper": right.upper(), "short": right[:8], "space": right + " "}.get(bad, bad) if isinstance(bad, str) else bad
    version = p.report("0.1.10", report={key: bad})
    assert p.status(version) == "held" and any("해시가 정한 것과 다름" in x for x in gate_of(p, version)["reasons"])


def test_limits_and_hashes_are_the_ones_in_the_gate_file():
    raw = (JUDGE / "gate.yaml").read_bytes().replace(b"\r\n", b"\n")  # 윈도에서 받은 파일도 저장소의 것과 같게
    gate = yaml.safe_load(raw)
    limits, least = gate["limits"], gate["rules"]["min_recall_at_k"]
    assert (judge_gate.P95_MAX_MS, judge_gate.MEMORY_MAX_MB, judge_gate.IMAGE_MAX_MB, judge_gate.TRAIN_MAX_SECONDS) == \
        (limits["p95_ms"], 1000 * limits["memory_gb"], 1000 * limits["image_gb"], limits["train_seconds"]) == (150, 1000, 1000, 120)
    assert judge_gate.GATES[-1] == (None, hashlib.sha256(raw).hexdigest(), least["R4"]) and judge_gate.DEVSET_SHA == gate["devset_sha256"] == DEVSET
    assert [x[2] for x in judge_gate.GATES] == [least["R1"], least["R1"], least["R4"], least["R4"]] == [0.4, 0.4, 0.5, 0.5]


def test_the_server_and_the_gate_agree_on_every_cell(monkeypatch):
    """judge/evaluate.py 의 판정과 같은 숫자로 견줌. 경계의 값과 못 잰 값을 섞음"""
    monkeypatch.syspath_prepend(str(JUDGE))
    before = set(sys.modules)
    evaluate = importlib.import_module("evaluate")
    try:
        gate = yaml.safe_load((JUDGE / "gate.yaml").read_text(encoding="utf-8"))
        gate["rules"]["min_recall_at_k"] = 0.5
        rng, seen = random.Random(0), set()

        def interval():
            lo, mid, hi = sorted(rng.choice([0.3, 0.4, 0.45, 0.5, 0.5 + 1e-12, 0.6, rng.random()]) for _ in range(3))
            return {"miss10": mid, "lo": lo, "hi": hi} if rng.random() > 0.03 else {"miss10": mid, "lo": None, "hi": None}
        for _ in range(3000):
            kind = rng.choice(["baseline", "code", "data", "model"])
            mine, champion = next(x for x in iter(interval, None) if x["lo"] is not None), interval()  # 새 판의 구간이 빠진 꼴은 표로 봄
            domain, base = {d: interval() for d in DOMAINS}, {d: interval() for d in DOMAINS}
            leak = rng.choice([0, 0, 1, None])
            diff = {"mean": -0.1, "lo": -0.2, "hi": rng.choice([-0.01, -1e-12, 0.0, 0.01])}
            sizes = {"p95_ms": rng.choice([None, 20.0, 150, 150.1]), "memory_mb": rng.choice([None, 0, 776.5, 1000, 1000.1]), "image_mb": rng.choice([None, -1, 691.1, 1000, 1000.1]),
                     "unseen": rng.choice([None, *(unseen(lo=x) for x in (-0.01, -0.03, -0.031))]), "train_seconds": rng.choice([None, 22.2, 120, 120.1])}
            want = evaluate.judge(gate, kind, {"mine": mine, "champion": champion, "simple_diff": diff, "domain": domain, "champion_domain": base, "leak_overlap": leak, **sizes})
            report = {"miss10": mine["miss10"], "miss10_lo": mine["lo"], "miss10_hi": mine["hi"], **{k: 0.6 for k in ("random_miss10", "random_lo", "random_hi")}, "leak_overlap": leak, "champion_miss10": champion["miss10"], "champion_lo": champion["lo"], "champion_hi": champion["hi"], "simple_diff": diff, "domain_json": domain, "unseen_margin": 0.03, **sizes}
            got = {c: state for c, (state, _) in judge_gate._cell_states({"report": report, "change_kind": kind, "version_label": "judge@0.1.10"},
                                                                              {"miss10": champion["miss10"], "miss10_lo": champion["lo"], "miss10_hi": champion["hi"], "domains": base}).items()}
            got.pop("domain_values")  # 서버가 더 엄함. evaluate.py 는 도메인의 칸이 있는지만 보고 숫자는 domain_champion 에서 봄
            assert got == {c: want[c] for c in got}
            seen |= set(got.items())
        assert len(got) == 10 and {(c, s) for c in got for s in ("pass", "fail")} <= seen
    finally:
        for name in set(sys.modules) - before:  # 이름이 흔해 다른 시험에 남지 않게
            del sys.modules[name]


def test_report_again_only_when_not_passed(p):
    held = {"report": {"p95_ms": None}}
    version = p.report("1", **held)
    assert p.ci.post("/ops/pipeline/report", body("1", code_commit="other")).status_code == 409
    assert p.report("1") == version and p.status(version) == "passed"
    assert p.ci.post("/ops/pipeline/report", body("1")).status_code == 409
    with p.db.read() as t:
        assert t.scalar("SELECT COUNT(*) FROM release_record") == 1
        assert [r["status"] for r in t.all("SELECT status FROM gate_event WHERE gate_id = 'G8' ORDER BY gate_event_id")] == ["blocked", "released"]


def test_code_change_keeps_the_model(p):
    first = p.deploy("1")
    same = {"kind": "code", "model_from_version_id": first, "mlflow_run_id": "run-1", "model_sha256": "sha-1",
            "report": {"seed": None, "lib_versions": None}}
    second = p.deploy("2", first, alias="1", **same)
    with p.db.read() as t:
        assert service.release_of(t, second)["seed"] == 0
    r = p.ci.post("/ops/pipeline/report", body("3", second, **{**same, "model_from_version_id": second, "model_sha256": "other"}))
    assert r.status_code == 409


def test_approval_before_promote(p):
    version = p.report("1", irreversible=True)
    waiting = p.ops.get("/ops/approvals").json()
    assert [w["target_id"] for w in waiting] == [version]
    p.ops.post(f"/ops/approvals/{waiting[0]['approval_id']}", {"decision": "approved"})
    assert p.status(version) == "passed" and p.act(version, "promote").status_code == 200
    p.begin(version)
    second = p.report("2", irreversible=True)
    waiting = p.ops.get("/ops/approvals").json()
    p.ops.post(f"/ops/approvals/{waiting[0]['approval_id']}", {"decision": "rejected"})
    assert p.status(second) == "aborted" and p.act(second, "promote").status_code == 409


def test_stop_before_release(p):  # ③
    version = p.report("1")
    p.act(version, "promote")
    assert p.act(version, "stop").status_code == 200 and p.status(version) == "stopped"
    assert p.step(version, "begin", mode="release").status_code == 409
    waiting = p.report("2", irreversible=True)
    assert p.act(waiting, "stop").status_code == 200
    assert p.ops.get("/ops/approvals").json() == []


@pytest.mark.parametrize("after_promote", [False, True])
def test_stop_while_deploying(p, after_promote):  # ④
    first = p.deploy("1")
    second = p.report("2", first)
    p.act(second, "promote")
    lock = p.begin(second)
    if after_promote:
        p.promoted(second, lock, "2")
    assert p.act(second, "stop").status_code == 202
    if after_promote:
        assert p.champion() == second
        assert p.finish(second, lock, "2", "2").status_code == 409
    else:
        assert p.promoted(second, lock, "2").status_code == 409 and p.champion() == first
    assert p.rolled_back(second, lock, "stop_requested").json()["status"] == "stopped"
    assert p.champion() == first and p.status(first) == "promoted"
    assert p.step(second, "begin", mode="release").status_code == 409


def test_compared_with_an_old_champion(p):  # ⑤
    first = p.deploy("1")
    second, third = p.report("2", first), p.report("3", first)
    assert p.act(second, "promote").status_code == 200
    assert p.act(third, "promote").status_code == 409  # 한 번에 하나만 배포한다(이슈 #637)
    lock = p.begin(second)
    p.promoted(second, lock, "2")
    p.finish(second, lock, "2", "2")
    assert p.step(third, "begin", mode="release").status_code == 409
    late = p.report("4", first)  # 평가를 시작한 뒤 기록하기 전에 현행 판이 바뀐 경우
    assert p.act(late, "promote").status_code == 409
    with p.db.read() as t:
        assert t.scalar("SELECT base_version_id FROM engine_version WHERE engine_version_id = %s", late) == first


def test_failure_before_promote_can_try_again(p):  # ⑥
    first = p.deploy("1")
    second = p.report("2", first)
    p.act(second, "promote")
    lock = p.begin(second)
    assert p.rolled_back(second, lock, "promote").json()["status"] == "passed"
    assert p.champion() == first
    lock = p.begin(second)
    assert p.promoted(second, lock, "2").status_code == 200


def test_rollback_needs_a_reason(p):  # ⑧
    first = p.deploy("1")
    second = p.deploy("2", first, alias="2")
    p.tick()
    assert p.step(second, "begin", mode="rollback").status_code == 409
    assert p.act(first, "rollback").status_code == 409  # 현행 판이 아님
    assert p.act(second, "stop").status_code == 409  # 배포가 끝난 현행 판
    assert p.act(second, "rollback").status_code == 202
    assert p.act(second, "rollback").status_code == 409  # 이미 요청함
    lock = p.begin(second, "rollback")
    assert lock["previous"] == {"version_id": first, "image_tag": "fogmap-judge:1", "alias_version": "1"}
    assert p.step(second, "begin", mode="rollback").status_code == 409  # 잠금은 하나
    assert p.promoted(second, lock, "1").status_code == 409  # 되돌리는 잠금으로 승격하지 못함
    assert p.rolled_back(second, lock, "operator").json() == \
        {"engine_version_id": second, "status": "rolled_back", "champion_version_id": first}
    assert p.kinds("ops_action", "action_kind", second) == ["promote", "promote", "manual_rollback"]
    assert p.kinds("ops_notification", "kind", second)[-1] == "rolled_back"


def test_watch_alert_starts_a_rollback(p):
    first = p.deploy("1")
    second = p.deploy("2", first, alias="2")
    p.tick()
    with p.db.tx() as t:
        service.notify(t, "rollback_needed", "실패율", second)
    lock = p.begin(second, "rollback")
    p.rolled_back(second, lock, "watch")
    assert p.kinds("ops_action", "action_kind", second)[-1] == "auto_rollback" and p.champion() == first


def test_the_version_to_return_to_cannot_be_stopped(p):  # ⑨
    first = p.deploy("1")
    second = p.report("2", first)
    p.act(second, "promote")
    lock = p.begin(second)
    p.promoted(second, lock, "2")
    assert p.act(first, "stop").status_code == 409
    p.rolled_back(second, lock, "verify")
    assert p.champion() == first and p.status(second) == "rolled_back"
    third = p.deploy("3", first, alias="3")
    assert p.act(first, "stop").status_code == 200  # 배포가 끝난 뒤에는 멈출 수 있음
    p.tick()
    assert p.act(third, "rollback").status_code == 409  # 돌아갈 판이 멈춰 있음


@pytest.mark.parametrize("after_promote", [False, True])
def test_first_version_dies_midway(p, after_promote):  # ⑩
    first = p.report("1")
    p.act(first, "promote")
    lock = p.begin(first)
    if after_promote:
        p.promoted(first, lock, "1")
    p.kill()
    other = p.report("9") if not after_promote else None
    assert p.ci.get("/ops/pipeline/current").json()["expired_lock_version_id"] == first
    if other:
        p.act(other, "promote")
        assert p.step(other, "begin", mode="release").status_code == 409  # 정리가 먼저
    cleanup = p.begin(first, "rollback")
    assert cleanup["previous"]["version_id"] is None
    assert p.rolled_back(first, lock, "lock_expired").status_code == 409  # 죽은 줄 알았던 작업의 늦은 요청
    p.rolled_back(first, cleanup, "lock_expired")
    assert p.champion() is None and p.status(first) == ("rolled_back" if after_promote else "passed")
    assert p.act(p.report("2"), "promote").status_code == 200


def test_dead_job_then_finish_too_late(p):
    first = p.report("1")
    p.act(first, "promote")
    lock = p.begin(first)
    p.kill()
    assert p.promoted(first, lock, "1").status_code == 409


def test_stop_survives_a_dead_job(p):
    first = p.report("1")
    p.act(first, "promote")
    p.begin(first)
    p.act(first, "stop")
    p.kill()
    p.rolled_back(first, p.begin(first, "rollback"), "lock_expired")
    assert p.status(first) == "stopped"


def test_finish_checks_all_three(p):
    first = p.report("1")
    p.act(first, "promote")
    lock = p.begin(first)
    p.promoted(first, lock, "1")
    assert p.finish(first, lock, "2", "1").status_code == 409
    assert p.finish(first, lock, "1", "2").status_code == 409
    assert p.finish(first, {**lock, "previous": {"image_tag": "x"}}, "1", "1").status_code == 409
    assert p.finish(first, {**lock, "lock_holder": "x"}, "1", "1").status_code == 409
    assert p.finish(first, lock, "1", "1").status_code == 200


def test_wrong_version_number_is_not_found(p):  # x-match
    first, other = p.report("1"), p.report("2")
    p.act(first, "promote")
    lock = p.begin(first)
    p.promoted(first, lock, "1")
    for name, call in (("promoted", p.promoted(other, lock, "1")), ("finish", p.finish(other, lock, "1", "2")),
                       ("rolled-back", p.rolled_back(other, lock))):
        assert call.status_code == 404, name


def test_console_list(demo, call):
    r = call(Principal("session", 900000002, "operator")).get("/ops/versions").json()
    assert r["current"]["engine"]["version_label"].startswith("sd@") and r["current"]["judge_model"] is None
    by = {v["version_label"]: v for v in r["versions"]}
    assert by["demo-judge-2"]["blocked"]["gate_id"] == "G8" and by["demo-judge-2"]["gate"]["cells"]["p95"] == "not_measured"
    assert by["demo-judge-3"]["blocked"]["gate_id"] == "G4"
    assert [n["kind"] for n in r["notifications"]] == ["approval_wait", "held"]


# --- 저절로 승격 (결정 068) ---------------------------------------------------

def later(p, minutes):
    """시간이 흐른 것처럼 알림과 설정의 때를 앞으로 당긴다."""
    ago = p.db.now() - timedelta(minutes=minutes)
    with p.db.tx() as t:
        t.run("UPDATE ops_notification SET created_at = %s", ago)
        t.run("UPDATE service_setting SET updated_at = %s WHERE setting_key = 'ops.promote_wait_minutes'", ago)


def turn(p, version):
    r = p.ci.get(f"/ops/pipeline/versions/{version}/turn")
    assert r.status_code == 200
    return r.json()


def shown(p, version):
    return next(v for v in p.ops.get("/ops/versions").json()["versions"] if v["engine_version_id"] == version)


def test_passed_version_goes_up_by_itself(p):
    version = p.report("1")
    [note] = p.ops.get("/ops/notifications").json()
    assert note["kind"] == "promote_ready" and "10분 뒤 저절로" in note["message"]
    first = turn(p, version)
    assert first["state"] == "wait" and shown(p, version)["promote_at"] == first["promote_at"]
    assert p.step(version, "begin", mode="release").status_code == 409  # GitLab 작업이 먼저 와도 서버가 막는다
    later(p, 9)
    assert turn(p, version)["state"] == "wait"
    later(p, 10)
    assert turn(p, version)["state"] == "go"
    lock = p.begin(version)
    assert p.promoted(version, lock, "1").status_code == 200 and p.finish(version, lock, "1", "1").status_code == 200
    assert p.champion() == version and shown(p, version)["promote_at"] is None
    with p.db.read() as t:  # 사람이 누르지 않았다
        assert [a["actor_user_id"] for a in t.all("SELECT * FROM ops_action WHERE engine_version_id = %s", version)] == [None]


def test_operator_can_skip_the_wait(p):
    version = p.report("1")
    assert p.act(version, "promote").status_code == 200 and turn(p, version)["state"] == "go"


def test_stop_in_the_waiting_time(p):
    version = p.report("1")
    assert p.act(version, "stop").status_code == 200
    later(p, 60)
    assert (turn(p, version)["state"], turn(p, version)["why"]) == ("stop", "운영자가 멈춤")
    assert p.step(version, "begin", mode="release").status_code == 409 and p.champion() is None


def test_stop_between_asking_and_starting(p):
    version = p.report("1")
    later(p, 10)
    assert turn(p, version)["state"] == "go"
    p.act(version, "stop")
    assert p.step(version, "begin", mode="release").status_code == 409


def test_not_measured_never_goes_up(p):
    cells = {**CELLS, "p95": "not_measured", "champion": "not_applicable", "domain_champion": "not_applicable"}
    version = p.report("1", report={"p95_ms": None, "cells": cells, "reasons": ["응답 시간을 재지 못함"]}, exit_code=2,
                       stage_reached="evaluate")
    later(p, 60)
    assert turn(p, version)["state"] == "stop" and "보류" in turn(p, version)["why"] and shown(p, version)["promote_at"] is None


def test_irreversible_waits_for_a_person_even_after_approval(p):
    version = p.report("1", irreversible=True)
    later(p, 60)
    assert "승인" in turn(p, version)["why"]
    approval = p.ops.get("/ops/approvals").json()[0]["approval_id"]
    p.ops.post(f"/ops/approvals/{approval}", {"decision": "approved"})
    later(p, 60)
    assert turn(p, version)["state"] == "stop" and shown(p, version)["promote_at"] is None
    p.act(version, "promote")
    assert turn(p, version)["state"] == "go"


def test_drill_and_stale_versions_do_not_go_up(p):
    first = p.deploy("1")
    drill = p.report("2", first, kind="incident", mlflow_run_id="run-1", model_sha256="sha-1", model_from_version_id=first)
    stale = p.report("3", first)
    later(p, 60)
    assert turn(p, drill)["state"] == "stop" and turn(p, stale)["state"] == "go"
    p.deploy("4", first, alias="2")
    assert "현행 판이 바뀜" in turn(p, stale)["why"]


@pytest.mark.parametrize("value, status", [("9", 422), ("61", 422), ("10", 200), ("60", 200), (None, 200)])
def test_wait_setting(p, value, status):
    assert p.ops.put("/admin/settings", {"ops.promote_wait_minutes": value}).status_code == status


def test_changing_the_wait_starts_it_again(p):
    version = p.report("1")
    later(p, 10)
    p.ops.put("/admin/settings", {"ops.promote_wait_minutes": "30"})
    assert turn(p, version)["state"] == "wait"
    p.ops.put("/admin/settings", {"ops.promote_wait_minutes": None})
    assert turn(p, version)["state"] == "stop" and shown(p, version)["promote_at"] is None
