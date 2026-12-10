import json

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.services import embeddings


@pytest.fixture
def mock_ollama(monkeypatch: pytest.MonkeyPatch):
    client = httpx.Client
    monkeypatch.setattr(embeddings, "get_settings", lambda: Settings(_env_file=None, ollama_api_key="test-key"))

    def use_handler(handler):
        monkeypatch.setattr(httpx, "Client", lambda **options: client(transport=httpx.MockTransport(handler), **options))

    return use_handler


def test_embed_sends_bounded_batches_and_keeps_original_order(mock_ollama) -> None:
    batches = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/embed"
        assert request.headers["Authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        assert payload["model"] == "qwen3-embedding:0.6b"
        assert payload["dimensions"] == 1024
        assert payload["truncate"] is False
        batches.append(payload["input"])
        return httpx.Response(200, json={"embeddings": [[float(text)] + [0.0] * 1023 for text in payload["input"]]})

    mock_ollama(handler)

    assert [vector[0] for vector in embeddings.embed([str(i) for i in range(1, 19)])] == list(range(1, 19))
    assert [len(batch) for batch in batches] == [16, 2]


def test_embed_uses_model_dimensions_batch_and_timeout_from_env(mock_ollama, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBEDDING_MODEL", "alternate-embedding:small")
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "2")
    monkeypatch.setenv("EMBEDDING_BATCH_SIZE", "1")
    monkeypatch.setenv("EMBEDDING_TIMEOUT_SECONDS", "7")
    batches = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["model"] == "alternate-embedding:small"
        assert payload["dimensions"] == 2
        assert request.extensions["timeout"]["read"] == 7
        batches.append(payload["input"])
        return httpx.Response(200, json={"embeddings": [[1.0, 0.0]]})

    mock_ollama(handler)

    assert embeddings.embed(["A", "B"]) == [[1.0, 0.0], [1.0, 0.0]]
    assert batches == [["A"], ["B"]]


@pytest.mark.parametrize("payload", [
    {},
    {"embeddings": []},
    {"embeddings": [[1.0]]},
    {"embeddings": [[0.0] * 1024]},
    {"embeddings": [[float("nan")] + [0.0] * 1023]},
    {"embeddings": [[True] + [0.0] * 1023]},
])
def test_embed_rejects_invalid_provider_vectors(mock_ollama, payload) -> None:
    mock_ollama(lambda _: httpx.Response(200, content=json.dumps(payload)))

    with pytest.raises(AppError) as error:
        embeddings.embed(["Admission"])

    assert error.value.code == "EMBEDDING_INVALID_RESPONSE"


@pytest.mark.parametrize(("failure", "code"), [
    (httpx.ReadTimeout, "EMBEDDING_TIMEOUT"),
    (httpx.ConnectError, "EMBEDDING_UNAVAILABLE"),
])
def test_embed_reports_provider_failures(mock_ollama, failure, code: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise failure("Unavailable", request=request)

    mock_ollama(handler)

    with pytest.raises(AppError) as error:
        embeddings.embed(["Admission"])

    assert error.value.code == code


def test_empty_or_blank_input_requires_no_provider() -> None:
    assert embeddings.embed([]) == []
    with pytest.raises(AppError) as error:
        embeddings.embed([" "])
    assert error.value.code == "INVALID_EMBEDDING_INPUT"
