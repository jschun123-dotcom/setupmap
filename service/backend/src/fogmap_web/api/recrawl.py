"""재수집 요청 (UC_02, G3)."""
from fastapi import APIRouter, Depends

from ..auth.policy import Principal, current_principal, own_case, owned
from ..db import tx
from ..modules.m04_collect import recrawl

router = APIRouter()


@router.post("/unseen/{event_id}/recrawl-request", status_code=202)
def request(event_id: int, me: Principal = Depends(current_principal)) -> dict:
    with tx() as db:
        own_case(db, me, owned(db, me, "event", event_id), lock=True)
        return recrawl.request(db, event_id, me.user_id)
