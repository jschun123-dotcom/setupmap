"""조사 전에 한 번 묻는 수준: 어느 정도로 만들고 싶은가 (M02, 결정 078, 079). 무엇을 빼지 않고 고르는 차례만 바꾼다.

줄이 없으면 수준을 묻기 전의 조사이거나 에이전트가 정하지 않은 조사다. 그때는 지시문도 차례도 예전 그대로다.
지시문에는 한 문장만 붙인다. 엔진 판의 지시문은 판마다 굳어 있어, 어느 판에서나 같게 웹이 뒤에 붙인다.
"""
from typing import Literal

from ...db import Db, now
from ...integrations.engine_recipe import Recipe

Level = Literal["light", "service", "expert"]
DEFAULT: Level = "light"  # 대상이 그 분야를 모르는 사람이라. 틀려도 차례만 바뀐다
NOT_CHOSEN = "수준을 정하지 않음"
TEXT: dict[Level, str] = {"light": "가볍게 체험이나 발표용", "service": "실제로 쓸 서비스", "expert": "전문가나 연구 수준"}

PLACES: dict[Level, str] = {
    "light": "이 사람은 가볍게 체험하거나 발표하려 한다. 바로 돌려 볼 수 있는 예제와 이미 학습된 모델이 있는 곳을 먼저 고른다.",
    "service": "이 사람은 실제로 쓸 서비스를 만들려 한다. 꾸준히 관리되고 쓰는 조건이 분명한 것이 있는 곳을 먼저 고른다.",
    "expert": "이 사람은 전문가나 연구 수준으로 만들려 한다. 논문과 기준 자료가 있는 곳을 먼저 고른다."}
PICKS: dict[Level, str] = {
    "light": "쓸모가 비슷하면 바로 되는 예제와 학습된 모델을 먼저 고른다. 어렵다고 쓸모없다고 하지는 않는다.",
    "service": "쓸모가 비슷하면 꾸준히 관리되고 쓰는 조건이 분명한 것을 먼저 고른다. 그 밖의 것을 쓸모없다고 하지는 않는다.",
    "expert": "쓸모가 비슷하면 논문이나 기준 자료로 점수를 공개한 것을 먼저 고른다. 어렵거나 큰 것도 고른다."}


def choose(db: Db, case_id: int, level: Level, source: Literal["human", "guess"]) -> None:
    db.run("DELETE FROM case_level WHERE case_id = %s", case_id)
    db.insert("case_level", case_id=case_id, level=level, source=source, chosen_at=now())


def of_case(db: Db, case_id: int) -> dict | None:
    """{level, source} 또는 None."""
    return db.one("SELECT level, source FROM case_level WHERE case_id = %s", case_id)


def tuned(recipe: Recipe, chosen: dict | None) -> Recipe:
    """볼 곳을 고르는 말과 후보를 고르는 말에 한 문장씩 붙인 것. 쓸모를 하나씩 판정하는 말(judge_one)은 그대로 둔다."""
    if chosen is None:
        return recipe
    place, pick = (f"\n{said[chosen['level']]}" for said in (PLACES, PICKS))
    prompts = recipe.prompts.model_copy(update={"scope": recipe.prompts.scope + place, "judge": recipe.prompts.judge + pick})
    split = recipe.split and recipe.split.model_copy(update={
        "scope_slot": recipe.split.scope_slot + place, "judge_pick": recipe.split.judge_pick + pick,
        **({"scope_pick": recipe.split.scope_pick + place} if recipe.split.scope_pick else {})})
    return recipe.model_copy(update={"prompts": prompts, "split": split})
