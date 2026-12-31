"""소스에서 아키텍처의 사실만 꺼낸다 (결정 096, 이슈 #432): 구성 요소, 서로의 이음, API 의 약속, DB 의 구조. 네트워크와 DB 를 모른다.

    parts(경로, 글) → {"arch:part:web", "arch:link:web>db", "arch:db:PostgreSQL", "arch:table:users", "arch:api:OpenAPI", "arch:route:GET /items", …}

이름과 종류까지만이다. 칸의 형, 설명 글, 그림, 코드의 표현은 옮기지 않는다.
arch: 는 아키텍처 자리(이슈 #439)가 생기기 전의 이름표다. 지금은 후보로 올리지 않고 들고만 있다(inside_use 는 name: 과 link: 만 본다).
"""
import re

import yaml

FILES = re.compile(r"(?:^|/)[^/]+\.(?:sql|prisma|proto|graphqls?|gql)$|(?:^|/)(?:openapi|swagger|asyncapi)[\w.-]*\.(?:ya?ml|json)$", re.I)
COMPOSE = re.compile(r"(?:^|/)(?:docker-)?compose[\w.-]*\.ya?ml$", re.I)
MOST = {"part": 20, "link": 30, "db": 6, "table": 40, "api": 8, "route": 40, "call": 40}  # 저장소 하나에서 종류마다. 시작값 [추론]
_NAME = re.compile(r"[A-Za-z_][\w.-]{0,59}")

# 이미지나 꾸러미의 이름이 말해 주는 것 → (종류, 이름)
_KNOWN = tuple((re.compile(like, re.I), kind, name) for like, kind, name in (
    (r"postgres|psycopg|asyncpg|postgis|timescale|^pg$", "db", "PostgreSQL"), (r"mysql|mariadb|pymysql", "db", "MySQL/MariaDB"), (r"mongo", "db", "MongoDB"), (r"sqlite|better-sqlite3|androidx\.room", "db", "SQLite"),
    (r"redis|valkey|keydb", "db", "Redis"), (r"elasticsearch|opensearch", "db", "Elasticsearch/OpenSearch"), (r"neo4j", "db", "Neo4j"), (r"duckdb", "db", "DuckDB"), (r"qdrant|milvus|weaviate|chromadb|pgvector", "db", "벡터 DB"),
    (r"influxdb", "db", "InfluxDB"), (r"cassandra", "db", "Cassandra"), (r"minio|seaweedfs", "db", "객체 저장소"),
    ))  # 메시지를 나르는 것(Kafka 등)은 재 보니 맞는 비율이 모자라 꺼내지 않는다(eval/inside/README.md)
_IMPORTED = re.compile(r"""^\s*(?:from\s+([A-Za-z_]\w*)[\w.]*\s+import|import\s+([A-Za-z_][\w.]*)|(?:import|export)\b[^'"\n]*from\s+['"]([^'"\n]+)['"])|\brequire\(\s*['"]([^'"\n]+)['"]\s*\)""", re.M)

_ROUTE = re.compile(r"""^[ \t]*@\w+(?:\.\w+)?\.(get|post|put|patch|delete|websocket)\(\s*["'](/[^"'\s]{0,80})["']""", re.M)
_FLASK = re.compile(r"""^[ \t]*@\w+(?:\.\w+)?\.route\(\s*["'](/[^"'\s]{0,80})["'](?:[^)\n]*methods\s*=\s*\[([^\]\n]*)\])?""", re.M)
_EXPRESS = re.compile(r"""\b(?:app|router|server|api)\.(get|post|put|patch|delete)\(\s*["'`](/[^"'`\s]{0,80})["'`]\s*,""")
_SPRING = re.compile(r"""@(Get|Post|Put|Patch|Delete)Mapping\(\s*(?:value\s*=\s*|path\s*=\s*)?["'](/[^"'\s]{0,80})["']""")
_LARAVEL = re.compile(r"""\bRoute::(get|post|put|patch|delete)\(\s*["'](/?[^"'\s]{0,80})["']""")
_DJANGO = re.compile(r"""^\s*(?:re_)?path\(\s*r?["']([^"'\s]{0,80})["']\s*,""", re.M)

_TABLE = re.compile(r"""\bCREATE\s+(?:UNLOGGED\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?((?:[`"\[]?\w+[`"\]]?\.)?[`"\[]?\w+[`"\]]?)\s*(?:\(|AS\b|$)""", re.I | re.M)
_DJANGO_MODEL = re.compile(r"^class\s+(\w+)\((?:[\w.]+,\s*)*models\.Model[,)]", re.M)
_ALCHEMY = re.compile(r"""__tablename__\s*=\s*["'](\w+)["']""")
_SQLMODEL = re.compile(r"^class\s+(\w+)\(SQLModel,\s*table\s*=\s*True", re.M)
_ORM_CREATE = re.compile(r"""\b(?:Schema::create\(\s*|create_table\s+:?|createTable\(\s*)["']?(\w+)["']?""")
_ROOM = re.compile(r"""@Entity\((?:[^()]*?tableName\s*=\s*"(\w+)")?[^)]*\)\s*(?:data\s+)?class\s+(\w+)""")
_DRIZZLE = re.compile(r"""\b(?:pg|mysql|sqlite)Table\(\s*["'](\w+)["']""")
_MONGOOSE = re.compile(r"""\bmongoose\.model(?:<[^>]*>)?\(\s*["'](\w+)["']""")
_PRISMA = re.compile(r"^model\s+(\w+)\s*\{", re.M)

