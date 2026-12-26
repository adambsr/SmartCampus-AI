CREATE TABLE interview_question (
    id UUID PRIMARY KEY,
    program_id BIGINT NOT NULL REFERENCES program(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX interview_question_program_idx ON interview_question (program_id, id);

CREATE TABLE interview_question_version (
    question_id UUID NOT NULL REFERENCES interview_question(id),
    version INTEGER NOT NULL CHECK (version > 0),
    prompt TEXT NOT NULL CHECK (char_length(btrim(prompt)) BETWEEN 1 AND 4000),
    difficulty TEXT NOT NULL CHECK (difficulty IN ('beginner', 'intermediate', 'advanced')),
    answer JSONB NOT NULL CHECK ((
        jsonb_typeof(answer) = 'object'
        AND answer->>'type' IN ('single_choice', 'free_text')
    ) IS TRUE),
    criteria JSONB NOT NULL CHECK (
        CASE WHEN jsonb_typeof(criteria) = 'array' THEN jsonb_array_length(criteria) BETWEEN 1 AND 10
             ELSE false END
    ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (question_id, version)
);
