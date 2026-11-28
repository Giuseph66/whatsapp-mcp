CREATE TABLE assistant_jobs (
    id TEXT PRIMARY KEY,
    takeover_id TEXT NOT NULL REFERENCES takeovers(id),
    chat_jid TEXT NOT NULL,
    runner TEXT NOT NULL CHECK(runner IN ('claude_cli', 'codex_cli')),
    model TEXT NOT NULL DEFAULT '',
    prompt TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('queued', 'running', 'done', 'error', 'expired')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    started_at TEXT,
    finished_at TEXT,
    output TEXT
);
CREATE INDEX assistant_jobs_queue ON assistant_jobs(status, runner, created_at)
