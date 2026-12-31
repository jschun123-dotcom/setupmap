"""체험 띄우기·지우기·만료 청소 (I-27, research R-12)와 띄워 보기 검사 (I-14).

체험 한 번에 Job 하나다. 그 안에서 고른 꾸러미를 깔고, 네트워크를 모두 막은 뒤, 하나씩 불러와 보고 첫 작업 예제가 있으면 돌린다. 그 글이 결과다.
파이썬 부품은 범용 이미지에서 시작해 분야·프로젝트 층만 더한다(결정 066). 그 이미지가 서버에 없으면 빈 파이썬에서 고른 것을 모두 깐다. 체험 파드에는 서비스 계정 토큰이 없다.
어디까지 했는지는 DB(job_name·expires_at)와 방에 있는 것으로만 안다. 그래서 파드가 바뀌어도 다음 worker 가 이어 지운다.
"""
import json
import logging
import re
import time

from .. import layers, settings
from ..db import now, read, tx
from ..integrations import k8s
from ..layers import fit
from ..modules.m10_setups import bundle, example, scans
from ..modules.m12_trials import access, edit
from ..modules.m12_trials import service as trials
from . import trial_net

IDLE_SECONDS = 5  # 할 일이 없을 때 쉬는 시간
KEEP_SECONDS = 600  # worker 가 못 지워도 쿠버네티스가 지우는 때(끝난 뒤)
MISSING_SECONDS = 60  # 띄웠다고 적힌 Job 이 이만큼 안 보이면 뜨지 않은 것으로 본다. 다른 worker 가 막 만드는 중일 수 있다
LOG_BYTES = 20_000
CONTROL = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|[^\n\t -~\u00a0-\uffff]")
log = logging.getLogger(__name__)
_missing: dict[int, float] = {}

