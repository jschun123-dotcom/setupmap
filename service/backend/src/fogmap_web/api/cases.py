"""구상과 범위안 (UC_01). 규칙은 modules/m02_cases 에 있다."""
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, StringConstraints, field_validator, model_validator
from pydantic import Field as Limit

from ..auth import tour
from ..auth.policy import Principal, require
from ..db import read
from ..modules.m02_cases import project_type, service, summary, timing
from ..modules.m02_cases.clarify import Field
from ..modules.m02_cases.example import MAX_EXAMPLES
from ..modules.m02_cases.level import Level
from ..modules.m02_cases.project_type import TYPES, Type
from ..modules.m03_scope.draft import clean_link
from ..modules.m03_scope.known import Mode

router = APIRouter()
person = require("session")

Line = Annotated[str, StringConstraints(max_length=1000)]
Said = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Types = Annotated[list[Type], Limit(max_length=len(TYPES))]


class IdeaIn(BaseModel):
    situation: Line | None = None
    want: Line | None = None
    outcome: Line | None = None
    who_where: Line | None = None
    scope_when: Line | None = None
    have: Line | None = None
    cannot: Line | None = None
    form_opened_at: datetime | None = None
    research_mode: Mode | None = None
    level: Level | None = None
    project_types: Types | None = None
    examples: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]] | None = None

    @field_validator("examples")
    @classmethod
    def real_addresses(cls, urls):
        if urls and (len(urls) > MAX_EXAMPLES or any(clean_link(u) is None for u in urls)):
            raise ValueError("http(s) 주소 셋까지")
        return urls


class InputIn(BaseModel):
    value: Said


class LevelIn(BaseModel):
    level: Level


class GuessIn(BaseModel):
    want: Line | None = None
    situation: Line | None = None
    outcome: Line | None = None


class ProjectTypesIn(BaseModel):
    types: list[Type] = Limit(min_length=1, max_length=len(TYPES))


class AnswerIn(BaseModel):
    accept_suggested: Literal[True] | None = None
    answer: Said | None = None

    @model_validator(mode="after")
    def one_of(self):
        if (self.accept_suggested is None) == (self.answer is None):
            raise ValueError("추천 답을 받거나 직접 답하거나 하나만")
        return self


class ItemIn(BaseModel):
    item_no: int
    included: bool
    site_name: Annotated[str, StringConstraints(max_length=300)] | None = None
    link_url: Annotated[str, StringConstraints(max_length=2000)] | None = None
    look_for: Line | None = None


class ScopeIn(BaseModel):
    items: Annotated[list[ItemIn], "고칠 항목"]

    @model_validator(mode="after")
    def some(self):
        if not 1 <= len(self.items) <= 200:
            raise ValueError("고칠 항목이 있어야 함")
        return self


@router.get("/cases")
def list_cases(me: Principal = Depends(person)) -> list[dict]:
    with read() as db:
        rows = summary.of_owner(db, me.user_id)
    return tour.only_examples(rows, "case_id") if me.kind == "tour" else rows


@router.post("/cases", status_code=201)
def create_case(body: IdeaIn, me: Principal = Depends(person)) -> dict:
    return _detail(service.create(me.user_id, body.model_dump(exclude={"form_opened_at", "research_mode", "examples", "level", "project_types"}), research_mode=body.research_mode, wanted_level=body.level,
                                  examples=body.examples or [], wanted_types=body.project_types,
                                  link=lambda db, n: timing.opened(db, n, body.form_opened_at)), me)


@router.post("/project-types/guess")
def guess_types(body: GuessIn, _: Principal = Depends(person)) -> dict:
    """적는 글이 주소와 기록에 남지 않게 POST 다. 아무것도 저장하지 않고 언어 모델도 부르지 않는다."""
    return {"types": project_type.guessed(body.model_dump())}


@router.get("/cases/{case_id}")
def get_case(case_id: int, me: Principal = Depends(person)) -> dict:
    return _detail(case_id, me)


@router.put("/cases/{case_id}/inputs/{field}")
def put_input(case_id: int, field: Field, body: InputIn, me: Principal = Depends(person)) -> dict:
    return service.set_input(case_id, me.user_id, field, body.value)


@router.put("/cases/{case_id}/level")
def put_level(case_id: int, body: LevelIn, me: Principal = Depends(person)) -> dict:
    return service.set_level(case_id, me.user_id, body.level)


@router.put("/cases/{case_id}/project-types")
def put_project_types(case_id: int, body: ProjectTypesIn, me: Principal = Depends(person)) -> dict:
    return service.set_project_types(case_id, me.user_id, body.types)


@router.post("/cases/{case_id}/clarify/{question_id}")
def answer_question(case_id: int, question_id: int, body: AnswerIn, me: Principal = Depends(person)) -> dict:
    return service.answer(case_id, me.user_id, question_id, body.answer)


@router.get("/cases/{case_id}/scope")
def get_scope(case_id: int, me: Principal = Depends(person)) -> dict:
    return service.current_scope(case_id, me.user_id)


@router.patch("/cases/{case_id}/scope")
def edit_scope(case_id: int, body: ScopeIn, me: Principal = Depends(person)) -> dict:
    # 보내지 않은 칸은 그대로 두고, 빈 글로 보낸 칸은 비운다
    return service.edit_scope(case_id, me.user_id, [i.model_dump(exclude_unset=True) for i in body.items])


@router.post("/cases/{case_id}/scope/approve")
def approve_scope(case_id: int, me: Principal = Depends(person)) -> dict:
    return service.approve_scope(case_id, me.user_id)


def _detail(case_id: int, me: Principal) -> dict:
    with read() as db:
        return service.detail(db, service.mine(db, case_id, me.user_id))
