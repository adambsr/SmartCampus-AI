"""Chat generation contract and application dependencies."""

from collections.abc import Sequence
from functools import lru_cache
from typing import Protocol, TypedDict

from app.core.config import get_settings
from app.schemas.conversation import MessageRole
from app.services.ollama import OllamaChatModel


class ChatMessage(TypedDict):
    role: MessageRole
    content: str


class ChatModel(Protocol):
    def generate(self, messages: Sequence[ChatMessage]) -> str: ...


def get_chat_model() -> ChatModel:
    return OllamaChatModel(get_settings())


@lru_cache
def get_system_prompt() -> str:
    path = get_settings().llm_system_prompt_path
    try:
        content = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError) as error:
        raise RuntimeError(f"Cannot read the LLM system prompt at {path}.") from error
    if not content:
        raise RuntimeError(f"The LLM system prompt at {path} is empty.")
    return content
