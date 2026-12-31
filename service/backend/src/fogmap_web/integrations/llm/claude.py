"""Claude API (공식 anthropic 라이브러리, 결정 064). 모델 이름은 설정 FOGMAP_LLM_MODEL."""
import logging

import anthropic

from .base import CONFIG, TIMEOUT_SECONDS, BadReply, LlmError, LlmProvider
from .usage import Used

MAX_TOKENS = 16000
EFFORT = "medium"  # 이 모델의 기본값. 바뀌어도 값이 흔들리지 않게 적어 둔다

log = logging.getLogger(__name__)


class ClaudeProvider(LlmProvider):
    name = "claude"

    def __init__(self, model: str, api_key: str, http_client=None):
        if not model or not api_key:
            raise LlmError("언어 모델 이름이나 키가 설정되지 않았습니다. 운영자에게 알려 주세요.")
        self.model = model
        self._client = anthropic.Anthropic(api_key=api_key, timeout=TIMEOUT_SECONDS, http_client=http_client)

    def _complete(self, task, system, shared, content, schema):
        # 지시문과 구상까지가 한 조사 안에서 거듭 같다. 거기까지 캐시한다(짧으면 캐시되지 않고 값도 그대로)
        blocks = [{"type": "text", "text": shared, "cache_control": {"type": "ephemeral"}}] if shared else []
        try:
            got = self._client.messages.create(
                model=self.model, max_tokens=MAX_TOKENS, system=system,
                messages=[{"role": "user", "content": [*blocks, {"type": "text", "text": content}]}],
                output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": schema}})
        except (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APIConnectionError) as e:
            log.warning("Claude 에 닿지 않음: %s", type(e).__name__)  # 라이브러리가 이미 여러 번 다시 불러 봄
            raise LlmError() from None
        except anthropic.APIStatusError as e:  # 키·모델 이름·잔액. 문구는 요청 내용을 담을 수 있어 종류만 적는다
            log.error("Claude 가 거절함: %s %d", type(e).__name__, e.status_code)
            raise LlmError(CONFIG) from None
        u = got.usage
        used = Used(task, self.model, u.input_tokens, u.cache_read_input_tokens or 0, u.cache_creation_input_tokens or 0,
                    u.output_tokens)
        if got.stop_reason == "refusal":
            raise Refused(used)
        if got.stop_reason != "end_turn":  # 길이 초과, 모양을 못 맞춤
            raise BadReply(used)
        return next((b.text for b in reversed(got.content) if b.type == "text"), ""), used


class Refused(LlmError):
    """다시 불러도 같다. 쓴 토큰은 남긴다."""

    def __init__(self, used: Used):
        from .usage import note
        note(used)
        super().__init__("언어 모델이 이 요청에 답하지 않았습니다. 구상을 고쳐 다시 해 주세요.")
