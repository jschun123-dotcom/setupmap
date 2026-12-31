"""판정 모델이 도는 가짜 방(쿠버네티스)과 가짜 MLflow. 받은 바꾸기 요청을 적어 둔다."""
import copy
import json

import httpx

from fogmap_web.integrations.mlflow import Registry

NS = "my-namespace"


class Room:
    def __init__(self):
        self.changes, self.down, self.mlflow_down, self.ready = [], False, False, True
        self.judge, self.sets, self.alias = None, [], None
        self.gone, self.live, self.jobs, self.probed = set(), None, {}, []  # 서버에 없는 이미지, 지금 답하는 파드의 이미지, 확인용 파드

    def registry(self) -> Registry:
        return Registry("http://mlflow.test", httpx.MockTransport(self.mlflow))

    def deploy(self, tag: str) -> None:
        """CI 가 한 배포."""
        template = {"metadata": {"labels": {"app": "fogmap-judge"}},
                    "spec": {"containers": [{"name": "judge", "image": tag, "env": [{"name": "V", "value": tag}]}]}}
        self._set(template)

    def _set(self, template):
        self.judge = self.judge or {"metadata": {"uid": "u1", "generation": 0}, "spec": {"replicas": 1}}
        self.judge["spec"]["template"] = copy.deepcopy(template)
        self.judge["metadata"]["generation"] += 1
        labelled = copy.deepcopy(template)
        labelled["metadata"]["labels"]["pod-template-hash"] = f"h{len(self.sets)}"
        if self.image not in self.gone:  # 새 파드가 뜨지 못하면 옛 파드가 계속 답한다(maxUnavailable 0)
            self.live = self.image
        self.sets.append({"metadata": {"name": f"rs{len(self.sets)}", "ownerReferences": [{"uid": "u1"}],
                                       "annotations": {"deployment.kubernetes.io/revision": str(len(self.sets) + 1)}},
                          "spec": {"template": labelled}})

    @property
    def image(self):
        return self.judge and self.judge["spec"]["template"]["spec"]["containers"][0]["image"]

    def mlflow(self, request):
        if self.mlflow_down:
            raise httpx.ConnectError("down", request=request)
        if request.method == "DELETE":
            assert json.loads(request.content) == {"name": "fogmap-judge", "alias": "champion"}
            gone, self.alias = self.alias is None, None
            return httpx.Response(404, json={"error_code": "RESOURCE_DOES_NOT_EXIST"}) if gone else httpx.Response(200, json={})
        self.alias = json.loads(request.content)["version"]
        self.changes.append(("alias", self.alias))
        return httpx.Response(200, json={})

    def __call__(self, request):
        assert f"/namespaces/{NS}/" in request.url.path
        if self.down:
            raise httpx.ConnectError("down", request=request)
        method, (kind, *name) = request.method, request.url.path.split(f"/namespaces/{NS}/")[1].split("/")
        if "/apis/apps/v1/" not in request.url.path:
            return self._probe(method, kind, name, request)
        if method != "GET":
            self.changes.append((method, kind))
        if kind == "replicasets":
            return httpx.Response(200, json={"items": copy.deepcopy(self.sets)})
        return self._judge(method, request)

    def _judge(self, method, request):
        if self.judge is None:
            return httpx.Response(404, json={})
        if method == "DELETE":
            self.judge, self.sets = None, []
            return httpx.Response(200, json={})
        if method == "PATCH":
            test, change = json.loads(request.content)
            assert request.headers["content-type"] == "application/json-patch+json" and test["op"] == "test"
            if test["value"] != self.image:
                return httpx.Response(422, json={})
            assert change["path"] == "/spec/template"
            assert "pod-template-hash" not in change["value"]["metadata"]["labels"]
            self._set(change["value"])
        n = int(self.ready)
        status = {"observedGeneration": self.judge["metadata"]["generation"], "updatedReplicas": 1, "availableReplicas": n, "readyReplicas": n}
        return httpx.Response(200, json={**self.judge, "status": status})

    def _probe(self, method, kind, name, request):
        """이미지가 있는지 보는 파드와, 판정 모델의 파드 목록"""
        if method == "POST" and kind == "jobs":
            job = json.loads(request.content)
            spec = job["spec"]["template"]["spec"]
            assert all(c["imagePullPolicy"] == "Never" and c["command"] == ["true"] for c in spec["containers"]) and spec["automountServiceAccountToken"] is False
            self.jobs[job["metadata"]["name"]] = spec["containers"]
            self.probed.append({c["image"] for c in spec["containers"]})
            return httpx.Response(201, json=job)
        if method == "DELETE":
            return httpx.Response(200 if self.jobs.pop(name[0], None) else 404, json={})
        key, _, value = request.url.params.get("labelSelector", "").partition("=")
        if kind != "pods":
            return httpx.Response(200, json={"items": []})
        if key == "app" and self.judge:
            state = {"waiting": {"reason": "ImagePullBackOff"}} if self.image in self.gone else {"running": {}}
            return httpx.Response(200, json={"items": [{"spec": {"containers": [{"image": self.image}]}, "status": {"containerStatuses": [{"name": "judge", "state": state}]}}]})
        boxes = [{"name": c["name"], "state": {"waiting": {"reason": "ErrImageNeverPull"}} if c["image"] in self.gone else {"terminated": {"exitCode": 0}}} for c in self.jobs.get(value, [])]
        return httpx.Response(200, json={"items": [{"spec": {"containers": []}, "status": {"containerStatuses": boxes}}] if boxes else []})
