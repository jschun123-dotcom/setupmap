"""방 안 명령 셋: 체험 띄우기·지우기·판정 모델 되돌리기 (결정 056, research R-12·R-14).

토큰이 worker 컨테이너에만 있어 worker/ 에서만 불러온다(tests/unit/test_k8s_boundary.py).

이미지에 kubectl 이 없어 쿠버네티스 API 를 바로 부른다. 표시 fogmap.run=<이름> 이 붙은 것만 만들고 세고 지운다.
"""
import re
import ssl
from pathlib import Path
from typing import Literal

import httpx

from .. import settings

LABEL = "fogmap.run"
ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")
SERVER = "https://kubernetes.default.svc"
TIMEOUT = httpx.Timeout(15, connect=5)
JUDGE = "fogmap-judge"
REVISION = "deployment.kubernetes.io/revision"
KINDS = {"jobs": "/apis/batch/v1", "configmaps": "/api/v1", "pods": "/api/v1",
         "networkpolicies": "/apis/networking.k8s.io/v1"}  # 남았는지 세는 것

ABSENT = ("ErrImageNeverPull", "ErrImagePull", "ImagePullBackOff")
STUCK = {**dict.fromkeys(ABSENT, "돌아갈 판의 이미지가 서버에 없어 새 Pod가 뜨지 못함"), "InvalidImageName": "이미지 이름이 잘못되어 새 Pod가 뜨지 못함",
         "CreateContainerConfigError": "설정이나 비밀값이 없어 새 Pod가 뜨지 못함"}

transport: httpx.BaseTransport | None = None  # 시험이 가짜 방으로 바꾸는 자리


class Unavailable(Exception):
    """분명히 하지 못함: 토큰이 없거나, 방에 닿지 않거나, 방이 거절함. 만들어진 것이 없다."""


class Unsure(Exception):
    """보냈는데 답을 못 받음. 되었을 수도 있어 다시 봐야 안다."""


def _call(method: str, path: str, **kw) -> httpx.Response:
    room = settings.load().k8s_namespace
    if not room:
        raise Unavailable("방 이름이 없음")
    group, _, rest = path.partition("|")
    try:
        token = "test" if transport else (ACCOUNT / "token").read_text().strip()  # 한 시간마다 바뀌어 매번 읽는다
        verify = True if transport else ssl.create_default_context(cafile=str(ACCOUNT / "ca.crt"))
    except OSError:
        raise Unavailable("서비스 계정 토큰이 없음") from None
    try:
        with httpx.Client(base_url=SERVER, timeout=TIMEOUT, transport=transport, verify=verify,
                          headers={"Authorization": f"Bearer {token}"}) as http:
            r = http.request(method, f"{group}/namespaces/{room}/{rest}", **kw)
    except httpx.ConnectError:
        raise Unavailable("방에 닿지 않음") from None
    except httpx.HTTPError as e:
        raise Unsure(type(e).__name__) from None
    if r.status_code >= 500 or r.status_code == 429:
        raise Unsure(f"응답 {r.status_code}")
    if r.status_code >= 400 and r.status_code not in (404, 409):
        raise Unavailable(f"방이 거절함({r.status_code})")
    return r


def create_policy(manifest: dict) -> None:
    if _call("POST", f"{KINDS['networkpolicies']}|networkpolicies", json=manifest).status_code == 404:
        raise Unavailable("방이 없음")


def confirm_policy(manifest: dict) -> None:
    """방에 든 규칙이 보낸 것과 같은지 읽어서 확인한다."""
    if not _has_policy(manifest):
        raise Unavailable("네트워크 규칙이 보낸 대로 들지 않음")


def _has_policy(manifest: dict) -> bool:
    r = _call("GET", f"{KINDS['networkpolicies']}|networkpolicies/{manifest['metadata']['name']}")
    return r.status_code == 200 and r.json().get("spec") == manifest["spec"]


def close_and_go(opening: str, wall: dict, gate: dict) -> None:
    """여는 규칙을 지우고, 없어진 것과 막는 규칙이 그대로인 것을 확인한 뒤에만 돌리는 단계를 연다. 몇 번 불러도 같다."""
    path = f"{KINDS['networkpolicies']}|networkpolicies/{opening}"
    _call("DELETE", path)
    if _call("GET", path).status_code != 404:
        raise Unsure("여는 네트워크 규칙이 아직 있음")
    if not _has_policy(wall):
        raise Unavailable("막는 네트워크 규칙이 없음")
    _call("POST", "/api/v1|configmaps", json=gate)


