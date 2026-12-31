"""권한표 전수 (openapi x-auth·when, quickstart Q9, FR-002·003·005·084).

구현된 조작은 계약의 x-auth 대로 허용·거부 요청을 만들어 모두 부른다. 진짜 세션과 진짜 토큰을 쓴다.
아직 없는 조작은 '미검증' 목록으로 낸다. 뒤 이슈는 새 번호가 필요하면 PATH·BODY 에 한 줄만 더한다.
"""
import json
from datetime import timedelta
from pathlib import Path

import apikit
import pytest
from apikit import Caller

from fogmap_web.auth import session
from fogmap_web.integrations import judge_client, mlflow
from fogmap_web.main import create_app
from fogmap_web.modules.m01_accounts import devices, tokens
from fogmap_web.modules.m12_trials import access
from fogmap_web.modules.m15_release import service as release
from fogmap_web.modules.m16_approvals import service as approvals
from fogmap_web.modules.m18_training import practice, retrain
from fogmap_web.modules.m18_training import service as training

N = 900000000
OWNER, OPERATOR, STRANGER, MEMBER, ADMIN, OTHER_ADMIN = N + 1, N + 2, N + 81, N + 82, N + 83, N + 84
ORG, OTHER_ORG = N + 81, N + 82
MISSING = 987654321
PATH = {
    "case_id": N + 3, "candidate_id": N + 31, "setup_id": N + 2, "event_id": N + 4, "question_id": N + 1,
    "approval_id": N + 1, "version_id": N + 2, "org_id": ORG, "token_id": N + 81, "trial_id": N + 81,
    "concept_id": N + 81, "proposal_id": N + 81, "request_id": N + 81, "map_id": N + 81, "device_id": N + 81, "key": "시험-열쇠",
    "field": "want", "row_no": 1, "run_no": 1, "action": "stop", "target_kind": "shelf", "gate_id": "G1",
}
# 어떤 번호는 조작마다 다른 조사 건이 맞다
PATH_FOR = {"/cases/{case_id}/clarify/{question_id}": {"case_id": N + 1}, "/concepts/{concept_id}/attempts": {"concept_id": N + 1}}
RECORD = [json.loads(x) for x in (Path(__file__).resolve().parents[4] / "examples/record.jsonl").read_text(encoding="utf-8").splitlines()]
TRAINING = "\n".join(json.dumps({"목적 글": f"상황 {i}\n일 {i}\n결과 {i}", "쓴 것": f"도구{i}", "종류": "도구", "공개된 날": "2022-03", "출처": f"https://github.com/rbac-test/p{i}", "써도 되는 자료": "예"}, ensure_ascii=False) for i in (1, 2))
BODY = {  # 스키마만으로 만들 수 없는 본문
    ("post", "/cases"): {"want": "시험"},
    ("post", "/ops/training/uploads"): {"file_name": "a.jsonl", "text": TRAINING},
    ("patch", "/ops/training/rows/{row_no}"): {"kind": "방법", "reason": "시험"},
    ("post", "/ops/training/rows"): {"row_nos": [1], "removed": True, "reason": "시험"},
    ("post", "/ops/training/versions"): {},
    ("post", "/ops/training/rows/new"): {"purpose": "새 상황\n새 일\n새 결과", "item_name": "새도구", "kind": "도구", "opened_on": "2022-03", "source": "https://github.com/rbac-test/new", "allowed": "예"},
    ("post", "/ops/training/augment"): {"row_nos": [1], "ways": ["drop"]},
    ("post", "/agent/cases"): {"want": "시험"},
    ("post", "/agent/maps"): {"events": RECORD},
    ("post", "/cases/{case_id}/clarify/{question_id}"): {"accept_suggested": True},
    ("put", "/cases/{case_id}/selection"): {"candidate_ids": [N + 31]},
    ("put", "/admin/settings"): {"judge.min_calls": "21"},
    ("post", "/concepts/{concept_id}/attempts"): {"chosen": "의자는 창고에 있다"},
    ("put", "/orgs/{org_id}/policies/{target_kind}"): {"viewer_scope": "self"},
    ("put", "/admin/retention"): {"shelf": 9},
    ("post", "/admin/users"): {"login_id": "duri", "display_name": "두리", "user_role": "user"},
    ("patch", "/setups/{setup_id}"): {"ops": [{"op": "exclude", "candidate_id": N + 54}]},
    ("put", "/admin/orgs/{org_id}/members"): {"user_id": N + 1, "member_role": "member"},
    ("post", "/orgs/{org_id}/access-requests"): {"owner_id": N + 85},
    ("post", "/orgs/{org_id}/gaps"): {"slot_id": 3},  # 새 조사에 있는 자리. 1번은 옛 조사에만 있어 맡길 수 없다
    ("post", "/orgs/{org_id}/reuse"): {"slot_id": 4, "candidate_id": N + 41},  # case_id 는 부르는 사람의 조사(OWN_CASE)
}

