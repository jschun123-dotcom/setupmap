"""judge/Makefile: 단계의 차례, 관문이 떨어졌을 때, CI 와 같은 스크립트를 같은 인자로 부르는가. 스크립트는 가짜로 바꿔 부른 것만 적는다"""
import json
import os
import re
import shutil
import subprocess
import sys

import change_kind
import check
import evaluate
import judgekit as kit
import prepare_exclude
import pytest
import train

TEXT = (kit.JUDGE / "Makefile").read_text(encoding="utf-8")
PACK = ("MANIFEST.json", "pairs.jsonl", "devset.jsonl", "exclude_ids.json")
TARGETS = ["prepare", "train", "check", "evaluate", "register", "deploy", "verify", "rollback"]
# 진짜 스크립트와 같은 파일을 남기고, 떨어지면 관문처럼 보고서를 쓴 뒤 그 끝 코드로 끝난다
FAKE = """
import hashlib, json, os, pathlib, sys
here = pathlib.Path(__file__).parent
name, args = pathlib.Path(sys.argv[1]).name, sys.argv[2:]
with open(here / "calls.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps([name, *args]) + chr(10))
code = int(os.environ.get("FAIL_" + name.partition(".")[0].upper(), "0"))
print("result of", name)
if os.environ.get("KILL") == name:
    os.kill(os.getpid(), 9)
if name == "train.py":
    out = pathlib.Path(args[args.index("--out") + 1])
    (out / "stage.json").write_text(json.dumps({"exit_code": code, "reasons": ["겹침"] if code else []}))
    if not code:
        (out / "model.json").write_text("model")
        (out / "card.json").write_text(json.dumps({"model_sha256": hashlib.sha256(b"model").hexdigest()}))
if name == "check.py" and not code:
    out = pathlib.Path(args[args.index("--out") + 1], "reports")
    out.mkdir(exist_ok=True)
    (out / "checks.json").write_text(json.dumps({"result": "pass", "exit_code": 0, "checks": [{"name": "x"}]}))
if name == "evaluate.py":
    pathlib.Path(args[args.index("--out") + 1]).write_text(json.dumps({"exit_code": code}))
sys.exit(code)
"""


def test_every_step_has_a_rule():
    """make 가 없는 곳에서도 봄: 앞의 네 단계마다 산출 파일의 규칙이 하나씩 있고, 그 규칙이 제 스크립트를 부름"""
    made = {"prepare": ("READY", "prepare_exclude.py"), "train": ("CARD", "train.py"), "check": ("CHECKED", "check.py"), "evaluate": ("METRICS", "evaluate.py")}
    before = {"train": "READY", "check": "CARD", "evaluate": "CHECKED"}
    for step, (name, script) in made.items():
        assert re.search(rf"^{step}: \$\({name}\)$", TEXT, re.M), step
        rules = re.findall(rf"^\$\({name}\): (.*)\n((?:\t.*\n)+)", TEXT, re.M)
        assert len(rules) == 1 and f"$(PY) {script} " in rules[0][1], step
        assert step not in before or f"$({before[step]})" in rules[0][0], step


def test_only_old_make_syntax():
    """수업 서버의 make 는 3.81. 뒤에 생긴 문법을 쓰면 거기서만 깨진다"""
    assert not re.search(r"^\.(ONESHELL|RECIPEPREFIX)|::=|!=|&:|\$\((file|guile) ", TEXT, re.M)
    assert not re.search(r"^ +\S", TEXT, re.M)                         # 명령 줄이 공백으로 시작
    assert not re.search(r"^[A-Z_]+ *[?:]?=.*#", TEXT, re.M)           # 변수 줄 끝 주석
    assert re.search(r"^\.DELETE_ON_ERROR:$", TEXT, re.M)
    phony = re.search(r"^\.PHONY:(.*)$", TEXT, re.M)[1].split()
    assert set(phony) == {"pipeline", "always", "capped", *TARGETS} and all(re.search(rf"^{t}:", TEXT, re.M) for t in phony)