def create_job(manifest: dict) -> None:
    """같은 이름이 이미 있으면(409) 앞서 보낸 것이 닿은 것으로 본다. 이름은 체험마다 다르다."""
    if _call("POST", "/apis/batch/v1|jobs", json=manifest).status_code == 404:
        raise Unavailable("방이 없음")


def job_state(name: str) -> Literal["missing", "running", "done", "failed"]:
    r = _call("GET", f"/apis/batch/v1|jobs/{name}")
    if r.status_code == 404:
        return "missing"
    ended = {c["type"] for c in r.json().get("status", {}).get("conditions") or [] if c.get("status") == "True"}
    return "failed" if "Failed" in ended else "done" if "Complete" in ended else "running"


def image_missing(name: str) -> bool:
    """이미지가 서버에 없어 시작하지 못하고 있는가."""
    return any(why in ABSENT for _, why in _waiting(name))


def at_gate(name: str, container: str) -> bool:
    """앞 단계를 마치고, 아직 없는 ConfigMap 을 기다리는가."""
    return (container, "CreateContainerConfigError") in _waiting(name)


def _waiting(name: str) -> list[tuple[str | None, str | None]]:
    """(컨테이너, 시작하지 못하는 까닭)"""
    r = _call("GET", "/api/v1|pods", params={"labelSelector": f"{LABEL}={name}"})
    pods = [p.get("status") or {} for p in r.json().get("items") or []] if r.status_code == 200 else []
    return [(box.get("name"), ((box.get("state") or {}).get("waiting") or {}).get("reason")) for s in pods
            for box in [*(s.get("initContainerStatuses") or []), *(s.get("containerStatuses") or [])]]


def pod_ip(name: str) -> str | None:
    r = _call("GET", "/api/v1|pods", params={"labelSelector": f"{LABEL}={name}"})
    found = [(p.get("status") or {}).get("podIP") for p in r.json().get("items") or []] if r.status_code == 200 else []
    return found[0] if found else None


def logs(name: str, container: str, limit_bytes: int) -> str:
    """그 컨테이너가 남긴 글의 앞부분. 아직 돌지 않았으면 빈 글."""
    pods = _names("pods", name)
    if not pods:
        return ""
    r = _call("GET", f"/api/v1|pods/{pods[0]}/log", params={"container": container, "limitBytes": limit_bytes})
    return r.text if r.status_code == 200 else ""


def delete_job(name: str) -> int:
    """Job 과 거기 딸린 파드와 규칙을 지우고, 이 표시로 남은 수를 센다. 파드가 내려가는 동안에는 0 이 아니다.

    규칙은 파드가 다 내려간 뒤에 지운다. 먼저 지우면 내려가는 동안 네트워크가 모두 열린다."""
    _call("DELETE", f"/apis/batch/v1|jobs/{name}", json={"propagationPolicy": "Background"})
    _call("DELETE", f"/api/v1|configmaps/{name}")
    if not _names("pods", name):
        for rule in _names("networkpolicies", name):
            _call("DELETE", f"{KINDS['networkpolicies']}|networkpolicies/{rule}")
    return sum(len(_names(kind, name)) for kind in KINDS)


# --- 판정 모델 ---------------------------------------------------------------

def _judge() -> dict | None:
    r = _call("GET", f"/apis/apps/v1|deployments/{JUDGE}")
    return None if r.status_code == 404 else r.json()


def _image(template: dict) -> str:
    return template["spec"]["containers"][0]["image"]


def judge_image() -> str | None:
    d = _judge()
    return d and _image(d["spec"]["template"])


def judge_ready() -> bool:
    """지금 틀로 뜬 파드가 요청을 받고 있는가(kubectl rollout status 와 같은 것을 봄)."""
    d = _judge()
    if d is None:
        return False
    want, s = d["spec"].get("replicas", 1), d.get("status") or {}
    return s.get("observedGeneration", 0) >= d["metadata"].get("generation", 0) and s.get("updatedReplicas", 0) >= want \
        and s.get("availableReplicas", 0) >= want


def judge_has_pod() -> bool:
    """준비된 판정 파드가 하나라도 있는가(감시)."""
    d = _judge()
    return d is not None and (d.get("status") or {}).get("readyReplicas", 0) >= 1