QUERY = {}  # 주소의 물음표 뒤에 꼭 있어야 하는 것
OWN_CASE = {"member": N + 3, "admin": N + 4}  # 부품을 가져갈 곳은 자기 조사여야 해서 사람마다 다르다. 남의 것이면 404(test_uc07)

TARGETS = sorted(apikit.implemented() & set(apikit.operations()), key=lambda x: (x[1], x[0]))


def test_unverified_list(capsys):
    left = sorted(set(apikit.operations()) - set(TARGETS))
    with capsys.disabled():
        print(f"\n권한 미검증(아직 없는 조작) {len(left)}개")


def example(schema: dict):
    schema = apikit._resolve(schema)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    kind = kind[0] if isinstance(kind, list) else kind
    if kind == "object":
        return {k: example(schema.get("properties", {}).get(k, {"type": "string"})) for k in schema.get("required", [])}
    if kind == "array":
        return [example(schema["items"])] * max(1, schema.get("minItems", 1))
    return {"integer": 1, "number": 0.5, "boolean": True}.get(kind, "시험")


def body_of(method: str, path: str):
    if (method, path) in BODY:
        return BODY[method, path]
    content = apikit.operations().get((method, path), {}).get("requestBody", {}).get("content", {}).get("application/json")
    return example(content["schema"]) if content else None


