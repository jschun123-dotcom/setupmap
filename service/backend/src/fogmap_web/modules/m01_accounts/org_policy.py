"""조직 정책과 열람 요청 (M01, FR-073·074·075). 정책은 조직 관리자만 정하고, 열람은 서가의 주인만 허용한다."""
from typing import Literal, get_args

from ...api.errors import Conflict, Forbidden, Invalid, NotFound
from ...db import Db, now
from ..m17_gates import service as gates
from . import audit

Target = Literal["shelf", "env_card"]
Decision = Literal["granted", "rejected", "revoked"]


def save(db: Db, org_id: int, target: Target, viewer_scope: str, retention_days: int | None, actor_user_id: int) -> dict:
    """정책·이력·관리자 기록이 한 트랜잭션이다. 값이 그대로면 아무것도 적지 않는다.

    서가를 '본인만'으로 바꾸면 그때까지 허용한 열람을 모두 거둔다. 뒤에 새로 허용한 것은 다시 보인다."""
    new = {"viewer_scope": viewer_scope, "retention_days": retention_days}
    # 조직 줄을 잠가, 처음 저장하는 두 요청이 겹치지 않게 한다
    db.one("SELECT org_id FROM organization WHERE org_id = %s", org_id, lock=True)
    old = db.one("SELECT viewer_scope, retention_days FROM org_policy WHERE org_id = %s AND target_kind = %s", org_id, target)
    if old != new:
        if target == "shelf" and viewer_scope == "self" and (old is None or old["viewer_scope"] != "self"):
            # 요청 줄, 관문 기록, 관리자 기록의 차례로 잠근다. decide 와 차례가 같아야 서로 기다리다 막히지 않는다
            for r in db.all("SELECT request_id FROM shelf_access_request WHERE org_id = %s AND status = 'granted' ORDER BY request_id",
                            org_id, lock=True):
                _revoke(db, r["request_id"], actor_user_id)
        if old is None:
            db.insert("org_policy", org_id=org_id, target_kind=target, **new, updated_by=actor_user_id, updated_at=now())
        else:
            db.run("UPDATE org_policy SET viewer_scope = %s, retention_days = %s, updated_by = %s, updated_at = %s "
                   "WHERE org_id = %s AND target_kind = %s", viewer_scope, retention_days, actor_user_id, now(), org_id, target)
        db.insert("org_policy_history", hist_id=db.next_id("org_policy_history"), org_id=org_id, target_kind=target,
                  before_viewer=old and old["viewer_scope"], before_retention=old and old["retention_days"],
                  after_viewer=viewer_scope, after_retention=retention_days, changed_by=actor_user_id, changed_at=now())
        audit.record(db, actor_user_id, "policy_set", "org_policy", f"{org_id}/{target}", before=old and _text(old), after=_text(new))
    return {"org_id": org_id, "target_kind": target, **new}


def _text(p: dict) -> str:
    return f"viewer={p['viewer_scope']} retention_days={p['retention_days']}"


def current(db: Db, org_id: int) -> list[dict]:
    """대상마다 한 줄. 아직 정하지 않은 대상도 null 로 보인다(없는 정책과 받지 못한 정책이 헷갈리지 않게)."""
    saved = {r["target_kind"]: r for r in db.all("SELECT target_kind, viewer_scope, retention_days FROM org_policy WHERE org_id = %s", org_id)}
    return [saved.get(kind, {"target_kind": kind, "viewer_scope": None, "retention_days": None}) for kind in get_args(Target)]


def history(db: Db, org_id: int) -> list[dict]:
    return db.all("SELECT h.hist_id, h.target_kind, h.before_viewer, h.before_retention, h.after_viewer, h.after_retention, "
                  "m.masked_name AS changed_by_name, h.changed_at FROM org_policy_history h "
                  "JOIN v_user_masked m ON m.user_id = h.changed_by WHERE h.org_id = %s ORDER BY h.changed_at DESC, h.hist_id DESC", org_id)


# --- 열람 요청 --------------------------------------------------------------

