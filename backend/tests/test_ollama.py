import json

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.services.chat_model import get_system_prompt
from app.services.ollama import OllamaChatModel


def _use_transport(monkeypatch, handler):
    def post(url, **kwargs):
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            return client.post(url, **kwargs)

    monkeypatch.setattr(httpx, "post", post)


def test_ollama_uses_configured_model_and_returns_only_reply(monkeypatch):
    messages = [{"role": "system", "content": "Instructions"}, {"role": "user", "content": "Bonjour"}]
    settings = Settings(
        _env_file=None, ollama_base_url="http://ollama.test", llm_model="alternate",
        ollama_think=False, ollama_api_key="test-key", llm_max_output_tokens=100,
    )

    def handler(request):
        assert request.url == httpx.URL("http://ollama.test/api/chat")
        assert request.headers["Authorization"] == "Bearer test-key"
        assert json.loads(request.content) == {
            "model": "alternate", "messages": messages, "stream": False, "think": False,
            "options": {"num_ctx": 4096, "num_predict": 100},
        }
        return httpx.Response(200, json={
            "done": True,
            "message": {"role": "assistant", "content": " Bonjour ! ", "thinking": "Internal"},
        })

    _use_transport(monkeypatch, handler)
    assert OllamaChatModel(settings).generate(messages) == "Bonjour !"


@pytest.mark.parametrize("temperature", [0.0, 0.5])
def test_ollama_structured_generation_uses_configured_temperature(monkeypatch, temperature):
    schema = {"type": "object"}

    def handler(request):
        payload = json.loads(request.content)
        assert payload["format"] == schema
        assert payload["options"]["temperature"] == temperature
        return httpx.Response(200, json={
            "done": True, "message": {"role": "assistant", "content": "{}"},
        })

    _use_transport(monkeypatch, handler)
    settings = Settings(_env_file=None, llm_structured_temperature=temperature)
    assert OllamaChatModel(settings).generate_json([], schema) == "{}"


@pytest.mark.parametrize(
    ("upstream", "code", "status"),
    [
        (httpx.ReadTimeout("read timeout"), "LLM_TIMEOUT", 504),
        (httpx.ConnectError("connection failed"), "LLM_UNAVAILABLE", 503),
        (httpx.Response(404), "LLM_UNAVAILABLE", 503),
        (httpx.Response(200, text="Invalid JSON"), "LLM_INVALID_RESPONSE", 502),
        (
            httpx.Response(200, json={"done": True, "message": {"role": "assistant", "content": " "}}),
            "LLM_INVALID_RESPONSE", 502,
        ),
    ],
)
def test_ollama_maps_failures(monkeypatch, upstream, code, status):
    def handler(request):
        if isinstance(upstream, Exception):
            raise upstream
        return upstream

    _use_transport(monkeypatch, handler)
    with pytest.raises(AppError) as raised:
        OllamaChatModel(Settings(_env_file=None)).generate([{"role": "user", "content": "Bonjour"}])
    assert (raised.value.code, raised.value.status_code) == (code, status)


def test_system_prompt_reads_utf8_markdown_and_rejects_empty_file(monkeypatch, tmp_path):
    prompt = tmp_path / "custom.md"
    settings = Settings(_env_file=None, llm_system_prompt_path=prompt)
    monkeypatch.setattr("app.services.chat_model.get_settings", lambda: settings)
    load = get_system_prompt.__wrapped__
    with pytest.raises(RuntimeError, match="Cannot read"):
        load()
    prompt.write_text("# Orientation\n\nRéponds en français.\n", encoding="utf-8")
    assert load() == "# Orientation\n\nRéponds en français."
    prompt.write_text("  \n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="is empty"):
        load()
