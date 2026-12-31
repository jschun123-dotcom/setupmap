"""소스에서 아키텍처의 사실만 꺼내는 계약(결정 096, 이슈 #432): 이름과 종류만, 위까지만, 후보로는 아직 올리지 않음."""
import json

import pytest
from test_inside_source import FILES, Web

from fogmap_web.integrations.sources import inside, source_arch
from fogmap_web.modules.m08_shelf import inside_use

COMPOSE = """
services:
  web: {build: ., depends_on: [db, cache], environment: {DB_PASSWORD: hunter2}}
  worker: {image: "me/worker:1", depends_on: {db: {condition: service_healthy}}}
  db: {image: "postgres:16"}
  cache: {image: "redis:7"}
"""


@pytest.mark.parametrize("path, text, want", [
    ("compose.yml", COMPOSE, {"arch:part:web", "arch:part:worker", "arch:part:db", "arch:part:cache", "arch:link:web>db", "arch:link:web>cache", "arch:link:worker>db", "arch:db:PostgreSQL", "arch:db:Redis"}),
    ("db/a.sql", 'CREATE TABLE IF NOT EXISTS "public"."users" (id int, secret_note text);\ncreate table orders (x int);\nCREATE TABLE tmp_x (a int);', {"arch:table:users", "arch:table:orders"}),
    ("schema.prisma", "model Post {\n  id Int\n}\n", {"arch:table:Post"}),
    ("a.proto", "service Finder {\n  rpc Find (Q) returns (A);\n}\nmessage Q {}", {"arch:api:Protocol Buffers", "arch:api:gRPC", "arch:part:Finder", "arch:call:Find"}),
    ("api/schema.graphql", "type Query {\n  me: User\n}", {"arch:api:GraphQL"}),
    ("openapi.yaml", "paths:\n  /users/{id}:\n    get: {summary: 긴 설명}\n    parameters: []\n", {"arch:api:OpenAPI", "arch:route:GET /users/{}"}),
    ("openapi.json", "{깨짐", {"arch:api:OpenAPI"}),
    ("app/main.py", '@app.get("/items/{item_id}")\ndef f(): ...\n@router.websocket("/live")\ndef g(): ...\n', {"arch:route:GET /items/{}", "arch:route:WS /live"}),
    ("app/flask_app.py", '@bp.route("/a/<int:n>", methods=["GET", "POST"])\ndef f(): ...\n@app.route("/b")\ndef g(): ...\n', {"arch:route:GET /a/{}", "arch:route:POST /a/{}", "arch:route:GET /b"}),
    ("shop/urls.py", 'urlpatterns = [\n    path("cart/<slug:s>/", view),\n]', {"arch:route:ANY /cart/{}"}),
    ("shop/models.py", "class Cart(models.Model):\n    x = 1\nclass Helper:\n    pass\n", {"arch:table:Cart"}),
    ("m.py", '__tablename__ = "notes"\nimport psycopg\n', {"arch:table:notes", "arch:db:PostgreSQL"}),
    ("server/index.js", 'app.get("/u/:id", h)\nconst k = require("kafkajs")\nmap.get("/not-a-route")\n', {"arch:route:GET /u/{}"}),
    ("A.java", '@GetMapping("/v1/x")\npublic X x() {}', {"arch:route:GET /v1/x"}),
    ("data/Sat.kt", '@Entity(tableName = "sats")\ndata class Sat(val id: Int)', {"arch:table:sats"}),
    ("database/migrations/1_users.php", "Schema::create('users', function ($t) {});", {"arch:table:users"}),
    ("page.tsx", "import MongoForm from '@/components/MongoForm';\nimport x from './mongo'", set()), ("a.py", "x = {'get': 1}\n", set()), ("compose.yaml", "services: [1, 2]", set()), ("compose.yaml", "services: {1: {image: x}, web: {depends_on: 3, links: db}, db: {depends_on: {web: {}}, links: null}}", {"arch:part:web", "arch:part:db", "arch:link:db>web"}), ("compose.yaml", "- a\n- b", set())])
def test_facts_from_one_file(path, text, want):
    assert source_arch.parts(path, text) == want


def test_facts_come_with_their_file_and_nothing_else():
    got = Web({**FILES, "compose.yml": COMPOSE, "db/a.sql": "CREATE TABLE users (password_hint text);", "src/web.py": '@app.get("/items")\ndef f(): ...\n'}).look()
    assert got["arch:table:users"] == "db/a.sql" and got["arch:route:GET /items"] == "src/web.py" and got["arch:link:web>db"] == "compose.yml"
    out = json.dumps(got)
    assert "hunter2" not in out and "password_hint" not in out


def test_templates_and_test_data_are_not_the_project():
    got = Web({**FILES, "extra/templates/db/compose.yml": COMPOSE, "db/testdata/a.sql": "CREATE TABLE users (a int);"}).look()
    assert not [k for k in got if k.startswith("arch:")]


def test_each_kind_has_a_limit():
    sql = "\n".join(f"CREATE TABLE t{n} (a int);" for n in range(200))
    got = Web({**FILES, "db/a.sql": sql}).look()
    assert sum(k.startswith("arch:table:") for k in got) == source_arch.MOST["table"]


def test_a_secret_in_a_route_is_left_out():
    hook = "T0A1b2C3" * 5
    got = Web({**FILES, "src/web.py": f'@app.post("/hook/{hook}")\ndef f(): ...\n'}).look()
    assert hook not in json.dumps(got)


class NoCandidates:
    def all(self, sql, *args):
        return []


@pytest.mark.parametrize("wanted, raised", [
    (set(range(1, 13)), {("U-Net", 2)}),                          # 옛 묶음 열둘: 아키텍처 자리가 없어 올리지 않는다
    (set(range(2, 16)), {("U-Net", 2), ("PostgreSQL", 13)}),      # 지금 묶음 열넷: 그 자리로 올린다
    (set(range(2, 16)) - {13}, {("U-Net", 2)}),                   # 자리가 있어도 범위안에서 안 보기로 했으면 올리지 않는다
])
def test_not_raised_as_candidates_until_there_is_a_slot(monkeypatch, wanted, raised):
    seen = {f"https://github.com/{o}/x": {inside.MARK: "", "arch:db:PostgreSQL": "compose.yml", "name:2:U-Net": "a.py"} for o in "abc"}
    monkeypatch.setattr(inside_use.project_use, "looked", lambda db, case_id: seen)
    monkeypatch.setattr(inside_use.project_use, "lines", lambda db, case_id: {})
    assert {(e["name"], e["slot_id"]) for e in inside_use.waiting(NoCandidates(), 7, lambda line: 1, wanted)} == raised


def test_the_same_forty_routes_are_kept_every_time():
    """한 파일에 위보다 많으면 어느 것이 남는지가 돌릴 때마다 달랐다."""
    got = Web({**FILES, "app/main.py": "".join(f'@app.get("/r{n:03}")\n' for n in range(90))}).look()
    assert [k for k in got if k.startswith("arch:route:")] == [f"arch:route:GET /r{n:03}" for n in range(source_arch.MOST["route"])]
