-- Agent mesh reliability and observability additions. Apply after the existing mesh migrations.
CREATE TABLE IF NOT EXISTS agent_runtime_metrics (
  agent_id TEXT PRIMARY KEY,
  events_total INTEGER NOT NULL DEFAULT 0,
  errors_total INTEGER NOT NULL DEFAULT 0,
  latency_ms_total INTEGER NOT NULL DEFAULT 0,
  last_model TEXT,
  last_event_at INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS telegram_delivery_attempts (
  attempt_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  channel TEXT NOT NULL CHECK(channel IN ('progress','final')),
  attempt_number INTEGER NOT NULL,
  outcome TEXT NOT NULL CHECK(outcome IN ('delivered','failed')),
  error TEXT,
  latency_ms INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_telegram_delivery_job ON telegram_delivery_attempts(job_id, created_at);