# 까는 글과 돌리는 글을 나눈다. 까는 동안에만 바깥이 열린다(worker/trial_net.py)
# layers/install.py 와 layers/fit.py 뒤에 이어 붙여 돌린다. pip·install 은 앞의 것, put 은 뒤의 것에서 온다
SETUP = """
print(os.environ.pop("FOGMAP_FROM", ""), flush=True)
for layer in json.loads(os.environ.pop("FOGMAP_LAYERS")):
    if put(layer, pip, install) if layer["layer"] == "project" else install(layer, user=True):
        sys.exit("설치 실패")
"""
CHECK = """
import ast, importlib.util, json, os, re, subprocess, sys
from importlib import metadata
code_text = os.environ.pop("FOGMAP_EXAMPLE", "")
plain = lambda name: re.sub(r"[-_.]+", "-", name).lower()
try:
    with open("NOTE", encoding="utf-8") as f:
        fit = json.load(f)
except FileNotFoundError:
    fit = {"skipped": {}, "instead": {}}
skipped = {plain(n): why for n, why in fit["skipped"].items()}
have = {}
for d in metadata.distributions():
    have.setdefault(plain(d.metadata["Name"]), d)
bad = 0
for spec in sys.argv[1:]:
    name, _, version = spec.partition("==")
    if plain(name) in skipped:
        print(f"{name} {version}: SKIPPED({skipped[plain(name)]})", flush=True)
        continue
    d = have.get(plain(fit["instead"].get(plain(name), ""))) or have[plain(name)]
    tops = (d.read_text("top_level.txt") or "").split() or sorted(
        {f.parts[0].removesuffix(".py") for f in d.files or [] if f.suffix == ".py" and ".." not in f.parts})
    tops = [t for t in tops if t.isidentifier() and not t.startswith("_")]
    # 하나씩 따로 불러온다. 한데 불러오면 메모리가 쌓인 채로 예제까지 돌아 모자란다
    got = subprocess.run([sys.executable, "-c", "import importlib, sys; importlib.import_module(sys.argv[1])", tops[0]], capture_output=True,
                         text=True, encoding="utf-8", errors="replace") if tops else None
    if got is None or got.returncode == 0:
        print(f"{name} {d.version}: " + ("설치하고 불러옴" if tops else "설치함(불러올 모듈 없음)"), flush=True)
    else:
        bad += 1
        why = "메모리가 모자라 멈춤" if got.returncode == -9 else (got.stderr.strip().splitlines() or ["까닭을 남기지 않음"])[-1][:300]
        print(f"{name} {d.version}: 설치했지만 불러오지 못함({why})", flush=True)
for name, other in fit["instead"].items():
    print(f"{name}: 바꿔 돌림({other}). 내려받는 셋업도 똑같이 바꿔 깖", flush=True)
if bad:
    sys.exit(1)
if code_text and skipped:
    used = {a.name for n in ast.walk(ast.parse(code_text)) if isinstance(n, ast.Import) for a in n.names}
    used |= {n.module for n in ast.walk(ast.parse(code_text)) if isinstance(n, ast.ImportFrom) and n.module and not n.level}
    lost = sorted({u.partition(".")[0] for u in used if importlib.util.find_spec(u.partition(".")[0]) is None})
    if lost:
        print("첫 작업 예제는 체험에서 뺀 부품(" + ", ".join(lost) + ")을 써서 돌리지 않고 설치만 확인함", flush=True)
        code_text = ""
ran = None
if code_text:
    with open("/work/example.py", "w", encoding="utf-8") as f:
        f.write(code_text)
    print("BEGIN", flush=True)
    try:
        ran = subprocess.run([sys.executable, "/work/example.py"], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=SECONDS)
        print(ran.stdout[-6000:].strip())
        if ran.returncode:
            print(ran.stderr[-2000:].strip())
        print("\\nEND " + str(ran.returncode), flush=True)
    except subprocess.TimeoutExpired:
        print("\\nEND late", flush=True)
"""
# 예제가 view 폴더에 남긴 것을 체험이 끝날 때까지 보여 준다. 파일을 읽어 주기만 한다. CHECK 뒤에 이어 붙인다
SERVE = """
import html, http.server, pathlib
from urllib.parse import quote
view = pathlib.Path("/work/view")
files = sorted(p.relative_to(view).as_posix() for p in view.rglob("*") if p.is_file())[:50] if view.is_dir() else []
if files and ran and ran.returncode == 0:
    if "index.html" not in files:
        def show(f):
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")):
                return '<p>' + html.escape(f) + '</p><img style="max-width:100%" src="' + quote(f) + '">'
            return '<p><a href="' + quote(f) + '">' + html.escape(f) + '</a></p>'
        (view / "index.html").write_text('<!doctype html><meta charset="utf-8">' + "".join(map(show, files)), encoding="utf-8")
    class Files(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
        def end_headers(self):
            self.send_header("MARK", os.environ["FOGMAP_RUN"])
            super().end_headers()
    server = http.server.ThreadingHTTPServer(("", PORT), lambda *a: Files(*a, directory=str(view)))
    print("READY", flush=True)
    server.serve_forever()
"""
NODE_SETUP = """
const { spawnSync } = require('child_process'); const fs = require('fs')
const got = spawnSync('npm', ['install', '--silent', '--no-audit', '--no-fund', '--prefix', '/work/node', '--', ...process.argv.slice(1)], { stdio: 'inherit' })
if (got.status !== 0) { console.log('설치 실패'); process.exit(1) }
fs.writeFileSync('/work/node/load.mjs', 'export default (name) => import(name)')
"""
NODE = """
const { spawnSync } = require('child_process'); const fs = require('fs')
const specs = process.argv.slice(1)
const code = process.env.FOGMAP_EXAMPLE || ''; delete process.env.FOGMAP_EXAMPLE
;(async () => {
  const load = (await import('/work/node/load.mjs')).default
  let bad = 0
  for (const spec of specs) {
    const name = spec.slice(0, spec.lastIndexOf('@'))
    const version = JSON.parse(fs.readFileSync('/work/node/node_modules/' + name + '/package.json')).version
    try { await load(name); console.log(`${name} ${version}: 설치하고 불러옴`) }
    catch (e) { bad++; console.log(`${name} ${version}: 설치했지만 불러오지 못함(${String(e.message).slice(0, 300)})`) }
  }
  if (bad) process.exit(1)
  if (code) {
    fs.writeFileSync('/work/node/example.mjs', code)
    console.log('BEGIN')
    const ran = spawnSync(process.execPath, ['/work/node/example.mjs'], { encoding: 'utf8', timeout: SECONDS * 1000 })
    console.log((ran.stdout || '').slice(-6000).trim())
    if (ran.status) console.log((ran.stderr || '').slice(-2000).trim())
    console.log('\\nEND ' + (ran.error || ran.status === null ? 'late' : ran.status))
  }
})()
"""
EXAMPLE_SECONDS = 120  # 예제 하나에 주는 시간
BEGIN, END, READY = "== 예제 시작 ==", "== 예제 끝 ==", "== 화면 준비 =="
SERVE = SERVE.replace("READY", READY).replace("MARK", access.MARK).replace("PORT", str(access.PORT))
SPARE_SECONDS = 60  # 화면을 보이는 체험은 만료까지 돈다. worker 가 글을 받고 지울 틈을 둔 뒤에 쿠버네티스가 끝낸다
SKIPPED = "체험에서는 빼고 돌렸음, 셋업에는 들어 있음"
CHECK = CHECK.replace("NOTE", fit.NOTE).replace("SKIPPED", SKIPPED)
LEFT_OUT = re.compile(rf"^(\S+) \S+: {SKIPPED}\(", re.M)
CHECK, NODE = (code.replace("BEGIN", BEGIN).replace("END ", f"{END} ").replace("SECONDS", str(EXAMPLE_SECONDS)) for code in (CHECK, NODE))
NO_BASE_SECONDS = 600  # 범용 이미지가 없다고 안 뒤 다시 찾아보기까지
_moving: set[str] = set()  # 빈 파이썬으로 옮기려고 지우는 중인 Job. 파드가 다 내려가야 다시 띄운다
_shown: dict[str, str] = {}  # 화면이 뜬 Job → 파드 주소
_no_base: dict[str, float] = {}  # 이미지 이름 → 없다고 안 때
INSTALL = {"pypi": ["python", "-c", layers.installer() + layers.fitter() + SETUP], "npm": ["node", "-e", NODE_SETUP, "--"]}
RUN = {"pypi": ["python", "-c", CHECK], "npm": ["node", "-e", NODE, "--"]}
FENCE, CLOSE = "fence", "close"  # 네트워크가 막혔는지 재는 컨테이너 둘


