"""프로젝트의 종류: 무엇을 만드나 (M02, 결정 099). 수준(level.py)과 따로다. 자리를 끄지 않고, 보통 필요 없는 자리를 권하기만 한다.

짐작은 낱말 규칙(kind_words.py)으로 한다. 언어 모델에 묻지 않는다(결정 110). 사람이 고르면 그 값이 앞서고, 고른 것이 없다고(빈 목록) 하면 짐작도 적지 않는다.
조사하는 AI에게 종류를 말하지는 않는다. 다만 끼우는 부품과 명령줄 도구에는 그 종류에서만 찾는 자리가 더 있다(결정 138, m03_scope/slots.py for_kinds).
줄이 없으면 짐작하지 못했거나 이 기능보다 먼저 만든 조사다. 그때는 아무것도 권하지 않는다. 이름은 DB 의 project_type 에 있다.
"""
from collections.abc import Iterable, Mapping
from typing import Literal, get_args

from ...db import Db
from . import kind_words

Type = Literal["web", "desktop", "mobile", "library", "research", "data", "cli", "plugin", "server", "notebook"]
TYPES: tuple[str, ...] = get_args(Type)


def guessed(given: Mapping[str, str | None]) -> tuple[str, ...]:
    """사람이 적은 글에서만. 규칙을 잰 글과 가장 가까운 '무엇을 하고 싶은가'를 보고, 비었을 때만 상황과 바라는 모습을 본다."""
    said = {f: (given.get(f) or "").strip() for f in ("want", "situation", "outcome")}
    text = said["want"] or "\n".join(said[f] for f in ("situation", "outcome") if said[f])
    found = kind_words.guess(text)
    return (found,) if found else ()


def choose(db: Db, case_id: int, types: Iterable[str], source: Literal["human", "guess"]) -> None:
    db.run("DELETE FROM case_project_type WHERE case_id = %s", case_id)
    for t in dict.fromkeys(types):
        db.insert("case_project_type", case_id=case_id, type_key=t, source=source)
