CREATE TABLE appointment_slot (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    interviewer_id BIGINT NOT NULL REFERENCES app_user(id),
    institution_id BIGINT NOT NULL REFERENCES institution(id),
    starts_at      TIMESTAMPTZ NOT NULL,
    ends_at        TIMESTAMPTZ NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT appointment_slot_time_check CHECK (ends_at > starts_at),
    UNIQUE (interviewer_id, starts_at)
);

CREATE INDEX appointment_slot_institution_start_idx ON appointment_slot (institution_id, starts_at);

CREATE TABLE appointment (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slot_id        BIGINT NOT NULL REFERENCES appointment_slot(id),
    application_id BIGINT NOT NULL REFERENCES application(id) ON DELETE CASCADE,
    confirmed_at   TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    UNIQUE (slot_id),
    UNIQUE (application_id)
);