def run_once() -> bool:
    """한 일이 있으면 참. 참이면 쉬지 않고 바로 다시 부른다."""
    with read() as db:
        waiting = trials.active(db)
    did = False
    for t in waiting:
        try:
            did |= _launch(t["trial_id"]) if t["job_name"] is None else _look(t)
        except (k8s.Unavailable, k8s.Unsure) as e:  # 다음 차례에 다시 본다. 방이 돌아오면 지운다
            log.warning("체험 %d: %s", t["trial_id"], e)
    return scans.run_next() or did


def _launch(trial_id: int) -> bool:
    with read() as db:
        setup_id = trials.view(db, trial_id)["setup_id"]
    if _runs_example():
        example.ensure(setup_id)  # 언어 모델이 느려 자리를 잡기 전에 쓴다. 못 쓰면 설치 확인만 한다
    with tx() as db:
        asked = trials.claim(db, trial_id)
    if asked is None:
        return False
    name, made = asked["name"], False
    try:
        for rule in (trial_net.wall, trial_net.opening):  # 파드보다 먼저. 넣고 확인하지 못하면 띄우지 않는다
            sent = rule(name, _labels(name, asked["owner_label"]))
            k8s.create_policy(sent)
            made = True
            k8s.confirm_policy(sent)
        k8s.create_job(manifest(name, asked))
    except k8s.Unavailable as e:
        log.warning("체험 %d 을 띄우지 못함: %s", trial_id, e)
        if not made or _swept(name):  # 남은 규칙이 있으면 요청을 열어 두어 다음 차례에 지운다
            with tx() as db:
                trials.block(db, trial_id)
    return True


