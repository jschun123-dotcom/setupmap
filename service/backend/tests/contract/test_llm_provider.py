"""언어 모델 연결부: 세 제공자가 같은 계약을 지킨다 (FR-086·121). 실제로 부르지 않고 응답을 흉내 낸다."""
import json
import logging

import httpx
import httpx2
import pytest

from fogmap_web.integrations import llm
from fogmap_web.integrations.llm import LlmError, base
from fogmap_web.integrations.llm.claude import ClaudeProvider
from fogmap_web.integrations.llm.fake import REPLIES, FakeProvider
from fogmap_web.integrations.llm.ollama import OllamaProvider
from fogmap_web.modules.m02_cases import clarify
from fogmap_web.modules.m03_scope import draft

KEY = "sk-secret-for-test"
CAMP = "camp-key-for-test"
IDEA = {"inputs": {"want": "화분에 물 줄 날 알리기"}, "slots": []}
GOOD = json.dumps(REPLIES["idea_plan"](IDEA), ensure_ascii=False)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """라이브러리가 다시 부르기 전에 쉬는 시간을 없앤다."""
    monkeypatch.setattr("anthropic._base_client.BaseClient._calculate_retry_timeout", lambda *a, **k: 0)


class Claude:
    http = httpx2

    @staticmethod
    def make(handler):
        return ClaudeProvider("claude-sonnet-5-6", KEY, httpx2.Client(transport=httpx2.MockTransport(handler)))

    @staticmethod
    def reply(text, stop="end_turn"):
        return {"id": "m", "type": "message", "role": "assistant", "model": "claude-sonnet-5-6", "stop_reason": stop,
                "stop_sequence": None, "usage": {"input_tokens": 7, "output_tokens": 5, "cache_read_input_tokens": 600,
                                                 "cache_creation_input_tokens": 100},
                "content": [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": text}]}


def looking(handler):
    """부르기 전에 서버를 보는 요청(모델 목록, 올라온 모델)에는 작은 모델이 있고 아무것도 올라와 있지 않다고 답한다."""
    def answer(request):
        if request.method == "GET":
            return httpx.Response(200, json={"models": [{"name": f"{m}:latest", "size": 5_000_000_000} for m in ("m", "model-b")]
                                             if request.url.path == "/api/tags" else []})
        return handler(request)
    return answer


class Ollama:
    http = httpx

    @staticmethod
    def make(handler):
        return OllamaProvider("model-b", "http://ollama.test/v1/", CAMP, httpx.MockTransport(looking(handler)))

    @staticmethod
    def reply(text, stop="stop"):
        """나눠 오는 답: 글 둘, 끝난 까닭과 쓴 양."""
        half = len(text) // 2
        parts = [{"message": {"role": "assistant", "content": t}, "done": False} for t in (text[:half], text[half:])]
        parts += [{"message": {"content": ""}, "done": True, "done_reason": stop, "prompt_eval_count": 7, "eval_count": 5}]
        return "".join(json.dumps(p) + "\n" for p in parts)


OUTSIDE = pytest.mark.parametrize("side", [Claude, Ollama])


def ask(provider):
    return provider.ask("idea_plan", "지시문", IDEA, clarify.Reply)


def answering(side, *replies):
    """차례로 답하고 받은 요청을 모은다."""
    seen, left = [], list(replies)

    def handler(request):
        seen.append(request)
        got = left.pop(0) if len(left) > 1 else left[0]
        return side.http.Response(200, **({"text": got} if isinstance(got, str) else {"json": got}))
    return side.make(handler), seen


@pytest.mark.parametrize("make", [FakeProvider, lambda: answering(Claude, Claude.reply(GOOD))[0],
                                  lambda: answering(Ollama, Ollama.reply(GOOD))[0]], ids=["fake", "claude", "ollama"])
def test_same_answer_shape(make):
    got = ask(make())
    assert got.data == clarify.Reply.model_validate_json(GOOD) and got.tokens > 0


@OUTSIDE
def test_schema_is_sent_and_closed(side):
    provider, seen = answering(side, side.reply(GOOD))
    ask(provider)
    body = json.loads(seen[0].content)
    schema = body["output_config"]["format"]["schema"] if side is Claude else body["format"]
    assert schema["additionalProperties"] is False and set(schema["required"]) == {"guesses", "questions", "irreversible", "irreversible_because"}
    made = json.dumps(base._closed(draft.Reply.model_json_schema()))
    assert "minLength" not in made and "maximum" not in made


def test_claude_caches_the_part_that_repeats():
    provider, seen = answering(Claude, Claude.reply(GOOD))
    ask(provider)
    body = json.loads(seen[0].content)
    first, second = body["messages"][0]["content"]
    assert first["cache_control"] == {"type": "ephemeral"} and json.loads(first["text"]) == {"inputs": IDEA["inputs"]}
    assert "cache_control" not in second and json.loads(second["text"]) == {"slots": []}
    assert body["model"] == "claude-sonnet-5-6" and seen[0].headers["authorization"] == f"Bearer {KEY}"


@pytest.mark.parametrize("camp, sent", [(CAMP, f"Bearer {CAMP}"), (f" {CAMP}\n", f"Bearer {CAMP}"), ("", None), (" ", None)])
def test_ollama_gets_its_own_key_and_never_the_claude_key(monkeypatch, camp, sent):
    """설정에서 만드는 길 그대로. 접속 키가 비어도 Claude 키로 메우지 않는다."""
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, text=Ollama.reply(GOOD))
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **k: real(**{**k, "transport": httpx.MockTransport(looking(handler))}))
    for name, value in {"LLM_PROVIDER": "ollama", "LLM_MODEL": "m", "LLM_BASE_URL": "http://ollama.test/v1/", "LLM_API_KEY": KEY,
                        "OLLAMA_KEY": camp}.items():
        monkeypatch.setenv(f"FOGMAP_{name}", value)
    ask(llm.provider())
    assert str(seen[0].url) == "http://ollama.test/api/chat" and seen[0].headers.get("authorization") == sent
    assert KEY not in str(seen[0].headers.raw) + seen[0].content.decode()