def _kept(d: dict) -> list[dict]:
    """그 Deployment 의 남은 교체 기록. 쿠버네티스가 오래된 것부터 지운다(revisionHistoryLimit, 기본 10)."""
    r = _call("GET", "/apis/apps/v1|replicasets", params={"labelSelector": f"app={JUDGE}"})
    if r.status_code != 200:
        raise Unsure("교체 기록을 볼 수 없음")
    return [s for s in r.json().get("items") or [] if any(o.get("uid") == d["metadata"]["uid"] for o in s["metadata"].get("ownerReferences") or [])]


def judge_images() -> set[str]:
    """되돌릴 수 있는 이미지: 교체 기록이 남은 것."""
    d = _judge()
    return {_image(s["spec"]["template"]) for s in _kept(d)} if d else set()


def judge_stuck(image: str) -> str | None:
    """그 이미지의 파드가 기다려도 뜨지 못할 까닭. 우리 이미지는 창고 없이 서버에만 있어 받지 못하면 다시 해도 같다."""
    r = _call("GET", "/api/v1|pods", params={"labelSelector": f"app={JUDGE}"})
    for p in r.json().get("items") or [] if r.status_code == 200 else []:
        for box in (p.get("status") or {}).get("containerStatuses") or []:
            reason = ((box.get("state") or {}).get("waiting") or {}).get("reason")
            if _image(p) == image and reason in STUCK:
                return f"{STUCK[reason]}({reason})."
    return None


def images_here(name: str) -> dict[str, bool]:
    """확인용 파드의 {컨테이너: 그 이미지가 서버에 있나}. 아직 모르는 것은 뺀다."""
    r = _call("GET", "/api/v1|pods", params={"labelSelector": f"{LABEL}={name}"})
    out = {}
    for p in r.json().get("items") or [] if r.status_code == 200 else []:
        for box in (p.get("status") or {}).get("containerStatuses") or []:
            state = box.get("state") or {}
            reason = (state.get("waiting") or {}).get("reason")
            if reason in ABSENT:
                out[box["name"]] = False
            elif "running" in state or "terminated" in state or reason in ("CreateContainerError", "RunContainerError"):  # 이미지는 있고 그 다음에서 멈춤
                out[box["name"]] = True
    return out


def rollback_judge(image: str | None) -> str | None:
    """그 이미지로 떴던 교체 기록의 파드 틀로 되돌린다(kubectl rollout undo --to-revision 과 같음). 몇 번 불러도 같다.

    바로 앞 기록이 아니라 이미지로 찾는다. 실패한 판이 사이에 끼어 있어도 맞다. image 가 없으면(첫 판) Deployment 를 지운다.
    교체 기록이 없으면 바꾸지 않고 까닭을 돌려준다: 방에 닿지 않은 것(예외)과 달리 다시 해도 같다.
    """
    path = f"/apis/apps/v1|deployments/{JUDGE}"
    if image is None:
        _call("DELETE", path, json={"propagationPolicy": "Background"})
        return None
    d = _judge()
    if d is None:
        raise Unavailable("판정 모델 Deployment 가 없음")
    now = _image(d["spec"]["template"])
    if now == image:
        return None
    mine = [s for s in _kept(d) if _image(s["spec"]["template"]) == image]
    if not mine:
        return "돌아갈 판을 띄웠던 기록이 서버에 남아 있지 않음."
    template = max(mine, key=lambda s: int((s["metadata"].get("annotations") or {}).get(REVISION, 0)))["spec"]["template"]
    template["metadata"]["labels"].pop("pod-template-hash", None)
    # 읽은 뒤에 남이 이미지를 바꿨으면 거절된다. resourceVersion 으로 견주면 파드 상태만 바뀌어도 거절돼 쓰지 않는다
    r = _call("PATCH", path, headers={"Content-Type": "application/json-patch+json"}, json=[
        {"op": "test", "path": "/spec/template/spec/containers/0/image", "value": now},
        {"op": "replace", "path": "/spec/template", "value": template}])
    if r.status_code != 200:
        raise Unsure(f"되돌리기 응답 {r.status_code}")
    return None


def _names(kind: str, name: str) -> list[str]:
    r = _call("GET", f"{KINDS[kind]}|{kind}", params={"labelSelector": f"{LABEL}={name}"})
    if r.status_code != 200:
        raise Unsure(f"{kind} 를 셀 수 없음")
    return [i["metadata"]["name"] for i in r.json().get("items") or []]


# --- 서비스 상태 화면(이슈 #674). 읽기만 ------------------------------------------

