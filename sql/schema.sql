-- Discovery One schema (portable SQLite / MySQL subset).
-- Apply through app.db.Database.init_schema(). Indexes live in app.db.INDEXES.

CREATE TABLE IF NOT EXISTS schema_meta (
  key_name VARCHAR(64) PRIMARY KEY,
  value_text VARCHAR(255) NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
  source_id VARCHAR(120) PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  type VARCHAR(40) NOT NULL,
  url VARCHAR(1024) NOT NULL,
  tier VARCHAR(40) NOT NULL,
  enabled INTEGER NOT NULL,
  license VARCHAR(120),
  notes TEXT,
  config TEXT,
  last_fetched_at BIGINT NOT NULL,
  last_status VARCHAR(40),
  last_error TEXT,
  created_at BIGINT NOT NULL,
  updated_at BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS signals (
  signal_id VARCHAR(64) PRIMARY KEY,
  source_id VARCHAR(120) NOT NULL,
  url VARCHAR(1024) NOT NULL,
  url_key VARCHAR(64) NOT NULL,
  dedup_key VARCHAR(64) NOT NULL,
  title VARCHAR(512) NOT NULL,
  summary TEXT,
  content_type VARCHAR(40) NOT NULL,
  lang VARCHAR(16),
  regions VARCHAR(255),
  published_at BIGINT NOT NULL,
  fetched_at BIGINT NOT NULL,
  topics TEXT,
  entities TEXT,
  evidence TEXT,
  relevance REAL NOT NULL,
  analysis TEXT,
  score REAL,
  score_status VARCHAR(20),
  scored_at BIGINT,
  prompt_version VARCHAR(64),
  body TEXT,
  view_meta TEXT,
  extract_status VARCHAR(20),
  extracted_at BIGINT,
  extract_rev INTEGER
);

CREATE TABLE IF NOT EXISTS channels (
  channel_id VARCHAR(120) PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  description TEXT,
  status VARCHAR(40) NOT NULL,
  regions TEXT,
  sort_order INTEGER,
  created_at BIGINT NOT NULL,
  updated_at BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS channel_sources (
  channel_id VARCHAR(120) NOT NULL,
  source_id VARCHAR(120) NOT NULL,
  note VARCHAR(255),
  PRIMARY KEY (channel_id, source_id)
);

CREATE TABLE IF NOT EXISTS channel_rules (
  rule_id VARCHAR(120) PRIMARY KEY,
  channel_id VARCHAR(120) NOT NULL,
  name VARCHAR(255),
  mode VARCHAR(20) NOT NULL,
  priority INTEGER NOT NULL,
  conditions TEXT NOT NULL,
  enabled INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS channel_entries (
  channel_id VARCHAR(120) NOT NULL,
  signal_id VARCHAR(64) NOT NULL,
  matched_via TEXT NOT NULL,
  matched_at BIGINT NOT NULL,
  PRIMARY KEY (channel_id, signal_id)
);

CREATE TABLE IF NOT EXISTS briefs (
  brief_id VARCHAR(64) PRIMARY KEY,
  kind VARCHAR(20) NOT NULL,
  day VARCHAR(20) NOT NULL,
  title VARCHAR(255) NOT NULL,
  markdown TEXT,
  html_path VARCHAR(512),
  created_at BIGINT NOT NULL,
  payload TEXT
);

CREATE TABLE IF NOT EXISTS job_runs (
  run_id VARCHAR(64) PRIMARY KEY,
  job VARCHAR(40) NOT NULL,
  started_at BIGINT NOT NULL,
  finished_at BIGINT NOT NULL,
  status VARCHAR(20) NOT NULL,
  stats TEXT
);

CREATE TABLE IF NOT EXISTS onboarding_runs (
  run_id VARCHAR(64) PRIMARY KEY,
  url VARCHAR(1024) NOT NULL,
  status VARCHAR(40) NOT NULL,
  result TEXT,
  created_at BIGINT NOT NULL
);

-- AI scoring: one row per model call (the double score keeps both), plus the
-- lightweight event clusters and their participant heat snapshots.
-- score_id = sha256(signal_id|prompt_version|attempt|run_id)[:32]; the primary key
-- is the uniqueness guarantee, and writers pass ignore_duplicate so a replay is a no-op.
CREATE TABLE IF NOT EXISTS signal_scores (
  score_id VARCHAR(64) PRIMARY KEY,
  signal_id VARCHAR(64) NOT NULL,
  run_id VARCHAR(64) NOT NULL,
  attempt INTEGER NOT NULL,
  axes TEXT,
  content_type VARCHAR(40),
  total INTEGER NOT NULL,
  model VARCHAR(80) NOT NULL,
  prompt_version VARCHAR(64) NOT NULL,
  created_at BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS clusters (
  cluster_id VARCHAR(64) PRIMARY KEY,
  root_signal_id VARCHAR(64) NOT NULL,
  first_seen BIGINT NOT NULL,
  last_seen BIGINT NOT NULL,
  member_count INTEGER NOT NULL,
  participants TEXT,
  heat REAL,
  updated_at BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS cluster_members (
  cluster_id VARCHAR(64) NOT NULL,
  signal_id VARCHAR(64) NOT NULL,
  joined_at BIGINT NOT NULL,
  PRIMARY KEY (cluster_id, signal_id)
);

CREATE TABLE IF NOT EXISTS heat_snapshots (
  snapshot_at BIGINT NOT NULL,
  cluster_id VARCHAR(64) NOT NULL,
  heat REAL NOT NULL,
  complete INTEGER NOT NULL,
  PRIMARY KEY (snapshot_at, cluster_id)
);

-- Delivery panel: one config row per outbound channel, one log row per send.
CREATE TABLE IF NOT EXISTS delivery_config (
  channel VARCHAR(40) PRIMARY KEY,
  enabled INTEGER NOT NULL,
  config TEXT,
  updated_at BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS delivery_logs (
  log_id VARCHAR(64) PRIMARY KEY,
  channel VARCHAR(40) NOT NULL,
  kind VARCHAR(40) NOT NULL,
  status VARCHAR(20) NOT NULL,
  detail TEXT,
  created_at BIGINT NOT NULL
);

-- 对战试用场: one row per reader verdict, aggregated on the local vote board.
CREATE TABLE IF NOT EXISTS arena_votes (
  vote_id VARCHAR(64) PRIMARY KEY,
  prompt TEXT NOT NULL,
  model_x VARCHAR(128) NOT NULL,
  model_y VARCHAR(128) NOT NULL,
  winner VARCHAR(16) NOT NULL,
  created_at BIGINT NOT NULL
);
