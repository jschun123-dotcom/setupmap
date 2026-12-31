"""판정 모델 CI 의 단계들 (I-21, contracts/judge-api.md '파이프라인', research R-14)

    python3 scripts/judge_ci.py validate|build|smoke|record|release|rollback|table

- validate·build·smoke 는 도커가 있는 작업에서, record 는 웹에 닿는 곳에서, release·rollback 은 kubectl 이 있는 작업에서 돈다
- 단계 사이에는 JUDGE_OUT(기본 judge-out) 폴더의 파일로 넘긴다: run.json(이 판의 정보) · stage.json · card.json ·
  eval_report.json · smoke.json · record.json
- 끝 코드: build 는 학습·관문의 끝 코드 그대로(0 통과 · 1 탈락 · 2 못 잼), 나머지는 0 또는 1
- 웹의 [다시 학습]과 [배포]가 부른 파이프라인(trigger, #582)은 JUDGE_DATA·JUDGE_NEXT 나 JUDGE_DEPLOY 를 받는다. 어디까지 왔는지와 멈춘 까닭을 웹에 알린다
- table 은 학습 데이터의 표만 만들어 웹에 올린다(#636). 학습한 판은 build 가 저절로 올린다. 표는 보이기만 하는 것이라 못 올려도 판을 멈추지 않는다
- 비밀값은 환경 변수로만 받고 명령 인자·파일·로그에 넣지 않는다
"""
import base64
import contextlib
import hashlib
import io
import json
import os
import platform
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
JUDGE = SERVICE / "judge"
sys.path[:0] = [str(JUDGE), str(SERVICE / "scripts")]

import change_kind  # noqa: E402
import prepare_exclude  # noqa: E402
import training_merge  # noqa: E402
from pipeline_api import Api, ApiError  # noqa: E402

IMAGE = "my-namespace/fogmap-judge"
EVIDENCE = IMAGE + "-evidence"  # 통과한 판의 eval_report.json 만 든 이미지. 다음 판이 이것과 견준다. 쓰는 컨테이너가 없어 러너를 정리하면 지워질 수 있다(#626)
BASE_IMAGE = "python:3.12-slim"
MODEL, ALIAS = "fogmap-judge", "champion"
SECRET = "fogmap-judge-1"  # deploy/web/k8s/deployment.yaml 과 같은 이름
FAULTS = ("ready_fail", "first_try_500", "predict_500")
HELD = 2
TURN_SECONDS = 15  # 아직 때가 아닐 때 다시 묻는 간격


class Stop(Exception):
    """화면에 보여도 되는 까닭"""


def say(text):
    print(text, flush=True)


def sh(args, *, data=None, check=True, show=False, env=None):
    """명령 하나. show 가 아니면 출력을 받아 돌려주고, 실패해도 그 글을 찍지 않는다(경로나 값이 섞일 수 있음)"""
    p = subprocess.run(args, input=data, stdout=None if show else subprocess.PIPE, stderr=None if show else subprocess.PIPE,
                       env=None if env is None else {**os.environ, **env})
    if check and p.returncode:
        raise Stop(f"{args[0]} {args[1]} 실패(끝 코드 {p.returncode})")
    return p


def out_dir():
    return Path(os.environ.get("JUDGE_OUT", "judge-out"))


