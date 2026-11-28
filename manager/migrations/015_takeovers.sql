CREATE TABLE takeovers (
    id TEXT PRIMARY KEY,
    chat_jid TEXT NOT NULL,
    agent_id TEXT NOT NULL REFERENCES agents(id),
    status TEXT NOT NULL CHECK(status IN ('active', 'ended')),
    instructions TEXT NOT NULL DEFAULT '',
    granted TEXT NOT NULL DEFAULT '[]',
    watermark TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    ended_at TEXT,
    ended_by TEXT,
    last_turn_at TEXT,
    last_error TEXT,
    last_notified_at TEXT
);
CREATE UNIQUE INDEX takeovers_active_chat ON takeovers(chat_jid) WHERE status = 'active'
