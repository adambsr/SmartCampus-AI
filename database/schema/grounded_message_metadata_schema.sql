-- SA-55: retain provenance independently of the current vector index.
ALTER TABLE conversation_message
    ADD COLUMN grounding JSONB,
    ADD CONSTRAINT conversation_message_grounding_check CHECK (
        grounding IS NULL OR (
            role = 'assistant'
            AND jsonb_typeof(grounding) = 'object'
            AND grounding ? 'status'
            AND grounding ->> 'status' IN ('answered', 'insufficient_evidence', 'clarification_needed')
            AND jsonb_typeof(grounding -> 'status') = 'string'
            AND grounding ? 'sources'
            AND jsonb_typeof(grounding -> 'sources') = 'array'
        )
    );