EVENTS = 40       # 옮기는 사건 수
# 쿠버네티스가 적은 글(종료 글, 확인 실패의 응답, 사건 글)에는 컨테이너가 찍은 것이 그대로 들 수 있어 옮기지 않는다. 글에서 아래의 꼴만 찾아 우리 말로 바꾼다.
# 숫자나 정해 둔 낱말 말고는 글에서 아무것도 가져오지 않는다. 새 꼴을 더할 때도 같다
KNOWN = (
    (re.compile(r"Readiness probe failed"), "준비 확인에 실패"), (re.compile(r"Liveness probe failed"), "생존 확인에 실패"), (re.compile(r"Startup probe failed"), "시작 확인에 실패"),
    (re.compile(r"statuscode: ([1-5]\d\d)\b"), "응답 {}"), (re.compile(r"connection refused"), "연결이 거절됨"), (re.compile(r"context deadline exceeded|i/o timeout|Client\.Timeout"), "제한 시간을 넘김"),
    (re.compile(r"[Bb]ack-off pulling image"), "이미지 받기를 미룸"), (re.compile(r"manifest unknown|manifest for \S+ not found"), "창고에 그 판이 없음"), (re.compile(r"pull access denied|failed to authorize"), "창고가 거절함"),
    (re.compile(r"[Bb]ack-off \S+ restarting failed container|[Bb]ack-off restarting failed container"), "다시 뜨기를 미룸"),
    (re.compile(r"Insufficient cpu"), "CPU가 모자람"), (re.compile(r"Insufficient memory"), "메모리가 모자람"), (re.compile(r"Insufficient ephemeral-storage|disk pressure"), "디스크가 모자람"),
    (re.compile(r"[Ss]caled up replica set"), "새 판의 Pod를 늘림"), (re.compile(r"[Ss]caled down replica set"), "옛 판의 Pod를 줄임"),
)
# 되돌리기 전에 옛 판의 이미지가 서버에 있는지 보는 Pod(worker/image_loop.py, 이슈 #658). 이미지가 없으면 일부러 멈춘다. 고장이 아니다
IMAGE_CHECK = "fogmap-image-check-"
# 까닭의 이름은 쿠버네티스가 쓰는 이 이름들만 옮기고 나머지는 Unknown. 글자의 꼴로 가르면 영문자만으로 된 비밀값이 지나간다
CODES = frozenset("""
    ErrImagePull ImagePullBackOff ErrImageNeverPull InvalidImageName ImageInspectError RegistryUnavailable SignatureValidationFailed InspectFailed
    CrashLoopBackOff CreateContainerConfigError CreateContainerError RunContainerError StartError ContainerCannotRun ContainerStatusUnknown PostStartHookError
    OOMKilled Error Completed DeadlineExceeded BackoffLimitExceeded Evicted Preempting Preempted NodeLost NodeAffinity NodeNotReady TaintManagerEviction ExceededGracePeriod
    Unschedulable SchedulingGated FailedScheduling Scheduled ProgressDeadlineExceeded ScalingReplicaSet SuccessfulCreate SuccessfulDelete FailedCreate FailedDelete ReplicaSetCreateError
    Pulling Pulled Created Started Killing Failed BackOff Unhealthy ProbeWarning FailedKillPod FailedSync FailedValidation FailedPostStartHook FailedPreStopHook
    FailedMount FailedAttachVolume SuccessfulAttachVolume FailedMapVolume FailedCreatePodContainer FailedCreatePodSandBox SandboxChanged NetworkNotReady
""".split())


def look() -> dict:
    """파드, 배포, 사건의 지금 모습. 정한 칸만 옮긴다: 환경 변수, 볼륨, 라벨, 주소, 쿠버네티스가 적은 글은 어디에도 옮기지 않는다."""
    pods, deploys, events = (_items(path) for path in ("/api/v1|pods", "/apis/apps/v1|deployments", "/api/v1|events"))
    return {"pods": sorted((_pod(p) for p in pods), key=lambda p: (p["trouble"] is None, p["check"], p["name"])),
            "deployments": sorted((_deployment(d) for d in deploys), key=lambda d: d["name"]), "events": _events(events)}


def _items(path: str) -> list[dict]:
    r = _call("GET", path)
    if r.status_code == 404:
        raise Unavailable("방이 없음")
    return r.json().get("items") or []


def _tag(image: str) -> str:
    """이미지의 이름과 판. 창고의 주소와 앞의 폴더는 뗀다. 다이제스트로 고정했으면 그 앞 열두 글자를 남긴다: 판이 없거나 같아도 다른 이미지다"""
    name, _, digest = image.partition("@")
    kind, _, value = digest.partition(":")
    return name.rpartition("/")[2] + (f"@{kind}:{value[:12]}" if value else "")