@pytest.fixture
def make(tmp_path):
    if not shutil.which("make"):
        pytest.skip("make 가 없음")
    judge = tmp_path / "service" / "judge"
    shutil.copytree(kit.JUDGE, judge, ignore=shutil.ignore_patterns("__pycache__", "judge-out"))
    version = (judge / "DATA_VERSION").read_text(encoding="utf-8").strip()
    data = tmp_path / "service" / "data" / version
    data.mkdir(parents=True)
    for name in PACK:
        (data / name).write_text("{}")
    (tmp_path / "fake.py").write_text(FAKE, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("MAKEFLAGS", "JUDGE_OUT", "FOGMAP_TRAIN_DATA_DIR")}

    def run(*args, **fail):
        (tmp_path / "calls.jsonl").unlink(missing_ok=True)
        p = subprocess.run(["make", "--no-print-directory", f"PY={sys.executable} {tmp_path / 'fake.py'}", *([] if shutil.which("taskset") else ["CORES=all"]), *args], cwd=judge,
                           env={**env, **{k: str(v) for k, v in fail.items()}}, capture_output=True, text=True, encoding="utf-8")
        log = tmp_path / "calls.jsonl"
        run.calls = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
        return p
    run.out, run.version, run.data = judge / "judge-out", version, data
    return run


def test_heavy_steps_run_on_a_few_cores_only():
    """함께 쓰는 서버의 CPU 를 모두 쓰지 않게(#676): 무거운 셈은 어느 이미지에서나 상한을 지나서만 부른다"""
    assert re.search(r"^CORES \?= 4$", TEXT, re.M)
    for script in ("train.py", "check.py"):
        assert re.findall(rf"^\t(.*)\$\(PY\) {script} ", TEXT, re.M) == ["$(CAPPED) "], script
    for name, script in (("unseen.Dockerfile", "unseen.py"), ("table.Dockerfile", "table.py")):
        text = (kit.JUDGE / name).read_text(encoding="utf-8")
        assert re.findall(rf"[^\n]*python (?:judge/)?{script} ", text) == [next(x for x in text.splitlines() if script in x and "RUN=" in x).partition("--data")[0]]
        assert f'make -s -C judge capped PY=python RUN="python {script} ' in text


PROBE = """import os, subprocess, sys
print(sorted(os.sched_getaffinity(0)), os.nice(0), sys.argv[1:], flush=True)
sys.exit(7 if "child" in sys.argv else subprocess.run([sys.executable, __file__, "child"]).returncode)
"""
needs_taskset = pytest.mark.skipif(not shutil.which("taskset"), reason="코어를 묶을 수 있는 곳(리눅스)에서만")


@needs_taskset
def test_the_cap_reaches_the_program_and_its_children(make, tmp_path):
    """묶은 코어가 그 프로그램과, 그것이 다시 띄운 프로그램(현행 판을 재는 것)에도 듣고, 끝 코드와 빈칸 든 인자는 그대로"""
    probe = tmp_path / "probe.py"
    probe.write_text(PROBE)
    p = subprocess.run(["make", "-s", "capped", f"PY={sys.executable}", "CORES=1", f"RUN={sys.executable} {probe} 'a b'"], cwd=make.out.parent, capture_output=True, text=True)
    first, child = p.stdout.splitlines()
    one = str(sorted(os.sched_getaffinity(0))[:1])
    assert first.startswith(one) and child.startswith(one) and int(first.split()[1]) >= 10 and "['a b']" in first and p.returncode != 0 and "7" in p.stderr


def capped(make, tmp_path, told, want="4", has=True):
    """taskset 을 가짜로 바꿔, 허용된 코어가 told 일 때 무엇으로 묶나. 가짜는 받은 코어를 찍고 명령을 돌린다"""
    bins = tmp_path / "bin"
    bins.mkdir()
    for name in ("make", "sh", "sed", "tr", "seq", "head", "paste", "nice", "echo", "cat"):
        (bins / name).symlink_to(shutil.which(name))
    if has:
        (bins / "taskset").write_text(f"#!/bin/sh\nif [ \"$1\" = -cp ]; then echo \"pid $2's current affinity list: {told}\"; else echo \"cores $2\"; shift 2; exec \"$@\"; fi\n")
        (bins / "taskset").chmod(0o755)
    return subprocess.run(["make", "-s", "capped", f"CORES={want}", "RUN=echo ran"], cwd=make.out.parent, env={"PATH": str(bins)}, capture_output=True, text=True, encoding="utf-8")