def test_claude_never_gets_the_ollama_key(monkeypatch):
    monkeypatch.setenv("FOGMAP_OLLAMA_KEY", CAMP)
    provider, seen = answering(Claude, Claude.reply(GOOD))
    ask(provider)
    assert CAMP not in str(seen[0].headers.raw) + seen[0].content.decode()


def test_ollama_answer_that_never_ends_is_given_up(monkeypatch):
    provider, _ = answering(Ollama, Ollama.reply(GOOD))
    ticks = iter(range(0, 10_000, base.TIMEOUT_SECONDS))
    monkeypatch.setattr("fogmap_web.integrations.llm.ollama.time.monotonic", lambda: next(ticks))
    with pytest.raises(LlmError):
        ask(provider)


def test_ollama_stream_cut_in_the_middle_is_not_used():
    """글은 다 왔어도 끝났다는 표시가 없으면 다시 묻는다."""
    cut = "\n".join(Ollama.reply(GOOD).split("\n")[:2]) + "\n"
    provider, seen = answering(Ollama, cut, Ollama.reply(GOOD))
    assert ask(provider).data == clarify.Reply.model_validate_json(GOOD) and len(seen) == 2


@OUTSIDE
def test_wrong_shape_is_asked_once_more_and_both_are_counted(side):
    provider, seen = answering(side, side.reply("모양이 다른 답"), side.reply(GOOD))
    with llm.meter() as used:
        got = ask(provider)
    assert len(seen) == len(used) == 2 and got.tokens == sum(u.tokens for u in used)


@OUTSIDE
def test_cut_off_answers_are_not_used(side):
    provider, seen = answering(side, side.reply(GOOD, "max_tokens" if side is Claude else "length"))
    with llm.meter() as used, pytest.raises(LlmError):
        ask(provider)
    assert len(seen) == len(used) == 2


def test_price_of_a_call():
    provider, _ = answering(Claude, Claude.reply(GOOD))
    with llm.meter() as used:
        ask(provider)
    # 7×2 + 600×0.10 + 100×2.50 + 5×10 (100만 토큰마다 달러)
    assert used[0].tokens == 712 and used[0].cost == pytest.approx((14 + 60 + 250 + 50) / 1e6)
    assert llm.Used("x", "모르는 모델", 1).cost is None and llm.Used("x", "m", 1, free=True).cost == 0


@OUTSIDE
@pytest.mark.parametrize("status", [500, 429, 401, 400, 402])
def test_failure_does_not_leak_the_key(side, status, caplog):
    def handler(request):
        return side.http.Response(status, json={"error": {"type": "x", "message": f"bad key {KEY} {CAMP} at {request.url}"}})
    with caplog.at_level(logging.INFO), pytest.raises(LlmError) as e:
        ask(side.make(handler))
    said = str(e.value) + caplog.text + repr(e.value.__cause__)
    assert KEY not in said and CAMP not in said


