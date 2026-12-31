"""단계마다 다른 제공자 (설정 FOGMAP_LLM_TASKS). 고르기만 하고, 부르는 일은 고른 제공자가 한다."""
from .base import Answer, LlmProvider


class ByTask(LlmProvider):
    def __init__(self, usual: LlmProvider, chosen: dict[str, LlmProvider]):
        self.name, self._usual, self._chosen = usual.name, usual, chosen
        # 한 단계라도 지어낸 답이면 조사 건에 "연습용"을 붙인다
        self.practice = any(p.practice for p in (usual, *chosen.values()))

    def splits(self, task):
        return self._chosen.get(task, self._usual).splits(task)

    def ask(self, task, instruction, data, out) -> Answer:
        return self._chosen.get(task, self._usual).ask(task, instruction, data, out)

    def _complete(self, task, system, shared, content, schema):
        return self._chosen.get(task, self._usual)._complete(task, system, shared, content, schema)
