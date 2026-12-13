# SA-45 · Document chunking and embeddings

SA-45 turns the PDF and DOCX extraction result from SA-44 into passages and
generates one vector per passage. SA-49 calls these functions and passes the
results to the SA-46 vector store.

## Chunking strategy

Use **heading-aware chunks**. Each chunk should make sense on its own and serve as both the search result and the passage the LLM can cite.

### Splitting rules

- **Follow document structure.** Split on reliable headings, then group consecutive paragraphs or list items within each section. For PDFs without reliable headings, use paragraph boundaries where detectable and keep the page references.
- **Cap each embedded passage at 400 tokens**, measured with the embedding model’s tokenizer and including the heading prefix. Split oversized prose at sentence boundaries, with a token split as the fallback. Use up to **60 tokens of overlap** within a long section. Start fresh at each new heading. Within an oversized fee paragraph, start each labeled monthly, quarterly or semester schedule separately to prevent overlap across schedules. Existing stored chunks keep their original boundaries until reindexed.
- **Keep readable table rows with their labels.** Group consecutive rows from the same table when they fit. Repeat available column labels in each chunk so a value such as `7 500 TND` retains its program and fee context. If a row exceeds the budget, split its cell content and repeat the row identifier and relevant column label.
- **Carry source metadata.** Each chunk gets a zero-based index within the document version, the document ID and version, the heading path when available, the PDF page range when available, and the token count.

## Setup and calls

From `backend/`, install the locked dependencies and pull the default model into
Ollama. The backend uses the existing `OLLAMA_BASE_URL` setting.

```powershell
uv sync --locked
ollama pull qwen3-embedding:0.6b
```

The SA-45 settings are listed in [the backend environment template](../../backend/.env.example).
Set overrides in `backend/.env` or the worker's environment.

| Settings | Defaults |
|---|---|
| `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS` | `qwen3-embedding:0.6b`, 1,024 |
| `EMBEDDING_TOKENIZER_MODEL`, `EMBEDDING_TOKENIZER_REVISION` | Public Qwen3 tokenizer at the pinned revision in the template |
| `EMBEDDING_BATCH_SIZE`, `EMBEDDING_TIMEOUT_SECONDS` | 16 texts per batch, 120 seconds |
| `CHUNK_TOKENS`, `CHUNK_OVERLAP_TOKENS`, `EMBEDDING_SPECIAL_TOKENS` | 400 tokens, up to 60 tokens of overlap, one token reserved for Ollama's end-of-sequence marker |

Keep the model and tokenizer aligned. A model change requires regenerating the
stored vectors and using the new model for queries. A dimension change also
requires updating the SA-46 vector column and validation.

The first chunking call downloads and caches the configured tokenizer. To
prepare an offline worker, populate its Hugging Face cache during setup and
set `HF_HUB_OFFLINE=1` when starting it. The stored `token_count` counts the
passage text and its heading prefix.

```python
from app.core.config import get_settings
from app.services.document_chunking import chunk_document
from app.services.document_extraction import extract_text
from app.services.embeddings import embed

embedding_model = get_settings().embedding_model
extracted = extract_text(path)
chunks = chunk_document(extracted, document_id=document_id, version=document_version)
vectors = embed([chunk.content for chunk in chunks])
```

## SA-49 handoff

SA-49 pairs each chunk with its corresponding vector in order. For each SA-46
`ChunkToStore`, copy `chunk_index`, `content`,
`heading_path`, `token_count`, and `metadata`, and supply the matching
`embedding`. PDF page ranges use 1-based `page_start` and `page_end` keys in
`metadata`. A chunk without a reliable heading has `heading_path=None`.
Pass the document ID, version, and the configured `embedding_model` to
`store_document_chunks`.

SA-49 decides whether to index a partial extraction. Files that need OCR or
are unreadable produce no chunks. SA-53 uses the same embedding model for
queries and can format the query with a retrieval instruction.
[Qwen model card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B#usage)

## Verification

The tests cover nested headings, long sections, PDFs without reliable headings,
and tuition tables with similar program names. They verify that chunks stay
within budget, overlap stays within sections, and fees remain associated with
the right program and column labels. They also check how the embedding service
handles invalid vectors and provider errors.

```powershell
uv run --locked pytest -q tests/test_document_chunking.py tests/test_embeddings.py
```

A live Ollama smoke test produced six passages from the official IIT admissions
PDF. A French question about *Génie des Procédés* retrieved the correct passage
first. Revisit the **400/60** starting values with the French retrieval questions
in SA-57/58.
