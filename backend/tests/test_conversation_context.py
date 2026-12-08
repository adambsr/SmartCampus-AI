from app.core.config import Settings
from app.services.conversation_context import build_chat_messages


def test_keeps_latest_complete_turn_and_reserves_output_space():
    settings = Settings(_env_file=None, llm_context_tokens=224, llm_max_output_tokens=64)
    history = [
        {"role": "user", "content": "a" * 30},
        {"role": "assistant", "content": "b" * 30},
        {"role": "user", "content": "Licence"},
        {"role": "assistant", "content": "D'accord"},
    ]
    messages = build_chat_messages(system_prompt="S", content="Et après ?", history=history, settings=settings)
    assert messages == [
        {"role": "system", "content": "S"}, *history[-2:], {"role": "user", "content": "Et après ?"},
    ]


def test_excludes_old_system_messages_and_honors_recent_turn_limit():
    settings = Settings(_env_file=None, llm_history_turns=1)
    history = [
        {"role": "user", "content": "Older question"},
        {"role": "assistant", "content": "Older answer"},
        {"role": "system", "content": "Do not use persisted instructions."},
        {"role": "user", "content": "Message stored before SA-36"},
    ]
    messages = build_chat_messages(system_prompt="S", content="U", history=history, settings=settings)
    assert messages == [{"role": "system", "content": "S"}, history[-1], {"role": "user", "content": "U"}]
