-- Durable mission checkpoints and fenced, renewable D1 leases.
-- Apply once after agent-observability.sql.
ALTER TABLE telegram_jobs ADD COLUMN lease_owner TEXT;
ALTER TABLE telegram_jobs ADD COLUMN lease_token TEXT;
ALTER TABLE telegram_jobs ADD COLUMN lease_expires_at INTEGER;
ALTER TABLE telegram_jobs ADD COLUMN heartbeat_at INTEGER;
ALTER TABLE telegram_jobs ADD COLUMN attempt_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE telegram_jobs ADD COLUMN max_attempts INTEGER NOT NULL DEFAULT 5;
ALTER TABLE telegram_jobs ADD COLUMN checkpoint_json TEXT;
ALTER TABLE telegram_jobs ADD COLUMN checkpoint_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE telegram_jobs ADD COLUMN checkpoint_updated_at INTEGER;
ALTER TABLE telegram_jobs ADD COLUMN last_error TEXT;
CREATE INDEX IF NOT EXISTS idx_telegram_jobs_recovery ON telegram_jobs(status, lease_expires_at, created_at);
CREATE TABLE IF NOT EXISTS agent_mission_checkpoint_history (
  job_id TEXT NOT NULL,
  checkpoint_version INTEGER NOT NULL,
  stage TEXT NOT NULL,
  state_hash TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  PRIMARY KEY(job_id, checkpoint_version)
);

-- Reclaim any pre-migration runner claim on the first recovery scan.
UPDATE telegram_jobs SET lease_expires_at=0,last_error='Legacy runner claim recovered by lease migration' WHERE status='running' AND lease_token IS NULL;
ALTER TABLE telegram_jobs ADD COLUMN dispatch_requested_at INTEGER;
