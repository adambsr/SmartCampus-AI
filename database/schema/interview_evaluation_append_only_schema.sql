BEGIN;

CREATE FUNCTION prevent_completed_interview_evaluation_delete() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'completed' THEN
        RAISE EXCEPTION 'Completed interview evaluations are append-only' USING ERRCODE = '23000';
    END IF;
    RETURN OLD;
END;
$$;

CREATE TRIGGER interview_evaluation_completed_no_delete
    BEFORE DELETE ON interview_evaluation
    FOR EACH ROW EXECUTE FUNCTION prevent_completed_interview_evaluation_delete();

CREATE FUNCTION prevent_interview_evaluation_review_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Interview evaluation review acknowledgments are append-only' USING ERRCODE = '23000';
END;
$$;

CREATE TRIGGER interview_evaluation_review_append_only
    BEFORE UPDATE OR DELETE ON interview_evaluation_review
    FOR EACH ROW EXECUTE FUNCTION prevent_interview_evaluation_review_change();

CREATE FUNCTION prevent_interview_evaluation_history_truncate() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Interview evaluation history cannot be truncated' USING ERRCODE = '23000';
END;
$$;

CREATE TRIGGER interview_evaluation_no_truncate
    BEFORE TRUNCATE ON interview_evaluation
    FOR EACH STATEMENT EXECUTE FUNCTION prevent_interview_evaluation_history_truncate();

CREATE TRIGGER interview_evaluation_review_no_truncate
    BEFORE TRUNCATE ON interview_evaluation_review
    FOR EACH STATEMENT EXECUTE FUNCTION prevent_interview_evaluation_history_truncate();

COMMIT;
