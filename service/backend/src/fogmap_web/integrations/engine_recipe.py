"""조사 엔진 판마다의 조사 방법: 지시문, 범위와 거르기 규칙, 모델 (결정 067, FR-090·093).

    recipe = engine_recipe.of(db, case["engine_version_id"])      조사 건이 시작할 때의 판의 것
판의 폴더에 든 fogmap/recipe.toml 을 읽는다. 이 파일이 생기기 전의 판은 recipe_base.toml(그때 웹 코드에 있던 값)을 쓴다.
그래서 판을 올리거나 되돌리면 조사 방법도 함께 바뀌고, 진행 중인 조사는 바뀌지 않는다.
작은 모델에게 나눠 묻는 법([split])은 조사 방법이 아니라 배포 설정으로 고른 모델에 딸린 것이라 웹의 recipe_small.toml 을 쓴다.
"""
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..db import Db
from . import engine_home

BASE = Path(__file__).with_name("recipe_base.toml")
SMALL = Path(__file__).with_name("recipe_small.toml")


class BadRecipe(RuntimeError):
    pass


class Prompts(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    clarify: str = Field(min_length=20)
    scope: str = Field(min_length=20)
    known: str = Field(min_length=20)
    search: str = Field(min_length=20)
    judge: str = Field(min_length=20)


class Card(BaseModel):
    """되물을 칸 하나의 쉬운 질문과 고를 수 있는 답."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    field: Literal["situation", "want", "outcome", "who_where", "scope_when", "have", "cannot"]
    question: str = Field(min_length=3, max_length=60)
    choices: tuple[Annotated[str, Field(min_length=1, max_length=40)], ...] = Field(min_length=2, max_length=5)


class Split(BaseModel):
    """나눠 묻는 길의 지시문. 판에 이 표가 없으면 웹의 것(SMALL)을 쓴다."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    per_slot: int = Field(ge=1, le=5)
    clarify_pick: str | None = Field(None, min_length=20)  # 있으면 질문을 지어내게 하지 않고 cards 에서 고르게 한다
    cards: tuple[Card, ...] = ()
    clarify_guess: str = Field(min_length=20)
    clarify_ask: str = Field(min_length=20)
    scope_plan: str = Field(min_length=20)
    scope_slot: str = Field(min_length=20)
    scope_pick: str | None = Field(None, min_length=20)  # 있으면 새 주소를 내게 하지 않고 확인해 둔 곳에서 번호로만 고르게 한다
    judge_one: str = Field(min_length=20)
    judge_pick: str = Field(min_length=20)

    @model_validator(mode="after")
    def one_card_each(self):
        """답이 어느 칸의 것인지 질문 글로 찾으므로(m02_cases/clarify.answer) 칸도 질문도 겹치면 안 된다."""
        if bool(self.clarify_pick) != bool(self.cards):
            raise ValueError("clarify_pick 과 cards 는 함께 있어야 함")
        if len({c.field for c in self.cards}) < len(self.cards) or len({c.question for c in self.cards}) < len(self.cards):
            raise ValueError("cards 의 칸이나 질문이 겹침")
        return self


class Recipe(BaseModel):
    """모르는 칸은 거절한다. 오타가 조용히 옛 값으로 도는 것을 막는다. 한도는 한 조사가 끝없이 커지지 않게 둔 것이다."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_questions: int = Field(ge=0, le=5)  # FR-012 가 한 차례 5개까지로 정함
    found_per_search: int = Field(ge=1, le=20)
    open_per_slot: int = Field(ge=1, le=20)
    read_tokens: int = Field(ge=0, le=8000)
    queries_papers: int = Field(ge=1, le=5)
    queries_code: int = Field(ge=1, le=5)
    models: dict[str, str] = {}
    prompts: Prompts
    split: Split | None = None


def of_label(version_label: str) -> Recipe:
    return _load(engine_home.folder(version_label))


def of(db: Db, engine_version_id: int) -> Recipe:
    return of_label(db.scalar("SELECT version_label FROM engine_version WHERE engine_version_id = %s", engine_version_id))


@lru_cache(maxsize=32)  # 판의 폴더는 이미지에 든 뒤로 바뀌지 않는다
def _load(home: Path) -> Recipe:
    path = home / "fogmap" / "recipe.toml"
    path = path if path.is_file() else BASE
    try:
        return Recipe.model_validate({**tomllib.loads(SMALL.read_text(encoding="utf-8")), **tomllib.loads(path.read_text(encoding="utf-8"))})
    except (tomllib.TOMLDecodeError, ValidationError) as e:
        raise BadRecipe(f"조사 방법 파일을 읽을 수 없음: {e}") from None