def _swept(name: str) -> bool:
    try:
        return k8s.delete_job(name) == 0
    except (k8s.Unavailable, k8s.Unsure):
        return False


def _labels(name: str, owner: str) -> dict:
    return {k8s.LABEL: name, "fogmap.owner": owner}


def _go(t: dict, first: example.Example | None) -> None:
    """다 깔았음. 여는 규칙을 지우고 확인한 뒤 돌리는 단계를 연다. 예제 코드는 이때 처음 방에 든다."""
    name = t["job_name"]
    labels = _labels(name, t["owner_label"])
    codes = {r: first.code if first and first.registry == r and _runs_example() else "" for r in RUN}
    k8s.close_and_go(trial_net.open_name(name), trial_net.wall(name, labels), trial_net.gate(name, labels, codes))


def _runs_example() -> bool:
    return settings.load().trial_example == "on"


def _look(t: dict) -> bool:
    """떠 있는 체험 하나를 본다. 끝났거나 만료됐으면 글을 받고 지운 뒤 남은 수를 적는다."""
    trial_id, name = t["trial_id"], t["job_name"]
    over = t["expires_at"] <= now()
    if t["result_ref"] is None:  # 아직 지우기 시작하지 않음
        state = k8s.job_state(name)
        if state in ("running", "missing") and not over and _parts_changed(t):
            if k8s.delete_job(name) == 0:
                with tx() as db:
                    edit.relaunch(db, trial_id, name)
                _missing.pop(trial_id, None)
                return True
            return False
        if not over and (name in _moving or state == "running" and k8s.image_missing(name)):
            return _without_base(trial_id, name)
        if state == "running" and not over:
            _missing.pop(trial_id, None)
            if k8s.at_gate(name, CLOSE):
                with read() as db:
                    first = example.get(db, t["setup_id"], edit.mark_of(name))
                _go(t, first)
            elif access.is_on():
                _show(trial_id, name)
            return False
        if state == "missing" and not over:
            if time.monotonic() - _missing.setdefault(trial_id, time.monotonic()) < MISSING_SECONDS:
                return False
        with read() as db:
            first = example.get(db, t["setup_id"], edit.mark_of(name))
        result = _result(name, state, over, first)
    else:
        result = ""  # 앞서 적은 결과를 그대로 둔다
    access.withdraw(trial_id)
    _shown.pop(name, None)
    left = k8s.delete_job(name)
    with tx() as db:
        done = trials.finish(db, trial_id, left, result)
    if done:
        _missing.pop(trial_id, None)
    return done


def _show(trial_id: int, name: str) -> None:
    """예제가 끝나고 화면이 떴으면 웹이 찾아갈 주소를 적는다. 떠 있는 동안 되풀이해 적어 살아 있음을 알린다."""
    if name not in _shown and READY in k8s.logs(name, "run-pypi", 2 * LOG_BYTES) and (ip := k8s.pod_ip(name)):
        _shown[name] = ip
    if name in _shown:
        try:
            access.publish(trial_id, name, _shown[name])
        except (OSError, ValueError) as e:  # 화면만 못 여는 것이라 체험은 그대로 둔다
            log.warning("체험 %d 의 화면 주소를 적지 못함: %s", trial_id, type(e).__name__)


def _without_base(trial_id: int, name: str) -> bool:
    """범용 이미지가 없음. 지우고 빈 파이썬에서 다시 띄운다. 만료 시각은 그대로다."""
    _no_base[layers.image()] = time.monotonic()
    if name not in _moving:
        log.warning("범용 이미지 %s 가 서버에 없어 빈 파이썬에서 다시 띄움(체험 %d)", layers.image(), trial_id)
        _moving.add(name)
    if k8s.delete_job(name) != 0:
        return False
    _moving.discard(name)
    with tx() as db:
        edit.relaunch(db, trial_id, name)
    return True


