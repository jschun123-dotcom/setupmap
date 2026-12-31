"""띄우기 검사 쿠버네티스 작업 방식 계약(이슈 #207). kubectl은 가짜 실행기로 바꿔 클러스터 없이 본다.

- kubectl을 쓸 수 없으면 건너뜀(끝 코드 3), 묶음 만들기·Job 만들기를 하지 않음
- Job에 들어갔으면 결과와 상관없이 Job·ConfigMap을 지우고 이 표시로 남은 것이 0개인지 봄(남으면 실패)
- 통과: Job 완료이고 출력의 마지막 JSON이 예제의 기대 결과 범위 안. 틀린 기대 결과·Job 실패·시간 넘김은 실패
- 걸린 시간이 결과에 남음
시험 재료는 examples/bundle3(#202 예제를 형식 3으로 옮긴 묶음)과 그 예제의 실제 출력(example_output.txt).
"""

import json
from pathlib import Path

import pytest

from fogmap import up, up_k8s
from fogmap.up_k8s import GRACE, LABEL, KubeJob, manifest, pod_seconds, read_example

ROOT = Path(__file__).resolve().parent.parent
EX = ROOT / "examples" / "bundle3"
SPEC = EX / "up-k8s.json"
NAME = "fogmap-t1-abc123"            # --project 뒤에 실행마다 고유 글자
POD_OUT = (EX / "example_output.txt").read_text(encoding="utf-8")
PODS = "install 2026-12-22T01:00:00Z 2026-12-22T01:00:39Z\nexample 2026-12-22T01:00:40Z 2026-12-22T01:07:22Z\n"


class Fake:
    """가짜 kubectl과 시계. answers: 단계 → (끝 코드, 출력[, 걸린 초]) 목록(마지막 것을 계속 씀). 빌드·검사는 진짜로 돌림.
    live: 방에 지금 있는 것 {(종류, 이름): UID}. 만들기·지우기·UID 조회가 이것을 읽고 바꿈."""

    def __init__(self, live=None, lost=(), find_fails=False, lost_msg="60초 안에 끝나지 않음", **answers):
        self.t = 0.0
        self.calls, self.cmds = [], []
        self.answers = {"kubectl": [(0, "Client Version: v1.33.9")], "can-i": [(0, "yes")],
                        "status": [(0, "Complete", 400)],
                        "logs": [(0, POD_OUT)], "pods": [(0, PODS)], "delete": [(0, "")], "left": [(0, "")],
                        **answers}
        self.live = dict(live or {})
        self.made = {}                     # 종류 → 만든 객체
        self.n = 0
        self.lost = set(lost)              # 만들어지지만 응답이 끊기는 종류(시간 넘김)
        self.lost_msg = lost_msg
        self.find_fails = find_fails
        self.before_delete = None          # 지우기 직전에 부르는 것(조회와 지우기 사이에 바뀜을 흉내)
        self.ours = set()                  # 이 검사가 만든 것(표시가 붙은 것)

    def kind(self, cmd):
        if "fogmap.bundle" in cmd:
            return "bundle"
        assert cmd[0] == "kubectl", cmd
        if cmd[1] == "version":
            return "kubectl"
        assert cmd[1:3] == ["-n", "my-namespace"], cmd          # 정해진 방에서만
        verb = cmd[3]
        if verb == "auth":
            return "can-i"
        if verb == "get":
            if "jsonpath={.metadata.uid}" in cmd:
                return "uid"
            if "-l" in cmd and cmd[4] in ("job", "configmap"):
                return "find"
            return "status" if cmd[4] == "job" else "pods" if cmd[4] == "pods" else "left"
        return verb

    def run(self, cmd, timeout):
        k = self.kind(cmd)
        self.calls.append(k)
        self.cmds.append(cmd)
        if k == "bundle":
            return up.run_cmd(cmd, timeout)
        if k == "create":
            with open(cmd[cmd.index("-f") + 1], encoding="utf-8") as f:
                obj = json.load(f)
            what, name = obj["kind"].lower(), obj["metadata"]["name"]
            self.made[what] = obj
            if "create" in self.answers:
                ans = self.answers["create"]
                ans = ans.pop(0) if len(ans) > 1 else ans[0]
                if ans[0] != 0:
                    return ans
            if (what, name) in self.live:
                return 1, f'Error from server (AlreadyExists): {what}s "{name}" already exists'
            self.n += 1
            self.live[(what, name)] = f"uid-{what}-{self.n}"
            self.ours.add((what, name))
            if what in self.lost:
                return (124 if "초 안에" in self.lost_msg else 1), self.lost_msg
            return 0, self.live[(what, name)]
        if k == "find":
            if self.find_fails:
                return 1, "Unable to connect to the server: EOF"
            label = cmd[cmd.index("-l") + 1].split("=", 1)[1]
            return 0, "".join(f"{n} {u}\n" for (w, n), u in self.live.items()
                              if w == cmd[4] and n == label and (w, n) in self.ours)
        if k == "uid":
            return 0, self.live.get((cmd[4], cmd[5]), "")
        if k == "delete":
            return self.delete(cmd)
        a = self.answers[k]
        ans = a.pop(0) if len(a) > 1 else a[0]
        self.t += ans[2] if len(ans) > 2 else 1
        return ans[0], ans[1]

    def delete(self, cmd):
        """kubectl delete --raw <API 경로> -f <DeleteOptions>: UID 전제 조건을 서버처럼 지킴."""
        assert cmd[4] == "--raw" and "/namespaces/my-namespace/" in cmd[5], cmd
        key = deleted_key(cmd)
        with open(cmd[cmd.index("-f") + 1], encoding="utf-8") as f:
            opts = json.load(f)
        assert opts["propagationPolicy"] == "Foreground"
        if self.before_delete:
            self.before_delete(key)
        a = self.answers["delete"]
        ans = a.pop(0) if len(a) > 1 else a[0]
        self.t += 1
        if ans[0] != 0:
            return ans[0], ans[1]
        if key not in self.live:
            return 1, f'Error from server (NotFound): {key[0]} "{key[1]}" not found'
        if "preconditions" in opts and self.live[key] != opts["preconditions"]["uid"]:
            return 1, (f'Error from server (Conflict): Operation cannot be fulfilled on {key[0]} "{key[1]}": the UID in '
                       f'the precondition ({opts["preconditions"]["uid"]}) does not match the UID in record ({self.live[key]})')
        del self.live[key]
        return 0, ""

    def sleep(self, s):
        self.t += s

    def clock(self):
        return self.t


