CREATE TABLE equivalence_request (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    candidate_id BIGINT NOT NULL REFERENCES app_user(id),
    program_id BIGINT NOT NULL REFERENCES program(id),
    background JSONB NOT NULL DEFAULT '{}',
    request_version INTEGER NOT NULL DEFAULT 1 CHECK (request_version >= 1),
    confirmed_version INTEGER,
    confirmed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((confirmed_version IS NULL AND confirmed_at IS NULL) OR
           (confirmed_version IS NOT NULL AND confirmed_version = request_version AND confirmed_at IS NOT NULL))
);
CREATE INDEX equivalence_request_candidate_idx ON equivalence_request (candidate_id, updated_at DESC, id DESC);

CREATE TABLE equivalence_document (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id BIGINT NOT NULL REFERENCES equivalence_request(id) ON DELETE CASCADE,
    document_type TEXT NOT NULL CHECK (document_type IN ('transcript', 'syllabus')),
    storage_key TEXT NOT NULL UNIQUE,
    original_name TEXT NOT NULL,
    format TEXT NOT NULL CHECK (format IN ('pdf', 'docx')),
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes BETWEEN 1 AND 10485760),
    sha256 TEXT NOT NULL,
    page_count INTEGER CHECK (page_count BETWEEN 1 AND 100),
    parse_status TEXT CHECK (parse_status IN ('complete', 'partial', 'needs_ocr', 'unreadable')),
    academic_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (academic_status IN ('pending', 'extracted', 'partial', 'no_data', 'failed', 'skipped')),
    diagnostics JSONB NOT NULL DEFAULT '[]',
    parse_evidence JSONB,
    extracted_at TIMESTAMPTZ,
    superseded_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (request_id, id)
);

CREATE TABLE equivalence_subject (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id BIGINT NOT NULL REFERENCES equivalence_request(id) ON DELETE CASCADE,
    attributes JSONB NOT NULL,
    origin TEXT NOT NULL CHECK (origin IN ('extracted', 'corrected', 'manual')),
    UNIQUE (request_id, id)
);

CREATE TABLE equivalence_subject_source (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id BIGINT NOT NULL,
    subject_id BIGINT NOT NULL,
    document_id BIGINT NOT NULL,
    page_number INTEGER CHECK (page_number >= 1),
    evidence JSONB,
    FOREIGN KEY (request_id, subject_id) REFERENCES equivalence_subject(request_id, id) ON DELETE CASCADE,
    FOREIGN KEY (request_id, document_id) REFERENCES equivalence_document(request_id, id)
);
CREATE UNIQUE INDEX equivalence_subject_source_location_idx
    ON equivalence_subject_source (request_id, subject_id, document_id, COALESCE(page_number, 0));
CREATE INDEX equivalence_subject_source_document_idx ON equivalence_subject_source (request_id, document_id);
