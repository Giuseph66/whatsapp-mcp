"""Armazenamento local para controle futuro de agentes. Sem exposição MCP."""
import hashlib
import os
import re
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

MIGRATIONS = Path(__file__).parent / 'migrations'
PERMISSIONS = frozenset({'read_contacts', 'read_chats', 'read_messages', 'read_groups', 'read_media', 'transcribe_audio', 'send_text', 'send_audio', 'send_image', 'send_document', 'send_video', 'send_auto'})
JID = re.compile(r'^[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|lid|g\.us)$')


class AccessStore:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version > 19:
                raise RuntimeError('Versão de banco de controle desconhecida')
            for target, filename in ((1, '001_initial.sql'), (2, '002_send_requests.sql'), (3, '003_send_media.sql'), (4, '004_admin_sessions.sql'), (5, '005_admin_users.sql'), (6, '006_transcriptions.sql'), (7, '007_catalog.sql'), (8, '008_auto_transcribe.sql'), (9, '009_transcription_origin.sql'), (10, '010_settings.sql'), (11, '011_transcription_generation.sql'), (12, '012_access_requests.sql'), (13, '013_agent_pause.sql'), (14, '014_send_transcript.sql'), (15, '015_takeovers.sql'), (16, '016_assistant_jobs.sql'), (17, '017_scheduled_messages.sql'), (18, '018_owner_notes.sql'), (19, '019_read_send_scope.sql')):
                if version < target:
                    migration = (MIGRATIONS / filename).read_text(encoding='utf-8')
                    for statement in migration.split(';'):
                        if statement.strip():
                            db.execute(statement)
                    db.execute(f'PRAGMA user_version = {target}')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            db.execute('PRAGMA foreign_keys=ON')
            with db:
                yield db
        finally:
            db.close()

    def create_agent(self, name: str) -> tuple[str, str]:
        name = name.strip()
        if not 1 <= len(name) <= 100:
            raise ValueError('Nome inválido')
        agent_id, token = str(uuid.uuid4()), secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as db:
            db.execute('INSERT INTO agents (id, name, token_hash) VALUES (?, ?, ?)', (agent_id, name, digest))
            db.execute("INSERT INTO audit_events (actor, action, target, status) VALUES ('admin', 'agent.create', ?, 'success')", (agent_id,))
        return agent_id, token

    def authenticate(self, token: str) -> str | None:
        if not isinstance(token, str) or len(token) > 256:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as db:
            row = db.execute('SELECT id FROM agents WHERE token_hash = ? AND active = 1 AND paused = 0', (digest,)).fetchone()
            if row:
                db.execute("UPDATE agents SET last_access_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ?", row)
                return row[0]
        return None

    def set_paused(self, agent_id: str, paused: bool, actor: str = 'admin') -> None:
        """Pausa/reativa o acesso sem trocar o token nem perder permissões."""
        with self.connect() as db:
            changed = db.execute('UPDATE agents SET paused = ? WHERE id = ? AND active = 1', (1 if paused else 0, agent_id)).rowcount
            if not changed:
                raise ValueError('Agente ativo não encontrado')
            db.execute("INSERT INTO audit_events (actor, action, target, status) VALUES (?, ?, ?, 'success')", (actor, 'agent.pause' if paused else 'agent.resume', agent_id))

    def revoke(self, agent_id: str) -> None:
        with self.connect() as db:
            changed = db.execute('UPDATE agents SET active = 0 WHERE id = ? AND active = 1', (agent_id,)).rowcount
            if not changed:
                raise ValueError('Agente ativo não encontrado')
            db.execute("INSERT INTO audit_events (actor, action, target, status) VALUES ('admin', 'agent.revoke', ?, 'success')", (agent_id,))

    def rotate_token(self, agent_id: str) -> str:
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as db:
            changed = db.execute('UPDATE agents SET token_hash = ? WHERE id = ? AND active = 1', (digest, agent_id)).rowcount
            if not changed:
                raise ValueError('Agente ativo não encontrado')
            db.execute("INSERT INTO audit_events (actor, action, target, status) VALUES ('admin', 'agent.rotate_token', ?, 'success')", (agent_id,))
        return token

    def grant(self, agent_id: str, permission: str, chat_jid: str) -> None:
        if permission not in PERMISSIONS or not isinstance(chat_jid, str) or len(chat_jid) > 120 or not JID.fullmatch(chat_jid):
            raise ValueError('Permissão ou identificador inválido')
        with self.connect() as db:
            if not db.execute('SELECT 1 FROM agents WHERE id = ? AND active = 1', (agent_id,)).fetchone():
                raise ValueError('Agente ativo não encontrado')
            db.execute('INSERT OR IGNORE INTO agent_permissions VALUES (?, ?, ?)', (agent_id, permission, chat_jid))
            db.execute("INSERT INTO audit_events (actor, action, target, permission, chat_jid, status) VALUES ('admin', 'agent.grant', ?, ?, ?, 'success')", (agent_id, permission, chat_jid))

    def ungrant(self, agent_id: str, permission: str, chat_jid: str) -> None:
        if permission not in PERMISSIONS or not isinstance(chat_jid, str) or len(chat_jid) > 120 or not JID.fullmatch(chat_jid):
            raise ValueError('Permissão ou identificador inválido')
        with self.connect() as db:
            changed = db.execute('DELETE FROM agent_permissions WHERE agent_id = ? AND permission = ? AND chat_jid = ?', (agent_id, permission, chat_jid)).rowcount
            if not changed:
                raise ValueError('Permissão não encontrada')
            db.execute("INSERT INTO audit_events (actor, action, target, permission, chat_jid, status) VALUES ('admin', 'agent.ungrant', ?, ?, ?, 'success')", (agent_id, permission, chat_jid))

    def allowed(self, agent_id: str, permission: str, chat_jid: str) -> bool:
        if permission not in PERMISSIONS or not isinstance(chat_jid, str) or len(chat_jid) > 120 or not JID.fullmatch(chat_jid):
            return False
        with self.connect() as db:
            return bool(db.execute('''SELECT 1 FROM agents a JOIN agent_permissions p ON p.agent_id = a.id
                WHERE a.id = ? AND a.active = 1
                AND (p.permission = ? OR (? = 'transcribe_audio' AND p.permission = 'read_messages'))
                AND p.chat_jid = ?''', (agent_id, permission, permission, chat_jid)).fetchone())
