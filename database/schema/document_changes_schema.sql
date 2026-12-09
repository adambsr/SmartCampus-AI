-- SmartCampus AI - SA-48 document change log.
-- Every insert, meaningful update and delete of source_document is written by a trigger
-- to document_change, whatever wrote it (admin API, crawler import or plain SQL).
-- The log is append-only history; SA-49 reads it to know which documents to (re)index
-- or remove from the vector store.

BEGIN;

CREATE TYPE document_change_type AS ENUM (
    'created',      -- new document row
    'updated',      -- details changed (title, type, program, language...)
    'new_version',  -- version number increased: content/file replaced, reindex needed
    'published',    -- publication_status became 'published'
    'withdrawn',    -- publication_status became 'withdrawn' (or back to 'draft')
    'archived',     -- crawler status became 'archived'
    'deleted'       -- row deleted
);

CREATE TABLE document_change (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- No foreign key: the history of a deleted document is kept.
    document_id        BIGINT NOT NULL,
    external_id        TEXT NOT NULL,
    title              TEXT NOT NULL,
    change_type        document_change_type NOT NULL,
    document_version   INTEGER NOT NULL,       -- version after the change (before it, for deletes)
    previous_version   INTEGER,                -- NULL for created
    publication_status publication_status NOT NULL,
    document_status    document_status NOT NULL,
    changed_fields     TEXT[] NOT NULL DEFAULT '{}',
    changed_by         BIGINT REFERENCES app_user(id) ON DELETE SET NULL,
    changed_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX document_change_document_idx ON document_change (document_id, id);
CREATE INDEX document_change_changed_at_idx ON document_change (changed_at);

CREATE FUNCTION log_document_change() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    fields TEXT[];
    kind   document_change_type;
    actor  BIGINT;
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO document_change (document_id, external_id, title, change_type, document_version,
                                     publication_status, document_status, changed_by)
        VALUES (NEW.id, NEW.external_id, NEW.title, 'created', NEW.version,
                NEW.publication_status, NEW.status, NEW.created_by);
        RETURN NULL;
    ELSIF TG_OP = 'DELETE' THEN
        INSERT INTO document_change (document_id, external_id, title, change_type, document_version,
                                     previous_version, publication_status, document_status)
        VALUES (OLD.id, OLD.external_id, OLD.title, 'deleted', OLD.version, OLD.version,
                OLD.publication_status, OLD.status);
        RETURN NULL;
    END IF;

    SELECT coalesce(array_agg(n.key ORDER BY n.key), '{}') INTO fields
    FROM jsonb_each(to_jsonb(NEW)) n
    JOIN jsonb_each(to_jsonb(OLD)) o USING (key)
    WHERE n.value IS DISTINCT FROM o.value
      AND n.key NOT IN ('updated_at', 'updated_by', 'last_synced_at');  -- bookkeeping only
    IF cardinality(fields) = 0 THEN
        RETURN NULL;  -- nothing meaningful changed (e.g. the crawler only touched last_synced_at)
    END IF;

    -- One row per statement; the most important change gives the type.
    kind := CASE
        WHEN NEW.status = 'archived' AND OLD.status <> 'archived' THEN 'archived'
        WHEN NEW.publication_status <> OLD.publication_status
             AND NEW.publication_status = 'published' THEN 'published'
        WHEN NEW.publication_status <> OLD.publication_status THEN 'withdrawn'
        WHEN NEW.version <> OLD.version THEN 'new_version'
        ELSE 'updated'
    END::document_change_type;

    actor := CASE
        WHEN kind = 'published' THEN NEW.published_by
        WHEN kind = 'withdrawn' AND NEW.publication_status = 'withdrawn' THEN NEW.withdrawn_by
        WHEN NEW.updated_at IS DISTINCT FROM OLD.updated_at THEN NEW.updated_by
    END;

    INSERT INTO document_change (document_id, external_id, title, change_type, document_version,
                                 previous_version, publication_status, document_status,
                                 changed_fields, changed_by)
    VALUES (NEW.id, NEW.external_id, NEW.title, kind, NEW.version, OLD.version,
            NEW.publication_status, NEW.status, fields, actor);
    RETURN NULL;
END;
$$;

CREATE TRIGGER source_document_change_log
    AFTER INSERT OR UPDATE OR DELETE ON source_document
    FOR EACH ROW EXECUTE FUNCTION log_document_change();

-- Existing documents start their history with one 'created' row each.
INSERT INTO document_change (document_id, external_id, title, change_type, document_version,
                             publication_status, document_status, changed_by, changed_at)
SELECT id, external_id, title, 'created', version, publication_status, status, created_by, created_at
FROM source_document ORDER BY id;

COMMIT;
