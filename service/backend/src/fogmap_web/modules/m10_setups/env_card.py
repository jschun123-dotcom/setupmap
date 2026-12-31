"""내 환경 카드 (M10, FR-005·060). 셋업을 구성할 때 지킬 조건이다.

이미 셋업이 쓴 카드는 고치지 않고 새 줄을 쓴다. 그래서 앞 셋업이 무엇에 맞춘 것인지가 남는다. 지금 카드 = 마지막에 쓴 줄
(시연 자료는 번호가 커서 번호로는 가리지 못한다).
"""
import re

from ...api.errors import NotFound
from ...db import Db, now

UNSET = "정하지 않음"  # 카드를 쓰기 전에 셋업을 구성한 사람의 언어 칸
FIELDS = ("language", "framework", "dependencies")
# 언어 이름 → 그 언어의 꾸러미 저장소. None 은 우리가 아직 다루지 않는 저장소
LANGUAGES = {
    "pypi": r"python|파이썬", "npm": r"javascript|typescript|node(\.?js)?|js|ts|자바스크립트|타입스크립트",
    None: r"java|kotlin|go|golang|rust|ruby|php|swift|scala|dart|r|c|c\+\+|c#|\.net|자바|코틀린|러스트|루비|스위프트",
}


def latest(db: Db, user_id: int) -> dict | None:
    return db.one("SELECT * FROM env_card WHERE user_id = %s ORDER BY updated_at DESC, env_card_id DESC LIMIT 1", user_id)


def view(db: Db, user_id: int) -> dict:
    card = latest(db, user_id)
    if card is None or card["language"] == UNSET:
        raise NotFound("아직 내 도구를 적지 않았습니다.")
    return {f: card[f] for f in FIELDS}


def save(db: Db, user_id: int, values: dict[str, str | None]) -> dict:
    card = latest(db, user_id)
    if card and all(card[f] == values[f] for f in FIELDS):
        return values
    if card is None or db.scalar("SELECT COUNT(*) FROM setup_version WHERE env_card_id = %s", card["env_card_id"]):
        _insert(db, user_id, values)
    else:
        db.run("UPDATE env_card SET language = %s, framework = %s, dependencies = %s, updated_at = %s "
               "WHERE env_card_id = %s AND user_id = %s", *(values[f] for f in FIELDS), now(), card["env_card_id"], user_id)
    return values


def ensure(db: Db, user_id: int) -> dict:
    """셋업 줄은 카드 번호가 꼭 있어야 한다. 아직 안 썼으면 '정하지 않음' 한 장."""
    if latest(db, user_id) is None:
        _insert(db, user_id, {"language": UNSET, "framework": None, "dependencies": None})
    return latest(db, user_id)


def _insert(db: Db, user_id: int, values: dict[str, str | None]) -> None:
    db.insert("env_card", env_card_id=db.next_id("env_card"), user_id=user_id, updated_at=now(),
              **{f: values[f] for f in FIELDS})


def misfit(language: str, registry: str | None) -> str | None:
    """꾸러미의 언어가 카드와 다르면 그 까닭. 카드의 언어를 알아보지 못하면 판단하지 않는다."""
    words = re.sub(r"[\d.]+(?=$|[\s,/·])", " ", language.lower())
    mine = {r for r, names in LANGUAGES.items() if re.search(rf"(?<![\w+#.])(?:{names})(?![\w+#])", words)}
    if registry is None or not mine or registry in mine:
        return None
    return f"내 도구의 언어({language})와 맞지 않음."
