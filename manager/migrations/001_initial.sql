CREATE TABLE agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 100),
    token_hash TEXT NOT NULL UNIQUE,
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    last_access_at TEXT
);
CREATE TABLE agent_permissions (
    agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    permission TEXT NOT NULL,
    chat_jid TEXT NOT NULL,
    PRIMARY KEY (agent_id, permission, chat_jid)
);
CREATE TABLE audit_events (
    id INTEGER PRIMARY KEY,
    occurred_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT,
    permission TEXT,
    chat_jid TEXT,
    status TEXT NOT NULL
);
CREATE TABLE mcp_calls (
    request_id TEXT PRIMARY KEY,
    occurred_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    agent_id TEXT,
    tool TEXT NOT NULL,
    chat_jid TEXT,
    result_count INTEGER NOT NULL DEFAULT 0,
    new_unique_count INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE mcp_message_access (
    agent_id TEXT NOT NULL,
    chat_jid TEXT NOT NULL,
    message_id TEXT NOT NULL,
    PRIMARY KEY (agent_id, chat_jid, message_id)
);
