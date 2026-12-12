-- SA-71 · Official cycle ingénieur study plans (target subjects for equivalence matching).
-- Data comes only from official study plan PDFs; unknown values stay NULL, never 0.

CREATE TABLE program_study_plan (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    program_id          BIGINT NOT NULL REFERENCES program(id) ON DELETE CASCADE,
    title               TEXT NOT NULL CHECK (btrim(title) <> ''),
    status              TEXT NOT NULL DEFAULT 'draft'
                        CHECK (status IN ('draft', 'verified', 'superseded')),
    academic_year       TEXT CHECK (academic_year ~ '^\d{4}-\d{4}$'),
    academic_year_note  TEXT,
    credit_system       TEXT CHECK (credit_system IN ('ects', 'tn_lmd', 'us_credit_hours', 'other')),
    credit_system_note  TEXT,
    review_note         TEXT,
    source_file         TEXT NOT NULL CHECK (btrim(source_file) <> ''),
    source_url          TEXT,
    source_sha256       TEXT NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
    source_pages        SMALLINT CHECK (source_pages >= 1),
    collected_from      TEXT,
    verified_at         TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (program_id, source_sha256),
    CHECK (status <> 'verified' OR verified_at IS NOT NULL)
);
-- At most one verified plan per program: SA-71 compares against that one only.
CREATE UNIQUE INDEX program_study_plan_one_verified_idx
    ON program_study_plan (program_id) WHERE status = 'verified';

CREATE TABLE program_subject (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    study_plan_id   BIGINT NOT NULL REFERENCES program_study_plan(id) ON DELETE CASCADE,
    subject_key     TEXT NOT NULL CHECK (btrim(subject_key) <> ''),
    official_code   TEXT,
    position        INTEGER NOT NULL CHECK (position >= 1),
    year_level      SMALLINT NOT NULL CHECK (year_level BETWEEN 1 AND 6),
    semester        SMALLINT NOT NULL CHECK (semester BETWEEN 1 AND 12),
    track           TEXT,           -- e.g. 'GLID', 'ARSI', 'Bâtiments'; NULL = common to all tracks
    option_group    TEXT,           -- elective group inside a semester; NULL = compulsory
    module          TEXT,
    name            TEXT NOT NULL CHECK (btrim(name) <> ''),
    credits         NUMERIC(5, 2) CHECK (credits >= 0),
    hours           NUMERIC(6, 2) CHECK (hours >= 0),
    source_page     SMALLINT NOT NULL CHECK (source_page >= 1),
    note            TEXT,
    UNIQUE (study_plan_id, subject_key),
    UNIQUE (study_plan_id, position)
);
CREATE INDEX program_subject_plan_year_idx ON program_subject (study_plan_id, year_level, semester);