@pytest.mark.parametrize("told,cores", [("0-29", "0,1,2,3"), ("8-11", "8,9,10,11"), ("8-9,14,20-22", "8,9,14,20"), ("5", "5"), ("1-9:2", "1,3,5,7")])
def test_cores_are_chosen_from_those_it_may_use(make, tmp_path, told, cores):
    """러너가 준 코어의 번호가 0부터가 아닐 수 있다. 0~3 으로 못 박으면 시작조차 못 한다"""
    p = capped(make, tmp_path, told)
    assert (p.returncode, p.stdout.split("\n")[:2]) == (0, [f"cores {cores}", "ran"]), p.stderr


@pytest.mark.parametrize("told,want,has", [("0-29", "4", False), ("", "4", True), ("0-29", "", True)])
def test_nothing_runs_without_a_cap(make, tmp_path, told, want, has):
    p = capped(make, tmp_path, told, want, has)
    assert p.returncode != 0 and "ran" not in p.stdout and "묶지 못해" in p.stderr


def test_running_without_a_cap_is_only_by_choice(make, tmp_path):
    p = capped(make, tmp_path, "0-29", "all", has=False)
    assert (p.returncode, p.stdout) == (0, "ran\n")
    for name in ("Dockerfile", "unseen.Dockerfile", "table.Dockerfile"):
        assert "CORES" not in (kit.JUDGE / name).read_text(encoding="utf-8"), name  # CI 는 기본값(넷)으로만


def names(make):
    return [c[0] for c in make.calls]


def test_pipeline_runs_in_order_once(make):
    p = make("pipeline", "KIND=baseline")
    assert p.returncode == 0, p.stderr
    assert names(make) == ["prepare_exclude.py", "train.py", "check.py", "evaluate.py"]
    assert (make.out / "eval_report.json").exists() and "result of prepare_exclude.py" in p.stdout
    assert make("pipeline", "KIND=baseline").returncode == 0 and names(make) == ["evaluate.py"]  # 바뀐 것이 없으면 다시 배우지 않고, 관문만 늘 다시 잼


@pytest.mark.parametrize("change", ["URL=http://other", "KIND=data", "CHAMPION=old.json", "CHAMPION_RANKS=ranks.json", "MEMORY_BYTES=9", "IMAGE_BYTES=9"])
def test_new_conditions_are_measured_again(make, change):
    """지난번에 통과한 보고서가 새것이어도 새 조건으로 다시 재고, 떨어지면 떨어짐"""
    assert make("evaluate", "KIND=baseline").returncode == 0
    assert make("evaluate", "KIND=baseline", change).returncode == 0 and change.split("=")[1] in make.calls[-1]
    assert make("evaluate", "KIND=baseline", change, FAIL_EVALUATE=1).returncode != 0 and not (make.out / "eval_report.json").exists()


@pytest.mark.parametrize("name", PACK)
def test_a_deleted_data_file_stops_everything(make, name):
    assert make("pipeline", "KIND=baseline").returncode == 0
    (make.data / name).unlink()
    p = make("pipeline", "KIND=baseline")
    assert p.returncode != 0 and make.calls == [] and name in p.stderr
    assert not [f for f in ("prepare.txt", "card.json", "checked.txt", "eval_report.json") if (make.out / f).exists()]  # 지난번에 통과한 결과가 남지 않음


@pytest.mark.parametrize("target", ["register", "deploy"])
@pytest.mark.parametrize("name", PACK)
def test_results_of_a_deleted_data_file_are_not_used(make, name, target):
    """앞의 단계를 다시 부르지 않고 바로 올리려 해도 거절. 결과 파일은 그대로 둠(CI 가 남긴 것일 수 있음)"""
    make.out.mkdir()
    for f in ("run", "eval_report", "card", "smoke", "record"):
        (make.out / f"{f}.json").write_text("{}")
    assert make(target).returncode == 0 and len(make.calls) == 1
    (make.data / name).unlink()
    p = make(target)
    assert p.returncode != 0 and make.calls == [] and name in p.stderr and (make.out / "eval_report.json").exists()


