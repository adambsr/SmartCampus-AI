SET LOCAL lock_timeout = '5s';

CREATE UNIQUE INDEX application_user_program_without_campaign_idx
    ON application (user_id, program_id)
    WHERE campaign_id IS NULL;