@pytest.fixture
def world(demo, monkeypatch, request, tmp_path):
    """시연 자료에 조직·토큰·체험 같은 빠진 것을 더하고, 사람마다 세션과 토큰을 만든다."""
    monkeypatch.setattr(approvals, "_handler", lambda _: lambda *a: None)  # 이어 받는 쪽은 그 모듈의 시험이 본다
    monkeypatch.setenv("FOGMAP_TRIAL_VIEW", "on")  # 꺼져 있으면 누구든 404 라 권한과 섞인다
    monkeypatch.setenv("FOGMAP_WORKER_BEAT_PATH", str(tmp_path / "worker"))
    access.publish(N + 81, "job-81", "127.0.0.1")
    own_case = "/reuse]" in request.node.name  # 조사 3 의 주인을 바꾸는 것은 이 조작의 시험에서만
    with demo.tx() as t:  # 저장한 판 하나와, 줄 하나를 더한 임시 자리. 판에서 이어 여는 조작은 열린 것이 없어야 한다
        first = training.upload(t, "a.jsonl", TRAINING.splitlines()[0], OPERATOR)["draft_id"]
        monkeypatch.setitem(PATH, "version_no", training.save(t, first, None, OPERATOR)["version_no"])
        if "{version_no}/draft]" not in request.node.name:
            now_open = training.upload(t, "a.jsonl", TRAINING.splitlines()[1], OPERATOR)["draft_id"]
            for change in (("patch", "/ops/training/rows/{row_no}"), ("post", "/ops/training/rows"), ("post", "/ops/training/versions"), ("post", "/ops/training/rows/new"), ("post", "/ops/training/augment")):
                monkeypatch.setitem(BODY, change, {**BODY[change], "draft_id": now_open})
            monkeypatch.setitem(QUERY, ("delete", "/ops/training/draft"), {"draft_id": now_open})
        retrain.tell_key(t, True)  # 열쇠가 있어야 [다시 학습]과 [배포]가 눌린다
        if "{run_no}/deploy]" in request.node.name:  # 게이트를 지나 배포를 기다리는 판
            run_no = retrain.ask(t, PATH["version_no"], OPERATOR)
            monkeypatch.setitem(PATH, "run_no", run_no)
            t.run("UPDATE engine_version SET status = 'passed', irreversible = FALSE WHERE engine_version_id = %s", N + 3)
            t.run("DELETE FROM release_record WHERE engine_version_id = %s", N + 3)
            t.insert("release_record", release_id=N + 81, release_name="시험", change_kind="data", engine_version_id=N + 3, code_commit="c", data_hash="d", devset_sha="e", base_image_id="i", deployed=False, created_at=demo.now())
            t.run("UPDATE training_run SET state = 'passed', open_mark = NULL, engine_version_id = %s WHERE run_no = %s", N + 3, run_no)
    with demo.tx() as t:
        for user_id, role in ((STRANGER, "user"), (MEMBER, "user"), (ADMIN, "user"), (OTHER_ADMIN, "user"), (N + 85, "user")):
            t.insert("app_user", user_id=user_id, display_name=f"사람{user_id}", user_role=role, created_at=demo.now())
        for org_id, user_id, role in ((ORG, MEMBER, "member"), (ORG, ADMIN, "admin"), (ORG, N + 85, "member"), (OTHER_ORG, OTHER_ADMIN, "admin")):
            if t.one("SELECT 1 AS x FROM organization WHERE org_id = %s", org_id) is None:
                t.insert("organization", org_id=org_id, org_name=f"조직{org_id}")
            t.insert("org_member", org_id=org_id, user_id=user_id, member_role=role)
        t.insert("agent_token", token_id=N + 81, user_id=OWNER, kind="agent", token_hash="demo", label="시험", created_at=demo.now())
        t.insert("device_token", device_id=N + 81, token_hash="demo", made_on="2026-12-01", created_at=demo.now(), used_today=0, used_total=0)
        t.insert("trial_run", trial_id=N + 81, setup_id=N + 2, status="pending", requested_at=demo.now())
        t.insert("trial_run_detail", trial_id=N + 81, job_name="job-81", expires_at=demo.now() + timedelta(minutes=5))
        t.insert("concept_card", concept_id=N + 81, case_id=N + 3, title="개념")
        for case_id in (N + 1, N + 3):
            t.insert("known_item", case_id=case_id, known_no=1, scope_id=case_id, scope_item_no=1, slot_id=1, name="개념", note="설명")
        t.insert("update_proposal", proposal_id=N + 81, setup_id=N + 2, reason="더 나은 근거", status="open")
        t.insert("shelf_access_request", request_id=N + 81, org_id=ORG, requester_id=MEMBER, owner_id=ADMIN,
                 status="pending", requested_at=demo.now())
        for n, user_id in enumerate((OPERATOR, STRANGER, MEMBER, ADMIN, OTHER_ADMIN)):  # 카드가 없으면 누구든 404 라 권한과 섞인다
            t.insert("env_card", env_card_id=N + 81 + n, user_id=user_id, language="Python", updated_at=demo.now())
        t.run("DELETE FROM ops_lock")
        t.insert("shared_map", map_id=N + 81, user_id=OWNER, key_hash="0" * 64, body="지도", created_at=demo.now(), expires_at=demo.now() + timedelta(days=1))
        t.run("UPDATE research_case SET org_id = %s, owner_user_id = %s WHERE case_id = %s", ORG, ADMIN, N + 4)
        if own_case:
            t.run("UPDATE research_case SET owner_user_id = %s WHERE case_id = %s", MEMBER, OWN_CASE["member"])
        t.insert("org_policy", org_id=ORG, target_kind="shelf", viewer_scope="org", updated_by=ADMIN, updated_at=demo.now())
        t.insert("ops_lock", lock_name="judge-deploy", holder="시험", version_id=None if "{run_no}/deploy]" in request.node.name else N + 2, step="promoting", stop_requested=False,
                 acquired_at=demo.now(), expires_at=demo.now() + timedelta(minutes=5))
        who = {name: {"cookies": {session.COOKIE: session.start(t, user_id)}} for name, user_id in (
            ("owner", OWNER), ("operator", OPERATOR), ("stranger", STRANGER), ("member", MEMBER), ("admin", ADMIN),
            ("other_admin", OTHER_ADMIN))}
        for name, user_id, role, kind in (("agent", OWNER, "user", "agent"), ("agent_stranger", STRANGER, "user", "agent"),
                                          ("ci", OPERATOR, "operator", "ci")):
            raw = tokens.issue(t, user_id, role, kind, "시험")["token"]
            who[name] = {"headers": {"Authorization": f"Bearer {raw}"}}
        who["device"] = {"headers": {"Authorization": f"Bearer {devices.issue(t, None)['token']}"}}
    who["nobody"] = {}
    return who


