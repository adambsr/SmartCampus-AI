"""Build a bounded chat prompt from the newest saved conversation turns."""

from collections.abc import Iterable, Mapping

from app.core.config import Settings
from app.core.errors import AppError
from app.services.chat_model import ChatMessage


# Use UTF-8 bytes as a conservative estimate for Qwen's byte-level tokenizer.
# The allowances leave space for chat role markers and the generation prefix.
_TEMPLATE_ALLOWANCE = 64
_MESSAGE_ALLOWANCE = 16


def _estimated_tokens(messages: Iterable[ChatMessage]) -> int:
    return sum(len(message["content"].encode("utf-8")) + _MESSAGE_ALLOWANCE for message in messages)


def build_chat_messages(
    *, system_prompt: str, content: str, history: Iterable[Mapping[str, str]], settings: Settings
) -> list[ChatMessage]:
    system: ChatMessage = {"role": "system", "content": system_prompt}
    user: ChatMessage = {"role": "user", "content": content}
    remaining = (
        settings.llm_context_tokens - settings.llm_max_output_tokens - _TEMPLATE_ALLOWANCE
        - _estimated_tokens((system, user))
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
        remaining -= _estimated_tokens(turn)
        if remaining < 0:
            break
        selected.append(turn)

    return [system, *(message for turn in reversed(selected) for message in turn), user]
