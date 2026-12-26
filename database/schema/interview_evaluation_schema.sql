BEGIN;

CREATE TABLE interview_evaluation (
    id UUID PRIMARY KEY,
    attempt_id UUID NOT NULL REFERENCES interview_attempt(id) ON DELETE CASCADE,
    generation INTEGER NOT NULL CHECK (generation > 0),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'running', 'completed', 'failed')),
    requested_by BIGINT NOT NULL REFERENCES app_user(id),
    requested_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    claim_token UUID,
    evaluator TEXT NOT NULL DEFAULT 'ollama' CHECK (evaluator = 'ollama'),
    model TEXT NOT NULL CHECK (char_length(btrim(model)) BETWEEN 1 AND 200),
    evaluator_version TEXT NOT NULL CHECK (char_length(btrim(evaluator_version)) BETWEEN 1 AND 100),
    failure_code TEXT CHECK (failure_code ~ '^[A-Z0-9_]{1,64}$'),
    report JSONB CHECK (report IS NULL OR jsonb_typeof(report) = 'object'),
    UNIQUE (attempt_id, generation),
    CHECK ((status = 'running') = (claim_token IS NOT NULL)),
    CHECK (status <> 'running' OR started_at IS NOT NULL),
    CHECK (status <> 'completed' OR (completed_at IS NOT NULL AND report IS NOT NULL AND failure_code IS NULL)),
    CHECK (status <> 'failed' OR (completed_at IS NOT NULL AND failure_code IS NOT NULL AND report IS NULL)),
    CHECK (status NOT IN ('pending', 'running') OR (completed_at IS NULL AND report IS NULL AND failure_code IS NULL))
);

CREATE UNIQUE INDEX interview_evaluation_active_attempt_idx
    ON interview_evaluation (attempt_id) WHERE status IN ('pending', 'running');
CREATE INDEX interview_evaluation_latest_idx ON interview_evaluation (attempt_id, generation DESC);
CREATE INDEX interview_evaluation_queue_idx ON interview_evaluation (requested_at, id) WHERE status = 'pending';

CREATE TABLE interview_evaluation_review (
    id UUID PRIMARY KEY,
    evaluation_id UUID NOT NULL REFERENCES interview_evaluation(id) ON DELETE CASCADE,
    reviewer_id BIGINT NOT NULL REFERENCES app_user(id),
    reviewed_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    UNIQUE (evaluation_id, reviewer_id)
);
CREATE INDEX interview_evaluation_review_latest_idx
    ON interview_evaluation_review (evaluation_id, reviewed_at DESC, id DESC);

CREATE FUNCTION prevent_completed_interview_evaluation_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'completed' THEN
        RAISE EXCEPTION 'Completed interview evaluations are immutable' USING ERRCODE = '23000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER interview_evaluation_immutable
    BEFORE UPDATE ON interview_evaluation
    FOR EACH ROW EXECUTE FUNCTION prevent_completed_interview_evaluation_change();

COMMIT;
