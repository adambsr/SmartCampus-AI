import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "SmartCampus API"
    app_version: str = "0.1.0"
    api_v1_prefix: str = "/api/v1"
    environment: str = "development"
    debug: bool = Field(default=False, validation_alias="APP_DEBUG")
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]
    # PostgreSQL connection string (Neon). Never commit the real value.
    database_url: str | None = None
    visitor_session_secret: SecretStr | None = None
    visitor_session_idle_minutes: int = Field(default=30, gt=0)
    visitor_session_max_hours: int = Field(default=24, gt=0)
    visitor_session_access_token_minutes: int = Field(default=15, gt=0)
    visitor_session_creations_per_hour: int = Field(default=5, gt=0)
    account_jwt_secret: SecretStr | None = None
    account_refresh_days: int = Field(default=7, gt=0)
    account_invite_hours: int = Field(default=24, gt=0)
    # Production must keep this true. A loopback-only HTTP dev deployment may override it.
    auth_cookie_secure: bool = True
    llm_model: str = Field(default="qwen3.5:9b", min_length=1)
    llm_timeout_seconds: float = Field(default=120, gt=0)
    llm_max_output_tokens: int = Field(default=512, gt=0)
    llm_context_tokens: int = Field(default=4096, gt=0)
    llm_history_turns: int = Field(default=8, ge=0, le=50)
    llm_system_prompt_path: Path = Path(__file__).resolve().parents[1] / "prompts" / "system.md"
    ollama_base_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:11434")
    ollama_think: bool | None = None
    ollama_api_key: SecretStr | None = None
    # SA-42: uploaded official documents are stored here (never committed to git).
    document_storage_dir: Path = Path(__file__).resolve().parents[2] / "storage" / "documents"
    document_max_upload_mb: int = Field(default=10, gt=0, le=100)
    equivalence_storage_dir: Path | None = None
    equivalence_ollama_url: AnyHttpUrl | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_llm_context(self) -> "Settings":
        if self.llm_max_output_tokens >= self.llm_context_tokens:
            raise ValueError("LLM_CONTEXT_TOKENS must exceed LLM_MAX_OUTPUT_TOKENS")
        return self

    @field_validator("equivalence_ollama_url")
    @classmethod
    def validate_private_ollama(cls, url: AnyHttpUrl | None) -> AnyHttpUrl | None:
        if url is not None and (
            url.host not in {"127.0.0.1", "[::1]", "host.docker.internal"}
            or url.path not in {None, "/"} or url.query or url.fragment or url.username or url.password
        ):
            raise ValueError("Use a loopback or Docker host Ollama URL with no path or credentials")
        return url

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                value = json.loads(stripped)
                if not isinstance(value, list):
                    raise ValueError("CORS_ORIGINS must be a JSON list or comma-separated string")
            else:
                value = value.split(",")
        if not isinstance(value, list) or any(not isinstance(origin, str) for origin in value):
            raise ValueError("CORS_ORIGINS must contain strings")
        return [origin.strip() for origin in value if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
