"""scripts/judge_ci.py 계약 시험. 도커·방·기록 API·학습 기록은 모두 가짜다 (contracts/judge-api.md)."""
import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import types

import pytest

SERVICE = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("judge_ci", SERVICE / "scripts" / "judge_ci.py")
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)

MODEL_FILE = b'{"w": [1]}'
MODEL_SHA = hashlib.sha256(MODEL_FILE).hexdigest()
CARD = {"model_version": "m-new", "model_sha256": MODEL_SHA, "data_hash": "d" * 64, "devset_sha": "s", "gate_spec_sha": "g",
        "git_sha": "c0", "source_commit": "s0", "mlflow_run_id": "run-1", "leak_overlap": 0, "seed": 0, "lib_versions": {},
        "examples": []}
TEST = json.loads((SERVICE / "judge" / "MANIFEST.json").read_text(encoding="utf-8"))["test_hash"]
IMG, OLD = "my-namespace/fogmap-judge:0.2.0", "my-namespace/fogmap-judge:0.1.0"
BASE = {"version_id": 7, "version_label": "judge@0.1.0", "code_commit": "c0", "mlflow_run_id": "run-1", "model_version": "m-new",
        "model_sha256": MODEL_SHA, "data_hash": "d" * 64, "image_tag": OLD, "expired_lock_version_id": None}
EMPTY = {k: None for k in BASE}


def done(code=0, out=b""):
    return types.SimpleNamespace(returncode=code, stdout=out, stderr=b"")


