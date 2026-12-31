"""언어 모델 연결부 (FR-086, research R-11, 결정 064). 부르는 쪽은 provider() 와 meter() 만 쓴다.

    with llm.meter() as used:
        answer = llm.provider().ask("scope_draft", 지시문, 자료(dict), 답 모양(pydantic))   # answer.data · answer.tokens
    usage.add(db, case_id, used)                                                          # m06_ledger/usage.py

제공자는 설정으로만 바꾼다: FOGMAP_LLM_PROVIDER = fake(처음 값) · ollama(수업 서버의 공개 모델) · claude, FOGMAP_LLM_MODEL.
단계마다 다르게 하려면 FOGMAP_LLM_TASKS 에 "단계=제공자:모델" 을 쉼표로 잇는다. 적지 않은 단계는 위의 하나를 쓴다.
    judge_candidates=claude:claude-sonnet-5-6,search_queries=ollama:gemma3:4b
작은 모델에는 일을 나눠 묻는다: provider().splits(단계) 가 참이면 ask_each 로 조각마다 묻는다(each.py).
단계 이름은 fake.REPLIES 의 이름이다. 모르는 단계나 제공자를 적으면 조용히 넘기지 않고 거절한다.
"""
import logging

from ... import settings
from .base import CONFIG, Answer, LlmError, LlmProvider, Share, WrongShape
from .each import ask_each
from .usage import Used, meter

__all__ = ["Answer", "LlmError", "LlmProvider", "Share", "Used", "WrongShape", "ask_each", "meter", "provider"]
log = logging.getLogger(__name__)


def provider(models: dict[str, str] | None = None) -> LlmProvider:
    """models: 조사 엔진 판이 정한 제공자 → 모델(engine_recipe). 없으면 배포 설정의 모델.

    단계마다 정한 것(FOGMAP_LLM_TASKS)은 배포하는 쪽이 모델까지 적은 것이라 그 단계에서는 판이 정한 모델보다 앞선다.
    """
    s = settings.load()
    usual = _make(s, s.llm_provider, (models or {}).get(s.llm_provider) or s.llm_model)
    if not s.llm_tasks:
        return usual
    from .by_task import ByTask
    return ByTask(usual, {task: _make(s, name, model) for task, (name, model) in _tasks(s.llm_tasks).items()})


def _make(s: settings.Settings, name: str, model: str) -> LlmProvider:
    made = _new(s, name, model)
    if s.llm_split:
        if s.llm_split not in ("on", "off"):
            log.error("FOGMAP_LLM_SPLIT 은 on 이나 off 여야 함")
            raise LlmError(CONFIG)
        made.split = s.llm_split == "on"
    return made


def _new(s: settings.Settings, name: str, model: str) -> LlmProvider:
    if name == "fake":
        from .fake import FakeProvider
        return FakeProvider()
    if name == "claude":
        from .claude import ClaudeProvider
        return ClaudeProvider(model, s.llm_api_key)
    if name == "ollama":
        from .ollama import OllamaProvider
        return OllamaProvider(model, s.llm_base_url, s.ollama_key, num_ctx=s.llm_num_ctx, parallel=s.llm_parallel)
    raise LlmError("설정한 언어 모델 제공자를 알 수 없습니다.")


def _tasks(text: str) -> dict[str, tuple[str, str]]:
    from .fake import REPLIES
    chosen: dict[str, tuple[str, str]] = {}
    for part in filter(None, (p.strip() for p in text.split(","))):
        task, _, rest = part.partition("=")
        name, _, model = rest.partition(":")  # 모델 이름에도 : 이 들어간다(gemma3:12b)
        task = task.strip()
        if task not in REPLIES or task in chosen:
            log.error("FOGMAP_LLM_TASKS 에 모르거나 거듭 적은 단계가 있음: %s", task[:40])
            raise LlmError(CONFIG)
        chosen[task] = (name.strip(), model.strip())
    return chosen
