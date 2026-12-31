"""이미지·배포 파일·의존성의 약속(FR-097·098·111, 헌법 V·VII)"""
import json
import re

import judgekit as kit
import pytest
import yaml


def manifest(name):
    return yaml.safe_load((kit.JUDGE / "k8s" / name).read_text(encoding="utf-8"))


def pins(name):
    lines = [x.split(";")[0].strip() for x in (kit.JUDGE / name).read_text(encoding="utf-8").splitlines()]
    lines = [x for x in lines if x and not x.startswith("#")]
    assert all(re.fullmatch(r"[\w.-]+==[\w.]+", x) for x in lines)
    return dict(x.split("==") for x in lines)


def test_requirements_are_pinned_and_agree():
    train, serve = pins("requirements-train.txt"), pins("requirements-serve.txt")
    assert {k: train[k] for k in train.keys() & serve.keys()} == {k: serve[k] for k in train.keys() & serve.keys()}
    assert "mlflow-skinny" not in serve


def test_deployment():
    d = manifest("deployment.yaml")
    spec, pod = d["spec"], d["spec"]["template"]["spec"]
    c, = pod["containers"]
    assert (spec["replicas"], spec["strategy"]["rollingUpdate"]) == (1, {"maxSurge": 1, "maxUnavailable": 0})
    assert c["image"] == "my-namespace/fogmap-judge:__VERSION__" and c["imagePullPolicy"] == "IfNotPresent"
    assert c["readinessProbe"]["httpGet"] == {"path": "/health", "port": 8000}
    assert c["resources"]["limits"]["memory"] == "1Gi" and c["resources"]["requests"]["memory"]
    assert c["lifecycle"]["preStop"]["exec"]["command"] == ["sleep", "5"]
    assert pod["automountServiceAccountToken"] is False and pod["securityContext"]["runAsUser"] == 1000
    env = {e["name"]: e for e in c["env"]}
    assert set(env) == {"DATA_VERSION", "JUDGE_FAULT", "FOGMAP_JUDGE_TOKEN"}
    assert "value" not in env["FOGMAP_JUDGE_TOKEN"] and env["FOGMAP_JUDGE_TOKEN"]["valueFrom"]["secretKeyRef"]


def test_service_is_inside_only():
    s, d = manifest("service.yaml"), manifest("deployment.yaml")
    assert s["spec"]["type"] == "ClusterIP" and s["spec"]["ports"] == [{"port": 80, "targetPort": 8000}]
    assert "tunnel" not in s["metadata"].get("labels", {})
    assert s["spec"]["selector"] == d["spec"]["template"]["metadata"]["labels"]


def test_dockerfile():
    text = (kit.JUDGE / "Dockerfile").read_text(encoding="utf-8")
    stages = dict(re.findall(r"^FROM (\S+) AS (\S+)$", text, re.M))
    assert set(re.findall(r"^FROM (\S+)", text, re.M)) == {"python:3.12-slim", "base", "scratch"} and stages
    final = text.split("AS final")[1]
    assert "USER 1000" in final and "8000" in final
    # 최종 이미지에는 모델과 카드만: 학습 단계나 자료 자리에서 바로 가져오지 않음
    assert re.findall(r"COPY --from=(\S+) (.+)", final) == [("encoder", "/encoder /srv/encoder"),
                                                           ("model", "model.json card.json /srv/model/")]
    assert "from=data" not in final and "train.py" not in final


def test_unseen_dockerfile_shares_the_built_layers():
    """앞 단계의 줄이 Dockerfile 과 글자까지 같아야 지어 둔 층을 다시 씀. 서빙 이미지에는 아무것도 더하지 않음"""
    def stage(name, file):
        text = re.sub(r"(?m)^#.*\n", "", (kit.JUDGE / file).read_text(encoding="utf-8"))
        return re.search(rf"FROM \S+ AS {name}\n(.*?)(?=\nFROM |\Z)", text, re.S)[1].strip().splitlines()
    for name in ("base", "encoder"):
        assert stage(name, "unseen.Dockerfile") == stage(name, "Dockerfile")
    assert stage("measure", "unseen.Dockerfile")[:4] == stage("train", "Dockerfile")[:4]
    for name in ("base", "encoder"):
        assert stage(name, "table.Dockerfile") == stage(name, "Dockerfile")
    assert stage("made", "table.Dockerfile")[:4] == stage("train", "Dockerfile")[:4] and "table.py" not in (kit.JUDGE / "Dockerfile").read_text(encoding="utf-8")
    assert "unseen" not in (kit.JUDGE / "Dockerfile").read_text(encoding="utf-8")


def test_math_uses_one_thread():
    """파드는 CPU 1개인데 벡터 곱이 서버 코어 수만큼 스레드를 띄우면 몫을 다 써 멈춤(판 0.1.1 의 p95 301ms)"""
    final = (kit.JUDGE / "Dockerfile").read_text(encoding="utf-8").split("AS final")[1]
    env = dict(x.split("=", 1) for line in re.findall(r"^ENV (.+)$", final, re.M) for x in line.split())
    assert (env.get("OPENBLAS_NUM_THREADS"), env.get("OMP_NUM_THREADS")) == ("1", "1")
    assert manifest("deployment.yaml")["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"]["cpu"] == "1"  # 이 값을 늘리면 다시 잼