PROJECT, SUFFIX = "fogmap-t1", "abc123"


def deleted_key(cmd):
    """delete --raw 명령의 (종류, 이름)."""
    parts = cmd[5].split("/")
    return {"jobs": "job", "configmaps": "configmap"}[parts[-2]], parts[-1]


def deletes(fake):
    return [list(deleted_key(c)) for c in fake.cmds if c[3:4] == ["delete"]]


def go(tmp_path, fake, spec=SPEC, project=PROJECT, suffix=SUFFIX):
    return KubeJob(str(spec), str(tmp_path / "out"), project, run=fake.run, sleep=fake.sleep, clock=fake.clock,
                   tmpdir=str(tmp_path), suffix=suffix).go()


def cleaned(fake):
    """끝에 Job·ConfigMap 지우기와 남은 것 확인을 했나(이 이름·표시로만)."""
    assert deletes(fake) in ([["job", NAME], ["configmap", NAME]], [["job", NAME]])   # ConfigMap은 Job과 함께 없어질 수 있음
    assert not any(k[1] == NAME for k in fake.live)                    # 만든 것은 모두 없어짐
    assert fake.calls[-1] == "left" and f"{LABEL}={NAME}" in fake.cmds[-1]
    return True


# ---------------------------------------------------------------- 통과와 시간

