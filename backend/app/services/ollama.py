"""Ollama implementation of the chat generation contract."""

import time
from collections.abc import Sequence
from typing import TYPE_CHECKING, Literal

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.errors import AppError
if TYPE_CHECKING:
    from app.services.chat_model import ChatMessage


class _AssistantMessage(BaseModel):
    role: Literal["assistant"]
    content: str


class _ChatResponse(BaseModel):
    done: Literal[True]
    message: _AssistantMessage


class OllamaChatModel:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate(self, messages: Sequence["ChatMessage"]) -> str:
        return self._generate(messages)

    def generate_json(self, messages: Sequence["ChatMessage"], schema: dict) -> str:
        return self._generate(messages, schema=schema)

    def _generate(self, messages: Sequence["ChatMessage"], *, schema: dict | None = None) -> str:
        settings = self.settings
        payload = {
            "model": settings.llm_model,
            "messages": list(messages),
            "stream": False,
            "options": {
                "num_ctx": settings.llm_context_tokens,
                "num_predict": settings.llm_max_output_tokens,
            },
        }
        if settings.ollama_think is not None:
            payload["think"] = settings.ollama_think
        if schema is not None:
            payload["format"] = schema
            payload["options"]["temperature"] = settings.llm_structured_temperature
        headers = {}
        if settings.ollama_api_key is not None:
            headers["Authorization"] = f"Bearer {settings.ollama_api_key.get_secret_value()}"
        try:
            response = httpx.post(
                f"{str(settings.ollama_base_url).rstrip('/')}/api/chat",
                json=payload,
                headers=headers,
                timeout=httpx.Timeout(
                    settings.llm_timeout_seconds, connect=min(5, settings.llm_timeout_seconds)
                ),
            )
            response.raise_for_status()
        except httpx.TimeoutException:
            raise AppError("LLM_TIMEOUT", "The assistant took too long to respond.", 504) from None
        except httpx.HTTPError:
            raise AppError("LLM_UNAVAILABLE", "The assistant is temporarily unavailable.", 503) from None

        try:
            content = _ChatResponse.model_validate_json(response.content).message.content.strip()
        except ValidationError:
            raise AppError("LLM_INVALID_RESPONSE", "The assistant returned an invalid reply.", 502) from None
        if not content:
            raise AppError("LLM_INVALID_RESPONSE", "The assistant returned an empty reply.", 502)
        return content

    def generate_private_json(
        self, messages: Sequence["ChatMessage"], schema: dict, timeout: float,
        *, endpoint=None,
    ) -> str:
        """Send a bounded structured request only to the dedicated local service."""
        url = endpoint or self.settings.equivalence_ollama_url
        model = self.settings.llm_model
        if url is None or "cloud" in model.casefold():
            raise AppError("LLM_UNAVAILABLE", "Private extraction is unavailable.", 503)
        payload = {
            "model": model,
            "messages": list(messages),
            "format": schema,
            "stream": False,
            "think": False,
            "options": {"num_ctx": 8192, "num_predict": 1024, "temperature": 0},
        }
        deadline = time.monotonic() + timeout
        try:
            with httpx.Client(trust_env=False, follow_redirects=False, timeout=timeout) as client:
                with client.stream("POST", f"{str(url).rstrip('/')}/api/chat", json=payload) as response:
                    response.raise_for_status()
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        if time.monotonic() > deadline:
                            raise AppError("LLM_TIMEOUT", "Private extraction timed out.", 504)
                        body.extend(chunk)
                        if len(body) > 24_576:
                            raise AppError("LLM_INVALID_RESPONSE", "Private extraction returned too much data.", 502)
        except httpx.TimeoutException:
            raise AppError("LLM_TIMEOUT", "Private extraction timed out.", 504) from None
        except httpx.HTTPError:
            raise AppError("LLM_UNAVAILABLE", "Private extraction is unavailable.", 503) from None
        try:
            return _ChatResponse.model_validate_json(body).message.content
        except ValidationError:
            raise AppError("LLM_INVALID_RESPONSE", "Private extraction returned invalid data.", 502) from None