def test_version_files():
    """CI 가 그대로 이미지 이름과 자료 폴더 이름으로 쓴다"""
    version, data = ((kit.JUDGE / n).read_text(encoding="utf-8") for n in ("VERSION", "DATA_VERSION"))
    assert re.fullmatch(r"\d+\.\d+\.\d+\n", version) and re.fullmatch(r"[0-9a-f]{8}\n", data)


def test_committed_manifest():
    """자료는 커밋하지 않고(결정 073) 건수, 라벨 분포, 해시, 씨앗만. 자료 판과 관문 파일이 가리키는 것과 같아야 한다"""
    text = (kit.JUDGE / "MANIFEST.json").read_text(encoding="utf-8")
    got, gate = json.loads(text), yaml.safe_load((kit.JUDGE / "gate.yaml").read_text(encoding="utf-8"))
    pack = got["pack"]
    assert set(got) == {"seed", "test_hash", "pack", "shape"} and type(got["seed"]) is int
    assert pack["data_hash"][:8] == (kit.JUDGE / "DATA_VERSION").read_text(encoding="utf-8").strip()
    assert pack["files"]["devset.jsonl"]["sha256"] == gate["devset_sha256"] and got["test_hash"] == gate["devset_sha256"][:8]
    assert all(pack["files"][n]["count"] > 0 and pack["files"][n]["labels4"] for n in ("pairs.jsonl", "devset.jsonl"))
    assert not re.search(r"github|https?:|[\w.-]+/[\w.-]+", text)  # 저장소 이름은 싣지 않음(결정 032)


COLUMNS = {"about", "candidate", "domain", "fold", "group", "kind", "label", "label4", "month", "paper", "purpose", "repo", "sure"}
LENGTHS = {"q1", "median", "q3", "max"}


def check_lengths(shape):
    """목적 글 길이의 약속: 글이 하나라도 있으면 순서가 맞는 양수, 모두 빠졌으면 넷 다 None. 한쪽이라도 None 이면 변화량도 None"""
    now, before = shape["now"], shape["before"]
    for side in (now, before):
        n = side["purpose_chars"]
        assert set(n) == LENGTHS
        if side["missing"]["purpose"]["count"] == side["rows"]:
            assert n == dict.fromkeys(LENGTHS)
        else:
            assert None not in n.values() and 0 < n["q1"] <= n["median"] <= n["q3"] <= n["max"]
    a, b = now["purpose_chars"], before["purpose_chars"]
    assert shape["change"]["purpose_chars"] == {k: None if a[k] is None or b[k] is None else a[k] - b[k] for k in LENGTHS}


def test_committed_manifest_tells_what_changed_from_the_pack_before():
    """새 자료 판의 검사(#522, 결정 121): 칸마다 누락률과 목적 글 길이가 지금 판과 앞 판 모두 있고, 차이가 두 값에서 나온 것. 숫자의 좋고 나쁨은 보지 않음"""
    got = json.loads((kit.JUDGE / "MANIFEST.json").read_text(encoding="utf-8"))
    now, before, change = (got["shape"][k] for k in ("now", "before", "change"))
    pairs = got["pack"]["files"]["pairs.jsonl"]
    assert now["data_version"] == got["pack"]["data_hash"][:8] != before["data_version"]  # 새 판을 놓고 다시 재지 않으면 여기서 떨어짐
    assert (now["rows"], now["studies"]) == (pairs["count"], pairs["papers"])
    for side in (now, before):
        assert set(side["missing"]) >= COLUMNS
        assert all(0 <= m["count"] <= side["rows"] and m["rate"] == round(m["count"] / side["rows"], 4) for m in side["missing"].values())
    check_lengths(got["shape"])
    rate = [{k: m["rate"] for k, m in side["missing"].items()} for side in (now, before)]
    assert change["missing_rate"] == {k: round(rate[0].get(k, 1.0) - rate[1].get(k, 1.0), 4) for k in {*rate[0], *rate[1]}}


def side(count, *chars):
    return {"rows": 4, "missing": {"purpose": {"count": count}}, "purpose_chars": dict(zip(("q1", "median", "q3", "max"), chars))}


FULL, GONE = side(0, 2, 3, 4, 10), side(4, None, None, None, None)


@pytest.mark.parametrize("now, before", [(GONE, FULL), (FULL, GONE), (GONE, GONE)])
def test_lengths_may_be_absent_when_every_purpose_is_missing(now, before):
    """적기만 하고 문턱은 두지 않음(#522): 목적 글이 모두 빠진 판도 받음. 이때 변화량은 0 이 아니라 None"""
    shape = {"now": now, "before": before, "change": {"purpose_chars": dict.fromkeys(LENGTHS)}}
    check_lengths(shape)
    with pytest.raises(AssertionError):
        check_lengths({**shape, "change": {"purpose_chars": dict.fromkeys(LENGTHS, 0)}})


def test_lengths_may_not_be_absent_when_some_purpose_is_there():
    with pytest.raises(AssertionError):
        check_lengths({"now": side(3, None, None, None, None), "before": FULL, "change": {"purpose_chars": dict.fromkeys(LENGTHS)}})
