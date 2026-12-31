"""조사 시험이 함께 쓰는 도구. 인터넷과 언어 모델은 가짜다."""
import json
from pathlib import Path

from fogmap_web.modules.m02_cases.clarify import FIELDS

COMPARE = json.loads((Path(__file__).parents[1] / "fixtures/compare/names.json").read_text(encoding="utf-8"))
FULL = {f: "자세히 적음" for f in FIELDS} | {"want": "화분에 물 줄 날 알리기", "research_mode": "all"}


def start(client, *numbers):
    """범위안에서 고른 항목(처음에는 논문 자리 하나, 저장소 자리 하나)만 남기고 승인한 조사 건."""
    n = client.post("/cases", FULL).json()["case_id"]
    items = client.get(f"/cases/{n}/scope").json()["items"]
    client.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i["item_no"] in (numbers or (3, 9))}
                                                for i in items]})
    assert client.post(f"/cases/{n}/scope/approve").status_code == 200
    return n


def run(loop, limit=200):
    """할 일이 없을 때까지 돌린 횟수."""
    for n in range(limit):
        if not loop.run_once():
            return n
    raise AssertionError("끝나지 않음")


def rows(db, sql, *args):
    with db.read() as r:
        return r.all(sql, *args)


def every_row(db):
    """{표 이름: 모든 줄}. 두 DB 모두 이 시험이 쓰는 표를 빠짐없이. MariaDB 는 여럿이 쓰는 DB 라 지금 DB 의, 이 시험의 접두사가 붙은 표만."""
    with db.read() as r:
        if r.kind == "sqlite":
            prefix, found = "", r.all("SELECT name FROM sqlite_master WHERE type = 'table'")
        else:
            prefix = r.database.rename("research_event").removesuffix("research_event")
            found = r.all("SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE() "
                          "AND table_type = 'BASE TABLE' AND LEFT(table_name, CHAR_LENGTH(%s)) = %s", prefix, prefix)
        names = [next(iter(t.values())) for t in found]
        return {name.removeprefix(prefix): r.all(f"SELECT * FROM {name}") for name in names}


def one(db, sql, *args):
    with db.read() as r:
        return r.scalar(sql, *args)