def test_another_encoder_is_taught_again(make, tmp_path):
    """자리가 바뀌거나, 자리는 같은데 내용이 바뀌면 다시 학습. 그대로면 관문만"""
    for n in ("one", "two"):
        (tmp_path / n / "sub").mkdir(parents=True)
        (tmp_path / n / "sub" / "model.onnx").write_text("같은 크기 1")
    ask = lambda n: (make("pipeline", "KIND=baseline", f"ENCODER={tmp_path / n}").returncode, "train.py" in names(make))  # noqa: E731
    assert [ask("one"), ask("one"), ask("two"), ask("two")] == [(0, True), (0, False), (0, True), (0, False)]
    (tmp_path / "two" / "sub" / "model.onnx").write_text("같은 크기 2")
    assert [ask("two"), ask("two")] == [(0, True), (0, False)]
    (tmp_path / "two" / "sub" / "model.onnx").write_text("같은 크기 3")
    assert make("pipeline", "KIND=baseline", f"ENCODER={tmp_path / 'two'}", FAIL_TRAIN=1).returncode != 0 and not (make.out / "eval_report.json").exists()


def test_scripts_take_these_arguments(make):
    """가짜가 받은 인자를 진짜 스크립트의 해석기에 넣어 본다"""
    make("evaluate", "KIND=data", "CHAMPION=old.json", "CHAMPION_RANKS=ranks.json", "MEMORY_BYTES=5", "IMAGE_BYTES=6", "ENCODER=/e")
    folder = f"../data/{make.version}"
    (_, *prepared), (_, *trained), (_, *checked), (_, *evaluated) = make.calls
    assert prepared == [folder] and callable(prepare_exclude.main)
    t, c, e = train.parse(trained), check.parse(checked), evaluate.parse(evaluated)
    assert (c.data, c.encoder, c.out) == (folder, "/e", "judge-out")
    assert (t.data, t.encoder, t.out) == (folder, "/e", "judge-out")
    assert (e.kind, e.champion, e.champion_ranks, e.memory_bytes, e.image_bytes, e.encoder) == ("data", "old.json", "ranks.json", 5, 6, "/e")
    assert (e.devset, e.pairs, e.card) == (f"{folder}/devset.jsonl", f"{folder}/pairs.jsonl", "judge-out/card.json")
    assert e.kind in change_kind.KINDS


@pytest.mark.parametrize("step, ran", [("PREPARE_EXCLUDE", 1), ("TRAIN", 2), ("CHECK", 3), ("EVALUATE", 4)])
@pytest.mark.parametrize("code", [1, 2])
def test_a_failure_stops_the_rest_and_leaves_no_metrics(make, step, ran, code):
    assert make("pipeline", "KIND=baseline").returncode == 0
    (make.out.parent / "gate.yaml").touch()  # 지난번에 통과한 결과가 있는 채로 다시
    p = make(*TARGETS, "KIND=baseline", **{f"FAIL_{step}": code})
    assert p.returncode != 0 and len(make.calls) == ran
    assert not (make.out / "eval_report.json").exists()
    if step == "PREPARE_EXCLUDE":  # 떨어진 까닭은 화면에 남고 파일은 남지 않음
        assert "result of prepare_exclude.py" in p.stdout and not (make.out / "prepare.txt").exists()
    # 다음 make 도 관문을 건너뛰지 않음. 배포는 부르지 않음
    assert make("register").returncode != 0 and make("deploy").returncode != 0 and make.calls == []
    assert make("pipeline", "KIND=baseline").returncode == 0 and names(make)[-1] == "evaluate.py"


