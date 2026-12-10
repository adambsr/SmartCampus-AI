"""Generate dense vectors for SA-45 through the configured Ollama service."""

from collections.abc import Sequence
from typing import Annotated

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.core.config import get_settings
from app.core.errors import AppError

class _EmbeddingResponse(BaseModel):
    embeddings: list[list[Annotated[float, Field(strict=True, allow_inf_nan=False)]]]


def embed(texts: Sequence[str]) -> list[list[float]]:
    """Return one finite, nonzero vector per text, in the original order."""
    if isinstance(texts, (str, bytes)) or any(not isinstance(text, str) or not text.strip() for text in texts):
        raise AppError("INVALID_EMBEDDING_INPUT", "Provide a sequence of non-empty texts.", 422)
    if not texts:
        return []

    settings = get_settings()
    headers = {}
    if settings.ollama_api_key is not None:
        headers["Authorization"] = f"Bearer {settings.ollama_api_key.get_secret_value()}"
    timeout = httpx.Timeout(settings.embedding_timeout_seconds, connect=min(5, settings.embedding_timeout_seconds))
    endpoint = f"{str(settings.ollama_base_url).rstrip('/')}/api/embed"

    vectors: list[list[float]] = []
    with httpx.Client(headers=headers, timeout=timeout) as client:
        for start in range(0, len(texts), settings.embedding_batch_size):
            batch = list(texts[start : start + settings.embedding_batch_size])
            payload = {
                "model": settings.embedding_model,
                "input": batch,
                "dimensions": settings.embedding_dimensions,
                "truncate": False,
            }
            try:
                response = client.post(endpoint, json=payload)
                response.raise_for_status()
            except httpx.TimeoutException:
                raise AppError("EMBEDDING_TIMEOUT", "The embedding service timed out.", 504) from None
            except httpx.HTTPError:
                raise AppError("EMBEDDING_UNAVAILABLE", "The embedding service is unavailable.", 503) from None
            try:
                embeddings = _EmbeddingResponse.model_validate_json(response.content).embeddings
            except ValidationError:
                raise AppError("EMBEDDING_INVALID_RESPONSE", "Ollama returned invalid embeddings.", 502) from None
            if len(embeddings) != len(batch) or any(
                len(vector) != settings.embedding_dimensions or not any(vector) for vector in embeddings
            ):
                raise AppError("EMBEDDING_INVALID_RESPONSE", "Ollama returned invalid embeddings.", 502)
            vectors.extend(embeddings)
    return vectors
