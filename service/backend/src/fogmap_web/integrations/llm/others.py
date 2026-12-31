"""비교 목록을 더 물어볼 다른 언어 모델 (FR-029, 결정 067). 설정 FOGMAP_LLM_COMPARE 에 "제공자:모델" 을 쉼표로 잇는다.

    ollama:gemma3:12b,claude:claude-sonnet-5-6

비우면(처음 값) 조사를 한 AI에게만 묻는다. 키와 주소는 조사가 쓰는 것을 함께 쓴다.
"""
from ... import settings
from . import _make
from .base import LlmProvider


def others() -> list[LlmProvider]:
    s = settings.load()
    parts = [p.strip().partition(":") for p in s.llm_compare.split(",") if p.strip()]  # 모델 이름에도 : 이 들어간다
    return [_make(s, name.strip(), model.strip()) for name, _, model in parts]
