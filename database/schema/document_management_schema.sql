-- SmartCampus AI - SA-41/SA-42 official document management.
-- Adds an editorial publication workflow and stored file versions to source_document.
-- Additive only: existing crawled documents keep their data and are marked published.

BEGIN;

-- Uploaded official files may be Word documents as well as PDFs (SA-44 reads both).
ALTER TYPE document_format ADD VALUE IF NOT EXISTS 'docx';

-- Editorial state, separate from document_status (the crawler/extraction state).
CREATE TYPE publication_status AS ENUM ('draft', 'published', 'withdrawn');

ALTER TABLE source_document
    ALTER COLUMN source_url DROP NOT NULL,           -- uploaded files have no public URL
    ADD COLUMN publication_status publication_status NOT NULL DEFAULT 'draft',
    ADD COLUMN created_by   BIGINT REFERENCES app_user(id),
    ADD COLUMN updated_by   BIGINT REFERENCES app_user(id),
    ADD COLUMN published_at TIMESTAMPTZ,
    ADD COLUMN published_by BIGINT REFERENCES app_user(id),
    ADD COLUMN withdrawn_at TIMESTAMPTZ,
    ADD COLUMN withdrawn_by BIGINT REFERENCES app_user(id);

-- Documents that already exist came from the official IIT/ISB websites:
-- active ones are treated as published, archived ones as withdrawn.
UPDATE source_document
SET publication_status = CASE WHEN status = 'archived' THEN 'withdrawn' ELSE 'published' END::publication_status,
    published_at = CASE WHEN status = 'archived' THEN NULL ELSE COALESCE(crawled_at, created_at) END,
    withdrawn_at = CASE WHEN status = 'archived' THEN updated_at END;

ALTER TABLE source_document
    ADD CONSTRAINT source_document_published_at_check
        CHECK (publication_status <> 'published' OR published_at IS NOT NULL),
    ADD CONSTRAINT source_document_withdrawn_at_check
        CHECK (publication_status <> 'withdrawn' OR withdrawn_at IS NOT NULL);

CREATE INDEX source_document_publication_idx ON source_document (publication_status, institution_id);

-- One row per uploaded file version. The file itself lives in the document storage
-- folder (DOCUMENT_STORAGE_DIR); storage_key is its path inside that folder.
CREATE TABLE source_document_file (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id   BIGINT NOT NULL REFERENCES source_document(id) ON DELETE CASCADE,
    version       INTEGER NOT NULL CHECK (version >= 1),
    storage_key   TEXT NOT NULL UNIQUE,
    original_name TEXT NOT NULL,
    mime_type     TEXT NOT NULL,
    size_bytes    BIGINT NOT NULL CHECK (size_bytes > 0),
    sha256        CHAR(64) NOT NULL,
    uploaded_by   BIGINT REFERENCES app_user(id),
    uploaded_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (document_id, version)
);

COMMIT;
