CREATE TABLE IF NOT EXISTS telegram_jobs (
  job_id TEXT PRIMARY KEY,
  update_id INTEGER UNIQUE,
  chat_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  task TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('queued','running','completed','failed')),
  created_at INTEGER NOT NULL,
  finished_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_telegram_jobs_status_created ON telegram_jobs(status, created_at);

CREATE TABLE IF NOT EXISTS agent_job_meta (
  job_id TEXT PRIMARY KEY,
  agent_slug TEXT NOT NULL,
  chat_id TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  telegram_update_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_agent_job_meta_slug ON agent_job_meta(agent_slug, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_job_meta_update ON agent_job_meta(agent_slug, telegram_update_id) WHERE telegram_update_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS agent_messages (
  message_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  event_id TEXT,
  from_agent TEXT NOT NULL,
  to_agent TEXT,
  message_type TEXT NOT NULL,
  content TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  delivery_status TEXT NOT NULL DEFAULT 'stored'
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_messages_event_id ON agent_messages(event_id) WHERE event_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_agent_messages_job_time ON agent_messages(job_id, created_at);
CREATE INDEX IF NOT EXISTS idx_agent_messages_recipient ON agent_messages(to_agent, created_at);

CREATE TABLE IF NOT EXISTS agent_presence (
  agent_id TEXT PRIMARY KEY,
  status TEXT NOT NULL CHECK(status IN ('idle','busy','offline','error')),
  updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_chat_messages (
  message_id TEXT PRIMARY KEY,
  agent_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  chat_id TEXT NOT NULL,
  update_id TEXT,
  role TEXT NOT NULL CHECK(role IN ('user','assistant')),
  content TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_chat_history ON agent_chat_messages(agent_id,user_id,chat_id,created_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_chat_update ON agent_chat_messages(agent_id,update_id) WHERE update_id IS NOT NULL;
