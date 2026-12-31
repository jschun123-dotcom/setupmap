"""웹 배포 파일의 약속: 다섯 줄, 끊김 없는 교체, 토큰 없음, 이미지 이름 (헌법 V, 결정 054·058)."""
import pathlib
import re

import pytest
import yaml

WEB = pathlib.Path(__file__).resolve().parents[2] / "deploy" / "web"
K8S = WEB / "k8s"


@pytest.fixture(scope="module")
def deploy():
    return yaml.safe_load((K8S / "deployment.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def pod(deploy):
    return deploy["spec"]["template"]["spec"]


@pytest.fixture(scope="module")
def boxes(pod):
    return {c["name"]: c for c in pod["containers"]}


@pytest.fixture(scope="module")
def everyone(pod, boxes):
    """먼저 도는 컨테이너까지"""
    return {**boxes, **{c["name"]: c for c in pod["initContainers"]}}


def test_only_our_objects_in_our_room():
    """수업 배포(champ·mymodel·watch)를 건드리지 않는다."""
    seen = []
    for path in sorted(K8S.glob("*.yaml")):
        for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            seen.append((doc["kind"], doc["metadata"]["name"], doc["metadata"]["namespace"]))
    assert sorted(seen) == [("ConfigMap", "fogmap-door-1", "my-namespace"), ("Deployment", "fogmap-door", "my-namespace"), ("Deployment", "fogmap-web", "my-namespace"),
                            ("Service", "fogmap-door", "my-namespace"), ("Service", "fogmap-web", "my-namespace")]


def test_images_use_version_file_and_local_copy(everyone):
    images = {name: c["image"] for name, c in everyone.items()}
    back = "my-namespace/fogmap-web:__VERSION__"
    assert images == {"front": "my-namespace/fogmap-web-front:__VERSION__", "api": back, "worker": back, "db-apply": back}
    assert {c["imagePullPolicy"] for c in everyone.values()} == {"IfNotPresent"}
    assert re.fullmatch(r"\d+\.\d+\.\d+\n", (WEB / "VERSION").read_text(encoding="utf-8"))


def test_replace_without_gap(deploy, pod, boxes):
    assert deploy["spec"]["replicas"] == 1
    assert deploy["spec"]["strategy"] == {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": 1, "maxUnavailable": 0}}
    assert pod["terminationGracePeriodSeconds"] == 60
    wait = {}
    for name in ("front", "api"):
        command = boxes[name]["lifecycle"]["preStop"]["exec"]["command"]
        assert command[0] == "sleep"
        wait[name] = int(command[1])
    # front 가 먼저 닫고 api 가 나중에. 반대면 front 가 받아 둔 요청이 502 가 된다
    assert 5 <= wait["front"] < wait["api"]
    grace = re.search(r'"--timeout-graceful-shutdown", "(\d+)"', (WEB / "Dockerfile").read_text(encoding="utf-8"))
    assert wait["api"] + int(grace[1]) < 60


def test_ready_only_when_front_reaches_api(boxes):
    probe = boxes["front"]["readinessProbe"]["httpGet"]
    assert (probe["path"], probe["port"]) == ("/api/health", 8080)
    assert boxes["front"]["ports"] == [{"containerPort": 8080}, {"containerPort": 9102}]  # 9102 는 방 안의 기계만(test_nginx.py)
    # api 는 파드 안에서만 듣는다
    assert "ports" not in boxes["api"]
    assert '"--host", "127.0.0.1", "--port", "8000"' in (WEB / "Dockerfile").read_text(encoding="utf-8")


TOKEN_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"


def test_token_only_in_worker(pod, everyone):
    """결정 056: 사용자 요청을 받는 컨테이너와 DB 적용에는 토큰이 없다."""
    assert pod["serviceAccountName"] == "my-serviceaccount"
    assert pod["automountServiceAccountToken"] is False
    holders = {v["name"] for v in pod["volumes"]
               if any("serviceAccountToken" in part for part in v.get("projected", {}).get("sources", []))}
    assert holders == {"worker-token"}
    # 토큰이 새는 다른 길(호스트 폴더, Secret 볼륨)도 없다
    assert all(set(v) - {"name"} in ({"emptyDir"}, {"projected"}) for v in pod["volumes"])
    mounts = {name: {m["name"]: m for m in c.get("volumeMounts", [])} for name, c in everyone.items()}
    assert [name for name, m in mounts.items() if "worker-token" in m] == ["worker"]
    assert mounts["worker"]["worker-token"]["mountPath"] == TOKEN_DIR
    assert mounts["worker"]["worker-token"]["readOnly"] is True


def test_no_root(pod, everyone):
    assert pod["securityContext"]["runAsNonRoot"] is True
    for name, c in everyone.items():
        s = c["securityContext"]
        assert s["runAsUser"] == (101 if name == "front" else 1000), name
        assert s["allowPrivilegeEscalation"] is False and s["readOnlyRootFilesystem"] is True, name
        assert s["capabilities"] == {"drop": ["ALL"]}, name
    for uid, dockerfile in ((101, "front.Dockerfile"), (1000, "Dockerfile")):
        users = re.findall(r"(?m)^USER (\d+)$", (WEB / dockerfile).read_text(encoding="utf-8"))
        assert users == [str(uid)]


def test_old_pod_answers_on_open_connections_before_it_closes(everyone):
    """앞의 중계는 연결을 다시 쓰고 POST 는 다시 보내지 않는다. 꺼지면서 그 연결을 바로 닫으면 막 보낸 POST 를 잃는다."""
    conf = (WEB / "nginx.conf").read_text(encoding="utf-8")
    keep, told = map(int, re.search(r"(?m)^\s*keepalive_timeout (\d+)s (\d+)s;", conf).groups())
    drain = int(re.search(r"(?m)^\s*keepalive_min_timeout (\d+)s;", conf)[1])
    waits = {n: int(everyone[n]["lifecycle"]["preStop"]["exec"]["command"][1]) for n in ("front", "api")}
    assert told < keep == drain  # 앞쪽이 먼저 놓는다
    assert waits["front"] + drain < waits["api"] < 60  # 비우는 동안 api 가 살아 있고, 60초(강제 종료) 안에 끝난다


SECRET = re.compile(r"PASSWORD|SECRET|TOKEN|_KEY")
DB = [f"FOGMAP_DB_{k}" for k in ("HOST", "PORT", "USER", "PASSWORD", "NAME")]


def test_env_names_are_known_and_secrets_stay_out_of_the_file(everyone):
    from fogmap_web.settings import Settings
    known = {f"FOGMAP_{n.upper()}" for n in Settings.__dataclass_fields__} | {"FOGMAP_SEED_DEMO"}  # db/apply.py 만 읽음
    assert "env" not in everyone["front"]
    for name, c in everyone.items():
        for e in c.get("env", []):
            assert e["name"] in known, e["name"]
            if SECRET.search(e["name"]) or e["name"] in DB:
                assert "value" not in e and set(e["valueFrom"]) == {"secretKeyRef"}, e["name"]
        assert "envFrom" not in c, name  # 통째로 넣으면 무엇이 들어가는지 이 파일에서 안 보인다


def test_db_values_come_from_one_secret(everyone):
    for name in ("db-apply", "api", "worker"):
        got = {e["name"]: e["valueFrom"]["secretKeyRef"] for e in everyone[name]["env"] if e["name"] in DB}
        # 없으면 파드가 뜨지 않아야 한다(optional 이 아님). 빈 접속값으로 떠서 요청을 받으면 안 된다
        assert got == {k: {"name": "my-db", "key": k} for k in DB}, name
    assert [e["name"] for e in everyone["db-apply"]["env"]] == [*DB, "FOGMAP_SEED_DEMO"]
    assert everyone["db-apply"]["command"] == ["python", "db/apply.py", "mariadb"]


def test_no_login_secret_no_pod(boxes):
    """비밀값 없이 뜨면 준비 확인은 통과하고 로그인만 모두 503 이 된다. 뜨지 않아야 앞 판이 계속 받는다."""
    ref = {e["name"]: e for e in boxes["api"]["env"]}["FOGMAP_SESSION_SECRET"]["valueFrom"]["secretKeyRef"]
    assert ref == {"name": "fogmap-web-1", "key": "FOGMAP_SESSION_SECRET"}


def test_ollama_key_is_optional_and_not_the_claude_key(boxes):
    for name in ("api", "worker"):
        ref = {e["name"]: e.get("valueFrom", {}).get("secretKeyRef") for e in boxes[name]["env"]}
        assert ref["FOGMAP_OLLAMA_KEY"] == {"name": "fogmap-web-1", "key": "FOGMAP_OLLAMA_KEY", "optional": True}
        assert ref["FOGMAP_LLM_API_KEY"]["key"] == "FOGMAP_LLM_API_KEY"


def test_only_the_worker_can_call_gitlab(boxes):
    """배포까지 부를 수 있는 열쇠라 요청을 받는 api 와 front 에는 주지 않는다(결정 151)."""
    for name, box in boxes.items():
        ref = {e["name"]: e.get("valueFrom", {}).get("secretKeyRef") for e in box.get("env", [])}
        if name == "worker":
            assert ref["FOGMAP_GITLAB_TRIGGER_TOKEN"] == {"name": "fogmap-retrain-key", "key": "FOGMAP_GITLAB_TRIGGER_TOKEN", "optional": True}
            # 주소와 번호는 비밀값이 아니라 글로 적음(#620). 숫자로 적으면 쿠버네티스가 받지 않음
            plain = [e for e in box["env"] if e["name"] in ("FOGMAP_GITLAB_URL", "FOGMAP_GITLAB_PROJECT")]
            assert plain == [{"name": "FOGMAP_GITLAB_URL", "value": "https://gitlab.example.com"}, {"name": "FOGMAP_GITLAB_PROJECT", "value": "1"}]
        else:
            assert not [e for e in ref if "GITLAB" in e], name


def test_source_keys_are_optional_and_in_their_own_secret(boxes):
    for name in ("api", "worker"):
        ref = {e["name"]: e.get("valueFrom", {}).get("secretKeyRef") for e in boxes[name]["env"]}
        for key in ("FOGMAP_GITHUB_TOKEN", "FOGMAP_OPENALEX_KEY", "FOGMAP_EPO_KEY", "FOGMAP_EPO_SECRET"):
            assert ref[key] == {"name": "fogmap-source-keys", "key": key, "optional": True}


def test_worker_runs_loops_and_shares_only_its_beat(boxes):
    assert boxes["worker"]["command"] == ["python", "-m", "fogmap_web.worker"]
    assert "ports" not in boxes["worker"]
    where = {}
    for name in ("api", "worker"):
        env = {e["name"]: e.get("value") for e in boxes[name]["env"]}
        beat = next(m for m in boxes[name]["volumeMounts"] if m["name"] == "beat")
        assert env["FOGMAP_WORKER_BEAT_PATH"].startswith(beat["mountPath"] + "/")
        where[name] = (env["FOGMAP_WORKER_BEAT_PATH"], beat.get("readOnly", False))
        assert (env["FOGMAP_LLM_PROVIDER"], env["FOGMAP_LLM_MODEL"]) == ("ollama", "exaone3.5:7.8b")
        assert env["FOGMAP_K8S_NAMESPACE"] == "my-namespace"
        assert env["FOGMAP_TRIAL_VIEW"] is None or env["FOGMAP_TRIAL_VIEW"] == ""  # 방에서 확인하기 전에는 끔(결정 075)
    assert {e["name"]: e.get("value") for e in boxes["worker"]["env"]}["FOGMAP_TRIAL_EXAMPLE"] == "on"  # 12-22 우리 방에서 네트워크 막기를 확인함(결정 071)
    assert where == {"api": ("/beat/worker", True), "worker": ("/beat/worker", False)}
    tmp = [m["name"] for c in boxes.values() for m in c["volumeMounts"] if m["mountPath"] == "/tmp"]
    assert len(tmp) == len(set(tmp)) == 3  # /tmp 는 컨테이너마다 따로


def test_memory_within_1gi(boxes):
    total = 0
    for c in boxes.values():
        assert set(c["resources"]) == {"requests", "limits"}
        limit = re.fullmatch(r"(\d+)Mi", c["resources"]["limits"]["memory"])
        total += int(limit[1])
    assert total <= 1024


def test_service_stays_inside_the_room(deploy):
    svc = yaml.safe_load((K8S / "service.yaml").read_text(encoding="utf-8"))
    assert "tunnel" not in svc["metadata"]["labels"]  # 붙이면 통로가 바뀌는 파드에 묶일 수 있다(#258)
    assert svc["spec"]["ports"] == [{"port": 80, "targetPort": 8080}]
    labels = deploy["spec"]["template"]["metadata"]["labels"]
    assert svc["spec"]["selector"].items() <= labels.items()
    assert deploy["spec"]["selector"]["matchLabels"].items() <= labels.items()
    assert svc["spec"].get("type", "ClusterIP") == "ClusterIP"


def test_engine_list_has_baseline():
    """I-07 이 심는 기준 판과 같은 커밋. 앞 판의 줄은 지우지 않는다."""
    lines = (WEB / "engines.txt").read_text(encoding="utf-8").split("\n")
    assert lines[-1] == ""
    assert all(re.fullmatch(r"[0-9a-f]{40}", c) for c in lines[:-1]), lines
    assert "eeb1672f180df6ffea507424cf3d8ed439e74be2" in lines
