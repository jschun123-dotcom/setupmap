"""내 도구(환경 카드, UC_05). 언제나 부른 사람의 것만 읽고 쓴다."""
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints, model_validator

from ..auth.policy import Principal, require
from ..db import read, tx
from ..integrations.sources import depfiles
from ..modules.m10_setups import card_reader, env_card

router = APIRouter()
person = require("session")


def _line(limit: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, max_length=limit)]


class CardIn(BaseModel):
    language: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    framework: _line(200) | None = None
    dependencies: _line(2000) | None = None


class DepFile(BaseModel):
    name: Annotated[str, StringConstraints(min_length=1, max_length=300)]
    text: Annotated[str, StringConstraints(max_length=depfiles.MAX_TEXT)]


class ReadIn(BaseModel):
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] | None = None
    files: list[DepFile] | None = Field(None, min_length=1, max_length=depfiles.MAX_FILES)

    @model_validator(mode="after")
    def one_of(self):
        if (self.url is None) == (self.files is None):
            raise ValueError("주소나 파일 가운데 하나만")
        return self


@router.post("/env-card/suggest")
def suggest_card(body: ReadIn, me: Principal = Depends(person)) -> dict:
    return card_reader.suggest(body.url, [(f.name, f.text) for f in body.files or []])


@router.get("/env-card")
def get_card(me: Principal = Depends(person)) -> dict:
    with read() as db:
        return env_card.view(db, me.user_id)


@router.put("/env-card")
def put_card(body: CardIn, me: Principal = Depends(person)) -> dict:
    with tx() as db:
        return env_card.save(db, me.user_id, {k: v or None for k, v in body.model_dump().items()})