def ask(world, who: str, method: str, path: str, app=None, **swap):
    values = {**PATH, **PATH_FOR.get(path, {}), **swap}
    url = path
    for name, value in values.items():
        url = url.replace("{" + name + "}", str(value))
    caller = Caller(None, app, raise_server_exceptions=False)
    try:
        for name, value in world[who].get("cookies", {}).items():
            caller.http.cookies.set(name, value)
        body = body_of(method, path)
        if path == "/orgs/{org_id}/reuse":
            body = {**body, "case_id": OWN_CASE.get(who, N + 3)}
        return caller.http.request(method.upper(), apikit.PREFIX + url, headers=world[who].get("headers"), params=QUERY.get((method, path)),
                                   **({} if body is None else {"json": body}))
    finally:
        caller.close()


def expected(auth: dict) -> tuple[set[str], set[str]]:
    """(허용되는 사람들, 자원 주인이 아니라 404 를 받는 사람들)."""
    people = {"owner", "operator", "stranger", "member", "admin", "other_admin"}
    allowed, hidden = set(), set()
    if "session" in auth["principal"]:
        allowed = {"any": people, "operator": {"operator"}, "org_admin": {"admin"},
                   "org_member": {"admin", "member"}}[auth["role"]]
        if auth["owner"] != "none":
            allowed, hidden = {"owner"}, allowed - {"owner"}
    if "agent" in auth["principal"]:
        (hidden if auth["owner"] != "none" else allowed).add("agent_stranger")
        allowed = allowed | {"agent"}
    for machine in ("ci", "device"):
        if machine in auth["principal"]:
            allowed = allowed | {machine}
    return allowed, hidden


# 자원 번호가 주소에 없어 '내 것만 보이는 목록'인 조작. 남에게도 열리고 내용만 다르다
def is_list(path: str) -> bool:
    return "{" not in path


@pytest.mark.parametrize("method, path", TARGETS, ids=[f"{m} {p}" for m, p in TARGETS])
def test_x_auth(world, method, path):
    auth = apikit.operations()[method, path]["x-auth"]
    if auth["principal"] == ["none"]:
        for who in ("nobody", "owner"):
            assert ask(world, who, method, path).status_code != 403
        return
    allowed, hidden = expected(auth)
    if is_list(path):
        allowed, hidden = allowed | hidden, set()
    got = {who: ask(world, who, method, path) for who in world}
    for who, r in got.items():
        if who in hidden:
            assert r.status_code == 404, (who, r.status_code, r.text)
        elif who in allowed:
            assert r.status_code not in (401, 403, 404) and r.status_code < 500 or \
                (r.status_code == 503 and path in ("/judge/check", "/agent/rank")), (who, r.status_code, r.text)
        else:
            assert r.status_code in (401, 403), (who, r.status_code, r.text)
    assert got["nobody"].status_code == 401
    if hidden:  # 남의 번호와 없는 번호가 같은 응답
        name = next(n for n in ("setup_id", "trial_id", "token_id", "case_id", "candidate_id", "concept_id", "event_id", "map_id")
                    if "{" + n + "}" in path)
        missing = ask(world, min(hidden), method, path, **{name: MISSING})
        assert (missing.status_code, missing.content) == (404, got[min(hidden)].content)