_SERVICE = re.compile(r"^\s*service\s+(\w+)\s*\{", re.M)
_RPC = re.compile(r"^\s*rpc\s+(\w+)\s*\(", re.M)
_GRAPH = re.compile(r"^\s*(?:extend\s+)?type\s+(Query|Mutation|Subscription)\b", re.M)


def wants(path: str) -> bool:
    return bool(FILES.search(path) or COMPOSE.search(path) and not re.search(r"(?:^|/)templates?/", path))


def parts(path: str, text: str) -> set[str]:
    """한 파일에서 나온 사실들."""
    lower = path.lower()
    if COMPOSE.search(path):
        return _compose(text)
    if lower.endswith(".sql"):
        return _tables(_TABLE.findall(text))
    if lower.endswith(".prisma"):
        return _tables(_PRISMA.findall(text))
    if lower.endswith(".proto"):
        calls = {f"arch:call:{n}" for n in _RPC.findall(text)}
        return {"arch:api:Protocol Buffers"} | {f"arch:part:{n}" for n in _SERVICE.findall(text)} | calls | ({"arch:api:gRPC"} if calls else set())
    if re.search(r"\.(?:graphqls?|gql)$", lower):
        return {"arch:api:GraphQL"} if _GRAPH.search(text) else set()
    if FILES.search(path):
        return _openapi(lower, text)
    return _code(lower, text)


def _tables(names) -> set[str]:
    plain = (re.sub(r"[`\"\[\]]", "", n).rpartition(".")[2] for n in names)
    return {f"arch:table:{n}" for n in plain if _NAME.fullmatch(n) and not re.match(r"(?:tmp|temp|old|new|backup)_|sqlite_|\d", n, re.I)}


def _said(name: str) -> set[str]:
    return {f"arch:{kind}:{what}" for like, kind, what in _KNOWN if like.search(name)}


def _compose(text: str) -> set[str]:
    try:
        got = yaml.safe_load(text)
        services = got.get("services") if isinstance(got, dict) else None
    except (yaml.YAMLError, RecursionError, ValueError):
        return set()
    out: set[str] = set()
    names = {str(n): s for n, s in services.items() if _NAME.fullmatch(str(n))} if isinstance(services, dict) else {}
    for name, s in names.items():
        out.add(f"arch:part:{name}")
        if not isinstance(s, dict):
            continue
        out |= _said(str(s.get("image") or "").rpartition("/")[2].partition(":")[0])
        for key in ("depends_on", "links"):
            for other in s[key] if isinstance(s.get(key), (list, dict)) else ():
                if (other := str(other).partition(":")[0]) in names:
                    out.add(f"arch:link:{name}>{other}")
    return out


def _openapi(path: str, text: str) -> set[str]:
    kind = "AsyncAPI" if "asyncapi" in path else "OpenAPI"
    try:
        got = yaml.safe_load(text)  # JSON 도 읽는다
    except (yaml.YAMLError, RecursionError, ValueError):
        return {f"arch:api:{kind}"}
    routes = got.get("paths") if isinstance(got, dict) else None
    return {f"arch:api:{kind}"} | {_route(way, at) for at, ways in (routes if isinstance(routes, dict) else {}).items() if isinstance(ways, dict) for way in ways
                                   if str(way).lower() in ("get", "post", "put", "patch", "delete")}


def _route(way: str, path: str) -> str:
    """경로의 값 자리는 {} 로 통일한다: /users/<int:id>, /users/:id, /users/{id} 는 같은 약속이다."""
    path = "/" + re.sub(r"<[^>]*>|\{[^}]*\}|:\w+", "{}", str(path)).strip("/^$")
    return f"arch:route:{str(way).upper()} {path}"


def _code(path: str, text: str) -> set[str]:
    script = path.endswith((".js", ".ts", ".mjs", ".tsx", ".jsx"))  # 여기서는 import 뒤의 이름이 아니라 따옴표 안이 꾸러미다
    out = {k for names in _IMPORTED.findall(text) for n in (names[2:] if script else names) if n and not re.match(r"[.~]|@/", n) for k in _said(n)}
    if path.endswith(".py"):
        out |= {_route("WS" if way == "websocket" else way, at) for way, at in _ROUTE.findall(text)}
        out |= {_route(way, at) for at, ways in _FLASK.findall(text) for way in re.findall(r"[A-Z]+", ways) or ["GET"]}
        if path.endswith("urls.py"):
            out |= {_route("ANY", at) for at in _DJANGO.findall(text)}
        out |= _tables([*_DJANGO_MODEL.findall(text), *_ALCHEMY.findall(text), *_SQLMODEL.findall(text)])
    elif script:
        out |= {_route(way, at) for way, at in _EXPRESS.findall(text)} | _tables([*_DRIZZLE.findall(text), *_MONGOOSE.findall(text), *(_ORM_CREATE.findall(text) if "migration" in path else [])])
    elif path.endswith((".java", ".kt")):
        out |= {_route(way, at) for way, at in _SPRING.findall(text)} | _tables([a or b for a, b in _ROOM.findall(text)])
    elif path.endswith((".php", ".rb")):
        out |= {_route(way, at) for way, at in _LARAVEL.findall(text)}
        if "migrat" in path or path.endswith("schema.rb"):
            out |= _tables(_ORM_CREATE.findall(text))
    return out


def kept(found: dict[str, str]) -> dict[str, str]:
    """종류마다 위까지만. 처음 나온 것부터."""
    seen, out = dict.fromkeys(MOST, 0), {}
    for key, path in found.items():
        kind = key.split(":", 2)[1]
        if seen[kind] < MOST[kind]:
            seen[kind] += 1
            out[key] = path
    return out
