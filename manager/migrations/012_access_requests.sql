CREATE TABLE access_requests (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    chat_jid TEXT NOT NULL,
    scope TEXT NOT NULL CHECK(scope IN ('read', 'send', 'transcribe', 'full')),
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'rejected', 'expired')),
    decided_via TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    decided_at TEXT,
    notified_at TEXT
);
CREATE UNIQUE INDEX access_requests_pending ON access_requests(agent_id, chat_jid, scope) WHERE status = 'pending';
CREATE INDEX access_requests_status ON access_requests(status, created_at)
