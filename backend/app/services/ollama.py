"""Ollama implementation of the chat generation contract."""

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
