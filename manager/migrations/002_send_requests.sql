CREATE TABLE send_requests (
    id TEXT PRIMARY KEY,
    agent_id TEXT REFERENCES agents(id),
    chat_jid TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    status TEXT NOT NULL CHECK(status IN ('pending', 'sending', 'sent', 'rejected', 'unknown')),
    message_id TEXT
);
