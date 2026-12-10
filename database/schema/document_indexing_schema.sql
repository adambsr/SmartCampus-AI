-- SmartCampus AI - SA-49 automatic indexing jobs.
-- Each relevant SA-48 change (document_change) queues one job, created by a trigger.
-- A background worker (backend/scripts/run_indexer.py) takes pending jobs, brings the
-- document's passages in the vector store in line with the document's current state,
-- and records the outcome: pending -> running -> done | failed.

BEGIN;

CREATE TYPE index_job_status AS ENUM ('pending', 'running', 'done', 'failed');

CREATE TABLE document_index_job (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- No foreign key on the document: a deleted document still needs its passages removed.
    document_id    BIGINT NOT NULL,
    change_id      BIGINT NOT NULL UNIQUE REFERENCES document_change(id),
    action         TEXT NOT NULL CHECK (action IN ('index', 'remove')),  -- what the change asked for
    status         index_job_status NOT NULL DEFAULT 'pending',
    attempts       INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    result         TEXT CHECK (result IN ('indexed', 'removed', 'superseded')),
    chunks_stored  INTEGER CHECK (chunks_stored >= 0),
    error_code     TEXT,
    error_message  TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at     TIMESTAMPTZ,
    finished_at    TIMESTAMPTZ,
    CHECK (status <> 'running' OR started_at IS NOT NULL),
    CHECK (status NOT IN ('done', 'failed') OR finished_at IS NOT NULL),
    CHECK (status <> 'done' OR result IS NOT NULL),
    CHECK (status <> 'failed' OR error_code IS NOT NULL)
);
CREATE INDEX document_index_job_pending_idx ON document_index_job (id) WHERE status = 'pending';
CREATE INDEX document_index_job_document_idx ON document_index_job (document_id, id);

-- Which changes need the vector store to be updated.
CREATE FUNCTION queue_document_index_job() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    job_action TEXT;
BEGIN
    job_action := CASE
        WHEN NEW.change_type IN ('withdrawn', 'archived', 'deleted') THEN 'remove'
        WHEN NEW.publication_status <> 'published' OR NEW.document_status = 'archived' THEN NULL
        WHEN NEW.change_type IN ('created', 'published', 'new_version') THEN 'index'
        -- New text without a new version (crawler), or un-archived.
        WHEN NEW.change_type = 'updated' AND NEW.changed_fields && ARRAY['content', 'status'] THEN 'index'
    END;
    IF job_action IS NOT NULL THEN
        INSERT INTO document_index_job (document_id, change_id, action)
        VALUES (NEW.document_id, NEW.id, job_action);
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER document_change_queue_index_job
    AFTER INSERT ON document_change
    FOR EACH ROW EXECUTE FUNCTION queue_document_index_job();

-- Documents already published get one indexing job each, so the first worker run
-- fills the vector store (from their latest change).
INSERT INTO document_index_job (document_id, change_id, action)
SELECT DISTINCT ON (c.document_id) c.document_id, c.id, 'index'
FROM document_change c
JOIN source_document d ON d.id = c.document_id
WHERE d.publication_status = 'published' AND d.status <> 'archived'
ORDER BY c.document_id, c.id DESC;

COMMIT;
