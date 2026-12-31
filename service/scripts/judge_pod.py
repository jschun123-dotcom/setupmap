"""worker 컨테이너 안에서 도는 조각. scripts/judge_drill.py 가 글째로 넘겨 돌린다. DB 와 방을 바꾸지 않는다.

    snapshot   DB·MLflow·판정 모델이 지금 가리키는 판과 최근 기록을 JSON 한 줄로
    access     worker 의 계정이 되돌리기에 필요한 일을 할 수 있는지 방에 묻기만 함
    probe      사용자 요청과 같은 연결부(judge_client)로 0.2초마다 판정을 부른다. 표준 입력이 닫히면 멈추고 JSON 한 줄

판정 확인 주소(/api/v1/judge/check)는 로그인이나 CI 토큰이 있어야 열려 roll_probe.sh 로는 잴 수 없다. 그래서 여기서 잰다.
probe 가 부른 수는 감시가 보는 judge_call_stat 에 그대로 쌓인다.
"""
import json
import ssl
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from fogmap_web import settings
from fogmap_web.auth import tour
from fogmap_web.db import read
from fogmap_web.integrations import judge_client
from fogmap_web.modules.m14_scoring import judge_gate
from fogmap_web.modules.m15_release import service

MODEL, ALIAS, INTERVAL = "fogmap-judge", "champion", 0.2


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def registry():
    """학습 기록의 번호들과 별칭이 가리키는 모델 판. 닿지 못하면 까닭만."""
    try:
        with httpx.Client(base_url=settings.load().mlflow_uri, timeout=20) as http:
            alias = http.get("/api/2.0/mlflow/registered-models/alias", params={"name": MODEL, "alias": ALIAS}).json()
            found = http.get("/api/2.0/mlflow/experiments/get-by-name", params={"experiment_name": MODEL}).json()
            runs = []
            if "experiment" in found:
                runs = http.post("/api/2.0/mlflow/runs/search", json={
                    "experiment_ids": [found["experiment"]["experiment_id"]], "max_results": 1000}).json().get("runs", [])
        return {"alias": alias.get("model_version", {}).get("version"), "runs": sorted(r["info"]["run_id"] for r in runs)}
    except (httpx.HTTPError, ValueError, KeyError) as e:
        return {"error": type(e).__name__}


def version_row(db, version_id):
    row = service.version(db, version_id)
    gate = judge_gate.result(db, version_id) or {}
    return {**{k: row[k] for k in ("engine_version_id", "version_label", "status", "base_version_id")},
            "release": service.release_of(db, version_id), "gate": gate, "alias": service.alias_of(db, version_id),
            "actions": db.all("SELECT action_kind, actor_user_id IS NOT NULL AS by_person, acted_at FROM ops_action "
                              "WHERE engine_version_id = %s ORDER BY action_id", version_id),
            "notes": db.all("SELECT kind, message, created_at FROM ops_notification WHERE engine_version_id = %s "
                            "ORDER BY note_id", version_id),
            "calls": db.one("SELECT COALESCE(SUM(attempts), 0) AS attempts, COALESCE(SUM(attempt_failures), 0) AS attempt_failures, "
                            "COALESCE(SUM(request_failures), 0) AS request_failures FROM judge_call_stat "
                            "WHERE engine_version_id = %s AND kind <> 'probe'", version_id)}


def snapshot():
    with read() as db:
        champion = service.champion_id(db, "judge_model")
        # 시연 자료의 판은 번호가 9억대라 늘 가장 커 보인다. 진짜 판에서만 고른다
        found = db.all("SELECT engine_version_id FROM engine_version WHERE kind = 'judge_model' ORDER BY engine_version_id DESC")
        latest = next((r["engine_version_id"] for r in found if not tour.is_example(r["engine_version_id"])), None)
        state, lock = service.lock_state(db)
        out = {"at": stamp(), "champion": champion and version_row(db, champion), "latest": latest and version_row(db, latest),
               "lock": {"state": state, "last_finished_at": lock and lock["last_finished_at"]}}
    return {**out, "mlflow": registry(), "health": judge_client.health()}


# integrations/k8s.py 의 판정 모델 되돌리기가 하는 일
NEEDS = (("get", "deployments"), ("patch", "deployments"), ("delete", "deployments"), ("list", "replicasets"))


def access():
    account = Path("/var/run/secrets/kubernetes.io/serviceaccount")
    with httpx.Client(base_url="https://kubernetes.default.svc", timeout=15,
                      verify=ssl.create_default_context(cafile=str(account / "ca.crt")),
                      headers={"Authorization": "Bearer " + (account / "token").read_text().strip()}) as http:
        out = {}
        for verb, resource in NEEDS:
            r = http.post("/apis/authorization.k8s.io/v1/selfsubjectaccessreviews", json={
                "apiVersion": "authorization.k8s.io/v1", "kind": "SelfSubjectAccessReview", "spec": {"resourceAttributes": {
                    "namespace": settings.load().k8s_namespace, "group": "apps", "verb": verb, "resource": resource}}})
            out[f"{verb} {resource}"] = r.json()["status"]["allowed"] if r.status_code == 201 else f"응답 {r.status_code}"
    return out


def probe():
    stop = threading.Event()
    threading.Thread(target=lambda: (sys.stdin.read(), stop.set()), daemon=True).start()
    out = {"started_at": stamp(), "interval_s": INTERVAL, "total": 0, "failed": 0, "failed_after_first_ok": 0, "first_ok_at": None,
           "failures": [], "versions": []}
    while not stop.is_set():
        began = time.monotonic()
        out["total"] += 1
        try:
            seen = judge_client.check()["version"]
            out["first_ok_at"] = out["first_ok_at"] or stamp()
            if not out["versions"] or out["versions"][-1][1] != seen:
                out["versions"].append([stamp(), seen])
        except Exception as e:
            out["failed"] += 1
            out["failed_after_first_ok"] += out["first_ok_at"] is not None
            if len(out["failures"]) < 20:
                out["failures"].append([stamp(), type(e).__name__])
        stop.wait(max(0.0, INTERVAL - (time.monotonic() - began)))
    return {**out, "ended_at": stamp()}


if __name__ == "__main__":
    import logging
    logging.disable(logging.CRITICAL)
    print(json.dumps({"snapshot": snapshot, "access": access, "probe": probe}[sys.argv[1]](), ensure_ascii=False, default=str))
