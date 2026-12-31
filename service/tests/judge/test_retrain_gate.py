"""웹의 [다시 학습]에서 게이트까지(#631): 웹에서 더한 줄이 있고 현행 판의 평가 기록이 러너에 없을 때 열세 칸이 모두 값으로 판정되는가.

judge_ci.py 의 unseen 과 evaluate, training_merge.py, unseen.py, evaluate.py, 서버의 judge_gate.py 는 진짜. 가짜는 도커(명령을 이 PC 의 파이썬으로 옮김), 자료, 임베딩뿐
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import types
from pathlib import Path

import evaluate as ev
import judgekit as kit
import pytest
import train
import unseen
import yaml
from app import model
from test_unseen import folder

SERVICE = kit.JUDGE.parent
DOMAINS, KINDS = ("space", "bio", "traffic", "language", "medical"), ("task", "package", "method")
CANDIDATE, CHAMPION = "fake-judge:candidate-1", "fake-judge:0.1.7"


def load(name, path, package=None):
    spec = importlib.util.spec_from_file_location(name, path)
    got = importlib.util.module_from_spec(spec)
    if package:
        got.__package__ = package
    spec.loader.exec_module(got)
    return got


ci = load("judge_ci_retrain", SERVICE / "scripts" / "judge_ci.py")


@pytest.fixture
def server(monkeypatch):
    """서버의 judge_gate.py. 숫자를 보는 함수만 쓰므로 서버의 다른 의존성(DB 등)은 빈 것으로 채움"""
    for name in ("srv", "srv.api", "srv.api.errors", "srv.db", "srv.modules", "srv.modules.m14"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    sys.modules["srv.api.errors"].Invalid, sys.modules["srv.db"].Db = ValueError, object
    return load("srv.modules.m14.judge_gate", SERVICE / "backend/src/fogmap_web/modules/m14_scoring/judge_gate.py", "srv.modules.m14")


def base_rows():
    """도메인 다섯, 저마다 연구 서른, 연구마다 세 종류"""
    out = []
    for name in DOMAINS:
        for n in range(30):
            for kind in KINDS:
                for k in range(5):
                    used = {"label": 1, "label4": "used"} if k < 3 else {"label": 0, "label4": "unknown"}
                    topic = kit.TOPICS[(n + (0 if k < 3 else k + 3)) % 12]
                    out.append({"repo": f"fake/{name}{n}", "paper": f"{name}{n}", "group": f"g-{name}{n}", "purpose": f"{name} {kit.TOPICS[n % 12]}의 연구 {n}",
                                "candidate": f"{name} {topic} {kind}{(n * 3 + k) % 25}", "kind": kind, "fold": n % 5, "month": f"20{10 + n // 12}-{n % 12 + 1:02d}",
                                "about": "", "domain": name, "sure": 1, **used})
    return out


def exam():
    """시험 묶음: 도메인과 종류마다 네 문제"""
    return [{**e, "repo": f"fake-dev/{d}-{k}-{n}", "paper": f"dev-{d}-{k}-{n}", "group": f"dev-{d}-{k}-{n}", "domain": d, "candidates": [{**c, "kind": k} for c in e["candidates"]]}
            for d in DOMAINS for k in KINDS for n, e in enumerate(kit.devset()[:4])]


def web_rows():
    """운영 화면에서 올린 프로젝트 기록의 꼴. 처음 보는 분야의 문제를 낼 수 있을 만큼"""
    return "".join(json.dumps({"purpose": f"{kit.TOPICS[n % 12]}의 앱 {n}", "item_name": f"{kit.TOPICS[n % 12]} 부품{(n * 3 + k) % 40}", "kind": kind, "opened_on": "2022-03-01",
                               "source": f"https://github.com/Web{n}/App", "allowed": "예"}, ensure_ascii=False) + "\n"
                   for n in range(30) for kind in ("도구", "방법") for k in range(3))


def learned(pack, gate, config, out):
    args = train.parse(["--data", str(pack), "--out", str(out), "--gate", str(gate), "--git-sha", "abc", "--config", str(config)])
    assert train.run(args, kit.FakeEncoder()) == 0
    return json.loads((out / "card.json").read_text(encoding="utf-8"))


class Docker:
    """judge_ci.py 의 명령을 진짜 파이썬으로 옮김. 평가 기록의 이미지는 없음"""

    def __init__(self, champion_code, urls):
        self.code, self.urls, self.images, self.boxes = champion_code, urls, {CANDIDATE, CHAMPION}, []

    def sh(self, args, *, data=None, check=True, show=False, env=None):
        got = getattr(self, args[0])(args[1:])
        if check and got.returncode:
            raise ci.Stop(f"{args[0]} {args[1]} 실패")
        return got

    def git(self, a):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            tar.add(self.code, ".")
        return done(out=buf.getvalue())

    def docker(self, a):
        if a[:2] == ["image", "inspect"]:
            return done(0 if a[-1] in self.images else 1, b"300000000")
        if a[0] == "build":
            assert a[2].endswith("unseen.Dockerfile")
            packs = dict(x.split("=", 1) for x in a if re.match(r"(data|champion|champion_data)=", x))
            to = next(x for x in a if x.startswith("type=local")).partition("dest=")[2]
            return subprocess.run([sys.executable, str(Path(a[-1]) / "unseen.py"), "--data", packs["data"], "--encoder", "x", "--champion", packs["champion"], "--champion-encoder", "y",
                                   "--champion-data", packs["champion_data"], "--out", str(Path(to) / "unseen.json")], check=False, timeout=300)
        if a[0] in ("run", "create"):
            self.boxes.append(types.SimpleNamespace(args=a, work=None))
            return done(out=f"box{len(self.boxes) - 1}\n".encode())
        if a[0] == "cp" and a[2].endswith(":/work"):
            box = self.box(a[2])
            box.work = Path(a[1]).parent / a[2].partition(":")[0]  # 컨테이너마다 제 폴더
            shutil.copytree(a[1], box.work)
        elif a[0] == "cp":
            shutil.copyfile(self.box(a[1]).work / a[1].rpartition("/")[2], a[2])
        elif a[0] == "start":
            box = self.box(a[-1])
            ask = box.args[box.args.index("/work/evaluate.py") + 1:]
            image = self.box(box.args[box.args.index("--network") + 1].partition(":")[2]).args[-1]
            ask = [self.urls[image] if x == "http://127.0.0.1:8000" else outside(x, box.work) for x in ask]
            return done(ev.main([*ask, "--gate", str(box.work / "gate.yaml")], encoder=None if ask[0] == "ranks" else kit.FakeEncoder()))
        elif a[0] == "exec" and "/sys/fs/cgroup/memory.peak" in a:
            return done(out=b"400000000\n")
        return done()

    def box(self, name):
        return self.boxes[int(re.match(r"box(\d+)", name)[1])]


def outside(path, work):
    """컨테이너 안의 경로(/work, /tmp 아래)를 이 기계의 폴더로. 앞머리만 한 번 바꿈: 리눅스에서는 work 도 /tmp 아래라, 글 속의 것을 차례로 바꾸면 두 번 바뀜"""
    head = next((h for h in ("/work/", "/tmp/") if path.startswith(h)), None)
    return f"{Path(work).as_posix()}/{path.removeprefix(head)}" if head else path


def done(code=0, out=b""):
    return types.SimpleNamespace(returncode=code, stdout=out, stderr=b"")


def test_every_cell_gets_a_value_when_web_rows_are_added_and_the_old_report_is_gone(tmp_path, monkeypatch, server):
    monkeypatch.setattr(ev, "BATCH", 20)  # 가짜 자료에는 한 종류의 이름이 200개가 없음
    base, devset_sha = kit.write_pack(tmp_path / "base", base_rows(), exam())
    pack, manifest = ci.training_merge.merge(base, web_rows(), tmp_path / "data")
    assert unseen.ask(unseen.read_pairs(pack), ["other"])["other"]  # 웹의 줄만으로도 문제가 나오는 자료: 이것이 여섯째 도메인으로 끼면 못 잰 것이 됨

    source, old = (folder(tmp_path / n, DOMAINS) for n in ("source", "old"))
    for d in (source, old):
        kit.write_gate(d / "gate.yaml", devset_sha, domains=list(DOMAINS), kinds=list(KINDS))
        (d / "Dockerfile").write_text("FROM x\n")
        (d / "DATA_VERSION").write_text(base.name + "\n")
        (d / "RELEASE").write_text("R6\n")
    gate, config = source / "gate.yaml", source / "model_config.yaml"
    model_dir, champion_dir = tmp_path / "model", tmp_path / "champion_model"
    learned(pack, gate, config, model_dir)
    champion = learned(base, gate, config, champion_dir)

    monkeypatch.setattr(ci, "JUDGE", source)
    monkeypatch.setattr(ci, "fetch_data", lambda version, _: base if version == base.name else pytest.fail(version))
    monkeypatch.setenv("JUDGE_OUT", str(tmp_path / "judge-out"))
    ci.out_dir().mkdir()
    run = {"base": {"version_id": 7, "code_commit": "c0", "image_tag": CHAMPION, "model_version": champion["model_version"]}, "data_version": pack.name,
           "data_hash": manifest["data_hash"], "kind": "data", "release": "R6"}
    tmp = tmp_path / "job"
    tmp.mkdir()
    with contextlib.ExitStack() as servers:
        urls = {image: servers.enter_context(kit.serve(lambda out=out: model.load(out, kit.FakeEncoder()), monkeypatch)) for image, out in ((CANDIDATE, model_dir), (CHAMPION, champion_dir))}
        monkeypatch.setattr(ci, "sh", Docker(old, urls).sh)
        ci.unseen(run, source, pack.parent, model_dir, tmp)
        code = ci.evaluate(run, CANDIDATE, pack.parent, model_dir, tmp)
    report = ci.load("eval_report.json")
    assert set(report["cells"]) == set(ev.CELL_NAMES) and len(report["cells"]) == 13
    assert set(report["cells"].values()) <= {"pass", "fail"}, report["reasons"]
    assert code in (0, 1) and report["verdict"] in ("passed", "failed")
    assert set(report["unseen"]["domains"]) == set(DOMAINS) and set(report["unseen"]["kinds"]) == {*KINDS, "tools_and_methods"}

    # 서버도 같은 보고를 숫자로 다시 보아 같은 답
    stored = {"miss10": report["champion_miss10"], "miss10_lo": report["champion_lo"], "miss10_hi": report["champion_hi"], "domains": report["domain_json"]}
    states = {k: s for k, (s, _) in server._cell_states({"report": report, "change_kind": "data", "version_label": "judge@0.1.12"}, stored).items()}
    assert "not_measured" not in states.values() and states["unseen"] == report["cells"]["unseen"]


def test_container_paths_are_moved_once_wherever_the_folder_is():
    """이 시험이 도는 폴더가 /tmp 아래여도(리눅스의 pytest) 경로가 한 번만 바뀜"""
    work = "/tmp/pytest-of-root/job/box1"
    assert [outside(x, work) for x in ("/work/devset.jsonl", "/tmp/eval_report.json", "--url", "/srv/x")] == [f"{work}/devset.jsonl", f"{work}/eval_report.json", "--url", "/srv/x"]


def test_the_gate_and_the_server_name_the_same_domains(server):
    rules = yaml.safe_load(kit.GATE.read_text(encoding="utf-8"))["rules"]
    assert tuple(unseen.gate_domains()) == tuple(rules["domains"]) == server.PART_NAMES["domain"] == DOMAINS
    assert tuple(rules["kinds"]) == server.PART_NAMES["kind"] == KINDS
    assert hashlib.sha256(kit.GATE.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == server.GATES[-1][1]
