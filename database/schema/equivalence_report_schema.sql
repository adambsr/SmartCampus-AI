ALTER TABLE equivalence_request
    ADD COLUMN target_year SMALLINT NOT NULL DEFAULT 1 CHECK (target_year BETWEEN 1 AND 6),
    ADD COLUMN target_track VARCHAR(80) CHECK (btrim(target_track) <> '');

CREATE TABLE equivalence_report (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id BIGINT NOT NULL REFERENCES equivalence_request(id),
    request_version INTEGER NOT NULL CHECK (request_version >= 1),
    generated_by BIGINT NOT NULL REFERENCES app_user(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    snapshot_version SMALLINT NOT NULL DEFAULT 1 CHECK (snapshot_version >= 1),
    curriculum_plan_id BIGINT CHECK (curriculum_plan_id > 0),
    curriculum_content_sha256 TEXT CHECK (curriculum_content_sha256 ~ '^[0-9a-f]{64}$'),
    curriculum_updated_at TIMESTAMPTZ,
    input_snapshot JSONB NOT NULL CHECK (jsonb_typeof(input_snapshot) = 'object'),
    comparison_snapshot JSONB NOT NULL CHECK (jsonb_typeof(comparison_snapshot) = 'object'),
    document_references JSONB NOT NULL CHECK (jsonb_typeof(document_references) = 'array'),
    curriculum_snapshot JSONB CHECK (jsonb_typeof(curriculum_snapshot) = 'object'),
    CHECK ((curriculum_plan_id IS NULL) = (curriculum_content_sha256 IS NULL) AND
           (curriculum_plan_id IS NULL) = (curriculum_updated_at IS NULL) AND
           (curriculum_plan_id IS NULL) = (curriculum_snapshot IS NULL))
);

CREATE INDEX equivalence_report_request_idx ON equivalence_report (request_id, id DESC);

CREATE TABLE equivalence_report_decision (
    report_id BIGINT PRIMARY KEY REFERENCES equivalence_report(id),
    reviewer_id BIGINT NOT NULL REFERENCES app_user(id),
    outcome TEXT NOT NULL CHECK (outcome IN ('approved', 'rejected')),
    justification TEXT NOT NULL CHECK (char_length(justification) BETWEEN 1 AND 2000
                                     AND justification ~ '[^[:space:]]'),
    decided_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp()
);

CREATE FUNCTION prevent_equivalence_report_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Equivalence reports and decisions are immutable' USING ERRCODE = '23000';
END;
$$;

CREATE TRIGGER equivalence_report_immutable BEFORE UPDATE OR DELETE ON equivalence_report
    FOR EACH ROW EXECUTE FUNCTION prevent_equivalence_report_change();
CREATE TRIGGER equivalence_report_decision_immutable BEFORE UPDATE OR DELETE ON equivalence_report_decision
    FOR EACH ROW EXECUTE FUNCTION prevent_equivalence_report_change();
