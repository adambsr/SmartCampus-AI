"""Build a bounded chat prompt from the newest saved conversation turns."""

import logging
from collections.abc import Iterable, Mapping
from functools import lru_cache

from tokenizers import Tokenizer

from app.core.config import Settings
from app.core.errors import AppError
from app.services.chat_model import ChatMessage


logger = logging.getLogger(__name__)

# Reserve space for chat role markers and the generation prefix.
_TEMPLATE_ALLOWANCE = 64
_MESSAGE_ALLOWANCE = 16


@lru_cache(maxsize=4)
def _cached_tokenizer(model: str, revision: str) -> Tokenizer:
    return Tokenizer.from_pretrained(model, revision=revision)


def _load_tokenizer(model: str, revision: str) -> Tokenizer | None:
    try:
        return _cached_tokenizer(model, revision)
    except Exception:
        logger.warning("Could not load the chat tokenizer. Using the UTF-8 byte budget.")
        return None


def get_llm_tokenizer(settings: Settings) -> Tokenizer | None:
    if settings.llm_tokenizer_model:
        return _load_tokenizer(settings.llm_tokenizer_model, settings.llm_tokenizer_revision)
    if settings.llm_model == "qwen3.5:9b":
        return _load_tokenizer("Qwen/Qwen3.5-9B", "c202236235762e1c871ad0ccb60c8ee5ba337b9a")
    return None


def _estimated_tokens(messages: Iterable[ChatMessage], tokenizer: Tokenizer | None) -> int:
    if tokenizer is None:
        return sum(len(message["content"].encode("utf-8")) + _MESSAGE_ALLOWANCE for message in messages)
    return sum(len(tokenizer.encode(message["content"], add_special_tokens=False).ids) + _MESSAGE_ALLOWANCE
               for message in messages)


def build_chat_messages(
    *, system_prompt: str, content: str, history: Iterable[Mapping[str, str]], settings: Settings,
    tokenizer: Tokenizer | None = None,
) -> list[ChatMessage]:
    system: ChatMessage = {"role": "system", "content": system_prompt}
    user: ChatMessage = {"role": "user", "content": content}
    remaining = (
        settings.llm_context_tokens - settings.llm_max_output_tokens - _TEMPLATE_ALLOWANCE
        - _estimated_tokens((system, user), tokenizer)
    )
    if remaining < 0:
        raise AppError(
            "LLM_INPUT_TOO_LONG", "Your message is too long for the assistant. Shorten it and try again.", 422
        )
    if not settings.llm_history_turns:
        return [system, user]

    # History arrives oldest first. Keep legacy user-only messages as individual turns.
    turns: list[list[ChatMessage]] = []
    for message in history:
        role = message["role"]
        if role == "user":
            turns.append([{"role": "user", "content": message["content"]}])
        elif role == "assistant" and turns and len(turns[-1]) == 1:
            turns[-1].append({"role": "assistant", "content": message["content"]})

    selected: list[list[ChatMessage]] = []
    for turn in reversed(turns[-settings.llm_history_turns:]):
        remaining -= _estimated_tokens(turn, tokenizer)
        if remaining < 0:
            break
        selected.append(turn)

    return [system, *(message for turn in reversed(selected) for message in turn), user]