def test_passes_with_202_output_and_records_time(tmp_path):
    fake = Fake()
    r = go(tmp_path, fake)
    assert r["status"] == "passed", r["line"]
    assert up_k8s.exit_code(r) == 0
    assert [g["value"] for g in r["expect"]] == [0.1023, 0.0, 314]
    assert r["seconds"]["job"] == 400                             # 만들고 끝날 때까지(가짜 시계)
    assert r["seconds"]["install"] == 39 and r["seconds"]["run"] == 402
    assert r["seconds"]["to_first_success"] == r["seconds"]["total"] > 400
    assert cleaned(fake)
    assert r["line"].startswith("쿠버네티스 작업 통과 — windowed_iforest.F0.5_e 0.1023")


def test_manifest_is_one_job_without_shell(tmp_path):
    fake = Fake()
    go(tmp_path, fake)
    cm, job = fake.made["configmap"], fake.made["job"]
    assert (cm["kind"], job["kind"]) == ("ConfigMap", "Job")
    assert cm["metadata"]["labels"][LABEL] == job["metadata"]["labels"][LABEL] == NAME
    s = job["spec"]
    assert s["backoffLimit"] == 0 and s["activeDeadlineSeconds"] == 1800 and s["ttlSecondsAfterFinished"] > 0
    pod = s["template"]["spec"]
    assert s["template"]["metadata"]["labels"][LABEL] == NAME      # Pod도 표시로 찾아 남은 것을 확인
    assert pod["restartPolicy"] == "Never"
    init, main = pod["initContainers"][0], pod["containers"][0]
    assert init["image"] == main["image"] == "python:3.12.16-slim"
    assert init["command"][-3:] == ["scikit-learn==1.10.0", "pandas==3.1.2", "numpy==2.5.5"]
    assert main["command"] == ["python", "esa_adb_baseline.py", "--mission", "2", "--channels", "21", "22",
                               "--out", "./work"]
    for c in (init, main):
        assert c["command"][0] not in ("sh", "bash") and "-c" not in c["command"]
    files = {m["mountPath"]: cm["data"][m["subPath"]] for m in main["volumeMounts"] if m.get("subPath")}
    want = (EX / "example" / "esa_adb_baseline.py").read_text(encoding="utf-8")
    assert files["/work/esa_adb_baseline.py"] == want              # 묶음의 예제 파일 그대로


def test_manifest_without_packages_has_no_init():
    ex = {"command": ["python", "a.py"], "seconds": 60}
    m = manifest("x", ex, "python:3.12.16-slim", [], {"a.py": "print(1)\n"})
    pod = m["items"][1]["spec"]["template"]["spec"]
    assert "initContainers" not in pod and all(v["name"] != "deps" for v in pod["volumes"])


# ---------------------------------------------------------------- 실패는 실패로, 그래도 정리

def test_wrong_expect_fails(tmp_path):
    d = json.loads((EX / "definition.json").read_text(encoding="utf-8"))
    d["example"]["expect"][0].update(min=0.9, max=1.0)            # 틀린 기대 결과
    spec = _copy_bundle(tmp_path, d)
    fake = Fake()
    r = go(tmp_path, fake, spec)
    assert r["status"] == "failed" and up_k8s.exit_code(r) == 1
    assert "기대 결과와 다름 — windowed_iforest.F0.5_e 0.1023(기대 범위 밖, 기대 0.9~1)" in r["line"]
    assert "to_first_success" not in r["seconds"]
    assert cleaned(fake)


@pytest.mark.parametrize("status, why", [
    ((0, "Failed"), "Job 실패"),
    ((0, "FailureTarget Failed"), "Job 실패"),
])
def test_failed_job_fails(tmp_path, status, why):
    fake = Fake(status=[status])
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and why in r["line"]
    assert "install" in fake.cmds[[i for i, c in enumerate(fake.calls) if c == "logs"][-1]]   # 설치 로그도 받음
    assert cleaned(fake)


def test_timeout_fails_and_cleans(tmp_path):
    fake = Fake(status=[(0, "", 30)])                               # 끝나지 않음
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and f"시간 한도(1800초 + 여유 {GRACE}초) 안에 끝나지 않음" in r["line"]
    assert r["seconds"]["job"] >= 1800 + GRACE
    assert cleaned(fake)


def test_no_result_json_fails(tmp_path):
    fake = Fake(logs=[(0, "Traceback ...\nValueError: boom\n")])
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and "결과 JSON이 없음" in r["line"]