def tar_of(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class World:
    """가짜 sh. 명령을 모두 적고, 도커 이미지와 방의 상태를 흉내 낸다."""

    def __init__(self):
        self.calls, self.images, self.boxes = [], {"python:3.12-slim", OLD, "my-namespace/fogmap-judge-evidence:0.1.0"}, {}
        self.ranks_code = 0
        self.train_code, self.eval_code, self.scan_code, self.smoke_code = 0, 0, 0, 0
        self.mute = False  # 파드가 /health 에 답하지 않음
        self.peak, self.evals = b"400000000\n", 0
        self.deploy, self.sets, self.sick = None, [], set()  # sets: [(번호, 이미지)]
        self.applied, self.stuck = None, False
        self.unseen = True  # 학습 단계가 처음 보는 분야를 잼
        self.table = True  # 학습 데이터의 표가 만들어짐
        self.git_files = {"Dockerfile": b"FROM x", "DATA_VERSION": b"0ld0da7a\n"}  # 커밋된 service/judge
        self.old_test = TEST
        self.old_release = None  # 현행 판의 커밋에 적힌 릴리스 이름. R1, R2 에는 파일이 없음

    def sh(self, args, *, data=None, check=True, show=False, env=None):
        self.calls.append(" ".join(args))
        r = getattr(self, args[0])(args[1:], data, env or {})
        if check and r.returncode:
            raise ci.Stop(f"{args[0]} {args[1]} 실패")
        return r

    def git(self, args, *_):
        if "show" in args and args[-1].endswith("/RELEASE"):
            assert args[-1] == "c0:service/judge/RELEASE"
            return done(out=(self.old_release + "\n").encode()) if self.old_release else done(128)
        if "show" in args:
            assert args[-1] == "c0:service/judge/MANIFEST.json"
            return done(out=json.dumps({"test_hash": self.old_test}).encode())
        return done(out=tar_of(self.git_files))

    def sysctl(self, args, *_):
        return done(out=b"Apple Test\n")

    def bash(self, args, *_):
        assert args[0].endswith("secret_scan.sh") and args[1] == "image"
        return done(self.scan_code)

    def docker(self, a, data, env):
        line = " ".join(a)
        if a[:2] == ["image", "inspect"]:
            if a[-1] not in self.images:
                return done(1)
            return done(out=b"300000000" if ".Size" in line else b"sha256:base")
        if a[:2] == ["image", "rm"]:
            self.images.discard(a[2])
        elif a[0] == "tag":
            assert a[1] in self.images
            self.images.add(a[2])
        elif a[0] == "build" and "unseen.Dockerfile" in line:
            if not self.unseen:
                return done(1)
            (pathlib.Path(line.partition("dest=")[2].split()[0]) / "unseen.json").write_text("{}")
        elif a[0] == "build" and "table.Dockerfile" in line:
            if not self.table:
                return done(1)
            out = pathlib.Path(line.partition("dest=")[2].split()[0])
            (out / "meta.json").write_text(json.dumps({"features": ["name", "desc"], "studies": 2, "rows": 5}))
            (out / "studies.jsonl").write_text("".join(json.dumps({"no": n, "purpose": "글" * 40}) + "\n" for n in (1, 2)), encoding="utf-8")
            (out / "rows.jsonl").write_text("".join(json.dumps({"no": n, "study": 1 + n // 4, "item": "것" * 40}) + "\n" for n in range(1, 6)), encoding="utf-8")
        elif a[0] == "build" and "--target" in a:
            out = pathlib.Path(next(x for x in a if x.startswith("type=local")).partition("dest=")[2])
            stage = {"stage_reached": "train", "exit_code": self.train_code, "reasons": ["까닭"] if self.train_code else [],
                     "leak_overlap": 0, "mlflow_run_id": "run-2", "git_sha": "c1", "model_sha256": MODEL_SHA, "cells": {},
                     "model_version": "m-new", "seed": 0, "lib_versions": {"numpy": "2"}}
            (out / "stage.json").write_text(json.dumps(stage), encoding="utf-8")
            (out / "reports").mkdir()
            (out / "reports" / "checks.json").write_text("{}")
            if not self.train_code:
                (out / "model.json").write_bytes(MODEL_FILE)
                (out / "card.json").write_text(json.dumps({**CARD, "mlflow_run_id": "run-2"}), encoding="utf-8")
        elif a[0] == "build":
            self.images.add(a[a.index("-t") + 1])
        elif a[0] in ("run", "create"):
            if "tar" in a:
                return done(out=tar_of({f"{a[-1]}/{n}": b"{}" for n in ("devset.jsonl", "pairs.jsonl")}))
            box = f"box{len(self.boxes)}"
            self.boxes[box] = a
            return done(out=box.encode() + b"\n")
        elif a[0] == "rm":
            self.boxes[a[-1]] = None
        elif a[0] == "start":
            if "ranks" in self.boxes[a[-1]]:
                return done(self.ranks_code)
            self.evals += 1
            return done(self.eval_code)
        elif a[0] == "cp" and a[2].endswith((".json",)):
            report = {"exit_code": self.eval_code, "reasons": [], "cells": {"recall": "pass"}, "miss10": 0.05,
                      "recall": 0.95, "k": 5, "devset_sha": "d", "extras": {"precision": 0.5, "f1": 0.6, "accuracy": 0.7, "roc_auc": None}}
            pathlib.Path(a[2]).write_text(json.dumps(report), encoding="utf-8")
        elif a[0] == "exec" and "memory.peak" in line:
            return done(out=self.peak)
        elif a[0] == "exec" and ci.SMOKE in a:
            return done(self.smoke_code)
        return done()

    def kubectl(self, a, data, env):
        assert a[:2] == ["-n", "my-namespace"] and pathlib.Path(env["KUBECONFIG"]).read_bytes() == b"fake-kubeconfig"
        a = a[2:]
        assert "fogmap-web" not in " ".join(a)
        pod = lambda image: {"spec": {"containers": [{"image": image}]}}  # noqa: E731
        if a[:2] == ["get", "deploy"]:
            return done(out=json.dumps({"spec": {"template": pod(self.deploy)}}).encode() if self.deploy else b"")
        if a[:2] == ["get", "rs"]:
            return done(out=json.dumps({"items": [
                {"metadata": {"annotations": {"deployment.kubernetes.io/revision": str(n)}}, "spec": {"template": pod(i)}}
                for n, i in self.sets]}).encode())
        if a[:2] == ["get", "pods"]:
            items = [{"metadata": {"name": "p-now"}, **pod(self.deploy)}] if self.deploy or self.stuck else []
            # 물러나는 파드가 맨 뒤에 오는 가장 나쁜 순서
            items += [{"metadata": {"name": "p-leaving", "deletionTimestamp": "x"}, **pod(self.deploy)}]
            return done(out=json.dumps({"items": items}).encode())
        if a[0] == "apply":
            text = data.decode()
            if "kind: Deployment" in text:
                self.applied = text
                self.deploy = text.partition("image: ")[2].split()[0]
                self.sets.append((len(self.sets) + 1, self.deploy))
        elif a[:2] == ["rollout", "status"]:
            return done(1 if self.deploy in self.sick else 0)
        elif a[:2] == ["rollout", "undo"]:
            self.deploy = dict(self.sets)[int(a[-1].partition("=")[2])]
        elif a[:2] == ["delete", "deploy"]:
            self.deploy = None
        elif a[0] == "exec":
            assert a[1] == "p-now"
            if self.mute:
                return done(1)
            return done(out=json.dumps({"version": self.deploy.rpartition(":")[2], "model_version": "m-new"}).encode())
        return done()


class FakeApi:
    def __init__(self, world):
        self.world, self.calls = world, []
        self.current, self.refuse, self.previous = dict(BASE), {}, {"version_id": 7, "image_tag": OLD, "alias_version": "3"}
        self.bad_checks = 0
        self.turns = []  # turn 의 답들. 다 쓰면 go
        self.barred_from = None  # 몇 번째 부름부터 돌아갈 판이 막히는가(삭제 요청이 온 때)

    def call(self, method, path, body=None, retries=0, timeout=30):
        name = path.rpartition("/")[2]
        self.calls.append((name, body))
        if name in self.refuse:
            raise ci.ApiError(f"{name} 가 409", 409)
        if name == "turn":
            state, why = self.turns.pop(0) if self.turns else ("go", None)
            return {"state": state, "why": why, "promote_at": "2026-12-22T09:10:00Z"}
        late = self.barred_from is not None and len(self.names()) >= self.barred_from
        if name == "rolled-back" and late and body["failed_step"] != "barred":
            raise ci.ApiError("rolled-back 이 409", 409)
        if name == "current":
            return {**self.current, "rollback_barred": "지워 달라는 요청." if late else None}
        if name == "report":
            return {"engine_version_id": 8, "status": "passed"}
        if name == "training-tables":
            return {"table_no": 3}
        if name == "begin":
            return {"lock_holder": "L", "previous": self.previous}
        if name == "check":
            if self.bad_checks:
                self.bad_checks -= 1
                raise ci.ApiError("check 가 503", 503)
            return {"version": (self.world.deploy or ":none").rpartition(":")[2], "model_version": "m-new"}
        if name == "health":
            return {"judge": {"status": "none"}}
        return {}

    def names(self):
        return [n for n, _ in self.calls if n not in ("check", "turn")]

    def body(self, name):
        return next(b for n, b in self.calls if n == name)


class FakeLog:
    def __init__(self):
        self.alias, self.moves, self.logged, self.params = "3", [], [], []
        self.files = {"model.json": MODEL_FILE, "card.json": json.dumps(CARD).encode()}

    def metrics(self, run_id, values):
        self.logged.append((run_id, values))

    def param(self, run_id, key, value):
        self.params.append((run_id, key, value))

    def file(self, run_id, name):
        assert run_id == "run-1"
        return self.files[name]

    def model_version(self, run_id):
        return {"run-2": "4", "run-1": "3"}[run_id]

    def set_alias(self, version):
        self.alias = version
        self.moves.append(version)


def write_table(r1):
    ci.TABLE.write_text(f"| R | 변화 | TEST_HASH | 결과 |\n|---|---|---|---|\n| R1 | x | {r1} | |\n| R2 | y | | |\n", encoding="utf-8")


@pytest.fixture
def w(tmp_path, monkeypatch):
    world = World()
    world.api, world.log = FakeApi(world), FakeLog()
    judge = tmp_path / "judge"
    judge.mkdir()
    for name in ("gate.yaml", "evaluate.py", "change_kind.py"):
        (judge / name).write_bytes((SERVICE / "judge" / name).read_bytes())
    (judge / "k8s").mkdir()
    for f in (SERVICE / "judge" / "k8s").iterdir():
        (judge / "k8s" / f.name).write_bytes(f.read_bytes())
    (judge / "VERSION").write_text("0.2.0\n")
    (judge / "DATA_VERSION").write_text("dddddddd\n")
    (judge / "RELEASE").write_text("R6\n")  # 정해 둔 변화 종류가 없는 이름
    (judge / "MANIFEST.json").write_text(json.dumps({"test_hash": TEST, "pack": {"data_hash": "d" * 64}}))
    (judge / "model_config.yaml").write_text("features: [name]\n")
    monkeypatch.setattr(ci, "TABLE", tmp_path / "table.md")
    write_table("")
    for name, value in {"sh": world.sh, "Api": lambda: world.api, "Mlflow": lambda: world.log, "JUDGE": judge}.items():
        monkeypatch.setattr(ci, name, value)
    monkeypatch.setattr(ci.time, "sleep", lambda _: None)
    monkeypatch.setattr(ci.os, "getloadavg", lambda: (1.0, 1.0, 1.0), raising=False)
    monkeypatch.setattr(ci.os, "cpu_count", lambda: 30)
    monkeypatch.setattr(ci.web_check, "__defaults__", (lambda _: None, 3, 3))
    monkeypatch.setattr(ci.signal, "signal", lambda *_: None)
    monkeypatch.setattr(ci.prepare_exclude, "load_pack", lambda folder: ({"data_hash": "d" * 64}, None, None, None, None))
    for key, value in {"JUDGE_OUT": str(tmp_path / "out"), "CI_COMMIT_SHA": "c1", "CI_PIPELINE_ID": "5",
                       "FOGMAP_TRAIN_DATA_DIR": "/secret/place", "FOGMAP_MLFLOW_URI": "http://log",
                       "KUBECONFIG_MY_NAMESPACE": base64.b64encode(b"fake-kubeconfig").decode()}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("R5_FAULT", raising=False)
    world.kind = "code"
    monkeypatch.setattr(ci.subprocess, "run", lambda args, **_: done(out=world.kind.encode() + b"\n"))
    return world


def first(w):
    """첫 판: 현행 판도 배포도 없음"""
    w.kind, w.api.current = "baseline", dict(EMPTY)
    w.api.previous = {"version_id": None, "image_tag": None, "alias_version": None}
    w.images -= {OLD, "my-namespace/fogmap-judge-evidence:0.1.0"}
    w.log.alias = None


def running(w):
    w.deploy, w.sets = OLD, [(1, OLD)]


def go(*steps):
    """단계를 차례로. 실패하면 거기서 멈추되 record 는 늘 돈다(CI 와 같게)"""
    code = 0
    for s in steps:
        if code == 0 or s == "record":
            got = ci.main([s])
            code = code or got
    return code


# ---------- validate ----------

def test_validate_pins_base_and_data(w):
    assert go("validate") == 0
    run = ci.load("run.json")
    assert (run["version"], run["kind"], run["base"]["version_id"], run["data_hash"]) == ("0.2.0", "code", 7, "d" * 64)


@pytest.mark.parametrize("name, kind, code", [("R3", "data", 0), ("R3", "mixed", 1), ("R3", "model", 1), ("R4", "model", 0), ("R4", "data", 1),
                                              ("R5a", "incident", 0), ("R6", "model", 0), ("R12", "code", 0),
                                              ("R2a", "model", 1), ("R1b", "redeploy", 1), ("R5", "incident", 1), ("R0", "data", 1), ("R06", "model", 1), ("0.1.5", "data", 1), ("", "data", 1)])
def test_release_name_must_fit_the_change(w, name, kind, code):
    """R4 에서 이름을 올리는 것을 잊으면 최소 점수가 0.40 으로 남는다"""
    (ci.JUDGE / "RELEASE").write_text(name + "\n")
    w.kind = kind
    assert go("validate") == code


@pytest.mark.parametrize("before, name, kind, code", [
    ("R4", "R3", "data", 1), ("R5b", "R5a", "incident", 1), ("R10", "R9", "model", 1),  # 앞의 이름으로 돌아가면 최소 점수가 낮아짐
    ("R4", "R4", "model", 0), ("R3", "R4", "model", 0), ("R3", "R5a", "incident", 0), ("R5a", "R5b", "incident", 0), ("R5b", "R6", "code", 0), ("R9", "R10", "model", 0),
    (None, "R3", "data", 0)])
def test_release_name_never_goes_back(w, before, name, kind, code):
    (ci.JUDGE / "RELEASE").write_text(name + "\n")
    w.kind, w.old_release = kind, before
    assert go("validate") == code


def test_gate_gets_the_release_name(w, monkeypatch):
    """평가하는 컨테이너가 최소 점수를 고르려면 이름이 함께 가야 한다"""
    seen = []
    real = w.sh
    monkeypatch.setattr(ci, "sh", lambda args, **kw: (seen.extend(p.name for p in pathlib.Path(args[2]).iterdir()) if args[:2] == ["docker", "cp"] and args[2].endswith("eval") else None, real(args, **kw))[1])
    go("validate", "build")
    assert {"RELEASE", "gate.yaml", "evaluate.py"} <= set(seen)


@pytest.mark.parametrize("break_it", ["image", "label", "version", "data", "fault", "pack", "manifest", "no_rule", "no_least", "no_features", "test_of_champion", "test_in_table", "test_and_gate"])
def test_validate_stops_and_nothing_is_recorded(w, monkeypatch, break_it):
    if break_it == "image":
        w.images.add(IMG)
    elif break_it == "label":
        w.api.current["version_label"] = "judge@0.2.0"
    elif break_it == "version":
        (ci.JUDGE / "VERSION").write_text("v2")
    elif break_it == "data":
        (ci.JUDGE / "DATA_VERSION").write_text("../x")
    elif break_it == "fault":
        monkeypatch.setenv("R5_FAULT", "rm")
    elif break_it == "manifest":  # 커밋한 MANIFEST 와 서버의 자료 판이 다름
        (ci.JUDGE / "MANIFEST.json").write_text(json.dumps({"test_hash": TEST, "pack": {"data_hash": "e" * 64}}))
    elif break_it in ("no_rule", "no_least"):  # Q64 의 답을 채우지 않음. 뒤의 설명 글은 값이 아님
        key = {"no_rule": "simple_rule", "no_least": "min_recall_at_k"}[break_it]
        text = (ci.JUDGE / "gate.yaml").read_text(encoding="utf-8")
        (ci.JUDGE / "gate.yaml").write_text(re.sub(rf"(?m)^( *{key}:).*$", r"\1   # 설명", text), encoding="utf-8")
    elif break_it == "no_features":
        (ci.JUDGE / "model_config.yaml").write_text("features:\nseed: 0\n")
    elif break_it == "test_of_champion":  # 현행 판과 다른 시험 묶음
        w.old_test = "0" * 8
    elif break_it == "test_in_table":     # 떨어져서 현행 판이 되지 못한 R1 과 다름
        write_table("`00000000`")
    elif break_it == "test_and_gate":
        (ci.JUDGE / "MANIFEST.json").write_text(json.dumps({"test_hash": "0" * 8, "pack": {"data_hash": "d" * 64}}))
    else:
        def bad(_):
            raise ci.prepare_exclude.PackError("파일 sha256 이 MANIFEST 와 다름")
        monkeypatch.setattr(ci.prepare_exclude, "load_pack", bad)
    assert go("validate", "build", "record") == 1
    assert "report" not in w.api.names()


def test_same_test_set_passes_and_first_release_has_nothing_to_compare(w):
    write_table(f"`{TEST}`")
    assert go("validate") == 0
    first(w)
    w.old_test = "0" * 8  # 현행 판이 없으면 보지 않음
    assert go("validate") == 0


def test_release_table_is_blank_or_one_test_set():
    """진짜 표: R1~R5 줄이 다 있고, 적힌 TEST_HASH 는 모두 지금 시험 묶음의 것"""
    text = (SERVICE / "deploy" / "judge_releases.md").read_text(encoding="utf-8")
    now = json.loads((SERVICE / "judge" / "MANIFEST.json").read_text(encoding="utf-8"))["test_hash"]
    assert set(ci.table_hashes(text).values()) <= {now}
    head = next(ln for ln in text.splitlines() if ln.startswith("| R |") and "TEST_HASH" in ln)
    names = ("코드 sha", "데이터 해시", "TEST_HASH", "MLflow run", "이미지 태그", "게이트", "처음 보는 분야", "결과")
    assert all(n in head for n in names)
    after = text.split(head)[1].split("\n\n")[0]
    assert [ln.split("|")[1].strip() for ln in after.splitlines()[2:]] == ["R1", "R2", "R3", "R4", "R5a", "R5b"]


def test_data_folder_path_is_never_shown(w, monkeypatch, capfd):
    monkeypatch.setattr(w, "docker", lambda *_: done(1, b"/secret/place not found"))
    monkeypatch.setattr(ci, "image_exists", lambda _: False)
    assert go("validate") == 1
    assert "/secret/place" not in "".join(capfd.readouterr())


# ---------- build · smoke · record ----------

def test_code_change_reuses_model_without_training(w):
    assert go("validate", "build", "smoke", "record") == 0
    assert not any("--target model" in c for c in w.calls)
    assert {IMG, "my-namespace/fogmap-judge-evidence:0.2.0"} <= w.images
    body = w.api.body("report")
    assert (body["stage_reached"], body["exit_code"], body["image_tag"]) == ("done", 0, IMG)
    assert (body["model_from_version_id"], body["mlflow_run_id"], body["base_version_id"]) == (7, "run-1", 7)
    assert body["base_image_id"] == "sha256:base"


def test_first_version_trains_and_has_nothing_to_compare(w):
    first(w)
    assert go("validate", "build", "smoke", "record") == 0
    built = next(c for c in w.calls if "--target model" in c)
    assert "--no-cache-filter train" in built  # 앞서 실패한 학습 결과를 다시 쓰지 않는다
    assert not any("--champion" in c for c in w.calls)
    body = w.api.body("report")
    assert (body["change_kind"], body["base_version_id"], body["model_from_version_id"], body["mlflow_run_id"]) == \
        ("baseline", None, None, "run-2")


def test_trained_version_and_the_current_one_meet_unseen_domains(w):
    """현행 판의 커밋에서 꺼낸 코드와 그 커밋의 자료 판을 학습한 뒤에 따로 줌. 문제마다의 값은 산출물에 남기지 않음"""
    w.kind = "model"
    assert go("validate", "build") == 0
    train, measure = (next(i for i, c in enumerate(w.calls) if x in c) for x in ("--target model", "unseen.Dockerfile"))
    assert train < measure and re.search(r"--no-cache-filter measure .*--build-context data=\S+data\S\w{8} --build-context champion=\S+champion --build-context champion_data=\S+0ld0da7a ", w.calls[measure])
    assert any(c.endswith("archive c0:service/judge") for c in w.calls) and any("/0ld0da7a,target=/data/0ld0da7a,readonly" in c for c in w.calls)
    runs = [c for c in w.calls if "/work/evaluate.py --url" in c]
    assert len(runs) == 2 and all("--unseen /work/unseen.json" in c and "--champion-ranks" in c for c in runs)
    assert not list(ci.out_dir().rglob("unseen.json"))


def champion_from_web(w, monkeypatch, tmp_path, error=None):
    """웹의 자료로 배운 현행 판과 견줌. 돌려줌: 재는 명령들"""
    def merged(data8, base, folder, out):
        assert (data8, base) == ("feedbeef", "0ld0da7a")
        if error:
            raise error
        return out / "feedbeef", {}
    monkeypatch.setattr(ci, "merged", merged)
    (tmp_path / "m").mkdir()
    ci.unseen({"base": {**BASE, "web_data": "feedbeef"}, "data_version": "dddddddd"}, tmp_path, tmp_path, tmp_path / "m", tmp_path)
    return [c for c in w.calls if "unseen.Dockerfile" in c]


def test_a_web_trained_current_version_learns_from_its_own_rows(w, monkeypatch, tmp_path):
    """현행 판이 웹에서 더한 줄로 배웠으면 그 줄까지 합친 자료로"""
    call, = champion_from_web(w, monkeypatch, tmp_path)
    assert "feedbeef " in call.split("champion_data=")[1]


@pytest.mark.parametrize("error", [
    ci.ApiError("401", 401), ci.ApiError("403", 403), ci.ApiError("없는 판", 404), ci.ApiError("지워 달라고 한 자료가 있음", 409), ci.ApiError("바탕이 바뀜", 409),
    ci.ApiError("500", 500), ci.ApiError("503", 503), ci.ApiError("부르지 못함(TimeoutError)"), ci.Stop("합치지 못함")], ids=str)
def test_rows_that_cannot_be_had_are_not_measured(w, monkeypatch, tmp_path, capsys, error):
    """지워 달라는 요청이 온 때도. 더 적은 자료로 배운 약한 상대와 견주면 나빠진 후보가 지날 수 있음. 재지 않고 까닭만 말함(관문이 '못 잼'으로 보류)"""
    assert champion_from_web(w, monkeypatch, tmp_path, error) == [] and not (tmp_path / "m" / "unseen.json").exists()
    assert "처음 보는 분야를 재지 못함" in capsys.readouterr().out


def test_nothing_is_measured_without_a_current_version(w):
    first(w)
    assert go("validate", "build") == 0 and not any("unseen" in c for c in w.calls)


@pytest.mark.parametrize("kind", ["code", "redeploy"])
def test_a_version_that_did_not_learn_is_not_measured(w, kind):
    w.kind = kind
    assert go("validate", "build") == 0 and not any("unseen" in c for c in w.calls)


def test_without_the_unseen_file_the_gate_decides(w):
    w.kind, w.unseen = "model", False
    assert go("validate", "build") == 0  # 여기서는 멈추지 않음. 관문(가짜는 통과)이 정함
    assert not any("--unseen" in c for c in w.calls) and any("/work/evaluate.py --url" in c for c in w.calls)


def test_gate_uses_memory_measured_under_load(w):
    go("validate", "build")
    runs = [c for c in w.calls if "/work/evaluate.py --url" in c]
    assert len(runs) == 2 and "--memory-bytes" not in runs[0] and "--memory-bytes 400000000" in runs[1]
    assert all("--champion /work/champion.json" in c for c in runs)
    assert all("PYTHONPATH=/srv" in c and "--pairs /work/pairs.jsonl" in c for c in runs)  # 단순 규칙이 볼 것


def test_current_version_answers_the_same_questions_first(w):
    """현행 판을 후보보다 먼저 띄우고 치운 뒤에 후보를 잼(응답 시간에 섞이지 않게). 순서 파일은 산출물에 없음"""
    assert go("validate", "build") == 0
    ranks = next(i for i, c in enumerate(w.calls) if "evaluate.py ranks" in c)
    old = next(i for i, c in enumerate(w.calls) if c.startswith("docker run -d") and c.endswith(OLD))
    new = next(i for i, c in enumerate(w.calls) if c.startswith("docker run -d") and "candidate-" in c)
    gone = [i for i, c in enumerate(w.calls) if c.startswith("docker rm -f")]
    assert old < ranks < new and sum(ranks < i < new for i in gone) == 2
    assert all("--champion-ranks /work/champion_ranks.json" in c for c in w.calls if "/work/evaluate.py --url" in c)
    assert not list(ci.out_dir().rglob("champion_ranks.json"))


@pytest.mark.parametrize("trouble", ["no_image", "ranks_fail"])
def test_without_the_current_answers_the_gate_decides(w, trouble):
    """현행 판을 못 재면 인자를 빼고 부름. 관문이 '못 잼'으로 끝냄"""
    if trouble == "no_image":  # 다시 짓지도 못함
        w.kind, w.log.files["model.json"] = "model", b"other"
        w.images.discard(OLD)
    else:
        w.ranks_code = 2
    go("validate", "build")
    runs = [c for c in w.calls if "/work/evaluate.py --url" in c]
    assert len(runs) == 2 and not any("--champion-ranks" in c for c in runs)


def test_wiped_evidence_is_measured_again_from_the_current_image(w):
    """러너를 정리해 평가 기록만 지워짐(#626): 현행 판의 이미지가 같은 문제를 풀고, 관문에는 그 판의 모델 판을 넘김"""
    w.kind = "data"
    w.images.discard("my-namespace/fogmap-judge-evidence:0.1.0")
    assert go("validate", "build", "smoke", "record") == 0
    runs = [c for c in w.calls if "/work/evaluate.py --url" in c]
    assert len(runs) == 2 and all("--champion-model m-new " in c and "--champion-ranks /work/champion_ranks.json" in c for c in runs)
    assert not any("--champion /work" in c or "--champion-trouble" in c for c in runs)


@pytest.mark.parametrize("evidence", [True, False])
def test_a_lost_current_image_is_built_again_from_its_own_commit(w, evidence):
    """이미지까지 지워짐: 그 판의 커밋과 그 판의 모델 파일로 임시로 지어 풀게 하고 치움. 배포에 쓰는 이름은 만들지 않음"""
    w.kind = "data"
    w.images -= {OLD} if evidence else {OLD, "my-namespace/fogmap-judge-evidence:0.1.0"}
    assert go("validate", "build", "smoke", "record") == 0
    built, = [c for c in w.calls if c.startswith("docker build") and "fogmap-judge:champion-5" in c]
    assert "--build-arg VERSION=0.1.0 " in built and "champion_model" in built and "--target" not in built  # 다시 배우지 않음
    assert w.calls[w.calls.index(built) - 1].endswith("archive c0:service/judge")
    assert any(c.startswith("docker run -d") and c.endswith("fogmap-judge:champion-5") for c in w.calls)
    runs = [c for c in w.calls if "/work/evaluate.py --url" in c]
    assert len(runs) == 2 and all("--champion-ranks /work/champion_ranks.json" in c and "--champion-trouble" not in c for c in runs)
    assert not {OLD, "my-namespace/fogmap-judge:champion-5"} & w.images


@pytest.mark.parametrize("evidence", [True, False])
@pytest.mark.parametrize("differs", ["model", "data", "record"])
def test_a_current_version_that_cannot_be_made_the_same_says_what_to_do(w, evidence, differs):
    """다시 지을 것이 판 기록의 해시와 다르거나 학습 기록에 닿지 못하면 짓지 않음. 관문이 보류로 끝내고, 까닭과 할 일이 관문으로 감"""
    w.kind = "data"
    w.images -= {OLD} if evidence else {OLD, "my-namespace/fogmap-judge-evidence:0.1.0"}
    if differs == "model":
        w.log.files["model.json"] = MODEL_FILE + b" "
    elif differs == "data":
        w.log.files["card.json"] = json.dumps({**CARD, "data_hash": "e" * 64}).encode()
    else:
        def broken(*_):
            raise ci.Stop("닿지 못함")
        w.log.file = broken
    go("validate", "build")
    assert not any("fogmap-judge:champion-5" in c for c in w.calls)
    runs = [c for c in w.calls if "/work/evaluate.py --url" in c]
    assert len(runs) == 2 and all(f"--champion-trouble 현행 판의 이미지 {OLD} 이 러너에 없고 똑같이 다시 짓지도 못해" in c and "되살려야 함" in c for c in runs)
    assert all(("--champion /work/champion.json" in c) == evidence and "--champion-ranks" not in c for c in runs)


def test_scores_go_to_the_card_and_the_training_log(w):
    w.kind = "model"
    go("validate", "build")
    want = {"recall_at_5": 0.95, "precision_at_5": 0.5, "f1_at_5": 0.6, "accuracy_at_5": 0.7}  # 못 잰 roc_auc 는 뺌
    assert ci.load("card.json")["evaluation"] == {**want, "devset_sha": "d"} and w.log.logged == [("run-2", want)]


def test_unlogged_scores_do_not_stop_the_build(w):
    def broken(*_):
        raise ci.Stop("닿지 못함")
    w.kind, w.log.metrics = "model", broken
    assert go("validate", "build") == 0


def test_cpu_is_written_to_the_training_log_only_when_trained(w, monkeypatch):
    monkeypatch.setattr(ci, "cpu_kind", lambda: "arm64 M")
    w.kind = "model"
    assert go("validate", "build") == 0
    assert ci.load("stage.json")["cpu"] == "arm64 M" and w.log.params == [("run-2", "cpu", "arm64 M")]
    w.log.params.clear()
    w.images.discard(IMG)
    w.kind = "code"
    assert go("validate", "build") == 0 and w.log.params == []


def test_unlogged_cpu_does_not_stop_the_build(w):
    def broken(*_):
        raise ci.Stop("닿지 못함")
    w.kind, w.log.param = "model", broken
    assert go("validate", "build") == 0


def test_cpu_name_is_read_from_this_machine():
    got = ci.cpu_kind()
    assert got.startswith(platform.machine()) and "\n" not in got


@pytest.mark.parametrize("change, code, stage", [
    (dict(train_code=1), 1, "train"), (dict(train_code=2), 2, "train"),
    (dict(eval_code=1), 1, "evaluate"), (dict(eval_code=2), 2, "evaluate"), (dict(scan_code=1), 2, "evaluate"),
    (dict(peak=b""), 2, "train")])
def test_failed_build_has_no_final_name_but_is_recorded(w, change, code, stage):
    w.kind = "model"
    vars(w).update(change)
    assert go("validate", "build", "smoke", "record") == code
    assert IMG not in w.images and not any("candidate" in i for i in w.images)
    body = w.api.body("report")
    assert (body["stage_reached"], body["exit_code"], body["image_tag"]) == (stage, code, None)
    assert body["report"]["reasons"] or change == dict(eval_code=code)


def test_smoke_failure_takes_the_name_away(w):
    w.smoke_code = 1
    assert go("validate", "build", "smoke", "record") == 1
    assert not {IMG, "my-namespace/fogmap-judge-evidence:0.2.0"} & w.images
    body = w.api.body("report")
    assert (body["stage_reached"], body["exit_code"], body["image_tag"]) == ("smoke", 1, None)


@pytest.mark.skipif(not shutil.which("git"), reason="git 이 없음")
def test_build_source_is_the_committed_judge_folder(tmp_path, monkeypatch):
    """가짜 git 으로는 빈 묶음을 못 잡았다. 진짜 저장소에서 꺼내 본다"""
    judge, out = tmp_path / "service" / "judge", tmp_path / "out"
    (judge / "app").mkdir(parents=True)
    out.mkdir()
    (judge / "Dockerfile").write_text("FROM x", encoding="utf-8")
    (judge / "app" / "main.py").write_text("", encoding="utf-8")
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "t"]):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True)
    (judge / "not-committed").write_text("", encoding="utf-8")
    monkeypatch.setattr(ci, "SERVICE", tmp_path / "service")
    ci.committed_judge(out)
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == ["Dockerfile", "app/main.py"]


def test_stop_before_training_is_not_a_version(w):
    """학습 run 이 열리기 전에 멈추면 서버가 받지 않는 보고(422)를 보내지 않는다"""
    w.kind = "model"
    w.git_files = {}
    assert go("validate", "build", "record") == 2
    assert "report" not in [name for name, _ in w.api.calls] and IMG not in w.images


def test_build_that_died_is_held(w):
    assert go("validate", "record") == 0
    body = w.api.body("report")
    assert (body["stage_reached"], body["exit_code"]) == ("train", 2) and body["report"]["reasons"]


def test_report_fills_every_field_finish_asks_for(w):
    """빠지면 배포를 다 하고도 finish 가 409 라 되돌아간다(판 0.1.2). 필요한 칸은 서버 코드에서 읽어 어긋나면 드러나게 한다"""
    source = (SERVICE / "backend/src/fogmap_web/modules/m15_release/service.py").read_text(encoding="utf-8")
    need = re.findall(r'"(\w+)"', re.search(r"missing = \[k for k in \(([^)]*)\) if release\[k\] is None\]", source)[1])
    assert "seed" in need
    w.kind = "model"
    assert go("validate", "build", "smoke", "record") == 0
    body = w.api.body("report")
    sent = {**body["report"], "image_tag": body["image_tag"], "eval_report_ref": "서버가 채움"}
    assert [k for k in need if sent.get(k) is None] == []


def test_passed_gate_without_smoke_is_not_done(w):
    go("validate", "build", "record")
    body = w.api.body("report")
    assert (body["stage_reached"], body["exit_code"], body["image_tag"]) == ("evaluate", 2, None)


def test_changed_model_file_is_not_reused(w):
    w.log.files["model.json"] = b"other"
    assert go("validate", "build", "record") == 2
    assert w.api.body("report")["exit_code"] == 2 and IMG not in w.images


def test_containers_removed_and_tokens_not_in_arguments(w):
    go("validate", "build", "smoke")
    assert w.boxes and all(v is None for v in w.boxes.values())
    assert not any("FOGMAP_JUDGE_TOKEN=" in c for c in w.calls)


# ---------- release ----------

def ready(w):
    assert go("validate", "build", "smoke", "record") == 0
    w.api.calls.clear()


def test_release_in_order(w):
    running(w)
    ready(w)
    assert go("release") == 0
    assert w.api.names() == ["begin", "promoted", "finish"]
    assert w.deploy == IMG and w.log.alias == "3"  # 모델이 같아 별칭은 그대로
    assert w.api.body("finish")["previous_image_tag"] == OLD
    assert 'name: fogmap-judge-1' in w.applied and 'value: "dddddddd"' in w.applied and "__" not in w.applied


def test_first_release_moves_alias(w):
    first(w)
    ready(w)
    assert go("release") == 0
    assert w.log.moves == ["4"] and w.api.body("promoted")["mlflow_alias_version"] == "4"


def test_refused_begin_changes_nothing(w):
    running(w)
    ready(w)
    w.api.refuse = {"begin"}
    assert go("release") == 1
    assert w.deploy == OLD and w.log.moves == [] and w.api.names() == ["begin"]


@pytest.mark.parametrize("trouble, step", [("promoted", "promote"), ("rollout", "verify"), ("check", "verify"), ("finish", "verify")])
@pytest.mark.parametrize("is_first", [False, True])
def test_any_failure_restores_all_three(w, trouble, step, is_first):
    first(w) if is_first else running(w)
    if not is_first:
        w.kind = "model"  # 별칭도 움직이는 종류
    ready(w)
    if trouble == "rollout":
        w.sick = {IMG}
    elif trouble == "check":
        w.api.bad_checks = 4  # 처음 확인이 기다려 주는 만큼. 되돌린 뒤에는 다시 답한다
    else:
        w.api.refuse = {trouble}
    assert go("release") == 1
    assert (w.deploy, w.log.alias) == ((None, None) if is_first else (OLD, "3"))
    assert w.api.names()[-1] == "rolled-back" and w.api.body("rolled-back")["failed_step"] == step
    if trouble == "promoted":  # 멈춤이 먼저면 매니페스트를 적용하지 않는다
        assert w.applied is None


def test_one_failed_check_after_ready_is_a_failure(w, monkeypatch):
    running(w)
    ready(w)
    real, count = w.api.call, []

    def flaky(method, path, *a, **kw):
        if path == "/judge/check":
            count.append(1)
            if len(count) == 3:
                raise ci.ApiError("check 가 503", 503)
        return real(method, path, *a, **kw)
    monkeypatch.setattr(w.api, "call", flaky)
    assert go("release") == 1 and w.deploy == OLD


def test_failed_restore_leaves_lock_for_worker(w):
    running(w)
    ready(w)
    w.sick = {IMG, OLD}
    assert go("release") == 1
    assert "rolled-back" not in w.api.names()


def test_restore_skips_a_failed_version_in_between(w):
    """바로 앞 기록이 실패한 판이어도 직전 이미지로 간다."""
    w.deploy, w.sets, w.sick = OLD, [(1, OLD), (2, "my-namespace/fogmap-judge:0.1.5")], {IMG}
    ready(w)
    assert go("release") == 1 and w.deploy == OLD


@pytest.mark.parametrize("fault", ["ready_fail", "first_try_500", "predict_500"])
def test_fault_reaches_only_the_manifest(w, monkeypatch, fault):
    running(w)
    monkeypatch.setenv("R5_FAULT", fault)
    w.kind = "incident"
    ready(w)
    assert not any(fault in c for c in w.calls)
    assert go("release") == 0 and f'value: "{fault}"' in w.applied


# ---------- 저절로 승격 (결정 068) ----------

def test_waits_for_its_time_then_deploys(w, monkeypatch):
    running(w)
    ready(w)
    naps = []
    monkeypatch.setattr(ci.time, "sleep", naps.append)
    w.api.turns = [("wait", None), ("wait", None)]
    assert go("release") == 0 and w.deploy == IMG
    assert naps[:2] == [ci.TURN_SECONDS] * 2


@pytest.mark.parametrize("turns", [[("stop", "운영자가 멈춤")], [("wait", None), ("stop", "재지 못한 관문이 있어 보류")],
                                   [("stop", "운영자 승인을 기다림")]])
def test_stopped_version_ends_quietly(w, monkeypatch, capsys, turns):
    running(w)
    ready(w)
    monkeypatch.setattr(ci.time, "sleep", lambda _: None)
    w.api.turns = list(turns)
    assert go("release") == 0
    assert w.deploy == OLD and w.api.names() == [] and w.log.moves == []
    assert f"올리지 않음: {turns[-1][1]}" in capsys.readouterr().out


def test_stop_right_before_begin(w):
    """물었을 때는 go 였는데 잠금을 쥐기 직전에 멈춘 때. begin 이 거절하고, 까닭을 다시 물어 조용히 끝난다."""
    running(w)
    ready(w)
    w.api.turns, w.api.refuse = [("go", None), ("stop", "운영자가 멈춤")], {"begin"}
    assert go("release") == 0
    assert w.deploy == OLD and w.api.names() == ["begin"]


@pytest.mark.parametrize("cells", [{}, {"recall": "not_measured"}, {"recall": "pass", "p95": "fail"}])
def test_gate_report_is_read_again(w, cells):
    running(w)
    ready(w)
    path = ci.out_dir() / "eval_report.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "cells": cells}), encoding="utf-8")
    assert go("release") == 0 and w.deploy == OLD and w.api.calls == []


# ---------- rollback ----------

def test_rollback_goes_to_previous(w):
    w.deploy, w.sets, w.log.alias = IMG, [(1, OLD), (2, IMG)], "4"
    w.api.current["version_id"] = 8
    assert go("rollback") == 0
    assert (w.deploy, w.log.alias) == (OLD, "3")
    assert w.api.names() == ["current", "begin", "current", "rolled-back"]
    assert w.api.body("begin") == {"mode": "rollback"} and w.api.body("rolled-back")["failed_step"] == "operator"


@pytest.mark.parametrize("nth, moves", [(3, ["4"]), (4, ["3", "4"])])  # 이름표를 옮기기 직전에 앎, 옮긴 뒤 끝내려다 앎
def test_rollback_comes_home_when_the_target_is_barred_meanwhile(w, nth, moves):
    """바꾸는 사이 돌아갈 판이 배운 자료에 지워 달라는 요청이 옴. 본래 판이 답하는 것을 본 뒤 실패로 끝낸다."""
    w.deploy, w.sets, w.log.alias = IMG, [(1, OLD), (2, IMG)], "4"
    w.api.current |= {"version_id": 8, "image_tag": IMG, "alias_version": "4"}
    w.api.barred_from = nth
    assert go("rollback") == 1
    assert (w.deploy, w.log.alias, w.log.moves) == (IMG, "4", moves)
    last = w.api.calls[-1]
    assert last == ("rolled-back", {"lock_holder": "L", "reason": "지워 달라는 요청.", "failed_step": "barred"})
    assert [n for n, _ in w.api.calls[-3:-1]] == ["check", "check"]  # 그 앞에 웹에서 본래 판을 봄


def test_rollback_that_cannot_come_home_leaves_the_lock(w):
    """본래 판이 답하지 않으면 끝났다고 적지 않는다. 잠금이 만료되면 worker 가 잇는다."""
    w.deploy, w.sets = IMG, [(1, OLD), (2, IMG)]
    w.api.current |= {"version_id": 8, "image_tag": IMG, "alias_version": "4"}
    w.api.barred_from, w.sick = 3, {IMG}
    assert go("rollback") == 1 and "rolled-back" not in w.api.names() and w.log.moves == []


@pytest.mark.parametrize("trouble", ["web", "pod"])
@pytest.mark.parametrize("step", ["rollback", "release"])
def test_unverified_restore_is_not_recorded(w, trouble, step):
    """되돌린 판이 웹이나 파드에서 확인되지 않으면 끝났다고 적지 않고 잠금을 남긴다."""
    if step == "release":
        running(w)
        w.kind = "model"  # 별칭도 움직이는 종류
        ready(w)
        w.sick = {IMG}
    else:
        w.deploy, w.sets, w.api.current["version_id"] = IMG, [(1, OLD), (2, IMG)], 8
    w.api.bad_checks, w.mute = (99, False) if trouble == "web" else (0, True)
    assert go(step) == 1
    assert w.deploy == OLD and "rolled-back" not in w.api.names()
    assert w.log.moves == ([] if step == "rollback" else ["4"])  # 앞 판이 답하는 것을 보지 못했으면 별칭을 되돌리지 않는다


def test_leftover_pod_of_first_version_is_not_recorded(w):
    first(w)
    w.deploy, w.sets, w.stuck = IMG, [(1, IMG)], True
    w.api.current["expired_lock_version_id"] = 8
    assert go("rollback") == 1
    assert "rolled-back" not in w.api.names()


def test_rollback_cleans_a_dead_first_release(w):
    first(w)
    w.deploy, w.sets, w.log.alias = IMG, [(1, IMG)], "4"
    w.api.current["expired_lock_version_id"] = 8
    assert go("rollback") == 0
    assert (w.deploy, w.log.alias) == (None, None)
    assert w.api.body("rolled-back")["failed_step"] == "lock_expired"


def test_rollback_without_reason_or_version(w):
    running(w)
    w.api.refuse = {"begin"}
    assert go("rollback") == 1 and w.deploy == OLD and w.log.moves == []
    w.api.current = dict(EMPTY)
    assert go("rollback") == 1


@pytest.mark.parametrize("value", ["", "%%bad%%"])
def test_bad_kubeconfig_is_not_shown(w, monkeypatch, capfd, value):
    monkeypatch.setenv("KUBECONFIG_MY_NAMESPACE", value)
    assert go("rollback") == 1
    text = "".join(capfd.readouterr())
    assert "KUBECONFIG_MY_NAMESPACE" in text and "%%bad%%" not in text and "begin" not in w.api.names()


# ---------- 학습 기록 연결부와 이미지 안에서 도는 확인 ----------

def test_mlflow_calls(monkeypatch):
    """주소와 응답 꼴은 mlflow 3.19.0 서버에 실제로 불러 확인한 것(2026-12-22)."""
    seen, versions = [], []

    def call(self, method, path, body=None, missing_ok=()):
        seen.append((method, path.partition("?")[0].rpartition("mlflow/")[2], body))
        if "model-versions/search" in path:
            return json.dumps({"model_versions": versions} if versions else {}).encode()
        if "runs/get" in path:
            return json.dumps({"run": {"info": {"artifact_uri": "mlflow-artifacts:/1/r/artifacts"}}}).encode()
        if "model-versions/create" in path:
            versions.append({"version": "1"})
            return json.dumps({"model_version": {"version": "1"}}).encode()
        return b"{}"
    monkeypatch.setattr(ci.Mlflow, "call", call)
    log = ci.Mlflow("http://x")
    assert (log.model_version("r"), log.model_version("r")) == ("1", "1") and len(versions) == 1
    log.param("r", "cpu", "arm64 M")
    assert seen[-1] == ("POST", "runs/log-batch", {"run_id": "r", "params": [{"key": "cpu", "value": "arm64 M"}]})
    log.set_alias("1")
    log.set_alias(None)
    body = {"name": "fogmap-judge", "alias": "champion"}
    assert seen[-2:] == [("POST", "registered-models/alias", {**body, "version": "1"}), ("DELETE", "registered-models/alias", body)]


@pytest.fixture
def judge_server(monkeypatch):
    """SMOKE 가 부르는 8000번 자리의 가짜 판정 모델"""
    import http.server
    import threading
    state = {"open": False, "confidence": 0.5, "version": "0.2.0"}

    class Handler(http.server.BaseHTTPRequestHandler):
        def any(self):
            size = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(size)) if size else None
            status, out = 200, {"version": state["version"], "model_version": "m", "data_hash": "d"}
            if self.path != "/health":
                if not state["open"] and self.headers.get("Authorization") != "Bearer tok":
                    status, out = 401, {}
                elif self.path == "/predict":
                    out = {"confidence": state["confidence"]}
                else:
                    out = {"order": [{"index": i} for i in range(len(body["candidates"]))]}
            data = json.dumps(out).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = any

        def log_message(self, *_):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def run():
        card = {"model_version": "m", "data_hash": "d", "examples": [
            {"purpose": "p", "candidate": {"name": "a", "kind": None}, "confidence": 0.5}]}
        code = ci.SMOKE.replace(":8000", f":{srv.server_port}")
        return subprocess.run([sys.executable, "-c", code, "0.2.0", json.dumps(card)], capture_output=True, timeout=30,
                              env={**os.environ, "FOGMAP_JUDGE_TOKEN": "tok"}).returncode
    with contextlib.closing(types.SimpleNamespace(close=lambda: (srv.shutdown(), srv.server_close()))):
        yield state, run


@pytest.mark.parametrize("change, code", [({}, 0), ({"open": True}, 1), ({"confidence": 0.6}, 1), ({"version": "0.1.0"}, 1)])
def test_smoke_script_checks_contract(judge_server, change, code):
    state, run = judge_server
    state.update(change)
    assert run() == code


# ---------- 학습 데이터의 표(#636) ----------

def sent(w):
    """웹에 올린 표: (시작, 묶음들, 끝)"""
    calls = [(n, b) for n, b in w.api.calls if n in ("training-tables", "rows", "finish")]
    return calls[0][1], [b for n, b in calls if n == "rows"], calls[-1][0]


@pytest.fixture
def packs(monkeypatch):
    """러너의 자료 폴더. 판마다 MANIFEST 가 있다"""
    def fetch(version, folder):
        out = pathlib.Path(folder) / version
        out.mkdir(parents=True, exist_ok=True)
        for name in ("devset.jsonl", "pairs.jsonl"):
            (out / name).write_text("{}\n")
        (out / "MANIFEST.json").write_text(json.dumps({"data_hash": "d" * 64, "files": {"devset.jsonl": {"count": 561}, "pairs.jsonl": {"count": 5}}}))
        return out
    monkeypatch.setattr(ci, "fetch_data", fetch)


def test_the_table_alone_goes_up_in_order_without_learning(w, monkeypatch, packs):
    monkeypatch.setenv("JUDGE_TABLE", "base")
    monkeypatch.setattr(ci, "TABLE_BYTES", 600)
    assert ci.main(["table"]) == 0
    head, parts, last = sent(w)
    assert head == {"data_hash": "d" * 64, "web_data": None, "base_rows": 5, "row_count": 5, "study_count": 2, "exam_count": 561, "features": ["name", "desc"]} and last == "finish"
    assert len(parts) > 2 and [p["part"] for p in parts] == list(range(1, len(parts) + 1)) and all(len(json.dumps(p)) < 700 for p in parts)
    assert [r["no"] for p in parts for r in p["rows"]] == [1, 2, 3, 4, 5]
    seen = set()
    for p in parts:  # 줄이 가리키는 연구가 늘 먼저이거나 함께 감
        seen |= {s["no"] for s in p["studies"]}
        assert {r["study"] for r in p["rows"]} <= seen
    assert not any("--target model" in c or "evaluate.py" in c for c in w.calls) and [c for c in w.calls if "table.Dockerfile" in c and "--no-cache-filter made" in c]


def test_the_table_of_a_web_version_tells_which_rows_were_added(w, monkeypatch, packs, tmp_path):
    monkeypatch.setenv("JUDGE_TABLE", "feedbeef")
    asked = []

    def merged(data8, base, folder, out):
        """저장소에 적힌 바탕의 수(9)와 달리, 바탕에서 줄이 지워져 셋만 남은 자료"""
        asked.append((data8, base))
        man = json.loads((folder / "MANIFEST.json").read_text())
        (folder / "MANIFEST.json").write_text(json.dumps({**man, "base_rows": 3}))
        return folder, {}
    monkeypatch.setattr(ci, "merged", merged)
    made = json.loads((ci.JUDGE / "MANIFEST.json").read_text(encoding="utf-8"))
    (ci.JUDGE / "MANIFEST.json").write_text(json.dumps({**made, "pack": {"files": {"pairs.jsonl": {"count": 9}}}}))
    assert ci.main(["table"]) == 0
    assert asked[0][0] == "feedbeef" and (sent(w)[0]["web_data"], sent(w)[0]["base_rows"]) == ("feedbeef", 3)


@pytest.mark.parametrize("wanted", ["", "latest", "../base", "0A1B2C3D"])
def test_the_table_job_minds_what_it_was_told(w, monkeypatch, packs, wanted):
    monkeypatch.setenv("JUDGE_TABLE", wanted)
    assert ci.main(["table"]) == 1 and w.api.calls == []


@pytest.mark.parametrize("breaks", [None, "docker", "api"])
def test_a_learned_version_sends_its_table_and_goes_on_without_it(w, packs, breaks, capsys):
    w.kind, w.table = "model", breaks != "docker"
    if breaks == "api":
        w.api.refuse = {"training-tables"}
    assert go("validate", "build") == 0
    assert any(n == "finish" for n, _ in w.api.calls) is (breaks is None) and ("표를 올리지 못함" in capsys.readouterr().out) is (breaks is not None)


def loads(monkeypatch, *values):
    left = list(values)
    monkeypatch.setattr(ci.os, "getloadavg", lambda: (float(left.pop(0) if len(left) > 1 else left[0]), 0.0, 0.0), raising=False)


def test_a_busy_server_is_waited_for(w, monkeypatch):
    """부하가 코어의 수보다 많으면 기다리고, 덜 붐비면 그대로 이어 감"""
    waits = []
    loads(monkeypatch, 200, 31, 30)
    ci.wait_for_room(waits.append)
    assert waits == [ci.BUSY_LOOK_S] * 2


def test_a_server_that_stays_busy_is_not_loaded_more(w, monkeypatch, capsys):
    """끝내 붐비면 학습을 시작하지 않고 까닭을 말함. 기다림은 작업의 시간 한도(15분) 안"""
    loads(monkeypatch, 200)
    assert go("validate") == 1 and ci.load("run.json") is None and not [c for c in w.calls if c.startswith("docker build")]
    assert "서버가 붐벼" in capsys.readouterr().err and ci.BUSY_WAIT_S < 15 * 60
    waits = []
    with pytest.raises(ci.Stop, match="부하 200, 코어 30"):
        ci.wait_for_room(waits.append)
    assert sum(waits) == ci.BUSY_WAIT_S


def test_the_table_waits_too(w, monkeypatch):
    loads(monkeypatch, 200)
    monkeypatch.setenv("JUDGE_TABLE", "base")
    assert ci.main(["table"]) == 1 and not [c for c in w.calls if c.startswith("docker")]


def test_boxes_that_measure_use_a_few_cores(w):
    """관문이 문제를 푸는 상자도 상한 안에서. 후보와 현행 판의 상자는 배포와 같은 코어 하나"""
    assert go("validate", "build") == 0
    boxes = [c for c in w.calls if c.startswith(("docker create", "docker run -d")) and ("/work/evaluate.py" in c or "--memory" in c)]
    assert len(boxes) >= 4 and all(f"--cpus {ci.CORES} " in c if "/work/evaluate.py" in c else "--cpus 1 " in c for c in boxes)
