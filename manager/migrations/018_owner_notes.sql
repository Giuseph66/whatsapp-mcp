CREATE TABLE owner_notes (
    id TEXT PRIMARY KEY,
    chat_jid TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('text', 'audio')),
    text TEXT NOT NULL DEFAULT '',
    audio_file TEXT,
    audio_type TEXT,
    status TEXT NOT NULL CHECK(status IN ('ready', 'transcribing', 'error')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX owner_notes_chat ON owner_notes(chat_jid, created_at)
