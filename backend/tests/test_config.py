from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_cors_origins_accepts_single_and_comma_separated_env_values(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "CORS_ORIGINS=http://localhost:3000,http://localhost:5173\n", encoding="utf-8"
    )

    settings = Settings(_env_file=env_file)

    assert settings.cors_origins == ["http://localhost:3000", "http://localhost:5173"]


def test_cors_origins_preserves_json_array_configuration(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        'CORS_ORIGINS=["http://localhost:3000", "http://localhost:5173"]\n',
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.cors_origins == ["http://localhost:3000", "http://localhost:5173"]


def test_embedding_settings_load_from_dotenv(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "EMBEDDING_MODEL=test-model\n"
        "EMBEDDING_DIMENSIONS=6\n"
        "EMBEDDING_BATCH_SIZE=2\n"
        "EMBEDDING_TIMEOUT_SECONDS=15\n"
        "EMBEDDING_TOKENIZER_MODEL=Example/Tokenizer\n"
        "EMBEDDING_TOKENIZER_REVISION=test-revision\n"
        "EMBEDDING_SPECIAL_TOKENS=2\n"
        "CHUNK_TOKENS=80\n"
        "CHUNK_OVERLAP_TOKENS=10\n",
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.embedding_model == "test-model"
    assert settings.embedding_dimensions == 6
    assert settings.embedding_batch_size == 2
    assert settings.embedding_timeout_seconds == 15
    assert settings.embedding_tokenizer_model == "Example/Tokenizer"
    assert settings.embedding_tokenizer_revision == "test-revision"
    assert settings.embedding_special_tokens == 2
    assert settings.chunk_tokens == 80
    assert settings.chunk_overlap_tokens == 10


def test_chunk_budget_must_leave_room_for_content() -> None:
    with pytest.raises(ValidationError, match="CHUNK_TOKENS must exceed"):
        Settings(_env_file=None, chunk_tokens=12, chunk_overlap_tokens=10, embedding_special_tokens=2)