def save(name, obj):
    out_dir().mkdir(parents=True, exist_ok=True)
    (out_dir() / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def load(name):
    path = out_dir() / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def sha(data):
    return hashlib.sha256(data).hexdigest()


def commit():
    return os.environ["CI_COMMIT_SHA"]


def read_version():
    v = (JUDGE / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", v):
        raise Stop("judge/VERSION 은 1.2.3 꼴이어야 함")
    return v


def read_data_version():
    v = (JUDGE / "DATA_VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9a-f]{8}", v):
        raise Stop("judge/DATA_VERSION 은 해시 앞 8자여야 함")
    return v


# ---------- 웹이 부른 파이프라인 ----------

def called(name, like):
    """부를 때 넘긴 값. 부른 파이프라인이 아니면 없는 것으로 본다"""
    value = os.environ.get(name, "") if os.environ.get("CI_PIPELINE_SOURCE") == "trigger" else ""
    if value and not re.fullmatch(like, value):
        raise Stop(f"{name} 의 꼴이 정한 것과 다름")
    return value


def web_number():
    """이 파이프라인이 맡은 웹의 판 번호. 웹이 부른 것이 아니면 빈 글"""
    return called("JUDGE_NEXT", r"\d+\.\d+\.\d+") or called("JUDGE_DEPLOY", r"\d+\.\d+\.\d+")


def pipeline_id():
    number = os.environ.get("CI_PIPELINE_ID", "")
    return int(number) if number.isdigit() else None


def ticket():
    """[배포]를 부를 때 받은 표. 웹이 GitLab 에서 번호를 받기 전에 이 작업이 시작해도 웹이 알아본다"""
    return called("JUDGE_TICKET", r"[0-9a-f]{32}") or None


def tell(stage, state="running", **more):
    """웹에 어디까지 왔는지 알린다"""
    if stage == "deploy":
        more["ticket"] = ticket()
    return Api().call("POST", f"/ops/pipeline/training-runs/{web_number()}/step", {"stage": stage, "state": state, "pipeline_id": pipeline_id(), **more}, retries=3)


def manifest_sha():
    """배포에 쓰는 파일의 지문. 학습한 뒤에 바뀌었으면 배포하지 않는다(자료 말고 다른 변화가 함께 나가지 않게)"""
    return sha(b"".join((JUDGE / "k8s" / n).read_bytes() for n in ("service.yaml", "deployment.yaml")))


def merged(data8, base_version, folder, out):
    """웹에서 더한 줄을 받아 바탕 판에 합친다. 돌려줌: (새 판의 폴더, MANIFEST)"""
    got = Api().call("GET", f"/ops/pipeline/training/{data8}", retries=3, timeout=120)
    if training_merge.rows_hash(got["body"], got["base_version"], got["exam_sha"]) != got["data_hash"] or got["data_hash"][:8] != data8:
        raise Stop("웹에서 받은 줄이 저장한 판의 해시와 다름")
    if got["base_version"] != base_version:
        raise Stop("웹의 자료 판이 다른 바탕 판에서 만들어짐. 웹에서 새로 올려 저장해야 함")
    try:
        return training_merge.merge(folder, got["body"], out)
    except training_merge.MergeError as e:
        raise Stop(f"자료를 합치지 못함: {e}") from None


# ---------- 도커 ----------

def image_exists(name):
    return sh(["docker", "image", "inspect", name], check=False).returncode == 0


def image_field(name, field):
    return sh(["docker", "image", "inspect", "--format", "{{" + field + "}}", name]).stdout.decode().strip()


def drop_images(*names):
    for n in names:
        sh(["docker", "image", "rm", n], check=False)


CORES = "4"          # 함께 쓰는 서버에서 관문을 재는 상자가 쓰는 코어. 학습과 점검의 상한은 judge/Makefile 의 CORES
BUSY_WAIT_S = 600    # 서버가 붐빌 때 기다리는 시간. validate 작업의 시간 한도(15분) 안
BUSY_LOOK_S = 30


def wait_for_room(wait=None):
    """서버가 이미 붐비면(1분 부하가 코어의 수보다 많으면) 무거운 일을 시작하지 않고 기다린다. 끝내 붐비면 까닭을 말하고 멈춘다.
    작업 상자에서 보이는 것은 도커가 도는 가상 머신의 부하라, 그 밖에서 도는 남의 프로그램은 보이지 않는다"""
    cores = os.cpu_count() or 1
    for left in range(BUSY_WAIT_S // BUSY_LOOK_S, -1, -1):
        try:
            load = os.getloadavg()[0]
        except (AttributeError, OSError):
            return
        if load <= cores:
            return
        if left:
            say(f"서버가 붐빔(부하 {load:.0f}, 코어 {cores}). {BUSY_LOOK_S}초 뒤에 다시 봄")
            (wait or time.sleep)(BUSY_LOOK_S)
    raise Stop(f"서버가 붐벼 학습을 시작하지 않음(부하 {load:.0f}, 코어 {cores}). {BUSY_WAIT_S // 60}분을 기다림. 덜 붐빌 때 다시 돌릴 것")


@contextlib.contextmanager
def container(*args, create=False, env=None):
    """띄우거나(create 면 만들기만) 끝나면 지운다. 비밀값은 env 로 주고 인자에는 이름만 적는다"""
    box = sh(["docker", *(["create"] if create else ["run", "-d"]), *args], env=env).stdout.decode().strip()
    try:
        yield box
    finally:
        sh(["docker", "rm", "-f", "-v", box], check=False)


@contextlib.contextmanager
def judge_running(image, token):
    """파드와 같은 상한(메모리 1Gi, CPU 1)으로 띄우고 준비될 때까지 기다린다"""
    ready = "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=5)"
    with container("--memory", "1g", "--cpus", "1", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                   "-e", "FOGMAP_JUDGE_TOKEN", image, env={"FOGMAP_JUDGE_TOKEN": token}) as box:
        for _ in range(60):
            if sh(["docker", "exec", box, "python", "-c", ready], check=False).returncode == 0:
                break
            time.sleep(1)
        else:
            raise Stop("이미지가 60초 안에 준비되지 않음")
        yield box


def untar(data, folder):
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(folder, filter="data")


def fetch_data(version, folder):
    """러너 서버의 비공개 자료 판 하나를 이 작업 안으로 옮긴다. 도커가 그 서버의 폴더를 읽는다.
    경로도 가린 값이라 오류에 적지 않는다. 옮긴 것은 작업과 함께 사라지고 산출물에 넣지 않는다"""
    host = os.environ.get("FOGMAP_TRAIN_DATA_DIR", "").rstrip("/")
    if not host:
        raise Stop("CI 변수 FOGMAP_TRAIN_DATA_DIR 이 없음")
    try:  # --mount 는 없는 폴더를 새로 만들지 않고 실패한다
        data = sh(["docker", "run", "--rm", "--network", "none",
                   "--mount", f"type=bind,source={host}/{version},target=/data/{version},readonly",
                   BASE_IMAGE, "tar", "-C", "/data", "-cf", "-", version]).stdout
    except Stop:
        raise Stop(f"러너의 자료 폴더에서 판 {version} 을 읽지 못함") from None
    untar(data, folder)
    return Path(folder) / version


# ---------- 학습 기록 ----------

class Mlflow:
    """REST 만 쓴다(3.19.0 에서 확인). 별칭을 옮기고 모델 파일을 받는 데 mlflow 패키지까지는 필요 없다"""

    def __init__(self, uri=None):
        self.uri = (uri or os.environ.get("FOGMAP_MLFLOW_URI", "")).rstrip("/")
        if not self.uri:
            raise Stop("FOGMAP_MLFLOW_URI 가 없음")

    def call(self, method, path, body=None, missing_ok=()):
        req = urllib.request.Request(self.uri + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json"}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            with contextlib.suppress(ValueError, AttributeError):
                if json.loads(e.read()).get("error_code") in missing_ok:
                    return None
            hint = " (서버를 --allowed-hosts 로 띄웠는지 볼 것)" if e.code == 403 else ""
            raise Stop(f"학습 기록 서버가 {e.code} 로 답함{hint}") from None
        except OSError as e:
            raise Stop(f"학습 기록 서버에 닿지 못함({type(e).__name__})") from None

    def api(self, method, name, body=None, query=None, **kw):
        path = f"/api/2.0/mlflow/{name}" + ("?" + urllib.parse.urlencode(query) if query else "")
        got = self.call(method, path, body, **kw)
        return None if got is None else json.loads(got or b"{}")

    def metrics(self, run_id, values):
        now = int(time.time() * 1000)
        self.api("POST", "runs/log-batch", {"run_id": run_id, "metrics": [
            {"key": k, "value": v, "timestamp": now, "step": 0} for k, v in values.items()]})

    def param(self, run_id, key, value):
        self.api("POST", "runs/log-batch", {"run_id": run_id, "params": [{"key": key, "value": value}]})

    def file(self, run_id, name):
        return self.call("GET", "/get-artifact?" + urllib.parse.urlencode({"path": name, "run_uuid": run_id}))

    def model_version(self, run_id):
        """그 학습의 등록 번호. 없으면 등록한다. 여러 번 불러도 하나다"""
        self.api("POST", "registered-models/create", {"name": MODEL}, missing_ok=("RESOURCE_ALREADY_EXISTS",))
        found = self.api("GET", "model-versions/search", query={"filter": f"name='{MODEL}' and run_id='{run_id}'"})
        if found.get("model_versions"):
            return str(found["model_versions"][0]["version"])
        source = self.api("GET", "runs/get", query={"run_id": run_id})["run"]["info"]["artifact_uri"]
        made = self.api("POST", "model-versions/create", {"name": MODEL, "source": source, "run_id": run_id})
        return str(made["model_version"]["version"])

    def set_alias(self, version):
        """version 이 없으면(직전 판이 없던 때) 별칭을 지운다. 이미 없어도 된다"""
        body = {"name": MODEL, "alias": ALIAS}
        if version:
            self.api("POST", "registered-models/alias", {**body, "version": str(version)})
        else:
            self.api("DELETE", "registered-models/alias", body, missing_ok=("RESOURCE_DOES_NOT_EXIST", "INVALID_PARAMETER_VALUE"))


# ---------- validate ----------

BLANKS = {"gate.yaml": ("simple_rule", "min_recall_at_k"), "model_config.yaml": ("features",)}
TABLE = SERVICE / "deploy" / "judge_releases.md"


def stop_if_blank():
    """사람의 답(Q64)을 기다리는 칸이 비어 있으면 학습하기 전에 멈춘다. 이 작업에는 yaml 이 없어 글로 본다"""
    for name, keys in BLANKS.items():
        text = (JUDGE / name).read_text(encoding="utf-8")
        for key in keys:
            if not re.search(rf"(?m)^ *{key}: *[^ #\n]", text):
                raise Stop(f"judge/{name} 의 {key} 가 비어 있음. Q64 의 답을 채운 뒤 올림")


def table_hashes(text):
    """릴리스 표에 적힌 {이름: TEST_HASH}. 빈칸은 뺀다"""
    rows = [[c.strip().strip("`") for c in ln.strip().strip("|").split("|")] for ln in text.splitlines() if ln.startswith("|")]
    head = next((r for r in rows if r[0] == "R" and "TEST_HASH" in r), None)
    if head is None:
        raise Stop("릴리스 표에서 TEST_HASH 칸을 찾지 못함")
    return {r[0]: r[head.index("TEST_HASH")] for r in rows if re.fullmatch(r"R[1-5][ab]?", r[0]) and len(r) == len(head) and r[head.index("TEST_HASH")]}


def same_test(base_commit):
    """시험 묶음이 R1 부터 그대로인가. 바뀌면 릴리스끼리 점수를 견줄 수 없다. 표(떨어진 판도 적힘)와 현행 판의 커밋을 둘 다 본다"""
    now = json.loads((JUDGE / "MANIFEST.json").read_text(encoding="utf-8"))["test_hash"]
    if not re.search(rf"(?m)^devset_sha256: {re.escape(now)}[0-9a-f]{{56}}\b", (JUDGE / "gate.yaml").read_text(encoding="utf-8")):
        raise Stop("judge/MANIFEST.json 의 test_hash 가 gate.yaml 의 것과 다름")
    seen = table_hashes(TABLE.read_text(encoding="utf-8"))
    if base_commit:
        seen["현행 판"] = json.loads(sh(["git", "-C", str(SERVICE), "show", f"{base_commit}:service/judge/MANIFEST.json"]).stdout)["test_hash"]
    if other := [name for name, h in seen.items() if h != now]:
        raise Stop(f"시험 묶음(TEST_HASH {now})이 {', '.join(other)} 의 것과 다름. R1~R5 동안 바꾸지 않음")


# 릴리스 이름마다 있어야 할 변화 종류. 이름을 올리는 것을 잊으면 옛 최소 점수로 통과할 수 있어 맞는지 본다
RELEASES = {"R1": "baseline", "R2": "code", "R3": "data", "R4": "model", "R5a": "incident", "R5b": "incident"}


def same_release(kind, base_commit, now=None, taken=()):
    """정해 둔 이름이고, 변화 종류와 맞고, 현행 판의 이름보다 앞이 아닌가. 떨어진 판을 고쳐 같은 이름으로 다시 올리는 것은 됨"""
    name = (JUDGE / "RELEASE").read_text(encoding="utf-8").strip()
    order = change_kind.release_order(name)
    if order is None:
        raise Stop("judge/RELEASE 는 R1~R4, R5a, R5b 이거나 R6 부터의 R 다음 수여야 함")
    if name in taken:
        raise Stop(f"judge/RELEASE 의 {name} 은 웹에서 다시 학습한 판이 이미 씀. 다음 이름으로 올려야 함")
    if base_commit:
        if not now:  # 웹의 판이면 이름이 커밋이 아니라 웹에 있다
            got = sh(["git", "-C", str(SERVICE), "show", f"{base_commit}:service/judge/RELEASE"], check=False)
            now = got.stdout.decode().strip() if got.returncode == 0 else ""  # R1, R2 때는 이 파일이 없었음
        if now and (change_kind.release_order(now) or (0, "")) > order:
            raise Stop(f"judge/RELEASE 가 {name} 인데 현행 판은 {now} 임. 앞의 이름으로 돌아가면 앞의 최소 점수로 재게 됨")
    if RELEASES.get(name, kind) != kind:  # 목록에 없는 것은 R6 부터뿐이고, 그때는 종류를 정해 두지 않음
        raise Stop(f"judge/RELEASE 는 {name} 인데 변화 종류가 {kind} 임({RELEASES[name]} 이어야 함). 이름을 올렸는지, 다른 변화가 섞였는지 볼 것")
    return name


def validate():
    data_version, fault, web = read_data_version(), os.environ.get("R5_FAULT", ""), called("JUDGE_DATA", r"[0-9a-f]{8}")
    version, release_name = web_number() if web else read_version(), None
    if web:
        order = change_kind.release_order((JUDGE / "RELEASE").read_text(encoding="utf-8").strip())
        release_name = tell("check", floor=order[0] if order else 0)["release_name"]
        fault = ""
    if fault and fault not in FAULTS:
        raise Stop("모르는 R5_FAULT 값")
    now = Api().call("GET", "/ops/pipeline/current", retries=2)
    used = now.get("web_used") or {"labels": [], "names": []}
    if image_exists(f"{IMAGE}:{version}") or now.get("version_label") == f"judge@{version}" or not web and f"judge@{version}" in used["labels"]:
        raise Stop(f"판 {version} 은 이미 있음. judge/VERSION 을 올려야 함")
    stop_if_blank()
    same_test(now.get("code_commit"))
    got = subprocess.run([sys.executable, str(JUDGE / "change_kind.py"), "--base", now.get("code_commit") or "",
                          *(["--fault"] if fault else [])], stdout=subprocess.PIPE)
    if got.returncode:
        raise Stop("변화 종류를 정하지 못함(위의 까닭)")
    kind = got.stdout.decode().strip()
    if web:
        if kind not in ("redeploy", "baseline"):
            raise Stop(f"자료 말고 다른 변화({kind})가 아직 배포되지 않고 저장소에 있음. 한 번에 하나만 바꾸므로 그것부터 올려야 함")
        kind = "data" if kind == "redeploy" else kind
    else:
        release_name = same_release(kind, now.get("code_commit"), now.get("web_release"), used["names"])
    wait_for_room()  # 바로 뒤의 build 가 서버를 가장 많이 쓴다
    web = web or now.get("web_data")  # 현행 판이 웹의 자료로 배웠으면 코드나 모델만 바꾼 판도 그 자료로 잰다. 옛 자료로 돌아가지 않게
    with tempfile.TemporaryDirectory() as tmp:
        try:
            folder = fetch_data(data_version, tmp)
            manifest = prepare_exclude.load_pack(folder)[0]
        except prepare_exclude.PackError as e:
            raise Stop(f"자료 판 {data_version}: {e}") from None
        if json.loads((JUDGE / "MANIFEST.json").read_text(encoding="utf-8"))["pack"] != manifest:
            raise Stop(f"judge/MANIFEST.json 이 서버의 자료 판 {data_version} 의 것과 다름")
        base_version = data_version
        if web:
            folder, manifest = merged(web, base_version, folder, Path(tmp) / "merged")
            data_version = manifest["data_hash"][:8]
            devset = re.search(r"(?m)^devset_sha256: ([0-9a-f]{64})", (JUDGE / "gate.yaml").read_text(encoding="utf-8"))[1]
            seen = prepare_exclude.check(folder, devset)  # 학습 전에 train.py 가 하는 검사와 같은 것. 여기서 먼저 멈춘다
            if seen.code:
                raise Stop("합친 자료가 누수 검사를 지나지 못함: " + "; ".join(seen.reasons))
    # 여기서 받은 현행 판을 뒤 단계가 모두 쓴다. 평가하는 사이 바뀌면 release 의 begin 이 막는다
    save("run.json", {"version": version, "data_version": data_version, "data_hash": manifest["data_hash"], "commit": commit(),
                      "kind": kind, "fault": fault, "base": now, "release": release_name, "base_data": base_version, "web_data": web})
    if web_number():
        tell("check", data_hash=manifest["data_hash"], manifest_sha=manifest_sha())
    say(f"판 {version} · 종류 {kind} · 견줄 현행 판 {now.get('version_label') or '없음'}")


# ---------- build ----------

def held(reason):
    """못 잰 까닭을 stage.json 에 남긴다. 이미 있는 값은 지우지 않는다"""
    stage = load("stage.json") or {"stage_reached": "train", "leak_overlap": None, "mlflow_run_id": None}
    save("stage.json", {**stage, "exit_code": stage.get("exit_code") or HELD, "reasons": [*stage.get("reasons", []), reason]})
    say(f"보류: {reason}")


def pack_of(run, tmp):
    """학습과 관문이 볼 자료 판의 폴더가 든 곳. 웹의 자료면 validate 와 같은 것을 다시 만들어 해시로 견준다"""
    data_dir = Path(tmp) / "data"
    data_dir.mkdir()
    if not run["web_data"]:
        fetch_data(run["data_version"], data_dir)
        return data_dir
    base = Path(tmp) / "base"
    base.mkdir()
    manifest = merged(run["web_data"], run["base_data"], fetch_data(run["base_data"], base), data_dir)[1]
    if manifest["data_hash"] != run["data_hash"]:
        raise Stop("합친 자료가 점검한 것과 다름")
    return data_dir


def committed_judge(folder, ref="HEAD"):
    """그 커밋의 service/judge 만 꺼낸다. 저장소 맨 위에서 불러야 한다: 아래 폴더에서 부르면 git 이 그 폴더로 한 번 더 좁혀 빈 묶음을 준다"""
    untar(sh(["git", "-C", str(SERVICE.parent), "archive", f"{ref}:service/judge"]).stdout, folder)
    if not (Path(folder) / "Dockerfile").is_file():
        raise Stop("커밋에서 꺼낸 service/judge 에 Dockerfile 이 없음")


def unseen(run, source, data_dir, model_dir, tmp):
    """처음 보는 분야(결정 154): 후보와 현행 판이 도메인을 하나씩 통째로 빼고 배워 같은 문제를 풂. 나온 것은 model_dir/unseen.json(산출물에는 남기지 않음).
    현행 판은 그 판의 커밋의 코드로, 자기가 배운 자료로 다시 배움(자료만 바꾼 판에서도 견줄 것이 있게). 재지 못하면 까닭만 말하고, 관문이 '못 잼'으로 보류함"""
    base = run["base"]
    if not base.get("version_id"):
        return
    code, packs, began = Path(tmp) / "champion", Path(tmp) / "champion_packs", time.monotonic()
    code.mkdir()
    packs.mkdir()
    try:
        committed_judge(code, base["code_commit"])
        version = (code / "DATA_VERSION").read_text(encoding="utf-8").strip()
        pack = fetch_data(version, packs)
        if base.get("web_data"):  # 웹에서 다시 학습한 판
            # 받지 못하면(지워 달라는 요청이 온 자료도) 다른 자료로 견주지 않음: 현행 판보다 약한 상대가 되어 나빠진 후보가 지날 수 있음.
            # 못 잰 것으로 보류하고, 그때 무엇과 견줄지는 사람이 정함(이슈 #608 의 열린 항목)
            pack = merged(base["web_data"], version, pack, packs / "merged")[0]
        sh(["docker", "build", "-f", str(Path(source) / "unseen.Dockerfile"), "--no-cache-filter", "measure", "--output", f"type=local,dest={model_dir}",
            "--build-context", f"data={Path(data_dir) / run['data_version']}", "--build-context", f"champion={code}", "--build-context", f"champion_data={pack}", str(source)], show=True)
        say(f"처음 보는 분야를 재는 데 {time.monotonic() - began:.0f}초")
    except (Stop, ApiError) as e:
        say(f"처음 보는 분야를 재지 못함: {e}")


TABLE_BYTES = 600_000  # 한 번에 올리는 글. 웹의 앞단이 1MB 까지 받는다


def table_parts(out):
    """만든 표를 묶음으로. 줄보다 그 줄의 연구가 늦게 가지 않게 연구를 앞세운다"""
    part, size = {"studies": [], "rows": []}, 0
    for name in ("studies", "rows"):
        for line in (Path(out) / f"{name}.jsonl").read_text(encoding="utf-8").splitlines():
            more = len(json.dumps(json.loads(line)))  # 보낼 때의 크기(글자를 \\u 로 적음)
            if size + more > TABLE_BYTES and size:
                yield part
                part, size = {"studies": [], "rows": []}, 0
            part[name].append(json.loads(line))
            size += more
    yield part


def send_table(source, pack, web_data, tmp):
    """학습 데이터의 줄과 피처의 값을 만들어 웹의 표로 올린다. 시험 묶음은 문제 수만"""
    began, out = time.monotonic(), Path(tmp) / "table"
    out.mkdir()
    sh(["docker", "build", "-f", str(Path(source) / "table.Dockerfile"), "--no-cache-filter", "made", "--output", f"type=local,dest={out}",
        "--build-context", f"data={pack}", str(source)], show=True)
    meta, manifest = (json.loads(p.read_text(encoding="utf-8")) for p in (out / "meta.json", Path(pack) / "MANIFEST.json"))
    base_rows = manifest.get("base_rows", meta["rows"])  # 저장소에 적힌 바탕의 수가 아니라 합칠 때 실제로 있던 수(training_merge.py). 합치지 않았으면 모두 바탕
    api = Api()
    number = api.call("POST", "/ops/pipeline/training-tables", {"data_hash": manifest["data_hash"], "web_data": web_data, "base_rows": base_rows, "row_count": meta["rows"],
                                                               "study_count": meta["studies"], "exam_count": manifest["files"]["devset.jsonl"]["count"], "features": meta["features"]})["table_no"]
    for n, part in enumerate(table_parts(out), 1):
        api.call("POST", f"/ops/pipeline/training-tables/{number}/rows", {"part": n, **part}, retries=3, timeout=120)
    api.call("POST", f"/ops/pipeline/training-tables/{number}/finish", {}, retries=3, timeout=120)
    say(f"학습 데이터의 표를 올림: 줄 {meta['rows']}개, {time.monotonic() - began:.0f}초")


def table():
    """표만 올린다. JUDGE_TABLE: 웹의 자료 판(해시 앞 8자), 바탕 판만이면 base"""
    wanted = os.environ.get("JUDGE_TABLE", "")
    if not re.fullmatch(r"base|[0-9a-f]{8}", wanted):
        raise Stop("JUDGE_TABLE 은 base 이거나 웹의 자료 판의 해시 앞 8자여야 함")
    wait_for_room()
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "judge"
        source.mkdir()
        committed_judge(source)
        version, web = read_data_version(), None if wanted == "base" else wanted
        pack = fetch_data(version, tmp)
        if web:
            pack = merged(web, version, pack, Path(tmp) / "merged")[0]
        send_table(source, pack, web, tmp)


def cpu_kind():
    """학습한 기계의 CPU. 예: 'arm64 Apple M5 Ultra'. 이름을 모르면 종류만"""
    name = ""
    with contextlib.suppress(OSError, Stop):
        if sys.platform == "darwin":
            name = sh(["sysctl", "-n", "machdep.cpu.brand_string"], check=False).stdout.decode()
        else:
            lines = Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines()
            name = next((x.partition(":")[2] for x in lines if x.startswith("model name")), "")
    return f"{platform.machine()} {name.strip()}".strip()


def note_cpu(stage):
    """같은 자료와 코드라도 CPU 가 다르면 숫자가 달라질 수 있어 적어 둔다(#520). 판정에는 쓰지 않으므로 기록이 안 되어도 멈추지 않는다.
    train.py 가 아니라 여기서 재는 까닭: train.py 를 고치면 다시 학습하게 되고, 컨테이너 안에서는 CPU 이름이 안 보일 수 있다"""
    save("stage.json", {**stage, "cpu": cpu_kind()})
    if stage.get("mlflow_run_id"):
        try:
            Mlflow().param(stage["mlflow_run_id"], "cpu", cpu_kind())
        except Stop as e:
            say(f"CPU 종류를 학습 기록에 남기지 못함: {e}")


def train(run, source, data_dir, model_dir):
    """이미지의 model 단계까지만 지어 모델과 기록을 꺼낸다. 돌려줌: 학습과 점검(judge/check.py)의 끝 코드"""
    # 학습이 실패해도 그 단계는 성공으로 남으므로, 지난번 결과를 다시 쓰지 않게 train 단계는 늘 새로 돌린다
    sh(["docker", "build", "--target", "model", "--no-cache-filter", "train", "--add-host", "host.docker.internal:host-gateway",
        "--output", f"type=local,dest={model_dir}", "--build-context", f"data={data_dir}",
        "--build-arg", f"DATA_VERSION={run['data_version']}", "--build-arg", f"GIT_SHA={run['commit']}",
        "--build-arg", f"FOGMAP_MLFLOW_URI={os.environ.get('FOGMAP_MLFLOW_URI', '')}", str(source)], show=True)
    stage = json.loads((Path(model_dir) / "stage.json").read_text(encoding="utf-8"))
    note_cpu(stage)
    if (Path(model_dir) / "reports").is_dir():  # 과적합과 누수 점검. 떨어져도 산출물로 남김
        shutil.copytree(Path(model_dir) / "reports", out_dir() / "reports", dirs_exist_ok=True)
    return stage["exit_code"]


def champion_model(base, folder):
    """현행 판의 모델 파일과 카드를 그 학습 기록에서 받는다. 한 글자라도 다르면 쓰지 않는다. 돌려줌: 카드"""
    log = Mlflow()
    files = {n: log.file(base["mlflow_run_id"], n) for n in ("model.json", "card.json")}
    card = json.loads(files["card.json"])
    if not sha(files["model.json"]) == base["model_sha256"] == card["model_sha256"]:
        raise Stop("받은 모델 파일이 현행 판의 것과 다름")
    for name, data in files.items():
        (Path(folder) / name).write_bytes(data)
    return card


def reuse(run, model_dir):
    """학습하지 않는 종류: 현행 판의 모델을 그대로 쓴다"""
    base = run["base"]
    card = champion_model(base, model_dir)
    keep = ("model_version", "model_sha256", "data_hash", "devset_sha", "gate_spec_sha", "source_commit", "leak_overlap", "seed", "lib_versions")
    save("stage.json", {"stage_reached": "train", "exit_code": 0, "reasons": [], "mlflow_run_id": base["mlflow_run_id"],
                        "git_sha": card.get("git_sha"), **{k: card.get(k) for k in keep}})


def champion_report(run, folder):
    """현행 판이 통과할 때 남긴 eval_report.json. 러너에서 지워졌으면 False: 현행 판의 이미지가 같은 문제를 푼 순서로 관문이 다시 셈한다"""
    name = f"{EVIDENCE}:{run['base']['image_tag'].rpartition(':')[2]}"
    if not image_exists(name):
        say(f"현행 판의 평가 기록 {name} 이 러너에 없음. 현행 판의 이미지로 다시 잼")
        return False
    with container(name, "none", create=True) as box:
        sh(["docker", "cp", f"{box}:/eval_report.json", str(folder / "champion.json")])
    return True


def champion_again(base, tmp):
    """러너에서 지워진 현행 판의 이미지를 임시 이름으로 다시 짓는다(#626): 그 판의 커밋의 코드에, 학습 기록에 남은 그 판의 모델 파일(자료의 기록도 이 안에 있음).
    다시 배우지는 않는다: 기계가 다르면 숫자가 달라질 수 있어 떠 있는 판과 같다고 할 수 없음. 모델과 자료의 해시가 판 기록과 다르면 Stop"""
    code, model = Path(tmp) / "champion_code", Path(tmp) / "champion_model"
    for d in (code, model):
        d.mkdir()
    committed_judge(code, base["code_commit"])
    if champion_model(base, model)["data_hash"] != base["data_hash"]:
        raise Stop("학습 기록의 자료 판이 현행 판의 것과 다름")
    name = f"{IMAGE}:champion-{os.environ['CI_PIPELINE_ID']}"
    sh(["docker", "build", "--build-context", f"model={model}", "--build-arg", f"VERSION={base['image_tag'].rpartition(':')[2]}", "-t", name, str(code)], show=True)
    return name


def champion_ranks(run, candidate, work):
    """현행 판의 이미지를 띄워 같은 비교 묶음의 순서를 매기게 한다(결정 098의 짝지은 차이). 후보를 띄우기 전에 끝내 응답 시간에 섞이지 않게 한다.
    돌려줌: 재지 못한 까닭과 할 일(운영 화면에 보임), 쟀으면 None. 까닭이 있으면 관문이 '못 잼'으로 끝난다. 순서 파일은 임시 폴더에만 있고 산출물에 넣지 않는다"""
    image, began, again = run["base"]["image_tag"], time.monotonic(), None
    if not image_exists(image):
        say(f"현행 판의 이미지 {image} 이 러너에 없음. 그 판의 커밋과 모델 파일로 다시 지음")
        try:
            image = again = champion_again(run["base"], work.parent)
        except (Stop, OSError, ValueError, KeyError, TypeError) as e:
            why = str(e) if isinstance(e, Stop) else type(e).__name__
            return f"현행 판의 이미지 {image} 이 러너에 없고 똑같이 다시 짓지도 못해({why}) 새 판과 견주지 못함. 다시 눌러 보고, 또 멈추면 서버를 맡은 사람이 그 이미지를 되살려야 함"
    failed = "현행 판이 시험 문제를 끝까지 풀지 못해 새 판과 견주지 못함{}. 다시 눌러 보고, 또 멈추면 GitLab 의 judge-build 작업 기록을 볼 것"
    token = secrets.token_hex(16)
    try:
        with judge_running(image, token) as box, \
             container("--cpus", CORES, "--network", f"container:{box}", "-e", "FOGMAP_JUDGE_TOKEN", candidate, "python", "/work/evaluate.py", "ranks",
                       "--url", "http://127.0.0.1:8000", "--devset", "/work/devset.jsonl", "--out", "/tmp/champion_ranks.json",
                       create=True, env={"FOGMAP_JUDGE_TOKEN": token}) as ev:
            sh(["docker", "cp", str(work), f"{ev}:/work"])
            if sh(["docker", "start", "-a", ev], check=False, show=True).returncode:
                return failed.format("")
            sh(["docker", "cp", f"{ev}:/tmp/champion_ranks.json", str(work / "champion_ranks.json")])
    except Stop as e:
        return failed.format(f"({e})")
    finally:
        if again:
            drop_images(again)
    (work / "champion_ranks.json").chmod(0o644)
    say(f"현행 판이 비교 묶음을 푸는 데 {time.monotonic() - began:.0f}초")
    return None


def evaluate(run, candidate, data_dir, model_dir, tmp):
    """후보를 띄워 관문을 잰다. 돌려줌: evaluate.py 의 끝 코드"""
    work = Path(tmp) / "eval"
    work.mkdir()
    for path in (JUDGE / "evaluate.py", JUDGE / "change_kind.py", JUDGE / "gate.yaml", JUDGE / "RELEASE",
                 Path(data_dir) / run["data_version"] / "devset.jsonl", Path(data_dir) / run["data_version"] / "pairs.jsonl",
                 Path(model_dir) / "card.json"):
        shutil.copyfile(path, work / path.name)
    (work / "RELEASE").write_text(run["release"] + "\n", encoding="utf-8")  # 웹의 판은 이름이 저장소가 아니라 웹에 있다
    base, options = run["base"], []
    if base.get("version_id"):
        options = ["--champion", "/work/champion.json"] if champion_report(run, work) else ["--champion-model", base.get("model_version") or ""]
    if (Path(model_dir) / "unseen.json").is_file():  # 산출물에는 남기지 않음. 셈한 값은 eval_report.json 에
        shutil.copyfile(Path(model_dir) / "unseen.json", work / "unseen.json")
        options += ["--unseen", "/work/unseen.json"]
    work.chmod(0o755)
    for path in work.iterdir():
        path.chmod(0o644)  # 이미지 안의 사용자(1000)가 읽는다

    if base.get("version_id"):
        if trouble := champion_ranks(run, candidate, work):
            say(trouble)
            options += ["--champion-trouble", trouble]
        else:
            options += ["--champion-ranks", "/work/champion_ranks.json"]
    token = secrets.token_hex(16)
    with judge_running(candidate, token) as box:
        size = image_field(candidate, ".Size")

        def once(memory):
            # 비교 묶음을 산출물이나 후보 이미지에 남기지 않으려고, 후보와 네트워크만 나누는 컨테이너에서 돌린다
            # PYTHONPATH: 단순 규칙이 이미지 안의 app/(글을 벡터로)을 씀
            with container("--cpus", CORES, "--network", f"container:{box}", "-e", "FOGMAP_JUDGE_TOKEN", "-e", "PYTHONPATH=/srv", candidate,
                           "python", "/work/evaluate.py", "--url", "http://127.0.0.1:8000", "--devset", "/work/devset.jsonl",
                           "--pairs", "/work/pairs.jsonl", "--card", "/work/card.json",
                           "--kind", run["kind"], "--image-bytes", size, "--out", "/tmp/eval_report.json", *options,
                           *(["--memory-bytes", memory] if memory else []), create=True, env={"FOGMAP_JUDGE_TOKEN": token}) as ev:
                sh(["docker", "cp", str(work), f"{ev}:/work"])
                code = sh(["docker", "start", "-a", ev], check=False, show=bool(memory)).returncode
                if memory:
                    sh(["docker", "cp", f"{ev}:/tmp/eval_report.json", str(out_dir() / "eval_report.json")])
                return code
        # 메모리 최고값은 부하를 준 뒤에야 나온다. 한 번은 부하만 주고, 두 번째 값을 쓴다
        once(None)
        peak = sh(["docker", "exec", box, "cat", "/sys/fs/cgroup/memory.peak"], check=False).stdout.decode().strip()
        if not peak.isdigit():
            raise Stop("후보 컨테이너의 최고 메모리를 읽지 못함")
        return once(peak)


def note_scores(run):
    """관문에서 잰 주요·보조 지표를 산출물의 모델 카드와 학습 기록에 남긴다(결정 065). 합격과 상관없어 기록이 안 되어도 멈추지 않는다.
    이미지 안의 카드는 평가 전에 구워져 이 칸이 없다"""
    got, card = load("eval_report.json") or {}, load("card.json")
    if got.get("recall") is None or not got.get("extras"):
        return
    values = {k: v for k, v in {f"recall_at_{got['k']}": got["recall"], **{f"{n}_at_{got['k']}" if n != "roc_auc" else n: v
                                for n, v in got["extras"].items()}}.items() if v is not None}
    save("card.json", {**card, "evaluation": {**values, "devset_sha": got.get("devset_sha")}})
    if run["kind"] in change_kind.TRAIN_KINDS and card.get("mlflow_run_id"):
        try:
            Mlflow().metrics(card["mlflow_run_id"], values)
        except Stop as e:
            say(f"지표를 학습 기록에 남기지 못함: {e}")


def build():
    run = load("run.json")
    if web_number():
        tell("train")
    final = f"{IMAGE}:{run['version']}"
    if image_exists(final):  # 지은 뒤에만 있는 이름. 다시 지으면 시험한 것과 다른 이미지가 될 수 있다
        raise Stop(f"{final} 이 이미 있음. judge/VERSION 을 올려야 함")
    if not image_exists(BASE_IMAGE):
        sh(["docker", "pull", BASE_IMAGE], show=True)
    run["base_image_id"] = image_field(BASE_IMAGE, ".Id")
    save("run.json", run)
    candidate = f"{IMAGE}:candidate-{os.environ['CI_PIPELINE_ID']}"
    with tempfile.TemporaryDirectory() as tmp:
        source, model_dir = (Path(tmp) / n for n in ("judge", "model"))
        for d in (source, model_dir):
            d.mkdir()
        try:
            committed_judge(source)
            data_dir = pack_of(run, tmp)
            if run["web_data"]:  # 이미지 안의 기록도 합친 판의 것으로
                (source / "DATA_VERSION").write_text(run["data_version"] + "\n", encoding="utf-8")
                committed = json.loads((JUDGE / "MANIFEST.json").read_text(encoding="utf-8"))
                pack = json.loads((data_dir / run["data_version"] / "MANIFEST.json").read_text(encoding="utf-8"))
                (source / "MANIFEST.json").write_text(json.dumps({**committed, "pack": pack}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            if run["kind"] in change_kind.TRAIN_KINDS:
                code = train(run, source, data_dir, model_dir)
                if code:
                    return code
                unseen(run, source, data_dir, model_dir, tmp)
                try:
                    send_table(source, data_dir / run["data_version"], run["web_data"], tmp)
                except (Stop, ApiError, OSError, ValueError, KeyError) as e:  # 보이기만 하는 것이라 판은 이어 간다
                    say(f"학습 데이터의 표를 올리지 못함: {e if isinstance(e, (Stop, ApiError)) else type(e).__name__}")
            else:
                reuse(run, model_dir)
            shutil.copyfile(model_dir / "card.json", out_dir() / "card.json")
            sh(["docker", "build", "--build-context", f"model={model_dir}", "--build-arg", f"VERSION={run['version']}",
                "--label", f"org.opencontainers.image.revision={run['commit']}", "-t", candidate, str(source)], show=True)
            code = evaluate(run, candidate, data_dir, model_dir, tmp)
            note_scores(run)
            if code:
                return code
            if sh(["bash", str(SERVICE / "scripts" / "secret_scan.sh"), "image", candidate], check=False, show=True).returncode:
                raise Stop("이미지에서 비밀값 꼴을 찾았거나 다 보지 못함. 최종 이름을 붙이지 않음")
            evidence = Path(tmp) / "evidence"
            evidence.mkdir()
            shutil.copyfile(out_dir() / "eval_report.json", evidence / "eval_report.json")
            (evidence / "Dockerfile").write_text("FROM scratch\nCOPY eval_report.json /\n", encoding="utf-8")
            sh(["docker", "build", "-t", f"{EVIDENCE}:{run['version']}", str(evidence)], show=True)
            sh(["docker", "tag", candidate, final])
        except (Stop, OSError, ValueError, KeyError, TypeError) as e:
            held(str(e) if isinstance(e, Stop) else f"빌드 오류: {type(e).__name__}")
            return HELD
        finally:
            drop_images(candidate)
    say(f"통과: {final}")
    return 0


# ---------- smoke ----------

# 이미지 안에서 돈다. 인자: 판, card.json 의 글
SMOKE = r"""
import json, os, sys, urllib.error, urllib.request
version, card = sys.argv[1], json.loads(sys.argv[2])
def ask(path, body=None, token=os.environ["FOGMAP_JUDGE_TOKEN"]):
    head = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})}
    req = urllib.request.Request("http://127.0.0.1:8000" + path, None if body is None else json.dumps(body).encode(), head)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, None
bad = []
status, health = ask("/health", token=None)
if status != 200 or (health["version"], health["model_version"], health["data_hash"]) != (version, card["model_version"], card["data_hash"]):
    bad.append("/health 의 판이 다름")
for e in card["examples"]:
    body = {"purpose": e["purpose"], "candidate": e["candidate"]}
    status, got = ask("/predict", body)
    if status != 200 or abs(got["confidence"] - e["confidence"]) > 1e-6:
        bad.append("고정 예제의 확신도가 card.json 과 다름")
if not card["examples"]:
    bad.append("고정 예제가 없음")
rank = {"purpose": card["examples"][0]["purpose"], "candidates": [e["candidate"] for e in card["examples"]]}
status, got = ask("/rank", rank)
if status != 200 or sorted(o["index"] for o in got["order"]) != list(range(len(rank["candidates"]))):
    bad.append("/rank 가 후보를 한 번씩 담지 않음")
for path, body in (("/rank", rank), ("/predict", {"purpose": "a", "candidate": {"name": "b"}})):
    if ask(path, body, token=None)[0] != 401 or ask(path, body, token="wrong")[0] != 401:
        bad.append(path + " 가 토큰 없이 열림")
print("\n".join(sorted(set(bad))) or "계약 통과")
sys.exit(1 if bad else 0)
"""


def smoke():
    if web_number():
        tell("smoke")
    run, card = load("run.json"), (out_dir() / "card.json").read_text(encoding="utf-8")
    final = f"{IMAGE}:{run['version']}"
    try:
        with judge_running(final, secrets.token_hex(16)) as box:
            ok = sh(["docker", "exec", box, "python", "-c", SMOKE, run["version"], card], check=False, show=True).returncode == 0
    except Stop as e:
        say(str(e))
        ok = False
    save("smoke.json", {"ok": ok, "image_digest": image_field(final, ".Id") if ok else None})
    if not ok:  # 배포에 쓰는 이름을 남기지 않는다
        drop_images(final, f"{EVIDENCE}:{run['version']}")
        raise Stop("최종 이미지가 계약을 지키지 않음. 이름을 지움")


# ---------- record ----------

def report_body():
    """앞 단계가 어디서 멈췄든 남은 파일로 보고를 만든다. 판정은 서버가 칸을 보고 다시 한다"""
    run, stage, gates, smoked = (load(n) for n in ("run.json", "stage.json", "eval_report.json", "smoke.json"))
    stage = stage or {"exit_code": HELD, "reasons": ["빌드 작업이 결과를 남기지 못하고 끝남"], "cells": {}}
    gate = (JUDGE / "gate.yaml").read_bytes()
    base, trains = run["base"], run["kind"] in change_kind.TRAIN_KINDS
    code, report = stage["exit_code"], gates or stage
    if gates:
        code = gates["exit_code"] or stage["exit_code"]
        # 시드와 라이브러리 판은 학습 단계만 안다. 빠지면 배포를 다 하고도 안개지도가 finish 를 409 로 거절해 되돌아간다
        learned = {k: stage[k] for k in ("model_version", "seed", "lib_versions") if stage.get(k) is not None}
        report = {**learned, **gates, "reasons": [*gates["reasons"], *(stage["reasons"] if stage["exit_code"] else [])]}
    reached = "evaluate" if gates else "train"
    if smoked and code == 0:
        reached, code = ("done", 0) if smoked["ok"] else ("smoke", 1)
    elif code == 0:  # 관문까지 통과했는데 smoke 가 돌지 못함
        code = HELD
        report = {**report, "reasons": [*report["reasons"], "smoke 가 끝까지 돌지 않음"]}
    return {
        "version_label": f"judge@{run['version']}", "change_kind": run["kind"], "base_version_id": base.get("version_id"),
        "base_image_id": run.get("base_image_id") or "unknown", "code_commit": run["commit"],
        "training_commit": stage.get("git_sha"), "data_hash": run["data_hash"],
        "devset_sha": re.search(rb"(?m)^devset_sha256: ([0-9a-f]{64})", gate)[1].decode(), "gate_spec_sha": sha(gate),
        "mlflow_run_id": stage.get("mlflow_run_id") if trains else base.get("mlflow_run_id"),
        "model_sha256": stage.get("model_sha256"), "model_from_version_id": None if trains else base.get("version_id"),
        "stage_reached": reached, "exit_code": code,
        "image_tag": f"{IMAGE}:{run['version']}" if reached == "done" else None, "report": report}


def record():
    if not load("run.json"):
        if web_number():
            with contextlib.suppress(ApiError):  # validate 가 까닭을 이미 알렸으면 받지 않는다
                tell("record", "failed", reason="점검 작업이 결과를 남기지 못하고 끝남")
        say("validate 가 끝나지 않아 판이 아님. 남길 것이 없음")
        return
    body = report_body()
    if body["change_kind"] in change_kind.TRAIN_KINDS and not body["mlflow_run_id"]:
        # 안개지도는 학습 run 번호가 없는 보고를 받지 않는다(422). 까닭은 산출물 stage.json 에 남아 있다
        why = "; ".join(body["report"]["reasons"])
        say("학습이 시작되기 전에 멈춰 판으로 남기지 않음: " + why)
        if web_number():
            tell("record", "failed", reason=why[:1000])
        return
    if web_number():  # 웹은 자기가 부른 그 파이프라인의 보고만 받는다
        body["pipeline_id"] = pipeline_id()
    got = Api().call("POST", "/ops/pipeline/report", body, retries=2)
    save("record.json", got)
    say(f"기록: {body['version_label']} 번호 {got['engine_version_id']} · {got['status']} (단계 {body['stage_reached']}, 끝 코드 {body['exit_code']})")


# ---------- 방 ----------

class Room:
    """방 my-namespace 의 fogmap-judge 만 다룬다"""

    NAME = "fogmap-judge"

    def __init__(self):
        self.env = {}

    def __enter__(self):
        value = os.environ.pop("KUBECONFIG_MY_NAMESPACE", "")
        if not value:
            raise Stop("KUBECONFIG_MY_NAMESPACE 가 없음(보호된 변수면 보호된 브랜치에서만 보임)")
        fd, self.path = tempfile.mkstemp()  # 이 사용자만 읽는 파일
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(base64.b64decode(value, validate=True))
        except ValueError:
            self.__exit__()
            raise Stop("KUBECONFIG_MY_NAMESPACE 를 base64 로 풀지 못함") from None
        self.env = {"KUBECONFIG": self.path}
        return self

    def __exit__(self, *_):
        Path(self.path).unlink(missing_ok=True)

    def kubectl(self, *args, **kw):
        return sh(["kubectl", "-n", "my-namespace", *args], env=self.env, **kw)

    def get(self, *args):
        text = self.kubectl("get", *args, "-o", "json", "--ignore-not-found").stdout
        return json.loads(text) if text.strip() else None

    def image(self):
        d = self.get("deploy", self.NAME)
        return d["spec"]["template"]["spec"]["containers"][0]["image"] if d else None

    def apply(self, run):
        values = {"VERSION": run["version"], "DATA_VERSION": run["data_version"], "JUDGE_SECRET": SECRET, "JUDGE_FAULT": run["fault"]}
        for name in ("service.yaml", "deployment.yaml"):
            text = (JUDGE / "k8s" / name).read_text(encoding="utf-8")
            text = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#")) + "\n"
            for key, value in values.items():
                text = text.replace(f"__{key}__", value)
            if "__" in text:
                raise Stop(f"judge/k8s/{name} 에 채우지 않은 자리가 있음")
            self.kubectl("apply", "-f", "-", data=text.encode(), show=False)

    def wait(self):
        self.kubectl("rollout", "status", f"deploy/{self.NAME}", "--timeout=120s", show=True)

    def go_back(self, image):
        """그 이미지였던 교체 기록으로 돌아간다. 바로 앞 기록이 아니라 이미지로 찾아야 실패한 판이 끼어 있어도 맞다"""
        if self.image() == image:
            return
        sets = self.get("rs", "-l", f"app={self.NAME}")["items"]
        numbers = [int(r["metadata"]["annotations"]["deployment.kubernetes.io/revision"]) for r in sets
                   if r["spec"]["template"]["spec"]["containers"][0]["image"] == image]
        if not numbers:
            raise Stop("직전 이미지의 교체 기록이 없음")
        self.kubectl("rollout", "undo", f"deploy/{self.NAME}", f"--to-revision={max(numbers)}")

    def remove(self):
        self.kubectl("delete", "deploy", self.NAME, "--ignore-not-found")

    def pods(self):
        """꺼지는 중인 것은 뺀다"""
        return [p for p in (self.get("pods", "-l", f"app={self.NAME}") or {}).get("items", [])
                if not p["metadata"].get("deletionTimestamp")]

    def health(self, image):
        """그 이미지의, 꺼지는 중이 아닌 파드에게 직접 묻는다"""
        pods = [p["metadata"]["name"] for p in self.pods() if p["spec"]["containers"][0]["image"] == image]
        if not pods:
            raise Stop("새 이미지의 파드가 없음")
        code = "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000/health', timeout=10).read().decode())"
        return json.loads(self.kubectl("exec", pods[-1], "--", "python", "-c", code).stdout)


def web_check(api, version, model_version, wait=time.sleep, first=60, times=20):
    """웹이 사용자 요청과 같은 길로 새 판에 닿는가. 처음 한 번은 기다려 주고, 그 뒤로는 한 번도 실패하면 안 된다"""
    def once():
        got = api.call("GET", "/judge/check")
        if got.get("version") != version or (model_version and got.get("model_version") != model_version):
            raise Stop(f"웹이 부른 판정 모델이 판 {version} 이 아님")
    for left in range(first, -1, -1):
        try:
            once()
            break
        except (ApiError, Stop):
            if not left:
                raise
            wait(1)
    for _ in range(times):
        once()
        wait(0.5)


def undo(room, previous):
    """Deployment 를 직전 값으로. 직전 판이 없던 때(첫 판)면 빈 상태로. 별칭은 앞 판이 답하는 것을 본 뒤에(verify_back) 옮긴다. 몇 번 불러도 같다"""
    if previous.get("image_tag"):
        room.go_back(previous["image_tag"])
        room.wait()
    else:
        room.remove()


def verify_back(api, room, previous, wait=time.sleep):
    """되돌린 것을 웹과 파드에서 본다. rolled-back 은 이것이 끝난 뒤에만 부른다. 실패하면 잠금이 남아 worker 가 잇는다"""
    image = previous.get("image_tag")
    if image:
        version = image.rpartition(":")[2]
        web_check(api, version, None)
        if room.health(image)["version"] != version:
            raise Stop("파드의 /health 판이 다름")
        return
    for _ in range(30):
        if not room.image() and not room.pods():
            return
        wait(1)
    raise Stop("판정 모델 파드가 아직 남아 있음")


# ---------- release ----------

def my_turn(api, path):
    """올리지 않을 까닭. 올려도 되면 None. 기다리는 시간은 웹의 운영 설정 하나로 정하고, 이 작업은 GitLab 의 시계를 믿지 않고 여기서 다시 묻는다.
    그 사이의 멈춤·보류·승인 대기를 GitLab 은 모르기 때문이다."""
    cells = (load("eval_report.json") or {}).get("cells") or {}
    if not cells or set(cells.values()) - {"pass", "not_applicable"}:
        return "관문 보고서에 통과하지 못했거나 재지 못한 칸이 있음"
    told = False
    while True:
        now = api.call("GET", f"{path}/turn", retries=5)
        if now["state"] == "go":
            return None
        if now["state"] != "wait":
            return now["why"]
        if not told:
            say(f"아직 때가 아님. {now['promote_at']} 까지 기다림(화면에서 [승격 진행]을 누르면 바로)")
            told = True
        time.sleep(TURN_SECONDS)


def stay(why):
    """올리지 않고 끝낸다"""
    say(f"올리지 않음: {why}")
    if web_number():
        tell("deploy", "failed", reason=why[:1000])


def take_package(number):
    """[배포]가 부른 파이프라인에는 학습의 산출물이 없다. 웹에 남은 기록으로 채운다"""
    got = Api().call("POST", f"/ops/pipeline/training-runs/{number}/package", {"pipeline_id": pipeline_id(), "ticket": ticket()}, retries=3)
    if got["manifest_sha"] != manifest_sha():
        raise Stop("학습한 뒤에 배포 설정(judge/k8s)이 바뀜. 다시 학습해야 함")
    for name in ("run", "card", "eval_report", "smoke", "record"):
        save(f"{name}.json", got[name])


def release():
    if number := called("JUDGE_DEPLOY", r"\d+\.\d+\.\d+"):
        take_package(number)
    run, card, vid = load("run.json"), load("card.json"), load("record.json")["engine_version_id"]
    image, api, log = f"{IMAGE}:{run['version']}", Api(), Mlflow()
    path = f"/ops/pipeline/versions/{vid}"
    if why := my_turn(api, path):
        return stay(why)
    with Room() as room:
        try:
            got = api.call("POST", f"{path}/begin", {"mode": "release"})
        except ApiError as e:
            if e.status == 409 and (why := my_turn(api, path)):  # 물은 바로 뒤에 멈춤
                return stay(why)
            raise
        lock, previous, step = {"lock_holder": got["lock_holder"]}, got["previous"], "promote"
        say(f"잠금을 쥠. 직전 이미지 {previous.get('image_tag') or '없음'}")
        try:
            # 다시 학습하지 않은 판은 모델이 같아 별칭이 움직이지 않는다
            alias = log.model_version(card["mlflow_run_id"]) if run["kind"] in change_kind.TRAIN_KINDS else previous["alias_version"]
            log.set_alias(alias)
            api.call("POST", f"{path}/promoted", {**lock, "mlflow_alias_version": alias})
            step = "deploy"
            room.apply(run)
            step = "verify"
            room.wait()
            web_check(api, run["version"], card["model_version"])
            seen = room.health(image)
            if (seen["version"], seen["model_version"]) != (run["version"], card["model_version"]):
                raise Stop("파드의 /health 판이 다름")
            api.call("POST", f"{path}/finish", {**lock, "image_tag": image, "image_digest": load("smoke.json")["image_digest"],
                                                "mlflow_alias_version": alias, "previous_image_tag": previous.get("image_tag")})
        except BaseException as e:  # 작업이 멈춰질 때(SystemExit)도 되돌린다
            why = str(e) if isinstance(e, (Stop, ApiError)) else type(e).__name__
            say(f"실패({step}): {why}. 직전 판으로 되돌림")
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            # 되돌리지 못했거나 확인하지 못했으면 rolled-back 을 부르지 않는다. 잠금이 만료되면 worker 가 이어서 한다
            undo(room, previous)
            verify_back(api, room, previous)
            log.set_alias(previous.get("alias_version"))
            api.call("POST", f"{path}/rolled-back", {**lock, "failed_step": step, "reason": why}, retries=2)
            raise Stop(f"배포하지 못하고 직전 판으로 되돌림({step}: {why})") from None
    say(f"배포 끝: {image}, 별칭 {ALIAS} → {alias}")
    if web_number():
        with contextlib.suppress(ApiError):  # 배포는 이미 끝났고 웹도 finish 로 안다
            tell("deploy", "done")


# ---------- rollback ----------

def barred(api):
    """도는 되돌리기가 가는 판이, 그 사이 온 삭제 요청으로 돌아가면 안 되는 판이 되었으면 까닭"""
    return api.call("GET", "/ops/pipeline/current", retries=2).get("rollback_barred")


def settle_back(api, log, path, lock, previous, failed_step):
    """이름표와 현행 판을 옮겨 끝낸다. 옮기기 직전에 다시 보고, 돌아가면 안 되면 옮기지 않고 까닭을 돌려준다.
    본 뒤 옮기는 사이에 온 것은 웹이 rolled-back 을 거절해 안다"""
    if why := barred(api):
        return why
    log.set_alias(previous.get("alias_version"))
    try:
        api.call("POST", f"{path}/rolled-back", {**lock, "reason": "CI rollback 작업", "failed_step": failed_step}, retries=2)
    except ApiError as e:
        if e.status == 409 and (why := barred(api)):
            return why
        raise
    return None


def go_home(api, log, room, path, lock, home, why):
    """본래 판으로 돌아와, 답하는 것을 본 뒤 실패로 끝낸다. 하지 못하면 잠금이 남아 worker 가 잇는다"""
    say(f"되돌리기를 그만두고 본래 판으로 돌아옴: {why}")
    undo(room, home)
    verify_back(api, room, home)
    if home.get("alias_version") is not None:
        log.set_alias(home["alias_version"])
    api.call("POST", f"{path}/rolled-back", {**lock, "reason": why, "failed_step": "barred"}, retries=2)
    raise Stop(f"되돌리지 않음: {why} 본래 판으로 둠")


def rollback():
    api, log = Api(), Mlflow()
    now = api.call("GET", "/ops/pipeline/current", retries=2)
    expired = now.get("expired_lock_version_id")
    vid = expired or now.get("version_id")
    if not vid:
        raise Stop("되돌릴 판이 없음")
    path = f"/ops/pipeline/versions/{vid}"
    with Room() as room:
        got = api.call("POST", f"{path}/begin", {"mode": "rollback"})
        lock, previous = {"lock_holder": got["lock_holder"]}, got["previous"]
        if got.get("going_home"):  # 앞선 시도가 본래 판으로 돌아오다 멈춤. 이미 실패한 판으로 다시 가지 않는다
            why = "앞서 멈춘 되돌리기를 정리함."
        else:
            undo(room, previous)
            verify_back(api, room, previous)
            why = settle_back(api, log, path, lock, previous, "lock_expired" if expired else "operator")
        if why:
            if now.get("version_id") != vid or not now.get("image_tag"):
                raise Stop(f"본래 판의 이미지를 몰라 돌아오지 못함: {why}")
            go_home(api, log, room, path, lock, now, why)
        if previous.get("image_tag"):
            say(f"되돌리기 끝: 판 {previous['image_tag'].rpartition(':')[2]}")
        else:
            state = api.call("GET", "/health", retries=2).get("judge", {}).get("status")
            if state != "none":
                raise Stop(f"빈 상태로 돌아갔는데 웹은 판정 모델을 {state} 로 봄")
            say("되돌리기 끝: 판정 모델 없음")


STEPS = {"validate": validate, "build": build, "smoke": smoke, "record": record, "release": release, "rollback": rollback, "table": table}


def tell_stop(step, why):
    """웹이 부른 파이프라인이 멈췄으면 까닭을 알린다. build 와 smoke 는 뒤의 record 가 알린다"""
    stage = {"validate": "check", "record": "record", "release": "deploy"}.get(step)
    if stage:
        with contextlib.suppress(Stop, ApiError):
            if web_number():
                tell(stage, "failed", reason=why[:1000])


def main(argv):
    if len(argv) != 1 or argv[0] not in STEPS:
        print("사용: python3 scripts/judge_ci.py " + "|".join(STEPS), file=sys.stderr)
        return 2
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        return STEPS[argv[0]]() or 0
    except (Stop, ApiError) as e:
        print(f"멈춤: {e}", file=sys.stderr)
        tell_stop(argv[0], str(e))
        return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main(sys.argv[1:]))
