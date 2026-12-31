"""셋업 구성·검사·내려받기 (UC_05)."""
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from ..auth.policy import Principal, own_case, owned, require
from ..db import read, tx
from ..modules.m10_setups import bundle, compose, example, fits, proposals
from ..modules.m12_trials import service as trials

router = APIRouter()
person = require("session")


class SetupIn(BaseModel):
    base_setup_id: int | None = None


class Op(BaseModel):
    op: Literal["include", "exclude", "add", "replace"]
    candidate_id: int
    replace_with: int | None = None


class EditIn(BaseModel):
    ops: list[Op] = Field(min_length=1, max_length=200)


@router.post("/cases/{case_id}/setups", status_code=201)
def create_setup(case_id: int, body: SetupIn | None = None, me: Principal = Depends(person)) -> dict:
    with read() as db:
        own_case(db, me, case_id)
    setup_id = compose.create(me.user_id, case_id, body and body.base_setup_id)
    return get_setup(setup_id, me)


@router.get("/setups/{setup_id}")
def get_setup(setup_id: int, me: Principal = Depends(person)) -> dict:
    with read() as db:
        owned(db, me, "setup", setup_id)
        return {**compose.view(db, setup_id), "proposals": proposals.of_setup(db, setup_id)}


@router.patch("/setups/{setup_id}")
def edit_setup(setup_id: int, body: EditIn, me: Principal = Depends(person)) -> dict:
    with tx() as db:
        owned(db, me, "setup", setup_id)
        compose.edit(db, setup_id, [o.model_dump() for o in body.ops], me.user_id)
        return compose.view(db, setup_id)


@router.post("/setups/{setup_id}/download")
def download(setup_id: int, me: Principal = Depends(person)) -> Response:
    with read() as db:
        owned(db, me, "setup", setup_id)
        draft = compose.get(db, setup_id)["status"] == "draft"
        wanted = bundle.wanted(db, setup_id) if draft else {}
    if draft:  # 고정한 판의 파일은 바뀌지 않는다
        fits.look(wanted)  # 바깥에 묻는 일이라 표를 잠그기 전에. 막는 것은 bundle.freeze
        example.ensure(setup_id)
    with tx() as db:
        owned(db, me, "setup", setup_id)
        body = bundle.download(db, setup_id, me.user_id)
        trials.note_download(db, setup_id)
    return Response(body, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="fogmap-setup-{setup_id}.zip"'})