@pytest.fixture
def image(make, tmp_path):
    """Dockerfile 의 학습 단계 명령을 그대로 돌림. 이미지 속 자리와 python 만 이곳의 것으로 바꿈"""
    text = (kit.JUDGE / "Dockerfile").read_text(encoding="utf-8")
    line = re.search(r"^RUN --mount=type=bind,from=data,target=/data \\\n((?:.*\\\n)+.*)$", text, re.M)[1].replace("\\\n", " ")
    out, python = tmp_path / "out", sys.executable
    fake = f'PY="{python} {tmp_path / "fake.py"}"'
    for old, new in (("/data/$DATA_VERSION", str(make.data)), ("/out", str(out)), ("PY=python", fake), ("python keep_checked.py", f"{python} keep_checked.py")):
        assert old in line, old
        line = line.replace(old, new)

    def run(**env):
        shutil.rmtree(out, ignore_errors=True)
        (tmp_path / "calls.jsonl").unlink(missing_ok=True)
        p = subprocess.run(["sh", "-c", line], cwd=make.out.parent, capture_output=True, text=True, encoding="utf-8",
                           env={**{k: v for k, v in os.environ.items() if k not in ("MAKEFLAGS", "JUDGE_OUT")}, "GIT_SHA": "abc", **env})
        make.calls = [json.loads(x) for x in (tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
        return p, json.loads((out / "stage.json").read_text(encoding="utf-8")), {f for f in ("model.json", "card.json") if (out / f).exists()}
    return run


def test_image_build_calls_train_then_check_only(make, image):
    p, stage, left = image()
    assert p.returncode == 0 and names(make) == ["train.py", "check.py"], p.stderr
    assert stage["exit_code"] == 0 and left == {"model.json", "card.json"}
    t = train.parse(make.calls[0][1:])
    assert t.git_sha == "abc" and (t.data, t.encoder) == (str(make.data), "/encoder") and check.parse(make.calls[1][1:]).data == t.data


@pytest.mark.parametrize("env, code, why", [
    ({"KILL": "check.py"}, 2, "make 끝 코드"),     # 메모리가 모자라 점검이 강제로 죽음: 학습의 성공 기록과 모델이 남아 있던 자리
    ({"FAIL_CHECK": "2"}, 2, "make 끝 코드"),
    ({"KILL": "train.py"}, 2, "make 끝 코드"),
    ({"FAIL_TRAIN": "1"}, 1, "겹침"),              # 학습이 적은 까닭과 끝 코드는 그대로
])
def test_image_has_no_model_unless_the_check_passed(image, env, code, why):
    """짓기는 이어져 stage.json 을 꺼낼 수 있되, 최종 이미지가 가져갈 모델과 카드가 없음"""
    p, stage, left = image(**env)
    assert p.returncode == 0 and left == set() and stage["exit_code"] == code and why in " ".join(stage["reasons"]), p.stderr


def test_server_steps_call_the_ci_commands(make):
    assert make("deploy").returncode != 0 and make.calls == []
    make.out.mkdir()
    for name in ("run", "eval_report", "card", "smoke", "record"):
        (make.out / f"{name}.json").write_text("{}")
    for target, want in {"register": ["judge_ci.py", "record"], "deploy": ["judge_ci.py", "release"], "rollback": ["judge_ci.py", "rollback"]}.items():
        assert make(target).returncode == 0 and make.calls == [want]
    assert make("verify").returncode != 0 and make.calls == []
    assert make("verify", "NAME=R1", "EVIDENCE=e").returncode == 0 and make.calls == [["judge_drill.py", "check", "R1", "e"]]


def test_the_training_image_has_every_file_it_runs():
    """학습 이미지는 파일을 하나씩 골라 복사한다. 거기 없는 파일을 가져다 쓰면 서버에서만 멈춘다(#676 에서 그럴 뻔함)"""
    stage = (kit.JUDGE / "Dockerfile").read_text(encoding="utf-8").split("AS train")[1].split("\nFROM ")[0]
    inside = {name for line in re.findall(r"^COPY (?!--from)(.+) \S+$", stage, re.M) for name in line.split()}
    here = {p.stem for p in kit.JUDGE.glob("*.py")}
    look, seen = ["train.py", "check.py", "keep_checked.py"], set()
    while look:
        name = look.pop()
        assert name in inside, name
        seen.add(name)
        used = re.findall(r"^\s*(?:import|from) (\w+)", (kit.JUDGE / name).read_text(encoding="utf-8"), re.M)
        look += [f"{x}.py" for x in used if x in here and f"{x}.py" not in seen]
    assert len(seen) > 3 and "app/" in inside
    assert not re.search(r"\w\.sh\b", TEXT)  # 상한이 이미지에 없는 스크립트에 기대지 않음
