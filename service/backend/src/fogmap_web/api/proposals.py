"""고정된 셋업의 갱신 제안 받아들이기 (UC_05)."""
from fastapi import APIRouter, Depends

from ..auth.policy import Principal, owned, require
from ..db import read
from ..modules.m10_setups import proposals
from .setups import get_setup

router = APIRouter()


@router.post("/setups/{setup_id}/proposals/{proposal_id}/accept")
def accept(setup_id: int, proposal_id: int, me: Principal = Depends(require("session"))) -> dict:
    with read() as db:
        owned(db, me, "setup", setup_id)
    return get_setup(proposals.accept(setup_id, proposal_id, me.user_id), me)