def _has_base() -> bool:
    known = _no_base.get(layers.image())
    return known is None or time.monotonic() - known > NO_BASE_SECONDS


def _parts_changed(t: dict) -> bool:
    with read() as db:
        return edit.changed(db, t)


def _result(name: str, state: str, over: bool, first: example.Example | None) -> str:
    if state == "missing":
        return "뜨지 않았거나 이미 지워짐"
    head = {"done": "통과 - 부품을 모두 깔고 불러옴", "failed": "실패 - 깔거나 불러오지 못한 부품이 있음"}.get(state)
    if over and state != "done":
        head = "끝내기 또는 만료로 멈춤"
    said: list[str] = []
    ran = sorted(RUN, key=lambda r: bool(first) and first.registry == r)  # 예제가 돈 쪽을 끝에 둔다
    for box in (FENCE, *INSTALL, CLOSE, *(f"run-{r}" for r in ran)):
        try:
            said.append(k8s.logs(name, box, LOG_BYTES))
        except (k8s.Unavailable, k8s.Unsure) as e:
            log.warning("%s 의 글을 받지 못함: %s", name, e)
    text = CONTROL.sub("", "\n".join(filter(None, said))).strip()
    if state == "failed" and trial_net.NOT_CLOSED in text:
        return "네트워크가 막힌 것을 확인하지 못해 멈춤. 도커 컴포즈 내려받기를 써 주세요."
    if left_out := LEFT_OUT.findall(text.partition(BEGIN)[0]):
        told = f"{', '.join(left_out)}: {SKIPPED}"
        if state == "done":
            head = "통과 - 뺀 것 말고는 모두 깔고 불러옴" if re.search(r": 설치(하고|함)", text) else "돌려 본 것이 없음 - 고른 부품이 모두 체험에는 너무 큼"
        head = f"{head or '멈춤'}\n{told}"
    if first and BEGIN in text:
        return "\n".join(_told(first, text, head, told if left_out else None))
    if (first is None or not _runs_example()) and state == "done":
        text += "\n첫 작업 예제를 만들지 못해 설치만 확인함" if _runs_example() else "\n설치만 확인함. 첫 작업 예제는 내려받은 묶음에서 돌려 볼 수 있음"
    return "\n".join([head or "멈춤", text]).strip()


def _told(first: example.Example, text: str, head: str | None, left_out: str | None) -> list[str]:
    """예제까지 돈 글: 어떻게 됐나, 무엇을 했나, 낸 결과, 설치 확인."""
    installed, _, rest = text.partition(BEGIN)
    said, ended, code = rest.replace(READY, "").rpartition(END)
    said, code = (said if ended else rest).strip(), code.split()[0] if ended and code.split() else ""
    wrong = example.verdict(first, said) if code == "0" else []
    if code == "0":
        head = "통과 - 첫 작업 예제가 돌았고 기대한 결과가 나옴" if not wrong else \
            f"설치는 됨. 첫 작업 예제는 돌았지만 결과가 기대와 다름({', '.join(wrong)})"
    elif code:
        head = "설치는 됨. 첫 작업 예제가 " + ("시간 안에 끝나지 않음" if code == "late" else "도중에 멈춤")
    if left_out and code:
        head = f"{head}\n{left_out}"
    return [head or "멈춤", "", trials.EXAMPLE + first.title, first.explain, "", "예제가 찍은 글", said or "없음", "", "설치 확인",
            installed.strip()]


def _python_env(asked: dict) -> dict[str, str]:
    """더 깔 층과, 어디서 시작했는지 결과에 적을 글."""
    plan = asked["layers"]
    if _has_base():
        above = [layer for layer in plan if layer["layer"] != "general"]
        said = f"범용 이미지 {layers.general()['version']} 에서 시작함. 더한 층: {', '.join(x['title'] for x in above) or '없음'}"
    else:  # 고른 것만 모두 프로젝트 층처럼 깐다
        above = [{**layers.PROJECT, "locked": asked["python"]}]
        said = "범용 이미지가 서버에 없어 빈 파이썬에서 시작함"
    # 까는 데 쓰는 칸만 넘긴다
    return {"PYTHONUSERBASE": "/work/python", "FOGMAP_FROM": said,
            "FOGMAP_LAYERS": json.dumps([{k: x[k] for k in ("layer", "title", "locked")} for x in above], ensure_ascii=False)}


