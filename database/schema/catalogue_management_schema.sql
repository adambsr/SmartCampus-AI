-- SA-96: additive lifecycle metadata; preserve all existing catalogue visibility.
CREATE FUNCTION catalogue_visible(state text, valid_from date, valid_until date) RETURNS boolean
LANGUAGE sql STABLE AS $$
 SELECT state = 'published'
 AND (valid_from IS NULL OR valid_from <= (statement_timestamp() AT TIME ZONE 'Africa/Tunis')::date)
 AND (valid_until IS NULL OR valid_until >= (statement_timestamp() AT TIME ZONE 'Africa/Tunis')::date)
$$;

DO $$
DECLARE entity text;
BEGIN
 FOREACH entity IN ARRAY ARRAY['program', 'admission_requirement', 'tariff', 'fee_rule'] LOOP
  EXECUTE format('ALTER TABLE %I ADD COLUMN publication_status text NOT NULL DEFAULT ''published'' CHECK (publication_status IN (''draft'',''published'',''withdrawn'')), ADD COLUMN valid_from date, ADD COLUMN valid_until date, ADD COLUMN revision integer NOT NULL DEFAULT 1 CHECK (revision > 0), ADD COLUMN updated_by bigint REFERENCES app_user(id), ADD CONSTRAINT %I CHECK (valid_until IS NULL OR valid_from IS NULL OR valid_until >= valid_from)', entity, entity || '_validity_check');
 END LOOP;
END $$;
UPDATE program SET publication_status = 'withdrawn' WHERE NOT is_active;
ALTER TABLE admission_campaign ADD COLUMN revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
 ADD COLUMN source_url text, ADD COLUMN updated_by bigint REFERENCES app_user(id);

CREATE TABLE catalogue_change (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 entity text NOT NULL,
 resource_id bigint NOT NULL,
 actor_id bigint REFERENCES app_user(id),
 before_data jsonb,
 after_data jsonb NOT NULL,
 changed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX catalogue_change_resource_idx ON catalogue_change(entity, resource_id, id DESC);
