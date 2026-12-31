"""계약(contracts/openapi.yaml)을 읽고, 부른 응답이 계약과 맞는지 견주는 도구."""
import json
import re
from functools import cache
from pathlib import Path

import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker

from fogmap_web.auth.policy import authenticate
from fogmap_web.main import create_app

CONTRACT = Path(__file__).resolve().parents[2] / "specs/001-fogmap-web-service/contracts/openapi.yaml"
SAMPLES = Path(__file__).parent / "contract" / "_responses"  # 비밀값 검사가 훑는 응답 표본(R-16). 커밋하지 않음
PREFIX = "/api/v1"
METHODS = ("get", "post", "put", "patch", "delete")
# 어느 조작에서나 날 수 있어 계약이 머리말(응답 규칙)에만 적은 것. 409 는 게이트 또는 상태 거부
COMMON = {401, 403, 404, 405, 409, 422, 503}


@cache
def spec() -> dict:
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


@cache
def operations() -> dict[tuple[str, str], dict]:
    """(메서드 소문자, 경로 꼴) → 조작."""
    return {(m, path): item[m] for path, item in spec()["paths"].items() for m in METHODS if m in item}


def shape(path: str) -> str:
    """/cases/{case_id} 와 /cases/{id} 를 같게 본다."""
    return re.sub(r"\{[^}]+\}", "{}", path)


def implemented() -> set[tuple[str, str]]:
    """앱에 실제로 있는 /api/v1 조작. 경로는 계약의 꼴로."""
    known = {(m, shape(p)): (m, p) for m, p in operations()}
    found = set()
    for path, methods in _routes(create_app()):
        if path.startswith(PREFIX) and path != PREFIX + "/mcp":
            for m in methods - {"HEAD", "OPTIONS"}:
                key = (m.lower(), shape(path[len(PREFIX):]))
                found.add(known.get(key, (m.lower(), path[len(PREFIX):])))
    return found


def _routes(app):
    from fastapi.routing import iter_route_contexts  # include_router 로 겹친 경로까지 펼친다

    for one in iter_route_contexts(app.router.routes):
        if one.path and one.methods:
            yield one.path, set(one.methods)


def _find(method: str, path: str) -> tuple[str, dict] | None:
    path = path.split("?")[0]
    hits = [p for m, p in operations() if m == method and re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", p), path)]
    if not hits:
        return None
    # 글자 그대로 적힌 경로가 {번호} 보다 먼저다(/policies/history 와 /policies/{target_kind})
    best = min(hits, key=lambda p: p.count("{"))
    return best, operations()[method, best]


def _resolve(node):
    while isinstance(node, dict) and "$ref" in node:
        target = spec()
        for part in node["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        node = target
    return node


def problems(schema: dict, body) -> list[str]:
    root = {"$defs": {}, "components": spec()["components"], **schema}
    return [f"{'/'.join(map(str, e.absolute_path))}: {e.message}"
            for e in Draft202012Validator(root, format_checker=FormatChecker()).iter_errors(body)]


def check(method: str, path: str, response) -> None:
    """계약에 없는 응답 번호나 다른 모양이면 실패."""
    found = _find(method, path)
    assert found, f"계약에 없는 조작: {method.upper()} {path}"
    template, op = found
    declared = {int(code): _resolve(r) for code, r in op["responses"].items()}
    code = response.status_code
    assert code in declared or code in COMMON, f"{method.upper()} {path}: 계약에 없는 응답 {code} {response.text[:300]}"
    promised = declared.get(code, {}).get("content", {})
    if "application/json" in promised or code >= 400:  # 503 처럼 계약에 본문이 없는 오류도 우리 오류는 모두 JSON 이다
        assert "json" in response.headers.get("content-type", "") and response.content, f"{method.upper()} {path} {code}: JSON 이 아님"
    if not response.content or "json" not in response.headers.get("content-type", ""):
        return
    body = response.json()
    if code < 500:
        SAMPLES.mkdir(exist_ok=True)
        name = f"{method}{template.replace('/', '_').replace('{', '').replace('}', '')}-{code}.json"
        (SAMPLES / name).write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    if code == 409 and "gate_id" in body:
        found = problems({"$ref": "#/components/schemas/GateBlock"}, body)
    elif code >= 400:
        found = [] if {"code", "message"} <= body.keys() or code == 503 else ["오류 응답에 code·message 가 없음"]
    else:
        schema = declared[code].get("content", {}).get("application/json", {}).get("schema")
        found = problems(schema, body) if schema else []
    assert not found, f"{method.upper()} {path} {code}: 계약과 다름 {found}"


@cache
def app_for(principal):
    """앱을 만드는 데 0.1초쯤 걸려 주체마다 한 번만 만든다. 라우터를 고치는 시험은 create_app() 을 따로 쓴다."""
    app = create_app()
    if principal is not None:
        app.dependency_overrides[authenticate] = lambda: principal
    return app


class Caller:
    """주체 하나로 부르는 손님. 응답마다 계약과 견준다."""

    def __init__(self, principal, app=None, **client_options):
        app = app or app_for(principal)
        self.app, self.http = app, TestClient(app, base_url="https://testserver", **client_options)

    def request(self, method: str, path: str, **kw):
        response = self.http.request(method, PREFIX + path, **kw)
        check(method.lower(), path, response)
        return response

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, json=None, **kw):
        return self.request("POST", path, json=json, **kw)

    def put(self, path, json=None, **kw):
        return self.request("PUT", path, json=json, **kw)

    def patch(self, path, json=None, **kw):
        return self.request("PATCH", path, json=json, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)

    def close(self):
        self.http.close()
