"""못 본 곳의 재수집 요청 (M04, G3, FR-045). 수집 제한을 푸는 것은 수집기이고, 여기서는 요청만 남긴다."""
from ...api.errors import NotFound
from ...db import Db
from ..m17_gates import service as gates


def request(db: Db, event_id: int, user_id: int) -> dict:
    place = db.one("SELECT case_id, reason FROM v_unseen_place WHERE event_id = %s", event_id)
    if place is None:
        raise NotFound()
    target = ("G3", "research_event")
    gates.blocked(db, *target, [event_id], reason=place["reason"], case_id=place["case_id"])
    gates.request_release(db, *target, event_id, requested_by=user_id, reason="재수집 요청", case_id=place["case_id"])
    return {"event_id": event_id, "status": "release_requested"}
