"""조직과 구성원 (M01, FR-004·008). 만들기·가입·관리자 지정·탈퇴는 운영자만 한다."""
from typing import Literal

from ...api.errors import Conflict, NotFound
from ...db import Db
from . import audit, guest

MemberRole = Literal["member", "admin", "none"]


def everyone(db: Db) -> list[dict]:
    """운영자가 구성원을 넣을 조직을 고르는 목록."""
    return db.all("SELECT o.org_id, o.org_name, (SELECT COUNT(*) FROM org_member m WHERE m.org_id = o.org_id) AS member_count "
                  "FROM organization o ORDER BY o.org_id")


def create(db: Db, org_name: str, actor_user_id: int) -> dict:
    org_id = db.next_id("organization")
    db.insert("organization", org_id=org_id, org_name=org_name)
    audit.record(db, actor_user_id, "org_create", "organization", org_id, after=org_name)
    return {"org_id": org_id, "org_name": org_name}


def set_member(db: Db, org_id: int, user_id: int, role: MemberRole, actor_user_id: int) -> dict:
    """가입·역할 바꾸기·탈퇴(none). 이미 그 상태면 바꾸지도 적지도 않는다."""
    if db.one("SELECT org_id FROM organization WHERE org_id = %s", org_id, lock=True) is None or \
            db.one("SELECT user_id FROM app_user WHERE user_id = %s", user_id) is None:
        raise NotFound()
    if role != "none" and guest.is_guest(db, user_id):
        raise Conflict("공개 체험 계정은 조직에 넣을 수 없습니다. 조직 서가가 누구에게나 보이게 됩니다.")
    before = db.scalar("SELECT member_role FROM org_member WHERE org_id = %s AND user_id = %s", org_id, user_id)
    result = {"org_id": org_id, "user_id": user_id, "member_role": role}
    if (before or "none") == role:
        return result
    if before is None:
        db.insert("org_member", org_id=org_id, user_id=user_id, member_role=role)
        action = "org_join"
    elif role == "none":
        # 빈 곳 의뢰 기록이 구성원 줄을 가리킨다(기준 DDL fk_ogr_member). 기록을 지우지 않으려면 뺄 수 없다
        if db.one("SELECT 1 AS x FROM org_gap_request WHERE org_id = %s AND member_id = %s LIMIT 1", org_id, user_id):
            raise Conflict("이 조직에서 맡긴 조사 기록이 있어 뺄 수 없습니다. 관리자였다면 구성원으로 바꿔 주세요.")
        db.run("DELETE FROM org_member WHERE org_id = %s AND user_id = %s", org_id, user_id)
        action = "org_leave"
    else:
        db.run("UPDATE org_member SET member_role = %s WHERE org_id = %s AND user_id = %s", role, org_id, user_id)
        action = "org_role_set"
    audit.record(db, actor_user_id, action, "org_member", f"{org_id}/{user_id}", before=before, after=role)
    return result