def _known(text: str | None) -> str:
    """글에서 아는 꼴만 우리 말로. 모르는 글이면 빈 글"""
    return ". ".join(says.format(*m.groups()) for shape, says in KNOWN if (m := shape.search(text or "")))


def _code(reason: str | None) -> str:
    return reason if reason in CODES else "Unknown"


def _pod(p: dict) -> dict:
    spec, s = p.get("spec") or {}, p.get("status") or {}
    boxes = s.get("containerStatuses") or []
    leaving, check = bool(p["metadata"].get("deletionTimestamp")), p["metadata"]["name"].startswith(IMAGE_CHECK)
    return {"name": p["metadata"]["name"], "app": (p["metadata"].get("labels") or {}).get("app"), "phase": "Terminating" if leaving else s.get("phase") or "Unknown",
            "ready": sum(bool(b.get("ready")) for b in boxes), "want": len(spec.get("containers") or []), "boxes": [b["name"] for b in spec.get("containers") or []], "restarts": sum(b.get("restartCount") or 0 for b in [*(s.get("initContainerStatuses") or []), *boxes]),
            "started_at": s.get("startTime"), "images": sorted({_tag(b["image"]) for b in spec.get("containers") or []}), "check": check, "trouble": None if leaving or check else _trouble(s)}


def _trouble(s: dict) -> dict | None:
    """뜨지 못하거나 멈춘 까닭 하나: 어느 컨테이너가, 왜. 준비 중인 것은 고장이 아니다."""
    def told(box: str | None, reason: str, message: str | None, exit_code: int | None = None) -> dict:
        says = [f"끝 코드 {int(exit_code)}"] if exit_code else []
        return {"box": box, "reason": _code(reason), "message": ". ".join([*says, *filter(None, [_known(message)])]) or None}
    boxes = [*(s.get("initContainerStatuses") or []), *(s.get("containerStatuses") or [])]
    for b in boxes:
        waiting = (b.get("state") or {}).get("waiting") or {}
        if waiting.get("reason") not in (None, "ContainerCreating", "PodInitializing"):
            return told(b.get("name"), waiting["reason"], waiting.get("message"))
    for b in boxes:
        ended = (b.get("state") or {}).get("terminated") or {}
        if ended.get("exitCode"):
            return told(b.get("name"), ended.get("reason") or "Error", ended.get("message"), ended["exitCode"])
    for c in s.get("conditions") or []:
        if c.get("type") == "PodScheduled" and c.get("status") == "False":
            return told(None, c.get("reason") or "Unschedulable", c.get("message"))
    return told(None, s.get("reason") or "Failed", s.get("message")) if s.get("phase") == "Failed" else None


def _deployment(d: dict) -> dict:
    want, s = d["spec"].get("replicas", 1), d.get("status") or {}
    updated, available = s.get("updatedReplicas") or 0, s.get("availableReplicas") or 0
    late = next((c for c in s.get("conditions") or [] if c.get("type") == "Progressing" and c.get("status") == "False"), None)
    moving = (s.get("observedGeneration") or 0) < (d["metadata"].get("generation") or 0) or updated < want or (s.get("replicas") or 0) > updated or available < want
    return {"name": d["metadata"]["name"], "want": want, "ready": s.get("readyReplicas") or 0, "updated": updated, "moving": moving,
            "stuck": _code(late.get("reason")) if late else None, "images": sorted({_tag(b["image"]) for b in d["spec"]["template"]["spec"]["containers"]})}


def _events(rows: list[dict]) -> list[dict]:
    """경고 먼저, 그 안에서는 새것부터. 확인용 Pod 와 그 Job 의 것은 빼고 센다"""
    rows = [e for e in rows if not ((e.get("involvedObject") or {}).get("name") or "").startswith(IMAGE_CHECK)]
    out = [{"warning": e.get("type") == "Warning", "reason": _code(e.get("reason")), "about": f"{(e.get('involvedObject') or {}).get('kind', '')} {(e.get('involvedObject') or {}).get('name', '')}".strip(),
            "message": _known(e.get("message")), "count": e.get("count") or (e.get("series") or {}).get("count") or 1,
            "last_at": e.get("lastTimestamp") or (e.get("series") or {}).get("lastObservedTime") or e.get("eventTime") or e["metadata"].get("creationTimestamp")} for e in rows]
    out.sort(key=lambda e: e["last_at"] or "", reverse=True)
    return sorted(out, key=lambda e: not e["warning"])[:EVENTS]