def test_job_create_failure_deletes_nothing(tmp_path):
    fake = Fake(create=[(1, "Error from server (Forbidden): exceeded quota")])
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and "만들지 못함" in r["line"] and "exceeded quota" in r["line"]
    assert "status" not in fake.calls and "delete" not in fake.calls and "configmap" not in fake.made


def test_same_name_resources_of_others_are_kept(tmp_path):
    """(검토 1/2 지적 1, 높음) 같은 이름이 이미 있으면 만들기가 실패하고, 남의 Job·ConfigMap은 지우지 않음."""
    others = {("job", NAME): "uid-other-job", ("configmap", NAME): "uid-other-cm"}
    fake = Fake(live=others)
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and "AlreadyExists" in r["line"]
    assert "delete" not in fake.calls
    assert fake.live == others


def test_configmap_failure_deletes_only_own_job(tmp_path):
    fake = Fake(live={("configmap", NAME): "uid-other-cm"})        # ConfigMap 이름만 남의 것과 겹침
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and "AlreadyExists" in r["line"]
    assert deletes(fake) == [["job", NAME]]
    assert fake.live == {("configmap", NAME): "uid-other-cm"}


def test_uid_changed_is_not_deleted(tmp_path):
    """만든 뒤 그 이름이 다른 자원으로 바뀌었으면(UID 다름) 지우지 않고 실패로 알림."""
    fake = Fake()
    real = fake.run

    def swap(cmd, timeout):
        if fake.kind(cmd) == "logs" and ("job", NAME) in fake.live:
            fake.live[("job", NAME)] = "uid-someone-else"
        return real(cmd, timeout)
    fake.run = swap
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and f"job {NAME}의 UID가 만든 것과 달라 지우지 않음" in r["line"]
    assert ["job", NAME] not in deletes(fake)
    assert fake.live[("job", NAME)] == "uid-someone-else"


def test_uid_swapped_between_lookup_and_delete_is_kept(tmp_path):
    """(검토 3/3 지적 2) UID 조회 뒤 지우기 직전에 이름이 남의 자원으로 바뀌어도 UID 전제 조건으로 서버가 거절해 지우지 않음."""
    fake = Fake()

    def swap(key):
        if key == ("job", NAME):
            fake.live[key] = "uid-someone-else"
    fake.before_delete = swap
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and f"job {NAME}의 UID가 만든 것과 달라 지우지 않음" in r["line"]
    assert fake.live[("job", NAME)] == "uid-someone-else"


def test_delete_sends_uid_precondition(tmp_path):
    fake = Fake()
    seen = []
    real = fake.delete

    def spy(cmd):
        with open(cmd[cmd.index("-f") + 1], encoding="utf-8") as f:
            seen.append(json.load(f).get("preconditions", {}).get("uid"))
        return real(cmd)
    fake.delete = spy
    go(tmp_path, fake)
    assert seen and seen[0] == "uid-job-1"


def test_configmap_is_owned_by_job(tmp_path):
    """(검토 1/2 지적 2) 검사가 죽어도 Job이 TTL로 지워질 때 ConfigMap이 함께 지워지게 Job의 종속 자원으로."""
    fake = Fake()
    go(tmp_path, fake)
    creates = [i for i, k in enumerate(fake.calls) if k == "create"]
    assert len(creates) == 2
    ref = fake.made["configmap"]["metadata"]["ownerReferences"]
    assert ref == [{"apiVersion": "batch/v1", "kind": "Job", "name": NAME, "uid": "uid-job-1"}]
    assert fake.made["job"]["spec"]["ttlSecondsAfterFinished"] > 0
    assert "ownerReferences" not in fake.made["job"]["metadata"]


def test_each_run_gets_its_own_name(tmp_path):
    a = KubeJob(str(SPEC), str(tmp_path), PROJECT)
    b = KubeJob(str(SPEC), str(tmp_path), PROJECT)
    assert a.name != b.name and a.name.startswith(PROJECT + "-") and up_k8s.NAME_RE.match(a.name)