def requests(db: Db, org_id: int, me: int, *, mine: bool = False) -> list[dict]:
    """관리자가 보는 조직의 목록. mine 이면 서가의 주인이 보는, 자기 서가에 걸린 것만."""
    rows = db.all("SELECT r.request_id, r.requester_id, r.owner_id, a.masked_name AS requester_name, b.masked_name AS owner_name, r.status, r.decided_by, "
                  "r.requested_at, r.decided_at, EXISTS (SELECT 1 FROM gate_event g WHERE g.gate_id = 'G7' AND g.target_table = 'shelf_access_request' "
                  "AND g.target_id = r.request_id AND g.status = 'blocked') AS closed "
                  "FROM shelf_access_request r JOIN v_user_masked a ON a.user_id = r.requester_id "
                  "JOIN v_user_masked b ON b.user_id = r.owner_id WHERE r.org_id = %s " + ("AND r.owner_id = %s " if mine else "") +
                  "ORDER BY CASE WHEN r.status = 'pending' THEN 0 ELSE 1 END, r.requested_at DESC, r.request_id DESC",
                  org_id, *([me] if mine else []))
    for r in rows:
        requester, owner, decider = r.pop("requester_id"), r.pop("owner_id"), r.pop("decided_by")
        if r.pop("closed") and r["status"] == "rejected":
            r["status"] = "revoked"
        if mine:
            r["self_granted"] = r["status"] == "granted" and requester == decider
        else:
            r["can_grant"], r["can_reject"] = owner == me, me in (owner, requester)
    return rows


def ask(db: Db, org_id: int, requester_id: int, owner_id: int) -> dict:
    """이미 기다리는 요청이 있으면 그것을 돌려준다. 거절된 뒤에는 다시 물을 수 있다."""
    if requester_id == owner_id:
        raise Invalid({"body.owner_id": "내 서가입니다"})
    if db.one("SELECT 1 AS x FROM org_member WHERE org_id = %s AND user_id = %s", org_id, owner_id) is None:
        raise NotFound()
    request_id = db.next_id("shelf_access_request")  # 이 줄을 쥔 동안 같은 요청이 겹쳐 들어오지 않는다
    last = db.one("SELECT request_id, status FROM shelf_access_request WHERE org_id = %s AND requester_id = %s AND owner_id = %s "
                  "ORDER BY requested_at DESC, request_id DESC LIMIT 1", org_id, requester_id, owner_id)
    if last and last["status"] == "granted":
        raise Conflict("이미 허용된 서가입니다. 그래도 가려져 있으면 보관 기간이 지난 것입니다.")
    if last and last["status"] == "pending":
        return last
    db.insert("shelf_access_request", request_id=request_id, org_id=org_id, requester_id=requester_id, owner_id=owner_id,
              status="pending", requested_at=now())
    gates.request_release(db, "G7", "shelf_access_request", request_id, requested_by=requester_id, reason="서가 열람 요청")
    return {"request_id": request_id, "status": "pending"}


def decide(db: Db, org_id: int, request_id: int, decision: Decision, actor_user_id: int, *, admin: bool) -> dict:
    """허용과 거절은 서가의 주인만, 거두기는 주인과 조직 관리자(admin)가 한다. 관리자는 자기가 낸 요청을 거절해 물릴 수 있다. 허용은 권한만 연다.
    보관 기간이 지난 서가는 허용해도 가려진다(판정은 v_shelf_visibility_live)."""
    row = db.one("SELECT requester_id, owner_id, status FROM shelf_access_request WHERE request_id = %s AND org_id = %s",
                 request_id, org_id, lock=True)
    if not admin and (row is None or row["owner_id"] != actor_user_id):
        raise Forbidden()  # 없는 번호도 같은 답. 요청이 있는지 알리지 않는다
    if row is None:
        raise NotFound()
    if decision == "revoked":
        if row["status"] != "granted":
            raise Conflict("허용한 열람이 아니라 거둘 수 없습니다.")
        _revoke(db, request_id, actor_user_id)
        return {"request_id": request_id, "status": decision}
    if row["owner_id"] != actor_user_id and (decision == "granted" or row["requester_id"] != actor_user_id):
        raise Forbidden("서가의 주인만 허용하거나 거절할 수 있습니다.")
    if row["status"] != "pending":
        raise Conflict("이미 처리한 요청입니다.")
    db.run("UPDATE shelf_access_request SET status = %s, decided_by = %s, decided_at = %s WHERE request_id = %s",
           decision, actor_user_id, now(), request_id)
    if decision == "granted":
        gates.release(db, "G7", "shelf_access_request", [request_id], kind="other", released_by=actor_user_id, reason="열람 허용")
    audit.record(db, actor_user_id, "access_decide", "shelf_access_request", request_id, before="pending", after=decision)
    return {"request_id": request_id, "status": decision}


def _revoke(db: Db, request_id: int, actor_user_id: int) -> None:
    """허용을 거둔다. 표의 상태는 셋뿐이라 rejected 로 두고, 거절과는 G7 의 blocked 기록으로 가른다(requests)."""
    db.run("UPDATE shelf_access_request SET status = 'rejected', decided_by = %s, decided_at = %s WHERE request_id = %s",
           actor_user_id, now(), request_id)
    gates.blocked(db, "G7", "shelf_access_request", [request_id], reason="열람 허용을 거둠")
    audit.record(db, actor_user_id, "access_decide", "shelf_access_request", request_id, before="granted", after="revoked")
