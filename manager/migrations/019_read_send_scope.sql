ALTER TABLE access_requests RENAME TO access_requests_previous;

CREATE TABLE access_requests (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    chat_jid TEXT NOT NULL,
    scope TEXT NOT NULL CHECK(scope IN ('read', 'send', 'transcribe', 'full', 'read_send')),
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'rejected', 'expired')),
    decided_via TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    decided_at TEXT,
    notified_at TEXT,
    direct_send INTEGER NOT NULL DEFAULT 0 CHECK(direct_send IN (0, 1))
);

INSERT INTO access_requests (id, agent_id, chat_jid, scope, reason, status, decided_via, created_at, decided_at, notified_at, direct_send)
SELECT r.id, r.agent_id, r.chat_jid, r.scope, r.reason, r.status, r.decided_via, r.created_at, r.decided_at, r.notified_at,
    CASE
        WHEN r.scope = 'send' AND r.status = 'pending'
            THEN COALESCE((SELECT value = '1' FROM settings WHERE key = 'access.auto_send'), 1)
        WHEN r.scope = 'send' AND r.status = 'approved'
            THEN EXISTS (SELECT 1 FROM agent_permissions p
                WHERE p.agent_id = r.agent_id AND p.chat_jid = r.chat_jid AND p.permission = 'send_auto')
        ELSE 0
    END
FROM access_requests_previous r;

DROP TABLE access_requests_previous;

CREATE UNIQUE INDEX access_requests_pending ON access_requests(agent_id, chat_jid, scope) WHERE status = 'pending';
CREATE INDEX access_requests_status ON access_requests(status, created_at);
