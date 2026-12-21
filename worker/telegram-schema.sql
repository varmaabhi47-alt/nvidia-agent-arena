CREATE TABLE IF NOT EXISTS telegram_jobs (
  job_id TEXT PRIMARY KEY,
  update_id INTEGER UNIQUE,
  chat_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  task TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'completed', 'failed')),
  created_at INTEGER NOT NULL,
  finished_at INTEGER
);

CREATE INDEX IF NOT EXISTS idx_telegram_jobs_status_created
ON telegram_jobs(status, created_at);