@OUTSIDE
def test_network_error_is_an_llm_error(side):
    def handler(request):
        raise side.http.ConnectError("no route", request=request)
    with pytest.raises(LlmError):
        ask(side.make(handler))


def test_refusal_is_not_retried_but_counted():
    provider, seen = answering(Claude, Claude.reply("", "refusal"))
    with llm.meter() as used, pytest.raises(LlmError):
        ask(provider)
    assert len(seen) == len(used) == 1


def test_provider_is_chosen_by_settings(monkeypatch):
    for name in ("PROVIDER", "MODEL", "API_KEY", "BASE_URL"):
        monkeypatch.delenv(f"FOGMAP_LLM_{name}", raising=False)
    assert llm.provider().name == "fake" and llm.provider().practice
    monkeypatch.setenv("FOGMAP_LLM_PROVIDER", "claude")
    with pytest.raises(LlmError):  # 키가 없음
        llm.provider()
    monkeypatch.setenv("FOGMAP_LLM_MODEL", "m")
    monkeypatch.setenv("FOGMAP_LLM_API_KEY", "k")
    assert (llm.provider().name, llm.provider().practice) == ("claude", False)
    monkeypatch.setenv("FOGMAP_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("FOGMAP_LLM_BASE_URL", "http://ollama.test/")
    assert llm.provider().name == "ollama"
    monkeypatch.setenv("FOGMAP_LLM_PROVIDER", "없는것")
    with pytest.raises(LlmError):
        llm.provider()


@pytest.fixture
def by_task(monkeypatch):
    def use(tasks, **more):
        for name, value in {"LLM_PROVIDER": "fake", "LLM_API_KEY": KEY, "LLM_BASE_URL": "http://ollama.test", "OLLAMA_KEY": CAMP,
                            "LLM_TASKS": tasks, **more}.items():
            monkeypatch.setenv(f"FOGMAP_{name}", value)
        return llm.provider()
    return use


def test_each_task_can_have_its_own_model(by_task, monkeypatch):
    """고른 단계만 그 제공자로 가고 나머지는 하나로 정한 것을 쓴다."""
    asked = []
    for kind in (ClaudeProvider, OllamaProvider):
        monkeypatch.setattr(kind, "ask", lambda self, task, *_: asked.append((task, self.name, self.model)))
    got = by_task(" judge_candidates = claude:claude-sonnet-5-6 , search_queries=ollama:gemma3:4b,")
    for task in ("judge_candidates", "search_queries"):
        got.ask(task, "", {}, clarify.Reply)
    assert asked == [("judge_candidates", "claude", "claude-sonnet-5-6"), ("search_queries", "ollama", "gemma3:4b")]
    assert ask(got).data == clarify.Reply.model_validate_json(GOOD)  # 적지 않은 단계는 가짜 응답
    assert got.practice  # 한 단계라도 지어낸 답이면 연습용


def test_practice_mark_is_gone_only_when_nothing_is_made_up(by_task):
    real = {"LLM_PROVIDER": "claude", "LLM_MODEL": "m"}
    assert not by_task("search_queries=ollama:b", **real).practice
    assert by_task("search_queries=fake", **real).practice
    assert type(by_task("", **real)) is ClaudeProvider  # 비우면 지금처럼 하나


@pytest.mark.parametrize("wrong", ["judge=claude:m", "judge_candidates", "judge_candidates=gpt:m", "judge_candidates=claude",
                                   "search_queries=fake,search_queries=claude:m"])
def test_wrong_task_setting_is_refused(by_task, wrong):
    with pytest.raises(LlmError):
        by_task(wrong)


def test_guide_names_every_task():
    from pathlib import Path
    guide = (Path(__file__).resolve().parents[3] / "deploy/README.md").read_text(encoding="utf-8")
    assert [t for t in REPLIES if f"`{t}`" not in guide] == []


def test_engine_version_model_and_task_model_together(by_task):
    """판이 정한 모델은 배포가 고른 제공자에만, 단계마다 정한 것은 그 단계에서 판보다 앞선다."""
    use = {"LLM_PROVIDER": "claude", "LLM_MODEL": "배포의 모델"}
    by_task("", **use)
    assert llm.provider({"claude": "판의 모델"}).model == "판의 모델"
    assert llm.provider({"ollama": "다른 제공자의 모델"}).model == "배포의 모델"
    by_task("search_queries=ollama:단계의 모델", **use)
    mixed = llm.provider({"claude": "판의 모델", "ollama": "판의 다른 모델"})
    assert (mixed._usual.model, mixed._chosen["search_queries"].model) == ("판의 모델", "단계의 모델")