def test_x_auth_when_ci_token(world, monkeypatch):
    """x-auth.when: body.kind = ci 면 운영자만."""
    monkeypatch.setitem(BODY, ("post", "/agent/tokens"), {"label": "시험", "kind": "ci"})
    got = {who: ask(world, who, "post", "/agent/tokens").status_code for who in ("owner", "admin", "operator")}
    assert got == {"owner": 403, "admin": 403, "operator": 201}


def test_every_when_has_a_test():
    """계약에 when 이 더해지면 위처럼 시험도 더한다."""
    assert [p for (_, p), op in apikit.operations().items() if "when" in op["x-auth"]] == ["/agent/tokens"]


AUDITED = [t for t in TARGETS if "x-audit" in apikit.operations()[t]]


@pytest.mark.parametrize("method, path", AUDITED, ids=[f"{m} {p}" for m, p in AUDITED])
def test_x_audit(world, demo, monkeypatch, method, path):
    """관리자 조작마다 계약에 적힌 표에 한 줄(행위자·시각)이 는다(quickstart Q10, SC-011)."""
    op = apikit.operations()[method, path]
    table = op["x-audit"].split(":")[0]
    who = {"operator": "operator", "org_admin": "admin", "any": "owner"}[op["x-auth"]["role"]]
    key = {"admin_audit": "audit_id", "ops_action": "action_id", "watch_practice": "practice_no"}[table]

    def rows():
        with demo.read() as t:
            return {r[key]: r for r in t.all(f"SELECT * FROM {table}")}

    if path == "/ops/models/realign":  # 앞 판이 답하고 있을 때만 맞출 것이 있다
        with demo.tx() as t:
            for n in (1001, 1002):
                t.insert("engine_version", engine_version_id=n, kind="judge_model", version_label=f"judge@{n}", status="promoted", irreversible=False, created_at=demo.now())
                release.act(t, n, "promote", None, json.dumps({"mlflow_alias_version": "1"}))
            release.set_champion(t, "judge_model", 1002)
            release._free(t)  # 다른 조작들을 위해 world 가 쥐어 둔 배포 잠금
        monkeypatch.setattr(judge_client, "health", lambda: {"version": "1001"})
        monkeypatch.setattr(mlflow.Registry, "set_champion", lambda self, version: None)
    if path == "/ops/drift/practice":  # 학습 데이터의 표와 판정 모델은 test_practice.py 가 본다
        with demo.tx() as t:
            t.insert("engine_version", engine_version_id=1003, kind="judge_model", version_label="judge@1003", status="promoted", irreversible=False, created_at=demo.now())
            release.set_champion(t, "judge_model", 1003)
            release._free(t)
        monkeypatch.setattr(practice, "pick", lambda db, kind: [("목적", [{"name": "후보", "kind": "package"}])])
        monkeypatch.setattr(judge_client, "rank_by", lambda purpose, candidates, kind: ([{"index": 0, "confidence": 0.5}], None))
    before = rows()
    r = ask(world, who, method, path)
    assert r.status_code < 300, r.text
    after = rows()
    new = [after[n] for n in after.keys() - before.keys()]
    assert len(new) == 1 and new[0]["actor_user_id"] == {"operator": OPERATOR, "admin": ADMIN, "owner": OWNER}[who]
    assert new[0]["acted_at"] and new[0]["action_kind"] in op["x-audit"]


def test_guard_covers_a_route_that_forgot_its_role(world, monkeypatch):
    """새 조작이 역할 확인을 빠뜨려도 주소만으로 막힌다."""
    from fogmap_web.api import ops
    monkeypatch.setattr(ops.router, "routes", list(ops.router.routes))
    ops.router.add_api_route("/ops/__probe", lambda: "ok")
    ops.router.add_api_route("/ops/pipeline/__probe", lambda: "ok")
    ops.router.add_api_route("/agent/cases/__probe", lambda: "ok")
    app = create_app()
    for path, right in (("/ops/__probe", {"operator"}), ("/ops/pipeline/__probe", {"ci"}),
                        ("/agent/cases/__probe", {"agent", "agent_stranger"})):
        assert {w for w in world if ask(world, w, "get", path, app).status_code == 200} == right
