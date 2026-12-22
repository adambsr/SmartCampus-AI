-- SA-63: bind an action to its authenticated owner, conversation and exact exchange.
BEGIN;

ALTER TABLE account_session ADD CONSTRAINT account_session_action_owner_key UNIQUE (id, user_id);
ALTER TABLE conversation ADD CONSTRAINT conversation_action_owner_key UNIQUE (id, user_id);
ALTER TABLE conversation_message ADD CONSTRAINT conversation_message_action_scope_key
    UNIQUE (id, conversation_id, role);

CREATE TABLE agent_action_confirmation (
    id UUID PRIMARY KEY,
    actor_user_id BIGINT NOT NULL,
    account_session_id UUID NOT NULL,
    conversation_id UUID NOT NULL,
    proposal_user_message_id UUID NOT NULL UNIQUE,
    proposal_message_id UUID NOT NULL UNIQUE,
    outcome_user_message_id UUID UNIQUE,
    outcome_message_id UUID UNIQUE,
    user_message_role TEXT NOT NULL DEFAULT 'user' CHECK (user_message_role = 'user'),
    assistant_message_role TEXT NOT NULL DEFAULT 'assistant' CHECK (assistant_message_role = 'assistant'),
    tool_name TEXT NOT NULL CHECK (tool_name ~ '^[a-z][a-z0-9_]{0,63}$'),
    tool_version INTEGER NOT NULL CHECK (tool_version > 0),
    arguments JSONB CHECK (jsonb_typeof(arguments) = 'object'),
    expected_state JSONB CHECK (jsonb_typeof(expected_state) = 'object'),
    status TEXT NOT NULL CHECK (status IN ('pending', 'executed', 'cancelled', 'expired', 'failed')),
    created_at TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL CHECK (expires_at > created_at),
    confirmed_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    outcome_code TEXT CHECK (outcome_code ~ '^[A-Z][A-Z0-9_]{0,63}$'),
    outcome JSONB CHECK (jsonb_typeof(outcome) = 'object'),
    FOREIGN KEY (account_session_id, actor_user_id) REFERENCES account_session (id, user_id),
    FOREIGN KEY (conversation_id, actor_user_id) REFERENCES conversation (id, user_id) ON DELETE CASCADE,
    FOREIGN KEY (proposal_user_message_id, conversation_id, user_message_role)
        REFERENCES conversation_message (id, conversation_id, role),
    FOREIGN KEY (proposal_message_id, conversation_id, assistant_message_role)
        REFERENCES conversation_message (id, conversation_id, role),
    FOREIGN KEY (outcome_user_message_id, conversation_id, user_message_role)
        REFERENCES conversation_message (id, conversation_id, role),
    FOREIGN KEY (outcome_message_id, conversation_id, assistant_message_role)
        REFERENCES conversation_message (id, conversation_id, role),
    CHECK ((outcome_user_message_id IS NULL) = (outcome_message_id IS NULL)),
    CHECK (confirmed_at IS NULL OR (confirmed_at >= created_at AND confirmed_at < expires_at)),
    CHECK (finished_at IS NULL OR (finished_at >= created_at AND (confirmed_at IS NULL OR finished_at >= confirmed_at))),
    CHECK (
        (status = 'pending' AND arguments IS NOT NULL AND expected_state IS NOT NULL
            AND confirmed_at IS NULL AND finished_at IS NULL AND outcome_code IS NULL AND outcome IS NULL
            AND outcome_message_id IS NULL)
        OR
        (status <> 'pending' AND arguments IS NULL AND expected_state IS NULL
            AND finished_at IS NOT NULL AND outcome_code IS NOT NULL
            AND ((status IN ('executed', 'failed')) = (confirmed_at IS NOT NULL))
            AND ((status = 'executed') = (outcome IS NOT NULL))
            AND (status NOT IN ('executed', 'failed') OR outcome_message_id IS NOT NULL))
    )
);

CREATE UNIQUE INDEX agent_action_one_pending_idx ON agent_action_confirmation (conversation_id)
    WHERE status = 'pending';
CREATE INDEX agent_action_pending_expiration_idx ON agent_action_confirmation (expires_at) WHERE status = 'pending';
CREATE INDEX agent_action_conversation_idx ON agent_action_confirmation (conversation_id, created_at);

COMMIT;
