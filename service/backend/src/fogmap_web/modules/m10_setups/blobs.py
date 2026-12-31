"""만들어 낸 파일을 DB 에 둔다 (M10, data-model X34). 이름은 내용의 sha256 이라 같은 파일은 한 번만 남는다."""
import hashlib
import json

from ...db import Db, now


def put(db: Db, media_type: str, body: str) -> str:
    ref = hashlib.sha256(body.encode()).hexdigest()
    if db.scalar("SELECT COUNT(*) FROM file_blob WHERE ref = %s", ref) == 0:
        db.insert("file_blob", ref=ref, media_type=media_type, body=body, created_at=now())
    return ref


def get(db: Db, ref: str | None) -> str | None:
    return db.scalar("SELECT body FROM file_blob WHERE ref = %s", ref) if ref else None


def drop(db: Db, ref: str | None) -> None:
    db.run("DELETE FROM file_blob WHERE ref = %s", ref)


def fields(body: str | None) -> dict:
    """JSON 파일의 칸들. 시연 자료의 설계도처럼 JSON 이 아닌 글이면 빈 것."""
    try:
        found = json.loads(body or "{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}
