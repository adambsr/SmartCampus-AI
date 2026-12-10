-- SmartCampus AI - SA-46 vector store for official document passages.
-- Fixes the embedding size chosen in SA-45 (qwen3-embedding:0.6b, 1024 dimensions, cosine),
-- records which document version each chunk belongs to and adds the similarity index.
-- Requires pgvector >= 0.5 (HNSW). Additive: existing chunks keep their text.

BEGIN;

-- Each chunk belongs to one version of its document (SA-45 metadata), so a new
-- version can be indexed before the old chunks are removed (SA-50).
ALTER TABLE document_chunk ADD COLUMN document_version INTEGER;
UPDATE document_chunk c SET document_version = d.version
FROM source_document d WHERE d.id = c.document_id;
ALTER TABLE document_chunk
    ALTER COLUMN document_version SET NOT NULL,
    ADD CONSTRAINT document_chunk_document_version_check CHECK (document_version >= 1),
    DROP CONSTRAINT document_chunk_document_id_chunk_index_key,
    ADD CONSTRAINT document_chunk_document_version_chunk_key UNIQUE (document_id, document_version, chunk_index);

-- Vectors of another size cannot be kept: they would come from another model.
UPDATE document_chunk SET embedding = NULL, embedding_model = NULL
WHERE embedding IS NOT NULL AND vector_dims(embedding) <> 1024;
ALTER TABLE document_chunk ALTER COLUMN embedding TYPE vector(1024);
ALTER TABLE document_chunk ADD CONSTRAINT document_chunk_embedding_model_check
    CHECK (embedding IS NULL OR embedding_model IS NOT NULL);

-- Approximate nearest-neighbour search with cosine distance (operator <=>).
CREATE INDEX document_chunk_embedding_hnsw_idx
    ON document_chunk USING hnsw (embedding vector_cosine_ops);

COMMIT;
