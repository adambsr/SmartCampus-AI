CREATE TABLE agent_tool_policy (
    singleton BOOLEAN PRIMARY KEY DEFAULT true CHECK (singleton),
    disabled_tools TEXT[] NOT NULL DEFAULT '{}'
);

INSERT INTO agent_tool_policy DEFAULT VALUES;

ALTER TABLE source_document ADD COLUMN agent_retrieval_enabled BOOLEAN NOT NULL DEFAULT true;
