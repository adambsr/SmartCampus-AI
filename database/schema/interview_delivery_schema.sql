CREATE TABLE interview_attempt (
    id UUID PRIMARY KEY,
    application_id BIGINT NOT NULL UNIQUE REFERENCES application(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'in_progress'
        CHECK (status IN ('in_progress', 'completed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    CHECK ((status = 'completed') = (completed_at IS NOT NULL))
);

CREATE TABLE interview_turn (
    id UUID PRIMARY KEY,
    attempt_id UUID NOT NULL REFERENCES interview_attempt(id) ON DELETE CASCADE,
    sequence_number INTEGER NOT NULL CHECK (sequence_number > 0),
    question_id UUID NOT NULL,
    question_version INTEGER NOT NULL CHECK (question_version > 0),
    answer JSONB,
    answered_at TIMESTAMPTZ,
    UNIQUE (attempt_id, sequence_number),
    UNIQUE (attempt_id, question_id),
    CONSTRAINT interview_turn_question_version_fk
        FOREIGN KEY (question_id, question_version)
        REFERENCES interview_question_version(question_id, version),
    CHECK ((answer IS NULL) = (answered_at IS NULL)),
    CHECK (answer IS NULL OR jsonb_typeof(answer) = 'object')
);

CREATE INDEX interview_turn_attempt_progress_idx
    ON interview_turn (attempt_id, sequence_number);
