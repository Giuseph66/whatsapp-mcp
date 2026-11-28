CREATE TABLE scheduled_messages (
    id TEXT PRIMARY KEY,
    chat_jid TEXT NOT NULL,
    body TEXT NOT NULL,
    recurrence TEXT NOT NULL CHECK(recurrence IN ('once', 'daily', 'weekdays', 'weekly', 'monthly')),
    next_run_at TEXT,
    tz_offset INTEGER NOT NULL DEFAULT 0,
    end_after INTEGER,
    run_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK(status IN ('active', 'paused', 'finished')),
    agent_id TEXT REFERENCES agents(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    last_run_at TEXT,
    last_status TEXT
);
CREATE INDEX scheduled_messages_due ON scheduled_messages(status, next_run_at)