def test_leftovers_fail(tmp_path):
    fake = Fake(left=[(0, "pod/fogmap-t1-abc")])
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and "남은 자원: pod/fogmap-t1-abc" in r["line"]
    assert fake.calls.count("left") == up_k8s.LEFT_TRIES               # 사라지기를 몇 번 기다림


def test_leftover_that_goes_away_passes(tmp_path):
    fake = Fake(left=[(0, "pod/fogmap-t1-abc"), (0, "")])
    r = go(tmp_path, fake)
    assert r["status"] == "passed" and fake.calls.count("left") == 2


def test_delete_failure_fails(tmp_path):
    fake = Fake(delete=[(1, "error: timed out waiting")])
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and "job 지우기 실패" in r["line"]


def test_exception_while_waiting_still_cleans(tmp_path):
    fake = Fake()
    real = fake.run

    def boom(cmd, timeout):
        if fake.kind(cmd) == "status":
            fake.calls.append("status")
            fake.cmds.append(cmd)
            raise RuntimeError("끊김")
        return real(cmd, timeout)
    fake.run = boom
    with pytest.raises(RuntimeError):
        go(tmp_path, fake)
    assert cleaned(fake)


# ---------------------------------------------------------------- 건너뜀과 정의 문제

@pytest.mark.parametrize("answers, why", [
    ({"kubectl": [(127, "No such file")]}, "kubectl 명령이 없음"),
    ({"can-i": [(1, "no")]}, "권한 없음"),
    ({"can-i": [(1, "Unable to connect to the server: dial tcp: connection refused")]}, "서버에 닿지 않음"),
])
def test_skip_when_kubectl_unusable(tmp_path, answers, why):
    fake = Fake(**answers)
    r = go(tmp_path, fake)
    assert r["status"] == "skipped" and up_k8s.exit_code(r) == 3 and why in r["line"]
    assert "bundle" not in fake.calls and "create" not in fake.calls and "delete" not in fake.calls


def test_other_kubectl_error_fails(tmp_path):
    fake = Fake()
    fake.answers["can-i"] = [(1, "error: You must be logged in (Unauthorized x509)")]
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and "create" not in fake.calls


@pytest.mark.parametrize("change, why", [
    ({"namespace": "My_Namespace"}, "쿠버네티스 이름"),
    ({"mode": "compose"}, "k8s-job이 아님"),
    ({"extra": 1}, "모르는 칸 extra"),
    ({"definition": "../bundle/definition.json"}, "형식 3이 아님"),
])
def test_bad_spec(tmp_path, change, why):
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    spec.update(change)
    spec["record"] = str(EX / "record.jsonl")
    if not change.get("definition"):
        spec["definition"] = str(EX / "definition.json")
    else:
        spec["definition"] = str(ROOT / "examples" / "bundle" / "definition.json")
    p = tmp_path / "up.json"
    p.write_text(json.dumps(spec), encoding="utf-8")
    fake = Fake()
    r = go(tmp_path, fake, p)
    assert r.get("spec_error") and up_k8s.exit_code(r) == 2 and why in r["line"]
    assert fake.calls == []


def test_bad_project_name(tmp_path):
    fake = Fake()
    r = go(tmp_path, fake, project="Bad_Name")
    assert r.get("spec_error") and fake.calls == []


