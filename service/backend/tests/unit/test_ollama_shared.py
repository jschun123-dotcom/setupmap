"""여럿이 쓰는 수업 서버를 방해하지 않기 (사람 12-22). 가짜 서버가 Ollama 처럼 올린 모델과 길이를 기억한다."""
import json
import time
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from fogmap_web.integrations.llm import LlmError, WrongShape, meter, ollama, provider

MODEL = "exaone3.5:7.8b"


@pytest.fixture(autouse=True)
def forget(monkeypatch):
    for name, empty in (("_sized", set()), ("_ours", {}), ("_gates", {})):
        monkeypatch.setattr(ollama, name, empty)


class Server:
    def __init__(self, loaded=None, size=5_000_000_000):
        self.loaded, self.size, self.chats, self.reloads = loaded, size, [], 0
        self.read, self.stop, self.status, self.error = 100, "stop", 200, ""
        self.until = datetime.now(UTC) + timedelta(seconds=1800)

    def __call__(self, request):
        path = request.url.path
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODEL, "size": self.size}]})
        if path == "/api/ps":
            on = [{"name": MODEL, "context_length": self.loaded, "expires_at": self.until.isoformat()}] if self.loaded else []
            return httpx.Response(200, json={"models": on}, headers={"date": format_datetime(datetime.now(UTC), usegmt=True)})
        assert path == "/api/chat"
        body = json.loads(request.content)
        self.chats.append(body)
        if not body["messages"]:
            self.loaded = None
            return httpx.Response(200, json={"done": True, "done_reason": "unload"})
        if self.status != 200:
            return httpx.Response(self.status, json={"error": self.error})
        ctx = body["options"]["num_ctx"]
        self.reloads += self.loaded != ctx
        self.loaded = ctx
        if body.get("keep_alive"):
            self.until = datetime.now(UTC) + timedelta(seconds=int(body["keep_alive"].rstrip("s")))
        return httpx.Response(200, text=json.dumps({"message": {"content": "{}"}, "done": True, "done_reason": self.stop,
                                                    "prompt_eval_count": self.read, "eval_count": 5}))

    def model(self, **more):
        return ollama.OllamaProvider(MODEL, "http://o.test", transport=httpx.MockTransport(self), **more)


def ask(model, content="{}", system="지시"):
    return model._complete("x", system, "", content, {"type": "object"})


def test_we_load_with_our_own_length_and_let_go_in_five_minutes():
    server = Server()
    ask(model := server.model())
    ask(model)
    first, second = server.chats
    assert first["options"]["num_ctx"] == second["options"]["num_ctx"] == 8192 and first["keep_alive"] == "300s"
    assert "keep_alive" not in second and server.reloads == 1
    assert (first["think"], first["truncate"], first["shift"], first["stream"], first["format"]) == (False, False, False, True, {"type": "object"})


@pytest.mark.parametrize("length", [131072, 16384, 4096])
def test_a_model_someone_else_loaded_is_never_reloaded(length):
    server = Server(loaded=length)
    ask(server.model())
    assert server.reloads == 0 and "keep_alive" not in server.chats[0]


@pytest.mark.parametrize("name", ["gemma3:27b", "gemma3:27b-it-qat", "Muse-Glimmer:30b", "glimmer", "qwen3:32b"])
def test_big_models_are_refused_by_name(name):
    with pytest.raises(LlmError) as e:
        ollama.OllamaProvider(name, "http://o.test")
    assert "너무 커서" in str(e.value.message)


@pytest.mark.parametrize("name", [MODEL, "gemma3:12b", "gemma3:4b", "qwen3:4b"])
def test_small_ones_are_not(name):
    assert not ollama.too_big(name)


def test_big_file_is_refused_before_it_is_loaded():
    server = Server(size=17_000_000_000)
    with pytest.raises(LlmError, match="너무 커서"):
        ask(server.model())
    assert server.chats == []


def test_setting_for_another_step_cannot_bring_a_big_model(monkeypatch):
    for k, v in {"PROVIDER": "ollama", "MODEL": MODEL, "BASE_URL": "http://o.test", "TASKS": "judge_candidates=ollama:gemma3:27b"}.items():
        monkeypatch.setenv(f"FOGMAP_LLM_{k}", v)
    with pytest.raises(LlmError, match="너무 커서"):
        provider()


def test_not_knowing_what_is_loaded_means_not_asking():
    server = Server(loaded=8192)

    def old(request):
        got = server(request)
        return httpx.Response(200, json={"models": [{"name": MODEL}]}) if request.url.path == "/api/ps" else got
    with pytest.raises(LlmError):
        ask(ollama.OllamaProvider(MODEL, "http://o.test", transport=httpx.MockTransport(old)))
    assert server.chats == []


def test_long_material_is_shortened_not_cut_by_the_server():
    server = Server()
    ask(server.model(), json.dumps({"name": "후보", "text": "가" * 9000}))
    sent = json.loads(server.chats[0]["messages"][1]["content"])
    assert sent["name"] == "후보" and sent["text"].endswith("…") and len(sent["text"]) == 2001


def test_what_still_does_not_fit_is_an_error_and_never_sent():
    server = Server()
    with pytest.raises(WrongShape):
        ask(server.model(), system="가" * 9000)
    assert server.chats == []


@pytest.mark.parametrize("read, status, error", [(8192, 200, ""), (0, 400, "the input length exceeds the context length")])
def test_server_that_cut_or_refused_the_text(read, status, error):
    server = Server()
    server.read, server.status, server.error = read, status, error
    with pytest.raises(WrongShape), meter() as used:
        ask(server.model())
    assert len(server.chats) == 1 and sum(u.tokens for u in used) == (read + 5 if status == 200 else 0)


@pytest.mark.parametrize("status", [429, 500, 503, 524])
def test_busy_server_is_not_asked_again_right_away(status):
    from pydantic import BaseModel

    class Out(BaseModel):
        pass
    server = Server()
    server.status = status
    with pytest.raises(LlmError):
        server.model().ask("x", "지시", {}, Out)
    assert len(server.chats) == 1


def test_only_what_we_loaded_is_let_go():
    server = Server()
    model = server.model()
    assert "우리가 올리지 않아" in model.release()
    ask(model)
    assert model.release() == "내림" and server.loaded is None and server.chats[-1] == {"model": MODEL, "messages": [], "keep_alive": 0}


@pytest.mark.parametrize("later", ["더 오래 둠", "더 길게 올림"])
def test_what_someone_else_now_uses_stays(later):
    server = Server()
    ask(model := server.model())
    if later == "더 오래 둠":
        server.until += timedelta(seconds=1500)
    else:
        server.loaded = 32768
    assert "다른 사람도" in model.release() and server.loaded


def test_use_by_someone_else_in_between_is_remembered(monkeypatch):
    server = Server()
    ask(model := server.model())
    server.until = datetime.now(UTC) + timedelta(seconds=1800)
    ask(model)  # 부르기 전에 볼 때 이미 알아챔
    server.until = datetime.now(UTC) + timedelta(seconds=300)
    assert "다른 사람도" in model.release()


def test_one_at_a_time_across_threads():
    from concurrent.futures import ThreadPoolExecutor
    server, now, most = Server(), [0], [0]

    def slow(request):
        if request.url.path == "/api/chat":
            now[0] += 1
            most[0] = max(most[0], now[0])
            time.sleep(0.02)
            now[0] -= 1
        return server(request)
    models = [ollama.OllamaProvider(MODEL, "http://o.test", transport=httpx.MockTransport(slow)) for _ in range(4)]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(ask, models))
    assert most == [1] and server.reloads == 1
