-- SA-86: detailed, source-preserving fees alongside the unchanged legacy tariff table.
CREATE TABLE fee_schedule (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 external_key text NOT NULL UNIQUE,
 institution_id bigint NOT NULL REFERENCES institution(id),
 academic_year text NOT NULL CHECK (academic_year ~ '^\d{4}-\d{4}$'),
 year_of_study smallint NOT NULL CHECK (year_of_study BETWEEN 1 AND 7),
 student_category text CHECK (student_category IN ('national','international')),
 variant text NOT NULL,
 teaching_language text,
 registration numeric(14,3) CHECK (registration >= 0),
 tuition numeric(14,3) CHECK (tuition >= 0),
 annual_total numeric(14,3) CHECK (annual_total >= 0),
 currency char(3) CHECK (currency ~ '^[A-Z]{3}$'),
 currency_verified boolean NOT NULL DEFAULT false,
 verification_status text NOT NULL DEFAULT 'review' CHECK (verification_status IN ('review','verified')),
 publication_status text NOT NULL DEFAULT 'draft' CHECK (publication_status IN ('draft','published','withdrawn')),
 valid_from date, valid_until date,
 conditions text,
 payment_methods text[],
 source_title text NOT NULL,
 source_url text,
 source_document_id bigint REFERENCES source_document(id),
 source_sha256 text NOT NULL CHECK (source_sha256 ~ '^[a-f0-9]{64}$'),
 source_page integer NOT NULL CHECK (source_page > 0),
 source_raw jsonb NOT NULL DEFAULT '{}'::jsonb,
 import_sha256 text,
 review_issues text[] NOT NULL DEFAULT '{}',
 review_note text,
 reviewed_by bigint REFERENCES app_user(id), reviewed_at timestamptz,
 revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
 updated_by bigint REFERENCES app_user(id),
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 CHECK (valid_until IS NULL OR valid_from IS NULL OR valid_until >= valid_from),
 CHECK (publication_status <> 'published' OR (verification_status='verified' AND currency_verified
   AND student_category IS NOT NULL AND tuition IS NOT NULL AND registration IS NOT NULL
   AND annual_total IS NOT NULL AND currency IS NOT NULL AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL))
);
CREATE TABLE fee_schedule_program (
 schedule_id bigint NOT NULL REFERENCES fee_schedule(id) ON DELETE CASCADE,
 program_id bigint NOT NULL REFERENCES program(id),
 PRIMARY KEY(schedule_id, program_id)
);
CREATE TABLE fee_payment_plan (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 schedule_id bigint NOT NULL REFERENCES fee_schedule(id) ON DELETE CASCADE,
 position integer NOT NULL CHECK (position > 0),
 name text NOT NULL CHECK (btrim(name) <> ''),
 source_status text,
 UNIQUE(schedule_id, position)
);
CREATE TABLE fee_installment (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 plan_id bigint NOT NULL REFERENCES fee_payment_plan(id) ON DELETE CASCADE,
 number integer NOT NULL CHECK (number > 0),
 amount numeric(14,3) NOT NULL CHECK (amount >= 0),
 due_date date,
 due_event text,
 due_raw text,
 note text,
 UNIQUE(plan_id, number),
 CHECK (due_date IS NULL OR due_event IS NULL)
);
CREATE INDEX fee_schedule_public_idx ON fee_schedule(institution_id, academic_year) WHERE publication_status='published';

CREATE FUNCTION validate_fee_schedule_institution() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS (SELECT 1 FROM fee_schedule f JOIN program p ON p.institution_id=f.institution_id
                WHERE f.id=NEW.schedule_id AND p.id=NEW.program_id) THEN
  RAISE EXCEPTION 'fee schedule/program institution mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER fee_schedule_program_institution BEFORE INSERT OR UPDATE ON fee_schedule_program
 FOR EACH ROW EXECUTE FUNCTION validate_fee_schedule_institution();