def test_up_main_dispatches_and_dry_run_runs_nothing(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(up, "run_cmd", lambda *a, **k: pytest.fail("돌리면 안 됨"))
    assert up.main([str(SPEC), "--out", str(tmp_path / "o"), "--project", "fogmap-dry", "--dry-run"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "kubectl version --client"
    assert out[-1] == f"kubectl -n my-namespace get jobs,configmaps,pods -l {LABEL}=fogmap-dry-xxxxxx -o name"
    assert not (tmp_path / "o").exists()


# ---------------------------------------------------------------- 시간 읽기

def test_pod_seconds():
    assert pod_seconds(PODS) == (39, 402)
    assert pod_seconds("") == (None, None)
    assert pod_seconds("install 2026-12-22T01:00:00Z \nexample bad bad\n") == (None, None)   # 아직 끝나지 않음·깨짐


def test_pod_times_query_is_jsonpath_not_full_json(tmp_path):
    """Pod JSON 전체는 출력 가림이 serviceAccountToken 칸을 고쳐 깨뜨림(실제 실행에서 시간이 비었던 까닭)."""
    from fogmap.up import redact
    full = '{"projected": {"sources": [{"serviceAccountToken": {"expirationSeconds": 3607, "path": "token"}}]}}'
    with pytest.raises(ValueError):
        json.loads(redact(full))
    fake = Fake()
    go(tmp_path, fake)
    q = fake.cmds[fake.calls.index("pods")]
    assert q[-2] == "-o" and q[-1].startswith("jsonpath=") and redact(PODS) == PODS


def test_read_example_from_built_bundle():
    ex, image, pkgs, files = read_example(str(EX / "out"))
    assert image == "python:3.12.16-slim" and pkgs == ["scikit-learn==1.10.0", "pandas==3.1.2", "numpy==2.5.5"]
    assert set(files) == {"esa_adb_baseline.py", "requirements.txt", "README.md"}


def _copy_bundle(tmp_path, defn):
    """정의만 바꾼 시험용 묶음 폴더(기록·예제 파일은 사본)."""
    import shutil
    d = tmp_path / "b3"
    shutil.copytree(EX / "example", d / "example")
    shutil.copy(EX / "record.jsonl", d / "record.jsonl")
    (d / "definition.json").write_text(json.dumps(defn, ensure_ascii=False), encoding="utf-8")
    (d / "up-k8s.json").write_text(SPEC.read_text(encoding="utf-8"), encoding="utf-8")
    return d / "up-k8s.json"


# ---------------------------------------------------------------- 만들기 응답이 끊김(검토 2/2 지적 1)

@pytest.mark.parametrize("lost", [{"job"}, {"configmap"}, {"job", "configmap"}])
def test_created_but_response_lost_is_still_cleaned(tmp_path, lost):
    """서버에서 만들어졌는데 응답이 끊기면 고유 이름·표시로 다시 찾아 지움. 남은 것 0."""
    fake = Fake(lost=lost)
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and "만들지 못함" in r["line"]
    assert "find" in fake.calls
    assert not any(k[1] == NAME for k in fake.live)
    assert ["job", NAME] in deletes(fake)


def test_lost_response_and_lookup_failure_is_reported(tmp_path):
    fake = Fake(lost={"job"}, find_fails=True)
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and f"job {NAME}를 만들었는지 확인 못 함(남았을 수 있음)" in r["line"]


def test_lookup_does_not_adopt_others(tmp_path):
    """서버가 분명히 거절하면(AlreadyExists) 다시 찾지 않고, 표시 없는 남의 것은 찾아도 가져오지 않음."""
    others = {("job", NAME): "uid-other-job"}
    fake = Fake(live=others)
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and "find" not in fake.calls and "delete" not in fake.calls
    assert fake.live == others


@pytest.mark.parametrize("msg", [
    "Error from server (Timeout): the server was unable to return a response in the time allotted",
    "Error from server (InternalError): an error on the server has prevented the request from succeeding",
    "Error from server (ServiceUnavailable): the server is currently unable to handle the request",
    "Unable to connect to the server: net/http: TLS handshake timeout",
])
def test_server_errors_that_may_have_created_are_looked_up(tmp_path, msg):
    """(검토 3/3 지적 1, 높음) 만들어졌을 수 있는 서버 오류면 다시 찾아 정리. 남은 것 0."""
    fake = Fake(lost={"job"}, lost_msg=msg)
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and "find" in fake.calls
    assert not any(k[1] == NAME for k in fake.live)


@pytest.mark.parametrize("msg", [
    "Error from server (Forbidden): exceeded quota",
    "Error from server (Invalid): Job.batch is invalid",
    "Error from server (BadRequest): bad",
])
def test_definite_rejections_are_not_looked_up(tmp_path, msg):
    fake = Fake(create=[(1, msg)])
    r = go(tmp_path, fake)
    assert r["status"] == "failed" and "find" not in fake.calls and "delete" not in fake.calls
