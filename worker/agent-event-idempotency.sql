-- Apply once after agent-comms-schema.sql. This is safe for an existing Agent Arena D1 database.
ALTER TABLE agent_messages ADD COLUMN event_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_messages_event_id ON agent_messages(event_id) WHERE event_id IS NOT NULL;