def manifest(name: str, asked: dict) -> dict:
    """컨테이너를 차례로 돌린다(마지막 말고는 initContainer). 자원 한도가 체험 한 번의 한도가 되고, 깐 뒤에야 막고 돌린다."""
    size = {"cpu": asked["cpu"], "memory": asked["memory"]}
    base = {"HOME": "/work", "PYTHONIOENCODING": "utf-8"}
    python = layers.image() if _has_base() else layers.BLANK
    images = {r: python if r == "pypi" else bundle.INSTALL[r][1] for r in asked["packages"]}

    def box(own: str, image: str, command: list[str], env: list[dict], work: bool = True) -> dict:
        return {
            "name": own, "image": image, "command": command,
            # 범용 이미지는 이 서버에만 있다. 받아 오게 두면 창고의 같은 이름인 남의 이미지가 올 수 있다
            **({"imagePullPolicy": "Never"} if image == layers.image() else {}),
            "env": env, "resources": {"requests": size, "limits": size},
            "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                "capabilities": {"drop": ["ALL"]}},
            **({"workingDir": "/work", "volumeMounts": [{"name": "work", "mountPath": "/work"}, {"name": "tmp", "mountPath": "/tmp"}]}
               if work else {})}

    def probe(own: str, *targets: str, env: list[dict]) -> dict:
        return box(own, python, ["python", "-I", "-c", trial_net.PROBE, *targets], env, work=False)

    install, run = [], []
    view = access.is_on()
    # 화면을 보이는 것은 끝나지 않으므로 맨 끝에 둔다
    for registry, names in sorted(asked["packages"].items(), key=lambda x: view and x[0] == "pypi"):
        specs = [f"{n}{bundle.INSTALL[registry][2]}{v}" for n, v in names]
        plan = _python_env(asked) if registry == "pypi" else {}
        kept = {k: v for k, v in plan.items() if k == "PYTHONUSERBASE"}
        install.append(box(registry, images[registry], [*INSTALL[registry], *specs], _env({**base, **plan})))
        command = [*RUN[registry][:-1], CHECK + SERVE] if view and registry == "pypi" else RUN[registry]
        run.append(box(f"run-{registry}", images[registry], [*command, *specs],
                       [*_env({**base, **kept, **({"FOGMAP_RUN": name} if view else {})}), trial_net.from_gate(name, "FOGMAP_EXAMPLE", registry)]))
    boxes = [probe(FENCE, env=[]), *install,
             probe(CLOSE, *trial_net.OUTSIDE, env=[trial_net.from_gate(name, "FOGMAP_GO", trial_net.GO)]), *run]
    labels = _labels(name, asked["owner_label"])
    return {
        "apiVersion": "batch/v1", "kind": "Job", "metadata": {"name": name, "labels": labels},
        "spec": {
            "backoffLimit": 0, "activeDeadlineSeconds": asked["seconds"] + (SPARE_SECONDS if view else 0), "ttlSecondsAfterFinished": KEEP_SECONDS,
            "template": {"metadata": {"labels": labels}, "spec": {
                "restartPolicy": "Never", "automountServiceAccountToken": False, "enableServiceLinks": False,
                "terminationGracePeriodSeconds": 5,
                "securityContext": {"runAsNonRoot": True, "runAsUser": 1000, "runAsGroup": 1000, "fsGroup": 1000,
                                    "seccompProfile": {"type": "RuntimeDefault"}},
                "initContainers": boxes[:-1], "containers": boxes[-1:],
                "volumes": [{"name": "work", "emptyDir": {}}, {"name": "tmp", "emptyDir": {}}]}}}}


def _env(values: dict[str, str]) -> list[dict]:
    return [{"name": k, "value": v} for k, v in values.items()]
