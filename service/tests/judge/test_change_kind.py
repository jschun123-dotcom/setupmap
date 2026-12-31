"""변화 종류(contracts/judge-api.md 표). 학습할지를 정하므로 못 정하면 멈춤"""
import hashlib
import json
import subprocess

import change_kind as ck
import pytest


@pytest.mark.parametrize("changed,want", [
    ([], "redeploy"), (["VERSION"], "redeploy"), (["VERSION", "evaluate.py"], "redeploy"), (["check.py"], "redeploy"), (["unseen.py", "unseen.Dockerfile"], "redeploy"), (["table.py", "table.Dockerfile"], "redeploy"),
    (["VERSION", "app/main.py"], "code"), (["Dockerfile"], "code"), (["k8s/service.yaml"], "code"), (["requirements-serve.txt"], "code"),
    (["DATA_VERSION", "VERSION"], "data"), (["DATA_VERSION", "MANIFEST.json"], "data"), (["VERSION", "Makefile"], "redeploy"),
    (["train.py"], "model"), (["model_config.yaml"], "model"), (["requirements-train.txt"], "model"),
    (["app/main.py", "DATA_VERSION"], "mixed"), (["train.py", "DATA_VERSION"], "mixed"), (["train.py", "app/main.py"], "mixed"),
    (["app/encoder.py", "VERSION"], "model"), (["app/model.py"], "model"), (["train.py", "app/model.py"], "model"),  # 옛 모델을 못 읽음
    (["app/model.py", "app/main.py"], "mixed"), (["app/examples.py"], "code"),
])
def test_table(changed, want):
    assert ck.kind_of(changed) == want


def test_training_kinds():
    assert set(ck.TRAIN_KINDS) == {"baseline", "data", "model", "mixed"} and set(ck.TRAIN_KINDS) < set(ck.KINDS)


@pytest.mark.parametrize("changed", [["gate.yaml"], ["checks.yaml"], ["new.py"], ["app.py"]])
def test_unknown_file_stops(changed):
    with pytest.raises(ck.KindError):
        ck.kind_of(changed)


def test_gate_may_change_only_in_the_one_decided_way(tmp_path, monkeypatch, capsys):
    """결정 098, 101(R6 부터). 앞 파일에서 지금 파일로만. 다른 값으로, 또는 그 뒤에 다시 바꾸면 멈춤"""
    now = (ck.HERE / "gate.yaml").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(now).hexdigest() == ck.GATE_ONCE[1]
    old = b"old gate\n"
    monkeypatch.setattr(ck, "GATE_ONCE", (hashlib.sha256(old).hexdigest(), ck.GATE_ONCE[1]))
    folder = tmp_path / "judge"
    folder.mkdir()

    def git(*a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *a],
                              cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()

    def commit(gate, data):
        (folder / "gate.yaml").write_bytes(gate)
        (folder / "DATA_VERSION").write_text(data)
        git("add", "-A")
        git("commit", "-qm", "x")
        return git("rev-parse", "HEAD")
    git("init", "-q")
    first, second, third = commit(old, "a"), commit(now, "b"), commit(now.replace(b"R4: 0.5", b"R4: 0.4"), "c")
    monkeypatch.setattr(ck, "changed_files", lambda b, h, f=ck.changed_files: f(b, h, folder))
    monkeypatch.setattr(ck, "allowed_gate", lambda b, h, f=ck.allowed_gate: f(b, h, folder))
    assert ck.main(["--base", first, "--head", second]) == 0 and capsys.readouterr().out == "data\n"  # 게이트가 함께 바뀌어도 data 로 남음
    assert ck.main(["--base", second, "--head", third]) == 2 and ck.main(["--base", first, "--head", third]) == 2


@pytest.mark.parametrize("change,want", [
    ({"shape": {"now": 2}}, "redeploy"),                          # 재서 적는 칸만 바뀜: 다시 학습하지 않음
    ({"shape": {"now": 2}, "pack": {"data_hash": "b"}}, "data"),  # 자료도 바뀜
    ({"seed": 1}, "data"), ({"test_hash": "t2"}, "data"), ({"other": 1}, "data"),  # 정하지 않은 칸은 자료로 봄
    (None, "data"),                                               # 파일이 없어짐
])
def test_notes_in_the_manifest_do_not_retrain(tmp_path, monkeypatch, capsys, change, want):
    """#522: 누락률과 글 길이를 적는 것만으로 '자료가 바뀜'이 되면 학습과 승격이 다시 돎"""
    def git(*a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *a],
                              cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()

    def commit(man):
        path = tmp_path / "MANIFEST.json"
        if man is None:
            path.unlink()
        else:
            path.write_text(json.dumps(man))
        git("add", "-A")
        git("commit", "-qm", "x")
        return git("rev-parse", "HEAD")
    git("init", "-q")
    old = {"seed": 0, "test_hash": "t", "pack": {"data_hash": "a"}}  # 떠 있는 판의 커밋에는 shape 칸이 없음
    base, head = commit(old), commit(change and {**old, **change})
    monkeypatch.setattr(ck, "changed_files", lambda b, h, f=ck.changed_files: f(b, h, tmp_path))
    monkeypatch.setattr(ck, "only_notes", lambda b, h, f=ck.only_notes: f(b, h, tmp_path))
    assert ck.main(["--base", base, "--head", head]) == 0 and capsys.readouterr().out == want + "\n"


def test_incident():
    assert ck.kind_of(["VERSION"], fault=True) == "incident"
    with pytest.raises(ck.KindError):
        ck.kind_of(["VERSION", "app/main.py"], fault=True)


def test_reads_git_history(tmp_path, monkeypatch, capsys):
    def git(*a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *a],
                              cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()

    def commit(**files):
        for name, text in files.items():
            p = tmp_path / name.replace("__", "/").replace("_DOT_", ".")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        git("add", "-A")
        git("commit", "-qm", "x")
        return git("rev-parse", "HEAD")
    git("init", "-q")
    base = commit(service__judge__VERSION="1", service__judge__train_DOT_py="a", web="1")
    commit(service__judge__DATA_VERSION="x")                       # 떨어진 앞 파이프라인의 변화도 빠뜨리지 않음
    commit(service__judge__VERSION="2", web="2")
    monkeypatch.setattr(ck, "changed_files", lambda b, h, f=ck.changed_files: f(b, h, tmp_path / "service" / "judge"))
    assert ck.main(["--base", base]) == 0 and capsys.readouterr().out == "data\n"
    git("mv", "service/judge/train.py", "service/judge/VERSION2")
    git("commit", "-qm", "x")
    assert ck.main(["--base", base]) == 2                          # 이름을 바꿔도 두 파일로 봄
    assert ck.main(["--base", "0" * 40]) == 2
    capsys.readouterr()
    assert ck.main(["--base", ""]) == 0 and capsys.readouterr().out == "baseline\n"
