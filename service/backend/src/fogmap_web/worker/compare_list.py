"""비교 목록 얻기 (FR-029·039, research R-11): 범위안과 후보를 보여 주지 않고 같은 과제를 따로 한 번 묻는다.
설정에 다른 모델이 있으면 그 모델들에게도 묻는다(integrations/llm/others.py).

근거로는 쓰지 않고 견주는 데만 쓴다. 비면 넷째 숫자는 "추정 불가"다.
"""
import logging

from pydantic import BaseModel

from ..integrations import llm
from ..integrations.llm.others import others
from ..modules.m04_collect.record import is_shut

log = logging.getLogger(__name__)
ALIAS = "비교 목록"  # 도구 이름은 가린다
INSTRUCTION = """inputs 에 적힌 것을 만들 때 쓸 만한 것(논문·자료·라이브러리·모델·도구·서비스)을 아는 대로 적는다.
실제로 있다고 확신하는 것만, 서른 개까지. url 은 저장소나 공식 주소를 알 때만 적고 모르면 빈 글로 둔다."""


class Named(BaseModel):
    name: str
    url: str


class Reply(BaseModel):
    names: list[Named]


def fetch_all(inputs: dict[str, str]) -> list[dict]:
    """조사를 한 AI 의 목록과, 설정한 다른 AI 들의 목록. 다른 AI 가 답하지 않아도 조사는 이어진다."""
    events = [fetch(inputs)]
    try:
        more = others()
    except llm.LlmError:
        more, events = [], [*events, _none(2)]
    for n, provider in enumerate(more, 2):
        try:
            events.append(fetch(inputs, provider, f"{ALIAS} {n}"))
        except llm.LlmError as e:
            log.warning("다른 모델의 비교 목록 없이 이어감: %s", type(e).__name__)
            events.append(_none(n))
    return events


def _none(n: int) -> dict:
    return {"kind": "compare", "alias": f"{ALIAS} {n}", "names": [], "reason": "비교 목록 없음 - 다른 모델이 답하지 않음"}


def fetch(inputs: dict[str, str], provider: llm.LlmProvider | None = None, alias: str = ALIAS) -> dict:
    """ingest.take 의 compare 사건 하나."""
    got = (provider or llm.provider()).ask("compare_list", INSTRUCTION, {"inputs": inputs}, Reply)
    names = [n.model_dump() for n in got.data.names if n.name.strip() and not is_shut(n.name, n.url.strip())][:30]
    return {"kind": "compare", "alias": alias, "names": names, "tokens": got.tokens,
            "reason": f"비교 목록 {len(names)}개" if names else "비교 목록 없음"}
